"""Alembic environment.

Migrations run in two ways:

* ``alembic upgrade head`` from ``backend/`` (uses ``alembic.ini`` and
  ``DATABASE_URL``), and
* :func:`app.db.migrate`, which the loader, the trainer and the API's
  start-up call with an open connection (``config.attributes["connection"]``).
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine

from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.config import get_settings
from app.db import Base

target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",  # SQLite can't ALTER most things
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    _run(connection)
else:
    engine = create_engine(get_settings().database_url)
    with engine.connect() as conn:
        _run(conn)
        conn.commit()
