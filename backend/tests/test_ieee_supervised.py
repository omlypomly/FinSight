"""Tests for the supervised IEEE-CIS model. Uses fake IEEE-shaped data only."""

from __future__ import annotations

import zipfile

import numpy as np
import pandas as pd
import pytest

from app.ml import ieee_cis, ieee_supervised as sup
from app.ml.evaluate import precision_target_threshold
from app.ml.train import TrainingConfig

from .test_ieee_cis import fake_ieee

FAST = sup.SupervisedConfig(
    max_iter=60, eval_every=20, min_samples_leaf=5, seeds=2,
    forest=TrainingConfig(n_estimators=30, seed_checks=0, grid={"max_samples": [256], "max_features": [1.0]}),
)


def with_vesta_columns(raw: pd.DataFrame, seed: int = 0) -> pd.DataFrame:
    """Add C/D/M/V columns. C1 and V3 carry fraud signal; V2 copies V1."""
    rng = np.random.default_rng(seed)
    n = len(raw)
    fraud = raw["isFraud"].to_numpy() == 1
    out = raw.copy()
    out["C1"] = np.where(fraud, rng.integers(5, 20, n), rng.integers(0, 3, n)).astype("float32")
    out["C13"] = rng.integers(0, 50, n).astype("float32")
    out["D4"] = rng.integers(0, 300, n).astype("float32")
    out["D15"] = np.where(rng.random(n) < 0.2, np.nan, rng.integers(0, 300, n)).astype("float32")
    out["M4"] = rng.choice(["M0", "M1", "M2", None], n)
    out["M6"] = rng.choice(["T", "F", None], n)
    out["card4"] = rng.choice(["visa", "mastercard"], n)
    out["V1"] = rng.normal(size=n).astype("float32")
    out["V2"] = (out["V1"] * 2 + 1).astype("float32")
    out["V3"] = (fraud + rng.normal(scale=0.3, size=n)).astype("float32")
    return out


@pytest.fixture(scope="module")
def raw() -> pd.DataFrame:
    return with_vesta_columns(fake_ieee(n_cards=90, days=80))


@pytest.fixture(scope="module")
def result(raw):
    return sup.run(raw, FAST)


# --------------------------------------------------------------------------- #
# Building blocks
# --------------------------------------------------------------------------- #

def test_precision_target_threshold():
    y = np.array([0, 0, 1, 0, 1, 1, 1])
    s = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7])
    # >= 0.4 gives 3 of 4 = 75%; >= 0.3 gives 4 of 5 = 80%; >= 0.5 gives 100%.
    assert precision_target_threshold(y, s, 0.75) == pytest.approx(0.3)
    assert precision_target_threshold(y, s, 0.9) == pytest.approx(0.5)
    with pytest.raises(ValueError):
        precision_target_threshold(y, s, 1.5)


def test_precision_target_falls_back_to_most_precise_cutoff():
    y = np.array([1, 0, 0, 1])
    s = np.array([0.9, 0.8, 0.7, 0.1])  # nothing reaches 100% except the top row alone
    assert precision_target_threshold(y, s, 0.99) == pytest.approx(0.9)


def test_select_v_columns_drops_near_copies():
    rng = np.random.default_rng(1)
    a = rng.normal(size=500)
    df = pd.DataFrame({"V1": a, "V2": a * 3 - 1, "V3": rng.normal(size=500),
                       "V4": np.where(np.arange(500) < 100, np.nan, rng.normal(size=500))})
    assert sup.select_v_columns(df) == ["V1", "V3", "V4"]
    assert sup.select_v_columns(pd.DataFrame({"C1": [1.0]})) == []


def test_account_features_use_only_the_past():
    raw = pd.DataFrame({
        "TransactionDT": [300, 100, 200, 400],  # deliberately not in time order
        "TransactionAmt": [30.0, 10.0, 20.0, 1000.0],
        "C1": [3.0, 1.0, np.nan, 5.0],
    })
    acc = pd.Series(["a", "a", "a", "b"])
    f = sup.account_features(raw, acc)
    assert f.index.tolist() == raw.index.tolist()
    # Row 1 is the account's first purchase: no history.
    assert f.loc[1, "acct_prior_txns"] == 0 and np.isnan(f.loc[1, "acct_mean_C1"])
    # Row 0 (t=300) sees rows 1 and 2; C1 is missing on row 2, so its mean is 1.
    assert f.loc[0, "acct_prior_txns"] == 2
    assert f.loc[0, "acct_mean_C1"] == pytest.approx(1.0)
    assert f.loc[0, "acct_mean_log_amount"] == pytest.approx(np.mean(np.log1p([10, 20])))
    # Changing a later row must not change earlier features.
    later = raw.copy()
    later.loc[0, "TransactionAmt"] = 99_999.0
    g = sup.account_features(later, acc)
    pd.testing.assert_frame_equal(f.loc[[1, 2]], g.loc[[1, 2]])
    # Another account is unaffected by a.
    assert f.loc[3, "acct_prior_txns"] == 0


