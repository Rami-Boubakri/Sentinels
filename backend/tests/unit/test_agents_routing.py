from __future__ import annotations

import json

import httpx
import pytest

from sentinels.agents.analysis.agent import AnalysisAgent, parse_report
from sentinels.agents.analysis.departments import PROFILES
from sentinels.agents.llm.base import LLMError, LLMRequest
from sentinels.agents.llm.groq import GroqProvider
from sentinels.agents.llm.mock import MockProvider, build_report
from sentinels.domain import DepartmentId, EventType
from sentinels.orchestrator.routing_matrix import CustomerProfile, route
from sentinels.schemas.agent import AgentReport

CTX = {
    "customer_name": "XYZ",
    "segment": "GGEI",
    "sector": "Textile",
    "region": "Sfax",
    "loan_size": 12e6,
    "risk_stage": 1,
    "event_type": "default",
    "prior_findings": [],
    "details": "Formally defaulted, 127 DPD, collateral coverage ratio 62.4%, uncooperative owner.",
}


@pytest.mark.parametrize("dept", list(PROFILES))
def test_mock_reports_are_schema_valid_and_in_mandate(dept: str) -> None:
    report = AgentReport.model_validate(build_report(dept, CTX))
    assert report.action_type in PROFILES[dept].allowed_actions
    assert report.risk_level == "critical"


def test_mock_is_deterministic() -> None:
    assert build_report("DIR_RISQUE", CTX) == build_report("DIR_RISQUE", CTX)


@pytest.mark.parametrize("event_type", list(EventType))
def test_every_event_type_routes(event_type: EventType) -> None:
    stages = route(event_type, CustomerProfile("GGEI", "Sfax", 12e6, 2))
    flat = [d for s in stages for d in s]
    assert flat and len(flat) == len(set(flat))
    assert all(d in PROFILES for d in flat)


def test_routing_minimises_departments() -> None:
    small = route(EventType.EARLY_WARNING, CustomerProfile("TPME", "Tunis", 4e5, 1))
    flat = [d for s in small for d in s]
    assert DepartmentId.SFAX not in flat and DepartmentId.GGEI not in flat and DepartmentId.ALM not in flat
    assert DepartmentId.RECOUVREMENT in [
        d for s in route(EventType.DEFAULT, CustomerProfile("GGEI", "Sfax", 1e7, 2)) for d in s
    ]


def test_out_of_mandate_action_rejected() -> None:
    raw = json.dumps({**build_report("DIR_RISQUE", CTX), "action_type": "recovery_procedure"})
    with pytest.raises(ValueError):
        parse_report(raw, PROFILES["DIR_RISQUE"])


class _Broken:
    name = "broken"

    def complete(self, request: LLMRequest) -> str:
        return "Sorry, I cannot produce JSON today"


def test_llm_failure_is_flagged_not_hidden() -> None:
    outcome = AnalysisAgent("DIR_DATA", _Broken()).analyze(CTX)
    assert outcome.report is None and outcome.error


def test_prompt_wraps_untrusted_data() -> None:
    from sentinels.agents.analysis.agent import build_user_prompt

    assert "<event_data>" in build_user_prompt(CTX)


def test_groq_provider_parses_and_retries() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503)
        assert request.headers["authorization"] == "Bearer gsk_RoutingTestKey0123456789"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": 1}'}}]})

    p = GroqProvider("gsk_RoutingTestKey0123456789", "m", "https://example.test", 5, 1)
    p._client = httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
        headers={"Authorization": "Bearer gsk_RoutingTestKey0123456789"},
    )
    import sentinels.agents.llm.groq as g

    g.time.sleep = lambda _: None  # type: ignore[assignment]
    assert p.complete(LLMRequest("DIR_RISQUE", "s", "u", {})) == '{"ok": 1}'


def test_groq_requires_key() -> None:
    with pytest.raises(LLMError):
        GroqProvider("", "m", "https://x", 1, 0)


def test_mock_provider_name() -> None:
    assert MockProvider().name == "mock"
