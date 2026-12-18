"""Drift and backtest reports per model run.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monitoring_reports",
        sa.Column("report_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(40), sa.ForeignKey("model_runs.run_id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
    )
    op.create_index("ix_monitoring_reports_run_id", "monitoring_reports", ["run_id"])


def downgrade() -> None:
    op.drop_table("monitoring_reports")
