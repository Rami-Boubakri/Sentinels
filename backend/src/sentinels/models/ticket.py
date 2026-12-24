from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sentinels.db import Base, utcnow
from sentinels.domain import TicketStatus


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default=TicketStatus.ROUTING, index=True)
    target_departments: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    sla_due_at: Mapped[datetime | None] = mapped_column(nullable=True, index=True)

    customer = relationship("Customer", lazy="joined")
    reports = relationship("Report", back_populates="ticket", order_by="Report.id")
    input_event = relationship("InputEvent", uselist=False, back_populates="ticket")


class InputEvent(Base):
    __tablename__ = "input_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), unique=True)
    source: Mapped[str] = mapped_column(String(32))
    details: Mapped[str] = mapped_column(String)  # sanitised free text
    event_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    security_findings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    ticket = relationship("Ticket", back_populates="input_event")
