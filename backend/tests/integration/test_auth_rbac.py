from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt

from sentinels.config import get_settings
from tests.conftest import SCENARIOS, submit


def test_login_rejects_wrong_password(client) -> None:  # type: ignore[no-untyped-def]
    r = client.post("/api/v1/auth/token", data={"username": "admin", "password": "wrong"})
    assert r.status_code == 401


def test_routes_require_auth(client) -> None:  # type: ignore[no-untyped-def]
    for path in (
        "/api/v1/tickets",
        "/api/v1/audit",
        "/api/v1/dashboards/unified",
        "/api/v1/reports",
        "/api/v1/stream/events",
        "/api/v1/security/quarantine",
    ):
        assert client.get(path).status_code == 401, path


def test_tampered_and_expired_tokens_rejected(client) -> None:  # type: ignore[no-untyped-def]
    s = get_settings()
    forged = jwt.encode(
        {
            "sub": "admin",
            "role": "admin",
            "aud": s.jwt_audience,
            "iss": s.jwt_issuer,
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "not-the-key-not-the-key-not-the-key",
        algorithm="HS256",
    )
    expired = jwt.encode(
        {
            "sub": "admin",
            "role": "admin",
            "aud": s.jwt_audience,
            "iss": s.jwt_issuer,
            "iat": datetime.now(UTC) - timedelta(hours=2),
            "exp": datetime.now(UTC) - timedelta(hours=1),
        },
        s.secret_key,
        algorithm="HS256",
    )
    none_alg = jwt.encode({"sub": "admin"}, None, algorithm="none") if hasattr(jwt, "encode") else ""
    for tok in (forged, expired, none_alg):
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_login_rate_limited(client) -> None:  # type: ignore[no-untyped-def]
    codes = [
        client.post("/api/v1/auth/token", data={"username": "x", "password": "y"}).status_code
        for _ in range(12)
    ]
    assert 429 in codes


def test_role_checks(client, auth) -> None:  # type: ignore[no-untyped-def]
    cust, et, details = SCENARIOS[0]
    assert submit(client, auth("risque"), cust, et, details).status_code == 403
    assert submit(client, auth("auditor"), cust, et, details).status_code == 403
    assert client.get("/api/v1/audit", headers=auth("operator")).status_code == 403
    assert client.get("/api/v1/audit", headers=auth("auditor")).status_code == 200
    assert client.get("/api/v1/dashboards/unified", headers=auth("garanties")).status_code == 403
    assert (
        client.get("/api/v1/dashboards/department/DIR_RISQUE", headers=auth("garanties")).status_code == 403
    )
    assert (
        client.get("/api/v1/dashboards/department/DIR_GARANTIES", headers=auth("garanties")).status_code
        == 200
    )
    assert client.get("/api/v1/security/quarantine", headers=auth("operator")).status_code == 403


def test_department_isolation(client, auth) -> None:  # type: ignore[no-untyped-def]
    cust, et, details = SCENARIOS[0]
    tid = submit(client, auth("operator"), cust, et, details).json()["ticket_id"]
    detail = client.get(f"/api/v1/tickets/{tid}", headers=auth("risque")).json()
    assert {r["department_id"] for r in detail["reports"]} == {"DIR_RISQUE"}
    # Recouvrement is not routed for an early warning -> ticket invisible
    assert client.get(f"/api/v1/tickets/{tid}", headers=auth("recouvrement")).status_code == 404
    full = client.get(f"/api/v1/tickets/{tid}", headers=auth("admin")).json()
    other = next(r for r in full["reports"] if r["department_id"] != "DIR_RISQUE")
    r = client.post(f"/api/v1/reports/{other['id']}/approve", headers=auth("risque"), json={})
    assert r.status_code in (403, 404)
    assert (
        client.post(f"/api/v1/reports/{other['id']}/approve", headers=auth("operator"), json={}).status_code
        == 403
    )
    listed = client.get("/api/v1/reports", headers=auth("risque")).json()
    assert listed and all(x["department_id"] == "DIR_RISQUE" for x in listed)
