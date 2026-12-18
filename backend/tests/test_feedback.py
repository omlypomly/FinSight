"""The feedback-loop experiment: supervised models trained on analyst verdicts."""

from __future__ import annotations

import pandas as pd
import pytest

from app.ml import feedback
from app.ml.feedback import FeedbackData, evaluate_feedback, render
from app.ml.review_sim import SimConfig, run as run_sim
from app.ml.store import load_frames, save_run
from app.ml.train import train_and_evaluate
from app.synthetic.io import load_to_db

from .conftest import memory_engine
from .test_ml import FAST


@pytest.fixture(scope="module")
def data(dataset):
    engine = memory_engine()
    load_to_db(dataset, engine)
    tx, customers, labels = load_frames(engine)
    save_run(train_and_evaluate(tx, customers, labels, FAST), engine)
    run_sim(engine, SimConfig(audits=20, leave_open_days=0))
    return feedback.load(engine)


def test_only_verdicts_before_the_test_period_are_used(data, monkeypatch):
    seen: list[pd.Index] = []
    real_fit = feedback._fit

    def spy(X, y):
        seen.append(X.index)
        return real_fit(X, y)

    monkeypatch.setattr(feedback, "_fit", spy)
    evaluate_feedback(data)
    reviewed_at = data.reviews["reviewed_at"]
    assert seen and all((reviewed_at.loc[idx] < data.test_start).all() for idx in seen)


def test_training_labels_are_verdicts_not_truth(data):
    """Flip every verdict: the supervised ranking must change (it learns from verdicts)."""
    base = evaluate_feedback(data)
    flipped = FeedbackData(**{**data.__dict__, "reviews": data.reviews.assign(
        verdict=data.reviews["verdict"].map({"fraud": "legitimate", "legitimate": "fraud"}))})
    worse = evaluate_feedback(flipped)
    assert worse["test"]["alerts_and_audits"]["pr_auc"] < base["test"]["alerts_and_audits"]["pr_auc"]
    # The forest doesn't use verdicts at all.
    assert worse["test"]["isolation_forest"] == base["test"]["isolation_forest"]


def test_results_shape_and_report(data):
    r = evaluate_feedback(data)
    assert set(r["test"]) >= {"isolation_forest", "alerts_only", "alerts_and_audits", "blend"}
    k = r["alert_budget"]
    assert k > 0 and all(0 <= m["precision"] <= 1 for m in r["test"].values())
    assert r["training_verdicts"]["alerts_and_audits"]["audits"] > 0
    assert r["learning_curve"] and all(row["cutoff"] <= str(data.test_start.date()) for row in r["learning_curve"])
    text = render(r)
    assert "## Test results" in text and "Learning curve" in text


def test_too_few_verdicts_are_skipped(data):
    few = FeedbackData(**{**data.__dict__, "reviews": data.reviews.head(5)})
    r = evaluate_feedback(few)
    assert set(r["test"]) == {"isolation_forest"}


def test_seed_robustness(data):
    from app.ml.feedback import seed_robustness

    r = seed_robustness(data, 2)
    assert r["seeds"] == 2
    forest = r["pr_auc"]["isolation_forest"]
    assert forest["min"] == forest["max"]  # the forest never sees verdicts
    assert all(m["min"] <= m["mean"] <= m["max"] for m in r["pr_auc"].values())
