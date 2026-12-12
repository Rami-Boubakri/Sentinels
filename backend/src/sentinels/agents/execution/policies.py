"""Deterministic guardrails evaluated before any stage-6 execution.

LLM output is advisory; these rules decide whether an approved recommendation may
actually change customer records. Violations block execution and are audited.
"""

from __future__ import annotations

from dataclasses import dataclass

from sentinels.agents.analysis.departments import PROFILES
from sentinels.config import get_settings
from sentinels.domain import RISK_ORDER, ActionType, ReportStatus, RiskLevel
from sentinels.models import Customer, Report
from sentinels.schemas.agent import AgentReport


@dataclass
class PolicyDecision:
    allowed: bool
    violations: list[str]


def evaluate(report: Report, content: AgentReport, customer: Customer) -> PolicyDecision:
    v: list[str] = []
    settings = get_settings()
    p = content.parameters
    risk = RiskLevel(content.risk_level)
    if report.status != ReportStatus.VALIDATED:
        v.append("report must be human-validated before execution")
    if report.llm_error:
        v.append("reports produced by a failed analysis cannot be executed")
    if content.action_type not in PROFILES[report.department_id].allowed_actions:
        v.append(f"{content.action_type} is outside the mandate of {report.department_id}")
    if content.confidence < settings.min_execution_confidence and not report.human_edited:
        v.append(f"confidence {content.confidence:.2f} below minimum {settings.min_execution_confidence:.2f}")

    match content.action_type:
        case ActionType.RECLASSIFY_STAGE:
            if p.target_stage is None:
                v.append("target_stage is required")
            elif p.target_stage < customer.risk_stage:
                v.append("stage upgrades (risk reduction) require credit committee approval")
            elif (
                p.target_stage - customer.risk_stage > 1 and RISK_ORDER[risk] < RISK_ORDER[RiskLevel.CRITICAL]
            ):
                v.append("multi-stage jumps are only allowed for critical risk")
        case ActionType.UPDATE_PROVISIONING:
            if p.provisioning_rate is None:
                v.append("provisioning_rate is required")
            elif abs(p.provisioning_rate - customer.provisioning_rate) > 50:
                v.append("provisioning change above 50 points requires committee approval")
        case ActionType.ADJUST_CREDIT_LIMIT:
            if p.credit_limit_change_pct is None:
                v.append("credit_limit_change_pct is required")
            elif p.credit_limit_change_pct > 0:
                v.append("automatic credit limit increases are not permitted")
        case ActionType.RESTRUCTURING_OFFER:
            if (p.moratorium_months or 0) > 12:
                v.append("moratorium longer than 12 months requires committee approval")
            if (p.rate_reduction_points or 0) > 3:
                v.append("rate reduction above 3 points requires committee approval")
        case ActionType.UPDATE_COLLATERAL:
            if p.collateral_coverage_target is None or not 80 <= p.collateral_coverage_target <= 150:
                v.append("collateral_coverage_target must be between 80% and 150%")
        case ActionType.RECOVERY_PROCEDURE:
            if RISK_ORDER[risk] < RISK_ORDER[RiskLevel.HIGH]:
                v.append("recovery procedures require high or critical risk")
        case _:
            pass
    return PolicyDecision(not v, v)
