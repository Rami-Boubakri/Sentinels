"""ORM models. Importing this package registers every table on Base.metadata."""

from sentinels.models.action import Action
from sentinels.models.audit_log import AuditLog
from sentinels.models.customer import Customer
from sentinels.models.department import Department
from sentinels.models.quarantine import QuarantinedEvent
from sentinels.models.refresh_token import RefreshToken
from sentinels.models.report import Report
from sentinels.models.ticket import InputEvent, Ticket
from sentinels.models.user import User

__all__ = [
    "Action",
    "AuditLog",
    "Customer",
    "Department",
    "InputEvent",
    "QuarantinedEvent",
    "RefreshToken",
    "Report",
    "Ticket",
    "User",
]
