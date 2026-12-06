"""Tests for the anomaly pipeline: features, split, metrics, model, training,
storage and the API that serves the scores."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.ml import baseline
from app.ml.evaluate import (
    TimeSplit,
    best_f1_threshold,
    classification_metrics,
    event_recall,
    recall_by_type,
)
from app.ml.features import FEATURE_COLUMNS, build_features
from app.ml.model import AnomalyModel
from app.ml.store import load_frames, save_run
from app.ml.train import TrainingConfig, train_and_evaluate
from app.synthetic.io import load_to_db

from .conftest import make_client, memory_engine

FAST = TrainingConfig(n_estimators=60, seed_checks=1, grid={"max_samples": [256], "max_features": [1.0]})
CUSTOMERS = pd.DataFrame({"customer_id": ["C1", "C2"], "home_country": ["CA", "CA"]})


def _tx(rows: list[tuple]) -> pd.DataFrame:
    """Build transactions from (id, customer, timestamp, amount, merchant, category, channel, country)."""
    df = pd.DataFrame(
        rows,
        columns=["transaction_id", "customer_id", "timestamp", "amount", "merchant_id",
                 "category", "channel", "country"],
    )
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["direction"] = "debit"
    return df


# --------------------------------------------------------------------------- #
# Features
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def toy() -> pd.DataFrame:
    rows = [(f"T{i:02d}", "C1", f"2026-01-{1 + i:02d} 08:00", 5.0, "M_CAFE", "coffee", "in_store", "CA")
            for i in range(10)]
    rows += [
        ("T50", "C1", "2026-01-11 09:00", 250.0, "M_CAFE", "coffee", "in_store", "CA"),   # 50x usual
        ("T51", "C1", "2026-01-11 11:00", 80.0, "M_PARIS", "dining", "in_store", "FR"),   # 2h later, abroad
        ("T60", "C1", "2026-01-12 03:00", 1.0, "M_NEW", "shopping", "online", "CA"),
        ("T61", "C1", "2026-01-12 03:05", 1.0, "M_NEW", "shopping", "online", "CA"),
        ("T62", "C1", "2026-01-12 03:10", 1.0, "M_NEW", "shopping", "online", "CA"),
        ("T70", "C2", "2026-01-12 03:11", 500.0, "M_NEW", "shopping", "online", "CA"),    # other customer
    ]
    return _tx(rows)


def test_features_shape_and_finite(toy):
    f = build_features(toy, CUSTOMERS)
    assert list(f.columns) == list(FEATURE_COLUMNS)
    assert len(f) == len(toy)
    assert np.isfinite(f.to_numpy()).all()


def test_amount_is_compared_with_the_customers_own_history(toy):
    f = build_features(toy, CUSTOMERS)
    assert f.loc["T05", "amount_vs_category"] == pytest.approx(0.0)
    assert f.loc["T50", "amount_vs_category"] == pytest.approx(np.log1p(250) - np.log1p(5))
    # First purchase of a customer has no history: neutral, not extreme.
    assert f.loc["T70", "amount_vs_customer"] == 0.0


def test_novelty_flags(toy):
    f = build_features(toy, CUSTOMERS)
    assert f.loc["T00", "merchant_is_new"] == 1 and f.loc["T01", "merchant_is_new"] == 0
    assert f.loc["T51", "country_is_new"] == 1 and f.loc["T51", "is_foreign"] == 1
    assert f.loc["T60", "merchant_is_new"] == 1 and f.loc["T61", "merchant_is_new"] == 0
    # Merchant history is per customer: C2 has never used M_NEW.
    assert f.loc["T70", "merchant_is_new"] == 1


def test_velocity_counts_only_the_same_customer_and_the_past(toy):
    f = build_features(toy, CUSTOMERS)
    assert f.loc["T60", "txns_last_1h"] == 0
    assert f.loc["T62", "txns_last_1h"] == 2
    assert f.loc["T62", "same_merchant_last_1h"] == 2
    assert f.loc["T70", "txns_last_1h"] == 0  # C1's burst is not C2's history
    assert f.loc["T62", "log_minutes_since_prev"] == pytest.approx(np.log1p(5))


def test_country_switch_speed(toy):
    f = build_features(toy, CUSTOMERS)
    assert f.loc["T51", "country_switch_speed"] == pytest.approx(1 / (1 + 2))
    assert f.loc["T50", "country_switch_speed"] == 0
    assert f.loc["T60", "country_switch_speed"] == 0  # online purchases never count


def test_features_are_causal(toy):
    """Adding later transactions must not change any earlier row's features."""
    before = build_features(toy, CUSTOMERS)
    later = _tx([("T99", "C1", "2026-02-01 12:00", 9999.0, "M_X", "travel", "in_store", "JP")])
    after = build_features(pd.concat([toy, later], ignore_index=True), CUSTOMERS)
    pd.testing.assert_frame_equal(after.loc[before.index], before)


