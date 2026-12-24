from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from sentinels.models import AuditLog, RefreshToken, Ticket, User
from sentinels.security.rate_limit import limiter
from sentinels.services import sla

STRONG = "Str0ng-Passw0rd!"


def _audit_events(db, entity: str) -> list[str]:
    db.expire_all()
    return list(db.execute(select(AuditLog.event_type).where(AuditLog.entity_id == entity)).scalars())


@pytest.fixture()
def cleanup_users(db):
    before = set(db.execute(select(User.id)).scalars())
    yield
    db.rollback()
    for u in db.execute(select(User)).scalars().all():
        if u.id not in before:
            db.query(RefreshToken).filter(RefreshToken.user_id == u.id).delete()
            db.delete(u)
    for u in db.execute(select(User)).scalars().all():
        u.is_active = True
        u.failed_login_attempts = 0
        u.locked_until = None
        if u.username == "admin":
            u.role = "admin"
    db.commit()


# ---------------------------------------------------------------- RBAC


@pytest.mark.parametrize("who", ["operator", "auditor", "risque"])
def test_user_management_is_admin_only(client, auth, who):
    assert client.get("/api/v1/users", headers=auth(who)).status_code == 403
    assert (
        client.post(
            "/api/v1/users",
            headers=auth(who),
            json={"username": "intruder", "password": STRONG, "role": "operator"},
        ).status_code
        == 403
    )
    assert client.patch("/api/v1/users/1", headers=auth(who), json={"unlock": True}).status_code == 403


def test_user_management_requires_authentication(client):
    assert client.get("/api/v1/users").status_code == 401


# ---------------------------------------------------------------- list / create


def test_list_users_never_exposes_password_hash(client, auth):
    r = client.get("/api/v1/users", headers=auth("admin"))
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) >= 10
    expected = {
        "id",
        "username",
        "role",
        "department",
        "is_active",
        "failed_login_attempts",
        "locked_until",
        "is_locked",
        "active_sessions",
        "created_at",
    }
    for row in rows:
        assert expected <= set(row)
        assert "hashed_password" not in row and "password_hash" not in row and "password" not in row
    admin = next(row for row in rows if row["username"] == "admin")
    assert admin["active_sessions"] >= 1


def test_create_user_and_duplicate(client, auth, db, cleanup_users):
    body = {
        "username": "New.Analyst",
        "password": STRONG,
        "role": "department_worker",
        "department": "DIR_ALM",
        "full_name": "New ALM Analyst",
    }
    r = client.post("/api/v1/users", headers=auth("admin"), json=body)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["username"] == "new.analyst"
    assert out["department"] == "DIR_ALM"
    assert out["is_active"] is True and out["is_locked"] is False
    assert "user.created" in _audit_events(db, "new.analyst")
    # The new user can sign in with the assigned password.
    assert (
        client.post("/api/v1/auth/token", data={"username": "new.analyst", "password": STRONG}).status_code
        == 200
    )
    dup = client.post("/api/v1/users", headers=auth("admin"), json=body)
    assert dup.status_code == 409


@pytest.mark.parametrize(
    "password",
    ["Short1!", "alllowercase123!", "ALLUPPERCASE123!", "NoDigitsHere!!", "NoSymbolsHere123", "Sh0rt!"],
)
def test_create_user_enforces_password_policy(client, auth, password, cleanup_users):
    r = client.post(
        "/api/v1/users",
        headers=auth("admin"),
        json={"username": "weak.user", "password": password, "role": "operator"},
    )
    assert r.status_code == 422, r.text


