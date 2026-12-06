"""Tests for the synthetic data generator: structure, validity and realism."""

from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from app.synthetic import GeneratorConfig, generate_dataset
from app.synthetic.anomalies import ANOMALY_TYPES
from app.synthetic.generator import TRANSACTION_COLUMNS

from .conftest import SMALL


# --- configuration validation ---------------------------------------------- #

@pytest.mark.parametrize(
    "kwargs",
    [
        {"n_customers": 0},
        {"anomaly_rate": 0.5},
        {"anomaly_rate": -0.1},
        {"start_date": date(2026, 2, 1), "end_date": date(2026, 1, 1)},
        {"start_date": date(2020, 1, 1), "end_date": date(2026, 1, 1)},
    ],
)
def test_invalid_config_rejected(kwargs):
    with pytest.raises(ValidationError):
        GeneratorConfig(**kwargs)


# --- structure ------------------------------------------------------------- #

def test_reproducible_with_same_seed(dataset):
    again = generate_dataset(SMALL)
    pd.testing.assert_frame_equal(dataset.transactions, again.transactions)
    pd.testing.assert_frame_equal(dataset.labels, again.labels)


def test_different_seed_gives_different_data(dataset):
    other = generate_dataset(SMALL.model_copy(update={"seed": 8}))
    assert not dataset.transactions["amount"].equals(other.transactions["amount"])


def test_transaction_schema(dataset):
    tx = dataset.transactions
    assert list(tx.columns) == TRANSACTION_COLUMNS
    assert tx.notna().all().all()
    assert tx["transaction_id"].is_unique
    assert tx["timestamp"].is_monotonic_increasing
    assert (tx["amount"] > 0).all()
    assert (tx["amount"].round(2) == tx["amount"]).all()
    assert set(tx["direction"]) == {"debit", "credit"}
    assert set(tx["currency"]) == {"CAD"}
    assert set(tx["channel"]) <= {"in_store", "online", "pre_authorized", "transfer"}


def test_timestamps_within_configured_window(dataset):
    ts = dataset.transactions["timestamp"]
    assert ts.min() >= pd.Timestamp(SMALL.start_date)
    assert ts.max() < pd.Timestamp(SMALL.end_date) + pd.Timedelta(days=1)


def test_referential_integrity(dataset):
    tx = dataset.transactions
    assert set(tx["customer_id"]) <= set(dataset.customers["customer_id"])
    assert set(tx["merchant_id"]) <= set(dataset.merchants["merchant_id"])
    assert set(dataset.labels["transaction_id"]) <= set(tx["transaction_id"])


def test_labels_are_kept_out_of_features(dataset):
    """The detector must never be able to read the answer from the features."""
    assert "anomaly_type" not in dataset.transactions.columns
    assert "is_anomaly" not in dataset.transactions.columns


# --- realism of normal behaviour ------------------------------------------- #

def _normal(dataset):
    bad = set(dataset.labels["transaction_id"])
    return dataset.transactions[~dataset.transactions["transaction_id"].isin(bad)]


def test_every_customer_gets_paid_and_pays_housing(dataset):
    tx = _normal(dataset)
    for cat in ("income", "housing"):
        assert set(tx.loc[tx["category"] == cat, "customer_id"]) == set(dataset.customers["customer_id"])
    rent = tx[tx["category"] == "housing"]
    assert (rent["timestamp"].dt.day == 1).all()
    # one fixed rent amount per customer
    assert (rent.groupby("customer_id")["amount"].nunique() == 1).all()
    assert (tx.loc[tx["category"] == "income", "direction"] == "credit").all()


def test_subscriptions_have_fixed_prices(dataset):
    subs = _normal(dataset)
    subs = subs[subs["category"] == "subscriptions"]
    assert (subs.groupby(["customer_id", "merchant_id"])["amount"].nunique() == 1).all()


def test_amounts_are_right_skewed(dataset):
    disc = _normal(dataset)
    disc = disc[disc["category"].isin(["groceries", "dining", "shopping"])]
    # log-normal data: mean noticeably above median
    assert disc["amount"].mean() > disc["amount"].median() * 1.1


def test_daily_rhythm(dataset):
    tx = _normal(dataset)
    coffee_hours = tx.loc[tx["category"] == "coffee", "timestamp"].dt.hour
    assert coffee_hours.between(6, 11).mean() > 0.7
    night = tx.loc[tx["channel"] == "in_store", "timestamp"].dt.hour.between(1, 4)
    assert night.mean() < 0.02