def test_features_ignore_input_order(toy):
    shuffled = toy.sample(frac=1, random_state=3)
    pd.testing.assert_frame_equal(
        build_features(shuffled, CUSTOMERS).sort_index(), build_features(toy, CUSTOMERS).sort_index()
    )


def test_credits_are_not_scored(dataset):
    f = build_features(dataset.transactions, dataset.customers)
    debits = dataset.transactions["direction"] == "debit"
    assert set(f.index) == set(dataset.transactions.loc[debits, "transaction_id"])


def test_missing_columns_are_rejected(toy):
    with pytest.raises(ValueError, match="missing columns"):
        build_features(toy.drop(columns="merchant_id"), CUSTOMERS)


# --------------------------------------------------------------------------- #
# Split and metrics
# --------------------------------------------------------------------------- #

def test_time_split_boundaries():
    s = TimeSplit.from_range(pd.Timestamp("2026-01-01 00:24"), pd.Timestamp("2026-06-30 23:51"))
    assert (s.train_start, s.validation_start, s.test_start) == (
        pd.Timestamp("2026-01-15"), pd.Timestamp("2026-04-01"), pd.Timestamp("2026-05-01"))
    parts = s.assign(pd.Series(pd.to_datetime(["2026-01-03", "2026-02-01", "2026-04-15", "2026-06-01"])))
    assert parts.tolist() == ["warmup", "train", "validation", "test"]


