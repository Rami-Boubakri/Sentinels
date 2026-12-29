"""Structured contract every analysis agent must satisfy (validated before storage)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sentinels.domain import ActionType, RiskLevel

#: Parameters read by the execution guardrails and the executor, keyed by action type.
#: Any other parameter is irrelevant to the action and is cleared before storage and display.
ACTION_PARAMETER_KEYS: dict[ActionType, tuple[str, ...]] = {
    ActionType.RECLASSIFY_STAGE: ("target_stage",),
    ActionType.UPDATE_PROVISIONING: ("provisioning_rate",),
    ActionType.ADJUST_CREDIT_LIMIT: ("credit_limit_change_pct",),
    ActionType.RESTRUCTURING_OFFER: ("moratorium_months", "rate_reduction_points"),
    ActionType.UPDATE_COLLATERAL: ("collateral_coverage_target",),
}


def relevant_parameters(action_type: object, parameters: dict[str, Any] | None) -> dict[str, Any]:
    """Return a copy of ``parameters`` with keys that do not belong to ``action_type`` set to None.

    Works on raw stored JSON, so reports written before this normalisation are cleaned on read.
    """
    if not isinstance(parameters, dict):
        return {}
    try:
        keep = ACTION_PARAMETER_KEYS.get(ActionType(str(action_type)), ())
    except ValueError:
        keep = ()
    return {k: (v if k in keep else None) for k, v in parameters.items()}


def normalize_report_content(content: dict[str, Any] | None) -> dict[str, Any]:
    """Copy of a stored report content whose parameters only keep keys relevant to its action type."""
    if not content:
        return {}
    out = dict(content)
    if isinstance(out.get("parameters"), dict):
        out["parameters"] = relevant_parameters(out.get("action_type"), out["parameters"])
    return out


class ActionParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_stage: int | None = Field(default=None, ge=1, le=3)
    provisioning_rate: float | None = Field(default=None, ge=0, le=100)
    credit_limit_change_pct: float | None = Field(default=None, ge=-100, le=100)
    moratorium_months: int | None = Field(default=None, ge=0, le=36)
    rate_reduction_points: float | None = Field(default=None, ge=0, le=10)
    collateral_coverage_target: float | None = Field(default=None, ge=0, le=300)


class AgentReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    analysis: str = Field(min_length=20, max_length=2000)
    proposed_action: str = Field(min_length=5, max_length=600)
    action_type: ActionType
    parameters: ActionParameters = Field(default_factory=ActionParameters)
    confidence: float = Field(ge=0, le=1)
    risk_level: RiskLevel
    key_factors: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("confidence", mode="before")
    @classmethod
    def _percent_to_ratio(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().rstrip("%")
            number = float(value)
            return number / 100 if number > 1 else number
        if isinstance(value, int | float) and value > 1:
            return value / 100
        return value

    @model_validator(mode="after")
    def _drop_irrelevant_parameters(self) -> AgentReport:
        keep = ACTION_PARAMETER_KEYS.get(ActionType(self.action_type), ())
        for key in type(self.parameters).model_fields:
            if key not in keep:
                setattr(self.parameters, key, None)
        return self

    @field_validator("key_factors")
    @classmethod
    def _trim_factors(cls, value: list[str]) -> list[str]:
        return [v[:160] for v in value]
