"""Learning from analyst verdicts: does a supervised model trained on the
feedback loop beat the unsupervised Isolation Forest?

The forest never uses labels, because real labels arrive late. But once the
alert queue is running, analysts produce labels every day: each verdict is a
(noisy) answer for one transaction. This module asks what those verdicts are
worth, with the same discipline as the rest of the project:

* **Only verdicts given before the test period** (``reviewed_at`` before
  1 May for the default data) are used to train. The test months are scored
  once, against the hidden ground truth, not against verdicts.
* **The training labels are the analysts' verdicts**, mistakes included
  (see :mod:`app.ml.review_sim`), not the ground truth.
* **Fixed settings, no tuning on test.** A small gradient-boosting model
  (scikit-learn's ``HistGradientBoostingClassifier``, depth 3, 200 rounds).

It compares four ways to rank the test months:

1. the Isolation Forest alone;
2. a supervised model trained on **alert verdicts only**. Every one of these
   rows was flagged by the forest, so the model only learns to separate fraud
   from false alarms *among things the forest already finds suspicious*. On
   the 99% of purchases the forest calls normal, it has never seen an example.
   This is **selection bias**, the classic trap of feedback loops;
3. the same model trained on **alert verdicts plus random audits** of
   unflagged purchases, which show it what normal looks like;
4. a **rank blend** of 3 and the forest (average of the two rankings), which
   keeps the forest's ability to notice patterns no analyst has labelled yet.

And it repeats 2 and 3 with the verdicts available on the first of each
month, a learning curve of how fast the feedback pays off.

Run::

    python -m app.ml.feedback --report ../docs/feedback-loop.md

The summary is stored on the active run (``metrics["feedback"]``) for the Model lab.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score

from .features import FEATURE_COLUMNS

MODEL_PARAMS = {"max_depth": 3, "learning_rate": 0.05, "max_iter": 200, "random_state": 0}
MIN_VERDICTS = 30


@dataclass
class FeedbackData:
    features: pd.DataFrame   # index transaction_id: behavioural features + "forest_score"
    split: pd.Series         # warmup | train | validation | test
    flagged: pd.Series       # the forest's alert flag
    truth: pd.Series         # 1 for injected anomalies (evaluation only)
    anomaly_type: pd.Series  # NaN for normal rows (evaluation only)
    reviews: pd.DataFrame    # index transaction_id: verdict, was_flagged, reviewed_at
    test_start: pd.Timestamp
    timestamps: pd.Series | None = None  # purchase times, for re-simulating verdicts


def seed_robustness(d: FeedbackData, seeds: int) -> dict:
    """Rerun the comparison with ``seeds`` different simulated analyst teams.

    One simulated team is one draw of mistakes and audits. The verdicts are
    re-simulated in memory (the database is untouched) and the test PR-AUC of
    every ranking is summarised over the draws.
    """
    from .review_sim import SimConfig, simulate_reviews

    if d.timestamps is None:
        raise ValueError("timestamps are needed to re-simulate verdicts")
    scored = pd.DataFrame({
        "transaction_id": d.features.index, "timestamp": d.timestamps.reindex(d.features.index).to_numpy(),
        "score": d.features["forest_score"].to_numpy(), "is_flagged": d.flagged.to_numpy(), "run_id": None,
    })
    fraud = set(d.truth.index[d.truth == 1])
    runs: dict[str, list[float]] = {}
    for seed in range(seeds):
        rv = simulate_reviews(scored, fraud, SimConfig(seed=seed)).set_index("transaction_id")
        r = evaluate_feedback(FeedbackData(**{**d.__dict__, "reviews": rv[["verdict", "was_flagged", "reviewed_at"]]}),
                              learning_curve=False)
        for name, m in r["test"].items():
            runs.setdefault(name, []).append(m["pr_auc"])
    return {"seeds": seeds, "pr_auc": {name: {"mean": float(np.mean(v)), "min": float(np.min(v)),
                                              "max": float(np.max(v))} for name, v in runs.items()}}


def _rank(x: np.ndarray) -> np.ndarray:
    """Ranks scaled to (0, 1]; ties share the average rank."""
    return pd.Series(x).rank(method="average").to_numpy() / len(x)


def _fit(X: pd.DataFrame, y: pd.Series) -> HistGradientBoostingClassifier | None:
    if len(y) < MIN_VERDICTS or y.nunique() < 2:
        return None
    return HistGradientBoostingClassifier(**MODEL_PARAMS).fit(X, y)


def _at_budget(y: np.ndarray, score: np.ndarray, k: int, kinds: pd.Series) -> dict:
    """Precision and recall when each ranking gets the same number of alerts (the forest's)."""
    top = np.argsort(-score, kind="stable")[:k]
    hit = np.zeros(len(score), dtype=bool)
    hit[top] = True
    tp = int((hit & (y == 1)).sum())
    caught = kinds[hit].value_counts()
    total = kinds.value_counts()
    return {
        "pr_auc": float(average_precision_score(y, score)),
        "precision": tp / k if k else 0.0,
        "recall": tp / int(y.sum()) if y.sum() else 0.0,
        "recall_by_type": {str(t): {"count": int(n), "detected": int(caught.get(t, 0)),
                                    "recall": float(caught.get(t, 0) / n)} for t, n in total.sort_index().items()},
    }


def evaluate_feedback(d: FeedbackData, learning_curve: bool = True) -> dict:
    cols = list(FEATURE_COLUMNS)
    test = (d.split == "test").to_numpy()
    X_test_all = d.features.loc[test, cols + ["forest_score"]]
    y_test = d.truth[test].to_numpy()
    kinds = d.anomaly_type[test]
    k = int(d.flagged[test].sum())
    forest = d.features.loc[test, "forest_score"].to_numpy()

    def verdicts(cutoff: pd.Timestamp, audits: bool) -> tuple[pd.DataFrame, pd.Series]:
        r = d.reviews[d.reviews["reviewed_at"] < cutoff]
        if not audits:
            r = r[r["was_flagged"]]
        r = r[r.index.isin(d.features.index)]
        return d.features.loc[r.index, cols + ["forest_score"]], (r["verdict"] == "fraud").astype(int)

    results: dict = {"alert_budget": k, "test_rows": int(test.sum()), "test_anomalies": int(y_test.sum()),
                     "model": f"HistGradientBoostingClassifier({', '.join(f'{a}={b}' for a, b in MODEL_PARAMS.items())})"}
    rankings: dict[str, np.ndarray] = {"isolation_forest": forest}
    counts: dict[str, dict] = {}
    for name, audits, drop_forest in (("alerts_only", False, False), ("alerts_and_audits", True, False),
                                      ("alerts_and_audits_no_forest", True, True)):
        X, y = verdicts(d.test_start, audits)
        Xt = X_test_all
        if drop_forest:
            X, Xt = X.drop(columns="forest_score"), Xt.drop(columns="forest_score")
        counts[name] = {"verdicts": int(len(y)), "fraud": int(y.sum()),
                        "audits": int((~d.reviews.loc[X.index, "was_flagged"]).sum())}
        model = _fit(X, y)
        if model is not None:
            rankings[name] = model.predict_proba(Xt)[:, 1]
    if "alerts_and_audits" in rankings:
        rankings["blend"] = (_rank(rankings["alerts_and_audits"]) + _rank(forest)) / 2
    results["training_verdicts"] = counts
    results["test"] = {name: _at_budget(y_test, s, k, kinds) for name, s in rankings.items()}

    # Learning curve: the same models, with the verdicts known on the 1st of each month.
    curve = []
    first = d.reviews["reviewed_at"].min()
    if learning_curve and pd.notna(first):
        month = (pd.Timestamp(first).normalize() + pd.offsets.MonthBegin(1))
        while month <= d.test_start:
            row: dict = {"cutoff": month.date().isoformat()}
            for name, audits in (("alerts_only", False), ("alerts_and_audits", True)):
                X, y = verdicts(month, audits)
                model = _fit(X, y)
                row[name] = {"verdicts": int(len(y)),
                             "pr_auc": None if model is None else
                             float(average_precision_score(y_test, model.predict_proba(X_test_all)[:, 1]))}
            curve.append(row)
            month += pd.offsets.MonthBegin(1)
    results["learning_curve"] = curve
    results["forest_test_pr_auc"] = results["test"]["isolation_forest"]["pr_auc"]
    return results


def load(engine) -> FeedbackData:
    """Features, the active run's scores, verdicts and (for evaluation) the truth."""
    from sqlalchemy import select

    from ..models import AlertReview, AnomalyScore, ModelRun
    from .features import build_features
    from .store import load_frames

    tx, customers, labels = load_frames(engine)
    with engine.connect() as conn:
        run = conn.execute(select(ModelRun.split).where(ModelRun.is_active.is_(True))).scalar()
        if run is None:
            raise ValueError("no trained model: run python -m app.ml.cli first")
        scores = pd.read_sql(select(AnomalyScore.transaction_id, AnomalyScore.score, AnomalyScore.split,
                                    AnomalyScore.is_flagged), conn).set_index("transaction_id")
        reviews = pd.read_sql(select(AlertReview.transaction_id, AlertReview.verdict, AlertReview.was_flagged,
                                     AlertReview.reviewed_at), conn, parse_dates=["reviewed_at"]
                              ).set_index("transaction_id")
    if reviews.empty:
        raise ValueError("no verdicts yet: review alerts in the UI or run python -m app.ml.review_sim")
    feats = build_features(tx, customers).join(scores["score"].rename("forest_score"), how="inner")
    lab = labels.set_index("transaction_id")["anomaly_type"]
    return FeedbackData(
        features=feats,
        split=scores["split"].reindex(feats.index),
        flagged=scores["is_flagged"].reindex(feats.index).astype(bool),
        truth=pd.Series(feats.index.isin(lab.index).astype(int), index=feats.index),
        anomaly_type=lab.reindex(feats.index),
        reviews=reviews,
        test_start=pd.Timestamp(run["test_start"]),
        timestamps=tx.set_index("transaction_id")["timestamp"],
    )


NAMES = {
    "isolation_forest": "Isolation Forest (no labels)",
    "alerts_only": "Supervised, alert verdicts only",
    "alerts_and_audits": "Supervised, alert verdicts + random audits",
    "alerts_and_audits_no_forest": "Same, without the forest score as an input",
    "blend": "Rank blend: supervised (with audits) + forest",
}


def render(r: dict) -> str:
    pct = lambda x: "n/a" if x is None else f"{x:.1%}"  # noqa: E731
    num = lambda x: "n/a" if x is None else f"{x:.3f}"  # noqa: E731
    tv = r["training_verdicts"]
    lines = [
        "# Feedback loop: learning from analyst verdicts",
        "",
        "Generated by `python -m app.ml.feedback`. Supervised models are trained on the verdicts given before the "
        "test period (labels as analysts gave them, mistakes included) and scored once on the test months against "
        "the hidden ground truth. Settings are fixed, not tuned: " + f"`{r['model']}`.",
        "",
        f"Training verdicts: {tv['alerts_only']['verdicts']:,} on alerts "
        f"({tv['alerts_only']['fraud']:,} called fraud) and {tv['alerts_and_audits']['audits']:,} random audits. "
        f"Test: {r['test_rows']:,} purchases, {r['test_anomalies']:,} anomalies. Every ranking gets the forest's "
        f"alert budget of {r['alert_budget']:,} test alerts.",
        "",
        "## Test results",
        "",
        "| Ranking | PR-AUC | Precision | Recall |",
        "| --- | ---: | ---: | ---: |",
    ]
    for name, m in r["test"].items():
        lines.append(f"| {NAMES.get(name, name)} | {num(m['pr_auc'])} | {pct(m['precision'])} | {pct(m['recall'])} |")
    types = sorted(r["test"]["isolation_forest"]["recall_by_type"])
    lines += ["", "### Recall by pattern at the same budget", "",
              "| Ranking | " + " | ".join(f"`{t}`" for t in types) + " |",
              "| --- |" + " ---: |" * len(types)]
    for name, m in r["test"].items():
        lines.append(f"| {NAMES.get(name, name)} | " +
                     " | ".join(pct(m["recall_by_type"].get(t, {}).get("recall")) for t in types) + " |")
    lines += ["", "## Learning curve", "",
              "Test PR-AUC of the supervised model with the verdicts known on each date "
              f"(the forest scores {num(r['forest_test_pr_auc'])} throughout).", "",
              "| Verdicts up to | Alert verdicts | PR-AUC (alerts only) | Verdicts incl. audits | PR-AUC (with audits) |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for row in r["learning_curve"]:
        a, b = row["alerts_only"], row["alerts_and_audits"]
        lines.append(f"| {row['cutoff']} | {a['verdicts']:,} | {num(a['pr_auc'])} | {b['verdicts']:,} | {num(b['pr_auc'])} |")
    rob = r.get("seed_robustness")
    if rob:
        lines += ["", f"## Across {rob['seeds']} simulated analyst teams", "",
                  "The verdicts above come from one simulated team. Each team makes different mistakes and audits "
                  "different purchases, so the comparison was rerun with fresh verdicts for each (test PR-AUC).", "",
                  "| Ranking | Mean | Min | Max |", "| --- | ---: | ---: | ---: |"]
        for name, m in rob["pr_auc"].items():
            lines.append(f"| {NAMES.get(name, name)} | {m['mean']:.3f} | {m['min']:.3f} | {m['max']:.3f} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Train supervised models on analyst verdicts and compare them.")
    p.add_argument("--report", metavar="PATH", help="write a Markdown report")
    p.add_argument("--no-save", action="store_true", help="don't store the summary on the active run")
    p.add_argument("--seeds", type=int, default=5,
                   help="also rerun with this many simulated analyst teams, in memory (%(default)s; 0 to skip)")
    args = p.parse_args(argv)
    from sqlalchemy import update

    from ..db import get_engine
    from ..models import ModelRun

    engine = get_engine()
    try:
        data = load(engine)
        results = evaluate_feedback(data)
        if args.seeds > 0:
            results["seed_robustness"] = seed_robustness(data, args.seeds)
    except ValueError as exc:
        print(f"Cannot evaluate feedback: {exc}", file=sys.stderr)
        return 1
    for name, m in results["test"].items():
        print(f"  {NAMES.get(name, name):<48} PR-AUC {m['pr_auc']:.3f}  precision {m['precision']:.1%}  "
              f"recall {m['recall']:.1%}")
    if args.report:
        from pathlib import Path

        Path(args.report).write_text(render(results))
        print(f"  wrote {args.report}")
    if not args.no_save:
        with engine.begin() as conn:
            run = conn.execute(select_active_metrics()).one()
            metrics = dict(run.metrics)
            metrics["feedback"] = results
            conn.execute(update(ModelRun).where(ModelRun.run_id == run.run_id).values(metrics=metrics))
        print("  stored the summary on the active run")
    return 0


def select_active_metrics():
    from sqlalchemy import select

    from ..models import ModelRun

    return select(ModelRun.run_id, ModelRun.metrics).where(ModelRun.is_active.is_(True))


if __name__ == "__main__":
    raise SystemExit(main())
