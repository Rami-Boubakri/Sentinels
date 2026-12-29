"""Unit tests for GroqProvider (mocked HTTP layer; no real API key required)."""

from __future__ import annotations

import httpx
import pytest

from sentinels.agents.llm.base import LLMError, LLMRequest
from sentinels.agents.llm.groq import GroqProvider

_REQ = LLMRequest("DIR_RISQUE", "system", "user", {})


def _make_provider(handler, max_retries: int = 2) -> GroqProvider:  # type: ignore[no-untyped-def]
    provider = GroqProvider(
        api_key="test-secret-key-never-leak",
        model="qwen/qwen3.8-27b",
        base_url="https://api.groq.com/openai/v1",
        timeout=5.0,
        max_retries=max_retries,
    )
    provider._client = httpx.Client(
        base_url="https://api.groq.com/openai/v1",
        transport=httpx.MockTransport(handler),
    )
    return provider


def test_missing_api_key_raises() -> None:
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        GroqProvider("", "qwen/qwen3.8-27b", "https://api.groq.com/openai/v1", 5.0, 1)


def test_complete_success() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path.endswith("/chat/completions")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    assert _make_provider(handler).complete(_REQ) == '{"ok": true}'


def test_429_retries_with_retry_after_and_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []
    monkeypatch.setattr("sentinels.agents.llm.groq.time.sleep", slept.append)
    calls = {"n": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "1.5"}, json={"error": "rate_limited"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    out = _make_provider(handler, max_retries=2).complete(_REQ)
    assert out == '{"ok": true}'
    assert calls["n"] == 2
    assert slept == [1.75]


def test_404_fails_fast_without_retrying(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []
    monkeypatch.setattr("sentinels.agents.llm.groq.time.sleep", slept.append)
    calls = {"n": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(404, json={"error": {"code": "model_not_found"}})

    with pytest.raises(LLMError, match="HTTP 404") as exc_info:
        _make_provider(handler, max_retries=3).complete(_REQ)
    assert calls["n"] == 1
    assert slept == []
    assert "test-secret-key-never-leak" not in str(exc_info.value)


def test_503_exhausts_retries_and_reports_status(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []
    monkeypatch.setattr("sentinels.agents.llm.groq.time.sleep", slept.append)
    calls = {"n": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503, text="unavailable")

    with pytest.raises(LLMError, match="HTTP 503"):
        _make_provider(handler, max_retries=2).complete(_REQ)
    assert calls["n"] == 3
    assert len(slept) == 2
