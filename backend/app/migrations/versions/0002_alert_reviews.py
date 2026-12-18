"""Analyst verdicts on alerts (milestone 5).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alert_reviews",
        sa.Column("transaction_id", sa.String(16),
                  sa.ForeignKey("transactions.transaction_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("verdict", sa.String(16), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("reviewer", sa.String(64), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("run_id", sa.String(40), nullable=True),
        sa.Column("score_at_review", sa.Float(), nullable=True),
        sa.Column("was_flagged", sa.Boolean(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_alert_reviews_verdict", "alert_reviews", ["verdict"])
    op.create_index("ix_alert_reviews_source", "alert_reviews", ["source"])
    op.create_index("ix_alert_reviews_reviewed_at", "alert_reviews", ["reviewed_at"])


def downgrade() -> None:
    op.drop_table("alert_reviews")
