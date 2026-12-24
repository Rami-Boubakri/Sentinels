from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from sentinels.core.deps import DbId, Principal, get_current_user
from sentinels.db import get_db
from sentinels.models import Ticket
from sentinels.schemas.api import TicketDetail, TicketSummary
from sentinels.services.views import can_see_ticket, detail, summarize, ticket_query

router = APIRouter()


class TicketPage(BaseModel):
    items: list[TicketSummary]
    total: int
    page: int
    page_size: int


@router.get("", response_model=TicketPage)
def list_tickets(
    page: int = Query(1, ge=1, le=1_000_000),
    page_size: int = Query(25, ge=1, le=100),
    status_filter: str | None = Query(None, alias="status"),
    event_type: str | None = None,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
) -> TicketPage:
    q = ticket_query(db, user)
    if status_filter:
        q = q.filter(Ticket.status == status_filter)
    if event_type:
        q = q.filter(Ticket.event_type == event_type)
    total = q.count()
    rows = q.order_by(Ticket.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return TicketPage(items=[summarize(t, user) for t in rows], total=total, page=page, page_size=page_size)


@router.get("/{ticket_id}", response_model=TicketDetail)
def get_ticket(
    ticket_id: DbId, db: Session = Depends(get_db), user: Principal = Depends(get_current_user)
) -> TicketDetail:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or not can_see_ticket(ticket, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    return detail(ticket, user)
