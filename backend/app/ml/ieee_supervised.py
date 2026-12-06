"""A supervised fraud model for IEEE-CIS, with the Isolation Forest as one input.

Why this exists
---------------
The external validation in :mod:`.ieee_cis` showed that FinSight's
unsupervised Isolation Forest finds little real fraud (test PR-AUC about
0.06 against 0.034 for random). Two things were missing, and this module adds
both:

1. **A real account identifier.** IEEE-CIS has no customer id. ``card1`` +
   ``addr1`` merges many unrelated cards. Adding the day the card was first
   used (``TransactionDT`` day minus ``D1``, "days since the card was first
   seen") separates them. This is the "uid" the top Kaggle teams rebuilt. It
   is the ``card_addr_firstuse`` key in :mod:`.ieee_cis`. Here it drives
   *account features*: how this purchase compares with the same account's
   earlier purchases, using only rows strictly before it.
2. **Learning from labels.** A gradient-boosted tree model (scikit-learn's
   ``HistGradientBoostingClassifier``, no new dependency) trained on confirmed
   fraud, using Vesta's anonymised ``C``, ``D``, ``M`` and ``V`` columns as
   well as the transaction itself. The Isolation Forest's anomaly score and
   FinSight's behavioural features go in as extra inputs, so the two models
   are combined rather than competing.

How leakage is kept out
-----------------------
* **Chronological split**, the same one the forest uses: train (mid-December
  to early March), validation (March), test (April and May). The model is
  fitted on train only. Validation chooses the number of boosting rounds and
  the alert threshold. Test is scored once. Because validation sits between
  the two, the model never sees a label from the month before the test
  period, which roughly imitates chargebacks arriving weeks late.
* **Causal account features.** Every account aggregate uses only that
  account's earlier transactions.
* **No labels in features.** Labels are never aggregated (no "fraud rate of
  this card"). Choices that look at the data, such as which ``V`` columns to
  keep and which category levels exist, use only training rows and never
  their labels.
* **The labels follow the fraudster.** Vesta labelled an account's later
  transactions as fraud once a chargeback came in. So a model can score well
  by recognising accounts it already saw commit fraud in training. That is
  partly legitimate (a bank also knows which accounts charged back), but it
  is not "detecting new fraud". The report therefore splits test results into
  accounts seen before the test period and brand-new accounts, and adds a
  *blocklist* baseline that flags any account with a fraud label in training.

Run it (the data is never committed; see :mod:`.ieee_cis`)::

    python -m app.ml.ieee_supervised --data ~/Downloads/ieee-fraud-detection.zip \\
        --report ../docs/ieee-cis-supervised.md
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from . import ieee_cis
from .baseline import rule_scores
from .evaluate import classification_metrics, precision_target_threshold
from .train import TrainingConfig, TrainingResult, train_and_evaluate

ACCOUNT_KEY = "card_addr_firstuse"

TRANSACTION_NUMERIC = ("card1", "card2", "card3", "card5", "addr1", "addr2", "dist1", "dist2")
TRANSACTION_CATEGORICAL = ("ProductCD", "card4", "card6", "P_emaildomain", "R_emaildomain")
C_COLUMNS = tuple(f"C{i}" for i in range(1, 15))
D_COLUMNS = tuple(f"D{i}" for i in range(1, 16))
M_COLUMNS = tuple(f"M{i}" for i in range(1, 10))
V_COLUMNS = tuple(f"V{i}" for i in range(1, 340))
# Columns whose account-level running mean (and this row's gap from it) is a
# feature. C13/C14/D4/D10/D15/M4-M6 are among the signals strong Kaggle
# solutions aggregated per account; dist1 is a billing-to-shipping distance.
ACCOUNT_MEAN_COLUMNS = ("C1", "C13", "C14", "D4", "D10", "D15", "dist1", "M4", "M5", "M6")
# "Days since X" columns turned into "the day X happened". A raw D value grows
# for the same account as time passes; day - D stays fixed, so it describes
# the account rather than the calendar.
NORMALISED_D = ("D1", "D2", "D3", "D4", "D10", "D11", "D15")

FEATURE_GROUPS = ("transaction", "vesta", "account", "finsight")
GROUP_LABELS = {
    "transaction": "amount, time of day, card, address, email domains, product",
    "vesta": "Vesta's anonymised C, D, M and V columns",
    "account": "account history (card1 + addr1 + first-use day), past rows only",
    "finsight": "FinSight's 13 behavioural features and the Isolation Forest score",
}


@dataclass
class SupervisedConfig:
    learning_rate: float = 0.05
    max_iter: int = 600
    max_leaf_nodes: int = 63
    min_samples_leaf: int = 100
    l2_regularization: float = 1.0
    eval_every: int = 25           # how often to check validation PR-AUC while boosting
    precision_target: float = 0.70  # alert threshold: highest recall with this precision on validation
    v_correlation: float = 0.75    # drop a V column this correlated with one already kept
    random_state: int = 0
    seeds: int = 3                 # refits with other seeds, to measure run-to-run variation
    ablations: bool = True         # also train without each feature group
    forest: TrainingConfig = field(default_factory=lambda: TrainingConfig(
        seed_checks=0, grid={"max_samples": [256], "max_features": [1.0]}))


# --------------------------------------------------------------------------- #
# Features
# --------------------------------------------------------------------------- #

def select_v_columns(train: pd.DataFrame, threshold: float = 0.75, sample: int = 50_000,
                     random_state: int = 0) -> list[str]:
    """Keep a less redundant subset of the 339 ``V`` columns.

    The V columns come in blocks that are missing on exactly the same rows,
    and inside a block many are near-copies of each other. Within each block
    (same share of missing values), walk the columns in order and keep one
    only if its absolute correlation with every column already kept is below
    ``threshold``. Labels are not used, and only training rows are looked at.
    """
    cols = [c for c in V_COLUMNS if c in train.columns]
    if not cols:
        return []
    v = train[cols]
    if len(v) > sample:
        v = v.sample(sample, random_state=random_state)
    blocks = v.isna().mean().round(4)
    keep: list[str] = []
    for _, block in blocks.groupby(blocks, sort=False):
        members = list(block.index)
        corr = v[members].corr().abs().fillna(0.0)
        kept: list[str] = []
        for c in members:
            if all(corr.at[c, k] < threshold for k in kept):
                kept.append(c)
        keep += kept
    return sorted(keep, key=lambda c: int(c[1:]))


def _running_mean(values: pd.Series, groups: np.ndarray) -> pd.Series:
    """Mean of each group's *earlier* non-missing values (NaN if none yet).

    Rows must be in time order. ``cumsum`` includes the current row, so it is
    subtracted again: the feature for a purchase never sees that purchase.
    """
    present = values.notna().astype(float)
    filled = values.fillna(0.0).astype(float)
    total = filled.groupby(groups, sort=False).cumsum() - filled
    count = present.groupby(groups, sort=False).cumsum() - present
    return total / count.replace(0, np.nan)


def account_features(raw: pd.DataFrame, accounts: pd.Series) -> pd.DataFrame:
    """Causal per-account features. ``raw`` may be in any order."""
    order = np.argsort(raw["TransactionDT"].to_numpy(), kind="stable")
    df = raw.iloc[order]
    acc = accounts.iloc[order].to_numpy()
    day = df["TransactionDT"] // 86400
    out = pd.DataFrame(index=df.index)
    g = pd.Series(np.arange(len(df)), index=df.index).groupby(acc, sort=False)
    out["acct_prior_txns"] = g.cumcount()
    out["acct_days_active"] = day - day.groupby(acc, sort=False).cummin()
    base = {"log_amount": np.log1p(df["TransactionAmt"].astype(float))}
    for c in ACCOUNT_MEAN_COLUMNS:
        if c not in df:
            continue
        if c.startswith("M"):  # T/F flags (M4 is M0/M1/M2)
            base[c] = df[c].map({"T": 1.0, "F": 0.0, "M0": 0.0, "M1": 1.0, "M2": 2.0})
        else:
            base[c] = df[c].astype(float)
    for name, values in base.items():
        mean = _running_mean(values, acc)
        out[f"acct_mean_{name}"] = mean
        out[f"acct_gap_{name}"] = values - mean
    for c in NORMALISED_D:
        if c in df:
            out[f"{c}_day"] = day - df[c]
    return out.loc[raw.index]


@dataclass
class FeatureSpec:
    """Everything learned from the training rows that building the matrix needs."""

    v_columns: list[str]
    categories: dict[str, list]


def fit_feature_spec(raw: pd.DataFrame, train: np.ndarray, cfg: SupervisedConfig) -> FeatureSpec:
    categories = {}
    for c in TRANSACTION_CATEGORICAL + M_COLUMNS:
        if c in raw:
            levels = raw.loc[train, c].dropna().unique().tolist()
            categories[c] = sorted(levels, key=str)[:254]  # the model's limit per categorical feature
    return FeatureSpec(
        v_columns=select_v_columns(raw.loc[train], cfg.v_correlation, random_state=cfg.random_state),
        categories=categories,
    )


def _categorical(values: pd.Series, levels: list) -> pd.Categorical:
    """Categories fixed to the training levels; anything else becomes missing."""
    return pd.Categorical(values.where(values.isin(levels)), categories=levels)


def build_matrix(raw: pd.DataFrame, accounts: pd.Series, finsight: pd.DataFrame,
                 spec: FeatureSpec) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Return (features, columns per group). Rows follow ``raw``.

    ``finsight`` holds FinSight's behavioural features and the column
    ``iforest_score``, aligned with ``raw``. Categorical columns use only the
    levels seen in training; a level first seen later becomes missing, which
    the model handles like any other missing value.
    """
    parts: dict[str, pd.DataFrame] = {}
    amt = raw["TransactionAmt"].astype(float)
    tx = pd.DataFrame(index=raw.index)
    tx["log_amount"] = np.log1p(amt)
    tx["cents"] = (amt % 1).round(3)  # foreign-currency purchases convert to odd cents
    tx["hour"] = (raw["TransactionDT"] // 3600) % 24  # hour on an unknown offset; see the caveats
    for c in TRANSACTION_NUMERIC:
        if c in raw:
            tx[c] = raw[c].astype(float)
    for c in TRANSACTION_CATEGORICAL:
        if c in spec.categories:
            tx[c] = _categorical(raw[c], spec.categories[c])
    parts["transaction"] = tx

    vesta = {c: raw[c].astype(float) for c in C_COLUMNS + D_COLUMNS if c in raw}
    vesta.update({c: _categorical(raw[c], spec.categories[c])
                  for c in M_COLUMNS if c in spec.categories})
    vesta.update({c: raw[c].astype(float) for c in spec.v_columns})
    parts["vesta"] = pd.DataFrame(vesta, index=raw.index)

    parts["account"] = account_features(raw, accounts)
    parts["finsight"] = finsight.add_prefix("fs_").set_axis(raw.index)

    X = pd.concat(parts.values(), axis=1)
    groups = {name: list(df.columns) for name, df in parts.items()}
    return X, groups


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #

@dataclass
class FittedModel:
    clf: HistGradientBoostingClassifier
    columns: list[str]
    n_iter: int
    threshold: float
    validation_pr_auc: float
    scores: np.ndarray  # probability for every row of the matrix


def fit_supervised(X: pd.DataFrame, y: np.ndarray, split: np.ndarray, columns: list[str],
                   cfg: SupervisedConfig, random_state: int | None = None) -> FittedModel:
    """Fit on train; pick boosting rounds and the alert threshold on validation.

    Rounds are chosen by validation PR-AUC on the staged predictions of one
    long fit, then the model is refitted with that many rounds. sklearn's
    built-in early stopping would hold out a *random* slice of the training
    rows, which mixes time periods; this keeps every choice on validation.
    """
    train, val = split == "train", split == "validation"
    if y[train].sum() == 0 or y[val].sum() == 0:
        raise ValueError("train and validation both need some fraud to fit and tune the model")
    Xc = X[columns]
    params = dict(learning_rate=cfg.learning_rate, max_leaf_nodes=cfg.max_leaf_nodes,
                  min_samples_leaf=cfg.min_samples_leaf, l2_regularization=cfg.l2_regularization,
                  categorical_features="from_dtype", early_stopping=False,
                  random_state=cfg.random_state if random_state is None else random_state)
    clf = HistGradientBoostingClassifier(max_iter=cfg.max_iter, **params).fit(Xc[train], y[train])
    best_iter, best_ap = clf.n_iter_, -1.0
    for i, proba in enumerate(clf.staged_predict_proba(Xc[val]), start=1):
        if i % cfg.eval_every == 0 or i == clf.n_iter_:
            ap = classification_metrics(y[val], proba[:, 1], np.inf)["pr_auc"]
            if ap > best_ap:
                best_iter, best_ap = i, ap
    if best_iter < clf.n_iter_:
        clf = HistGradientBoostingClassifier(max_iter=best_iter, **params).fit(Xc[train], y[train])
    scores = clf.predict_proba(Xc)[:, 1]
    threshold = precision_target_threshold(y[val], scores[val], cfg.precision_target)
    return FittedModel(clf, list(columns), best_iter, threshold, best_ap, scores)


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #

def top_k_metrics(y: np.ndarray, scores: np.ndarray, k: int) -> dict:
    """Precision and recall if only the ``k`` highest-scoring rows are alerted.

    Comparing models at the *same alert volume* is fairer than at each
    model's own threshold: an analyst team has a fixed review capacity.
    """
    k = max(0, min(int(k), len(y)))
    top = np.argsort(-scores, kind="stable")[:k]
    hits = int(y[top].sum())
    return {"alerts": k, "caught": hits, "precision": hits / k if k else 0.0,
            "recall": hits / y.sum() if y.sum() else 0.0}


@dataclass
class SupervisedRun:
    split: np.ndarray
    y: np.ndarray
    accounts: pd.Series
    forest: TrainingResult
    spec: FeatureSpec
    groups: dict[str, list[str]]
    model: FittedModel
    metrics: dict


def run(raw: pd.DataFrame, cfg: SupervisedConfig | None = None) -> SupervisedRun:
    cfg = cfg or SupervisedConfig()
    missing = set(ieee_cis.USE_COLUMNS) - set(raw.columns)
    if missing:
        raise ValueError(f"raw data is missing {sorted(missing)}")
    raw = raw.reset_index(drop=True)
    y = raw["isFraud"].to_numpy().astype(int)
    accounts = ieee_cis.customer_ids(raw, ACCOUNT_KEY)

    # 1. The unsupervised forest, on the same account key and split.
    fcfg = cfg.forest
    forest_cfg = TrainingConfig(
        n_estimators=fcfg.n_estimators, random_state=fcfg.random_state, warmup_days=fcfg.warmup_days,
        seed_checks=fcfg.seed_checks, grid=fcfg.grid,
        feature_columns=ieee_cis.IEEE_FEATURES, context_free_columns=ieee_cis.IEEE_CONTEXT_FREE,
        explain=False)
    tx, customers, labels = ieee_cis.to_frames(raw, ACCOUNT_KEY)
    forest = train_and_evaluate(tx, customers, labels, forest_cfg)
    ids = tx["transaction_id"]
    split = forest.scores["split"].reindex(ids).to_numpy()
    finsight = forest.features[list(ieee_cis.IEEE_FEATURES)].reindex(ids).reset_index(drop=True)
    finsight["iforest_score"] = forest.scores["score"].reindex(ids).to_numpy()
    rules = rule_scores(forest.features).reindex(ids).to_numpy()

    # 2. Features, using training rows (never labels) for every data-driven choice.
    spec = fit_feature_spec(raw, split == "train", cfg)
    X, groups = build_matrix(raw, accounts, finsight, spec)
    all_columns = [c for g in FEATURE_GROUPS for c in groups[g]]

    # 3. The full model, then the same model without each group.
    model = fit_supervised(X, y, split, all_columns, cfg)
    test = split == "test"
    yt = y[test]
    k = int((model.scores[test] >= model.threshold).sum())

    seen_before = accounts.isin(set(accounts[(split == "train") | (split == "warmup")])).to_numpy()
    fraud_accounts = set(accounts[((split == "train") | (split == "warmup")) & (y == 1)])
    blocklist = accounts.isin(fraud_accounts).to_numpy().astype(float)

    def summary(scores: np.ndarray, threshold: float | None = None) -> dict:
        out = {**classification_metrics(yt, scores[test], np.inf if threshold is None else threshold),
               "same_volume": top_k_metrics(yt, scores[test], k)}
        if threshold is None:
            for key in ("precision", "recall", "f1", "flagged", "true_positives", "false_positives"):
                out.pop(key, None)
        return out

    models = {
        "supervised": {**summary(model.scores, model.threshold), "threshold": model.threshold,
                       "n_iter": model.n_iter, "validation_pr_auc": model.validation_pr_auc},
        "isolation_forest": summary(finsight["iforest_score"].to_numpy()),
        "rules_baseline": summary(rules),
        "blocklist": {**summary(blocklist, 1.0)},
        "random": {"pr_auc": float(yt.mean()), "roc_auc": 0.5,
                   "same_volume": {"alerts": k, "caught": round(k * float(yt.mean())),
                                   "precision": float(yt.mean()), "recall": k / len(yt) if len(yt) else 0.0}},
    }
    subsets = {}
    for name, mask in (("seen", seen_before), ("new", ~seen_before)):
        m = test & mask
        subsets[name] = {
            "n": int(m.sum()), "positives": int(y[m].sum()),
            "supervised": classification_metrics(y[m], model.scores[m], model.threshold),
            "isolation_forest_pr_auc": classification_metrics(
                y[m], finsight["iforest_score"].to_numpy()[m], np.inf)["pr_auc"],
        }

    ablations = {}
    if cfg.ablations:
        for group in FEATURE_GROUPS:
            cols = [c for c in all_columns if c not in groups[group]]
            alt = fit_supervised(X, y, split, cols, cfg)
            ablations[group] = {"columns": len(cols), **summary(alt.scores, alt.threshold)}

    seed_aps = [models["supervised"]["pr_auc"]]
    for s in range(1, cfg.seeds):
        alt = fit_supervised(X, y, split, all_columns, cfg, random_state=cfg.random_state + s)
        seed_aps.append(classification_metrics(yt, alt.scores[test], np.inf)["pr_auc"])

    metrics = {
        "split_sizes": {s: {"n": int((split == s).sum()), "positives": int(y[split == s].sum())}
                        for s in ("warmup", "train", "validation", "test")},
        "accounts": {"n": int(accounts.nunique()),
                     "single_txn_share": float((accounts.value_counts() == 1).mean())},
        "features": {g: len(groups[g]) for g in FEATURE_GROUPS},
        "v_kept": len(spec.v_columns),
        "test": models,
        "subsets": subsets,
        "ablations": ablations,
        "seed_stability": {"runs": len(seed_aps), "mean": float(np.mean(seed_aps)),
                           "std": float(np.std(seed_aps))},
        "test_days": float((raw.loc[test, "TransactionDT"].max() - raw.loc[test, "TransactionDT"].min()) / 86400),
    }
    return SupervisedRun(split, y, accounts, forest, spec, groups, model, metrics)


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #

def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _num(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def render_report(raw: pd.DataFrame, r: SupervisedRun, cfg: SupervisedConfig) -> str:
    m = r.metrics
    t = m["test"]
    sup = t["supervised"]
    sizes = m["split_sizes"]
    days = max(m["test_days"], 1.0)
    k = sup["same_volume"]["alerts"]
    lines = [
        "# IEEE-CIS: supervised model with the Isolation Forest as an input",
        "",
        "Generated by `python -m app.ml.ieee_supervised`. The dataset is not in this repository "
        "(Kaggle's rules forbid redistributing it). What the numbers mean is discussed in "
        "[external-validation.md](external-validation.md).",
        "",
        f"**Data:** {len(raw):,} labelled transactions, {int(raw['isFraud'].sum()):,} fraud "
        f"({_pct(raw['isFraud'].mean())}). **Accounts** (card1 + addr1 + first-use day): "
        f"{m['accounts']['n']:,}, of which {_pct(m['accounts']['single_txn_share'])} have one transaction.",
        "",
        "| Split | Transactions | Fraud | Used for |",
        "| --- | ---: | ---: | --- |",
        f"| warm-up | {sizes['warmup']['n']:,} | {sizes['warmup']['positives']:,} | account history only |",
        f"| train | {sizes['train']['n']:,} | {sizes['train']['positives']:,} | fitting both models |",
        f"| validation | {sizes['validation']['n']:,} | {sizes['validation']['positives']:,} | "
        "boosting rounds and alert threshold |",
        f"| test | {sizes['test']['n']:,} | {sizes['test']['positives']:,} | scored once |",
        "",
        "**Features** "
        + ", ".join(f"{GROUP_LABELS[g]} ({m['features'][g]})" for g in FEATURE_GROUPS)
        + f". {m['v_kept']} of 339 V columns are kept after dropping near-duplicates (training rows only, "
        "no labels).",
        "",
        f"**Model:** HistGradientBoostingClassifier, {sup['n_iter']} boosting rounds (best validation "
        f"PR-AUC {sup['validation_pr_auc']:.3f}). Alert threshold {sup['threshold']:.3f}: the highest-recall "
        f"cut-off with at least {_pct(cfg.precision_target)} precision on validation.",
        "",
        "## Test results",
        "",
        f"PR-AUC and ROC-AUC rank all test rows. The last three columns give every model the same alert "
        f"budget as the supervised model's threshold: the {k:,} highest-scoring test transactions "
        f"(about {k / days:.0f} a day).",
        "",
        "| Model | PR-AUC | ROC-AUC | Precision | Recall | Fraud caught |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    names = {
        "supervised": "**Supervised model (this module)**",
        "isolation_forest": "Isolation Forest (unsupervised)",
        "rules_baseline": "Rule-based baseline",
        "blocklist": "Blocklist: account had fraud in training",
        "random": "Random ranking",
    }
    for key, name in names.items():
        v = t[key]
        sv = v["same_volume"]
        if key == "blocklist":
            lines.append(f"| {name} | {_num(v['pr_auc'])} | {_num(v['roc_auc'])} | {_pct(v['precision'])} | "
                         f"{_pct(v['recall'])} | {v['true_positives']:,} of {v['flagged']:,} flagged |")
        else:
            lines.append(f"| {name} | {_num(v['pr_auc'])} | {_num(v['roc_auc'])} | {_pct(sv['precision'])} | "
                         f"{_pct(sv['recall'])} | {sv['caught']:,} |")
    lines += [
        "",
        f"The blocklist has no ranking, so its row uses its own {t['blocklist']['flagged']:,} alerts. "
        f"Refitting the supervised model with {m['seed_stability']['runs']} seeds gives a test PR-AUC of "
        f"{m['seed_stability']['mean']:.3f} ± {m['seed_stability']['std']:.3f}.",
        "",
        "## Known accounts versus new accounts",
        "",
        "Vesta labelled later transactions of a defrauded account as fraud too, so part of any score comes "
        "from recognising accounts. Test rows split by whether the account appeared before the test period:",
        "",
        "| Test rows | Transactions | Fraud rate | Supervised PR-AUC | Precision | Recall | Forest PR-AUC |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, label in (("seen", "Account seen before"), ("new", "New account")):
        s = m["subsets"][key]
        rate = s["positives"] / s["n"] if s["n"] else None
        lines.append(f"| {label} | {s['n']:,} | {_pct(rate)} | {_num(s['supervised']['pr_auc'])} | "
                     f"{_pct(s['supervised']['precision'])} | {_pct(s['supervised']['recall'])} | "
                     f"{_num(s['isolation_forest_pr_auc'])} |")
    if m["ablations"]:
        lines += [
            "",
            "## What each feature group adds",
            "",
            "The same model refitted without one group at a time (test period; precision and recall at "
            "that model's own validation-chosen threshold).",
            "",
            "| Model | Features | PR-AUC | Change | Precision | Recall |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
            f"| All groups | {sum(m['features'].values())} | {_num(sup['pr_auc'])} | | "
            f"{_pct(sup['precision'])} | {_pct(sup['recall'])} |",
        ]
        for g, a in m["ablations"].items():
            lines.append(f"| Without {GROUP_LABELS[g]} | {a['columns']} | {_num(a['pr_auc'])} | "
                         f"{a['pr_auc'] - sup['pr_auc']:+.3f} | {_pct(a['precision'])} | {_pct(a['recall'])} |")
    return "\n".join(lines) + "\n"


def write_report(raw: pd.DataFrame, r: SupervisedRun, cfg: SupervisedConfig, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(raw, r, cfg))
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Supervised fraud model on IEEE-CIS (local data only).")
    p.add_argument("--data", required=True, help="competition zip, its folder, or train_transaction.csv")
    p.add_argument("--report", metavar="PATH", help="write a Markdown report")
    p.add_argument("--nrows", type=int, help="read only the first N rows (quick runs)")
    p.add_argument("--precision", type=float, default=0.70, help="precision target for the alert threshold")
    p.add_argument("--rounds", type=int, default=600, help="most boosting rounds to try")
    p.add_argument("--no-ablations", action="store_true", help="skip the per-group refits (faster)")
    args = p.parse_args(argv)
    if not 0 < args.precision < 1:
        p.error("--precision must be between 0 and 1")
    cfg = SupervisedConfig(precision_target=args.precision, max_iter=args.rounds,
                           ablations=not args.no_ablations)
    try:
        raw = ieee_cis.load_transactions(args.data, nrows=args.nrows, columns=None)
        result = run(raw, cfg)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Cannot train: {exc}", file=sys.stderr)
        return 1
    t = result.metrics["test"]
    for name in ("supervised", "isolation_forest", "rules_baseline", "blocklist", "random"):
        sv = t[name]["same_volume"]
        print(f"  {name:<18} PR-AUC {t[name]['pr_auc']:.3f}  at same alert volume: "
              f"precision {sv['precision']:.1%}  recall {sv['recall']:.1%}")
    if args.report:
        print(f"wrote {write_report(raw, result, cfg, args.report)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
