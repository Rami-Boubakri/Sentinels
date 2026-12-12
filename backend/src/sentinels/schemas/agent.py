"""Structured contract every analysis agent must satisfy (validated before storage)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sentinels.domain import ActionType, RiskLevel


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

    @field_validator("key_factors")
    @classmethod
    def _trim_factors(cls, value: list[str]) -> list[str]:
        return [v[:160] for v in value]
