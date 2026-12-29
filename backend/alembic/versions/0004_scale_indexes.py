"""scale indexes for customers, tickets and reports

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-29 18:00:00.000000
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_customers_segment", "customers", ["segment"], unique=False)
    op.create_index("ix_customers_region", "customers", ["region"], unique=False)
    op.create_index("ix_customers_risk_stage", "customers", ["risk_stage"], unique=False)
    op.create_index("ix_customers_on_watchlist", "customers", ["on_watchlist"], unique=False)
    op.create_index("ix_tickets_event_type", "tickets", ["event_type"], unique=False)
    op.create_index("ix_tickets_created_at", "tickets", ["created_at"], unique=False)
    op.create_index("ix_reports_dept_status", "reports", ["department_id", "status"], unique=False)
    op.create_index("ix_reports_risk_level", "reports", ["risk_level"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_reports_risk_level", table_name="reports")
    op.drop_index("ix_reports_dept_status", table_name="reports")
    op.drop_index("ix_tickets_created_at", table_name="tickets")
    op.drop_index("ix_tickets_event_type", table_name="tickets")
    op.drop_index("ix_customers_on_watchlist", table_name="customers")
    op.drop_index("ix_customers_risk_stage", table_name="customers")
    op.drop_index("ix_customers_region", table_name="customers")
    op.drop_index("ix_customers_segment", table_name="customers")
