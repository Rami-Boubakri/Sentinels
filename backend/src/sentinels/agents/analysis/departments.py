"""Department analysis agent definitions (stage 4)."""

from __future__ import annotations

from dataclasses import dataclass

from sentinels.domain import ActionType as A
from sentinels.domain import DepartmentId as D


@dataclass(frozen=True)
class DepartmentProfile:
    id: D
    name: str
    role: str
    allowed_actions: frozenset[A]


PROFILES: dict[str, DepartmentProfile] = {
    p.id: p
    for p in (
        DepartmentProfile(
            D.RISQUE,
            "Direction Centrale Surveillance Risque Credit",
            "Lead the credit risk evaluation: DPD, turnover drop, late filings, sector risk. Propose IFRS 9 stage "
            "reclassification per BCT Circular 91-24 and the provisioning impact.",
            frozenset({A.RECLASSIFY_STAGE, A.UPDATE_PROVISIONING, A.MONITOR, A.NO_ACTION}),
        ),
        DepartmentProfile(
            D.GGEI,
            "Direction GGEI",
            "Re-score large corporates using turnover, DSCR and Debt/EBITDA; propose restructuring or limit changes.",
            frozenset({A.RESTRUCTURING_OFFER, A.ADJUST_CREDIT_LIMIT, A.MONITOR, A.NO_ACTION}),
        ),
        DepartmentProfile(
            D.DATA,
            "Direction Donnees Analytiques",
            "Detect behavioural and transactional anomalies that predict default; compare with past NPL cohorts.",
            frozenset({A.FLAG_ANOMALY, A.MONITOR, A.NO_ACTION}),
        ),
        DepartmentProfile(
            D.SFAX,
            "Direction Regionale Sfax",
            "Provide branch-level context: lost contracts, site visits, owner reachability and cooperation.",
            frozenset({A.FIELD_VISIT, A.MONITOR, A.NO_ACTION}),
        ),
        DepartmentProfile(
            D.ALM,
            "Direction Controle de Gestion & ALM",
            "Assess capital impact: provisioning, cost of risk (bps), CET1 impact and regulatory reporting.",
            frozenset({A.UPDATE_PROVISIONING, A.REGULATORY_REPORT, A.MONITOR, A.NO_ACTION}),
        ),
        DepartmentProfile(
            D.GARANTIES,
            "Direction Controle & Suivi des Garanties",
            "Evaluate collateral coverage and recommend top-ups to reach adequate coverage.",
            frozenset({A.UPDATE_COLLATERAL, A.MONITOR, A.NO_ACTION}),
        ),
        DepartmentProfile(
            D.RECOUVREMENT,
            "Direction Recouvrement Amiable",
            "Design amicable recovery or early settlement strategies; escalate to judicial recovery when needed.",
            frozenset({A.RECOVERY_PROCEDURE, A.RESTRUCTURING_OFFER, A.MONITOR, A.NO_ACTION}),
        ),
    )
}
