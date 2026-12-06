"""Relational schema.

Ground-truth anomaly labels live in their own table (``anomaly_labels``)
instead of a column on ``transactions``. The detector reads ``transactions``
only, which makes it hard to leak the answer into the model's features by
accident; evaluation code joins the labels back in explicitly.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class Customer(Base):
    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    persona: Mapped[str] = mapped_column(String(32))
    home_city: Mapped[str] = mapped_column(String(64))
    home_region: Mapped[str] = mapped_column(String(8))
    home_country: Mapped[str] = mapped_column(String(2))
    annual_income: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    spend_multiplier: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    account_opened: Mapped[date] = mapped_column(Date)


class Merchant(Base):
    __tablename__ = "merchants"

    merchant_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    category: Mapped[str] = mapped_column(String(32), index=True)
    city: Mapped[str | None] = mapped_column(String(64), nullable=True)
    country: Mapped[str] = mapped_column(String(2))
    online_only: Mapped[bool] = mapped_column(Boolean, default=False)


class Transaction(Base):
    __tablename__ = "transactions"

    transaction_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"))
    timestamp: Mapped[datetime] = mapped_column(DateTime)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    direction: Mapped[str] = mapped_column(String(6))  # debit | credit
    currency: Mapped[str] = mapped_column(String(3))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"))
    merchant_name: Mapped[str] = mapped_column(String(128))
    category: Mapped[str] = mapped_column(String(32))
    channel: Mapped[str] = mapped_column(String(16))
    city: Mapped[str] = mapped_column(String(64))
    country: Mapped[str] = mapped_column(String(2))

    __table_args__ = (
        Index("ix_transactions_customer_time", "customer_id", "timestamp"),
        Index("ix_transactions_timestamp", "timestamp"),
        Index("ix_transactions_category", "category"),
        Index("ix_transactions_merchant", "merchant_id"),
        # Trigram (pg_trgm) indexes make the explorer's "contains" search fast:
        # a plain B-tree index can't help with LIKE '%text%', so without these
        # every search scans the whole table. On SQLite (tests) the PostgreSQL
        # options are ignored and these become ordinary indexes.
        *(
            Index(
                f"ix_transactions_{col}_trgm",
                col,
                postgresql_using="gin",
                postgresql_ops={col: "gin_trgm_ops"},
            )
            for col in ("merchant_name", "transaction_id", "customer_id", "city")
        ),
    )


class AnomalyLabel(Base):
    __tablename__ = "anomaly_labels"

    transaction_id: Mapped[str] = mapped_column(
        ForeignKey("transactions.transaction_id", ondelete="CASCADE"), primary_key=True
    )
    anomaly_type: Mapped[str] = mapped_column(String(32))
    anomaly_event_id: Mapped[str] = mapped_column(String(12), index=True)


class ModelRun(Base):
    """One trained anomaly model: its settings, split and evaluation results.

    Keeping every run (instead of overwriting one row) gives an audit trail:
    the scores in ``anomaly_scores`` always point at the exact model and
    threshold that produced them.
    """

    __tablename__ = "model_runs"

    run_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    model_type: Mapped[str] = mapped_column(String(32))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    threshold: Mapped[float] = mapped_column(Float)
    params: Mapped[dict] = mapped_column(JSON)
    feature_columns: Mapped[list] = mapped_column(JSON)
    split: Mapped[dict] = mapped_column(JSON)
    metrics: Mapped[dict] = mapped_column(JSON)


class AnomalyScore(Base):
    """The model's output for one debit. Holds no ground-truth labels.

    ``features`` keeps the model inputs for this row so the API can show what
    the model saw without recomputing a customer's whole history.
    ``contributions`` holds each feature's share of the score (Shapley values,
    see :mod:`app.ml.explain`) for the top-scoring rows, and is NULL elsewhere.
    """

    __tablename__ = "anomaly_scores"

    transaction_id: Mapped[str] = mapped_column(
        ForeignKey("transactions.transaction_id", ondelete="CASCADE"), primary_key=True
    )
    run_id: Mapped[str] = mapped_column(ForeignKey("model_runs.run_id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float, index=True)
    percentile: Mapped[float] = mapped_column(Float)
    is_flagged: Mapped[bool] = mapped_column(Boolean, index=True)
    split: Mapped[str] = mapped_column(String(12))  # warmup | train | validation | test
    features: Mapped[dict] = mapped_column(JSON)
    contributions: Mapped[dict | None] = mapped_column(JSON, nullable=True)
