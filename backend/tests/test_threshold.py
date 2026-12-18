"""Alert-threshold policies: capacity, cost and the operating curve."""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.threshold import capacity_threshold, cost_threshold, operating_curve, outcome, threshold_grid
from app.ml.train import TrainingConfig, train_and_evaluate

from .test_ml import FAST


def test_capacity_threshold_respects_the_budget():
    s = np.array([0.9, 0.8, 0.7, 0.6, 0.5, 0.4])
    assert capacity_threshold(s, n_days=2, per_day=1) == 0.8          # 2 alerts
    assert (s >= capacity_threshold(s, 3, 1)).sum() == 3
    assert (s >= capacity_threshold(s, 1, 100)).sum() == 6
    assert (s >= capacity_threshold(s, 10, 0.05)).sum() == 0
    # Ties at the boundary would overshoot, so the cut-off moves up.
    tied = np.array([0.9, 0.7, 0.7, 0.7, 0.1])
    assert (tied >= capacity_threshold(tied, 2, 1)).sum() == 1
    with pytest.raises(ValueError):
        capacity_threshold(s, 1, 0)


def test_cost_threshold_by_hand():
    s = np.array([0.9, 0.8, 0.7, 0.6])
    y = np.array([1, 0, 1, 0])
    amt = np.array([100.0, 5.0, 30.0, 5.0])
    # Alert top-1: 10 + 30 = 40; top-3: 30 + 0 = 30; top-0: 130; top-2: 20 + 30 = 50; top-4: 40.
    assert cost_threshold(y, s, amt, review_cost=10) == 0.7
    # Expensive reviews: alert only the $100 fraud (cost 50 + 30 = 80 vs 130 for none).
    assert cost_threshold(y, s, amt, review_cost=50) == 0.9
    # Reviews dearer than any fraud: alert nothing.
    assert (s >= cost_threshold(y, s, amt, review_cost=500)).sum() == 0
    o = outcome(y, s, amt, 0.7, n_days=1, review_cost=10)
    assert o == {"alerts": 3, "alerts_per_day": 3.0, "precision": 2 / 3, "recall": 1.0,
                 "caught_amount": 130.0, "missed_amount": 0.0, "cost": 30.0}


def test_operating_curve_matches_direct_counts():
    rng = np.random.default_rng(0)
    s = rng.random(500)
    y = (rng.random(500) < 0.05).astype(int)
    amt = rng.uniform(1, 100, 500)
    grid = threshold_grid(s, n_points=40, top_share=0.3)
    assert np.all(np.diff(grid) < 0)
    c = operating_curve(y, s, amt, n_days=5, thresholds=grid)
    for t, a, tp, caught in zip(c["thresholds"], c["alerts"], c["true_positives"], c["caught_amount"]):
        f = s >= t
        assert a == f.sum() and tp == (f & (y == 1)).sum()
        assert caught == pytest.approx(amt[f & (y == 1)].sum(), abs=0.01)
    assert c["positives"] == y.sum() and c["days"] == 5


def test_training_reports_every_policy(dataset):
    for policy in ("capacity", "cost"):
        cfg = TrainingConfig(**{**FAST.__dict__, "threshold_policy": policy, "alerts_per_day": 2, "explain": False})
        r = train_and_evaluate(dataset.transactions, dataset.customers, dataset.labels, cfg)
        tp = r.metrics["threshold_policy"]
        assert tp["policy"] == policy and {o["policy"] for o in tp["options"]} == {"f1", "capacity", "cost"}
        chosen = next(o for o in tp["options"] if o["policy"] == policy)
        assert chosen["threshold"] == r.model.threshold
        cap = next(o for o in tp["options"] if o["policy"] == "capacity")
        assert cap["validation"]["alerts_per_day"] <= 2 + 1e-9
        cost = next(o for o in tp["options"] if o["policy"] == "cost")
        assert all(cost["validation"]["cost"] <= o["validation"]["cost"] + 1e-6 for o in tp["options"])
        curve = r.metrics["operating_curve"]["validation"]
        assert len(curve["thresholds"]) == len(curve["alerts"]) > 10
    with pytest.raises(ValueError):
        TrainingConfig(threshold_policy="vibes")
