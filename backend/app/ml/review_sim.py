"""A simulated analyst team that reviews alerts, so the feedback loop can be studied.

FinSight has no real fraud analysts, but milestone 5 needs verdicts: the
reporting centre counts them and :mod:`app.ml.feedback` learns from them.
This module plays the part of a small team, as fraud-detection research does
when real feedback isn't available:

* **Capacity.** Each day the team reviews at most ``capacity`` alerts, the
  highest scores first. Alerts they can't reach wait in the queue for the
  next day, which is how a backlog forms.
* **Mistakes.** The verdict comes from the hidden ground truth, but analysts
  are not perfect: a real fraud is waved through with probability
  ``miss_rate`` and a normal purchase is wrongly confirmed with probability
  ``false_confirm_rate``. The feedback model is trained on these noisy
  verdicts and evaluated on the true labels, which is the honest set-up.
* **Random audits.** Each day the team also reviews ``audits`` randomly
  chosen *unflagged* purchases. Without them every label comes from the
  model's own alerts (selection bias: a model trained only on what it already
  flags can never learn about what it misses). Audits also let the reporting
  centre estimate how much fraud slips through, without ground truth.
* **Delay.** A verdict arrives between 1 and 36 hours after the purchase.

Every simulated verdict is stored with ``source = "simulated"``. Verdicts
typed in the UI (``source = "analyst"``) are never touched.

This is the one place outside evaluation code that reads ``anomaly_labels``.

Run::

    python -m app.ml.review_sim                 # defaults: 25 alerts and 10 audits a day
    python -m app.ml.review_sim --leave-open 7  # keep the last 7 days unreviewed (the default)
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

SIM_REVIEWER = "sim-team"


@dataclass(frozen=True)
class SimConfig:
    capacity: int = 25           # alerts reviewed per day
    audits: int = 10             # random unflagged purchases reviewed per day
    miss_rate: float = 0.05      # P(verdict "legitimate" | real fraud)
    false_confirm_rate: float = 0.002  # P(verdict "fraud" | normal purchase)
    leave_open_days: int = 7     # the last days stay unreviewed, so the queue has work
    seed: int = 0

    def __post_init__(self) -> None:
        if self.capacity < 0 or self.audits < 0 or self.leave_open_days < 0:
            raise ValueError("capacity, audits and leave_open_days must be zero or more")
        for name in ("miss_rate", "false_confirm_rate"):
            if not 0 <= getattr(self, name) < 0.5:
                raise ValueError(f"{name} must be in [0, 0.5)")


def simulate_reviews(scored: pd.DataFrame, fraud_ids: set[str], config: SimConfig | None = None,
                     skip: set[str] | None = None) -> pd.DataFrame:
    """Return one row per simulated verdict.

    ``scored`` needs ``transaction_id, timestamp, score, is_flagged, run_id``
    for every scored debit. ``fraud_ids`` is the hidden ground truth.
    ``skip`` holds transactions that already have an analyst's verdict.
    """
    cfg = config or SimConfig()
    rng = np.random.default_rng(cfg.seed)
    skip = skip or set()
    df = scored.loc[~scored["transaction_id"].isin(skip)].copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["day"] = df["timestamp"].dt.normalize()
    last_day = df["day"].max() - pd.Timedelta(days=cfg.leave_open_days)
    df = df[df["day"] <= last_day]

    picked: list[pd.DataFrame] = []
    backlog = df.iloc[:0]
    flagged = df[df["is_flagged"]]
    for day, todays in flagged.groupby("day", sort=True):
        queue = pd.concat([backlog, todays]).sort_values("score", ascending=False)
        picked.append(queue.head(cfg.capacity).assign(was_flagged=True, review_day=day))
        backlog = queue.iloc[cfg.capacity:]
    if cfg.audits:
        pool = df[~df["is_flagged"]]
        for day, todays in pool.groupby("day", sort=True):
            k = min(cfg.audits, len(todays))
            idx = rng.choice(len(todays), size=k, replace=False)
            picked.append(todays.iloc[idx].assign(was_flagged=False, review_day=day))
    if not picked:
        return pd.DataFrame(columns=["transaction_id", "verdict", "note", "reviewer", "source", "run_id",
                                     "score_at_review", "was_flagged", "reviewed_at"])
    out = pd.concat(picked, ignore_index=True)
    is_fraud = out["transaction_id"].isin(fraud_ids).to_numpy()
    u = rng.random(len(out))
    says_fraud = np.where(is_fraud, u >= cfg.miss_rate, u < cfg.false_confirm_rate)
    delay = pd.to_timedelta(rng.uniform(1, 36, len(out)), unit="h")
    # A backlogged alert can't be reviewed before the day it was picked up.
    reviewed_at = np.maximum(out["timestamp"] + delay, out["review_day"] + pd.Timedelta(hours=9))
    return pd.DataFrame({
        "transaction_id": out["transaction_id"],
        "verdict": np.where(says_fraud, "fraud", "legitimate"),
        "note": None,
        "reviewer": SIM_REVIEWER,
        "source": "simulated",
        "run_id": out["run_id"],
        "score_at_review": out["score"].astype(float),
        "was_flagged": out["was_flagged"].astype(bool),
        "reviewed_at": pd.to_datetime(reviewed_at).dt.floor("s"),
    })


def run(engine, config: SimConfig) -> pd.DataFrame:
    """Replace the simulated verdicts in the database. Analyst verdicts are kept."""
    from sqlalchemy import delete, select

    from ..db import init_db
    from ..models import AlertReview, AnomalyLabel, AnomalyScore, Transaction

    init_db(engine)
    with engine.connect() as conn:
        scored = pd.read_sql(
            select(AnomalyScore.transaction_id, Transaction.timestamp, AnomalyScore.score,
                   AnomalyScore.is_flagged, AnomalyScore.run_id)
            .join(Transaction, Transaction.transaction_id == AnomalyScore.transaction_id), conn)
        fraud = set(conn.execute(select(AnomalyLabel.transaction_id)).scalars())
        analyst = set(conn.execute(
            select(AlertReview.transaction_id).where(AlertReview.source != "simulated")).scalars())
    if scored.empty:
        raise ValueError("no scores stored: train a model first (python -m app.ml.cli)")
    reviews = simulate_reviews(scored, fraud, config, skip=analyst)
    with engine.begin() as conn:
        conn.execute(delete(AlertReview).where(AlertReview.source == "simulated"))
        rows = reviews.astype(object).where(reviews.notna(), None).to_dict(orient="records")
        for r in rows:
            r["reviewed_at"] = pd.Timestamp(r["reviewed_at"]).to_pydatetime()
        if rows:
            conn.execute(AlertReview.__table__.insert(), rows)
    return reviews


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Simulate an analyst team reviewing FinSight's alerts.")
    d = SimConfig()
    p.add_argument("--capacity", type=int, default=d.capacity, help="alerts reviewed per day (%(default)s)")
    p.add_argument("--audits", type=int, default=d.audits, help="random unflagged purchases reviewed per day (%(default)s)")
    p.add_argument("--miss-rate", type=float, default=d.miss_rate, help="share of real fraud called legitimate (%(default)s)")
    p.add_argument("--false-confirm-rate", type=float, default=d.false_confirm_rate,
                   help="share of normal purchases wrongly confirmed (%(default)s)")
    p.add_argument("--leave-open", type=int, default=d.leave_open_days, help="last days left unreviewed (%(default)s)")
    p.add_argument("--seed", type=int, default=d.seed)
    args = p.parse_args(argv)
    try:
        cfg = SimConfig(args.capacity, args.audits, args.miss_rate, args.false_confirm_rate, args.leave_open, args.seed)
        from ..db import get_engine

        reviews = run(get_engine(), cfg)
    except ValueError as exc:
        print(f"Cannot simulate: {exc}", file=sys.stderr)
        return 1
    flagged = reviews[reviews["was_flagged"]]
    audits = reviews[~reviews["was_flagged"]]
    print(f"Stored {len(reviews):,} simulated verdicts: {len(flagged):,} alerts "
          f"({(flagged['verdict'] == 'fraud').sum():,} confirmed fraud) and {len(audits):,} random audits "
          f"({(audits['verdict'] == 'fraud').sum():,} found fraud).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
