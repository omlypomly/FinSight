"""Model monitoring: is the world still the one the model was trained on?

A fraud model is trained once on a fixed window, then used for months while
spending habits, prices and fraud tactics shift. Banks' model-risk rules
(in Canada, OSFI's guideline E-23 on model risk management) expect every
model in use to be monitored against the data it was built on. This module
does three things:

1. **Drift (no labels needed).** For each calendar month, compare the
   distribution of the anomaly score and of every feature with the training
   period, using the **Population Stability Index**:

   ``PSI = sum over bins of (actual% - expected%) x ln(actual% / expected%)``

   with bins cut at the training deciles. The usual reading: below 0.1
   stable, 0.1 to 0.25 worth a look, above 0.25 a significant shift.
   The monthly alert rate is tracked too, because it is what analysts feel.

2. **Backtest (needs labels).** A rolling-origin backtest refits the forest
   at the start of each month on everything before it, sets the threshold on
   the month before (best F1), and scores the month once. Next to it, the
   frozen live model scored on the same months shows whether retraining
   actually helps.

3. **A stress test.** The synthetic data is stationary by construction, so
   real drift never appears in it. To check that the monitor would notice,
   every amount from the first test day on is raised by 30% (sudden
   inflation, or a currency mix-up upstream), features are rebuilt, and the
   frozen model is scored again.

Run::

    python -m app.ml.monitor --report ../docs/monitoring.md

The result is stored in ``monitoring_reports`` for the Model lab.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .evaluate import best_f1_threshold, classification_metrics
from .features import FEATURE_COLUMNS, build_features
from .model import AnomalyModel

PSI_WATCH = 0.1
PSI_ACTION = 0.25
EPS = 1e-4
# Two what-ifs from the first test day on: realistic inflation, and an upstream
# bug that sends amounts in cents (a classic data-pipeline failure).
STRESS_SCENARIOS = (("Inflation: every amount +30%", 1.3), ("Pipeline bug: amounts sent in cents", 100.0))


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index of ``actual`` against ``expected``.

    Continuous values are cut at the expected deciles. Features with only a
    handful of distinct values (0/1 flags, small counts) use one bin per value,
    since deciles of a 0/1 flag are meaningless.
    """
    e = np.asarray(expected, dtype=float)
    a = np.asarray(actual, dtype=float)
    if not len(e) or not len(a):
        return float("nan")
    values = np.unique(e)
    if len(values) <= bins:
        # One bin per training value; anything unseen lands in an extra bin.
        e_share = np.array([(e == v).mean() for v in values] + [0.0])
        a_share = np.array([(a == v).mean() for v in values] + [(~np.isin(a, values)).mean()])
    else:
        edges = np.unique(np.quantile(e, np.linspace(0, 1, bins + 1)[1:-1]))
        e_share = np.bincount(np.searchsorted(edges, e, side="right"), minlength=len(edges) + 1) / len(e)
        a_share = np.bincount(np.searchsorted(edges, a, side="right"), minlength=len(edges) + 1) / len(a)
    e_share = np.clip(e_share, EPS, None)
    a_share = np.clip(a_share, EPS, None)
    return float(np.sum((a_share - e_share) * np.log(a_share / e_share)))


def status(value: float) -> str:
    if not np.isfinite(value):
        return "n/a"
    return "stable" if value < PSI_WATCH else "watch" if value < PSI_ACTION else "shift"


def monthly_drift(features: pd.DataFrame, scores: np.ndarray, flagged: np.ndarray, timestamps: pd.Series,
                  reference: np.ndarray, columns: tuple[str, ...] = FEATURE_COLUMNS) -> list[dict]:
    """PSI of the score and every feature, per calendar month, against the reference rows."""
    month = pd.to_datetime(timestamps).dt.to_period("M").astype(str).to_numpy()
    ref_feats = features.loc[reference]
    ref_scores = scores[reference]
    out = []
    for m in sorted(set(month)):
        mask = month == m
        feats = {c: psi(ref_feats[c].to_numpy(), features.loc[mask, c].to_numpy()) for c in columns}
        top = sorted(feats.items(), key=lambda kv: kv[1], reverse=True)[:3]
        score_psi = psi(ref_scores, scores[mask])
        out.append({
            "month": m,
            "n": int(mask.sum()),
            "alert_rate": float(flagged[mask].mean()),
            "mean_score": float(scores[mask].mean()),
            "score_psi": score_psi,
            "feature_psi": {k: round(v, 5) for k, v in feats.items()},
            "top_features": [{"name": k, "psi": v} for k, v in top],
            "status": status(score_psi),
            "feature_status": status(top[0][1]) if top else "n/a",
        })
    return out


