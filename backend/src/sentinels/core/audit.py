"""Tamper-evident audit trail.

Every entry stores SHA-256(prev_hash || canonical_json(entry)). Appends are serialised
(PostgreSQL transaction-scoped advisory lock, or a process lock on SQLite) so concurrent
writers can never fork the chain. When AUDIT_HMAC_KEY is set each entry is also signed with
HMAC-SHA256 so an attacker with database write access cannot silently re-compute the chain.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from sentinels.config import get_settings
from sentinels.models import AuditLog

GENESIS_HASH = "0" * 64
_ADVISORY_LOCK_KEY = 0x5E7111E5
_sqlite_lock = threading.Lock()


def _canonical(entry: dict[str, Any]) -> bytes:
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode()


def _entry_material(log: AuditLog) -> dict[str, Any]:
    created = log.created_at if log.created_at.tzinfo else log.created_at.replace(tzinfo=UTC)
    return {
        "created_at": created.astimezone(UTC).isoformat(),
        "event_type": log.event_type,
        "entity_type": log.entity_type,
        "entity_id": log.entity_id,
        "actor": log.actor,
        "actor_role": log.actor_role,
        "ticket_id": log.ticket_id,
        "department_id": log.department_id,
        "details": log.details or {},
    }


def compute_hash(prev_hash: str, log: AuditLog) -> str:
    return hashlib.sha256(prev_hash.encode() + b"|" + _canonical(_entry_material(log))).hexdigest()


def compute_hmac(key: str, entry_hash: str) -> str:
    return hmac.new(key.encode(), entry_hash.encode(), hashlib.sha256).hexdigest()


def record(
    db: Session,
    event_type: str,
    entity_type: str,
    entity_id: str | int,
    *,
    actor: str = "system",
    actor_role: str = "system",
    ticket_id: int | None = None,
    department_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an entry in the caller's transaction. The caller must commit promptly."""
    is_sqlite = db.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        _sqlite_lock.acquire()
    try:
        if not is_sqlite:
            db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADVISORY_LOCK_KEY})
        prev = db.execute(select(AuditLog.hash).order_by(AuditLog.id.desc()).limit(1)).scalar_one_or_none()
        # Round-trip through JSON so the hashed material equals what the JSON column returns later.
        safe_details = json.loads(json.dumps(details or {}, default=str))
        log = AuditLog(
            created_at=datetime.now(UTC).replace(microsecond=0),
            event_type=event_type,
            entity_type=entity_type,
            entity_id=str(entity_id),
            actor=actor,
            actor_role=actor_role,
            ticket_id=ticket_id,
            department_id=department_id,
            details=safe_details,
            prev_hash=prev or GENESIS_HASH,
        )
        log.hash = compute_hash(log.prev_hash, log)
        key = get_settings().audit_hmac_key
        log.hmac = compute_hmac(key, log.hash) if key else None
        db.add(log)
        db.flush()
        if is_sqlite:
            db.commit()
        return log
    finally:
        if is_sqlite:
            _sqlite_lock.release()


@dataclass
class VerificationResult:
    valid: bool
    checked: int
    first_invalid_id: int | None
    reason: str | None
    hmac_checked: bool
    head_hash: str | None


def verify_chain(db: Session, batch_size: int = 1000) -> VerificationResult:
    key = get_settings().audit_hmac_key
    expected_prev = GENESIS_HASH
    checked = 0
    last_id = 0
    while True:
        rows = (
            db.execute(select(AuditLog).where(AuditLog.id > last_id).order_by(AuditLog.id).limit(batch_size))
            .scalars()
            .all()
        )
        if not rows:
            break
        for log in rows:
            checked += 1
            last_id = log.id
            if log.prev_hash != expected_prev:
                return VerificationResult(
                    False, checked, log.id, "broken link: prev_hash mismatch", bool(key), None
                )
            if compute_hash(log.prev_hash, log) != log.hash:
                return VerificationResult(
                    False, checked, log.id, "content altered: hash mismatch", bool(key), None
                )
            if key and (not log.hmac or not hmac.compare_digest(compute_hmac(key, log.hash), log.hmac)):
                return VerificationResult(
                    False, checked, log.id, "signature invalid: HMAC mismatch", True, None
                )
            expected_prev = log.hash
    return VerificationResult(True, checked, None, None, bool(key), expected_prev if checked else None)
