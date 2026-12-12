"""Deterministic offline provider.

Extracts risk signals from the event with simple rules and writes a realistic,
schema-valid JSON report for each department. Same input -> same output, so demos
and CI are reproducible without any API key.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from sentinels.agents.llm.base import LLMRequest
from sentinels.domain import ActionType, DepartmentId, RiskLevel


@dataclass
class Signals:
    dpd: int
    turnover_drop: float
    missed_installments: int
    coverage_ratio: float | None
    cash_anomaly: bool
    late_filing: bool
    sector_stress: bool
    defaulted: bool
    restructuring_request: bool
    regulatory: bool
    cooperative: bool | None
    score: int
    risk: RiskLevel


def _num(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


def extract_signals(details: str, risk_stage: int, event_type: str) -> Signals:
    t = details.lower()
    dpd = int(_num(r"(\d{1,4})\s*(?:dpd|days past due)", t) or _num(r"dpd[:\s]*(\d{1,4})", t) or 0)
    drop = (
        _num(
            r"(?:turnover|revenue)[^.%]{0,40}?(?:down|dropped|decline[d]?|fell)[^.%\d]{0,15}(\d{1,3})\s*%", t
        )
        or _num(r"(\d{1,3})\s*%[^.]{0,30}(?:drop|decline|decrease)", t)
        or 0.0
    )
    missed = int(_num(r"(\d+)\s+missed installments?", t) or 0)
    coverage = _num(r"coverage ratio[^\d]{0,10}(\d{1,3}(?:[.,]\d+)?)\s*%", t)
    cash = bool(re.search(r"cash withdrawals?|unusual (?:transactions|pattern)|behaviou?ral anomal", t))
    late = "late filing" in t or "overdue by" in t
    stress = bool(
        re.search(
            r"sector (?:is )?under (?:macro )?stress|sector stress|margins? (?:compressed|squeezed)|bankrupt",
            t,
        )
    )
    defaulted = event_type in ("default", "npl_alert") or "defaulted" in t or "formal default" in t
    restruct = "restructur" in t or "moratorium" in t
    regulatory = event_type == "regulatory_inquiry" or "circular" in t
    cooperative: bool | None = None
    if "uncooperative" in t or "not reachable" in t:
        cooperative = False
    elif "cooperative" in t or "proactive" in t:
        cooperative = True

    score = 0
    score += 3 if dpd > 90 else 2 if dpd > 30 else 1 if dpd > 0 else 0
    score += 2 if drop >= 30 else 1 if drop >= 15 else 0
    score += min(missed, 2)
    score += 2 if coverage is not None and coverage < 80 else 0
    score += int(cash) + int(late) + int(stress)
    score += 3 if defaulted else 0
    score += 1 if risk_stage >= 2 else 0
    score -= 1 if cooperative else 0
    risk = (
        RiskLevel.CRITICAL
        if score >= 8
        else RiskLevel.HIGH
        if score >= 5
        else RiskLevel.MEDIUM
        if score >= 2
        else RiskLevel.LOW
    )
    return Signals(
        dpd,
        drop,
        missed,
        coverage,
        cash,
        late,
        stress,
        defaulted,
        restruct,
        regulatory,
        cooperative,
        score,
        risk,
    )


def _factors(s: Signals) -> list[str]:
    out = []
    if s.dpd:
        out.append(f"{s.dpd} days past due")
    if s.missed_installments:
        out.append(f"{s.missed_installments} missed installments")
    if s.turnover_drop:
        out.append(f"turnover down {s.turnover_drop:.0f}%")
    if s.coverage_ratio is not None:
        out.append(f"collateral coverage {s.coverage_ratio:.1f}%")
    if s.cash_anomaly:
        out.append("behavioural / cash-flow anomalies")
    if s.late_filing:
        out.append("late financial statements")
    if s.sector_stress:
        out.append("sector under stress")
    if s.defaulted:
        out.append("formal default status")
    if s.cooperative is True:
        out.append("borrower cooperative")
    if s.cooperative is False:
        out.append("borrower uncooperative")
    return out or ["no material deterioration signal"]


def _confidence(s: Signals, base: float) -> float:
    evidence = len([f for f in _factors(s) if f != "no material deterioration signal"])
    return round(min(0.95, base + 0.04 * evidence), 2)


def build_report(dept: str, ctx: dict[str, object]) -> dict[str, object]:
    details = str(ctx.get("details", ""))
    stage = int(ctx.get("risk_stage", 1))  # type: ignore[call-overload]
    loan = float(ctx.get("loan_size", 0.0))  # type: ignore[arg-type]
    name = str(ctx.get("customer_name", "the borrower"))
    s = extract_signals(details, stage, str(ctx.get("event_type", "")))
    factors = _factors(s)
    summary = ", ".join(factors[:4])
    loan_m = f"TND {loan / 1_000_000:.1f}M"
    risk = s.risk
    params: dict[str, object] = {}

    if dept == DepartmentId.RISQUE:
        target = min(3, stage + 1) if risk in (RiskLevel.HIGH, RiskLevel.CRITICAL) and stage < 3 else stage
        if s.dpd > 90 or s.defaulted:
            target = 3
        if target > stage:
            action, params = ActionType.RECLASSIFY_STAGE, {"target_stage": target}
            text = (
                f"Reclassify {name} from IFRS 9 Stage {stage} to Stage {target} under BCT Circular 91-24 "
                f"and raise provisions accordingly."
            )
        else:
            action, text = ActionType.MONITOR, f"Keep {name} at Stage {stage}; reinforce monthly monitoring."
        analysis = (
            f"Credit deterioration review for {name} ({loan_m}). Signals: {summary}. "
            f"Composite risk score {s.score} -> {risk.value} risk."
        )
    elif dept == DepartmentId.GGEI:
        if s.restructuring_request or risk in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            months = 6 if risk != RiskLevel.CRITICAL else 12
            action, params = (
                ActionType.RESTRUCTURING_OFFER,
                {"moratorium_months": months, "rate_reduction_points": 1.5},
            )
            text = f"Offer a {months}-month principal moratorium with a 1.5pt rate reduction, conditional on a collateral top-up."
        else:
            action, text = ActionType.MONITOR, "No restructuring needed; re-score at next quarterly review."
        analysis = (
            f"Corporate credit re-scoring for {name}: {summary}. Debt service capacity "
            f"{'is impaired' if s.score >= 5 else 'remains acceptable'} at {loan_m} exposure."
        )
    elif dept == DepartmentId.DATA:
        if s.cash_anomaly or s.score >= 5:
            action, text = (
                ActionType.FLAG_ANOMALY,
                "Flag the account for behavioural monitoring and add it to the early-warning watchlist.",
            )
        else:
            action, text = ActionType.MONITOR, "No anomalous pattern detected; keep standard monitoring."
        analysis = (
            f"Transaction analytics for {name}: {summary}. Pattern similarity to past NPL cohorts is "
            f"{'high' if s.score >= 6 else 'moderate' if s.score >= 3 else 'low'}."
        )
    elif dept == DepartmentId.SFAX:
        action = ActionType.FIELD_VISIT if s.score >= 2 else ActionType.MONITOR
        text = (
            "Schedule a site visit within 10 days and meet the owner to confirm order book and cooperation."
            if action == ActionType.FIELD_VISIT
            else "Maintain regular relationship-manager contact."
        )
        coop = {True: "cooperative", False: "uncooperative", None: "not yet assessed"}[s.cooperative]
        analysis = f"Regional branch view on {name}: borrower attitude {coop}; local signals: {summary}."
    elif dept == DepartmentId.ALM:
        rate = {RiskLevel.LOW: 1.0, RiskLevel.MEDIUM: 5.0, RiskLevel.HIGH: 15.0, RiskLevel.CRITICAL: 40.0}[
            risk
        ]
        impact = loan * rate / 100
        action, params = ActionType.UPDATE_PROVISIONING, {"provisioning_rate": rate}
        if s.regulatory:
            action, params = ActionType.REGULATORY_REPORT, {}
            text = (
                "Recalculate provisioning under the new circular and file the BCT regulatory report update."
            )
        else:
            text = f"Set provisioning at {rate:.0f}% of exposure (TND {impact / 1000:,.0f}K)."
        analysis = (
            f"Capital impact for {name}: provisioning of {rate:.0f}% implies TND {impact / 1000:,.0f}K, "
            f"about {impact / 1e6 * 4:.1f} bps cost-of-risk on a TND 25bn book."
        )
    elif dept == DepartmentId.GARANTIES:
        cov = s.coverage_ratio
        target = 100.0 if (cov is None or cov < 100) else cov
        action, params = ActionType.UPDATE_COLLATERAL, {"collateral_coverage_target": target}
        text = (
            f"Request a collateral top-up to reach {target:.0f}% coverage and refresh valuations."
            if cov is None or cov < 100
            else "Coverage adequate; refresh the valuation reports."
        )
        cov_txt = f"current coverage {cov:.1f}%" if cov is not None else "coverage to be revalued"
        analysis = f"Collateral review for {name} ({loan_m}): {cov_txt}; signals: {summary}."
    elif dept == DepartmentId.RECOUVREMENT:
        if s.defaulted or s.dpd > 90:
            action = ActionType.RECOVERY_PROCEDURE
            text = (
                "Open amicable recovery; if no agreement within 30 days, escalate to judicial recovery."
                if s.cooperative is not True
                else "Negotiate an amicable repayment plan with the cooperative owner."
            )
        else:
            action, params = (
                ActionType.RESTRUCTURING_OFFER,
                {"moratorium_months": 3, "rate_reduction_points": 0.5},
            )
            text = "Propose an early amicable settlement before delinquency worsens."
        analysis = f"Recovery assessment for {name}: {summary}. Recovery priority {risk.value}."
    else:
        action, text = ActionType.MONITOR, "Review manually."
        analysis = f"General review of {name}: {summary}."

    return {
        "analysis": analysis,
        "proposed_action": text,
        "action_type": action.value,
        "parameters": params,
        "confidence": _confidence(s, 0.62),
        "risk_level": risk.value,
        "key_factors": factors[:6],
    }


class MockProvider:
    name = "mock"

    def complete(self, request: LLMRequest) -> str:
        return json.dumps(build_report(request.department_id, request.context))
