"""Report review state machine (stage 5) and execution hand-off (stage 6).

pending_review --approve--> validated --(execution agent)--> executed | blocked
pending_review --reject--> reanalyzing --> pending_review | analysis_failed
analysis_failed --retry--> reanalyzing
pending_review | analysis_failed --edit--> pending_review (human_edited, version+1)

Transitions use a conditional UPDATE (WHERE status = expected) so two reviewers
racing on the same report can never both succeed.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.orm import Session

from sentinels.agents.analysis.departments import PROFILES
from sentinels.agents.execution.executor import execute
from sentinels.core import audit
from sentinels.core.deps import Principal
from sentinels.core.events import broker
from sentinels.domain import TERMINAL_REPORT_STATUSES, ReportStatus, TicketStatus
from sentinels.models import Action, Report, Ticket
from sentinels.schemas.agent import AgentReport

ALLOWED: dict[str, set[ReportStatus]] = {
    "approve": {ReportStatus.PENDING_REVIEW},
    "reject": {ReportStatus.PENDING_REVIEW},
    "retry": {ReportStatus.ANALYSIS_FAILED},
    "edit": {ReportStatus.PENDING_REVIEW, ReportStatus.ANALYSIS_FAILED},
}


def get_report_for(db: Session, report_id: int, user: Principal, *, act: bool) -> Report:
    report = db.get(Report, report_id)
    if report is None or not user.can_access_department(report.department_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    if act and not user.can_act_on_department(report.department_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only act on reports of your own department")
    return report


def _transition(db: Session, report: Report, verb: str, new_status: ReportStatus, user: Principal) -> None:
    current = report.status
    if current not in ALLOWED[verb]:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot {verb} a report in status '{current}'")
    result = db.execute(
        update(Report)
        .where(Report.id == report.id, Report.status == current)
        .values(status=new_status, reviewed_by=user.username)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Report was modified concurrently; reload and retry")
    db.refresh(report)


def refresh_ticket_status(db: Session, ticket: Ticket, *, force: bool = False) -> None:
    if not force and ticket.status in (TicketStatus.ROUTING, TicketStatus.ANALYZING):
        return
    if not ticket.reports:
        return
    statuses = {r.status for r in ticket.reports}
    if statuses <= set(TERMINAL_REPORT_STATUSES):
        ticket.status = TicketStatus.CLOSED
    elif statuses == {ReportStatus.ANALYSIS_FAILED}:
        ticket.status = TicketStatus.FAILED
    elif (
        statuses <= {ReportStatus.ANALYSIS_FAILED, ReportStatus.REANALYZING}
        and ReportStatus.REANALYZING in statuses
    ):
        ticket.status = TicketStatus.ANALYZING
    else:
        ticket.status = TicketStatus.AWAITING_REVIEW


def approve(db: Session, report: Report, user: Principal, comment: str | None) -> Action:
    _transition(db, report, "approve", ReportStatus.VALIDATED, user)
    audit.record(
        db,
        "report_validated",
        "report",
        report.id,
        actor=user.username,
        actor_role=user.role,
        ticket_id=report.ticket_id,
        department_id=report.department_id,
        details={"action_type": report.action_type, "comment": comment},
    )
    customer = report.ticket.customer
    result = execute(report, customer)
    report.status = ReportStatus.EXECUTED if result.executed else ReportStatus.BLOCKED
    action = Action(
        report_id=report.id,
        department_id=report.department_id,
        action_type=report.action_type or "unknown",
        status="executed" if result.executed else "blocked",
        summary=result.summary,
        changes=result.changes,
        guardrail_violations=result.violations,
        approved_by=user.username,
    )
    db.add(action)
    db.flush()
    audit.record(
        db,
        "action_executed" if result.executed else "action_blocked",
        "action",
        action.id,
        actor=f"execution-agent:{report.department_id}",
        actor_role="system",
        ticket_id=report.ticket_id,
        department_id=report.department_id,
        details={
            "approved_by": user.username,
            "summary": result.summary,
            "changes": result.changes,
            "violations": result.violations,
        },
    )
    refresh_ticket_status(db, report.ticket)
    db.commit()
    broker.publish(
        "report_validated",
        {
            "ticket_id": report.ticket_id,
            "report_id": report.id,
            "dept_id": report.department_id,
            "status": report.status,
            "action_status": action.status,
        },
        departments=[report.department_id],
    )
    return action


def reject(db: Session, report: Report, user: Principal, reason: str, retry: bool = False) -> None:
    verb = "retry" if retry else "reject"
    _transition(db, report, verb, ReportStatus.REANALYZING, user)
    audit.record(
        db,
        "report_retry" if retry else "report_rejected",
        "report",
        report.id,
        actor=user.username,
        actor_role=user.role,
        ticket_id=report.ticket_id,
        department_id=report.department_id,
        details={"reason": reason},
    )
    refresh_ticket_status(db, report.ticket, force=True)
    db.commit()
    broker.publish(
        "report_invalidated",
        {"ticket_id": report.ticket_id, "report_id": report.id, "dept_id": report.department_id},
        departments=[report.department_id],
    )


def edit(db: Session, report: Report, user: Principal, content: AgentReport | dict[str, Any]) -> Report:
    if report.status not in ALLOWED["edit"]:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot edit a report in status '{report.status}'")
    validated = content if isinstance(content, AgentReport) else AgentReport.model_validate(content)
    if validated.action_type not in PROFILES[report.department_id].allowed_actions:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            [
                {
                    "type": "value_error",
                    "loc": ["body", "content", "action_type"],
                    "msg": "action_type not allowed for this department",
                }
            ],
        )
    before = {
        "action_type": report.action_type,
        "parameters": dict((report.content or {}).get("parameters") or {}),
        "risk_level": report.risk_level,
        "confidence": report.confidence,
    }
    report.content = validated.model_dump(mode="json")
    report.risk_level, report.confidence = validated.risk_level, validated.confidence
    report.action_type = validated.action_type
    report.status, report.llm_error = ReportStatus.PENDING_REVIEW, None
    report.human_edited, report.version = True, report.version + 1
    report.reviewed_by = user.username
    audit.record(
        db,
        "report_modified",
        "report",
        report.id,
        actor=user.username,
        actor_role=user.role,
        ticket_id=report.ticket_id,
        department_id=report.department_id,
        details={
            "before": before,
            "after": {
                "action_type": validated.action_type,
                "parameters": validated.parameters.model_dump(mode="json"),
                "risk_level": validated.risk_level,
                "confidence": validated.confidence,
            },
        },
    )
    refresh_ticket_status(db, report.ticket, force=True)
    db.commit()
    broker.publish(
        "report_modified",
        {"ticket_id": report.ticket_id, "report_id": report.id, "dept_id": report.department_id},
        departments=[report.department_id],
    )
    return report
