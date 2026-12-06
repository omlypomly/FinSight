"""Reading training data from, and writing model results to, the database."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import Engine, delete, inspect, select, text, update

from ..db import init_db
from ..models import AnomalyLabel, AnomalyScore, Customer, ModelRun, Transaction
from .train import TrainingResult

_BATCH = 5_000


def load_frames(engine: Engine) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Transactions and customers for the features; labels for evaluation only."""
    with engine.connect() as conn:
        tx = pd.read_sql(select(Transaction.__table__), conn, parse_dates=["timestamp"])
        customers = pd.read_sql(select(Customer.customer_id, Customer.home_country), conn)
        labels = pd.read_sql(select(AnomalyLabel.__table__), conn)
    if tx.empty:
        raise ValueError("the transactions table is empty: load a dataset first")
    tx["amount"] = tx["amount"].astype(float)
    return tx, customers, labels


def _add_missing_columns(engine: Engine) -> None:
    """Add ``anomaly_scores.contributions`` to databases created before it existed.

    ``create_all`` creates missing tables but never alters existing ones. This
    one nullable column doesn't justify a migration tool yet; a second schema
    change should move to Alembic (see the README's limitations).
    """
    cols = {c["name"] for c in inspect(engine).get_columns("anomaly_scores")}
    if "contributions" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE anomaly_scores ADD COLUMN contributions JSON"))


def save_run(result: TrainingResult, engine: Engine) -> int:
    """Store the run, make it the active one, and replace all stored scores.

    Old runs stay in ``model_runs`` as history; only the active run has
    scores, so the explorer never mixes two models' outputs.
    """
    init_db(engine)  # creates model_runs / anomaly_scores if this database predates them
    _add_missing_columns(engine)
    features = result.features.round(4)
    contrib: dict[str, dict] = {}
    if result.explanations is not None:
        contrib = result.explanations.contributions.round(5).to_dict(orient="index")
    sc = result.scores
    rows = [
        {
            "transaction_id": tid,
            "run_id": result.run_id,
            "score": float(score),
            "percentile": round(float(pct), 3),
            "is_flagged": bool(flag),
            "split": part,
            "features": feats,
            "contributions": contrib.get(tid),
        }
        for tid, score, pct, flag, part, feats in zip(
            sc.index, sc["score"], sc["percentile"], sc["is_flagged"], sc["split"],
            features.to_dict(orient="records"), strict=True,
        )
    ]
    with engine.begin() as conn:
        conn.execute(delete(AnomalyScore))
        conn.execute(update(ModelRun).values(is_active=False))
        conn.execute(
            ModelRun.__table__.insert().values(
                run_id=result.run_id,
                created_at=result.created_at,
                model_type="isolation_forest",
                is_active=True,
                threshold=float(result.model.threshold),
                params=result.params,
                feature_columns=list(result.model.feature_columns),
                split=result.split.to_dict(),
                metrics=result.metrics,
            )
        )
        for i in range(0, len(rows), _BATCH):
            conn.execute(AnomalyScore.__table__.insert(), rows[i : i + _BATCH])
    if engine.dialect.name == "postgresql":
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql("VACUUM ANALYZE anomaly_scores")
    return len(rows)
