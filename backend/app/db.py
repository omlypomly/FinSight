"""Database engine and session handling (SQLAlchemy 2.0 style)."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    session = sessionmaker(bind=get_engine(), expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


MIGRATIONS = Path(__file__).resolve().parent / "migrations"
BASELINE_REVISION = "0001"


def _alembic_config(connection) -> "AlembicConfig":
    from alembic.config import Config as AlembicConfig

    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.attributes["connection"] = connection
    return cfg


def migrate(engine: Engine | None = None) -> None:
    """Bring the schema up to date with Alembic (``upgrade head``).

    Databases created before Alembic was added (by ``create_all``) have the
    tables but no ``alembic_version`` row. They are *stamped* at the baseline
    revision first, so Alembic knows the baseline tables already exist and
    only runs the later migrations.
    """
    from alembic import command

    engine = engine or get_engine()
    with engine.begin() as conn:
        tables = set(inspect(conn).get_table_names())
        cfg = _alembic_config(conn)
        if "transactions" in tables and "alembic_version" not in tables:
            cols = {c["name"] for c in inspect(conn).get_columns("anomaly_scores")} if "anomaly_scores" in tables else None
            if cols is not None and "contributions" not in cols:
                # The one change made before Alembic existed (milestone 4).
                conn.execute(text("ALTER TABLE anomaly_scores ADD COLUMN contributions JSON"))
            command.stamp(cfg, BASELINE_REVISION)
        command.upgrade(cfg, "head")


def init_db(engine: Engine | None = None) -> None:
    """Create or upgrade every table. Kept as the name the rest of the code uses."""
    migrate(engine)


def reset_db(engine: Engine | None = None) -> None:
    """Drop every FinSight table (and Alembic's bookkeeping), then migrate from scratch."""
    from . import models  # noqa: F401  (registers the tables on Base.metadata)

    engine = engine or get_engine()
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    migrate(engine)
