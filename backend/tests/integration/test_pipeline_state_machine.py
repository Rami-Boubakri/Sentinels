from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from sentinels.models import Customer
from tests.conftest import SCENARIOS, submit


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s[1] + ":" + s[0] for s in SCENARIOS])
def test_demo_scenarios_end_to_end(client, auth, scenario) -> None:  # type: ignore[no-untyped-def]
    cust, et, details = scenario
    r = submit(client, auth("operator"), cust, et, details)
    assert r.status_code == 202, r.text
    t = client.get(f"/api/v1/tickets/{r.json()['ticket_id']}", headers=auth("admin")).json()
    assert t["status"] == "awaiting_review"
    assert t["reports"] and all(rep["status"] == "pending_review" for rep in t["reports"])
    assert all(rep["risk_level"] in {"low", "medium", "high", "critical"} for rep in t["reports"])
    for rep in t["reports"]:
        a = client.post(f"/api/v1/reports/{rep['id']}/approve", headers=auth("admin"), json={"comment": "ok"})
        assert a.status_code == 200, a.text
        assert a.json()["status"] in {"executed", "blocked"}
    t = client.get(f"/api/v1/tickets/{t['id']}", headers=auth("admin")).json()
    assert t["status"] == "closed"


def _first_report(client, auth, dept: str = "DIR_RISQUE"):  # type: ignore[no-untyped-def]
    cust, et, details = SCENARIOS[1]
    tid = submit(client, auth("operator"), cust, et, details).json()["ticket_id"]
    t = client.get(f"/api/v1/tickets/{tid}", headers=auth("admin")).json()
    return next(r for r in t["reports"] if r["department_id"] == dept)


def test_double_validation_impossible(client, auth) -> None:  # type: ignore[no-untyped-def]
    rep = _first_report(client, auth)
    h = auth("risque")
    with ThreadPoolExecutor(4) as pool:
        codes = list(
            pool.map(
                lambda _: client.post(f"/api/v1/reports/{rep['id']}/approve", headers=h, json={}).status_code,
                range(4),
            )
        )
    assert codes.count(200) == 1 and codes.count(409) == 3
    full = client.get(f"/api/v1/reports/{rep['id']}", headers=h).json()
    assert len(full["actions"]) == 1


def test_reject_triggers_reanalysis(client, auth) -> None:  # type: ignore[no-untyped-def]
    rep = _first_report(client, auth, "DIR_GARANTIES")
    h = auth("garanties")
    assert (
        client.post(
            f"/api/v1/reports/{rep['id']}/reject", headers=h, json={"reason": "check values"}
        ).status_code
        == 202
    )
    after = client.get(f"/api/v1/reports/{rep['id']}", headers=h).json()
    assert after["status"] == "pending_review" and after["version"] == 2
    assert client.post(f"/api/v1/reports/{rep['id']}/retry", headers=h).status_code == 409


def test_edit_then_guardrail_blocks(client, auth, db) -> None:  # type: ignore[no-untyped-def]
    rep = _first_report(client, auth, "DIR_RISQUE")
    h = auth("risque")
    content = {
        **rep["content"],
        "action_type": "reclassify_stage",
        "parameters": {"target_stage": 1},
        "risk_level": "low",
        "confidence": 0.9,
    }
    customer_stage = db.get(Customer, "CUST-SAM-003").risk_stage
    edited = client.patch(f"/api/v1/reports/{rep['id']}", headers=h, json={"content": content})
    assert edited.status_code == 200 and edited.json()["human_edited"]
    action = client.post(f"/api/v1/reports/{rep['id']}/approve", headers=h, json={}).json()
    if customer_stage > 1:
        assert action["status"] == "blocked"
        assert any("committee" in v for v in action["guardrail_violations"])
    bad = {**content, "action_type": "recovery_procedure"}
    assert client.patch(f"/api/v1/reports/{rep['id']}", headers=h, json={"content": bad}).status_code == 409


def test_execution_changes_customer(client, auth, db) -> None:  # type: ignore[no-untyped-def]
    cust, et, details = SCENARIOS[3]
    tid = submit(client, auth("operator"), cust, et, details).json()["ticket_id"]
    t = client.get(f"/api/v1/tickets/{tid}", headers=auth("admin")).json()
    data = next(r for r in t["reports"] if r["department_id"] == "DIR_DATA")
    assert data["action_type"] == "flag_anomaly"
    a = client.post(f"/api/v1/reports/{data['id']}/approve", headers=auth("data"), json={}).json()
    assert a["status"] == "executed"
    db.expire_all()
    assert db.get(Customer, cust).on_watchlist is True


