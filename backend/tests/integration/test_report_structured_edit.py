"""Human review edits of action_type and structured parameters, followed by guardrail evaluation."""

from __future__ import annotations

from typing import Any

from sentinels.models import AuditLog, Customer, Report
from tests.conftest import submit

GFE_EVENT = "Rating downgraded from BB to B- after Q3; DSCR fell below the 1.1 covenant; exposure is large."


def _gfe_report(client, auth, department_id: str) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    tid = submit(client, auth("operator"), "CUST-GFE-006", "early_warning", GFE_EVENT).json()["ticket_id"]
    ticket = client.get(f"/api/v1/tickets/{tid}", headers=auth("admin")).json()
    return next(r for r in ticket["reports"] if r["department_id"] == department_id)


def _edit(client, headers, report: dict[str, Any], **changes: Any):  # type: ignore[no-untyped-def]
    content = {**report["content"], **changes}
    return client.patch(f"/api/v1/reports/{report['id']}", headers=headers, json={"content": content})


def _approve(client, headers, report_id: int) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    r = client.post(f"/api/v1/reports/{report_id}/approve", headers=headers, json={})
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_gfe_event_routes_to_ggei(client, auth) -> None:  # type: ignore[no-untyped-def]
    rep = _gfe_report(client, auth, "DIR_GGEI")
    assert rep["status"] == "pending_review"