def test_create_user_validates_role_and_department(client, auth, cleanup_users):
    h = auth("admin")
    assert (
        client.post(
            "/api/v1/users", headers=h, json={"username": "bad.role", "password": STRONG, "role": "root"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/users",
            headers=h,
            json={"username": "no.dept", "password": STRONG, "role": "department_worker"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/users",
            headers=h,
            json={
                "username": "bad.dept",
                "password": STRONG,
                "role": "department_worker",
                "department": "DIR_NOPE",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/users", headers=h, json={"username": "x y", "password": STRONG, "role": "operator"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/users",
            headers=h,
            json={"username": "extra.field", "password": STRONG, "role": "operator", "is_admin": True},
        ).status_code
        == 422
    )
    # Oversight roles are not bound to a department even if one is supplied.
    r = client.post(
        "/api/v1/users",
        headers=h,
        json={"username": "ops.two", "password": STRONG, "role": "operator", "department": "DIR_ALM"},
    )
    assert r.status_code == 201 and r.json()["department"] is None


# ---------------------------------------------------------------- update


def _create(client, auth, username: str, role: str = "operator", department: str | None = None) -> dict:
    body = {"username": username, "password": STRONG, "role": role}
    if department:
        body["department"] = department
    r = client.post("/api/v1/users", headers=auth("admin"), json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_update_role_and_department(client, auth, db, cleanup_users):
    u = _create(client, auth, "edit.me")
    r = client.patch(
        f"/api/v1/users/{u['id']}",
        headers=auth("admin"),
        json={"role": "department_worker", "department": "DIR_SFAX"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "department_worker" and r.json()["department"] == "DIR_SFAX"
    r = client.patch(f"/api/v1/users/{u['id']}", headers=auth("admin"), json={"role": "auditor"})
    assert r.status_code == 200 and r.json()["department"] is None
    assert "user.updated" in _audit_events(db, "edit.me")
    assert (
        client.patch("/api/v1/users/2147483000", headers=auth("admin"), json={"unlock": True}).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/users/{u['id']}", headers=auth("admin"), json={"role": "department_worker"}
        ).status_code
        == 422
    )


def test_disable_blocks_login_and_enable_restores(client, auth, cleanup_users):
    u = _create(client, auth, "toggle.me")
    r = client.patch(f"/api/v1/users/{u['id']}", headers=auth("admin"), json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert (
        client.post("/api/v1/auth/token", data={"username": "toggle.me", "password": STRONG}).status_code
        == 401
    )
    r = client.patch(f"/api/v1/users/{u['id']}", headers=auth("admin"), json={"is_active": True})
    assert r.status_code == 200 and r.json()["is_active"] is True
    assert (
        client.post("/api/v1/auth/token", data={"username": "toggle.me", "password": STRONG}).status_code
        == 200
    )


def test_unlock_resets_lockout(client, auth, db, cleanup_users):
    u = _create(client, auth, "locked.user")
    for _ in range(12):
        client.post("/api/v1/auth/token", data={"username": "locked.user", "password": "wrong-password"})
    row = next(
        x for x in client.get("/api/v1/users", headers=auth("admin")).json() if x["username"] == "locked.user"
    )
    assert row["is_locked"] is True and row["locked_until"] is not None
    limiter.reset()  # the per-IP login rate limit is separate from the account lockout
    assert (
        client.post("/api/v1/auth/token", data={"username": "locked.user", "password": STRONG}).status_code
        == 423
    )
    r = client.patch(f"/api/v1/users/{u['id']}", headers=auth("admin"), json={"unlock": True})
    assert r.status_code == 200
    assert (
        r.json()["is_locked"] is False
        and r.json()["failed_login_attempts"] == 0
        and r.json()["locked_until"] is None
    )
    assert "user.unlocked" in _audit_events(db, "locked.user")
    assert (
        client.post("/api/v1/auth/token", data={"username": "locked.user", "password": STRONG}).status_code
        == 200
    )


def test_password_reset_revokes_sessions(client, auth, db, cleanup_users):
    u = _create(client, auth, "reset.me")
    login = client.post("/api/v1/auth/login", data={"username": "reset.me", "password": STRONG})
    assert login.status_code == 200
    refresh = login.json()["refresh_token"]
    row = next(
        x for x in client.get("/api/v1/users", headers=auth("admin")).json() if x["username"] == "reset.me"
    )
    assert row["active_sessions"] == 1
    weak = client.patch(f"/api/v1/users/{u['id']}", headers=auth("admin"), json={"new_password": "weak"})
    assert weak.status_code == 422
    r = client.patch(
        f"/api/v1/users/{u['id']}", headers=auth("admin"), json={"new_password": "An0ther-Str0ng!"}
    )
    assert r.status_code == 200
    assert r.json()["active_sessions"] == 0
    assert "user.password_reset" in _audit_events(db, "reset.me")
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": refresh}).status_code == 401
    assert (
        client.post("/api/v1/auth/token", data={"username": "reset.me", "password": STRONG}).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/token", data={"username": "reset.me", "password": "An0ther-Str0ng!"}
        ).status_code
        == 200
    )


def test_admin_cannot_demote_or_deactivate_self(client, auth, db):
    admin = db.execute(select(User).where(User.username == "admin")).scalar_one()
    h = auth("admin")
    assert client.patch(f"/api/v1/users/{admin.id}", headers=h, json={"role": "operator"}).status_code == 409
    assert client.patch(f"/api/v1/users/{admin.id}", headers=h, json={"is_active": False}).status_code == 409
    db.expire_all()
    admin = db.execute(select(User).where(User.username == "admin")).scalar_one()
    assert admin.role == "admin" and admin.is_active


def test_last_active_admin_is_protected(client, auth, db, cleanup_users):
    second = _create(client, auth, "admin.two", role="admin")
    login = client.post("/api/v1/auth/token", data={"username": "admin.two", "password": STRONG})
    h2 = {"Authorization": f"Bearer {login.json()['access_token']}"}
    admin = db.execute(select(User).where(User.username == "admin")).scalar_one()
    # Two active admins: the second may demote the first...
    r = client.patch(f"/api/v1/users/{admin.id}", headers=h2, json={"role": "auditor"})
    assert r.status_code == 200, r.text
    # ...leaving admin.two as the last active admin, which nobody may remove.
    r = client.patch(f"/api/v1/users/{second['id']}", headers=h2, json={"is_active": False})
    assert r.status_code == 409
    # restore
    db.expire_all()
    a = db.execute(select(User).where(User.username == "admin")).scalar_one()
    a.role = "admin"
    db.commit()


# ---------------------------------------------------------------- SLA unit


class _T:
    def __init__(
        self, created, due, status="awaiting_review", updated=None, event_type="default", stored=True
    ):
        self.created_at = created
        self.sla_due_at = due if stored else None
        self.status = status
        self.updated_at = updated or created
        self.event_type = event_type


def test_sla_deadlines_by_event_type():
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    assert sla.compute_due(t0, "default") == t0 + timedelta(hours=4)
    assert sla.compute_due(t0, "fraud") == t0 + timedelta(hours=4)
    assert sla.compute_due(t0, "early_warning") == t0 + timedelta(hours=24)
    assert sla.compute_due(t0, "missed_installment") == t0 + timedelta(hours=24)
    assert sla.compute_due(t0, "credit_review") == t0 + timedelta(hours=48)
    legacy = _T(t0, None, event_type="early_warning", stored=False)
    assert sla.due_at(legacy) == t0 + timedelta(hours=24)


def test_sla_status_transitions():
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    due = t0 + timedelta(hours=4)
    tk = _T(t0, due)
    assert sla.sla_status(tk, t0 + timedelta(hours=1)) == "on_track"
    assert sla.sla_status(tk, t0 + timedelta(hours=3)) == "at_risk"  # exactly 25% left
    assert sla.sla_status(tk, t0 + timedelta(hours=3, minutes=30)) == "at_risk"
    assert sla.sla_status(tk, t0 + timedelta(hours=5)) == "breached"
    assert sla.sla_remaining_minutes(tk, t0 + timedelta(hours=1)) == 180
    assert sla.sla_remaining_minutes(tk, t0 + timedelta(hours=5)) == -60
    met = _T(t0, due, status="closed", updated=t0 + timedelta(hours=2))
    late = _T(t0, due, status="closed", updated=t0 + timedelta(hours=6))
    assert sla.sla_status(met, t0 + timedelta(days=3)) == "met"
    assert sla.sla_status(late, t0 + timedelta(days=3)) == "breached"
    assert sla.sla_remaining_minutes(met, t0 + timedelta(days=3)) == 120
    naive = _T(t0.replace(tzinfo=None), due.replace(tzinfo=None))
    assert sla.sla_status(naive, t0 + timedelta(hours=1)) == "on_track"


# ---------------------------------------------------------------- SLA API


def test_new_ticket_gets_sla_deadline(client, auth, db):
    r = client.post(
        "/api/v1/events",
        headers=auth("operator"),
        json={
            "source": "dashboard",
            "customer_id": "CUST-SAM-003",
            "event_type": "default",
            "details": "Payment default at 120 days past due; formal notice sent to the borrower.",
        },
    )
    assert r.status_code in (200, 201, 202), r.text
    tid = r.json()["ticket_id"]
    d = client.get(f"/api/v1/tickets/{tid}", headers=auth("operator")).json()
    created = datetime.fromisoformat(d["created_at"])
    due = datetime.fromisoformat(d["sla_due_at"])
    assert due - created == timedelta(hours=4)
    assert d["sla_status"] in sla.SLA_STATUSES
    assert isinstance(d["sla_remaining_minutes"], int)


def test_ticket_list_includes_sla_and_filters(client, auth):
    h = auth("admin")
    base = client.get("/api/v1/tickets?page_size=100", headers=h).json()
    assert base["items"] and all("sla_status" in t and "sla_due_at" in t for t in base["items"])
    total = 0
    for s in sla.SLA_STATUSES:
        page = client.get(f"/api/v1/tickets?page_size=100&sla_status={s}", headers=h).json()
        assert all(t["sla_status"] == s for t in page["items"]), s
        # every ticket of this status on the unfiltered page is returned by the filter
        assert page["total"] >= sum(t["sla_status"] == s for t in base["items"])
        total += page["total"]
    assert total == base["total"]
    assert client.get("/api/v1/tickets?sla_status=bogus", headers=h).status_code == 422


def test_dashboard_includes_sla_summary(client, auth):
    d = client.get("/api/v1/dashboards/unified", headers=auth("admin")).json()
    assert set(d["sla"]) == set(sla.SLA_STATUSES)
    assert sum(d["sla"].values()) == d["tickets"]["total"]


def test_migration_backfill_is_deterministic(db):
    db.expire_all()
    for t in db.execute(select(Ticket)).scalars():
        if t.sla_due_at is None:
            continue
        expected = sla.compute_due(t.created_at, t.event_type)
        assert abs((sla.aware(t.sla_due_at) - expected).total_seconds()) < 1 or t.created_by != "seed"
