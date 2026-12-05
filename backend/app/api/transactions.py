"""Read-only endpoints over the stored transaction data."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Customer, Merchant, Transaction
from ..schemas import CategoryTotal, DatasetSummary, TransactionOut, TransactionPage

router = APIRouter(tags=["transactions"])


@router.get("/transactions", response_model=TransactionPage)
def list_transactions(
    session: Session = Depends(get_session),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    customer_id: str | None = Query(None, max_length=12),
    category: str | None = Query(None, max_length=32),
    direction: Literal["debit", "credit"] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    min_amount: Decimal | None = Query(None, ge=0),
    max_amount: Decimal | None = Query(None, ge=0),
) -> TransactionPage:
    if start and end and end < start:
        raise HTTPException(status_code=422, detail="end must be after start")
    if min_amount is not None and max_amount is not None and max_amount < min_amount:
        raise HTTPException(status_code=422, detail="max_amount must be >= min_amount")

    filters = []
    if customer_id:
        filters.append(Transaction.customer_id == customer_id)
    if category:
        filters.append(Transaction.category == category)
    if direction:
        filters.append(Transaction.direction == direction)
    if start:
        filters.append(Transaction.timestamp >= start)
    if end:
        filters.append(Transaction.timestamp < end)
    if min_amount is not None:
        filters.append(Transaction.amount >= min_amount)
    if max_amount is not None:
        filters.append(Transaction.amount <= max_amount)

    total = session.scalar(select(func.count()).select_from(Transaction).where(*filters)) or 0
    rows = session.scalars(
        select(Transaction)
        .where(*filters)
        .order_by(Transaction.timestamp.desc(), Transaction.transaction_id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return TransactionPage(
        total=total,
        limit=limit,
        offset=offset,
        items=[TransactionOut.model_validate(r) for r in rows],
    )


@router.get("/transactions/{transaction_id}", response_model=TransactionOut)
def get_transaction(transaction_id: str, session: Session = Depends(get_session)) -> TransactionOut:
    txn = session.get(Transaction, transaction_id)
    if txn is None:
        raise HTTPException(status_code=404, detail="transaction not found")
    return TransactionOut.model_validate(txn)


@router.get("/summary", response_model=DatasetSummary)
def summary(session: Session = Depends(get_session)) -> DatasetSummary:
    """Headline numbers about the loaded dataset (no anomaly labels exposed)."""
    count, first, last = session.execute(
        select(func.count(), func.min(Transaction.timestamp), func.max(Transaction.timestamp))
    ).one()

    def total_for(direction: str) -> Decimal:
        value = session.scalar(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.direction == direction
            )
        )
        return Decimal(str(value)).quantize(Decimal("0.01"))

    by_cat = session.execute(
        select(Transaction.category, func.count(), func.sum(Transaction.amount))
        .where(Transaction.direction == "debit")
        .group_by(Transaction.category)
        .order_by(func.sum(Transaction.amount).desc())
    ).all()
    return DatasetSummary(
        transaction_count=count,
        customer_count=session.scalar(select(func.count()).select_from(Customer)) or 0,
        merchant_count=session.scalar(select(func.count()).select_from(Merchant)) or 0,
        first_timestamp=first,
        last_timestamp=last,
        total_debits=total_for("debit"),
        total_credits=total_for("credit"),
        by_category=[
            CategoryTotal(category=c, count=n, total=Decimal(str(t)).quantize(Decimal("0.01")))
            for c, n, t in by_cat
        ],
    )
