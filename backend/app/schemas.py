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
    total: int
    limit: int
    offset: int
    items: list[TransactionOut]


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
