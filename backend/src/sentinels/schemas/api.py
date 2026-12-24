from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from sentinels.schemas.agent import AgentReport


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
