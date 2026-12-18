"""Pydantic response models for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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


class Contribution(BaseModel):
    """One feature's share of the anomaly score (a Shapley value).

    ``contribution`` > 0 pushed the score up (towards an alert). ``value`` is
    what this transaction had, ``typical`` what an ordinary training
    transaction has (the median). Contributions plus the typical transaction's
    score add up to this transaction's score.
    """

    name: str
    description: str
    value: float
    typical: float
    contribution: float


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
    # Score of a typical training transaction; contributions explain the gap.
    baseline_score: float | None = None
    # Sorted, largest push towards an alert first. None when this row is below
    # the share of scores that explanations are computed for.
    contributions: list[Contribution] | None = None


class DailyPoint(BaseModel):
    """One calendar day of debits: a "market" bar for the quant chart."""

    date: str  # YYYY-MM-DD
    spend: Decimal
    count: int
    flagged: int  # transactions the active model flagged (0 before training)
    mean_score: float | None  # average anomaly score of the day's debits


class Reason(BaseModel):
    name: str
    description: str
    value: float
    contribution: float


class ReviewIn(BaseModel):
    """An analyst's verdict, as sent by the alert queue."""

    verdict: Literal["fraud", "legitimate"]
    note: str | None = Field(default=None, max_length=500)
    reviewer: str = Field(default="analyst", min_length=1, max_length=64, pattern=r"^[\w .@-]+$")


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    transaction_id: str
    verdict: str
    note: str | None
    reviewer: str
    source: str  # analyst | simulated
    run_id: str | None
    score_at_review: float | None
    was_flagged: bool
    reviewed_at: datetime


class AlertOut(TransactionOut):
    """A flagged transaction with the top reasons behind its score."""

    percentile: float
    split: str
    reasons: list[Reason]
    review: ReviewOut | None = None


class AlertCounts(BaseModel):
    open: int
    reviewed: int


class AlertPage(BaseModel):
    total: int
    limit: int
    offset: int
    status: str
    counts: AlertCounts  # over the same filters, ignoring status
    baseline_score: float | None
    items: list[AlertOut]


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


class FeatureImpact(BaseModel):
    """One feature's average pull on alert scores (aggregated Shapley values)."""

    name: str
    description: str
    mean_abs: float
    top_reason_share: float


class LabInfo(BaseModel):
    """Aggregates for the Model Lab page. No per-transaction data or labels."""

    explained_alerts: int
    feature_impact: list[FeatureImpact]
    ieee: dict


class ReportPeriod(BaseModel):
    alerts: int
    reviewed: int
    open: int
    confirmed_fraud: int
    false_alarms: int
    precision: float | None
    confirmed_amount: float
    median_hours_to_review: float | None


class ReportWeek(ReportPeriod):
    week_start: str  # Monday, YYYY-MM-DD


class MissedFraud(BaseModel):
    """Fraud the model let through, estimated from random audits of unflagged purchases."""

    audited: int
    fraud_found: int
    rate: float
    rate_low: float
    rate_high: float
    unflagged: int
    estimate: int
    estimate_low: int
    estimate_high: int
    implied_recall: float | None


class ReportBreakdown(BaseModel):
    category: str | None = None
    top_reason: str | None = None
    description: str | None = None
    reviewed: int
    confirmed_fraud: int
    false_alarms: int
    precision: float | None


class ReportMerchant(BaseModel):
    merchant_name: str
    confirmed_fraud: int
    amount: float


class ReportBacklog(BaseModel):
    open: int
    oldest_open: str | None
    highest_open_score: float | None


class ReportOut(BaseModel):
    run_id: str | None
    totals: ReportPeriod
    weeks: list[ReportWeek]
    missed_fraud: MissedFraud | None
    by_category: list[ReportBreakdown]
    by_reason: list[ReportBreakdown]
    top_merchants: list[ReportMerchant]
    backlog: ReportBacklog


class ScoreIn(BaseModel):
    """A payment to score now. Nothing is stored."""

    customer_id: str = Field(min_length=1, max_length=12)
    merchant_id: str = Field(min_length=1, max_length=12)
    amount: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    timestamp: datetime
    channel: Literal["online", "in_store"]
    country: str = Field(min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$")
    explain: bool = True


class ScoreLatency(BaseModel):
    features: float
    score: float
    explain: float
    total: float


class ScoreOut(BaseModel):
    run_id: str
    score: float
    percentile: float
    threshold: float
    flagged: bool
    merchant_name: str
    category: str
    features: list[FeatureValue]
    baseline_score: float | None
    contributions: list[Contribution] | None
    reasons: list[Reason]
    latency_ms: ScoreLatency


class MerchantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    merchant_id: str
    name: str
    category: str
    city: str | None
    country: str
    online_only: bool
