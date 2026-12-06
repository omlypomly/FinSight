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
            tx, customers, labels, TrainingConfig(n_estimators=args.trees, random_state=args.seed)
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

    if args.report:
        from .report import write_report

        print(f"  wrote {write_report(result, args.report)}")
    if not args.no_save:
        print(f"  saved model to {result.model.save(args.model_out)}")
        print(f"  stored {save_run(result, engine):,} scores in the database")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
