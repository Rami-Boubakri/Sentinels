from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from sentinels.core.deps import Principal, client_ip, require_roles
from sentinels.db import get_db
from sentinels.domain import Role
from sentinels.schemas.api import EventAccepted
from sentinels.security.validation import EventSubmission
from sentinels.services.intake import enforce_rate_limits, submit_event

router = APIRouter()


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=EventAccepted)
def submit(
    event: EventSubmission,
    request: Request,
    db: Session = Depends(get_db),
    user: Principal = Depends(require_roles(Role.ADMIN, Role.OPERATOR)),
) -> EventAccepted:
    ip = client_ip(request)
    enforce_rate_limits(db, user, ip)
    ticket, changes, score = submit_event(db, event, user, ip)
    return EventAccepted(ticket_id=ticket.id, sanitization=changes, security_score=score)
