"""External validation on the IEEE-CIS Fraud Detection dataset (Kaggle / Vesta).

Why this exists
---------------
FinSight's main evaluation uses synthetic data with anomalies we injected
ourselves, so a high score there partly measures how well the features match
our own generator. This module runs the *same* feature pipeline, model, split
and rule baseline on ~590k real e-commerce transactions with real chargeback
labels (``isFraud``), which is a much harder and more honest test.

The data is **not** part of this repository. Kaggle's competition rules forbid
redistributing it, so you download it yourself and point the loader at it:

    python -m app.ml.ieee_cis --data ~/Downloads/ieee-fraud-detection.zip \\
        --report ../docs/ieee-cis-validation.md

``--data`` may be the competition zip, a folder that contains
``train_transaction.csv``, or that CSV itself. Only ``train_transaction.csv``
is read: it is the only file with labels. The identity table covers ~24% of
rows and is not needed for these features.

How IEEE-CIS maps onto FinSight's schema
----------------------------------------
IEEE-CIS is anonymised and has no customer id, merchant or country, so each
FinSight column gets the closest available proxy (see ``to_frames``):

=============  ==========================================================
FinSight       IEEE-CIS proxy
=============  ==========================================================
customer_id    ``card1`` + ``addr1`` (card + billing region). Optionally
               also the card's first-use day (``TransactionDT`` day - ``D1``).
timestamp      ``TransactionDT`` (seconds from an undisclosed start), placed
               on an assumed calendar starting 2017-12-01.
amount         ``TransactionAmt``
category       ``ProductCD`` (five anonymous product codes)
merchant_id    ``P_emaildomain`` (purchaser email domain). "New merchant"
               therefore means "first time this card used this email domain".
country        ``addr2`` (billing country code)
channel        always online: every IEEE-CIS row is card-not-present.
=============  ==========================================================
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from .evaluate import best_f1_threshold, classification_metrics
from .features import FEATURE_COLUMNS
from .train import TrainingConfig, TrainingResult, train_and_evaluate

TRANSACTION_FILE = "train_transaction.csv"
USE_COLUMNS = (
    "TransactionID", "isFraud", "TransactionDT", "TransactionAmt", "ProductCD",
    "card1", "addr1", "addr2", "D1", "P_emaildomain",
)
# Calendar anchor for TransactionDT. Vesta never published it; 2017-12-01 is the
# community's best guess. Only gaps between rows matter to the features, apart
# from hour-of-day, whose offset is therefore unknown (see the caveats).
START = pd.Timestamp("2017-12-01")
# The overwhelmingly common billing country code, used as every card's "home".
HOME_COUNTRY = "87"

# All rows are online, so these two features would be constant: drop them.
IEEE_FEATURES = tuple(c for c in FEATURE_COLUMNS if c not in ("is_online", "country_switch_speed"))
IEEE_CONTEXT_FREE = ("log_amount", "is_foreign", "is_round_amount")

CUSTOMER_KEYS = {
    "card_addr": "card1 + addr1",
    "card_addr_firstuse": "card1 + addr1 + first-use day (TransactionDT day - D1)",
}


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #

def _open_csv(path: Path):
    """Return something ``pd.read_csv`` can read for train_transaction.csv."""
    if path.is_dir():
        path = path / TRANSACTION_FILE
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; download the IEEE-CIS data from Kaggle first")
    if path.suffix == ".zip":
        zf = zipfile.ZipFile(path)
        names = [n for n in zf.namelist() if n.rsplit("/", 1)[-1] == TRANSACTION_FILE]
        if not names:
            raise FileNotFoundError(f"{path} has no {TRANSACTION_FILE}")
        return zf.open(names[0])
    return path


def _is_vesta_numeric(column: str) -> bool:
    """C1..C14, D1..D15 and V1..V339: Vesta's anonymised numeric signals."""
    return column[:1] in ("C", "D", "V") and column[1:].isdigit()


