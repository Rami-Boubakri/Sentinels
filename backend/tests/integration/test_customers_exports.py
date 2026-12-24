from __future__ import annotations

import csv
import hashlib
import io
import json

import pytest
from fastapi.testclient import TestClient

from sentinels.models import AuditLog, Customer
from sentinels.services import customers as csvc
from sentinels.services import exports
from tests.conftest import SCENARIOS, submit

# ---------------------------------------------------------------- unit


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2 missed installments at 45 DPD, turnover down", 45),
        ("Current DPD: 127 days.", 127),
        ("loan TND 22M, Stage 1, DPD 0", 0),
        ("90 days past due", 90),
        ("dpd=12", 12),
        ("no delinquency mentioned", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_dpd(text: str | None, expected: int | None) -> None:
    assert csvc.parse_dpd(text) == expected


def test_coverage_pct_is_safe() -> None:
    assert csvc.coverage_pct(9_000_000, 12_000_000) == 75.0
    assert csvc.coverage_pct(100, 0) is None
    assert csvc.coverage_pct(100, None) is None
    assert csvc.coverage_pct(None, 200) == 0.0


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=SUM(A1:A2)", "'=SUM(A1:A2)"),
        ("+1", "'+1"),
        ("-2+3", "'-2+3"),
        ("@cmd", "'@cmd"),
        ("\tTAB", "'\tTAB"),
        ("\rCR", "'\rCR"),
        ("\nLF", "'\nLF"),
        ('  =HYPERLINK("http://x")', '\'  =HYPERLINK("http://x")'),
        ("normal text", "normal text"),
        ("admin", "admin"),
        (None, ""),
        (12, "12"),
        ({"b": 1, "a": "=x"}, '{"a":"=x","b":1}'),
    ],
)
def test_csv_safe_neutralises_formulas(value: object, expected: str) -> None:
    assert exports.csv_safe(value) == expected


def test_sha256_is_canonical() -> None:
    a = exports.sha256_of([{"b": 1, "a": "é"}])
    b = hashlib.sha256('[{"a":"é","b":1}]'.encode()).hexdigest()
    assert a == b


def test_dossier_html_escapes_every_dynamic_field() -> None:
    payload = '<script>alert(1)</script>"><img src=x onerror=alert(2)>'
    dossier = {
        "generated_at": "2026-01-01T00:00:00+00:00",
        "generated_by": {"username": payload, "role": "admin"},
        "application_version": "1.0.0",
        "ticket": {
            "id": 1,
            "event_type": "default",
            "status": "closed",
            "created_by": payload,
            "created_at": None,
            "source": payload,
            "target_departments": [payload],
            "details": payload,
        },
        "customer": {"name": payload, "id": "C1", "on_watchlist": True, "collateral_coverage_pct": None},
        "reports": [
            {
                "department_id": payload,
                "status": "executed",
                "risk_level": None,
                "action_type": None,
                "content": {"analysis": payload},
                "version": 1,
                "human_edited": True,
                "reviewed_by": payload,
                "updated_at": None,
            }
        ],
        "actions": [
            {
                "department_id": "D",
                "action_type": "monitor",
                "status": "blocked",
                "summary": payload,
                "guardrail_violations": [payload],
                "approved_by": payload,
                "created_at": None,
            }
        ],
        "audit_entries": [
            {
                "id": 1,
                "created_at": None,
                "event_type": payload,
                "actor": payload,
                "actor_role": "x",
                "hash": payload,
            }
        ],
        "chain_verification": {"valid": False, "checked": 1, "hmac_checked": True, "head_hash": payload},
        "dossier_sha256": "abc",
    }
    out = exports.dossier_html(dossier)
    assert "<script>" not in out
    assert "<img" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "<style>" in out and "@media print" in out
    assert "http://" not in out and "https://" not in out
    assert "INVALID" in out

    dossier["customer"] = None
    dossier["reports"] = []
    dossier["actions"] = []
    dossier["audit_entries"] = []
    empty = exports.dossier_html(dossier)
    assert "No customer record linked." in empty
    assert "No execution actions recorded." in empty


# ---------------------------------------------------------------- helpers