def backtest(features: pd.DataFrame, y: np.ndarray, timestamps: pd.Series, train_start: pd.Timestamp,
             frozen: AnomalyModel, params: dict, columns: tuple[str, ...], min_train_days: int = 14) -> list[dict]:
    """Rolling-origin backtest: refit monthly, threshold on the previous month, score the month once."""
    ts = pd.to_datetime(timestamps).to_numpy()
    months = pd.period_range(pd.Timestamp(ts.min()), pd.Timestamp(ts.max()), freq="M")
    frozen_scores = frozen.score(features)
    rows = []
    for m in months:
        start = m.start_time
        prev = (m - 1).start_time
        if prev - train_start < pd.Timedelta(days=min_train_days):
            continue
        fit_mask = (ts >= np.datetime64(train_start)) & (ts < np.datetime64(prev))
        tune_mask = (ts >= np.datetime64(prev)) & (ts < np.datetime64(start))
        eval_mask = (ts >= np.datetime64(start)) & (ts < np.datetime64(m.end_time))
        if fit_mask.sum() < 100 or y[tune_mask].sum() == 0 or not eval_mask.any() or y[eval_mask].sum() == 0:
            continue
        model = AnomalyModel.fit(features[fit_mask], columns=columns, **params)
        tune = model.score(features[tune_mask])
        thr = best_f1_threshold(y[tune_mask], tune)
        s = model.score(features[eval_mask])
        fresh = classification_metrics(y[eval_mask], s, thr)
        old = classification_metrics(y[eval_mask], frozen_scores[eval_mask], frozen.threshold)
        rows.append({
            "month": str(m),
            "trained_through": (prev - pd.Timedelta(days=1)).date().isoformat(),
            "retrained": {k: fresh[k] for k in ("pr_auc", "precision", "recall", "flagged")},
            "frozen": {k: old[k] for k in ("pr_auc", "precision", "recall", "flagged")},
            "anomalies": int(y[eval_mask].sum()),
        })
    return rows


def stress_test(tx: pd.DataFrame, customers: pd.DataFrame, y_index: pd.Index, frozen: AnomalyModel,
                test_start: pd.Timestamp, reference: pd.Index, factor: float,
                before: pd.DataFrame | None = None) -> dict:
    """Multiply every amount from ``test_start`` on by ``factor``; how do drift and the model react?"""
    shocked = tx.copy()
    later = pd.to_datetime(shocked["timestamp"]) >= test_start
    shocked.loc[later, "amount"] = (shocked.loc[later, "amount"].astype(float) * factor).round(2)
    before = build_features(tx, customers) if before is None else before
    after = build_features(shocked, customers)
    test_ids = after.index[pd.to_datetime(tx.set_index("transaction_id").loc[after.index, "timestamp"]) >= test_start]
    y = np.asarray(test_ids.isin(y_index), dtype=int)
    out = {"factor": factor, "from": test_start.date().isoformat()}
    for name, feats in (("normal", before), ("shocked", after)):
        s_test = frozen.score(feats.loc[test_ids])
        ref = feats.loc[reference]
        drift = {c: psi(ref[c].to_numpy(), feats.loc[test_ids, c].to_numpy()) for c in frozen.feature_columns}
        m = classification_metrics(y, s_test, frozen.threshold)
        out[name] = {
            "score_psi": psi(frozen.score(ref), s_test),
            "top_features": [{"name": k, "psi": v} for k, v in sorted(drift.items(), key=lambda kv: kv[1], reverse=True)[:3]],
            "alert_rate": float((s_test >= frozen.threshold).mean()),
            "pr_auc": m["pr_auc"],
            "precision": m["precision"],
            "recall": m["recall"],
        }
    return out


def run_monitoring(engine, model_path: str) -> dict:
    from sqlalchemy import select

    from ..models import AnomalyScore, ModelRun
    from .store import load_frames

    tx, customers, labels = load_frames(engine)
    with engine.connect() as conn:
        run = conn.execute(select(ModelRun.run_id, ModelRun.params, ModelRun.split, ModelRun.feature_columns)
                           .where(ModelRun.is_active.is_(True))).one_or_none()
        if run is None:
            raise ValueError("no trained model: run python -m app.ml.cli first")
        stored = pd.read_sql(select(AnomalyScore.transaction_id, AnomalyScore.score, AnomalyScore.is_flagged,
                                    AnomalyScore.split), conn).set_index("transaction_id")
    frozen = AnomalyModel.load(model_path)
    if getattr(frozen, "run_id", None) not in (None, run.run_id):
        raise ValueError(f"{model_path} holds run {frozen.run_id}, but the active run is {run.run_id}: retrain")
    feats = build_features(tx, customers)
    stored = stored.reindex(feats.index)
    ts = tx.set_index("transaction_id").loc[feats.index, "timestamp"]
    reference = (stored["split"] == "train").to_numpy()
    y = np.asarray(feats.index.isin(set(labels["transaction_id"])), dtype=int)
    params = {k: v for k, v in run.params.items() if k in ("n_estimators", "max_samples", "max_features", "random_state")}
    split = {k: pd.Timestamp(v) for k, v in run.split.items()}
    return {
        "run_id": run.run_id,
        "reference": f"training period ({split['train_start'].date()} to {split['validation_start'].date()})",
        "thresholds": {"watch": PSI_WATCH, "action": PSI_ACTION},
        "drift": monthly_drift(feats, stored["score"].to_numpy(), stored["is_flagged"].to_numpy(dtype=bool),
                               ts, reference, tuple(run.feature_columns)),
        "backtest": backtest(feats, y, ts, split["train_start"], frozen, params, tuple(run.feature_columns)),
        "stress": [
            {"name": name, **stress_test(tx, customers, pd.Index(labels["transaction_id"]), frozen,
                                         split["test_start"], feats.index[reference], factor, before=feats)}
            for name, factor in STRESS_SCENARIOS
        ],
    }


