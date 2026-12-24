from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from sentinels.db import SessionLocal
from sentinels.models import AuditLog, RefreshToken, User
from tests.conftest import PASSWORD

COOKIE = "sentinels_refresh"


@pytest.fixture(autouse=True)
def _clean_auth_state():  # type: ignore[no-untyped-def]
    def reset() -> None:
        with SessionLocal() as s:
            s.execute(update(User).values(failed_login_attempts=0, locked_until=None))
            s.query(RefreshToken).delete()
            s.commit()

    reset()
    yield
    reset()


def login(client: TestClient, username: str = "operator", password: str = PASSWORD, path: str = "/login"):  # type: ignore[no-untyped-def]
    return client.post(f"/api/v1/auth{path}", json={"username": username, "password": password})


def cookie_header(value: str) -> dict[str, str]:
    return {"Cookie": f"{COOKIE}={value}"}


def audit_events(event_type: str) -> list[AuditLog]:
    with SessionLocal() as s:
        return list(s.query(AuditLog).filter(AuditLog.event_type == event_type).all())


def test_login_json_sets_httponly_cookie_and_returns_refresh_token(client: TestClient) -> None:
    r = login(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["access_token"] and body["refresh_token"] and body["refresh_expires_in"] > 0
    set_cookie = r.headers["set-cookie"].lower()
    assert set_cookie.startswith(f"{COOKIE}=")
    assert "httponly" in set_cookie and "samesite=lax" in set_cookie and "path=/api/v1/auth" in set_cookie
    assert body["refresh_token"] not in str(body["user"])
    client.cookies.clear()


def test_login_form_endpoint_still_works(client: TestClient) -> None:
    r = client.post("/api/v1/auth/token", data={"username": "operator", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["refresh_token"]
    client.cookies.clear()


def test_login_rejects_malformed_payloads(client: TestClient) -> None:
    assert client.post("/api/v1/auth/login", json={"username": "operator"}).status_code == 422
    assert (
        client.post(
            "/api/v1/auth/login", content=b"{bad", headers={"Content-Type": "application/json"}
        ).status_code
        == 422
    )
    assert client.post("/api/v1/auth/login", data={"username": "operator"}).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", content=b"[1]", headers={"Content-Type": "application/json"}
        ).status_code
        == 422
    )


def test_refresh_rotates_token_and_old_one_cannot_be_reused(client: TestClient) -> None:
    first = login(client).json()["refresh_token"]
    client.cookies.clear()
    r = client.post("/api/v1/auth/refresh", headers=cookie_header(first))
    assert r.status_code == 200, r.text
    second = r.json()["refresh_token"]
    assert second != first
    assert r.cookies.get(COOKIE) == second
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200
    assert audit_events("auth.token_refreshed")
    client.cookies.clear()

    # Replaying the rotated token is reuse: the whole family is revoked.
    before = len(audit_events("auth.refresh_reuse_detected"))
    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": first})
    assert replay.status_code == 401
    assert "reuse" in replay.json()["detail"].lower()
    assert len(audit_events("auth.refresh_reuse_detected")) == before + 1
    client.cookies.clear()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": second}).status_code == 401
    client.cookies.clear()


def test_refresh_with_body_token_for_api_clients(client: TestClient) -> None:
    tok = login(client).json()["refresh_token"]
    client.cookies.clear()
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": tok})
    assert r.status_code == 200
    client.cookies.clear()


def test_refresh_missing_unknown_and_expired(client: TestClient) -> None:
    client.cookies.clear()
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": "nope"}).status_code == 401
    tok = login(client).json()["refresh_token"]
    client.cookies.clear()
    from sentinels.core.tokens import hash_refresh_token

    with SessionLocal() as s:
        s.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == hash_refresh_token(tok))
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        s.commit()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tok}).status_code == 401
    client.cookies.clear()


