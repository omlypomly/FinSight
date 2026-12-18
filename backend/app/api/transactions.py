"""Read-only endpoints over the stored transaction data."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..db import get_session
from ..ml.explain import top_reasons
from ..ml.features import FEATURE_DESCRIPTIONS
from ..models import AlertReview, AnomalyScore, Customer, Merchant, ModelRun, Transaction
from ..schemas import (
    AlertCounts,
    AlertOut,
    AlertPage,
    AnomalyDetail,
    Contribution,
    CategoryTotal,
    DailyPoint,
    DatasetSummary,
    DateBounds,
    FeatureValue,
    Reason,
    ReviewOut,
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
    if value is None:
        return ""
    return value.isoformat() if isinstance(value, datetime) else value


def _with_scores(*columns):
    """SELECT over transactions, LEFT JOINed to the model's scores.

    A left join keeps credits and every row of a database with no trained
    model yet; their score columns are NULL. When a query uses no score column,
    PostgreSQL drops the join entirely, so plain counts cost nothing extra.
    """
    return select(*columns).select_from(Transaction).outerjoin(
        AnomalyScore, AnomalyScore.transaction_id == Transaction.transaction_id
    )


def _out(txn: Transaction, score: float | None, flagged: bool | None) -> TransactionOut:
    return TransactionOut.model_validate(txn).model_copy(
        update={"anomaly_score": None if score is None else round(score, 4), "flagged": flagged}
    )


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
        _with_scores(
            func.count(),
            func.coalesce(func.sum(case((Transaction.direction == "debit", Transaction.amount))), 0),
            func.coalesce(func.sum(case((Transaction.direction == "credit", Transaction.amount))), 0),
        ).where(*where)
    ).one()
    rows = session.execute(
        _with_scores(Transaction, AnomalyScore.score, AnomalyScore.is_flagged)
        .where(*where)
        .order_by(*query.order_by())
        .limit(limit)
        .offset(offset)
    ).all()
    return TransactionPage(
        total=total,
        limit=limit,
        offset=offset,
        sort=query.sort,
        order=query.order,
        debit_total=_money(debits),
        credit_total=_money(credits),
        items=[_out(*r) for r in rows],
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
    total = session.scalar(_with_scores(func.count()).where(*where)) or 0
    rows = session.execute(
        _with_scores(Transaction, AnomalyScore.score, AnomalyScore.is_flagged)
        .where(*where)
        .order_by(*query.order_by())
        .limit(EXPORT_LIMIT)
    ).all()

    buf = io.StringIO()
    fields = list(TransactionOut.model_fields)
    writer = csv.writer(buf)
    writer.writerow(fields)
    for r in rows:
        out = _out(*r)
        writer.writerow([_csv_value(getattr(out, f)) for f in fields])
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
    row = session.execute(
        _with_scores(Transaction, AnomalyScore.score, AnomalyScore.is_flagged).where(
            Transaction.transaction_id == transaction_id
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="transaction not found")
    return _out(*row)


@router.get("/transactions/{transaction_id}/anomaly", response_model=AnomalyDetail)
def get_transaction_anomaly(transaction_id: str, session: Session = Depends(get_session)) -> AnomalyDetail:
    """The active model's score for one transaction and the feature values it used.

    Returns ``scored: false`` with a reason for credits and when no model has
    been trained, so the UI can say why instead of showing an error.
    """
    txn = session.get(Transaction, transaction_id)
    if txn is None:
        raise HTTPException(status_code=404, detail="transaction not found")
    row = session.execute(
        select(AnomalyScore, ModelRun.threshold, ModelRun.metrics)
        .join(ModelRun, ModelRun.run_id == AnomalyScore.run_id)
        .where(AnomalyScore.transaction_id == transaction_id)
    ).one_or_none()
    if row is None:
        if txn.direction == "credit":
            reason = "Credits (incoming money) are not scored."
        else:
            reason = "No anomaly model has been trained on this dataset yet."
        return AnomalyDetail(transaction_id=transaction_id, scored=False, reason=reason)
    score, threshold, metrics = row
    baseline = _baseline(metrics)
    contributions = None
    if score.contributions:
        contributions = [
            Contribution(name=k, description=FEATURE_DESCRIPTIONS.get(k, k), value=score.features.get(k, 0.0),
                         typical=baseline["baseline"].get(k, 0.0) if baseline else 0.0, contribution=v)
            for k, v in sorted(score.contributions.items(), key=lambda kv: kv[1], reverse=True)
        ]
    return AnomalyDetail(
        transaction_id=transaction_id,
        scored=True,
        run_id=score.run_id,
        score=round(score.score, 4),
        percentile=score.percentile,
        flagged=score.is_flagged,
        threshold=round(threshold, 4),
        split=score.split,
        features=[
            FeatureValue(name=k, value=v, description=FEATURE_DESCRIPTIONS.get(k, k))
            for k, v in score.features.items()
        ],
        baseline_score=round(baseline["baseline_score"], 4) if baseline else None,
        contributions=contributions,
    )


def _baseline(metrics: dict | None) -> dict | None:
    """The run's explanation reference point, if it computed explanations."""
    exp = (metrics or {}).get("explanations")
    return exp if exp and "baseline" in exp else None