def test_top_k_metrics():
    y = np.array([1, 0, 1, 0])
    m = sup.top_k_metrics(y, np.array([0.9, 0.8, 0.7, 0.1]), 2)
    assert m == {"alerts": 2, "caught": 1, "precision": 0.5, "recall": 0.5}
    assert sup.top_k_metrics(y, np.zeros(4), 0)["precision"] == 0.0


def test_unseen_category_becomes_missing(raw):
    train = np.zeros(len(raw), dtype=bool)
    train[: len(raw) // 2] = True
    changed = raw.copy()
    changed.loc[~train, "P_emaildomain"] = "brand-new.example"
    spec = sup.fit_feature_spec(changed, train, FAST)
    assert "brand-new.example" not in spec.categories["P_emaildomain"]
    accounts = ieee_cis.customer_ids(changed, sup.ACCOUNT_KEY)
    fs = pd.DataFrame({"iforest_score": np.zeros(len(raw))})
    X, groups = sup.build_matrix(changed, accounts, fs, spec)
    assert X.loc[~train, "P_emaildomain"].isna().all()
    assert set(groups) == set(sup.FEATURE_GROUPS)
    assert "isFraud" not in X.columns


def test_loader_reads_all_columns_as_float32(tmp_path, raw):
    path = tmp_path / ieee_cis.TRANSACTION_FILE
    raw.to_csv(path, index=False)
    df = ieee_cis.load_transactions(path, columns=None)
    assert set(raw.columns) == set(df.columns)
    assert df["V1"].dtype == np.float32 and df["C1"].dtype == np.float32
    assert list(ieee_cis.load_transactions(path).columns) == list(ieee_cis.USE_COLUMNS)


# --------------------------------------------------------------------------- #
# Pipeline
# --------------------------------------------------------------------------- #

def test_run_reports_every_comparison(result):
    t = result.metrics["test"]
    assert set(t) == {"supervised", "isolation_forest", "rules_baseline", "blocklist", "random"}
    k = t["supervised"]["same_volume"]["alerts"]
    assert all(t[m]["same_volume"]["alerts"] == k for m in t)
    assert set(result.metrics["ablations"]) == set(sup.FEATURE_GROUPS)
    assert set(result.metrics["subsets"]) == {"seen", "new"}
    s = result.metrics["subsets"]
    assert s["seen"]["n"] + s["new"]["n"] == result.metrics["split_sizes"]["test"]["n"]
    assert result.metrics["seed_stability"]["runs"] == 2


def test_supervised_model_learns_the_planted_signal(result):
    # C1 and V3 separate fake fraud cleanly, so a working model ranks it far
    # above the base rate and above random.
    t = result.metrics["test"]
    assert t["supervised"]["pr_auc"] > 0.8
    assert t["supervised"]["pr_auc"] > t["random"]["pr_auc"]


def test_split_and_inputs_avoid_leakage(raw, result):
    # Chronological: every training row comes before every validation and test row.
    t = raw.reset_index(drop=True)["TransactionDT"].to_numpy()
    assert t[result.split == "train"].max() < t[result.split == "validation"].min()
    assert t[result.split == "validation"].max() < t[result.split == "test"].min()
    assert "V2" not in result.spec.v_columns and {"V1", "V3"} <= set(result.spec.v_columns)
    cols = result.model.columns
    assert "fs_iforest_score" in cols
    assert not any("isFraud" in c or "label" in c for c in cols)


def test_report_and_cli(raw, result, tmp_path, capsys):
    text = sup.render_report(raw, result, FAST)
    assert text.startswith("# IEEE-CIS: supervised model")
    for phrase in ("Blocklist", "New account", "Without", "Isolation Forest"):
        assert phrase in text
    zpath = tmp_path / "ieee-fraud-detection.zip"
    csv = tmp_path / ieee_cis.TRANSACTION_FILE
    raw.to_csv(csv, index=False)
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.write(csv, ieee_cis.TRANSACTION_FILE)
    report = tmp_path / "out.md"
    assert sup.main(["--data", str(zpath), "--rounds", "30", "--no-ablations", "--report", str(report)]) == 0
    assert report.exists() and "supervised" in capsys.readouterr().out
    assert sup.main(["--data", str(tmp_path / "missing")]) == 1


def test_run_rejects_data_without_core_columns(raw):
    with pytest.raises(ValueError, match="missing"):
        sup.run(raw.drop(columns=["D1"]), FAST)
