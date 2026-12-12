"""Domain vocabulary shared across layers."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"  # submits events, oversees tickets
    DEPARTMENT_WORKER = "department_worker"  # reviews reports of their own department
    AUDITOR = "auditor"  # read-only, audit trail and verification


class DepartmentId(StrEnum):
    RISQUE = "DIR_RISQUE"
    GGEI = "DIR_GGEI"
    DATA = "DIR_DATA"
    SFAX = "DIR_SFAX"
    ALM = "DIR_ALM"
    GARANTIES = "DIR_GARANTIES"
    RECOUVREMENT = "DIR_RECOUVREMENT"


class EventType(StrEnum):
    EARLY_WARNING = "early_warning"
    LOAN_APPLICATION = "loan_application"
    LOAN_RESTRUCTURING = "loan_restructuring"
    VOLUNTARY_RESTRUCTURING = "voluntary_restructuring"
    CREDIT_REVIEW = "credit_review"
    NPL_ALERT = "npl_alert"
    DEFAULT = "default"
    REGULATORY_INQUIRY = "regulatory_inquiry"
    CUSTOMER_COMPLAINT = "customer_complaint"
    PROVISIONING_UPDATE = "provisioning_update"
    COLLECTION_ACTION = "collection_action"
    AUDIT_REQUEST = "audit_request"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


RISK_ORDER = {RiskLevel.LOW: 0, RiskLevel.MEDIUM: 1, RiskLevel.HIGH: 2, RiskLevel.CRITICAL: 3}


class ActionType(StrEnum):
    RECLASSIFY_STAGE = "reclassify_stage"
    UPDATE_PROVISIONING = "update_provisioning"
    ADJUST_CREDIT_LIMIT = "adjust_credit_limit"
    RESTRUCTURING_OFFER = "restructuring_offer"
    UPDATE_COLLATERAL = "update_collateral"
    FLAG_ANOMALY = "flag_anomaly"
    FIELD_VISIT = "field_visit"
    RECOVERY_PROCEDURE = "recovery_procedure"
    REGULATORY_REPORT = "regulatory_report"
    MONITOR = "monitor"
    NO_ACTION = "no_action"


class ReportStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    ANALYSIS_FAILED = "analysis_failed"
    REANALYZING = "reanalyzing"
    VALIDATED = "validated"
    EXECUTED = "executed"
    BLOCKED = "blocked"


TERMINAL_REPORT_STATUSES = frozenset({ReportStatus.EXECUTED, ReportStatus.BLOCKED})


class TicketStatus(StrEnum):
    ROUTING = "routing"
    ANALYZING = "analyzing"
    AWAITING_REVIEW = "awaiting_review"
    CLOSED = "closed"
    FAILED = "failed"


class QuarantineStatus(StrEnum):
    QUARANTINED = "quarantined"
    RELEASED = "released"
    DISMISSED = "dismissed"
