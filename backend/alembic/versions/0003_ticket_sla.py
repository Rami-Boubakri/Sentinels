"""ticket SLA deadlines

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-24 20:30:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Keep in sync with sentinels.services.sla (hours allowed per event type).
FOUR_HOURS = ("default", "suspicious_transaction", "fraud")
TWENTY_FOUR_HOURS = ("early_warning", "rating_downgrade", "missed_installment")


def upgrade() -> None:
    op.add_column("tickets", sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True))
    tickets = sa.table(
        "tickets",
        sa.column("event_type", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("sla_due_at", sa.DateTime(timezone=True)),
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        hours = sa.case(
            (tickets.c.event_type.in_(FOUR_HOURS), 4),
            (tickets.c.event_type.in_(TWENTY_FOUR_HOURS), 24),
            else_=48,
        )
        due = tickets.c.created_at + hours * sa.text("interval '1 hour'")
    else:
        hours = sa.case(
            (tickets.c.event_type.in_(FOUR_HOURS), "+4 hours"),
            (tickets.c.event_type.in_(TWENTY_FOUR_HOURS), "+24 hours"),
            else_="+48 hours",
        )
        due = sa.func.datetime(tickets.c.created_at, hours)
    op.execute(tickets.update().values(sla_due_at=due))
    op.create_index(op.f("ix_tickets_sla_due_at"), "tickets", ["sla_due_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_tickets_sla_due_at"), table_name="tickets")
    op.drop_column("tickets", "sla_due_at")
