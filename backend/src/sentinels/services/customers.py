"""Customer 360 risk profiles and portfolio risk analytics (read models).

Days past due (DPD) is not a stored customer attribute. It is derived from the most recent
ticket input event of the customer that mentions DPD (for example "45 DPD" or "DPD: 127"),
which keeps the read model consistent with what the analysis agents see.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from sentinels.core.deps import Principal
from sentinels.domain import TicketStatus
from sentinels.models import Customer, InputEvent, Report, Ticket
from sentinels.services.views import can_see_ticket, visible_reports

_DPD_PATTERNS = (
    re.compile(r"(\d{1,4})\s*(?:dpd|days past due)", re.IGNORECASE),
    re.compile(r"dpd\s*[:=]?\s*(\d{1,4})", re.IGNORECASE),
)

MAX_TICKETS_PER_DOSSIER = 200


def parse_dpd(text: str | None) -> int | None:
    if not text:
        return None
    for pattern in _DPD_PATTERNS:
        m = pattern.search(text)
        if m:
            return int(m.group(1))
    return None


def coverage_pct(collateral: float | None, exposure: float | None) -> float | None:
    """Collateral / exposure as a percentage; None when exposure is zero or missing."""
    if not exposure or exposure <= 0:
        return None
    return round((collateral or 0.0) / exposure * 100, 1)


def latest_dpd(db: Session, customer_ids: list[str] | None = None) -> dict[str, int]:
    q = (
        db.query(Ticket.customer_id, InputEvent.details)
        .join(InputEvent, InputEvent.ticket_id == Ticket.id)
        .order_by(Ticket.customer_id, Ticket.id.desc())
    )
    if customer_ids is not None:
        if not customer_ids:
            return {}
        q = q.filter(Ticket.customer_id.in_(customer_ids))
    result: dict[str, int] = {}
    seen: set[str] = set()
    for cid, details in q.all():
        if cid in seen:
            continue
        dpd = parse_dpd(details)
        if dpd is not None:
            result[cid] = dpd
            seen.add(cid)
    return result


def _ticket_counts(db: Session, user: Principal) -> dict[str, tuple[int, int]]:
    q = db.query(Ticket.customer_id, Ticket.status, func.count(Ticket.id)).group_by(
        Ticket.customer_id, Ticket.status
    )
    if not user.sees_all_departments and user.department_id:
        q = q.filter(
            Ticket.id.in_(db.query(Report.ticket_id).filter(Report.department_id == user.department_id))
        )
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for cid, status, n in q.all():
        counts[cid][1] += n
        if status != TicketStatus.CLOSED:
            counts[cid][0] += n
    return {k: (v[0], v[1]) for k, v in counts.items()}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _filtered_query(
    db: Session,
    *,
    search: str | None,
    segment: str | None,
    region: str | None,
    stage: int | None,
    min_exposure: float | None,
):
    q = db.query(Customer)
    if search:
        term = f"%{_escape_like(search.strip())}%"
        q = q.filter(or_(Customer.name.ilike(term, escape="\\"), Customer.id.ilike(term, escape="\\")))
    if segment:
        q = q.filter(func.upper(Customer.segment) == segment.upper())
    if region:
        q = q.filter(func.lower(Customer.region) == region.lower())
    if stage is not None:
        q = q.filter(Customer.risk_stage == stage)
    if min_exposure is not None:
        q = q.filter(Customer.loan_size >= min_exposure)
    return q


def customer_row(c: Customer, counts: dict[str, tuple[int, int]], dpd: dict[str, int]) -> dict[str, Any]:
    open_n, total_n = counts.get(c.id, (0, 0))
    return {
        "id": c.id,
        "name": c.name,
        "segment": c.segment,
        "sector": c.sector,
        "region": c.region,
        "loan_size": c.loan_size,
        "risk_stage": c.risk_stage,
        "provisioning_rate": c.provisioning_rate,
        "credit_limit": c.credit_limit,
        "collateral_value": c.collateral_value,
        "on_watchlist": c.on_watchlist,
        "recovery_status": c.recovery_status,
        "collateral_coverage_pct": coverage_pct(c.collateral_value, c.loan_size),
        "days_past_due": dpd.get(c.id),
        "open_ticket_count": open_n,
        "total_ticket_count": total_n,
    }


def _summary(customers: list[Customer], counts: dict[str, tuple[int, int]]) -> dict[str, Any]:
    exposure = sum(c.loan_size for c in customers)
    collateral = sum(c.collateral_value for c in customers)
    n = len(customers)
    watch = [c for c in customers if c.risk_stage >= 2 or c.on_watchlist]
    provisions = sum(c.loan_size * c.provisioning_rate / 100 for c in customers)
    return {
        "customer_count": n,
        "total_exposure": round(exposure, 2),
        "total_collateral": round(collateral, 2),
        "collateral_coverage_pct": coverage_pct(collateral, exposure),
        "average_collateral_coverage_pct": (
            round(sum(coverage_pct(c.collateral_value, c.loan_size) or 0.0 for c in customers) / n, 1)
            if n
            else None
        ),
        "estimated_provisions": round(provisions, 2),
        "watchlist_count": len(watch),
        "watchlist_share_pct": round(len(watch) / n * 100, 1) if n else None,
        "watchlist_exposure": round(sum(c.loan_size for c in watch), 2),
        "open_ticket_count": sum(counts.get(c.id, (0, 0))[0] for c in customers),
    }


def list_customers(
    db: Session,
    user: Principal,
    *,
    page: int,
    page_size: int,
    search: str | None = None,
    segment: str | None = None,
    region: str | None = None,
    stage: int | None = None,
    min_exposure: float | None = None,
) -> dict[str, Any]:
    q = _filtered_query(
        db, search=search, segment=segment, region=region, stage=stage, min_exposure=min_exposure
    )
    total = q.count()
    rows = q.order_by(Customer.id).offset((page - 1) * page_size).limit(page_size).all()
    matched = q.all()
    counts = _ticket_counts(db, user)
    dpd = latest_dpd(db, [c.id for c in rows])
    return {
        "items": [customer_row(c, counts, dpd) for c in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": _summary(matched, counts),
        "filters": {
            "segments": sorted({s for (s,) in db.query(Customer.segment).distinct() if s}),
            "regions": sorted({r for (r,) in db.query(Customer.region).distinct() if r}),
            "stages": sorted({s for (s,) in db.query(Customer.risk_stage).distinct() if s is not None}),
        },
    }


def _group(
    customers: list[Customer],
    key: Any,
    counts: dict[str, tuple[int, int]],
    dpd: dict[str, int],
) -> list[dict[str, Any]]:
    groups: dict[Any, list[Customer]] = defaultdict(list)
    for c in customers:
        groups[key(c)].append(c)
    out = []
    for k in sorted(groups, key=lambda x: (str(type(x)), x)):
        members = groups[k]
        exposure = sum(c.loan_size for c in members)
        collateral = sum(c.collateral_value for c in members)
        observed = [dpd[c.id] for c in members if c.id in dpd]
        out.append(
            {
                "key": k,
                "customer_count": len(members),
                "total_exposure": round(exposure, 2),
                "total_collateral": round(collateral, 2),
                "collateral_coverage_pct": coverage_pct(collateral, exposure),
                "average_days_past_due": round(sum(observed) / len(observed), 1) if observed else None,
                "open_ticket_count": sum(counts.get(c.id, (0, 0))[0] for c in members),
            }
        )
    return out


def analytics_summary(db: Session, user: Principal) -> dict[str, Any]:
    customers = db.query(Customer).order_by(Customer.id).all()
    counts = _ticket_counts(db, user)
    dpd = latest_dpd(db)
    summary = _summary(customers, counts)
    observed = list(dpd.values())
    summary["average_days_past_due"] = round(sum(observed) / len(observed), 1) if observed else None
    return {
        "portfolio": summary,
        "by_stage": _group(customers, lambda c: c.risk_stage, counts, dpd),
        "by_segment": _group(customers, lambda c: c.segment, counts, dpd),
        "by_region": _group(customers, lambda c: c.region, counts, dpd),
    }


def customer_360(db: Session, user: Principal, customer_id: str) -> dict[str, Any] | None:
    c = db.get(Customer, customer_id)
    if c is None:
        return None
    counts = _ticket_counts(db, user)
    dpd = latest_dpd(db, [c.id])
    tickets = (
        db.query(Ticket)
        .options(selectinload(Ticket.reports).selectinload(Report.actions))
        .filter(Ticket.customer_id == c.id)
        .order_by(Ticket.id.desc())
        .limit(MAX_TICKETS_PER_DOSSIER)
        .all()
    )
    visible = [t for t in tickets if can_see_ticket(t, user)]
    ticket_rows = []
    report_rows = []
    action_rows = []
    for t in visible:
        reports = visible_reports(t, user)
        ticket_rows.append(
            {
                "id": t.id,
                "event_type": t.event_type,
                "status": t.status,
                "created_at": t.created_at,
                "updated_at": t.updated_at,
                "target_departments": t.target_departments or [],
                "report_count": len(reports),
            }
        )
        for r in reports:
            report_rows.append(
                {
                    "id": r.id,
                    "ticket_id": t.id,
                    "department_id": r.department_id,
                    "status": r.status,
                    "risk_level": r.risk_level,
                    "confidence": r.confidence,
                    "action_type": r.action_type,
                    "version": r.version,
                    "human_edited": r.human_edited,
                    "reviewed_by": r.reviewed_by,
                    "created_at": r.created_at,
                    "updated_at": r.updated_at,
                }
            )
            for a in r.actions:
                action_rows.append(
                    {
                        "id": a.id,
                        "report_id": r.id,
                        "ticket_id": t.id,
                        "department_id": a.department_id,
                        "action_type": a.action_type,
                        "status": a.status,
                        "summary": a.summary,
                        "guardrail_violations": a.guardrail_violations or [],
                        "approved_by": a.approved_by,
                        "created_at": a.created_at,
                    }
                )
    report_rows.sort(key=lambda r: (r["updated_at"], r["id"]), reverse=True)
    action_rows.sort(key=lambda a: (a["created_at"], a["id"]), reverse=True)
    row = customer_row(c, counts, dpd)
    row["collateral_coverage_ratio"] = (
        round(c.collateral_value / c.loan_size, 4) if c.loan_size and c.loan_size > 0 else None
    )
    row["utilisation_pct"] = coverage_pct(c.loan_size, c.credit_limit)
    return {
        "customer": row,
        "tickets": ticket_rows,
        "reports": report_rows,
        "actions": action_rows,
    }


__all__ = [
    "analytics_summary",
    "coverage_pct",
    "customer_360",
    "list_customers",
    "parse_dpd",
]