def test_logout_revokes_refresh_token_and_clears_cookie(client: TestClient) -> None:
    tok = login(client).json()["refresh_token"]
    r = client.post("/api/v1/auth/logout")
    assert r.status_code == 200 and r.json()["revoked"] == 1
    assert f'{COOKIE}=""' in r.headers["set-cookie"] or "max-age=0" in r.headers["set-cookie"].lower()
    client.cookies.clear()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tok}).status_code == 401
    client.cookies.clear()
    # Logout without any session is idempotent.
    assert client.post("/api/v1/auth/logout").json()["revoked"] == 0
    assert audit_events("auth.logout")


def test_logout_all_sessions(client: TestClient) -> None:
    a = login(client).json()
    client.cookies.clear()
    b = login(client).json()
    client.cookies.clear()
    assert client.post("/api/v1/auth/logout", json={"all_sessions": True}).status_code == 401
    r = client.post(
        "/api/v1/auth/logout",
        json={"all_sessions": True},
        headers={"Authorization": f"Bearer {b['access_token']}"},
    )
    assert r.status_code == 200 and r.json()["revoked"] >= 2
    for tok in (a["refresh_token"], b["refresh_token"]):
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": tok}).status_code == 401
        client.cookies.clear()


def test_sessions_listing_and_revocation(client: TestClient) -> None:
    a = login(client, "auditor").json()
    b = login(client, "auditor").json()
    headers = {"Authorization": f"Bearer {b['access_token']}"}
    rows = client.get("/api/v1/auth/sessions", headers=headers).json()
    assert len(rows) == 2
    assert sum(row["current"] for row in rows) == 1
    for row in rows:
        assert set(row) == {"id", "created_at", "expires_at", "ip_address", "user_agent", "current"}
        assert a["refresh_token"] not in str(row)
    other = next(row["id"] for row in rows if not row["current"])
    assert client.delete(f"/api/v1/auth/sessions/{other}", headers=headers).status_code == 204
    assert client.delete(f"/api/v1/auth/sessions/{other}", headers=headers).status_code == 404
    assert len(client.get("/api/v1/auth/sessions", headers=headers).json()) == 1
    # Another user cannot revoke someone else's session.
    mine = client.get("/api/v1/auth/sessions", headers=headers).json()[0]["id"]
    stranger = login(client, "admin").json()["access_token"]
    assert (
        client.delete(
            f"/api/v1/auth/sessions/{mine}", headers={"Authorization": f"Bearer {stranger}"}
        ).status_code
        == 404
    )
    assert client.get("/api/v1/auth/sessions").status_code == 401
    client.cookies.clear()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": a["refresh_token"]}).status_code == 401
    client.cookies.clear()


def test_account_lockout_after_repeated_failures(client: TestClient) -> None:
    client.cookies.clear()
    for _ in range(4):
        assert login(client, "sfax", "wrong-password").status_code == 401
    assert login(client, "sfax", "wrong-password").status_code == 401
    before = len(audit_events("auth.account_locked"))
    locked = login(client, "sfax", PASSWORD)
    assert locked.status_code == 423
    assert int(locked.headers["retry-after"]) > 0
    assert "locked" in locked.json()["detail"].lower()
    assert before >= 1
    # Other accounts are unaffected.
    assert login(client, "ggei").status_code == 200
    client.cookies.clear()


def test_lockout_expires_and_success_resets_counter(client: TestClient) -> None:
    for _ in range(3):
        assert login(client, "alm", "wrong-password").status_code == 401
    assert login(client, "alm").status_code == 200
    client.cookies.clear()
    with SessionLocal() as s:
        user = s.query(User).filter(User.username == "alm").one()
        assert user.failed_login_attempts == 0
        user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
        user.failed_login_attempts = 0
        s.commit()
    assert login(client, "alm").status_code == 200
    client.cookies.clear()


def test_unknown_user_failures_do_not_leak(client: TestClient) -> None:
    r = login(client, "does-not-exist", "wrong")
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect username or password"


def test_cors_allows_credentials_for_explicit_origin(client: TestClient) -> None:
    r = client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert r.headers.get("access-control-allow-credentials") == "true"
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