def test_customers_are_habitual(dataset):
    """Most in-store spending happens at a handful of favourite merchants."""
    tx = _normal(dataset)
    tx = tx[(tx["channel"] == "in_store") & (tx["category"] == "groceries")]
    top_share = tx.groupby("customer_id")["merchant_id"].agg(
        lambda s: s.value_counts(normalize=True).iloc[:3].sum()
    )
    assert top_share.median() > 0.8


def test_legitimate_foreign_spend_exists(dataset):
    """Travel creates normal foreign transactions, so 'foreign' alone is not fraud."""
    tx = _normal(dataset)
    assert (tx["country"] != "CA").any()


# --- injected anomalies ---------------------------------------------------- #

def test_anomaly_rate_close_to_target(dataset):
    rate = len(dataset.labels) / len(dataset.transactions)
    assert SMALL.anomaly_rate * 0.9 <= rate <= SMALL.anomaly_rate * 1.5


def test_anomaly_types_valid(dataset):
    assert set(dataset.labels["anomaly_type"]) <= set(ANOMALY_TYPES)
    assert dataset.labels["anomaly_event_id"].notna().all()


def test_zero_rate_means_no_anomalies():
    ds = generate_dataset(SMALL.model_copy(update={"anomaly_rate": 0.0}))
    assert ds.labels.empty


@pytest.fixture(scope="module")
def big_labelled():
    """Larger rate so every anomaly type shows up."""
    ds = generate_dataset(SMALL.model_copy(update={"anomaly_rate": 0.08, "seed": 11}))
    return ds.transactions.merge(ds.labels, on="transaction_id"), ds


def test_all_anomaly_types_present(big_labelled):
    labelled, _ = big_labelled
    assert set(labelled["anomaly_type"]) == set(ANOMALY_TYPES)


def test_card_testing_pattern(big_labelled):
    labelled, _ = big_labelled
    ev = labelled[labelled["anomaly_type"] == "card_testing"]
    for _, g in ev.groupby("anomaly_event_id"):
        small = g[g["amount"] < 5]
        assert len(small) >= 4
        assert (small["channel"] == "online").all()
        assert g["timestamp"].max() - g["timestamp"].min() < pd.Timedelta(hours=4)


def test_impossible_travel_pattern(big_labelled):
    labelled, ds = big_labelled
    ev = labelled[labelled["anomaly_type"] == "impossible_travel"]
    assert (ev["country"] != "CA").all()
    assert (ev["channel"] == "in_store").all()
    tx = ds.transactions
    for _, row in ev.iterrows():
        same = tx[(tx["customer_id"] == row["customer_id"]) & (tx["country"] == "CA")
                  & (tx["channel"] == "in_store")]
        gap = (same["timestamp"] - row["timestamp"]).abs().min()
        assert gap <= pd.Timedelta(hours=3)


def test_unusual_hour_pattern(big_labelled):
    labelled, _ = big_labelled
    ev = labelled[labelled["anomaly_type"] == "unusual_hour"]
    assert ev["timestamp"].dt.hour.between(1, 4).all()


def test_account_takeover_pattern(big_labelled):
    labelled, _ = big_labelled
    ev = labelled[labelled["anomaly_type"] == "account_takeover"]
    assert (ev["category"] == "money_services").all()
    assert np.allclose(ev["amount"] % 50, 0)


def test_amount_spike_is_far_above_customer_norm(big_labelled):
    labelled, ds = big_labelled
    bad = set(ds.labels["transaction_id"])
    normal = ds.transactions[~ds.transactions["transaction_id"].isin(bad)]
    med = normal.groupby(["customer_id", "category"])["amount"].median()
    ev = labelled[labelled["anomaly_type"] == "amount_spike"]
    for _, row in ev.iterrows():
        key = (row["customer_id"], row["category"])
        if key in med.index:
            assert row["amount"] > 10 * med[key]


def test_spending_fits_income(dataset):
    """Budget calibration keeps each customer's debits in a plausible band of their income."""
    tx = _normal(dataset)
    by_dir = tx.groupby(["customer_id", "direction"])["amount"].sum().unstack()
    ratio = by_dir["debit"] / by_dir["credit"]
    assert ratio.median() == pytest.approx(1.0, abs=0.2)
    assert (ratio < 2.0).all()


def test_typical_amounts_stay_realistic(dataset):
    med = _normal(dataset).groupby("category")["amount"].median()
    assert 3 <= med["coffee"] <= 10
    assert 40 <= med["groceries"] <= 140
