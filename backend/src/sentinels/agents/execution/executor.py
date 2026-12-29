"""Stage-6 execution agents: apply approved, policy-compliant actions to customer records."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sentinels.agents.execution.policies import evaluate
from sentinels.domain import ActionType
from sentinels.models import Customer, Report
from sentinels.schemas.agent import AgentReport

#: Summary stored for an action stopped by the guardrails; the violations carry the reasons.
BLOCKED_SUMMARY = "Blocked by guardrails"
#: Summary written by earlier releases for the same outcome (kept readable on existing data).
LEGACY_BLOCKED_SUMMARY = "Blocked by execution guardrails"


def display_summary(summary: str) -> str:
    """Map the legacy guardrail-block summary to the current wording for display and exports."""
    return BLOCKED_SUMMARY if summary == LEGACY_BLOCKED_SUMMARY else summary


@dataclass
class ExecutionResult:
    executed: bool
    summary: str
    changes: dict[str, Any] = field(default_factory=dict)
    violations: list[str] = field(default_factory=list)


def _change(customer: Customer, attr: str, new: Any, changes: dict[str, Any]) -> None:
    old = getattr(customer, attr)
    if old != new:
        changes[attr] = {"from": old, "to": new}
        setattr(customer, attr, new)


def execute(report: Report, customer: Customer) -> ExecutionResult:
    content = AgentReport.model_validate(report.content)
    decision = evaluate(report, content, customer)
    if not decision.allowed:
        return ExecutionResult(False, BLOCKED_SUMMARY, violations=decision.violations)

    p = content.parameters
    changes: dict[str, Any] = {}
    match content.action_type:
        case ActionType.RECLASSIFY_STAGE:
            _change(customer, "risk_stage", p.target_stage, changes)
            summary = f"Risk classification updated to IFRS 9 Stage {p.target_stage}"
        case ActionType.UPDATE_PROVISIONING:
            _change(customer, "provisioning_rate", p.provisioning_rate, changes)
            summary = f"Provisioning set to {p.provisioning_rate}% of exposure"
        case ActionType.ADJUST_CREDIT_LIMIT:
            new_limit = round(customer.credit_limit * (1 + (p.credit_limit_change_pct or 0) / 100), 2)
            _change(customer, "credit_limit", new_limit, changes)
            summary = f"Credit limit adjusted by {p.credit_limit_change_pct}%"
        case ActionType.RESTRUCTURING_OFFER:
            _change(customer, "recovery_status", "restructuring_offered", changes)
            summary = f"Restructuring offer issued ({p.moratorium_months or 0}-month moratorium)"
        case ActionType.UPDATE_COLLATERAL:
            required = round(customer.loan_size * (p.collateral_coverage_target or 100) / 100, 2)
            changes["collateral_required"] = required
            summary = f"Collateral top-up requested to reach {p.collateral_coverage_target}% coverage"
        case ActionType.FLAG_ANOMALY:
            _change(customer, "on_watchlist", True, changes)
            summary = "Customer added to the early-warning watchlist"
        case ActionType.RECOVERY_PROCEDURE:
            _change(customer, "recovery_status", "amicable_recovery", changes)
            summary = "Amicable recovery procedure opened"
        case ActionType.FIELD_VISIT:
            summary = "Field visit scheduled with the regional branch"
        case ActionType.REGULATORY_REPORT:
            summary = "Regulatory reporting update queued for BCT filing"
        case _:
            summary = "Monitoring recorded; no record changes"
    return ExecutionResult(True, summary, changes)
