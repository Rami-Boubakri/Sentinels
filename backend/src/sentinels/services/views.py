"""Read-model helpers that apply RBAC visibility."""

from __future__ import annotations

from sqlalchemy.orm import Session

from sentinels.core.deps import Principal
from sentinels.domain import RISK_ORDER, ReportStatus, RiskLevel
from sentinels.models import Report, Ticket
from sentinels.schemas.api import CustomerOut, ReportOut, TicketDetail, TicketSummary
from sentinels.services.sla import sla_fields

REVIEWED = {ReportStatus.VALIDATED, ReportStatus.EXECUTED, ReportStatus.BLOCKED}


def visible_reports(ticket: Ticket, user: Principal) -> list[Report]:
    return [r for r in ticket.reports if user.can_access_department(r.department_id)]


def can_see_ticket(ticket: Ticket, user: Principal) -> bool:
    return user.sees_all_departments or (user.department_id in (ticket.target_departments or []))


def _highest(reports: list[Report]) -> str | None:
    levels = [RiskLevel(r.risk_level) for r in reports if r.risk_level]
    return max(levels, key=lambda lv: RISK_ORDER[lv]).value if levels else None


def summarize(ticket: Ticket, user: Principal) -> TicketSummary:
    reports = visible_reports(ticket, user)
    return TicketSummary(
        id=ticket.id,
        customer_id=ticket.customer_id,
        customer_name=ticket.customer.name if ticket.customer else "",
        event_type=ticket.event_type,
        status=ticket.status,
        created_by=ticket.created_by,
        created_at=ticket.created_at,
        target_departments=ticket.target_departments or [],
        report_count=len(reports),
        reviewed_count=sum(r.status in REVIEWED for r in reports),
        highest_risk=_highest(reports),
        **sla_fields(ticket),
    )


def detail(ticket: Ticket, user: Principal) -> TicketDetail:
    s = summarize(ticket, user)
    ev = ticket.input_event
    return TicketDetail(
        **s.model_dump(),
        details=ev.details if ev else "",
        metadata=ev.event_metadata if ev else {},
        customer=CustomerOut.model_validate(ticket.customer) if ticket.customer else None,
        reports=[ReportOut.model_validate(r) for r in visible_reports(ticket, user)],
    )


def ticket_query(db: Session, user: Principal):
    q = db.query(Ticket)
    if not user.sees_all_departments and user.department_id:
        q = q.filter(
            Ticket.id.in_(db.query(Report.ticket_id).filter(Report.department_id == user.department_id))
        )
    return q
