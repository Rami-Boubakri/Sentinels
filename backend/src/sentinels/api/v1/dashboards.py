from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from sentinels.agents.analysis.departments import PROFILES
from sentinels.core.deps import Principal, get_current_user
from sentinels.db import get_db
from sentinels.domain import QuarantineStatus, ReportStatus, TicketStatus
from sentinels.models import Action, Customer, QuarantinedEvent, Report, Ticket
from sentinels.services import sla
from sentinels.services.views import ticket_query

router = APIRouter()


def _counts(db: Session, column: Any, *filters: Any) -> dict[str, int]:
    return dict(db.query(column, func.count()).filter(*filters).group_by(column).all())


def sla_summary(db: Session, user: Principal) -> dict[str, int]:
    now = datetime.now(UTC)
    base = ticket_query(db, user)
    row = base.with_entities(
        *[func.coalesce(func.sum(case((sla.status_filter(s, now), 1), else_=0)), 0) for s in sla.SLA_STATUSES]
    ).one()
    return {s: int(v or 0) for s, v in zip(sla.SLA_STATUSES, row, strict=True)}


@router.get("/unified")
def unified(db: Session = Depends(get_db), user: Principal = Depends(get_current_user)) -> dict[str, Any]:
    if not user.sees_all_departments:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Unified dashboard is restricted to oversight roles")
    tickets = _counts(db, Ticket.status)
    reports = _counts(db, Report.status)
    risk = _counts(db, Report.risk_level, Report.risk_level.isnot(None))
    per_dept: dict[str, dict[str, int]] = {d: {} for d in PROFILES}
    for dept_id, r_status, cnt in (
        db.query(Report.department_id, Report.status, func.count())
        .group_by(Report.department_id, Report.status)
        .all()
    ):
        if dept_id in per_dept:
            per_dept[dept_id][r_status] = int(cnt)
    actions = _counts(db, Action.status)
    return {
        "tickets": {
            "total": sum(tickets.values()),
            "by_status": tickets,
            "open": sum(v for k, v in tickets.items() if k != TicketStatus.CLOSED),
        },
        "reports": {
            "total": sum(reports.values()),
            "by_status": reports,
            "pending_review": reports.get(ReportStatus.PENDING_REVIEW, 0),
            "failed": reports.get(ReportStatus.ANALYSIS_FAILED, 0),
        },
        "risk_distribution": risk,
        "actions": actions,
        "departments": [{"id": d, "name": p.name, **{"by_status": per_dept[d]}} for d, p in PROFILES.items()],
        "sla": sla_summary(db, user),
        "watchlist": db.query(Customer).filter(Customer.on_watchlist.is_(True)).count(),
        "quarantine_open": db.query(QuarantinedEvent)
        .filter(QuarantinedEvent.status == QuarantineStatus.QUARANTINED)
        .count(),
    }


@router.get("/department/{department_id}")
def department(
    department_id: str, db: Session = Depends(get_db), user: Principal = Depends(get_current_user)
) -> dict[str, Any]:
    if department_id not in PROFILES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown department")
    if not user.can_access_department(department_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only view your own department")
    by_status = _counts(db, Report.status, Report.department_id == department_id)
    risk = _counts(
        db, Report.risk_level, Report.department_id == department_id, Report.risk_level.isnot(None)
    )
    actions = _counts(db, Action.status, Action.department_id == department_id)
    avg_conf = db.query(func.avg(Report.confidence)).filter(Report.department_id == department_id).scalar()
    return {
        "department": {"id": department_id, "name": PROFILES[department_id].name},
        "reports": {
            "total": sum(by_status.values()),
            "by_status": by_status,
            "pending_review": by_status.get(ReportStatus.PENDING_REVIEW, 0),
        },
        "risk_distribution": risk,
        "actions": actions,
        "average_confidence": round(float(avg_conf), 3) if avg_conf is not None else None,
    }
