from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sentinels.agents.execution.executor import BLOCKED_SUMMARY, LEGACY_BLOCKED_SUMMARY
from sentinels.schemas.agent import AgentReport, normalize_report_content


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    refresh_token: str | None = None
    refresh_expires_in: int | None = None
    user: UserOut


class UserOut(ORM):
    username: str
    full_name: str
    role: str
    department_id: str | None


class CustomerOut(ORM):
    id: str
    name: str
    segment: str
    sector: str
    region: str
    loan_size: float
    risk_stage: int
    provisioning_rate: float
    on_watchlist: bool
    recovery_status: str


class ActionOut(ORM):
    id: int
    action_type: str
    status: str
    summary: str
    changes: dict[str, Any]
    guardrail_violations: list[str]
    approved_by: str
    created_at: datetime

    @field_validator("summary", mode="before")
    @classmethod
    def _readable_summary(cls, value: object) -> object:
        # Earlier releases stored a redundant phrase for guardrail blocks.
        return BLOCKED_SUMMARY if value == LEGACY_BLOCKED_SUMMARY else value


class ReportOut(ORM):
    id: int
    ticket_id: int
    department_id: str
    status: str
    content: dict[str, Any]
    risk_level: str | None
    confidence: float | None
    action_type: str | None
    llm_provider: str
    llm_error: str | None
    human_edited: bool
    version: int
    reviewed_by: str | None
    created_at: datetime
    updated_at: datetime
    actions: list[ActionOut] = []

    @field_validator("content", mode="before")
    @classmethod
    def _relevant_parameters_only(cls, value: object) -> object:
        # Presentation only: the stored JSON is not modified.
        if isinstance(value, dict):
            return normalize_report_content(value)
        return value


class TicketSummary(BaseModel):
    id: int
    customer_id: str
    customer_name: str
    event_type: str
    status: str
    created_by: str
    created_at: datetime
    target_departments: list[str]
    report_count: int
    reviewed_count: int
    highest_risk: str | None
    sla_due_at: datetime | None = None
    sla_status: str = "on_track"
    sla_remaining_minutes: int | None = None


class TicketDetail(TicketSummary):
    details: str
    metadata: dict[str, Any]
    customer: CustomerOut | None
    reports: list[ReportOut]


class EventAccepted(BaseModel):
    status: str = "accepted"
    ticket_id: int
    sanitization: list[str]
    security_score: float


class ApproveIn(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class EditIn(BaseModel):
    content: AgentReport


class AuditOut(ORM):
    id: int
    created_at: datetime
    event_type: str
    entity_type: str
    entity_id: str
    actor: str
    actor_role: str
    ticket_id: int | None
    department_id: str | None
    details: dict[str, Any]
    prev_hash: str
    hash: str
    hmac: str | None


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int
    page: int
    page_size: int


class VerifyOut(BaseModel):
    valid: bool
    checked: int
    first_invalid_id: int | None
    reason: str | None
    hmac_checked: bool
    head_hash: str | None


class QuarantineOut(ORM):
    id: int
    submitted_by: str
    client_ip: str
    customer_id: str
    event_type: str
    payload: dict[str, Any]
    score: float
    findings: list[dict[str, Any]]
    status: str
    reviewed_by: str | None
    released_ticket_id: int | None
    created_at: datetime


TokenOut.model_rebuild()


class PayloadAnalysisIn(BaseModel):
    """Dry-run request for the Red-Team Payload Lab."""

    model_config = ConfigDict(extra="forbid")

    payload: str = Field(min_length=1, max_length=8000, description="Text to analyse (not stored)")
    metadata: dict[str, Any] | None = Field(
        default=None, description="Optional metadata scanned like event metadata (keys and values)"
    )


class LayerBreakdownOut(BaseModel):
    layer: int
    name: str
    score: float
    triggered: bool
    matched_rules: list[str]
    details: list[dict[str, Any]]


class PayloadAnalysisOut(BaseModel):
    verdict: str = Field(description="allow or block")
    risk_score: float = Field(ge=0, le=1)
    threshold: float
    heuristic_threshold: float
    latency_ms: float
    layers: list[LayerBreakdownOut]
    matched_rules: list[str]
    decoded_artifacts: list[dict[str, Any]]
    blocked_by: list[str]
    fields_scanned: int


class EngineLayerInfo(BaseModel):
    layer: int
    name: str
    description: str
    techniques: list[str]


class BenchmarkSplitOut(BaseModel):
    samples: int
    precision: float
    recall: float
    fpr: float
    f1: float
    p95_latency_ms: float


class EngineInfoOut(BaseModel):
    engine_version: str
    layers: list[EngineLayerInfo]
    signature_count: int
    signature_tiers: dict[str, str]
    signature_threshold: float
    heuristic_threshold: float
    supported_deobfuscators: list[str]
    classifier_enabled: bool
    benchmark: dict[str, BenchmarkSplitOut]
