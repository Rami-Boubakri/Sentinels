from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sentinels.core import audit
from sentinels.core.deps import DbId, Principal, require_roles
from sentinels.db import get_db
from sentinels.domain import QuarantineStatus, Role
from sentinels.models import QuarantinedEvent
from sentinels.schemas.api import EventAccepted, QuarantineOut
from sentinels.security.validation import EventSubmission
from sentinels.services.intake import create_ticket

router = APIRouter()
_admin = require_roles(Role.ADMIN)


@router.get("/quarantine", response_model=list[QuarantineOut])
def list_quarantine(
    status_filter: str | None = None, db: Session = Depends(get_db), _: Principal = Depends(_admin)
) -> list[QuarantinedEvent]:
    q = db.query(QuarantinedEvent)
    if status_filter:
        q = q.filter(QuarantinedEvent.status == status_filter)
    return q.order_by(QuarantinedEvent.id.desc()).limit(200).all()


def _pending(db: Session, qid: int) -> QuarantinedEvent:
    item = db.get(QuarantinedEvent, qid)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quarantined event not found")
    if item.status != QuarantineStatus.QUARANTINED:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Already {item.status}")
    return item


@router.post("/quarantine/{qid}/dismiss", response_model=QuarantineOut)
def dismiss(qid: DbId, db: Session = Depends(get_db), user: Principal = Depends(_admin)) -> QuarantinedEvent:
    item = _pending(db, qid)
    item.status, item.reviewed_by = QuarantineStatus.DISMISSED, user.username
    audit.record(db, "quarantine_dismissed", "quarantine", qid, actor=user.username, actor_role=user.role)
    db.commit()
    return item


@router.post("/quarantine/{qid}/release", response_model=EventAccepted)
def release(qid: DbId, db: Session = Depends(get_db), user: Principal = Depends(_admin)) -> EventAccepted:
    """False positive: an admin releases the event into the pipeline (sanitised as usual)."""
    item = _pending(db, qid)
    event = EventSubmission.model_validate(item.payload)
    ticket, changes, _ = create_ticket(db, event, user, item.score, item.findings)
    item.status, item.reviewed_by, item.released_ticket_id = (
        QuarantineStatus.RELEASED,
        user.username,
        ticket.id,
    )
    audit.record(
        db,
        "quarantine_released",
        "quarantine",
        qid,
        actor=user.username,
        actor_role=user.role,
        ticket_id=ticket.id,
    )
    db.commit()
    return EventAccepted(ticket_id=ticket.id, sanitization=changes, security_score=item.score)
