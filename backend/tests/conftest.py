from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_session
from app.main import create_app
from app.synthetic import GeneratorConfig, generate_dataset
from app.synthetic.io import load_to_db

SMALL = GeneratorConfig(
    n_customers=40, start_date=date(2026, 1, 1), end_date=date(2026, 3, 31), seed=7, anomaly_rate=0.02
)


@pytest.fixture(scope="session")
def dataset():
    return generate_dataset(SMALL)


@pytest.fixture(scope="session")
def engine(dataset):
    eng = memory_engine()
    load_to_db(dataset, eng)
    return eng


def memory_engine():
    # In-memory SQLite shared across threads so tests need no Postgres server.
    return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


def make_client(engine) -> TestClient:
    app = create_app()
    Session = sessionmaker(bind=engine)

    def _session():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_session] = _session
    return TestClient(app)


@pytest.fixture()
def client(engine):
    with make_client(engine) as c:
        yield c
