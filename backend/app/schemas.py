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
