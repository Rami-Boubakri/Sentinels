"""Groq chat-completions provider (OpenAI-compatible API) with retries and JSON mode."""

from __future__ import annotations

import time

import httpx

from sentinels.agents.llm.base import LLMError, LLMRequest
from sentinels.config import get_settings
from sentinels.logging import get_logger

log = get_logger(__name__)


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
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                resp = self._client.post("/chat/completions", json=body)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self._max_retries:
                    time.sleep(min(2**attempt, 8))
                    continue
                resp.raise_for_status()
                return str(resp.json()["choices"][0]["message"]["content"])
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                last_error = exc
                log.warning("groq request failed", extra={"attempt": attempt, "error": type(exc).__name__})
                if attempt < self._max_retries:
                    time.sleep(min(2**attempt, 8))
        raise LLMError(f"Groq completion failed: {type(last_error).__name__}")
