from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, selectinload

from sentinels.core import audit
from sentinels.core.deps import DbId, Principal, get_current_user
from sentinels.db import get_db
from sentinels.models import Ticket
from sentinels.schemas.api import TicketDetail, TicketSummary
from sentinels.services import exports, sla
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
    sla_status: Literal["on_track", "at_risk", "breached", "met"] | None = Query(
        None, description="Filter by derived SLA status"
    ),
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
) -> TicketPage:
    q = ticket_query(db, user)
    if status_filter:
        q = q.filter(Ticket.status == status_filter)
    if event_type:
        q = q.filter(Ticket.event_type == event_type)
    if sla_status:
        q = q.filter(sla.status_filter(sla_status))
    total = q.count()
    rows = (
        q.options(selectinload(Ticket.reports))
        .order_by(Ticket.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return TicketPage(items=[summarize(t, user) for t in rows], total=total, page=page, page_size=page_size)


@router.get("/{ticket_id}", response_model=TicketDetail)
def get_ticket(
    ticket_id: DbId, db: Session = Depends(get_db), user: Principal = Depends(get_current_user)
) -> TicketDetail:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or not can_see_ticket(ticket, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    return detail(ticket, user)


HTML_EXPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'"


@router.get(
    "/{ticket_id}/export",
    response_class=Response,
    responses={
        200: {
            "description": "Compliance dossier as JSON or printable HTML",
            "content": {
                "application/json": {"schema": {"type": "object"}},
                "text/html": {"schema": {"type": "string"}},
            },
        }
    },
)
def export_ticket(
    ticket_id: DbId,
    format: Literal["json", "html"] = Query("json"),
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
) -> Response:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or not can_see_ticket(ticket, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    dossier = exports.ticket_dossier(db, user, ticket)
    ref = f"TKT-{ticket.id:04d}"
    if format == "html":
        response = Response(
            content=exports.dossier_html(dossier),
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Security-Policy": HTML_EXPORT_CSP,
                "Content-Disposition": f'inline; filename="sentinels-dossier-{ref}.html"',
            },
        )
    else:
        response = Response(
            content=exports.canonical_json(dossier),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="sentinels-dossier-{ref}.json"'},
        )
    audit.record(
        db,
        "ticket.exported",
        "ticket",
        ticket.id,
        actor=user.username,
        actor_role=user.role,
        ticket_id=ticket.id,
        details={"ticket_id": ticket.id, "format": format, "dossier_sha256": dossier["dossier_sha256"]},
    )
    db.commit()
    return response
