"""Pydantic response models for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class HealthOut(BaseModel):
    status: str
    database: str


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    transaction_id: str
    customer_id: str
    timestamp: datetime
    amount: Decimal
    direction: str
    currency: str
    merchant_id: str
    merchant_name: str
    category: str
    channel: str
    city: str
    country: str
    # Model output (not ground truth). None for credits, or before a model is trained.
    anomaly_score: float | None = None
    flagged: bool | None = None


class TransactionPage(BaseModel):
    """One page of a filtered, sorted transaction list.

    ``total``, ``debit_total`` and ``credit_total`` describe *every* row that
    matches the filters, not just this page, so the UI can show "1,204
    matches, $38k spent" without a second request.
    """

    total: int
    limit: int
    offset: int
    sort: str
    order: str
    debit_total: Decimal
    credit_total: Decimal
    items: list[TransactionOut]


class DateBounds(BaseModel):
    first: datetime | None
    last: datetime | None


class TransactionFacets(BaseModel):
    """The values each filter can take, for building the explorer's controls."""

    categories: list[str]
    channels: list[str]
    countries: list[str]
    timestamp: DateBounds
    max_amount: Decimal


class CategoryTotal(BaseModel):
    category: str
    count: int
    total: Decimal


class DatasetSummary(BaseModel):
    transaction_count: int
    customer_count: int
    merchant_count: int
    first_timestamp: datetime | None
    last_timestamp: datetime | None
    total_debits: Decimal
    total_credits: Decimal
    by_category: list[CategoryTotal]


class FeatureInfo(BaseModel):
    name: str
    description: str


class FeatureValue(FeatureInfo):
    value: float


class AnomalyDetail(BaseModel):
    """What the active model said about one transaction, and what it saw."""

    transaction_id: str
    scored: bool
    reason: str | None = None  # why there is no score, when scored is false
    run_id: str | None = None
    score: float | None = None
    percentile: float | None = None
    flagged: bool | None = None
    threshold: float | None = None
    split: str | None = None
    features: list[FeatureValue] = []


class ModelInfo(BaseModel):
    """The active model: settings, data split and evaluation summary.

    Metrics are aggregates over the validation and test periods. Per-transaction
    ground-truth labels are never returned.
    """

    run_id: str
    created_at: datetime
    model_type: str
    threshold: float
    params: dict
    split: dict
    features: list[FeatureInfo]
    scored_count: int
    flagged_count: int
    metrics: dict
