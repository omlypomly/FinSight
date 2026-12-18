"""One command from an empty database to a fully working FinSight.

Used by docker compose's ``seed`` service, and safe to run any number of
times: each step runs only if its output is missing.

1. Migrate the schema (Alembic).
2. Generate and load the synthetic dataset, if ``transactions`` is empty.
3. Train the model, if there is no active run or its model file is missing
   or belongs to another run.
4. Simulate analyst verdicts, if there are none.
5. Evaluate the feedback loop and run monitoring, if the active run lacks them.

Run::

    python -m app.bootstrap            # the defaults: 500 customers, Jan to Jun 2026
    python -m app.bootstrap --customers 100   # smaller and faster (about a minute)
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from sqlalchemy import func, select


def _step(msg: str) -> float:
    print(f"==> {msg}", flush=True)
    return time.perf_counter()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Bring a FinSight database up from empty, skipping finished steps.")
    p.add_argument("--customers", type=int, default=500, help="customers to generate on first run (%(default)s)")
    p.add_argument("--trees", type=int, default=300, help="trees in the forest (%(default)s)")
    args = p.parse_args(argv)

    from .config import get_settings
    from .db import get_engine, migrate
    from .ml.model import AnomalyModel
    from .models import AlertReview, ModelRun, MonitoringReport, Transaction

    engine = get_engine()
    model_path = get_settings().model_path

    t = _step("migrating the schema")
    migrate(engine)
    with engine.connect() as conn:
        n_tx = conn.scalar(select(func.count()).select_from(Transaction))
    print(f"    done in {time.perf_counter() - t:.1f}s")

    if not n_tx:
        t = _step(f"generating and loading the synthetic dataset ({args.customers} customers)")
        from .synthetic.cli import main as synth

        if synth(["--customers", str(args.customers), "--load-db"]) != 0:
            return 1
        print(f"    done in {time.perf_counter() - t:.1f}s")

    with engine.connect() as conn:
        run_id = conn.scalar(select(ModelRun.run_id).where(ModelRun.is_active.is_(True)))
    file_ok = False
    if run_id and Path(model_path).exists():
        file_ok = AnomalyModel.load(model_path).run_id == run_id
    if not file_ok:
        t = _step("training the anomaly model")
        from .ml.cli import main as train

        if train(["--trees", str(args.trees), "--model-out", model_path]) != 0:
            return 1
        print(f"    done in {time.perf_counter() - t:.1f}s")

    with engine.connect() as conn:
        n_reviews = conn.scalar(select(func.count()).select_from(AlertReview))
    if not n_reviews:
        t = _step("simulating analyst verdicts")
        from .ml.review_sim import main as sim

        if sim([]) != 0:
            return 1
        print(f"    done in {time.perf_counter() - t:.1f}s")

    with engine.connect() as conn:
        metrics = conn.scalar(select(ModelRun.metrics).where(ModelRun.is_active.is_(True))) or {}
        has_monitoring = conn.scalar(
            select(func.count()).select_from(MonitoringReport)
            .join(ModelRun, ModelRun.run_id == MonitoringReport.run_id).where(ModelRun.is_active.is_(True)))
    if "feedback" not in metrics:
        t = _step("evaluating the feedback loop")
        from .ml.feedback import main as fb

        if fb([]) != 0:
            return 1
        print(f"    done in {time.perf_counter() - t:.1f}s")
    if not has_monitoring:
        t = _step("running drift monitoring and the backtest")
        from .ml.monitor import main as mon

        if mon(["--model", model_path]) != 0:
            return 1
        print(f"    done in {time.perf_counter() - t:.1f}s")
    print("==> FinSight is ready.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
