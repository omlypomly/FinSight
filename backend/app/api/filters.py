"""Shared query parameters for listing and exporting transactions.

Both ``GET /api/transactions`` and ``GET /api/transactions/export.csv`` accept
the same filters and sort order, so they are declared once here as a FastAPI
dependency. The dependency validates the combination of parameters (for
example ``end`` after ``start``) and turns them into SQLAlchemy expressions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException, Query
from sqlalchemy import ColumnElement, nulls_last, or_
from sqlalchemy.sql.elements import UnaryExpression

from ..models import AnomalyScore, Transaction

SortField = Literal["timestamp", "amount", "merchant_name", "category", "customer_id", "anomaly_score"]
SortOrder = Literal["asc", "desc"]
Channel = Literal["online", "in_store", "pre_authorized", "transfer"]

_SORT_COLUMNS = {
    "timestamp": Transaction.timestamp,
    "amount": Transaction.amount,
    "merchant_name": Transaction.merchant_name,
    "category": Transaction.category,
    "customer_id": Transaction.customer_id,
    "anomaly_score": AnomalyScore.score,
}

# Columns that free-text search looks in. Kept small on purpose: each one adds
# a LIKE comparison per row.
_SEARCH_COLUMNS = (
    Transaction.merchant_name,
    Transaction.transaction_id,
    Transaction.customer_id,
    Transaction.city,
)


def _like_pattern(text: str) -> str:
    """Escape LIKE wildcards so a search for '100%' matches the literal text."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@dataclass
class TransactionQuery:
    q: str | None
    categories: list[str]
    customer_id: str | None
    merchant_id: str | None
    direction: str | None
    channel: str | None
    country: str | None
    start: datetime | None
    end: datetime | None
    min_amount: Decimal | None
    max_amount: Decimal | None
    flagged: bool | None
    sort: SortField
    order: SortOrder

    def where(self) -> list[ColumnElement[bool]]:
        """The WHERE clauses for these filters (combined with AND)."""
        clauses: list[ColumnElement[bool]] = []
        if self.q:
            pattern = _like_pattern(self.q)
            clauses.append(or_(*(col.ilike(pattern, escape="\\") for col in _SEARCH_COLUMNS)))
        if self.categories:
            clauses.append(Transaction.category.in_(self.categories))
        if self.customer_id:
            clauses.append(Transaction.customer_id == self.customer_id)
        if self.merchant_id:
            clauses.append(Transaction.merchant_id == self.merchant_id)
        if self.direction:
            clauses.append(Transaction.direction == self.direction)
        if self.channel:
            clauses.append(Transaction.channel == self.channel)
        if self.country:
            clauses.append(Transaction.country == self.country)
        if self.start:
            clauses.append(Transaction.timestamp >= self.start)
        if self.end:
            clauses.append(Transaction.timestamp < self.end)
        if self.min_amount is not None:
            clauses.append(Transaction.amount >= self.min_amount)
        if self.max_amount is not None:
            clauses.append(Transaction.amount <= self.max_amount)
        if self.flagged is True:
            clauses.append(AnomalyScore.is_flagged.is_(True))
        elif self.flagged is False:
            # "Not flagged" means scored and below the threshold; unscored rows
            # (credits) are neither.
            clauses.append(AnomalyScore.is_flagged.is_(False))
        return clauses

    def order_by(self) -> list[UnaryExpression]:
        """Sort clauses. transaction_id is a tiebreaker so paging is stable:
        without it, rows with equal amounts could swap between pages.
        Unscored rows (credits) sort last in both directions."""
        col = _SORT_COLUMNS[self.sort]
        if self.order == "asc":
            return [nulls_last(col.asc()), Transaction.transaction_id.asc()]
        return [nulls_last(col.desc()), Transaction.transaction_id.desc()]


def transaction_query(
    q: str | None = Query(
        None,
        max_length=64,
        description="Case-insensitive text search over merchant name, transaction ID, customer ID and city",
    ),
    category: list[str] | None = Query(
        None, description="Repeat to match any of several categories, e.g. ?category=dining&category=coffee"
    ),
    customer_id: str | None = Query(None, max_length=12, description="Account (customer) ID"),
    merchant_id: str | None = Query(None, max_length=12),
    direction: Literal["debit", "credit"] | None = None,
    channel: Channel | None = None,
    country: str | None = Query(None, min_length=2, max_length=2, description="ISO country code"),
    start: datetime | None = Query(None, description="Inclusive lower bound on timestamp"),
    end: datetime | None = Query(None, description="Exclusive upper bound on timestamp"),
    min_amount: Decimal | None = Query(None, ge=0),
    max_amount: Decimal | None = Query(None, ge=0),
    flagged: bool | None = Query(None, description="true: only model-flagged; false: scored and not flagged"),
    sort: SortField = "timestamp",
    order: SortOrder = "desc",
) -> TransactionQuery:
    if start and end and end <= start:
        raise HTTPException(status_code=422, detail="end must be after start")
    if min_amount is not None and max_amount is not None and max_amount < min_amount:
        raise HTTPException(status_code=422, detail="max_amount must be >= min_amount")
    categories = [c for c in (category or []) if c]
    if len(categories) > 20 or any(len(c) > 32 for c in categories):
        raise HTTPException(status_code=422, detail="invalid category filter")
    return TransactionQuery(
        q=(q or "").strip() or None,
        categories=categories,
        customer_id=customer_id or None,
        merchant_id=merchant_id or None,
        direction=direction,
        channel=channel,
        country=country.upper() if country else None,
        start=start,
        end=end,
        min_amount=min_amount,
        max_amount=max_amount,
        flagged=flagged,
        sort=sort,
        order=order,
    )
