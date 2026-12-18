"""Train the anomaly model on the loaded dataset and store its scores.

Examples::

    python -m app.ml.cli
    python -m app.ml.cli --report ../docs/model-evaluation.md --model-out artifacts/model.joblib
"""

from __future__ import annotations

import argparse
import sys

from .train import TrainingConfig, train_and_evaluate


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Train and evaluate the FinSight anomaly model.")
    p.add_argument("--seed", type=int, default=0, help="random seed for the forest")
    p.add_argument("--trees", type=int, default=300, help="number of trees")
    p.add_argument("--report", metavar="PATH", help="write a Markdown evaluation report")
    p.add_argument("--model-out", metavar="PATH", default="artifacts/anomaly_model.joblib",
                   help="where to save the fitted model (default: %(default)s)")
    p.add_argument("--threshold-policy", choices=["f1", "capacity", "cost"], default="f1",
                   help="how to choose the alert threshold on validation (default: %(default)s)")
    p.add_argument("--alerts-per-day", type=float, default=10.0,
                   help="analyst capacity for --threshold-policy capacity (default: %(default)s)")
    p.add_argument("--review-cost", type=float, default=15.0,
                   help="dollars of analyst time per alert, for --threshold-policy cost (default: %(default)s)")
    p.add_argument("--no-save", action="store_true", help="evaluate only; leave the database unchanged")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.trees < 10:
        print("--trees must be at least 10", file=sys.stderr)
        return 2

    from ..db import get_engine
    from .store import load_frames, save_run

    engine = get_engine()
    try:
        tx, customers, labels = load_frames(engine)
        result = train_and_evaluate(
            tx, customers, labels,
            TrainingConfig(n_estimators=args.trees, random_state=args.seed, threshold_policy=args.threshold_policy,
                           alerts_per_day=args.alerts_per_day, review_cost=args.review_cost),
        )
    except ValueError as exc:
        print(f"Cannot train: {exc}", file=sys.stderr)
        return 1

    test = result.metrics["test"]
    print(f"Run {result.run_id}: params {result.params}")
    for name in ("isolation_forest", "context_free_forest", "rules_baseline"):
        t = test[name]
        print(f"  test {name:<20} PR-AUC {t['pr_auc']:.3f}  precision {t['precision']:.1%}  "
              f"recall {t['recall']:.1%}  alerts {t['flagged']:,}")

    tp = result.metrics["threshold_policy"]
    print(f"  threshold policy {tp['policy']}: {result.model.threshold:.4f}")
    for o in tp["options"]:
        t = o["test"]
        print(f"    {o['policy']:<9} test: {t['alerts_per_day']:.1f} alerts/day  precision {t['precision']:.1%}  "
              f"recall {t['recall']:.1%}  cost ${t['cost']:,.0f}")

    if args.report:
        from .report import write_report

        print(f"  wrote {write_report(result, args.report)}")
    if not args.no_save:
        result.model.run_id = result.run_id
        print(f"  saved model to {result.model.save(args.model_out)}")
        print(f"  stored {save_run(result, engine):,} scores in the database")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
