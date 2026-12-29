"""Groq chat-completions provider (OpenAI-compatible API) with throttling, retries and JSON mode."""

from __future__ import annotations

import random
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import httpx

from sentinels.agents.llm.base import LLMError, LLMRequest
from sentinels.config import get_settings
from sentinels.logging import get_logger

log = get_logger(__name__)

_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
_MAX_RETRY_WAIT_SECONDS = 65.0
_MAX_OUTPUT_TOKENS = 1500
_SECRET_RE = re.compile(r"(?:gsk_[A-Za-z0-9_\-]+|Bearer\s+\S+)", re.IGNORECASE)
GROQ_KEY_RE = re.compile(r"^gsk_[A-Za-z0-9]{20,}$")
_KEY_NOISE_RE = re.compile(r"[\s\x00-\x1f\x7f-\x9f]")
_ERROR_SNIPPET_CHARS = 120
_JSON_FALLBACK_REMINDER = (
    "\nOutput ONLY a single valid JSON object with no markdown fences, commentary, or <think> tags."
)

_counter_lock = threading.Lock()
_request_count = 0


def groq_request_count() -> int:
    """Return total Groq HTTP requests attempted in this process."""
    with _counter_lock:
        return _request_count


def reset_groq_request_count() -> None:
    """Reset the process-wide Groq HTTP request counter (used by tests)."""
    global _request_count
    with _counter_lock:
        _request_count = 0


def _inc_request_count() -> int:
    global _request_count
    with _counter_lock:
        _request_count += 1
        return _request_count


