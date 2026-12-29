"""Unit tests for GroqProvider and GroqThrottle (mocked HTTP; no real API key required)."""

from __future__ import annotations

import threading
import time

import httpx
import pytest

from sentinels.agents.llm.base import LLMError, LLMRequest
from sentinels.agents.llm.groq import (
    GroqProvider,
    GroqThrottle,
    estimate_tokens,
    get_groq_throttle,
    groq_request_count,
    reset_groq_request_count,
    reset_groq_throttle,
)
from sentinels.config import Settings

_REQ = LLMRequest("DIR_RISQUE", "system prompt", "user prompt", {})


def _make_provider(
    handler,  # type: ignore[no-untyped-def]
    max_retries: int = 2,
    throttle: GroqThrottle | None = None,
) -> GroqProvider:
    provider = GroqProvider(
        api_key="test-secret-key-never-leak",
        model="qwen/qwen3.8-27b",
        base_url="https://api.groq.com/openai/v1",
        timeout=5.0,
        max_retries=max_retries,
        throttle=throttle,
    )
    provider._client = httpx.Client(
        base_url="https://api.groq.com/openai/v1",
        transport=httpx.MockTransport(handler),
    )
    return provider


def test_missing_api_key_raises() -> None:
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        GroqProvider("", "qwen/qwen3.8-27b", "https://api.groq.com/openai/v1", 5.0, 1)


def test_complete_success_and_counter() -> None:
    reset_groq_request_count()

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path.endswith("/chat/completions")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    assert _make_provider(handler).complete(_REQ) == '{"ok": true}'
    assert groq_request_count() == 1


def test_429_retries_with_retry_after_and_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_groq_request_count()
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
    assert groq_request_count() == 2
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


def test_503_exhausts_retries_with_exponential_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert slept[0] >= 1.1
    assert slept[1] >= 2.1


def test_throttle_enforces_rpm_and_tpm_buckets() -> None:
    now = {"t": 0.0}
    waits: list[float] = []

    def fake_clock() -> float:
        return now["t"]

    def fake_sleep(dt: float) -> None:
        waits.append(dt)
        now["t"] += dt

    # 2 RPM = 1 request per 30s; 1000 TPM
    throttle = GroqThrottle(max_concurrency=2, rpm=2, tpm=1000, clock=fake_clock, sleeper=fake_sleep)
    with throttle.acquire(300):
        pass
    with throttle.acquire(300):
        pass
    assert waits == []
    # 3rd request immediately exhausts RPM bucket and must wait ~30s
    with throttle.acquire(300):
        pass
    assert len(waits) == 1
    assert waits[0] >= 29.9


def test_throttle_enforces_tpm_when_rpm_available() -> None:
    now = {"t": 0.0}
    waits: list[float] = []

    def fake_clock() -> float:
        return now["t"]

    def fake_sleep(dt: float) -> None:
        waits.append(dt)
        now["t"] += dt

    # Plenty of RPM (60), tight TPM (1000)
    throttle = GroqThrottle(max_concurrency=2, rpm=60, tpm=1000, clock=fake_clock, sleeper=fake_sleep)
    with throttle.acquire(800):
        pass
    assert waits == []
    # Next 800-token request needs 600 more tokens at 1000/60s = 36s wait
    with throttle.acquire(800):
        pass
    assert len(waits) == 1
    assert waits[0] >= 35.9


def test_throttle_caps_concurrency() -> None:
    throttle = GroqThrottle(max_concurrency=2, rpm=600, tpm=500_000)
    active = {"cur": 0, "peak": 0}
    lock = threading.Lock()

    def worker() -> None:
        with throttle.acquire(100):
            with lock:
                active["cur"] += 1
                active["peak"] = max(active["peak"], active["cur"])
            time.sleep(0.03)
            with lock:
                active["cur"] -= 1

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert active["peak"] <= 2


def test_process_wide_throttle_cache_and_provider_integration() -> None:
    reset_groq_throttle()
    t1 = get_groq_throttle(2, 8, 6500)
    t2 = get_groq_throttle(2, 8, 6500)
    assert t1 is t2
    assert estimate_tokens(_REQ) >= 64

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    out = _make_provider(handler, throttle=GroqThrottle(max_concurrency=2, rpm=600, tpm=500_000)).complete(
        _REQ
    )
    assert out == '{"ok": true}'
    reset_groq_throttle()


def test_resolved_llm_model_setting() -> None:
    mock_s = Settings(_env_file=None, llm_provider="mock", groq_api_key="")
    assert mock_s.resolved_llm_provider == "mock"
    assert mock_s.resolved_llm_model == "mock"
    groq_s = Settings(_env_file=None, llm_provider="groq", groq_api_key="x", groq_model="qwen/qwen3.8-27b")
    assert groq_s.resolved_llm_provider == "groq"
    assert groq_s.resolved_llm_model == "qwen/qwen3.8-27b"


def test_throttle_penalize_pauses_subsequent_callers() -> None:
    now = {"t": 0.0}
    waits: list[float] = []

    def fake_clock() -> float:
        return now["t"]

    def fake_sleep(dt: float) -> None:
        waits.append(dt)
        now["t"] += dt

    throttle = GroqThrottle(max_concurrency=2, rpm=60, tpm=60_000, clock=fake_clock, sleeper=fake_sleep)
    throttle.penalize(5.0)
    with throttle.acquire(100):
        pass
    assert len(waits) == 1
    assert waits[0] >= 5.0
