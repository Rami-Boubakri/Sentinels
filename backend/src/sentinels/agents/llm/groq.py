"""Groq chat-completions provider (OpenAI-compatible API) with throttling, retries and JSON mode."""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import httpx

from sentinels.agents.llm.base import LLMError, LLMRequest
from sentinels.config import get_settings
from sentinels.logging import get_logger

log = get_logger(__name__)

_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
_MAX_RETRY_WAIT_SECONDS = 65.0
_MAX_OUTPUT_TOKENS = 900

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
    return max(64, prompt_chars // 3 + max_output_tokens)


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
        # Cap per-request cost at bucket capacity so a single large prompt never deadlocks.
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
        self._client = httpx.Client(
            base_url=base_url, timeout=timeout, headers={"Authorization": f"Bearer {api_key}"}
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

    def complete(self, request: LLMRequest) -> str:
        body = {
            "model": self._model,
            "temperature": 0.1,
            "max_tokens": _MAX_OUTPUT_TOKENS,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }
        est_tokens = estimate_tokens(request, _MAX_OUTPUT_TOKENS)
        last_error: str = "unknown error"
        for attempt in range(self._max_retries + 1):
            try:
                if self._throttle is not None:
                    with self._throttle.acquire(est_tokens):
                        req_num = _inc_request_count()
                        resp = self._client.post("/chat/completions", json=body)
                else:
                    req_num = _inc_request_count()
                    resp = self._client.post("/chat/completions", json=body)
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
                    last_error = f"HTTP {resp.status_code}"
                    delay = _retry_delay(attempt, resp)
                    if self._throttle is not None and resp.status_code == 429:
                        self._throttle.penalize(delay)
                    log.warning(
                        "groq retryable response",
                        extra={
                            "attempt": attempt,
                            "status_code": resp.status_code,
                            "retry_delay_s": round(delay, 2),
                        },
                    )
                    if attempt < self._max_retries:
                        time.sleep(delay)
                        continue
                    raise LLMError(f"Groq completion failed: HTTP {resp.status_code}")
                if resp.status_code >= 400:
                    # Non-retryable 4xx (e.g., 400/401/403/404): fail fast without wasting retries.
                    log.warning(
                        "groq non-retryable response",
                        extra={"attempt": attempt, "status_code": resp.status_code},
                    )
                    raise LLMError(f"Groq completion failed: HTTP {resp.status_code}")
                return str(resp.json()["choices"][0]["message"]["content"])
            except LLMError:
                raise
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                last_error = type(exc).__name__
                log.warning("groq request failed", extra={"attempt": attempt, "error": last_error})
                if attempt < self._max_retries:
                    time.sleep(_retry_delay(attempt))
        raise LLMError(f"Groq completion failed: {last_error}")
