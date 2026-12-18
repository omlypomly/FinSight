"""Tests for per-feature explanations (Shapley values) and the alerts API."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from app.ml.explain import (
    PATTERN_FEATURES,
    explain,
    explanation_agreement,
    shapley_values,
    top_reasons,
    typical_transaction,
)
from app.ml.features import FEATURE_COLUMNS
from app.ml.model import AnomalyModel
from app.ml.store import load_frames, save_run
from app.ml.train import TrainingConfig, train_and_evaluate
from app.synthetic.io import load_to_db

from .conftest import make_client, memory_engine

FAST = TrainingConfig(n_estimators=60, seed_checks=1, grid={"max_samples": [256], "max_features": [1.0]},
                      explain_permutations=4)


@dataclass
class StubModel:
    """Anything with feature_columns and score() can be explained."""

    feature_columns: tuple[str, ...]
    fn: object

    def score(self, df: pd.DataFrame) -> np.ndarray:
        return self.fn(df[list(self.feature_columns)].to_numpy())


# --------------------------------------------------------------------------- #
# The method
# --------------------------------------------------------------------------- #

def test_additive_model_gets_exact_contributions():
    w = np.array([1.0, -2.0, 0.5])
    m = StubModel(("a", "b", "c"), lambda x: x @ w)
    rows = pd.DataFrame({"a": [3.0, 0.0], "b": [1.0, 2.0], "c": [4.0, -2.0]})
    base = pd.Series({"a": 1.0, "b": 1.0, "c": 0.0})
    phi = shapley_values(m, rows, base, n_permutations=3)
    expected = (rows.to_numpy() - base.to_numpy()) * w
    np.testing.assert_allclose(phi, expected, atol=1e-12)


def test_interaction_is_shared_fairly():
    # score = a * b, baseline 0: neither feature matters alone, together they
    # add 6. Exact Shapley gives each 3. Antithetic orders hit it exactly for two features.
    m = StubModel(("a", "b"), lambda x: x[:, 0] * x[:, 1])
    phi = shapley_values(m, pd.DataFrame({"a": [2.0], "b": [3.0]}), pd.Series({"a": 0.0, "b": 0.0}), 1)
    np.testing.assert_allclose(phi, [[3.0, 3.0]])


def test_contributions_add_up_to_the_score_gap_on_a_real_forest():
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.normal(size=(400, len(FEATURE_COLUMNS))), columns=list(FEATURE_COLUMNS))
    model = AnomalyModel.fit(X, n_estimators=40)
    odd = X.iloc[:5].copy()
    odd["txns_last_1h"] = 9.0  # one extreme feature
    base = typical_transaction(X, model.feature_columns)
    phi = shapley_values(model, odd, base, n_permutations=6)
    gap = model.score(odd) - model.score(pd.DataFrame([base]))[0]
    np.testing.assert_allclose(phi.sum(axis=1), gap, atol=1e-9)
    # The extreme feature is the main reason for every row.
    assert (np.array(FEATURE_COLUMNS)[phi.argmax(axis=1)] == "txns_last_1h").all()


def test_explain_covers_every_flagged_row():
    rng = np.random.default_rng(1)
    X = pd.DataFrame(rng.normal(size=(300, len(FEATURE_COLUMNS))), columns=list(FEATURE_COLUMNS),
                     index=[f"T{i}" for i in range(300)])
    model = AnomalyModel.fit(X, n_estimators=30)
    scores = model.score(X)
    model.threshold = float(np.quantile(scores, 0.9))  # 10% flagged, more than top_share
    e = explain(model, X, scores, np.ones(300, dtype=bool), top_share=0.02, n_permutations=2)
    assert set(X.index[scores >= model.threshold]) <= set(e.contributions.index)
    with pytest.raises(ValueError):
        explain(model, X, scores, np.ones(300, dtype=bool), top_share=0)


def test_top_reasons_keeps_positive_pushes_only():
    assert top_reasons({"a": 0.1, "b": -0.3, "c": 0.4, "d": 0.0, "e": 0.2}) == [
        ("c", 0.4), ("e", 0.2), ("a", 0.1)]
    assert top_reasons(pd.Series({"a": -1.0})) == []


def test_explanation_agreement():
    c = pd.DataFrame({"txns_last_1h": [0.2, 0.0], "hour_rarity": [0.0, 0.3]}, index=["x", "y"])
    kinds = pd.Series({"x": "card_testing", "y": "card_testing"})
    flagged = pd.Series({"x": True, "y": True})
    a = explanation_agreement(c, kinds, c.index, flagged)
    assert a == {"card_testing": {"explained": 2, "top1": 0.5, "top3": 0.5}}
    assert set(PATTERN_FEATURES) == {"amount_spike", "card_testing", "impossible_travel",
                                     "unusual_hour", "account_takeover"}
    assert all(f in FEATURE_COLUMNS for fs in PATTERN_FEATURES.values() for f in fs)


# --------------------------------------------------------------------------- #
# Pipeline, storage and API
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def result(dataset):
    return train_and_evaluate(dataset.transactions, dataset.customers, dataset.labels, FAST)


def test_training_explains_alerts(result):
    e = result.explanations
    flagged = result.scores.index[result.scores["is_flagged"]]
    assert set(flagged) <= set(e.contributions.index)
    gap = result.scores["score"].reindex(e.contributions.index) - e.baseline_score
    np.testing.assert_allclose(e.contributions.sum(axis=1), gap, atol=1e-9)
    exp = result.metrics["explanations"]
    assert exp["explained_rows"] == len(e.contributions)
    assert set(exp["baseline"]) == set(FEATURE_COLUMNS)


def test_explanations_can_be_switched_off(dataset):
    cfg = TrainingConfig(n_estimators=20, seed_checks=0, grid={"max_samples": [256], "max_features": [1.0]},
                         explain=False)
    r = train_and_evaluate(dataset.transactions, dataset.customers, dataset.labels, cfg)
    assert r.explanations is None and "explanations" not in r.metrics


@pytest.fixture(scope="module")
def client_with_alerts(dataset, result):
    engine = memory_engine()
    load_to_db(dataset, engine)
    # A database from before explanations (and Alembic) existed: create_all
    # tables, no alembic_version and no contributions column. Saving a run must
    # stamp it at the baseline revision, add the column and run later migrations.
    with engine.begin() as conn:
        for table in ("alembic_version", "alert_reviews", "monitoring_reports", "anomaly_scores"):
            conn.execute(text(f"DROP TABLE {table}"))
        conn.execute(text(
            "CREATE TABLE anomaly_scores (transaction_id VARCHAR(16) PRIMARY KEY, run_id VARCHAR(40), score FLOAT, "
            "percentile FLOAT, is_flagged BOOLEAN, split VARCHAR(12), features JSON)"))
    tx, customers, labels = load_frames(engine)
    save_run(train_and_evaluate(tx, customers, labels, FAST), engine)
    with make_client(engine) as c:
        yield c


def test_alerts_are_flagged_sorted_and_explained(client_with_alerts):
    body = client_with_alerts.get("/api/alerts", params={"limit": 200}).json()
    items = body["items"]
    assert body["total"] > 0 and items and body["baseline_score"] is not None
    assert all(i["flagged"] for i in items)
    scores = [i["anomaly_score"] for i in items]
    assert scores == sorted(scores, reverse=True)
    for i in items:
        assert 1 <= len(i["reasons"]) <= 3
        c = [r["contribution"] for r in i["reasons"]]
        assert all(x > 0 for x in c) and c == sorted(c, reverse=True)
        assert all(r["description"] for r in i["reasons"])


def test_alerts_accept_explorer_filters(client_with_alerts):
    all_alerts = client_with_alerts.get("/api/alerts", params={"limit": 200}).json()
    cat = all_alerts["items"][0]["category"]
    some = client_with_alerts.get("/api/alerts", params={"category": cat, "limit": 200}).json()
    assert 0 < some["total"] <= all_alerts["total"]
    assert {i["category"] for i in some["items"]} == {cat}
    assert client_with_alerts.get("/api/alerts", params={"limit": 0}).status_code == 422


def test_anomaly_detail_includes_contributions(client_with_alerts):
    tid = client_with_alerts.get("/api/alerts", params={"limit": 1}).json()["items"][0]["transaction_id"]
    d = client_with_alerts.get(f"/api/transactions/{tid}/anomaly").json()
    contrib = d["contributions"]
    assert [c["name"] for c in contrib] != [] and {c["name"] for c in contrib} == set(FEATURE_COLUMNS)
    values = [c["contribution"] for c in contrib]
    assert values == sorted(values, reverse=True)
    # Stored rounded to 5 decimals, so allow a little slack.
    assert sum(values) + d["baseline_score"] == pytest.approx(d["score"], abs=1e-3)


def test_low_scores_have_no_contributions(client_with_alerts):
    body = client_with_alerts.get("/api/transactions",
                                  params={"sort": "anomaly_score", "order": "asc", "direction": "debit"}).json()
    d = client_with_alerts.get(f"/api/transactions/{body['items'][0]['transaction_id']}/anomaly").json()
    assert d["scored"] is True and d["contributions"] is None


def test_alerts_never_reveal_labels(client_with_alerts, dataset):
    text_ = client_with_alerts.get("/api/alerts", params={"limit": 200}).text.lower()
    assert "anomaly_type" not in text_ and "anomaly_event_id" not in text_
    assert not any(kind in text_ for kind in dataset.labels["anomaly_type"].unique())


def test_daily_series(client_with_alerts, dataset):
    days = client_with_alerts.get("/api/daily").json()
    tx = dataset.transactions
    debits = tx[tx["direction"] == "debit"]
    assert [d["date"] for d in days] == sorted({str(t)[:10] for t in debits["timestamp"]})
    assert sum(d["count"] for d in days) == len(debits)
    assert sum(float(d["spend"]) for d in days) == pytest.approx(float(debits["amount"].astype(float).sum()), abs=0.05)
    total_flagged = client_with_alerts.get("/api/model").json()["flagged_count"]
    assert sum(d["flagged"] for d in days) == total_flagged
    assert all(d["mean_score"] is not None for d in days)


def test_daily_series_can_leave_out_categories(client_with_alerts, dataset):
    days = client_with_alerts.get("/api/daily", params={"exclude": ["housing", "travel"]}).json()
    tx = dataset.transactions
    kept = tx[(tx["direction"] == "debit") & ~tx["category"].isin(["housing", "travel"])]
    assert sum(d["count"] for d in days) == len(kept)
    assert sum(float(d["spend"]) for d in days) == pytest.approx(float(kept["amount"].astype(float).sum()), abs=0.05)


def test_daily_series_before_training(client):
    days = client.get("/api/daily").json()
    assert days and all(d["flagged"] == 0 and d["mean_score"] is None for d in days)


# The Model Lab's aggregates come from the same stored explanations.
def test_lab_feature_impact(client_with_alerts):
    lab = client_with_alerts.get("/api/lab").json()
    impact = lab["feature_impact"]
    assert lab["explained_alerts"] > 0 and impact
    assert [f["mean_abs"] for f in impact] == sorted((f["mean_abs"] for f in impact), reverse=True)
    assert sum(f["top_reason_share"] for f in impact) == pytest.approx(1, abs=0.01)
    assert all(f["description"] for f in impact)


def test_lab_returns_no_transaction_data(client_with_alerts):
    text = client_with_alerts.get("/api/lab").text
    for leaked in ("transaction_id", "customer_id", "is_anomaly", "TransactionID", "isFraud", "card1\":"):
        assert leaked not in text
