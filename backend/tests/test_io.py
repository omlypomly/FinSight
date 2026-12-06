import pandas as pd
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.models import AnomalyLabel, Transaction
from app.synthetic import cli
from app.synthetic.io import load_to_db, write_csv


def test_write_csv_round_trip(dataset, tmp_path):
    paths = write_csv(dataset, tmp_path)
    assert {p.name for p in paths} == {
        "customers.csv", "merchants.csv", "transactions.csv", "anomaly_labels.csv"
    }
    tx = pd.read_csv(tmp_path / "transactions.csv")
    assert len(tx) == len(dataset.transactions)


def test_load_to_db_counts(dataset, engine):
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(Transaction)) == len(dataset.transactions)
        assert s.scalar(select(func.count()).select_from(AnomalyLabel)) == len(dataset.labels)


def test_load_replaces_existing_rows(dataset):
    eng = create_engine("sqlite://")
    load_to_db(dataset, eng)
    counts = load_to_db(dataset, eng)  # second load must not duplicate
    with Session(eng) as s:
        assert s.scalar(select(func.count()).select_from(Transaction)) == counts["transactions"]


def test_cli_writes_csv(tmp_path, capsys):
    code = cli.main(["--customers", "3", "--start", "2026-01-01", "--end", "2026-01-31",
                     "--csv", str(tmp_path)])
    assert code == 0
    assert (tmp_path / "transactions.csv").exists()
    assert "Generated" in capsys.readouterr().out


def test_cli_requires_an_output(capsys):
    assert cli.main([]) == 2


def test_cli_rejects_invalid_config(tmp_path, capsys):
    code = cli.main(["--customers", "0", "--csv", str(tmp_path)])
    assert code == 2
    assert "Invalid configuration" in capsys.readouterr().err
