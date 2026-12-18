"""Baseline: the schema as it stood before Alembic (milestones 1 to 4).

Databases created earlier with ``create_all`` are stamped at this revision by
:func:`app.db.migrate` instead of running it.

Revision ID: 0001
Revises:
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TRGM_COLUMNS = ("merchant_name", "transaction_id", "customer_id", "city")


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "customers",
        sa.Column("customer_id", sa.String(12), primary_key=True),
        sa.Column("persona", sa.String(32), nullable=False),
        sa.Column("home_city", sa.String(64), nullable=False),
        sa.Column("home_region", sa.String(8), nullable=False),
        sa.Column("home_country", sa.String(2), nullable=False),
        sa.Column("annual_income", sa.Numeric(12, 2), nullable=False),
        sa.Column("spend_multiplier", sa.Numeric(6, 3), nullable=False),
        sa.Column("account_opened", sa.Date(), nullable=False),
    )
    op.create_table(
        "merchants",
        sa.Column("merchant_id", sa.String(12), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("city", sa.String(64), nullable=True),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("online_only", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_merchants_category", "merchants", ["category"])
    op.create_table(
        "transactions",
        sa.Column("transaction_id", sa.String(16), primary_key=True),
        sa.Column("customer_id", sa.String(12), sa.ForeignKey("customers.customer_id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("direction", sa.String(6), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("merchant_id", sa.String(12), sa.ForeignKey("merchants.merchant_id"), nullable=False),
        sa.Column("merchant_name", sa.String(128), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("city", sa.String(64), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
    )
    op.create_index("ix_transactions_customer_time", "transactions", ["customer_id", "timestamp"])
    op.create_index("ix_transactions_timestamp", "transactions", ["timestamp"])
    op.create_index("ix_transactions_category", "transactions", ["category"])
    op.create_index("ix_transactions_merchant", "transactions", ["merchant_id"])
    for col in TRGM_COLUMNS:
        op.create_index(f"ix_transactions_{col}_trgm", "transactions", [col],
                        postgresql_using="gin", postgresql_ops={col: "gin_trgm_ops"})
    op.create_table(
        "anomaly_labels",
        sa.Column("transaction_id", sa.String(16),
                  sa.ForeignKey("transactions.transaction_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("anomaly_type", sa.String(32), nullable=False),
        sa.Column("anomaly_event_id", sa.String(12), nullable=False),
    )
    op.create_index("ix_anomaly_labels_anomaly_event_id", "anomaly_labels", ["anomaly_event_id"])
    op.create_table(
        "model_runs",
        sa.Column("run_id", sa.String(40), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("model_type", sa.String(32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("feature_columns", sa.JSON(), nullable=False),
        sa.Column("split", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
    )
    op.create_index("ix_model_runs_is_active", "model_runs", ["is_active"])
    op.create_table(
        "anomaly_scores",
        sa.Column("transaction_id", sa.String(16),
                  sa.ForeignKey("transactions.transaction_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("run_id", sa.String(40), sa.ForeignKey("model_runs.run_id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("percentile", sa.Float(), nullable=False),
        sa.Column("is_flagged", sa.Boolean(), nullable=False),
        sa.Column("split", sa.String(12), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("contributions", sa.JSON(), nullable=True),
    )
    op.create_index("ix_anomaly_scores_run_id", "anomaly_scores", ["run_id"])
    op.create_index("ix_anomaly_scores_score", "anomaly_scores", ["score"])
    op.create_index("ix_anomaly_scores_is_flagged", "anomaly_scores", ["is_flagged"])


def downgrade() -> None:
    for table in ("anomaly_scores", "model_runs", "anomaly_labels", "transactions", "merchants", "customers"):
        op.drop_table(table)
