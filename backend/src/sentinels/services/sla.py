"""Ticket SLA deadlines and derived SLA status.

Each ticket gets a resolution deadline at intake, sized by the urgency of the event type.
The status is derived on read (never stored) so it always reflects the current clock:

- met: the ticket was closed on or before its deadline;
- breached: the deadline passed before the ticket was closed (or before now, if still open);
- at_risk: the ticket is open and at most 25% of its SLA window remains;
- on_track: the ticket is open with more than 25% of its window remaining.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, case, or_

from sentinels.domain import TicketStatus
from sentinels.models import Ticket

SLA_HOURS: dict[str, int] = {
    "default": 4,
    "suspicious_transaction": 4,
    "fraud": 4,
    "early_warning": 24,
    "rating_downgrade": 24,
    "missed_installment": 24,
}
DEFAULT_SLA_HOURS = 48
AT_RISK_FRACTION = 0.25

SLA_STATUSES = ("on_track", "at_risk", "breached", "met")


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def sla_hours(event_type: str) -> int:
    return SLA_HOURS.get(event_type, DEFAULT_SLA_HOURS)


def compute_due(created_at: datetime, event_type: str) -> datetime:
    return aware(created_at) + timedelta(hours=sla_hours(event_type))


def due_at(ticket: Ticket) -> datetime:
    """Stored deadline, or the deterministic value for rows created before the SLA migration."""
    if ticket.sla_due_at is not None:
        return aware(ticket.sla_due_at)
    return compute_due(ticket.created_at, ticket.event_type)


def _completed_at(ticket: Ticket) -> datetime | None:
    return aware(ticket.updated_at) if ticket.status == TicketStatus.CLOSED else None


def sla_status(ticket: Ticket, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    due = due_at(ticket)
    completed = _completed_at(ticket)
    if completed is not None:
        return "met" if completed <= due else "breached"
    if now > due:
        return "breached"
    window = (due - aware(ticket.created_at)).total_seconds()
    remaining = (due - now).total_seconds()
    if window > 0 and remaining <= AT_RISK_FRACTION * window:
        return "at_risk"
    return "on_track"


def sla_remaining_minutes(ticket: Ticket, now: datetime | None = None) -> int:
    """Minutes until the deadline (negative once overdue). Closed tickets freeze at completion."""
    now = now or datetime.now(UTC)
    reference = _completed_at(ticket) or now
    seconds = (due_at(ticket) - reference).total_seconds()
    return math.floor(seconds / 60) if seconds >= 0 else -math.ceil(-seconds / 60)


def sla_fields(ticket: Ticket, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    return {
        "sla_due_at": due_at(ticket),
        "sla_status": sla_status(ticket, now),
        "sla_remaining_minutes": sla_remaining_minutes(ticket, now),
    }


def _due_expr() -> ColumnElement[Any]:
    hours = case(
        *[(Ticket.event_type == k, v) for k, v in SLA_HOURS.items()],
        else_=DEFAULT_SLA_HOURS,
    )
    return case(
        (Ticket.sla_due_at.isnot(None), Ticket.sla_due_at),
        else_=Ticket.created_at + hours * timedelta(hours=1),
    )


def status_filter(status: str, now: datetime | None = None) -> ColumnElement[bool]:
    """SQL predicate equivalent to sla_status() for list filtering."""
    now = now or datetime.now(UTC)
    due = _due_expr()
    closed = Ticket.status == TicketStatus.CLOSED
    open_ = Ticket.status != TicketStatus.CLOSED
    quarter = (due - Ticket.created_at) * AT_RISK_FRACTION
    if status == "met":
        return and_(closed, Ticket.updated_at <= due)
    if status == "breached":
        return or_(and_(closed, Ticket.updated_at > due), and_(open_, now > due))
    if status == "at_risk":
        return and_(open_, now <= due, (due - now) <= quarter)
    if status == "on_track":
        return and_(open_, now <= due, (due - now) > quarter)
    raise ValueError(f"unknown SLA status: {status}")
