"""Persisting a generated dataset to CSV files or to the database."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine

from ..db import init_db, reset_db
from .generator import SyntheticDataset

_MAX_PARAMS = 30_000
TABLE_ORDER = ("customers", "merchants", "transactions", "anomaly_labels")


def _frames(ds: SyntheticDataset) -> dict:
    return {
        "customers": ds.customers,
        "merchants": ds.merchants,
        "transactions": ds.transactions,
        "anomaly_labels": ds.labels,
    }


def write_csv(ds: SyntheticDataset, out_dir: str | Path) -> list[Path]:
    """Write one CSV per table into ``out_dir`` and return the paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, df in _frames(ds).items():
        path = out / f"{name}.csv"
        df.to_csv(path, index=False)
        paths.append(path)
    return paths


def load_to_db(ds: SyntheticDataset, engine: Engine, replace: bool = True) -> dict[str, int]:
    """Insert the dataset. With ``replace`` the FinSight tables are recreated first.

    Returns the number of rows written per table.
    """
    from .. import models  # noqa: F401  (register tables)

    if replace:
        reset_db(engine)
    else:
        init_db(engine)
    counts = {}
    frames = _frames(ds)
    with engine.begin() as conn:
        for name in TABLE_ORDER:
            df = frames[name]
            # Multi-row INSERTs are much faster than one statement per row; keep
            # the bound-parameter count under SQLite's and Postgres' limits.
            chunksize = max(1, _MAX_PARAMS // max(len(df.columns), 1))
            df.to_sql(name, conn, if_exists="append", index=False, chunksize=chunksize, method="multi")
            counts[name] = len(df)
    if engine.dialect.name == "postgresql":
        # VACUUM ANALYZE straight after the bulk load. ANALYZE refreshes the
        # planner's statistics; VACUUM also merges the GIN "pending list" that
        # fast inserts leave behind. Without it the planner prices the trigram
        # indexes as expensive and falls back to scanning the whole table
        # (measured: ~120 ms per search instead of ~4 ms).
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql("VACUUM ANALYZE")
    return counts