def estimate_tokens(request: LLMRequest, max_output_tokens: int = _MAX_OUTPUT_TOKENS) -> int:
    """Conservative token estimate (~3 chars/token + output budget) for TPM throttling."""
    prompt_chars = len(request.system_prompt) + len(request.user_prompt)
    return max(64, prompt_chars // 3 + min(max_output_tokens, 900))


def _sanitize_error_text(value: object, limit: int = 160) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = _SECRET_RE.sub("[redacted]", value)
    cleaned = " ".join(cleaned.split()).strip()
    if not cleaned:
        return None
    return cleaned[:limit]


def _extract_groq_error(resp: httpx.Response) -> tuple[str | None, str | None, str | None]:
    """Extract sanitized (code, type, message) from a Groq JSON error response."""
    try:
        payload = resp.json()
    except ValueError:
        return None, None, None
    if not isinstance(payload, dict):
        return None, None, None
    err = payload.get("error")
    if isinstance(err, str):
        return _sanitize_error_text(err, 64), None, None
    if not isinstance(err, dict):
        return None, None, None
    code = _sanitize_error_text(err.get("code"), 64)
    err_type = _sanitize_error_text(err.get("type"), 64)
    message = _sanitize_error_text(err.get("message"), 160)
    return code, err_type, message


def _body_snippet(resp: httpx.Response, api_key: str = "") -> str | None:
    """Return a short sanitized excerpt of a non-Groq-JSON error body, or None when it is empty."""
    text = resp.text
    if api_key:
        text = text.replace(api_key, "[redacted]")
    text = "".join(ch if ch.isprintable() or ch.isspace() else " " for ch in text)
    snippet = _sanitize_error_text(text, _ERROR_SNIPPET_CHARS)
    return snippet


def _format_groq_error(
    status_code: int,
    err_code: str | None,
    err_type: str | None,
    err_message: str | None,
    body_snippet: str | None = None,
    *,
    empty_body: bool = False,
) -> str:
    label = err_code or err_type
    if label and err_message:
        return f"Groq completion failed: HTTP {status_code} ({label}: {err_message})"
    if label:
        return f"Groq completion failed: HTTP {status_code} ({label})"
    if err_message:
        return f"Groq completion failed: HTTP {status_code} ({err_message})"
    if body_snippet:
        return f"Groq completion failed: HTTP {status_code} (non-JSON response: {body_snippet})"
    if empty_body:
        return f"Groq completion failed: HTTP {status_code} (empty response body)"
    return f"Groq completion failed: HTTP {status_code}"


def _describe_groq_error(
    resp: httpx.Response, api_key: str = ""
) -> tuple[str, str | None, str | None, str | None]:
    """Return (formatted message, error code, error type, error message) for a Groq error response."""
    err_code, err_type, err_message = _extract_groq_error(resp)
    snippet: str | None = None
    empty_body = False
    if not (err_code or err_type or err_message):
        snippet = _body_snippet(resp, api_key)
        empty_body = snippet is None
    formatted = _format_groq_error(
        resp.status_code, err_code, err_type, err_message, snippet, empty_body=empty_body
    )
    return formatted, err_code, err_type, err_message


def normalize_groq_api_key(api_key: str) -> str:
    """Strip whitespace and control characters that can slip in when a key is pasted."""
    return _KEY_NOISE_RE.sub("", api_key)


def _is_json_validate_error(err_code: str | None, err_message: str | None) -> bool:
    if err_code and err_code.lower() == "json_validate_failed":
        return True
    return bool(err_message and "failed to validate json" in err_message.lower())


class GroqThrottle:
    """Process-wide concurrency cap + dual token bucket (RPM and TPM) + shared 429 cooldown."""

    def __init__(
        self,
        max_concurrency: int = 1,
        rpm: int = 6,
        tpm: int = 6000,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.max_concurrency = max(1, max_concurrency)
        self.rpm = max(1, rpm)
        self.tpm = max(1, tpm)
        self._clock = clock
        self._sleep = sleeper
        self._sem = threading.Semaphore(self.max_concurrency)
        self._lock = threading.Lock()
        # Start with a small burst capped by max_concurrency so cold start never floods a sliding window.
        self._req_tokens = float(min(self.rpm, self.max_concurrency))
        self._tok_tokens = float(min(self.tpm, self.max_concurrency * 1500))
        self._last = self._clock()
        self._paused_until = 0.0

    def _refill(self, now: float) -> None:
        elapsed = max(0.0, now - self._last)
        if elapsed <= 0:
            return
        self._req_tokens = min(float(self.rpm), self._req_tokens + elapsed * (self.rpm / 60.0))
        self._tok_tokens = min(float(self.tpm), self._tok_tokens + elapsed * (self.tpm / 60.0))
        self._last = now

    def penalize(self, delay_seconds: float) -> None:
        """Pause all callers across threads when the upstream API signals rate limiting."""
        if delay_seconds <= 0:
            return
        with self._lock:
            target = self._clock() + delay_seconds
            if target > self._paused_until:
                self._paused_until = target

    def _wait_for_budget(self, estimated_tokens: int) -> None:
        tok_cost = float(min(max(1, estimated_tokens), self.tpm))
        while True:
            with self._lock:
                now = self._clock()
                self._refill(now)
                pause_wait = max(0.0, self._paused_until - now)
                if pause_wait <= 0.0 and self._req_tokens >= 1.0 and self._tok_tokens >= tok_cost:
                    self._req_tokens -= 1.0
                    self._tok_tokens -= tok_cost
                    return
                req_wait = (1.0 - self._req_tokens) / (self.rpm / 60.0) if self._req_tokens < 1.0 else 0.0
                tok_wait = (
                    (tok_cost - self._tok_tokens) / (self.tpm / 60.0) if self._tok_tokens < tok_cost else 0.0
                )
                wait = max(pause_wait, req_wait, tok_wait, 0.05)
            self._sleep(wait)

    @contextmanager
    def acquire(self, estimated_tokens: int) -> Iterator[None]:
        self._sem.acquire()
        try:
            self._wait_for_budget(estimated_tokens)
            yield
        finally:
            self._sem.release()


_throttle_lock = threading.Lock()
_throttles: dict[tuple[int, int, int], GroqThrottle] = {}


def get_groq_throttle(max_concurrency: int, rpm: int, tpm: int) -> GroqThrottle:
    """Return a shared process-wide throttle for the given limits."""
    key = (max_concurrency, rpm, tpm)
    with _throttle_lock:
        throttle = _throttles.get(key)
        if throttle is None:
            throttle = GroqThrottle(max_concurrency=max_concurrency, rpm=rpm, tpm=tpm)
            _throttles[key] = throttle
        return throttle


def reset_groq_throttle() -> None:
    """Clear cached process-wide throttles (used by tests)."""
    with _throttle_lock:
        _throttles.clear()


def _retry_delay(attempt: int, resp: httpx.Response | None = None) -> float:
    """Compute retry delay, respecting Retry-After on 429/503 responses."""
    if resp is not None:
        raw = resp.headers.get("retry-after") or resp.headers.get("Retry-After")
        if raw:
            try:
                parsed = float(raw.strip())
                if parsed >= 0:
                    return min(parsed + 0.25, _MAX_RETRY_WAIT_SECONDS)
            except ValueError:
                pass
    base = float(min(2**attempt, 16))
    jitter = random.uniform(0.1, 0.6)  # noqa: S311  # nosec B311 - retry jitter
    return min(base + jitter, _MAX_RETRY_WAIT_SECONDS)


class GroqProvider:
    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        timeout: float,
        max_retries: int,
        *,
        throttle: GroqThrottle | None = None,
    ) -> None:
        if not api_key:
            raise LLMError("GROQ_API_KEY is not configured")
        cleaned_key = normalize_groq_api_key(api_key)
        if not GROQ_KEY_RE.fullmatch(cleaned_key):
            raise LLMError(
                f"GROQ_API_KEY looks malformed ({len(api_key)} chars); expected gsk_ followed by at least "
                "20 letters or digits. Rerun scripts/prod-setup with -FromClipboard."
            )
        self._api_key = cleaned_key
        self._client = httpx.Client(
            base_url=base_url, timeout=timeout, headers={"Authorization": f"Bearer {cleaned_key}"}
        )
        self._model = model
        self._max_retries = max_retries
        self._throttle = throttle

    @classmethod
    def from_settings(cls) -> GroqProvider:
        s = get_settings()
        return cls(
            s.groq_api_key,
            s.groq_model,
            s.groq_base_url,
            s.llm_timeout_seconds,
            s.llm_max_retries,
            throttle=get_groq_throttle(s.groq_max_concurrency, s.groq_rpm, s.groq_tpm),
        )

    def _build_body(self, request: LLMRequest, *, use_json_mode: bool = True) -> dict[str, Any]:
        system_prompt = (
            request.system_prompt if use_json_mode else request.system_prompt + _JSON_FALLBACK_REMINDER
        )
        body: dict[str, Any] = {
            "model": self._model,
            "temperature": 0.1,
            "max_completion_tokens": _MAX_OUTPUT_TOKENS,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }
        if "qwen3" in self._model.lower():
            body["reasoning_effort"] = "none"
        if use_json_mode:
            body["response_format"] = {"type": "json_object"}
        return body

    def _post(self, body: dict[str, Any], est_tokens: int) -> tuple[httpx.Response, int]:
        if self._throttle is not None:
            with self._throttle.acquire(est_tokens):
                req_num = _inc_request_count()
                return self._client.post("/chat/completions", json=body), req_num
        req_num = _inc_request_count()
        return self._client.post("/chat/completions", json=body), req_num

    def complete(self, request: LLMRequest) -> str:
        est_tokens = estimate_tokens(request, _MAX_OUTPUT_TOKENS)
        last_error: str = "Groq completion failed: unknown error"
        use_json_mode = True
        json_fallback_used = False
        attempt = 0
        while attempt <= self._max_retries:
            body = self._build_body(request, use_json_mode=use_json_mode)
            try:
                resp, req_num = self._post(body, est_tokens)
                log.info(
                    "groq response",
                    extra={
                        "department": request.department_id,
                        "model": self._model,
                        "status_code": resp.status_code,
                        "attempt": attempt,
                        "groq_request_count": req_num,
                    },
                )
                if resp.status_code in _RETRYABLE_STATUSES:
                    last_error, err_code, err_type, err_message = _describe_groq_error(resp, self._api_key)
                    delay = _retry_delay(attempt, resp)
                    if self._throttle is not None and resp.status_code == 429:
                        self._throttle.penalize(delay)
                    log.warning(
                        "groq retryable response",
                        extra={
                            "attempt": attempt,
                            "status_code": resp.status_code,
                            "error_code": err_code,
                            "error_type": err_type,
                            "error_message": err_message,
                            "retry_delay_s": round(delay, 2),
                        },
                    )
                    if attempt < self._max_retries:
                        time.sleep(delay)
                        attempt += 1
                        continue
                    raise LLMError(last_error)
                if resp.status_code >= 400:
                    formatted, err_code, err_type, err_message = _describe_groq_error(resp, self._api_key)
                    log.warning(
                        "groq non-retryable response",
                        extra={
                            "attempt": attempt,
                            "status_code": resp.status_code,
                            "error_code": err_code,
                            "error_type": err_type,
                            "error_message": err_message,
                        },
                    )
                    if (
                        resp.status_code == 400
                        and not json_fallback_used
                        and _is_json_validate_error(err_code, err_message)
                    ):
                        # Retry once without strict JSON mode so parse_report can extract/clean the JSON.
                        json_fallback_used = True
                        use_json_mode = False
                        log.warning(
                            "groq json_validate_failed; retrying once without response_format",
                            extra={"department": request.department_id, "model": self._model},
                        )
                        continue
                    raise LLMError(formatted)
                return str(resp.json()["choices"][0]["message"]["content"])
            except LLMError:
                raise
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                last_error = f"Groq completion failed: {type(exc).__name__}"
                log.warning("groq request failed", extra={"attempt": attempt, "error": type(exc).__name__})
                if attempt < self._max_retries:
                    time.sleep(_retry_delay(attempt))
                attempt += 1
        raise LLMError(last_error)
