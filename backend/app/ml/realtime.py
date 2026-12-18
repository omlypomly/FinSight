"""Scoring one new payment as it happens, with the same code as training.

Batch training scores every stored purchase at once. A card network needs the
opposite: one payment, now, in milliseconds. The risk in building a second
code path for that is **training/serving skew**: the live features are
computed slightly differently from the training features (a different
rounding, a window that includes the current payment, ...), and the model
silently gets inputs it never saw. Here there is no second path:

1. read the customer's earlier debits from PostgreSQL (one indexed query on
   ``(customer_id, timestamp)``);
2. append the new payment and run the very same :func:`build_features`
   used in training, then keep the last row. Because the features are
   causal, the earlier rows don't depend on the new one;
3. score it with the saved forest and explain it with the same Shapley code.

A test scores stored purchases through this path and checks it reproduces
the batch scores exactly.

``python -m app.ml.realtime`` measures latency and that parity on a sample of
stored purchases.
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Customer, Merchant, ModelRun, Transaction
from .explain import shapley_values, top_reasons
from .features import build_features
from .model import AnomalyModel

NEW_ID = "__new__"


class ScoringUnavailable(RuntimeError):
    """No usable model (not trained, file missing, or out of date)."""


@dataclass
class Payment:
    customer_id: str
    merchant_id: str
    amount: float
    timestamp: datetime
    channel: str
    country: str


@lru_cache(maxsize=2)
def _load(path: str, mtime: float) -> AnomalyModel:
    model = AnomalyModel.load(path)
    # One payment at a time: threads cost more to start than the work they'd share.
    model.forest.set_params(n_jobs=1)
    return model


def load_active_model(session: Session, path: str) -> tuple[AnomalyModel, ModelRun]:
    run = session.scalar(select(ModelRun).where(ModelRun.is_active.is_(True)))
    if run is None:
        raise ScoringUnavailable("No anomaly model trained yet. Run: python -m app.ml.cli")
    p = Path(path)
    if not p.exists():
        raise ScoringUnavailable(f"Model file {path} not found. Retrain with python -m app.ml.cli")
    model = _load(str(p.resolve()), p.stat().st_mtime)
    if model.run_id not in (None, run.run_id):
        raise ScoringUnavailable(
            f"The model file is from run {model.run_id} but the active run is {run.run_id}. Retrain to sync them.")
    return model, run


def features_for(session: Session, payment: Payment) -> tuple[pd.Series, Merchant]:
    """The model's input row for ``payment``, built from the customer's earlier debits."""
    customer = session.get(Customer, payment.customer_id)
    if customer is None:
        raise LookupError("customer not found")
    merchant = session.get(Merchant, payment.merchant_id)
    if merchant is None:
        raise LookupError("merchant not found")
    cols = [Transaction.transaction_id, Transaction.customer_id, Transaction.timestamp, Transaction.amount,
            Transaction.direction, Transaction.merchant_id, Transaction.category, Transaction.channel,
            Transaction.country]
    history = session.execute(
        select(*cols).where(Transaction.customer_id == payment.customer_id,
                            Transaction.direction == "debit",
                            Transaction.timestamp < payment.timestamp)
    ).all()
    df = pd.DataFrame(history, columns=[c.key for c in cols])
    new = pd.DataFrame([{
        "transaction_id": NEW_ID, "customer_id": payment.customer_id, "timestamp": pd.Timestamp(payment.timestamp),
        "amount": float(payment.amount), "direction": "debit", "merchant_id": merchant.merchant_id,
        "category": merchant.category, "channel": payment.channel, "country": payment.country,
    }])
    df = pd.concat([df, new], ignore_index=True) if len(df) else new
    df["amount"] = df["amount"].astype(float)
    customers = pd.DataFrame({"customer_id": [customer.customer_id], "home_country": [customer.home_country]})
    feats = build_features(df, customers)
    return feats.loc[NEW_ID], merchant


def score_payment(session: Session, model: AnomalyModel, run: ModelRun, payment: Payment,
                  explain: bool = True) -> dict:
    t0 = time.perf_counter()
    row, merchant = features_for(session, payment)
    t1 = time.perf_counter()
    frame = row.to_frame().T
    score = float(model.score(frame)[0])
    pct = float(model.percentile(np.array([score]))[0])
    t2 = time.perf_counter()
    contributions = None
    base_score = None
    exp = (run.metrics or {}).get("explanations")
    if explain and exp and exp.get("baseline"):
        baseline = pd.Series(exp["baseline"])
        values = shapley_values(model, frame, baseline)[0]
        contributions = dict(zip(model.feature_columns, (float(v) for v in values)))
        base_score = float(exp["baseline_score"])
    t3 = time.perf_counter()
    return {
        "run_id": run.run_id,
        "score": score,
        "percentile": pct,
        "threshold": float(run.threshold),
        "flagged": score >= run.threshold,
        "merchant_name": merchant.name,
        "category": merchant.category,
        "features": {k: float(v) for k, v in row.items()},
        "baseline_score": base_score,
        "contributions": contributions,
        "reasons": top_reasons(contributions or {}),
        "latency_ms": {"features": (t1 - t0) * 1000, "score": (t2 - t1) * 1000, "explain": (t3 - t2) * 1000,
                       "total": (t3 - t0) * 1000},
    }


def main(argv: list[str] | None = None) -> int:
    """Latency and parity check on stored purchases."""
    p = argparse.ArgumentParser(description="Benchmark real-time scoring against the stored batch scores.")
    p.add_argument("-n", type=int, default=200, help="purchases to score (%(default)s)")
    p.add_argument("--no-explain", action="store_true")
    args = p.parse_args(argv)
    from sqlalchemy.orm import sessionmaker

    from ..config import get_settings
    from ..db import get_engine
    from ..models import AnomalyScore

    session = sessionmaker(bind=get_engine())()
    model, run = load_active_model(session, get_settings().model_path)
    sample = session.execute(
        select(Transaction, AnomalyScore.score).join(AnomalyScore, AnomalyScore.transaction_id == Transaction.transaction_id)
        .order_by(AnomalyScore.transaction_id).limit(args.n * 50)
    ).all()[:: 50][: args.n]
    totals, diffs = [], []
    for txn, stored in sample:
        out = score_payment(session, model, run, Payment(txn.customer_id, txn.merchant_id, float(txn.amount),
                                                         txn.timestamp, txn.channel, txn.country),
                            explain=not args.no_explain)
        totals.append(out["latency_ms"]["total"])
        diffs.append(abs(out["score"] - stored))
    t = np.array(totals)
    print(f"Scored {len(t)} stored purchases one at a time{' with explanations' if not args.no_explain else ''}.")
    print(f"  latency p50 {np.percentile(t, 50):.1f} ms, p95 {np.percentile(t, 95):.1f} ms, max {t.max():.1f} ms")
    print(f"  max |real-time score - batch score| = {max(diffs):.2e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
