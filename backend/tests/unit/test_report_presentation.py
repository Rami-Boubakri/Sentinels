"""Parameter normalisation, guardrail-block wording and audit event labels."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from sentinels.agents.execution.executor import BLOCKED_SUMMARY, display_summary
from sentinels.domain import ActionType
from sentinels.schemas.agent import ACTION_PARAMETER_KEYS, AgentReport, normalize_report_content
from sentinels.schemas.api import ActionOut, ReportOut
from sentinels.services.exports import AUDIT_EVENT_LABELS, audit_event_label, dossier_html

SRC = Path(__file__).resolve().parents[2] / "src" / "sentinels"
FRONTEND_LABELS = Path(__file__).resolve().parents[3] / "frontend" / "src" / "lib" / "audit-labels.ts"

GROQ_COLLATERAL = {
    "target_stage": 1,
    "provisioning_rate": 1,
    "credit_limit_change_pct": 0,
    "moratorium_months": 0,
    "rate_reduction_points": 0,
    "collateral_coverage_target": 150,
}


def _report(action_type: str, parameters: dict) -> dict:  # type: ignore[type-arg]
    return {
        "analysis": "Collateral coverage is below the policy threshold for this exposure.",
        "proposed_action": "Request a collateral top-up to restore coverage.",
        "action_type": action_type,
        "parameters": parameters,
        "confidence": 0.85,
        "risk_level": "high",
        "key_factors": [],
    }


def test_agent_report_clears_parameters_irrelevant_to_action() -> None:
    report = AgentReport.model_validate(_report("update_collateral", GROQ_COLLATERAL))
    dumped = report.model_dump(mode="json")["parameters"]
    assert dumped["collateral_coverage_target"] == 150
    assert all(dumped[k] is None for k in GROQ_COLLATERAL if k != "collateral_coverage_target")


EXPECTED = {
    "reclassify_stage": {"target_stage"},
    "update_provisioning": {"provisioning_rate"},
    "adjust_credit_limit": {"credit_limit_change_pct"},
    "restructuring_offer": {"moratorium_months", "rate_reduction_points"},
    "update_collateral": {"collateral_coverage_target"},
    "flag_anomaly": set(),
    "field_visit": set(),
    "recovery_procedure": set(),
    "regulatory_report": set(),
    "monitor": set(),
    "no_action": set(),
}


FULL = {
    "target_stage": 2,
    "provisioning_rate": 30,
    "credit_limit_change_pct": -10,
    "moratorium_months": 6,
    "rate_reduction_points": 1,
    "collateral_coverage_target": 120,
}


@pytest.mark.parametrize("action_type", [a.value for a in ActionType])
def test_every_action_type_keeps_only_its_guardrail_parameters(action_type: str) -> None:
    report = AgentReport.model_validate(_report(action_type, FULL))
    kept = {k for k, v in report.parameters.model_dump().items() if v is not None}
    assert kept == EXPECTED[action_type]
    assert set(ACTION_PARAMETER_KEYS.get(ActionType(action_type), ())) == EXPECTED[action_type]


def test_restructuring_keeps_moratorium_for_guardrails() -> None:
    report = AgentReport.model_validate(
        _report("restructuring_offer", {**GROQ_COLLATERAL, "moratorium_months": 18})
    )
    assert report.parameters.moratorium_months == 18
    assert report.parameters.collateral_coverage_target is None


def test_normalize_report_content_cleans_legacy_rows_without_mutating_them() -> None:
    stored = _report("update_collateral", dict(GROQ_COLLATERAL))
    cleaned = normalize_report_content(stored)
    assert cleaned["parameters"]["collateral_coverage_target"] == 150
    assert cleaned["parameters"]["target_stage"] is None
    assert stored["parameters"]["target_stage"] == 1
    assert normalize_report_content({}) == {}
    assert normalize_report_content({"analysis": "x"}) == {"analysis": "x"}
    unknown = normalize_report_content(_report("not_an_action", dict(GROQ_COLLATERAL)))
    assert all(v is None for v in unknown["parameters"].values())


def test_report_out_returns_relevant_parameters_only() -> None:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    out = ReportOut.model_validate(
        {
            "id": 1,
            "ticket_id": 1,
            "department_id": "DIR_GARANTIES",
            "status": "pending_review",
            "content": _report("update_collateral", dict(GROQ_COLLATERAL)),
            "risk_level": "high",
            "confidence": 0.85,
            "action_type": "update_collateral",
            "llm_provider": "groq",
            "llm_error": None,
            "human_edited": False,
            "version": 1,
            "reviewed_by": None,
            "created_at": now,
            "updated_at": now,
        }
    )
    shown = {k: v for k, v in out.content["parameters"].items() if v is not None}
    assert shown == {"collateral_coverage_target": 150}


def test_legacy_blocked_summary_is_displayed_as_blocked_by_guardrails() -> None:
    from datetime import UTC, datetime

    assert display_summary("Blocked by execution guardrails") == "Blocked by guardrails"
    assert display_summary("Provisioning set to 30% of exposure") == "Provisioning set to 30% of exposure"
    assert BLOCKED_SUMMARY == "Blocked by guardrails"
    action = ActionOut.model_validate(
        {
            "id": 1,
            "action_type": "restructuring_offer",
            "status": "blocked",
            "summary": "Blocked by execution guardrails",
            "changes": {},
            "guardrail_violations": ["moratorium longer than 12 months requires committee approval"],
            "approved_by": "ggei",
            "created_at": datetime.now(UTC),
        }
    )
    assert action.summary == "Blocked by guardrails"


def _emitted_event_types() -> set[str]:
    found: set[str] = set()
    for path in SRC.rglob("*.py"):
        text = path.read_text()
        for match in re.finditer(r"audit\.record\(\s*db,\s*([^,]+(?:if [^,]+)?),", text):
            found.update(re.findall(r'"([a-z_.]+)"', match.group(1)))
        if path.name == "synthetic.py":
            found.update(re.findall(r'"event_type": "([a-z_.]+)"', text))
    return found


def test_every_emitted_audit_event_has_a_label() -> None:
    emitted = _emitted_event_types()
    assert {"auth.logout", "login_failed", "auth.account_locked", "ticket.created"} <= emitted
    assert emitted <= set(AUDIT_EVENT_LABELS), emitted - set(AUDIT_EVENT_LABELS)


def test_audit_labels_are_sentence_case_without_namespaces() -> None:
    for key, label in AUDIT_EVENT_LABELS.items():
        assert "." not in label and "_" not in label, key
        assert label[0].isupper(), key
    assert audit_event_label("auth.logout") == "Logout"
    assert audit_event_label("auth.password_changed") == "Auth password changed"
    assert audit_event_label("custom_event") == "Custom event"
    assert audit_event_label(None) == ""


def test_frontend_audit_labels_match_backend() -> None:
    if not FRONTEND_LABELS.exists():
        pytest.skip("frontend sources not available")
    text = FRONTEND_LABELS.read_text()
    block = text.split("AUDIT_EVENT_LABELS: Record<string, string> = {", 1)[1].split("};", 1)[0]
    pairs = dict(re.findall(r'^\s*"?([\w.]+)"?:\s*"([^"]+)",', block, re.MULTILINE))
    assert pairs == AUDIT_EVENT_LABELS


def test_dossier_html_labels_blocked_actions_and_audit_events() -> None:
    dossier = {
        "ticket": {
            "id": 181,
            "customer_id": "CUST-GFE-006",
            "event_type": "early_warning",
            "status": "blocked",
            "target_departments": [],
            "created_by": "operator",
            "created_at": "2026-12-29T10:00:00+00:00",
            "source": "demo",
            "details": "Rating downgraded.",
        },
        "customer": None,
        "reports": [],
        "actions": [
            {
                "department_id": "DIR_GGEI",
                "action_type": "restructuring_offer",
                "status": "blocked",
                "summary": display_summary("Blocked by execution guardrails"),
                "guardrail_violations": ["moratorium longer than 12 months requires committee approval"],
                "approved_by": "ggei",
                "created_at": "2026-12-29T10:05:00+00:00",
            },
            {
                "department_id": "DIR_RISQUE",
                "action_type": "reclassify_stage",
                "status": "executed",
                "summary": "Risk classification updated to IFRS 9 Stage 2",
                "guardrail_violations": [],
                "approved_by": "risque",
                "created_at": "2026-12-29T10:04:00+00:00",
            },
        ],
        "audit_entries": [
            {
                "id": 1,
                "created_at": "2026-12-29T10:06:00+00:00",
                "event_type": "auth.logout",
                "actor": "ggei",
                "actor_role": "department_worker",
                "hash": "abc",
            }
        ],
        "chain_verification": {"valid": True, "checked": 1, "head_hash": "abc", "hmac_checked": True},
        "generated_at": "2026-12-29T10:07:00+00:00",
        "generated_by": {"username": "auditor", "role": "auditor"},
        "dossier_sha256": "00",
        "application_version": "1.0.0",
    }
    html = dossier_html(dossier)
    assert "Blocked by execution guardrails" not in html
    assert "Blocked by guardrails" in html
    assert "Requested by ggei" in html
    assert "Approved by risque" in html
    assert "<th>Reviewed by</th>" in html
    assert "Auth.logout" not in html and ">Logout<" in html
