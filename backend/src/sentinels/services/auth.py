"""Authentication service: lockout, refresh-token rotation, reuse detection and revocation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from sentinels.config import get_settings
from sentinels.core import audit
from sentinels.core.passwords import verify_password
from sentinels.core.tokens import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    new_family_id,
)
from sentinels.models import RefreshToken, User


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.headers = headers or {}


@dataclass
class IssuedTokens:
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_in: int
    user: User
    session_id: str


@dataclass(frozen=True)
class ClientInfo:
    ip: str | None = None
    user_agent: str | None = None


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _unauthorized(detail: str = "Invalid or expired refresh token") -> AuthError:
    return AuthError(401, detail, {"WWW-Authenticate": "Bearer"})


def _issue(
    db: Session, user: User, client: ClientInfo, family_id: str | None = None, now: datetime | None = None
) -> tuple[IssuedTokens, RefreshToken]:
    settings = get_settings()
    now = now or datetime.now(UTC)
    raw = generate_refresh_token()
    lifetime = timedelta(hours=settings.refresh_token_expire_hours)
    record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw),
        family_id=family_id or new_family_id(),
        expires_at=now + lifetime,
        created_at=now,
        ip_address=(client.ip or "")[:64] or None,
        user_agent=(client.user_agent or "")[:255] or None,
    )
    db.add(record)
    db.flush()
    access, expires_in = create_access_token(user.username, user.role, user.department_id)
    return (
        IssuedTokens(access, expires_in, raw, int(lifetime.total_seconds()), user, record.id),
        record,
    )


def authenticate(db: Session, username: str, password: str, client: ClientInfo) -> IssuedTokens:
    """Verify credentials, enforce lockout and start a new refresh-token family."""
    settings = get_settings()
    now = datetime.now(UTC)
    user = db.execute(select(User).where(User.username == username).with_for_update()).scalar_one_or_none()

    if user is not None and user.locked_until is not None:
        locked_until = _aware(user.locked_until)
        if locked_until > now:
            retry = max(1, int((locked_until - now).total_seconds()) + 1)
            audit.record(
                db,
                "auth.login_blocked_locked",
                "user",
                user.username,
                actor=user.username,
                actor_role="anonymous",
                details={"ip": client.ip, "retry_after": retry},
            )
            db.commit()
            raise AuthError(
                423,
                f"Account temporarily locked after too many failed attempts. Try again in {retry} seconds.",
                {"Retry-After": str(retry)},
            )
        # Lock expired: start a fresh failure window.
        user.locked_until = None
        user.failed_login_attempts = 0

    password_ok = verify_password(password, user.hashed_password if user else None)
    if not password_ok or user is None or not user.is_active:
        details: dict[str, object] = {"ip": client.ip}
        if user is not None and user.is_active:
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            details["failed_attempts"] = user.failed_login_attempts
            if user.failed_login_attempts >= settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.account_lockout_minutes)
                user.failed_login_attempts = 0
                audit.record(
                    db,
                    "auth.account_locked",
                    "user",
                    user.username,
                    actor=user.username,
                    actor_role="system",
                    details={"ip": client.ip, "lockout_minutes": settings.account_lockout_minutes},
                )
        audit.record(
            db,
            "login_failed",
            "user",
            username[:64],
            actor=username[:64],
            actor_role="anonymous",
            details=details,
        )
        db.commit()
        raise AuthError(401, "Incorrect username or password", {"WWW-Authenticate": "Bearer"})

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    issued, _ = _issue(db, user, client, now=now)
    audit.record(
        db,
        "login_succeeded",
        "user",
        user.username,
        actor=user.username,
        actor_role=user.role,
        department_id=user.department_id,
        details={"ip": client.ip, "session_id": issued.session_id},
    )
    db.commit()
    return issued


def _revoke_family(db: Session, family_id: str, now: datetime) -> int:
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return int(result.rowcount or 0)


def rotate(db: Session, raw_token: str, client: ClientInfo) -> IssuedTokens:
    """Exchange a refresh token for a new pair; detect replay of rotated tokens."""
    now = datetime.now(UTC)
    record = db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_token)).with_for_update()
    ).scalar_one_or_none()
    if record is None:
        raise _unauthorized()
    user = db.get(User, record.user_id)

    if record.revoked_at is not None:
        revoked = _revoke_family(db, record.family_id, now)
        audit.record(
            db,
            "auth.refresh_reuse_detected",
            "user",
            user.username if user else str(record.user_id),
            actor=user.username if user else "unknown",
            actor_role=user.role if user else "anonymous",
            department_id=user.department_id if user else None,
            details={"ip": client.ip, "family_id": record.family_id, "revoked_tokens": revoked},
        )
        db.commit()
        raise _unauthorized("Refresh token reuse detected; session revoked")

    if _aware(record.expires_at) <= now or user is None or not user.is_active:
        record.revoked_at = now
        db.commit()
        raise _unauthorized()

    issued, new_record = _issue(db, user, client, family_id=record.family_id, now=now)
    record.revoked_at = now
    record.last_used_at = now
    record.replaced_by_id = new_record.id
    audit.record(
        db,
        "auth.token_refreshed",
        "user",
        user.username,
        actor=user.username,
        actor_role=user.role,
        department_id=user.department_id,
        details={"ip": client.ip, "session_id": new_record.id},
    )
    db.commit()
    return issued


def find_session(db: Session, raw_token: str | None) -> RefreshToken | None:
    if not raw_token:
        return None
    return db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_token))
    ).scalar_one_or_none()


def logout(
    db: Session, raw_token: str | None, actor: User | None, all_sessions: bool, client: ClientInfo
) -> int:
    """Revoke the presented refresh token, or every active token of the user. Returns revoked count."""
    now = datetime.now(UTC)
    record = find_session(db, raw_token)
    owner: User | None = actor
    revoked = 0
    if all_sessions:
        if owner is None and record is not None:
            owner = db.get(User, record.user_id)
        if owner is not None:
            result = db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == owner.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
            revoked = int(result.rowcount or 0)
    elif record is not None:
        if record.revoked_at is None:
            record.revoked_at = now
            revoked = 1
        if owner is None:
            owner = db.get(User, record.user_id)
    if owner is not None:
        audit.record(
            db,
            "auth.logout",
            "user",
            owner.username,
            actor=owner.username,
            actor_role=owner.role,
            department_id=owner.department_id,
            details={"ip": client.ip, "all_sessions": all_sessions, "revoked_tokens": revoked},
        )
    db.commit()
    return revoked


def active_sessions(db: Session, user_id: int) -> list[RefreshToken]:
    now = datetime.now(UTC)
    rows = db.execute(
        select(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        )
        .order_by(RefreshToken.created_at.desc())
    ).scalars()
    return list(rows)


def revoke_session(db: Session, user: User, session_id: str, client: ClientInfo) -> bool:
    record = db.get(RefreshToken, session_id)
    if record is None or record.user_id != user.id or record.revoked_at is not None:
        return False
    record.revoked_at = datetime.now(UTC)
    audit.record(
        db,
        "auth.session_revoked",
        "user",
        user.username,
        actor=user.username,
        actor_role=user.role,
        department_id=user.department_id,
        details={"ip": client.ip, "session_id": session_id},
    )
    db.commit()
    return True
