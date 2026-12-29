"""Orchestrator (stage 3-4): routes a ticket and runs department agents, parallel within a stage."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from sqlalchemy.orm import Session

from sentinels.agents.analysis.agent import AnalysisAgent, AnalysisOutcome
from sentinels.agents.llm.factory import get_provider
from sentinels.config import get_settings
from sentinels.core import audit
from sentinels.core.events import broker
from sentinels.db import SessionLocal
from sentinels.domain import EventType, ReportStatus, TicketStatus
from sentinels.logging import get_logger
from sentinels.models import Customer, Report, Ticket
from sentinels.orchestrator.routing_matrix import CustomerProfile, route
from sentinels.services.reports import refresh_ticket_status

log = get_logger(__name__)
_pipeline_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="pipeline")


def build_context(ticket: Ticket, customer: Customer, prior: list[str]) -> dict[str, Any]:
    return {
        "customer_name": customer.name,
        "segment": customer.segment,
        "sector": customer.sector,
        "region": customer.region,
        "loan_size": customer.loan_size,
        "risk_stage": customer.risk_stage,
        "event_type": ticket.event_type,
        "details": ticket.input_event.details if ticket.input_event else "",
        "prior_findings": prior,
    }


def apply_outcome(db: Session, report: Report, outcome: AnalysisOutcome) -> None:
    report.llm_provider = outcome.provider
    if outcome.report is not None:
        report.content = outcome.report.model_dump(mode="json")
        report.risk_level = outcome.report.risk_level
        report.confidence = outcome.report.confidence
        report.action_type = outcome.report.action_type
        report.llm_error = None
        report.status = ReportStatus.PENDING_REVIEW
    else:
        report.content = {}
        report.risk_level = report.confidence = report.action_type = None
        report.llm_error = outcome.error
        report.status = ReportStatus.ANALYSIS_FAILED


def run_pipeline(ticket_id: int) -> None:
    db = SessionLocal()
    try:
        _run(db, ticket_id)
    except Exception:
        log.exception("pipeline crashed", extra={"ticket_id": ticket_id})
        db.rollback()
        ticket = db.get(Ticket, ticket_id)
        if ticket:
            ticket.status = TicketStatus.FAILED
            audit.record(db, "pipeline_failed", "ticket", ticket_id, ticket_id=ticket_id)
            db.commit()
            broker.publish("ticket_failed", {"ticket_id": ticket_id}, departments=ticket.target_departments)
    finally:
        db.close()


def _run(db: Session, ticket_id: int) -> None:
    settings = get_settings()
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        return
    customer = ticket.customer
    stages = route(
        EventType(ticket.event_type),
        CustomerProfile(customer.segment, customer.region, customer.loan_size, customer.risk_stage),
    )
    targets = [d for stage in stages for d in stage]
    ticket.target_departments = targets
    ticket.status = TicketStatus.ANALYZING
    audit.record(
        db,
        "routing_complete",
        "ticket",
        ticket.id,
        ticket_id=ticket.id,
        details={"stages": stages, "event_type": ticket.event_type},
    )
    db.commit()
    broker.publish(
        "routing_complete",
        {"ticket_id": ticket.id, "stages": stages, "target_depts": targets},
        departments=targets,
    )

    provider = get_provider()
    prior: list[str] = []
    with ThreadPoolExecutor(max_workers=settings.agent_max_workers, thread_name_prefix="agent") as pool:
        for stage in stages:
            context = build_context(ticket, customer, list(prior))
            futures = {}
            for dept in stage:
                broker.publish("agent_started", {"ticket_id": ticket.id, "dept_id": dept}, departments=[dept])
                futures[pool.submit(AnalysisAgent(dept, provider).analyze, context)] = dept
            for future in as_completed(futures):
                outcome = future.result()
                report = Report(ticket_id=ticket.id, department_id=outcome.department_id)
                apply_outcome(db, report, outcome)
                db.add(report)
                db.flush()
                audit.record(
                    db,
                    "agent_done" if outcome.report else "agent_failed",
                    "report",
                    report.id,
                    ticket_id=ticket.id,
                    department_id=report.department_id,
                    details={
                        "status": report.status,
                        "risk_level": report.risk_level,
                        "action_type": report.action_type,
                        "provider": outcome.provider,
                        "error": outcome.error,
                    },
                )
                db.commit()
                broker.publish(
                    "agent_done",
                    {
                        "ticket_id": ticket.id,
                        "dept_id": report.department_id,
                        "report_id": report.id,
                        "status": report.status,
                    },
                    departments=[report.department_id],
                )
                if outcome.report:
                    prior.append(
                        f"{report.department_id}: {outcome.report.risk_level} risk, "
                        f"proposes {outcome.report.action_type}"
                    )
    db.refresh(ticket)
    refresh_ticket_status(db, ticket, force=True)
    audit.record(
        db,
        "analysis_complete",
        "ticket",
        ticket.id,
        ticket_id=ticket.id,
        details={"reports": len(targets), "ticket_status": ticket.status},
    )
    db.commit()
    broker.publish(
        "analysis_complete", {"ticket_id": ticket.id, "total_reports": len(targets)}, departments=targets
    )


def reanalyze(report_id: int) -> None:
    db = SessionLocal()
    try:
        report = db.get(Report, report_id)
        if report is None or report.status != ReportStatus.REANALYZING:
            return
        ticket = report.ticket
        prior = [
            f"{r.department_id}: {r.risk_level} risk, proposes {r.action_type}"
            for r in ticket.reports
            if r.id != report.id and r.risk_level
        ]
        outcome = AnalysisAgent(report.department_id, get_provider()).analyze(
            build_context(ticket, ticket.customer, prior)
        )
        apply_outcome(db, report, outcome)
        report.version += 1
        report.human_edited = False
        db.flush()
        db.refresh(ticket)
        refresh_ticket_status(db, ticket, force=True)
        audit.record(
            db,
            "agent_reanalysis_done",
            "report",
            report.id,
            ticket_id=ticket.id,
            department_id=report.department_id,
            details={"status": report.status, "version": report.version, "ticket_status": ticket.status},
        )
        db.commit()
        broker.publish(
            "agent_done",
            {
                "ticket_id": ticket.id,
                "dept_id": report.department_id,
                "report_id": report.id,
                "status": report.status,
                "reanalysis": True,
            },
            departments=[report.department_id],
        )
    except Exception:
        log.exception("reanalysis crashed", extra={"report_id": report_id})
        db.rollback()
    finally:
        db.close()


def dispatch(fn: Any, *args: Any) -> None:
    if get_settings().pipeline_sync:
        fn(*args)
    else:
        _pipeline_pool.submit(fn, *args)


def shutdown() -> None:
    _pipeline_pool.shutdown(wait=False, cancel_futures=True)