def test_time_split_rejects_tiny_ranges():
    with pytest.raises(ValueError):
        TimeSplit.from_range(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-01-03"))


def test_classification_metrics_by_hand():
    y = np.array([1, 1, 0, 0, 0, 1])
    s = np.array([0.9, 0.8, 0.7, 0.2, 0.1, 0.3])
    m = classification_metrics(y, s, threshold=0.5)
    assert (m["true_positives"], m["false_positives"], m["false_negatives"]) == (2, 1, 1)
    assert m["precision"] == pytest.approx(2 / 3) and m["recall"] == pytest.approx(2 / 3)
    assert 0 < m["pr_auc"] <= 1


def test_best_f1_threshold_separates_perfectly_ranked_data():
    y = np.array([0, 0, 0, 1, 1])
    s = np.array([0.1, 0.2, 0.3, 0.8, 0.9])
    assert best_f1_threshold(y, s) == pytest.approx(0.8)


def test_recall_by_type_and_event_recall():
    kinds = pd.Series(["a", "a", None, "b"], index=list("wxyz"))
    events = pd.Series(["E1", "E1", None, "E2"], index=list("wxyz"))
    flagged = pd.Series([True, False, True, False], index=list("wxyz"))
    assert recall_by_type(kinds, flagged) == {
        "a": {"count": 2, "detected": 1, "recall": 0.5},
        "b": {"count": 1, "detected": 0, "recall": 0.0},
    }
    assert event_recall(events, flagged) == {"events": 2, "detected": 1, "recall": 0.5}


def test_baseline_rules(toy):
    hits = baseline.rule_hits(build_features(toy, CUSTOMERS))
    assert hits.loc["T50", "large_for_customer"]
    assert hits.loc["T51", "new_country"]
    assert not hits.loc["T05"].any()


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #

def test_model_scores_outliers_higher_and_round_trips(tmp_path):
    rng = np.random.default_rng(0)
    normal = pd.DataFrame(rng.normal(0, 1, (500, len(FEATURE_COLUMNS))), columns=list(FEATURE_COLUMNS))
    model = AnomalyModel.fit(normal, n_estimators=50)
    outlier = normal.iloc[[0]].copy() + 8
    assert model.score(outlier)[0] > np.percentile(model.score(normal), 99)
    assert model.percentile(model.score(outlier))[0] == 100.0

    loaded = AnomalyModel.load(model.save(tmp_path / "m.joblib"))
    np.testing.assert_allclose(loaded.score(normal), model.score(normal))


def test_model_rejects_bad_input():
    bad = pd.DataFrame(np.ones((5, len(FEATURE_COLUMNS))), columns=list(FEATURE_COLUMNS))
    bad.iloc[0, 0] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        AnomalyModel.fit(bad)
    with pytest.raises(ValueError, match="empty"):
        AnomalyModel.fit(bad.iloc[:0])


# --------------------------------------------------------------------------- #
# Training pipeline, storage and API
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def result(dataset):
    return train_and_evaluate(dataset.transactions, dataset.customers, dataset.labels, FAST)


def test_training_uses_a_chronological_split(result, dataset):
    ts = dataset.transactions.set_index("transaction_id")["timestamp"]
    ts = ts.loc[result.scores.index]
    part = result.scores["split"]
    assert ts[part == "train"].max() < ts[part == "validation"].min()
    assert ts[part == "validation"].max() < ts[part == "test"].min()


def test_model_is_much_better_than_chance(result):
    test = result.metrics["test"]["isolation_forest"]
    chance = test["positives"] / test["n"]
    assert test["pr_auc"] > 5 * chance
    assert set(result.metrics["test"]) == {"isolation_forest", "rules_baseline", "context_free_forest"}


def test_flags_follow_the_threshold(result):
    s = result.scores
    assert (s["is_flagged"] == (s["score"] >= result.model.threshold)).all()
    assert s["percentile"].between(0, 100).all()


def test_fitting_never_sees_labels(dataset):
    """Same data with the labels removed gives exactly the same forest scores."""
    cfg = FAST
    with_labels = train_and_evaluate(dataset.transactions, dataset.customers, dataset.labels, cfg)
    feats = build_features(dataset.transactions, dataset.customers)
    train = feats[with_labels.scores["split"] == "train"]
    refit = AnomalyModel.fit(train, n_estimators=cfg.n_estimators, random_state=cfg.random_state,
                             max_samples=256, max_features=1.0)
    np.testing.assert_allclose(refit.score(feats), with_labels.scores["score"])


@pytest.fixture(scope="module")
def scored_client(dataset):
    engine = memory_engine()
    load_to_db(dataset, engine)
    tx, customers, labels = load_frames(engine)
    first = train_and_evaluate(tx, customers, labels, FAST)
    first.run_id = "run-a"
    save_run(first, engine)
    second = train_and_evaluate(tx, customers, labels, FAST)
    second.run_id = "run-b"
    save_run(second, engine)
    with make_client(engine) as c:
        yield c


def test_unscored_database_reports_no_model(client, dataset):
    assert client.get("/api/model").status_code == 404
    tid = dataset.transactions["transaction_id"].iloc[0]
    assert client.get(f"/api/transactions/{tid}").json()["anomaly_score"] is None
    detail = client.get(f"/api/transactions/{tid}/anomaly").json()
    assert detail["scored"] is False and "trained" in detail["reason"]


def test_model_endpoint_shows_only_the_latest_run(scored_client, dataset):
    body = scored_client.get("/api/model").json()
    assert body["run_id"] == "run-b"
    assert body["scored_count"] == int((dataset.transactions["direction"] == "debit").sum())
    assert 0 < body["flagged_count"] < body["scored_count"]
    assert body["metrics"]["test"]["isolation_forest"]["pr_auc"] > 0


def test_list_flagged_and_sort_by_score(scored_client):
    body = scored_client.get("/api/transactions", params={"flagged": "true", "limit": 500}).json()
    assert body["total"] > 0 and all(i["flagged"] is True for i in body["items"])

    body = scored_client.get("/api/transactions", params={"sort": "anomaly_score", "limit": 200}).json()
    scores = [i["anomaly_score"] for i in body["items"]]
    assert None not in scores and scores == sorted(scores, reverse=True)

    # Credits have no score and sort last in both directions.
    asc = scored_client.get(
        "/api/transactions", params={"sort": "anomaly_score", "order": "asc", "direction": "credit"}
    ).json()
    assert all(i["anomaly_score"] is None for i in asc["items"])


def test_anomaly_detail(scored_client, dataset):
    tx = dataset.transactions
    debit = tx.loc[tx["direction"] == "debit", "transaction_id"].iloc[100]
    d = scored_client.get(f"/api/transactions/{debit}/anomaly").json()
    assert d["scored"] is True and d["run_id"] == "run-b"
    assert [f["name"] for f in d["features"]] == list(FEATURE_COLUMNS)
    assert all(f["description"] for f in d["features"])

    credit = tx.loc[tx["direction"] == "credit", "transaction_id"].iloc[0]
    d = scored_client.get(f"/api/transactions/{credit}/anomaly").json()
    assert d["scored"] is False and "Credits" in d["reason"]
    assert scored_client.get("/api/transactions/T999999999/anomaly").status_code == 404


def test_scores_never_reveal_labels(scored_client, dataset):
    labelled = dataset.labels["transaction_id"].iloc[0]
    text = scored_client.get(f"/api/transactions/{labelled}/anomaly").text.lower()
    assert "anomaly_type" not in text and "anomaly_event_id" not in text
    assert not any(kind in text for kind in dataset.labels["anomaly_type"].unique())


def test_report_renders(result):
    from app.ml.report import render_report

    text = render_report(result)
    assert "## Test results" in text and "Rule-based baseline" in text
    assert result.run_id in text
