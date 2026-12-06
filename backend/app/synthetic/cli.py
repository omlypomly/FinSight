"""Command-line entry point.

Examples::

    python -m app.synthetic.cli --csv ../data/synthetic
    python -m app.synthetic.cli --customers 500 --start 2025-07-01 --end 2026-06-30 --load-db
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from pydantic import ValidationError

from .generator import GeneratorConfig, generate_dataset
from .io import load_to_db, write_csv


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    defaults = GeneratorConfig()
    p = argparse.ArgumentParser(description="Generate the FinSight synthetic transaction dataset.")
    p.add_argument("--customers", type=int, default=defaults.n_customers)
    p.add_argument("--start", type=date.fromisoformat, default=defaults.start_date)
    p.add_argument("--end", type=date.fromisoformat, default=defaults.end_date)
    p.add_argument("--seed", type=int, default=defaults.seed)
    p.add_argument("--anomaly-rate", type=float, default=defaults.anomaly_rate)
    p.add_argument("--csv", metavar="DIR", help="write CSV files into DIR")
    p.add_argument("--load-db", action="store_true", help="load into DATABASE_URL (replaces tables)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.csv and not args.load_db:
        print("Nothing to do: pass --csv DIR and/or --load-db", file=sys.stderr)
        return 2
    try:
        cfg = GeneratorConfig(
            n_customers=args.customers,
            start_date=args.start,
            end_date=args.end,
            seed=args.seed,
            anomaly_rate=args.anomaly_rate,
        )
    except ValidationError as exc:
        print(f"Invalid configuration:\n{exc}", file=sys.stderr)
        return 2

    ds = generate_dataset(cfg)
    n_tx, n_lab = len(ds.transactions), len(ds.labels)
    print(f"Generated {n_tx:,} transactions for {len(ds.customers):,} customers "
          f"({n_lab:,} labelled anomalous, {n_lab / max(n_tx, 1):.2%}).")

    if args.csv:
        for path in write_csv(ds, args.csv):
            print(f"  wrote {path}")
    if args.load_db:
        from ..db import get_engine

        counts = load_to_db(ds, get_engine())
        print("  loaded " + ", ".join(f"{k}={v:,}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