def test_dashboards_have_real_numbers(client, auth) -> None:  # type: ignore[no-untyped-def]
    u = client.get("/api/v1/dashboards/unified", headers=auth("admin")).json()
    assert u["tickets"]["total"] >= 1 and u["reports"]["total"] >= 1
    d = client.get("/api/v1/dashboards/department/DIR_RISQUE", headers=auth("risque")).json()
    assert d["reports"]["total"] >= 1


def test_unknown_customer_rejected(client, auth) -> None:  # type: ignore[no-untyped-def]
    assert submit(client, auth("operator"), "CUST-NOP-999", "early_warning", "x" * 40).status_code == 404


def test_retry_analysis_failed_report_with_rbac_and_audit(client, auth, db) -> None:  # type: ignore[no-untyped-def]
    from sentinels.domain import ReportStatus
    from sentinels.models import AuditLog, Report

    rep = _first_report(client, auth, "DIR_RISQUE")
    row = db.get(Report, rep["id"])
    assert row is not None
    row.status = ReportStatus.ANALYSIS_FAILED
    row.llm_error = "LLMError: Groq completion failed: HTTP 429"
    db.commit()

    # Wrong department cannot see/retry; auditor/operator cannot act
    assert client.post(f"/api/v1/reports/{rep['id']}/retry", headers=auth("garanties")).status_code == 404
    assert client.post(f"/api/v1/reports/{rep['id']}/retry", headers=auth("auditor")).status_code == 403
    assert client.post(f"/api/v1/reports/{rep['id']}/retry", headers=auth("operator")).status_code == 403

    # Matching department worker can re-run analysis
    res = client.post(f"/api/v1/reports/{rep['id']}/retry", headers=auth("risque"))
    assert res.status_code == 202, res.text
    assert res.json() == {"status": "reanalyzing", "report_id": rep["id"]}

    after = client.get(f"/api/v1/reports/{rep['id']}", headers=auth("risque")).json()
    assert after["status"] == "pending_review"
    assert after["llm_error"] is None
    assert after["version"] == 2

    retry_audit = (
        db.query(AuditLog)
        .filter(AuditLog.event_type == "report_retry", AuditLog.entity_id == str(rep["id"]))
        .first()
    )
    assert retry_audit is not None
    assert retry_audit.actor == "risque"


def test_health_reports_version_provider_and_model(client) -> None:  # type: ignore[no-untyped-def]
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["version"] == "1.0.0"
    assert body["llm_provider"] == "mock"
    assert body["llm_model"] == "mock"


def test_all_failed_reports_mark_ticket_failed_until_recovered(
    client, auth, db, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    from sentinels.agents.llm.base import LLMError, LLMRequest
    from sentinels.agents.llm.mock import MockProvider

    class AlwaysFailingProvider:
        name = "groq"

        def complete(self, _request: LLMRequest) -> str:
            raise LLMError("Groq completion failed: HTTP 400 (json_validate_failed: bad json)")

    monkeypatch.setattr("sentinels.orchestrator.pipeline.get_provider", lambda: AlwaysFailingProvider())
    res = submit(
        client,
        auth("operator"),
        "CUST-GFE-006",
        "early_warning",
        "Rating downgraded from BB to B- after Q3; DSCR fell below the 1.1 covenant.",
    )
    assert res.status_code == 202, res.text
    ticket_id = res.json()["ticket_id"]

    tkt = client.get(f"/api/v1/tickets/{ticket_id}", headers=auth("admin")).json()
    assert tkt["status"] == "failed"
    assert len(tkt["reports"]) >= 1
    assert all(r["status"] == "analysis_failed" for r in tkt["reports"])
    assert all("json_validate_failed" in (r["llm_error"] or "") for r in tkt["reports"])

    # Cannot approve a failed report
    first_rep = tkt["reports"][0]
    assert (
        client.post(f"/api/v1/reports/{first_rep['id']}/approve", headers=auth("admin"), json={}).status_code
        == 409
    )

    # Retrying while provider still fails keeps ticket status = failed
    assert client.post(f"/api/v1/reports/{first_rep['id']}/retry", headers=auth("admin")).status_code == 202
    tkt_still_failed = client.get(f"/api/v1/tickets/{ticket_id}", headers=auth("admin")).json()
    assert tkt_still_failed["status"] == "failed"

    # Once provider recovers, retrying a failed report moves ticket to awaiting_review
    monkeypatch.setattr("sentinels.orchestrator.pipeline.get_provider", lambda: MockProvider())
    assert client.post(f"/api/v1/reports/{first_rep['id']}/retry", headers=auth("admin")).status_code == 202
    tkt_recovered = client.get(f"/api/v1/tickets/{ticket_id}", headers=auth("admin")).json()
    assert tkt_recovered["status"] == "awaiting_review"