def test_edit_restructuring_moratorium_18_is_blocked(client, auth, db) -> None:  # type: ignore[no-untyped-def]
    rep = _gfe_report(client, auth, "DIR_GGEI")
    h = auth("ggei")
    edited = _edit(
        client,
        h,
        rep,
        action_type="restructuring_offer",
        parameters={"moratorium_months": 18, "rate_reduction_points": 1.5},
        confidence=90,  # UI sends percentages; the schema normalises to 0-1
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["human_edited"] is True
    assert body["version"] == rep["version"] + 1
    assert body["action_type"] == "restructuring_offer"
    assert body["content"]["action_type"] == "restructuring_offer"
    assert body["content"]["parameters"]["moratorium_months"] == 18
    assert body["confidence"] == 0.9

    db.expire_all()
    stored = db.get(Report, rep["id"])
    assert stored.content["parameters"]["moratorium_months"] == 18
    assert stored.action_type == "restructuring_offer"
    entry = (
        db.query(AuditLog)
        .filter(AuditLog.event_type == "report_modified", AuditLog.entity_id == str(rep["id"]))
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert entry is not None and entry.actor == "ggei"
    assert entry.details["after"]["parameters"]["moratorium_months"] == 18
    assert entry.details["after"]["action_type"] == "restructuring_offer"

    action = _approve(client, h, rep["id"])
    assert action["status"] == "blocked"
    assert "moratorium longer than 12 months requires committee approval" in action["guardrail_violations"]
    after = client.get(f"/api/v1/reports/{rep['id']}", headers=h).json()
    assert after["status"] == "blocked"


def test_edit_restructuring_compliant_moratorium_executes(client, auth) -> None:  # type: ignore[no-untyped-def]
    rep = _gfe_report(client, auth, "DIR_GGEI")
    h = auth("ggei")
    edited = _edit(
        client,
        h,
        rep,
        action_type="restructuring_offer",
        parameters={"moratorium_months": 6, "rate_reduction_points": 1.5},
        confidence=0.9,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["content"]["parameters"]["moratorium_months"] == 6
    action = _approve(client, h, rep["id"])
    assert action["status"] == "executed", action
    assert action["summary"] == "Restructuring offer issued (6-month moratorium)"


def test_edit_stage_downgrade_is_blocked(client, auth, db) -> None:  # type: ignore[no-untyped-def]
    rep = _gfe_report(client, auth, "DIR_RISQUE")
    customer = db.get(Customer, "CUST-GFE-006")
    customer.risk_stage = 2
    db.commit()
    h = auth("risque")
    edited = _edit(
        client, h, rep, action_type="reclassify_stage", parameters={"target_stage": 1}, confidence=0.9
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["content"]["parameters"]["target_stage"] == 1
    assert edited.json()["human_edited"] is True
    action = _approve(client, h, rep["id"])
    assert action["status"] == "blocked"
    assert (
        "stage upgrades (risk reduction) require credit committee approval" in action["guardrail_violations"]
    )
    db.expire_all()
    assert db.get(Customer, "CUST-GFE-006").risk_stage == 2


def test_edit_stage_compliant_target_executes(client, auth, db) -> None:  # type: ignore[no-untyped-def]
    rep = _gfe_report(client, auth, "DIR_RISQUE")
    customer = db.get(Customer, "CUST-GFE-006")
    customer.risk_stage = 2
    db.commit()
    h = auth("risque")
    edited = _edit(
        client, h, rep, action_type="reclassify_stage", parameters={"target_stage": 3}, confidence=0.9
    )
    assert edited.status_code == 200, edited.text
    action = _approve(client, h, rep["id"])
    assert action["status"] == "executed", action
    db.expire_all()
    assert db.get(Customer, "CUST-GFE-006").risk_stage == 3


def test_edit_rejects_out_of_range_and_unknown_parameters(client, auth) -> None:  # type: ignore[no-untyped-def]
    rep = _gfe_report(client, auth, "DIR_GGEI")
    h = auth("ggei")
    too_long = _edit(client, h, rep, action_type="restructuring_offer", parameters={"moratorium_months": 48})
    assert too_long.status_code == 422
    unknown = _edit(client, h, rep, action_type="restructuring_offer", parameters={"moratorium": 18})
    assert unknown.status_code == 422
    outside = _edit(client, h, rep, action_type="reclassify_stage", parameters={"target_stage": 2})
    assert outside.status_code == 422


def test_garanties_user_can_sign_in(client) -> None:  # type: ignore[no-untyped-def]
    r = client.post("/api/v1/auth/token", data={"username": "garanties", "password": "Test-Passw0rd!"})
    assert r.status_code == 200, r.text


def test_legacy_stored_parameters_and_blocked_summary_are_cleaned_on_read(client, auth, db) -> None:  # type: ignore[no-untyped-def]
    """Rows written before parameter normalisation still display only the relevant parameters."""
    from sentinels.models import Action

    rep = _gfe_report(client, auth, "DIR_GARANTIES")
    stored = db.get(Report, rep["id"])
    legacy = {
        "target_stage": 1,
        "provisioning_rate": 1,
        "credit_limit_change_pct": 0,
        "moratorium_months": 0,
        "rate_reduction_points": 0,
        "collateral_coverage_target": 150,
    }
    stored.content = {**stored.content, "action_type": "update_collateral", "parameters": legacy}
    stored.action_type = "update_collateral"
    db.commit()

    ticket = client.get(f"/api/v1/tickets/{stored.ticket_id}", headers=auth("admin")).json()
    shown = next(r for r in ticket["reports"] if r["id"] == rep["id"])["content"]["parameters"]
    assert {k: v for k, v in shown.items() if v is not None} == {"collateral_coverage_target": 150}
    single = client.get(f"/api/v1/reports/{rep['id']}", headers=auth("admin")).json()
    assert single["content"]["parameters"]["moratorium_months"] is None

    dossier = client.get(f"/api/v1/tickets/{stored.ticket_id}/export?format=json", headers=auth("auditor"))
    assert dossier.status_code == 200, dossier.text
    exported = next(r for r in dossier.json()["reports"] if r["id"] == rep["id"])
    assert exported["content"]["parameters"]["target_stage"] is None

    db.expire_all()
    assert db.get(Report, rep["id"]).content["parameters"]["target_stage"] == 1  # stored row untouched

    approved = _approve(client, auth("garanties"), rep["id"])
    assert approved["status"] == "executed", approved
    action = db.query(Action).filter(Action.report_id == rep["id"]).one()
    action.status = "blocked"
    action.summary = "Blocked by execution guardrails"
    db.commit()
    ticket = client.get(f"/api/v1/tickets/{stored.ticket_id}", headers=auth("admin")).json()
    shown_action = next(r for r in ticket["reports"] if r["id"] == rep["id"])["actions"][0]
    assert shown_action["summary"] == "Blocked by guardrails"
    customer = client.get("/api/v1/customers/CUST-GFE-006", headers=auth("admin")).json()
    assert all(a["summary"] != "Blocked by execution guardrails" for a in customer["actions"])
    html = client.get(f"/api/v1/tickets/{stored.ticket_id}/export?format=html", headers=auth("auditor")).text
    assert "Blocked by execution guardrails" not in html
    assert "Requested by garanties" in html
