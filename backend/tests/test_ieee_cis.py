"""Tests for the IEEE-CIS external-validation loader, mapping and pipeline.

The real dataset is never needed: these tests write a small file with the
same columns as Kaggle's train_transaction.csv.
"""

from __future__ import annotations

import zipfile

import numpy as np
import pandas as pd
import pytest

from app.ml import ieee_cis
from app.ml.train import TrainingConfig

FAST = TrainingConfig(n_estimators=40, seed_checks=1, grid={"max_samples": [256], "max_features": [1.0]})


def fake_ieee(n_cards: int = 60, days: int = 70, seed: int = 3) -> pd.DataFrame:
    """IEEE-shaped rows: regular small purchases, plus fraud bursts that are
    larger, at night, and from a new email domain."""
    rng = np.random.default_rng(seed)
    rows = []
    tid = 2_987_000
    for card in range(n_cards):
        card1, addr1 = 1000 + card, float(100 + card % 7)
        first_use = int(rng.integers(0, 10))
        times = np.sort(rng.uniform(86400, days * 86400, rng.integers(8, 20)))
        for t in times:
            hour = 10 + rng.integers(0, 8)
            dt = int(t // 86400 * 86400 + hour * 3600 + rng.integers(0, 3600))
            rows.append((tid, 0, dt, round(float(rng.uniform(10, 60)), 2), "W", card1, addr1, 87.0,
                         dt // 86400 - first_use, "gmail.com"))
            tid += 1
        if card % 6 == 0:  # fraud burst somewhere in the period
            start = int(rng.uniform(5, days - 2)) * 86400 + 3 * 3600
            for k in range(3):
                dt = start + k * 300
                rows.append((tid, 1, dt, 400.0 + 50 * k, "C", card1, addr1, 60.0,
                             dt // 86400 - first_use, "anonymous.com"))
                tid += 1
    df = pd.DataFrame(rows, columns=list(ieee_cis.USE_COLUMNS))
    df.loc[df.index % 17 == 0, "addr1"] = np.nan  # missing billing region, as in the real data
    df["addr2"] = df["addr2"].where(df["addr1"].notna())
    df["P_emaildomain"] = df["P_emaildomain"].where(df.index % 11 != 0)
    return df.sort_values("TransactionDT").reset_index(drop=True)


@pytest.fixture(scope="module")
def raw() -> pd.DataFrame:
    return fake_ieee()


@pytest.fixture()
def on_disk(tmp_path, raw):
    """The fake data saved three ways: folder, CSV and Kaggle-style zip."""
    folder = tmp_path / "ieee"
    folder.mkdir()
    csv = folder / ieee_cis.TRANSACTION_FILE
    raw.assign(V1=1.0).to_csv(csv, index=False)  # extra columns must be ignored
    zpath = tmp_path / "ieee-fraud-detection.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.write(csv, ieee_cis.TRANSACTION_FILE)
        zf.writestr("sample_submission.csv", "TransactionID,isFraud\n")
    return folder, csv, zpath


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #

def test_loads_from_folder_csv_or_zip(on_disk, raw):
    frames = [ieee_cis.load_transactions(p) for p in on_disk]
    for df in frames:
        assert list(df.columns) == list(ieee_cis.USE_COLUMNS)
        assert len(df) == len(raw)
        pd.testing.assert_frame_equal(df, frames[0])


def test_nrows_limits_the_read(on_disk):
    assert len(ieee_cis.load_transactions(on_disk[2], nrows=25)) == 25


def test_missing_data_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="Kaggle"):
        ieee_cis.load_transactions(tmp_path / "nope")
    zpath = tmp_path / "other.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("test_transaction.csv", "a\n1\n")
    with pytest.raises(FileNotFoundError, match="train_transaction"):
        ieee_cis.load_transactions(zpath)


def test_wrong_file_is_rejected(tmp_path):
    path = tmp_path / ieee_cis.TRANSACTION_FILE
    pd.DataFrame({"TransactionID": [1], "isFraud": [0]}).to_csv(path, index=False)
    with pytest.raises(ValueError, match="missing"):
        ieee_cis.load_transactions(path)


def test_validate(raw):
    with pytest.raises(ValueError, match="isFraud"):
        ieee_cis.validate(raw.assign(isFraud=2))
    with pytest.raises(ValueError, match="duplicate"):
        ieee_cis.validate(pd.concat([raw, raw.head(1)]))
    bad = raw.copy()
    bad.loc[0, "TransactionAmt"] = 0
    bad.loc[1, "TransactionAmt"] = np.nan
    assert len(ieee_cis.validate(bad)) == len(raw) - 2


# --------------------------------------------------------------------------- #
# Mapping
# --------------------------------------------------------------------------- #

def test_customer_ids():
    raw = pd.DataFrame({"card1": [13926, 13926, 13926], "addr1": [315.0, np.nan, 315.0],
                        "TransactionDT": [86400 * 10, 86400 * 10, 86400 * 12], "D1": [3.0, 3.0, 0.0]})
    assert ieee_cis.customer_ids(raw).tolist() == ["C13926_315", "C13926_NA", "C13926_315"]
    assert ieee_cis.customer_ids(raw, "card_addr_firstuse").tolist() == [
        "C13926_315_7", "C13926_NA_7", "C13926_315_12"]
    with pytest.raises(ValueError, match="customer key"):
        ieee_cis.customer_ids(raw, "email")


def test_to_frames(raw):
    tx, customers, labels = ieee_cis.to_frames(raw)
    assert len(tx) == len(labels) == len(raw)
    assert (tx["timestamp"] == ieee_cis.START + pd.to_timedelta(raw["TransactionDT"], unit="s")).all()
    assert set(tx["channel"]) == {"online"} and set(tx["direction"]) == {"debit"}
    assert set(customers["customer_id"]) == set(tx["customer_id"])
    assert tx["country"].isna().sum() == 0 and tx["merchant_id"].isna().sum() == 0
    fraud = raw["isFraud"] == 1
    assert labels["anomaly_type"].notna().tolist() == fraud.tolist()
    assert set(labels.loc[fraud, "anomaly_type"]) == {"product_C"}
    assert (labels.loc[fraud, "anomaly_event_id"] == tx.loc[fraud, "customer_id"]).all()
    # Labels must never reach the scored frame.
    assert not {"isFraud", "anomaly_type"} & set(tx.columns)


# --------------------------------------------------------------------------- #
# Pipeline and report
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def runs(raw):
    return ieee_cis.run(raw, config=FAST)


def test_run_covers_both_proxies_with_ieee_features(runs):
    assert [r.key for r in runs] == list(ieee_cis.CUSTOMER_KEYS)
    for r in runs:
        assert r.result.model.feature_columns == ieee_cis.IEEE_FEATURES
        assert "is_online" not in r.result.model.feature_columns
        test = r.result.metrics["test"]
        assert set(test) == {"isolation_forest", "context_free_forest", "rules_baseline"}
        assert test["isolation_forest"]["positives"] > 0
        assert 0 <= r.supervised["test"]["pr_auc"] <= 1
    # The finer proxy splits cards into more pseudo-customers.
    assert runs[1].customers >= runs[0].customers


def test_forest_finds_the_obvious_fake_fraud(runs):
    # The fake fraud is blatant (big, night-time, new email, foreign), so a
    # working pipeline must rank it far above the ~5% base rate.
    t = runs[0].result.metrics["test"]["isolation_forest"]
    assert t["pr_auc"] > 0.5


def test_report_renders(raw, runs, tmp_path):
    path = ieee_cis.write_report(raw, runs, tmp_path / "r.md")
    text = path.read_text()
    assert text.startswith("# External validation: IEEE-CIS")
    for key in ieee_cis.CUSTOMER_KEYS.values():
        assert key in text
    assert "Reference: supervised" in text and "Rule-based baseline" in text


def test_cli(on_disk, tmp_path, capsys):
    report = tmp_path / "out.md"
    assert ieee_cis.main(["--data", str(on_disk[2]), "--trees", "20", "--key", "card_addr",
                          "--report", str(report)]) == 0
    assert report.exists()
    assert "isolation_forest" in capsys.readouterr().out
    assert ieee_cis.main(["--data", str(tmp_path / "missing")]) == 1
