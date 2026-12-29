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
        api_key="gsk_TestSecretKeyNeverLeak0123",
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
    assert "gsk_TestSecretKeyNeverLeak0123" not in str(exc_info.value)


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


def test_qwen3_request_sends_reasoning_effort_none_and_max_completion_tokens() -> None:
    import json

    seen: list[dict[str, object]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content.decode()))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    _make_provider(handler).complete(_REQ)
    assert len(seen) == 1
    assert seen[0]["max_completion_tokens"] == 1500
    assert "max_tokens" not in seen[0]
    assert seen[0]["reasoning_effort"] == "none"
    assert seen[0]["response_format"] == {"type": "json_object"}


def test_400_json_validate_failed_retries_once_without_json_mode() -> None:
    import json

    seen: list[dict[str, object]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode())
        seen.append(body)
        if len(seen) == 1:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "Failed to validate JSON. Please adjust your prompt.",
                        "type": "invalid_request_error",
                        "code": "json_validate_failed",
                    }
                },
            )
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    out = _make_provider(handler, max_retries=2).complete(_REQ)
    assert out == '{"ok": true}'
    assert len(seen) == 2
    assert "response_format" in seen[0]
    assert "response_format" not in seen[1]


def test_400_json_validate_failed_surfaces_error_code_if_fallback_also_fails() -> None:
    calls = {"n": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "Failed to validate JSON for gsk_supersecret12345",
                    "type": "invalid_request_error",
                    "code": "json_validate_failed",
                }
            },
        )

    with pytest.raises(LLMError, match="HTTP 400 \\(json_validate_failed:") as exc_info:
        _make_provider(handler, max_retries=3).complete(_REQ)
    assert calls["n"] == 2
    assert "gsk_supersecret12345" not in str(exc_info.value)
    assert "gsk_TestSecretKeyNeverLeak0123" not in str(exc_info.value)


def test_400_non_json_error_fails_fast_and_surfaces_code_and_message() -> None:
    calls = {"n": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "Model requires terms acceptance",
                    "type": "invalid_request_error",
                    "code": "model_terms_required",
                }
            },
        )

    with pytest.raises(
        LLMError, match="HTTP 400 \\(model_terms_required: Model requires terms acceptance\\)"
    ):
        _make_provider(handler, max_retries=3).complete(_REQ)
    assert calls["n"] == 1


def test_parse_report_strips_think_tags_and_code_fences() -> None:
    from sentinels.agents.analysis.agent import parse_report
    from sentinels.agents.analysis.departments import PROFILES

    raw = (
        "<think>reasoning about DSCR breach</think>\n"
        "```json\n"
        '{"analysis":"DSCR fell below 1.1.","proposed_action":"Reclassify to Stage 2.",'
        '"action_type":"reclassify_stage","parameters":{"target_stage":2,"provisioning_rate":10},'
        '"confidence":0.88,"risk_level":"high","key_factors":["DSCR breach"]}\n'
        "```"
    )
    report = parse_report(raw, PROFILES["DIR_RISQUE"])
    assert report.action_type == "reclassify_stage"
    assert report.risk_level == "high"


def test_malformed_api_key_raises_clear_error_without_network_call() -> None:
    reset_groq_request_count()
    with pytest.raises(LLMError, match=r"GROQ_API_KEY looks malformed \(1 chars\); expected gsk_"):
        GroqProvider("\x16", "qwen/qwen3.8-27b", "https://api.groq.com/openai/v1", 5.0, 1)
    with pytest.raises(LLMError, match="looks malformed"):
        GroqProvider("not-a-groq-key", "qwen/qwen3.8-27b", "https://api.groq.com/openai/v1", 5.0, 1)
    assert groq_request_count() == 0


def test_api_key_paste_noise_is_stripped_before_use() -> None:
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.headers["authorization"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    provider = GroqProvider("\x16 gsk_PastedKey0123456789abcdef\r\n", "m", "https://example.test", 5, 0)
    provider._client = httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
        headers=provider._client.headers,
    )
    provider.complete(_REQ)
    assert seen == ["Bearer gsk_PastedKey0123456789abcdef"]


def test_400_empty_body_reports_empty_response_body() -> None:
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, content=b"")

    with pytest.raises(LLMError, match=r"HTTP 400 \(empty response body\)"):
        _make_provider(handler, max_retries=1).complete(_REQ)


def test_400_non_json_body_includes_sanitized_snippet() -> None:
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            text="Bad   Request\n\nAuthorization: Bearer gsk_LeakedValue123 and " + "x" * 300,
            headers={"content-type": "text/plain"},
        )

    with pytest.raises(LLMError) as exc_info:
        _make_provider(handler, max_retries=1).complete(_REQ)
    message = str(exc_info.value)
    assert message.startswith(
        "Groq completion failed: HTTP 400 (non-JSON response: Bad Request Authorization:"
    )
    assert "gsk_LeakedValue123" not in message
    assert "[redacted]" in message
    snippet = message.split("non-JSON response: ", 1)[1].rstrip(")")
    assert len(snippet) <= 120


def test_400_json_body_without_groq_error_includes_snippet() -> None:
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"detail": "unexpected shape"})

    with pytest.raises(LLMError, match="non-JSON response"):
        _make_provider(handler, max_retries=0).complete(_REQ)


def test_503_non_json_body_snippet_after_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sentinels.agents.llm.groq.time.sleep", lambda _s: None)

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="<html>upstream unavailable</html>")

    with pytest.raises(LLMError, match=r"HTTP 503 \(non-JSON response: <html>upstream unavailable</html>\)"):
        _make_provider(handler, max_retries=1).complete(_REQ)