@router.get("/alerts", response_model=AlertPage)
def list_alerts(
    session: Session = Depends(get_session),
    query: TransactionQuery = Depends(transaction_query),
    status: Literal["open", "reviewed", "all"] = Query("open", description="Review state of the alerts"),
    limit: int = Query(25, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AlertPage:
    """Flagged transactions, highest score first, each with its top three reasons.

    Accepts the explorer's filters (search, category, dates, ...); the
    ``flagged`` and sort parameters are ignored because an alert queue is
    always "flagged, most suspicious first". ``status`` picks open alerts
    (no verdict yet, the default), reviewed ones (latest verdict first), or all.
    """
    def base(*columns):
        return _with_scores(*columns).outerjoin(
            AlertReview, AlertReview.transaction_id == Transaction.transaction_id
        ).where(*query.where(), AnomalyScore.is_flagged.is_(True))

    n_all, n_reviewed = session.execute(
        base(func.count(), func.count(AlertReview.transaction_id))
    ).one()
    state = {"open": AlertReview.transaction_id.is_(None), "reviewed": AlertReview.transaction_id.is_not(None)}
    cond = [state[status]] if status in state else []
    total = session.scalar(base(func.count()).where(*cond)) or 0
    # Open alerts: most suspicious first. Reviewed: latest verdict first, so an
    # analyst sees (and can undo) what they just did.
    order = ([AlertReview.reviewed_at.desc()] if status == "reviewed" else []) + [
        AnomalyScore.score.desc(), Transaction.transaction_id]
    rows = session.execute(
        base(Transaction, AnomalyScore, AlertReview)
        .where(*cond)
        .order_by(*order)
        .limit(limit)
        .offset(offset)
    ).all()
    metrics = session.scalar(select(ModelRun.metrics).where(ModelRun.is_active.is_(True)))
    baseline = _baseline(metrics)
    items = []
    for txn, sc, review in rows:
        reasons = [
            Reason(name=n, description=FEATURE_DESCRIPTIONS.get(n, n), value=sc.features.get(n, 0.0), contribution=v)
            for n, v in top_reasons(sc.contributions or {})
        ]
        base_out = _out(txn, sc.score, sc.is_flagged)
        items.append(AlertOut(**base_out.model_dump(), percentile=sc.percentile, split=sc.split, reasons=reasons,
                              review=ReviewOut.model_validate(review) if review else None))
    return AlertPage(total=total, limit=limit, offset=offset, status=status,
                     counts=AlertCounts(open=n_all - n_reviewed, reviewed=n_reviewed),
                     baseline_score=round(baseline["baseline_score"], 4) if baseline else None, items=items)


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


@router.get("/daily", response_model=list[DailyPoint])
def daily(
    exclude: list[str] = Query(default=[], description="Categories to leave out, e.g. housing"),
    session: Session = Depends(get_session),
) -> list[DailyPoint]:
    """Debits per calendar day: spend, count, model alerts and mean score.

    The quant chart on the overview draws this like a market series. Moving
    averages and volatility bands are computed in the browser from it. It
    leaves out housing, whose monthly rent days would dwarf everything else.
    """
    day = func.date(Transaction.timestamp)
    query = _with_scores(
        day,
        func.sum(Transaction.amount),
        func.count(),
        func.count().filter(AnomalyScore.is_flagged.is_(True)),
        func.avg(AnomalyScore.score),
    ).where(Transaction.direction == "debit")
    if exclude:
        query = query.where(Transaction.category.not_in(exclude))
    rows = session.execute(
        query
        .group_by(day)
        .order_by(day)
    ).all()
    return [
        DailyPoint(date=str(d)[:10], spend=_money(total or 0), count=n, flagged=f or 0,
                   mean_score=None if m is None else round(float(m), 4))
        for d, total, n, f, m in rows
    ]
