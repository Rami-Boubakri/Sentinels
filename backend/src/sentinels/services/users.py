"""Admin user and access management: listing, creation and controlled updates."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from sentinels.core import audit
from sentinels.core.deps import Principal
from sentinels.core.passwords import hash_password
from sentinels.domain import DepartmentId, Role
from sentinels.models import RefreshToken, User

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128
ROLES = frozenset(r.value for r in Role)
DEPARTMENTS = frozenset(d.value for d in DepartmentId)


def password_problems(password: str) -> list[str]:
    problems = []
    if len(password) < PASSWORD_MIN_LENGTH:
        problems.append(f"at least {PASSWORD_MIN_LENGTH} characters")
    if len(password) > PASSWORD_MAX_LENGTH:
        problems.append(f"at most {PASSWORD_MAX_LENGTH} characters")
    if not re.search(r"[A-Z]", password):
        problems.append("an uppercase letter")
    if not re.search(r"[a-z]", password):
        problems.append("a lowercase letter")
    if not re.search(r"\d", password):
        problems.append("a digit")
    if not re.search(r"[^A-Za-z0-9]", password):
        problems.append("a symbol")
    return problems


def validate_password(password: str) -> None:
    problems = password_problems(password)
    if problems:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Password must contain " + ", ".join(problems) + ".",
        )


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def is_locked(user: User, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    return user.locked_until is not None and _aware(user.locked_until) > now


def _active_session_counts(db: Session) -> dict[int, int]:
    now = datetime.now(UTC)
    rows = db.execute(
        select(RefreshToken.user_id, func.count(func.distinct(RefreshToken.family_id)))
        .where(RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > now)
        .group_by(RefreshToken.user_id)
    ).all()
    return {int(uid): int(n) for uid, n in rows}


def to_out(user: User, active_sessions: int, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    locked = is_locked(user, now)
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "department": user.department_id,
        "is_active": user.is_active,
        "failed_login_attempts": user.failed_login_attempts or 0,
        "locked_until": _aware(user.locked_until) if locked and user.locked_until else None,
        "is_locked": locked,
        "active_sessions": active_sessions,
        "created_at": user.created_at,
        "last_login_at": user.last_login_at,
    }


def get_out(db: Session, user: User) -> dict[str, Any]:
    return to_out(user, _active_session_counts(db).get(user.id, 0))


def list_users(db: Session) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    counts = _active_session_counts(db)
    users = db.execute(select(User).order_by(User.id)).scalars().all()
    return [to_out(u, counts.get(u.id, 0), now) for u in users]


def _check_role_department(role: str, department: str | None) -> str | None:
    if role not in ROLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown role")
    if department is not None and department not in DEPARTMENTS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown department")
    if role == Role.DEPARTMENT_WORKER:
        if department is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "A department is required for department analysts"
            )
        return department
    # Oversight roles are not bound to a department.
    return None


def create_user(
    db: Session,
    actor: Principal,
    *,
    username: str,
    password: str,
    role: str,
    department: str | None,
    full_name: str = "",
) -> User:
    username = username.strip().lower()
    if not USERNAME_RE.match(username):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Username must be 3-64 characters: lowercase letters, digits, dot, underscore or hyphen",
        )
    department = _check_role_department(role, department)
    validate_password(password)
    if db.execute(select(User.id).where(User.username == username)).first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already exists")
    user = User(
        username=username,
        full_name=full_name.strip()[:128],
        hashed_password=hash_password(password),
        role=role,
        department_id=department,
        is_active=True,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        "user.created",
        "user",
        user.username,
        actor=actor.username,
        actor_role=actor.role,
        department_id=department,
        details={"user_id": user.id, "role": role, "department": department},
    )
    db.commit()
    db.refresh(user)
    return user


def _active_admin_count(db: Session) -> int:
    return int(
        db.execute(
            select(func.count()).select_from(User).where(User.role == Role.ADMIN, User.is_active.is_(True))
        ).scalar_one()
    )


def revoke_all_sessions(db: Session, user_id: int) -> int:
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    return int(result.rowcount or 0)


def update_user(db: Session, actor: Principal, user_id: int, changes: dict[str, Any]) -> User:
    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    new_role = changes.get("role", user.role)
    new_active = changes.get("is_active", user.is_active)
    department_in = changes.get("department", user.department_id)
    if "role" in changes and new_role != Role.DEPARTMENT_WORKER and "department" not in changes:
        department_in = None
    new_department = _check_role_department(new_role, department_in)

    loses_admin = user.role == Role.ADMIN and user.is_active and (new_role != Role.ADMIN or not new_active)
    if loses_admin:
        if user.id == actor.id:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "You cannot deactivate or demote your own administrator account"
            )
        if _active_admin_count(db) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "The last active administrator cannot be removed")
    if user.id == actor.id and "is_active" in changes and not new_active:
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot deactivate your own account")

    before = {"role": user.role, "department": user.department_id, "is_active": user.is_active}
    updated_fields: dict[str, Any] = {}
    if new_role != user.role:
        updated_fields["role"] = {"from": user.role, "to": new_role}
    if new_department != user.department_id:
        updated_fields["department"] = {"from": user.department_id, "to": new_department}
    if new_active != user.is_active:
        updated_fields["is_active"] = {"from": user.is_active, "to": new_active}
    user.role = new_role
    user.department_id = new_department
    user.is_active = bool(new_active)

    revoked = 0
    if "is_active" in changes and not new_active and before["is_active"]:
        revoked += revoke_all_sessions(db, user.id)

    if updated_fields:
        audit.record(
            db,
            "user.updated",
            "user",
            user.username,
            actor=actor.username,
            actor_role=actor.role,
            department_id=user.department_id,
            details={"user_id": user.id, "changes": updated_fields, "revoked_sessions": revoked},
        )

    if changes.get("unlock"):
        user.failed_login_attempts = 0
        user.locked_until = None
        audit.record(
            db,
            "user.unlocked",
            "user",
            user.username,
            actor=actor.username,
            actor_role=actor.role,
            department_id=user.department_id,
            details={"user_id": user.id},
        )

    if changes.get("new_password") is not None:
        validate_password(changes["new_password"])
        user.hashed_password = hash_password(changes["new_password"])
        revoked_pw = revoke_all_sessions(db, user.id)
        audit.record(
            db,
            "user.password_reset",
            "user",
            user.username,
            actor=actor.username,
            actor_role=actor.role,
            department_id=user.department_id,
            details={"user_id": user.id, "revoked_sessions": revoked_pw},
        )

    db.commit()
    db.refresh(user)
    return user
