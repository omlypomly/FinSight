"""Read-only endpoints over the stored transaction data."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Customer, Merchant, Transaction
from ..schemas import (
    CategoryTotal,
    DatasetSummary,
    DateBounds,
    TransactionFacets,
    TransactionOut,
    TransactionPage,
)
from .filters import TransactionQuery, transaction_query

router = APIRouter(tags=["transactions"])

EXPORT_LIMIT = 50_000


def _money(value: object) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _csv_value(value: object) -> object:
    return value.isoformat() if isinstance(value, datetime) else value


@router.get("/transactions", response_model=TransactionPage)
def list_transactions(
    session: Session = Depends(get_session),
    query: TransactionQuery = Depends(transaction_query),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> TransactionPage:
    """Filter, search, sort and paginate transactions.

    Uses offset pagination, which is simple and lets the UI jump to any page.
    Its cost grows with the offset (the database still walks the skipped
    rows), which is fine at this dataset's size; keyset pagination would be
    the next step for millions of rows.
    """
    where = query.where()
    total, debits, credits = session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(case((Transaction.direction == "debit", Transaction.amount))), 0),
            func.coalesce(func.sum(case((Transaction.direction == "credit", Transaction.amount))), 0),
        ).where(*where)
    ).one()
    rows = session.scalars(
        select(Transaction).where(*where).order_by(*query.order_by()).limit(limit).offset(offset)
    ).all()
    return TransactionPage(
        total=total,
        limit=limit,
        offset=offset,
        sort=query.sort,
        order=query.order,
        debit_total=_money(debits),
        credit_total=_money(credits),
        items=[TransactionOut.model_validate(r) for r in rows],
    )


@router.get("/transactions/facets", response_model=TransactionFacets)
def transaction_facets(session: Session = Depends(get_session)) -> TransactionFacets:
    """Distinct values for the explorer's filter controls."""

    def distinct(col) -> list[str]:
        return list(session.scalars(select(col).distinct().order_by(col)))

    first, last, max_amount = session.execute(
        select(func.min(Transaction.timestamp), func.max(Transaction.timestamp), func.max(Transaction.amount))
    ).one()
    return TransactionFacets(
        categories=distinct(Transaction.category),
        channels=distinct(Transaction.channel),
        countries=distinct(Transaction.country),
        timestamp=DateBounds(first=first, last=last),
        max_amount=_money(max_amount or 0),
    )


@router.get(
    "/transactions/export.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def export_transactions(
    session: Session = Depends(get_session),
    query: TransactionQuery = Depends(transaction_query),
) -> Response:
    """Download every matching transaction (up to EXPORT_LIMIT) as CSV.

    The ``X-Total-Count`` header gives the full match count and
    ``X-Truncated`` says whether the file was cut off at the limit.
    """
    where = query.where()
    total = session.scalar(select(func.count()).select_from(Transaction).where(*where)) or 0
    rows = session.scalars(
        select(Transaction).where(*where).order_by(*query.order_by()).limit(EXPORT_LIMIT)
    ).all()

    buf = io.StringIO()
    fields = list(TransactionOut.model_fields)
    writer = csv.writer(buf)
    writer.writerow(fields)
    for r in rows:
        writer.writerow([_csv_value(getattr(r, f)) for f in fields])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="finsight-transactions.csv"',
            "X-Total-Count": str(total),
            "X-Truncated": "true" if total > EXPORT_LIMIT else "false",
        },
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