def render(r: dict) -> str:
    pct = lambda x: "n/a" if x is None else f"{x:.1%}"  # noqa: E731
    num = lambda x: "n/a" if x is None else f"{x:.3f}"  # noqa: E731
    lines = [
        "# Model monitoring",
        "",
        f"Generated by `python -m app.ml.monitor` for run `{r['run_id']}`. Reference: the {r['reference']}. "
        f"PSI below {r['thresholds']['watch']} is stable, up to {r['thresholds']['action']} worth watching, "
        "above that a significant shift.",
        "",
        "## Drift by month (no labels needed)",
        "",
        "| Month | Purchases | Alert rate | Score PSI | Score | Most-shifted features (PSI) | Features |",
        "| --- | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for m in r["drift"]:
        top = ", ".join(f"`{f['name']}` {f['psi']:.3f}" for f in m["top_features"])
        lines.append(f"| {m['month']} | {m['n']:,} | {pct(m['alert_rate'])} | {m['score_psi']:.3f} | {m['status']} | "
                     f"{top} | {m['feature_status']} |")
    lines += ["", "January's features come from very short customer histories (the warm-up), so they differ from "
              "the training period even though nothing changed in the world. The same effect runs the other way "
              "later: as customers build up history, fewer purchases are at a new merchant, so `merchant_is_new` "
              "drifts steadily. That is drift caused by the features themselves, not by the customers, and it is "
              "a reason to retrain on a schedule even when the score looks stable.", "",
              "## Rolling backtest", "",
              "Each month: refit on everything before the previous month, set the threshold on the previous month, "
              "score the month once. The frozen model is the live one, trained once.", "",
              "| Month | Trained through | Anomalies | Retrained PR-AUC | Precision | Recall | Frozen PR-AUC | Precision | Recall |",
              "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for b in r["backtest"]:
        f, o = b["retrained"], b["frozen"]
        lines.append(f"| {b['month']} | {b['trained_through']} | {b['anomalies']} | {num(f['pr_auc'])} | "
                     f"{pct(f['precision'])} | {pct(f['recall'])} | {num(o['pr_auc'])} | {pct(o['precision'])} | "
                     f"{pct(o['recall'])} |")
    lines += ["", "Months up to the live model's validation month overlap its training or tuning data, so only "
              "the test months are a fair comparison for the frozen model."]
    for sc in r["stress"]:
        lines += ["", f"## Stress test: {sc['name']} (amounts x{sc['factor']:g} from {sc['from']})", "",
                  "| Test months | Score PSI | Most-shifted features (PSI) | Alert rate | PR-AUC | Precision | Recall |",
                  "| --- | ---: | --- | ---: | ---: | ---: | ---: |"]
        for name, label in (("normal", "As generated"), ("shocked", "Changed")):
            x = sc[name]
            top = ", ".join(f"`{f['name']}` {f['psi']:.3f}" for f in x["top_features"])
            lines.append(f"| {label} | {x['score_psi']:.3f} | {top} | {pct(x['alert_rate'])} | {num(x['pr_auc'])} | "
                         f"{pct(x['precision'])} | {pct(x['recall'])} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Drift, backtest and stress test for the active model.")
    p.add_argument("--model", default="artifacts/anomaly_model.joblib", help="the active model file (%(default)s)")
    p.add_argument("--report", metavar="PATH", help="write a Markdown report")
    p.add_argument("--no-save", action="store_true", help="don't store the result in the database")
    args = p.parse_args(argv)
    from ..db import get_engine, init_db
    from ..models import MonitoringReport

    engine = get_engine()
    try:
        result = run_monitoring(engine, args.model)
    except (ValueError, FileNotFoundError) as exc:
        print(f"Cannot monitor: {exc}", file=sys.stderr)
        return 1
    for m in result["drift"]:
        print(f"  {m['month']}  score PSI {m['score_psi']:.3f}  alert rate {m['alert_rate']:.2%}  {m['status']}")
    if args.report:
        from pathlib import Path

        Path(args.report).write_text(render(result))
        print(f"  wrote {args.report}")
    if not args.no_save:
        init_db(engine)
        with engine.begin() as conn:
            conn.execute(MonitoringReport.__table__.insert().values(
                run_id=result["run_id"], created_at=datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0),
                payload=_jsonable(result)))
        print("  stored the report in monitoring_reports")
    return 0


def _jsonable(obj):
    """NaN isn't valid JSON; store it as null."""
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, float) and not np.isfinite(obj):
        return None
    return obj


if __name__ == "__main__":
    raise SystemExit(main())
