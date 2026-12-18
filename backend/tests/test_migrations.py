"""Alembic migrations: they build exactly the schema the models describe,
they can be undone, and pre-Alembic databases are adopted without data loss."""

from __future__ import annotations

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app import models  # noqa: F401
from app.db import Base, _alembic_config, migrate

from .conftest import memory_engine


def test_migrations_match_the_models():
    engine = memory_engine()
    migrate(engine)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == []


def test_migrate_is_idempotent_and_reversible():
    engine = memory_engine()
    migrate(engine)
    migrate(engine)  # second run is a no-op
    with engine.begin() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0003"
        command.downgrade(_alembic_config(conn), "base")
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}


def test_a_pre_alembic_database_is_stamped_and_upgraded():
    engine = memory_engine()
    Base.metadata.create_all(engine, tables=[Base.metadata.tables[t] for t in
                                              ("customers", "merchants", "transactions")])
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO customers VALUES ('C1','student','Toronto','ON','CA',1,1,'2025-01-01')"))
    # The real old schema had every baseline table; mimic the ones it would have.
    Base.metadata.create_all(engine, tables=[Base.metadata.tables[t] for t in
                                              ("anomaly_labels", "model_runs", "anomaly_scores")])
    migrate(engine)
    tables = set(inspect(engine).get_table_names())
    assert {"alert_reviews", "monitoring_reports", "alembic_version"} <= tables
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM customers")).scalar() == 1