def load_transactions(path: str | Path, nrows: int | None = None,
                      columns: tuple[str, ...] | None = USE_COLUMNS) -> pd.DataFrame:
    """Read the labelled IEEE-CIS transactions.

    ``columns`` defaults to the few the Isolation Forest mapping needs. Pass
    ``None`` to read every column (the supervised model uses the anonymised
    C/D/M/V columns too); those numeric columns are read as float32, which
    halves memory for the 394-column file (about 1 GB instead of 2 GB).
    """
    src = _open_csv(Path(path).expanduser())
    try:
        header = pd.read_csv(src, nrows=0).columns
        missing = set(USE_COLUMNS) - set(header)
        if missing:
            raise ValueError(f"not an IEEE-CIS train_transaction file; missing {sorted(missing)}")
        if hasattr(src, "seek"):
            src.seek(0)
        wanted = list(header) if columns is None else list(columns)
        dtypes = {c: "float32" for c in wanted if _is_vesta_numeric(c)}
        df = pd.read_csv(src, usecols=wanted, nrows=nrows, dtype=dtypes)
    finally:
        if hasattr(src, "close"):
            src.close()
    return validate(df)


def validate(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        raise ValueError("no transactions")
    if not df["isFraud"].isin([0, 1]).all():
        raise ValueError("isFraud must be 0 or 1")
    if df["TransactionID"].duplicated().any():
        raise ValueError("duplicate TransactionID values")
    bad = df["TransactionAmt"].isna() | (df["TransactionAmt"] <= 0) | df["TransactionDT"].isna()
    if bad.any():
        # A handful of unusable rows is not worth failing a 590k-row run over.
        df = df.loc[~bad]
    return df.reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Mapping onto FinSight's frames
# --------------------------------------------------------------------------- #

def _code(s: pd.Series) -> pd.Series:
    """Numeric codes as clean strings ("315", not "315.0"); missing -> "NA"."""
    codes = s.astype("Int64")
    return codes.astype(object).where(codes.notna(), "NA").astype(str)


def customer_ids(raw: pd.DataFrame, key: str = "card_addr") -> pd.Series:
    if key not in CUSTOMER_KEYS:
        raise ValueError(f"unknown customer key {key!r}; choose from {sorted(CUSTOMER_KEYS)}")
    ids = "C" + _code(raw["card1"]) + "_" + _code(raw["addr1"])
    if key == "card_addr_firstuse":
        first_use = raw["TransactionDT"] // 86400 - raw["D1"]
        ids = ids + "_" + _code(first_use)
    return ids


def to_frames(raw: pd.DataFrame, key: str = "card_addr") -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return (transactions, customers, labels) in the shapes ``train_and_evaluate`` takes.

    Labels: every fraud row gets ``anomaly_type`` = its product code, so the
    report can show recall per product, and ``anomaly_event_id`` = its
    customer id, so "event recall" becomes "share of defrauded cards that
    raised at least one alert".
    """
    cust = customer_ids(raw, key)
    tx = pd.DataFrame(
        {
            "transaction_id": "IEEE" + raw["TransactionID"].astype(str),
            "customer_id": cust,
            "timestamp": START + pd.to_timedelta(raw["TransactionDT"], unit="s"),
            "amount": raw["TransactionAmt"].astype(float).round(2),
            "direction": "debit",
            "merchant_id": raw["P_emaildomain"].fillna("unknown"),
            "category": raw["ProductCD"].astype(str),
            "channel": "online",
            "country": _code(raw["addr2"]),
        }
    )
    customers = pd.DataFrame({"customer_id": cust.unique(), "home_country": HOME_COUNTRY})
    fraud = raw["isFraud"].to_numpy() == 1
    labels = pd.DataFrame(
        {
            "transaction_id": tx["transaction_id"],
            "anomaly_type": np.where(fraud, "product_" + tx["category"], None),
            "anomaly_event_id": np.where(fraud, cust, None),
        }
    )
    return tx, customers, labels


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #

@dataclass
class KeyRun:
    key: str
    customers: int
    median_txns_per_customer: float
    share_single_txn_customers: float
    result: TrainingResult
    supervised: dict  # {"validation": metrics, "test": metrics}


def supervised_reference(result: TrainingResult, labels: pd.DataFrame,
                         columns: tuple[str, ...], random_state: int = 0) -> dict:
    """A gradient-boosted classifier trained *with* labels on the same features.

    It is not part of FinSight's detector. It answers a different question:
    how much fraud signal do these behavioural features contain at all? The
    gap between it and the unsupervised forest is the price of not using
    labels; a small supervised score means the features themselves are weak.
    """
    split = result.scores["split"]
    y = labels.set_index("transaction_id")["anomaly_type"].reindex(result.features.index).notna().astype(int)
    X = result.features[list(columns)]
    train = (split == "train").to_numpy()
    clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, random_state=random_state)
    clf.fit(X[train], y[train])
    proba = clf.predict_proba(X)[:, 1]
    val = (split == "validation").to_numpy()
    threshold = best_f1_threshold(y[val].to_numpy(), proba[val])
    out = {}
    for name in ("validation", "test"):
        m = (split == name).to_numpy()
        out[name] = {**classification_metrics(y[m].to_numpy(), proba[m], threshold), "threshold": threshold}
    return out


def run(raw: pd.DataFrame, keys: tuple[str, ...] = tuple(CUSTOMER_KEYS),
        config: TrainingConfig | None = None) -> list[KeyRun]:
    base = config or TrainingConfig()
    cfg = TrainingConfig(
        n_estimators=base.n_estimators, random_state=base.random_state, warmup_days=base.warmup_days,
        seed_checks=base.seed_checks, grid=base.grid,
        feature_columns=IEEE_FEATURES, context_free_columns=IEEE_CONTEXT_FREE,
        explain=False,
    )
    runs = []
    for key in keys:
        tx, customers, labels = to_frames(raw, key)
        sizes = tx.groupby("customer_id").size()
        result = train_and_evaluate(tx, customers, labels, cfg)
        runs.append(KeyRun(
            key=key,
            customers=int(sizes.size),
            median_txns_per_customer=float(sizes.median()),
            share_single_txn_customers=float((sizes == 1).mean()),
            result=result,
            supervised=supervised_reference(result, labels, cfg.feature_columns, cfg.random_state),
        ))
    return runs


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #

def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _num(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def _row(name: str, m: dict) -> str:
    return (f"| {name} | {_num(m['pr_auc'])} | {_num(m['roc_auc'])} | {_pct(m['precision'])} | "
            f"{_pct(m['recall'])} | {m['flagged']:,} | {m['false_positives']:,} |")


def render_report(raw: pd.DataFrame, runs: list[KeyRun]) -> str:
    fraud_rate = raw["isFraud"].mean()
    days = (raw["TransactionDT"].max() - raw["TransactionDT"].min()) / 86400
    lines = [
        "# External validation: IEEE-CIS Fraud Detection",
        "",
        "Generated by `python -m app.ml.ieee_cis`. The dataset is not in this repository "
        "(Kaggle's rules forbid redistributing it); see the README to reproduce these numbers.",
        "",
        f"**Data:** {len(raw):,} labelled e-commerce transactions over {days:.0f} days from "
        f"`train_transaction.csv`, of which {raw['isFraud'].sum():,} ({_pct(fraud_rate)}) are fraud. "
        f"A random ranking scores a PR-AUC of about {fraud_rate:.3f}.",
        "",
        "The pipeline is the one used on the synthetic data: the same causal per-customer features, "
        "the same chronological warm-up / train / validation / test split, the same Isolation Forest "
        "grid tuned on validation PR-AUC, and the same rule baseline. Labels are used only to choose "
        "settings and the alert threshold on validation, and to score the test period once.",
        "",
        f"Features used: {', '.join(f'`{c}`' for c in IEEE_FEATURES)}. "
        "`is_online` and `country_switch_speed` are dropped because every IEEE-CIS row is online.",
        "",
    ]
    for r in runs:
        res = r.result
        m = res.metrics
        t = m["test"]
        sup = r.supervised["test"]
        sizes = m["split_sizes"]
        lines += [
            f"## Customer proxy: {CUSTOMER_KEYS[r.key]}",
            "",
            f"{r.customers:,} pseudo-customers; median {r.median_txns_per_customer:.0f} transaction(s) each; "
            f"{_pct(r.share_single_txn_customers)} have only one, so they have no history to compare with.",
            "",
            "| Split | From | Transactions | Fraud |",
            "| --- | --- | ---: | ---: |",
            f"| warm-up | start | {sizes['warmup']['n']:,} | {sizes['warmup']['positives']:,} |",
            f"| train | {res.split.train_start:%Y-%m-%d} | {sizes['train']['n']:,} | {sizes['train']['positives']:,} |",
            f"| validation | {res.split.validation_start:%Y-%m-%d} | {sizes['validation']['n']:,} | "
            f"{sizes['validation']['positives']:,} |",
            f"| test | {res.split.test_start:%Y-%m-%d} | {sizes['test']['n']:,} | {sizes['test']['positives']:,} |",
            "",
            "Test results (calendar dates assume TransactionDT starts on 2017-12-01):",
            "",
            "| Model | PR-AUC | ROC-AUC | Precision | Recall | Alerts | False alarms |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            _row("Isolation Forest (behavioural features)", t["isolation_forest"]),
            _row("Isolation Forest (context-free features)", t["context_free_forest"]),
            _row("Rule-based baseline", t["rules_baseline"]),
            _row("*Reference: supervised gradient boosting, same features*", sup),
            "",
            f"Random-chance PR-AUC on this test period: {t['isolation_forest']['positives'] / t['isolation_forest']['n']:.3f}. "
            f"Five seeds give the forest a test PR-AUC of {m['seed_stability']['test_pr_auc_mean']:.3f} "
            f"± {m['seed_stability']['test_pr_auc_std']:.3f}. Forest settings: `{res.params}`; "
            f"alert threshold {res.model.threshold:.4f}.",
            "",
        ]
        ev = t["isolation_forest"]["event_recall"]
        rev = t["rules_baseline"]["event_recall"]
        lines += [
            f"Defrauded pseudo-customers with at least one alert: forest {ev['detected']:,} of {ev['events']:,} "
            f"({_pct(ev['recall'])}), rules {rev['detected']:,} ({_pct(rev['recall'])}).",
            "",
            "| Product code | Fraud rows (test) | Forest recall | Rules recall |",
            "| --- | ---: | ---: | ---: |",
        ]
        rules_by = t["rules_baseline"]["recall_by_type"]
        for kind, v in t["isolation_forest"]["recall_by_type"].items():
            lines.append(f"| {kind.removeprefix('product_')} | {v['count']:,} | {_pct(v['recall'])} | "
                         f"{_pct(rules_by.get(kind, {}).get('recall'))} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def write_report(raw: pd.DataFrame, runs: list[KeyRun], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(raw, runs))
    return path


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Validate the anomaly model on IEEE-CIS (local data only).")
    p.add_argument("--data", required=True, help="competition zip, its folder, or train_transaction.csv")
    p.add_argument("--report", metavar="PATH", help="write a Markdown report")
    p.add_argument("--key", choices=sorted(CUSTOMER_KEYS), action="append",
                   help="customer proxy (repeatable; default: all)")
    p.add_argument("--nrows", type=int, help="read only the first N rows (quick runs)")
    p.add_argument("--trees", type=int, default=300)
    args = p.parse_args(argv)
    try:
        raw = load_transactions(args.data, nrows=args.nrows)
        runs = run(raw, tuple(args.key or CUSTOMER_KEYS), TrainingConfig(n_estimators=args.trees))
    except (FileNotFoundError, ValueError) as exc:
        print(f"Cannot validate: {exc}", file=sys.stderr)
        return 1
    for r in runs:
        t = r.result.metrics["test"]
        print(f"[{r.key}] {r.customers:,} pseudo-customers")
        for name in ("isolation_forest", "context_free_forest", "rules_baseline"):
            m = t[name]
            print(f"  {name:<20} PR-AUC {m['pr_auc']:.3f}  precision {m['precision']:.1%}  recall {m['recall']:.1%}")
        s = r.supervised["test"]
        print(f"  {'supervised_ref':<20} PR-AUC {s['pr_auc']:.3f}  precision {s['precision']:.1%}  recall {s['recall']:.1%}")
    if args.report:
        print(f"wrote {write_report(raw, runs, args.report)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
