"""Groq chat-completions provider (OpenAI-compatible API) with retries and JSON mode."""

from __future__ import annotations

import random
import time

import httpx

from sentinels.agents.llm.base import LLMError, LLMRequest
from sentinels.config import get_settings
from sentinels.logging import get_logger

log = get_logger(__name__)

_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
_MAX_RETRY_WAIT_SECONDS = 20.0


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

    def __init__(self, api_key: str, model: str, base_url: str, timeout: float, max_retries: int) -> None:
        if not api_key:
            raise LLMError("GROQ_API_KEY is not configured")
        self._client = httpx.Client(
            base_url=base_url, timeout=timeout, headers={"Authorization": f"Bearer {api_key}"}
        )
        self._model = model
        self._max_retries = max_retries

    @classmethod
    def from_settings(cls) -> GroqProvider:
        s = get_settings()
        return cls(s.groq_api_key, s.groq_model, s.groq_base_url, s.llm_timeout_seconds, s.llm_max_retries)

    def complete(self, request: LLMRequest) -> str:
        body = {
            "model": self._model,
            "temperature": 0.1,
            "max_tokens": 1024,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }
        last_error: str = "unknown error"
        for attempt in range(self._max_retries + 1):
            try:
                resp = self._client.post("/chat/completions", json=body)
                if resp.status_code in _RETRYABLE_STATUSES:
                    last_error = f"HTTP {resp.status_code}"
                    log.warning(
                        "groq retryable response",
                        extra={"attempt": attempt, "status_code": resp.status_code},
                    )
                    if attempt < self._max_retries:
                        time.sleep(_retry_delay(attempt, resp))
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
