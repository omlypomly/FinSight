"""Analyst verdicts on alerts: the write side of the alert queue.

A verdict is the label a real fraud team gets: an analyst looks at an alert
and says "confirmed fraud" or "false alarm". These are kept apart from the
synthetic ground truth (``anomaly_labels``), which the API never exposes. The
reporting centre and the feedback model (:mod:`app.ml.feedback`) read them.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import AlertReview, AnomalyScore, Transaction
from ..schemas import ReviewIn, ReviewOut

router = APIRouter(tags=["reviews"])


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


@router.put("/alerts/{transaction_id}/review", response_model=ReviewOut)
def review_alert(transaction_id: str, body: ReviewIn, session: Session = Depends(get_session)) -> ReviewOut:
    """Record (or replace) a verdict. Only scored debits can be reviewed.

    A second PUT overwrites the first, so an analyst can correct a mistake;
    the latest verdict is the one the reports and the feedback model use.
    """
    txn = session.get(Transaction, transaction_id)
    if txn is None:
        raise HTTPException(status_code=404, detail="transaction not found")
    score = session.scalar(select(AnomalyScore).where(AnomalyScore.transaction_id == transaction_id))
    if score is None:
        raise HTTPException(status_code=409, detail="only scored debits can be reviewed; train a model first")
    review = session.get(AlertReview, transaction_id) or AlertReview(transaction_id=transaction_id)
    review.verdict = body.verdict
    review.note = body.note.strip() if body.note and body.note.strip() else None
    review.reviewer = body.reviewer
    review.source = "analyst"
    review.run_id = score.run_id
    review.score_at_review = score.score
    review.was_flagged = score.is_flagged
    review.reviewed_at = _now()
    session.add(review)
    session.commit()
    return ReviewOut.model_validate(review)


@router.delete("/alerts/{transaction_id}/review", status_code=204)
def undo_review(transaction_id: str, session: Session = Depends(get_session)) -> Response:
    """Remove a verdict, putting the alert back in the open queue."""
    review = session.get(AlertReview, transaction_id)
    if review is None:
        raise HTTPException(status_code=404, detail="no review for this transaction")
    session.delete(review)
    session.commit()
    return Response(status_code=204)
