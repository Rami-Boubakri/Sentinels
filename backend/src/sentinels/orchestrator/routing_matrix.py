"""Smart routing matrix (stage 3).

Returns ordered stages; departments inside a stage run in parallel, later stages
receive the findings of earlier ones. Only departments relevant to the event are
activated (alert-fatigue reduction and data minimisation).
"""

from __future__ import annotations

from dataclasses import dataclass

from sentinels.domain import DepartmentId as D
from sentinels.domain import EventType as E

LARGE_EXPOSURE_TND = 5_000_000


@dataclass(frozen=True)
class CustomerProfile:
    segment: str
    region: str
    loan_size: float
    risk_stage: int


def route(event_type: E, c: CustomerProfile) -> list[list[str]]:
    ggei = c.segment == "GGEI"
    regional = c.region.lower() == "sfax"
    large = c.loan_size > LARGE_EXPOSURE_TND
    stressed = c.risk_stage >= 2

    def opt(cond: bool, dept: D) -> list[D]:
        return [dept] if cond else []

    stages: list[list[D]]
    match event_type:
        case E.EARLY_WARNING:
            stages = [
                [*opt(regional, D.SFAX), D.RISQUE, D.DATA, *opt(ggei, D.GGEI)],
                [*opt(large or stressed, D.ALM), *opt(large or stressed, D.GARANTIES)],
            ]
        case E.NPL_ALERT:
            stages = [[D.RISQUE, D.DATA, *opt(regional, D.SFAX)], [D.GARANTIES, D.ALM, D.RECOUVREMENT]]
        case E.DEFAULT:
            stages = [[D.RISQUE, D.GARANTIES, *opt(regional, D.SFAX)], [D.RECOUVREMENT, D.ALM]]
        case E.LOAN_APPLICATION:
            stages = [
                [D.GGEI if ggei else (D.SFAX if regional else D.RISQUE), D.DATA, D.RISQUE],
                [D.GARANTIES],
            ]
        case E.LOAN_RESTRUCTURING | E.VOLUNTARY_RESTRUCTURING:
            stages = [
                [*opt(regional, D.SFAX), *opt(ggei, D.GGEI), D.RISQUE],
                [D.GARANTIES, *opt(large or stressed, D.ALM)],
            ]
        case E.CREDIT_REVIEW:
            stages = [[D.RISQUE, D.DATA, *opt(ggei, D.GGEI)]]
        case E.REGULATORY_INQUIRY:
            stages = [[D.RISQUE, D.ALM, *opt(ggei, D.GGEI)]]
        case E.CUSTOMER_COMPLAINT:
            stages = [[*opt(regional, D.SFAX), *opt(stressed or not regional, D.RISQUE)]]
        case E.PROVISIONING_UPDATE:
            stages = [[D.RISQUE], [D.ALM]]
        case E.COLLECTION_ACTION:
            stages = [[D.RECOUVREMENT, D.GARANTIES, *opt(regional, D.SFAX)]]
        case E.AUDIT_REQUEST:
            stages = [[D.DATA, D.ALM]]
    seen: set[str] = set()
    result: list[list[str]] = []
    for stage in stages:
        uniq = [str(d) for d in stage if not (d in seen or seen.add(d))]  # type: ignore[func-returns-value]
        if uniq:
            result.append(uniq)
    return result