def _ensure_ticket(client: TestClient, auth, idx: int = 0) -> int:  # type: ignore[no-untyped-def]
    cust, et, details = SCENARIOS[idx]
    r = submit(client, auth("operator"), cust, et, details)
    assert r.status_code == 202, r.text
    return int(r.json()["ticket_id"])


# ---------------------------------------------------------------- customers


def test_customer_list_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/customers").status_code == 401
    assert client.get("/api/v1/customers/analytics/summary").status_code == 401
    assert client.get("/api/v1/customers/CUST-XYZ-001").status_code == 401


@pytest.mark.parametrize("user", ["admin", "operator", "auditor", "risque", "garanties"])
def test_customer_list_readable_by_every_role(client: TestClient, auth, user: str) -> None:  # type: ignore[no-untyped-def]
    r = client.get("/api/v1/customers", headers=auth(user))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] >= 7
    row = body["items"][0]
    for key in (
        "open_ticket_count",
        "total_ticket_count",
        "collateral_coverage_pct",
        "credit_limit",
        "days_past_due",
    ):
        assert key in row
    assert body["summary"]["customer_count"] == body["total"]
    assert "GGEI" in body["filters"]["segments"]


def test_customer_list_pagination_and_filters(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    h = auth("admin")
    p1 = client.get("/api/v1/customers?page=1&page_size=3", headers=h).json()
    p2 = client.get("/api/v1/customers?page=2&page_size=3", headers=h).json()
    assert len(p1["items"]) == 3 and p1["total"] == p2["total"]
    assert {c["id"] for c in p1["items"]}.isdisjoint({c["id"] for c in p2["items"]})

    by_name = client.get("/api/v1/customers?search=textiles", headers=h).json()
    assert [c["id"] for c in by_name["items"]] == ["CUST-ABC-002"]
    by_id = client.get("/api/v1/customers?search=cust-sam", headers=h).json()
    assert [c["id"] for c in by_id["items"]] == ["CUST-SAM-003"]
    wildcard = client.get("/api/v1/customers?search=%25", headers=h).json()
    assert wildcard["total"] == 0

    seg = client.get("/api/v1/customers?segment=tpme", headers=h).json()
    assert seg["items"] and all(c["segment"] == "TPME" for c in seg["items"])
    reg = client.get("/api/v1/customers?region=tunis", headers=h).json()
    assert reg["items"] and all(c["region"] == "Tunis" for c in reg["items"])
    st = client.get("/api/v1/customers?ifrs9_stage=2", headers=h).json()
    st2 = client.get("/api/v1/customers?stage=2", headers=h).json()
    assert st["total"] == st2["total"] >= 2 and all(c["risk_stage"] == 2 for c in st["items"])
    big = client.get("/api/v1/customers?min_exposure=10000000", headers=h).json()
    assert big["items"] and all(c["loan_size"] >= 10_000_000 for c in big["items"])
    assert big["summary"]["customer_count"] == big["total"]


@pytest.mark.parametrize(
    "qs",
    [
        "page=0",
        "page_size=0",
        "page_size=101",
        "stage=4",
        "stage=0",
        "ifrs9_stage=9",
        "min_exposure=-1",
        "search=" + "a" * 101,
    ],
)
def test_customer_list_rejects_invalid_filters(client: TestClient, auth, qs: str) -> None:  # type: ignore[no-untyped-def]
    assert client.get(f"/api/v1/customers?{qs}", headers=auth("admin")).status_code == 422


def test_customer_list_conflicting_stage_aliases_return_empty(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    r = client.get("/api/v1/customers?stage=1&ifrs9_stage=2", headers=auth("admin"))
    assert r.status_code == 200 and r.json()["total"] == 0 and r.json()["items"] == []


def test_customer_coverage_zero_exposure(client: TestClient, auth, db) -> None:  # type: ignore[no-untyped-def]
    db.add(
        Customer(id="CUST-ZERO-900", name="Zero Exposure Co", segment="TPME", region="Sfax", loan_size=0.0)
    )
    db.commit()
    try:
        body = client.get("/api/v1/customers?search=CUST-ZERO-900", headers=auth("admin")).json()
        assert body["items"][0]["collateral_coverage_pct"] is None
        detail = client.get("/api/v1/customers/CUST-ZERO-900", headers=auth("admin")).json()
        assert detail["customer"]["collateral_coverage_ratio"] is None
        assert detail["tickets"] == [] and detail["reports"] == [] and detail["actions"] == []
    finally:
        db.query(Customer).filter(Customer.id == "CUST-ZERO-900").delete()
        db.commit()


def test_analytics_summary(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    _ensure_ticket(client, auth, 1)
    r = client.get("/api/v1/customers/analytics/summary", headers=auth("auditor"))
    assert r.status_code == 200
    body = r.json()
    total = body["portfolio"]["customer_count"]
    assert sum(g["customer_count"] for g in body["by_stage"]) == total
    assert sum(g["customer_count"] for g in body["by_segment"]) == total
    assert sum(g["customer_count"] for g in body["by_region"]) == total
    assert [g["key"] for g in body["by_stage"]] == sorted(g["key"] for g in body["by_stage"])
    for g in body["by_segment"]:
        for key in ("total_exposure", "total_collateral", "average_days_past_due", "open_ticket_count"):
            assert key in g
    sam = next(g for g in body["by_stage"] if g["key"] == 2)
    assert sam["average_days_past_due"] is not None
    assert body["portfolio"]["watchlist_share_pct"] is not None


def test_customer_360_detail(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    tid = _ensure_ticket(client, auth, 1)
    t = client.get(f"/api/v1/tickets/{tid}", headers=auth("admin")).json()
    rep = next(r for r in t["reports"] if r["status"] == "pending_review")
    assert (
        client.post(f"/api/v1/reports/{rep['id']}/approve", headers=auth("admin"), json={}).status_code == 200
    )

    r = client.get("/api/v1/customers/CUST-SAM-003", headers=auth("admin"))
    assert r.status_code == 200
    d = r.json()
    c = d["customer"]
    assert c["id"] == "CUST-SAM-003"
    assert c["collateral_coverage_ratio"] == round(c["collateral_value"] / c["loan_size"], 4)
    assert c["days_past_due"] == 127
    assert any(x["id"] == tid and x["event_type"] == "default" for x in d["tickets"])
    assert d["reports"] and all({"risk_level", "status", "department_id"} <= set(x) for x in d["reports"])
    assert d["actions"] and all(a["status"] in {"executed", "blocked"} for a in d["actions"])


def test_customer_360_department_scope(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    tid = _ensure_ticket(client, auth, 0)
    t = client.get(f"/api/v1/tickets/{tid}", headers=auth("admin")).json()
    targets = set(t["target_departments"])
    users = {
        "risque": "DIR_RISQUE",
        "ggei": "DIR_GGEI",
        "data": "DIR_DATA",
        "sfax": "DIR_SFAX",
        "alm": "DIR_ALM",
        "garanties": "DIR_GARANTIES",
        "recouvrement": "DIR_RECOUVREMENT",
    }
    outsider = next(u for u, d in users.items() if d not in targets)
    insider = next(u for u, d in users.items() if d in targets)
    inside = client.get("/api/v1/customers/CUST-XYZ-001", headers=auth(insider)).json()
    assert any(x["id"] == tid for x in inside["tickets"])
    assert all(r["department_id"] == users[insider] for r in inside["reports"])
    outside = client.get("/api/v1/customers/CUST-XYZ-001", headers=auth(outsider)).json()
    assert all(x["id"] != tid for x in outside["tickets"])


def test_customer_404_and_invalid_id(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    h = auth("admin")
    assert client.get("/api/v1/customers/CUST-NONE-404", headers=h).status_code == 404
    assert client.get("/api/v1/customers/" + "x" * 40, headers=h).status_code == 422
    assert client.get("/api/v1/customers/bad%20id", headers=h).status_code == 422


# ---------------------------------------------------------------- audit export


def test_audit_export_rbac(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    assert client.get("/api/v1/audit/export").status_code == 401
    for u in ("operator", "risque"):
        assert client.get("/api/v1/audit/export", headers=auth(u)).status_code == 403
        assert client.get("/api/v1/audit/export?format=csv", headers=auth(u)).status_code == 403


def test_audit_export_json_is_verifiable(client: TestClient, auth, db) -> None:  # type: ignore[no-untyped-def]
    r = client.get("/api/v1/audit/export?format=json", headers=auth("auditor"))
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="sentinels-audit-export.json"'
    assert r.headers["content-type"].startswith("application/json")
    b = r.json()
    assert b["exported_by"] == {"username": "auditor", "role": "auditor"}
    assert b["entry_count"] == len(b["entries"]) > 0
    assert b["chain_verification"]["valid"] is True
    canonical = json.dumps(b["entries"], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert b["bundle_sha256"] == hashlib.sha256(canonical.encode()).hexdigest()
    assert [e["id"] for e in b["entries"]] == sorted(e["id"] for e in b["entries"])
    db.expire_all()
    last = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    assert last.event_type == "audit.exported"
    assert last.details["format"] == "json" and last.details["entry_count"] == b["entry_count"]


def test_audit_export_filters_and_bounds(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    h = auth("admin")
    tid = _ensure_ticket(client, auth, 2)
    b = client.get(f"/api/v1/audit/export?ticket_id={tid}", headers=h).json()
    assert b["entry_count"] > 0 and all(e["ticket_id"] == tid for e in b["entries"])
    b = client.get("/api/v1/audit/export?action=ticket.exported", headers=h).json()
    small = client.get("/api/v1/audit/export?limit=2", headers=h).json()
    assert small["entry_count"] == 2 and small["truncated"] is True
    assert client.get("/api/v1/audit/export?limit=10001", headers=h).status_code == 422
    assert client.get("/api/v1/audit/export?limit=0", headers=h).status_code == 422
    assert client.get("/api/v1/audit/export?format=xml", headers=h).status_code == 422
    assert client.get("/api/v1/audit/export?ticket_id=99999999999999", headers=h).status_code == 422
    none = client.get("/api/v1/audit/export?action=does.not.exist", headers=h).json()
    assert none["entry_count"] == 0 and none["entries"] == []


def test_audit_export_csv_and_formula_injection(client: TestClient, auth, db) -> None:  # type: ignore[no-untyped-def]
    from sentinels.core import audit as audit_core

    audit_core.record(
        db,
        "test.formula",
        "test",
        '=HYPERLINK("http://evil")',
        actor="@SUM(1+1)",
        actor_role="admin",
        details={"note": "-2+3", "cmd": "+cmd|' /C calc'!A0"},
    )
    db.commit()
    r = client.get("/api/v1/audit/export?format=csv", headers=auth("admin"))
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == 'attachment; filename="sentinels-audit-export.csv"'
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == list(exports.AUDIT_CSV_COLUMNS)
    formula = next(row for row in rows if row[2] == "test.formula")
    assert formula[4].startswith("'=")
    assert formula[5].startswith("'@")
    details = json.loads(formula[9])
    assert details["note"] == "-2+3"
    for row in rows[1:]:
        for cell in row:
            assert not cell.startswith(("=", "+", "-", "@", "\t", "\r"))
    filtered = client.get(
        "/api/v1/audit/export?format=csv&action=test.formula&limit=5", headers=auth("admin")
    )
    assert len(list(csv.reader(io.StringIO(filtered.text)))) >= 2


def test_csv_export_logs_audit_event(client: TestClient, auth, db) -> None:  # type: ignore[no-untyped-def]
    client.get("/api/v1/audit/export?format=csv", headers=auth("auditor"))
    db.expire_all()
    last = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    assert last.event_type == "audit.exported" and last.details["format"] == "csv"


# ---------------------------------------------------------------- ticket export


def test_ticket_export_json_dossier(client: TestClient, auth, db) -> None:  # type: ignore[no-untyped-def]
    tid = _ensure_ticket(client, auth, 3)
    r = client.get(f"/api/v1/tickets/{tid}/export?format=json", headers=auth("operator"))
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == f'attachment; filename="sentinels-dossier-TKT-{tid:04d}.json"'
    d = r.json()
    assert d["ticket"]["id"] == tid
    assert d["customer"]["id"] == d["ticket"]["customer_id"]
    assert d["reports"] and "audit_entries" in d and "actions" in d
    assert len(d["dossier_sha256"]) == 64
    hashed = {
        k: v
        for k, v in d.items()
        if k not in {"generated_at", "generated_by", "chain_verification", "hash_algorithm", "dossier_sha256"}
    }
    hashed["chain_head_hash"] = d["chain_verification"]["head_hash"]
    canonical = json.dumps(hashed, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert d["dossier_sha256"] == hashlib.sha256(canonical.encode()).hexdigest()
    assert client.get(f"/api/v1/tickets/{tid}/export?format=json", headers=auth("admin")).status_code == 200
    db.expire_all()
    logs = (
        db.query(AuditLog).filter(AuditLog.event_type == "ticket.exported", AuditLog.ticket_id == tid).all()
    )
    assert len(logs) >= 2 and {x.details["format"] for x in logs} == {"json"}


def test_ticket_export_html_headers_and_escaping(client: TestClient, auth, db) -> None:  # type: ignore[no-untyped-def]
    from sentinels.models import InputEvent

    tid = _ensure_ticket(client, auth, 4)
    payload = "Customer reports <script>alert('xss')</script> and <img src=x onerror=alert(1)>. DPD 10."
    # Simulate stored text that bypassed intake sanitisation: the export must still escape it.
    ev = db.query(InputEvent).filter(InputEvent.ticket_id == tid).one()
    original = ev.details
    ev.details = payload
    db.commit()
    h = client.get(f"/api/v1/tickets/{tid}/export?format=html", headers=auth("auditor"))
    assert h.status_code == 200
    assert h.headers["content-type"] == "text/html; charset=utf-8"
    assert h.headers["content-security-policy"] == "default-src 'none'; style-src 'unsafe-inline'"
    assert "<script" not in h.text.lower()
    assert "<img" not in h.text.lower()
    assert "&lt;script&gt;" in h.text
    assert "@media print" in h.text
    assert "Dossier SHA-256" in h.text
    ev.details = original
    db.commit()


def test_ticket_export_rbac_and_errors(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    tid = _ensure_ticket(client, auth, 0)
    assert client.get(f"/api/v1/tickets/{tid}/export").status_code == 401
    t = client.get(f"/api/v1/tickets/{tid}", headers=auth("admin")).json()
    targets = set(t["target_departments"])
    users = {
        "risque": "DIR_RISQUE",
        "ggei": "DIR_GGEI",
        "data": "DIR_DATA",
        "sfax": "DIR_SFAX",
        "alm": "DIR_ALM",
        "garanties": "DIR_GARANTIES",
        "recouvrement": "DIR_RECOUVREMENT",
    }
    for u, d in users.items():
        code = client.get(f"/api/v1/tickets/{tid}/export?format=html", headers=auth(u)).status_code
        assert code == (200 if d in targets else 404), (u, code)
    assert client.get("/api/v1/tickets/2147483646/export", headers=auth("admin")).status_code == 404
    assert client.get("/api/v1/tickets/0/export", headers=auth("admin")).status_code == 422
    assert client.get(f"/api/v1/tickets/{tid}/export?format=pdf", headers=auth("admin")).status_code == 422


def test_department_export_scopes_reports(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    tid = _ensure_ticket(client, auth, 1)
    t = client.get(f"/api/v1/tickets/{tid}", headers=auth("admin")).json()
    targets = set(t["target_departments"])
    users = {
        "risque": "DIR_RISQUE",
        "ggei": "DIR_GGEI",
        "data": "DIR_DATA",
        "sfax": "DIR_SFAX",
        "alm": "DIR_ALM",
        "garanties": "DIR_GARANTIES",
        "recouvrement": "DIR_RECOUVREMENT",
    }
    insider = next((u for u, d in users.items() if d in targets), None)
    if insider is None:
        pytest.skip("no department routed")
    d = client.get(f"/api/v1/tickets/{tid}/export", headers=auth(insider)).json()
    assert all(r["department_id"] == users[insider] for r in d["reports"])
    admin = client.get(f"/api/v1/tickets/{tid}/export", headers=auth("admin")).json()
    assert len(admin["reports"]) >= len(d["reports"])
