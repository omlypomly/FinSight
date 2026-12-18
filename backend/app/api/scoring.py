"""Real-time scoring: one new payment in, a score and its reasons out.

The heavy lifting is in :mod:`app.ml.realtime`, which reuses the training
code. This endpoint is read-only: the payment is scored, not stored.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_session
from ..ml.features import FEATURE_DESCRIPTIONS
from ..ml.realtime import Payment, ScoringUnavailable, load_active_model, score_payment
from ..models import Merchant
from ..schemas import Contribution, FeatureValue, MerchantOut, Reason, ScoreIn, ScoreLatency, ScoreOut

router = APIRouter(tags=["scoring"])


@router.post("/score", response_model=ScoreOut)
def score(body: ScoreIn, session: Session = Depends(get_session)) -> ScoreOut:
    """Score a payment against the customer's history up to ``timestamp``.

    Only purchases before ``timestamp`` count as history, so any moment can be
    replayed ("what if this card were used here, then?"). 404 for an unknown
    customer or merchant; 503 when no usable model file is available.
    """
    try:
        model, run = load_active_model(session, get_settings().model_path)
    except ScoringUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    payment = Payment(body.customer_id, body.merchant_id, float(body.amount), body.timestamp.replace(tzinfo=None),
                      body.channel, body.country.upper())
    try:
        out = score_payment(session, model, run, payment, explain=body.explain)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    feats = out["features"]
    contrib = out["contributions"]
    baseline = (run.metrics or {}).get("explanations", {}).get("baseline", {})
    return ScoreOut(
        run_id=out["run_id"],
        score=round(out["score"], 4),
        percentile=round(out["percentile"], 3),
        threshold=round(out["threshold"], 4),
        flagged=out["flagged"],
        merchant_name=out["merchant_name"],
        category=out["category"],
        features=[FeatureValue(name=k, value=v, description=FEATURE_DESCRIPTIONS.get(k, k)) for k, v in feats.items()],
        baseline_score=None if out["baseline_score"] is None else round(out["baseline_score"], 4),
        contributions=None if contrib is None else [
            Contribution(name=k, description=FEATURE_DESCRIPTIONS.get(k, k), value=feats[k],
                         typical=baseline.get(k, 0.0), contribution=v)
            for k, v in sorted(contrib.items(), key=lambda kv: kv[1], reverse=True)
        ],
        reasons=[Reason(name=n, description=FEATURE_DESCRIPTIONS.get(n, n), value=feats[n], contribution=v)
                 for n, v in out["reasons"]],
        latency_ms=ScoreLatency(**{k: round(v, 2) for k, v in out["latency_ms"].items()}),
    )


@router.get("/merchants", response_model=list[MerchantOut])
def merchants(
    q: str = Query("", max_length=64, description="Name, id or category contains"),
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[MerchantOut]:
    """Merchant lookup for the scoring form."""
    query = select(Merchant).order_by(Merchant.name).limit(limit)
    if q.strip():
        like = f"%{q.strip().replace('%', r'\%').replace('_', r'\_')}%"
        query = query.where(or_(Merchant.name.ilike(like, escape="\\"), Merchant.merchant_id.ilike(like, escape="\\"),
                                Merchant.category.ilike(like, escape="\\")))
    return [MerchantOut.model_validate(m) for m in session.scalars(query)]
