"""Stage 1-2: event intake through the security gateway."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from sentinels.config import get_settings
from sentinels.core import audit
from sentinels.core.deps import Principal
from sentinels.core.events import broker
from sentinels.domain import QuarantineStatus, TicketStatus
from sentinels.logging import get_logger
from sentinels.models import Customer, InputEvent, QuarantinedEvent, Ticket
from sentinels.orchestrator.pipeline import dispatch, run_pipeline
from sentinels.security.injection import scan_payload
from sentinels.security.rate_limit import limiter
from sentinels.security.sanitizer import sanitize_text
from sentinels.security.validation import EventSubmission
from sentinels.services.sla import compute_due

log = get_logger(__name__)


def enforce_rate_limits(db: Session, user: Principal, ip: str) -> None:
    s = get_settings()
    for key, limit in (
        (f"events:ip:{ip}", s.rate_limit_ip_per_minute),
        (f"events:user:{user.username}", s.rate_limit_user_per_minute),
    ):
        allowed, retry = limiter.hit(key, limit)
        if not allowed:
            audit.record(
                db,
                "rate_limited",
                "user",
                user.username,
                actor=user.username,
                actor_role=user.role,
                details={"ip": ip, "bucket": key.split(":")[1]},
            )
            db.commit()
            broker.publish(
                "security_alert",
                {"kind": "rate_limited", "user": user.username, "ip": ip},
                audience="security",
            )
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded", headers={"Retry-After": str(retry)}
            )


def submit_event(
    db: Session, event: EventSubmission, user: Principal, ip: str
) -> tuple[Ticket, list[str], float]:
    payload: dict[str, Any] = event.model_dump(mode="json")
    scan = scan_payload(
        {"details": event.details, "metadata": event.metadata, "customer_id": event.customer_id}
    )
    if scan.blocked:
        q = QuarantinedEvent(
            submitted_by=user.username,
            client_ip=ip,
            customer_id=event.customer_id,
            event_type=event.event_type,
            payload=payload,
            score=scan.score,
            findings=[f.to_dict() for f in scan.findings],
            status=QuarantineStatus.QUARANTINED,
        )
        db.add(q)
        db.flush()
        audit.record(
            db,
            "event_quarantined",
            "quarantine",
            q.id,
            actor=user.username,
            actor_role=user.role,
            details={"score": scan.score, "tiers": scan.tiers, "ip": ip},
        )
        db.commit()
        log.warning(
            "event quarantined", extra={"quarantine_id": q.id, "score": scan.score, "tiers": scan.tiers}
        )
        broker.publish(
            "security_alert",
            {
                "kind": "prompt_injection",
                "quarantine_id": q.id,
                "score": scan.score,
                "tiers": scan.tiers,
                "user": user.username,
            },
            audience="security",
        )
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {
                "message": "Submission quarantined by the security layer",
                "quarantine_id": q.id,
                "tiers": scan.tiers,
            },
        )
    return create_ticket(db, event, user, scan.score, [f.to_dict() for f in scan.findings])


def create_ticket(
    db: Session, event: EventSubmission, user: Principal, score: float, findings: list[dict[str, Any]]
) -> tuple[Ticket, list[str], float]:
    customer = db.get(Customer, event.customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown customer_id")
    clean = sanitize_text(event.details, get_settings().max_details_length)
    ticket = Ticket(
        customer_id=customer.id,
        event_type=event.event_type,
        status=TicketStatus.ROUTING,
        created_by=user.username,
        target_departments=[],
    )
    db.add(ticket)
    db.flush()
    # Column defaults are applied at flush; set the SLA deadline from the stored creation time.
    ticket.sla_due_at = compute_due(ticket.created_at, ticket.event_type)
    db.add(
        InputEvent(
            ticket_id=ticket.id,
            source=event.source,
            details=clean.text,
            event_metadata=event.metadata,
            security_findings=findings,
        )
    )
    audit.record(
        db,
        "ticket_created",
        "ticket",
        ticket.id,
        actor=user.username,
        actor_role=user.role,
        ticket_id=ticket.id,
        details={
            "customer_id": customer.id,
            "event_type": event.event_type,
            "sanitization": clean.changes,
            "security_score": score,
        },
    )
    db.commit()
    broker.publish("ticket_created", {"ticket_id": ticket.id, "event_type": event.event_type})
    dispatch(run_pipeline, ticket.id)
    return ticket, clean.changes, score
