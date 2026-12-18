"""Train, select, evaluate and score: the whole anomaly pipeline in one place.

Steps
-----
1. Build causal behavioural features for every debit (:mod:`.features`).
2. Split chronologically into warm-up / train / validation / test.
3. Fit an Isolation Forest for each setting in a small grid on *train*
   (no labels), and keep the one with the best PR-AUC on *validation*.
4. Pick the alert threshold that maximises F1 on *validation*.
5. Report everything once on *test*, next to two comparisons:
   the rule-based baseline and a "context-free" forest that sees only the raw
   transaction (amount, online, foreign, round number) and none of the
   customer's history. The second comparison shows what the behavioural
   features add.

:func:`train_and_evaluate` works on DataFrames, so tests can run it on a small
generated dataset. :mod:`app.ml.cli` wraps it with database I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import product

import numpy as np
import pandas as pd

from . import baseline
from .evaluate import (
    TimeSplit,
    best_f1_threshold,
    classification_metrics,
    event_recall,
    false_positives_by_category,
    recall_by_type,
)
from .explain import DEFAULT_PERMUTATIONS, DEFAULT_TOP_SHARE, Explanations, explain, explanation_agreement
from .features import FEATURE_COLUMNS, build_features
from .model import AnomalyModel
from .threshold import (
    POLICIES,
    capacity_threshold,
    cost_threshold,
    operating_curve,
    outcome,
    threshold_grid,
)

CONTEXT_FREE_COLUMNS = ("log_amount", "is_online", "is_foreign", "is_round_amount")

DEFAULT_GRID: dict[str, list] = {
    "max_samples": [256, 1024],
    "max_features": [0.5, 1.0],
}


@dataclass
class TrainingConfig:
    n_estimators: int = 300
    random_state: int = 0
    warmup_days: int = 14
    seed_checks: int = 4  # extra random seeds refitted to measure run-to-run variation
    # Which features the forest sees. Datasets without some signals (e.g. the
    # all-online IEEE-CIS data has no in-store purchases) drop the columns
    # that would be constant.
    feature_columns: tuple[str, ...] = FEATURE_COLUMNS
    context_free_columns: tuple[str, ...] = CONTEXT_FREE_COLUMNS
    grid: dict[str, list] = field(default_factory=lambda: {k: list(v) for k, v in DEFAULT_GRID.items()})
    # Per-feature explanations (Shapley values) for the top-scoring share of
    # rows. Off for the 590k-row IEEE-CIS runs, which never show them.
    explain: bool = True
    explain_top_share: float = DEFAULT_TOP_SHARE
    explain_permutations: int = DEFAULT_PERMUTATIONS
    # How the alert threshold is chosen on validation (see app/ml/threshold.py):
    # "f1" (best F1), "capacity" (at most alerts_per_day) or "cost" (minimise
    # review_cost x alerts + fraud dollars missed).
    threshold_policy: str = "f1"
    alerts_per_day: float = 10.0
    review_cost: float = 15.0

    def __post_init__(self) -> None:
        if self.threshold_policy not in POLICIES:
            raise ValueError(f"threshold_policy must be one of {POLICIES}")
        if self.alerts_per_day <= 0 or self.review_cost < 0:
            raise ValueError("alerts_per_day must be positive and review_cost zero or more")


@dataclass
class TrainingResult:
    run_id: str
    created_at: datetime
    model: AnomalyModel
    params: dict
    split: TimeSplit
    scores: pd.DataFrame  # index transaction_id: score, percentile, is_flagged, split
    features: pd.DataFrame
    metrics: dict
    explanations: Explanations | None = None


def _label_frame(index: pd.Index, labels: pd.DataFrame) -> pd.DataFrame:
    lab = labels.set_index("transaction_id")[["anomaly_type", "anomaly_event_id"]]
    out = lab.reindex(index)
    out["y"] = out["anomaly_type"].notna().astype(int)
    return out


def _summarise(name: str, scores: np.ndarray, threshold: float, mask: np.ndarray,
               lab: pd.DataFrame, category: pd.Series, detail: bool) -> dict:
    y = lab["y"].to_numpy()[mask]
    m = classification_metrics(y, scores[mask], threshold)
    m["threshold"] = float(threshold)
    if detail:
        flagged = pd.Series(scores[mask] >= threshold, index=lab.index[mask])
        sub = lab.loc[mask]
        m["recall_by_type"] = recall_by_type(sub["anomaly_type"], flagged)
        m["event_recall"] = event_recall(sub["anomaly_event_id"], flagged)
        m["false_positives_by_category"] = false_positives_by_category(
            category[mask], sub["y"], flagged
        )
    return m


def _split_days(split: TimeSplit, timestamps: pd.Series) -> dict[str, float]:
    """Calendar days covered by validation and test, for alerts-per-day figures."""
    end = pd.Timestamp(timestamps.max()).normalize() + pd.Timedelta(days=1)
    return {
        "validation": float((split.test_start - split.validation_start) / pd.Timedelta(days=1)),
        "test": float((end - split.test_start) / pd.Timedelta(days=1)),
    }


def train_and_evaluate(
    transactions: pd.DataFrame,
    customers: pd.DataFrame,
    labels: pd.DataFrame,
    config: TrainingConfig | None = None,
) -> TrainingResult:
    cfg = config or TrainingConfig()
    features = build_features(transactions, customers)
    if features.empty:
        raise ValueError("no debit transactions to score")
    tx = transactions.set_index("transaction_id").loc[features.index]
    split = TimeSplit.from_range(tx["timestamp"].min(), tx["timestamp"].max(), warmup_days=cfg.warmup_days)
    part = split.assign(tx["timestamp"]).to_numpy()
    masks = {name: part == name for name in ("train", "validation", "test")}
    for name, m in masks.items():
        if not m.any():
            raise ValueError(f"the {name} split is empty; use a longer date range")
    lab = _label_frame(features.index, labels)
    y_val = lab["y"].to_numpy()[masks["validation"]]
    if y_val.sum() == 0:
        raise ValueError("the validation split has no labelled anomalies to tune on")

    train_feats = features[masks["train"]]
    val_feats = features[masks["validation"]]

    # 3. Model selection on validation PR-AUC. Labels are used for this choice
    # and for the threshold only, never for fitting the forest.
    selection = []
    best: tuple[float, AnomalyModel, dict] | None = None
    keys = list(cfg.grid)
    for values in product(*(cfg.grid[k] for k in keys)):
        params = dict(zip(keys, values))
        model = AnomalyModel.fit(train_feats, columns=cfg.feature_columns, n_estimators=cfg.n_estimators,
                                 random_state=cfg.random_state, **params)
        val_scores = model.score(val_feats)
        ap = classification_metrics(y_val, val_scores, np.inf)["pr_auc"]
        selection.append({**params, "validation_pr_auc": ap})
        if best is None or ap > best[0]:
            best = (ap, model, params)
    assert best is not None
    _, model, best_params = best

    # 4. Threshold on validation only, by the configured policy. All three
    # policies are computed and reported, so their trade-offs can be compared.
    val_scores_best = model.score(val_feats)
    amounts = tx["amount"].astype(float).to_numpy()
    days = _split_days(split, tx["timestamp"])
    candidates_thr = {
        "f1": best_f1_threshold(y_val, val_scores_best),
        "capacity": capacity_threshold(val_scores_best, days["validation"], cfg.alerts_per_day),
        "cost": cost_threshold(y_val, val_scores_best, amounts[masks["validation"]], cfg.review_cost),
    }
    model.threshold = candidates_thr[cfg.threshold_policy]

    # 5. Score everything and compare with the baselines.
    scores = model.score(features)
    rules = baseline.rule_scores(features).to_numpy()
    plain = AnomalyModel.fit(train_feats, columns=cfg.context_free_columns, n_estimators=cfg.n_estimators,
                             random_state=cfg.random_state, **best_params)
    plain_scores = plain.score(features)
    plain_threshold = best_f1_threshold(y_val, plain_scores[masks["validation"]])

    category = tx["category"]
    candidates = {
        "isolation_forest": (scores, model.threshold),
        "rules_baseline": (rules, baseline.FLAG_THRESHOLD),
        "context_free_forest": (plain_scores, plain_threshold),
    }
    metrics: dict = {
        "split_sizes": {
            name: {"n": int((part == name).sum()), "positives": int(lab["y"][part == name].sum())}
            for name in ("warmup", "train", "validation", "test")
        },
        "selection": selection,
    }
    for split_name in ("validation", "test"):
        metrics[split_name] = {
            name: _summarise(name, s, thr, masks[split_name], lab, category, detail=split_name == "test")
            for name, (s, thr) in candidates.items()
        }

    y_all = lab["y"].to_numpy()
    # The grid includes the three policies' own cut-offs, so the Model lab can
    # show the live threshold exactly rather than the nearest grid point.
    grid = np.unique(np.concatenate([threshold_grid(scores[masks["validation"] | masks["test"]]),
                                     list(candidates_thr.values())]))[::-1]
    metrics["threshold_policy"] = {
        "policy": cfg.threshold_policy,
        "alerts_per_day": cfg.alerts_per_day,
        "review_cost": cfg.review_cost,
        "days": days,
        "options": [
            {
                "policy": name,
                "threshold": float(thr),
                **{part_name: outcome(y_all[masks[part_name]], scores[masks[part_name]], amounts[masks[part_name]],
                                      thr, days[part_name], cfg.review_cost)
                   for part_name in ("validation", "test")},
            }
            for name, thr in candidates_thr.items()
        ],
    }
    metrics["operating_curve"] = {
        part_name: operating_curve(y_all[masks[part_name]], scores[masks[part_name]], amounts[masks[part_name]],
                                   days[part_name], grid)
        for part_name in ("validation", "test")
    }

    # Isolation Forests are random. Refit the chosen setting with other seeds
    # to show how much the headline number moves by chance alone.
    test_y = lab["y"].to_numpy()[masks["test"]]
    seed_aps = [metrics["test"]["isolation_forest"]["pr_auc"]]
    for seed in range(1, cfg.seed_checks + 1):
        alt = AnomalyModel.fit(train_feats, columns=cfg.feature_columns, n_estimators=cfg.n_estimators,
                               random_state=cfg.random_state + seed, **best_params)
        alt_scores = alt.score(features[masks["test"]])
        seed_aps.append(classification_metrics(test_y, alt_scores, np.inf)["pr_auc"])
    metrics["seed_stability"] = {
        "runs": len(seed_aps),
        "test_pr_auc_mean": float(np.mean(seed_aps)),
        "test_pr_auc_std": float(np.std(seed_aps)),
        "test_pr_auc_min": float(np.min(seed_aps)),
        "test_pr_auc_max": float(np.max(seed_aps)),
    }

    explanations = None
    if cfg.explain:
        explanations = explain(model, features, scores, masks["train"], cfg.explain_top_share,
                               cfg.explain_permutations, cfg.random_state)
        metrics["explanations"] = {
            "method": "Shapley values (permutation sampling, antithetic) against training medians",
            "baseline_score": explanations.baseline_score,
            "baseline": explanations.baseline,
            "explained_rows": int(len(explanations.contributions)),
            "test_agreement": explanation_agreement(
                explanations.contributions, lab["anomaly_type"], features.index[masks["test"]],
                pd.Series(scores >= model.threshold, index=features.index)),
        }

    created = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    out = pd.DataFrame(
        {
            "score": scores,
            "percentile": model.percentile(scores),
            "is_flagged": scores >= model.threshold,
            "split": part,
        },
        index=features.index,
    )
    run_id = f"iforest-{created:%Y%m%d-%H%M%S}"
    model.run_id = run_id
    return TrainingResult(
        run_id=run_id,
        created_at=created,
        model=model,
        params={"n_estimators": cfg.n_estimators, "random_state": cfg.random_state, **best_params},
        split=split,
        scores=out,
        features=features,
        metrics=metrics,
        explanations=explanations,
    )


__all__ = ["CONTEXT_FREE_COLUMNS", "FEATURE_COLUMNS", "TrainingConfig", "TrainingResult", "train_and_evaluate"]
