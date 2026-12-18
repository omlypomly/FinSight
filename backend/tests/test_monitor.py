"""Model monitoring: PSI, monthly drift, the rolling backtest and the stress test."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.ml import monitor
from app.ml.monitor import psi, status
from app.ml.store import load_frames, save_run
from app.ml.train import train_and_evaluate
from app.synthetic.io import load_to_db

from .conftest import make_client, memory_engine
from .test_ml import FAST


def test_psi_basics():
    rng = np.random.default_rng(0)
    a = rng.normal(size=20_000)
    assert psi(a, rng.normal(size=20_000)) < 0.01           # same distribution
    assert 0.1 < psi(a, rng.normal(0.5, 1, 20_000)) < 0.5   # half a standard deviation
    assert psi(a, rng.normal(3, 1, 20_000)) > 1             # far away
    # 0/1 flags use one bin per value, not deciles.
    flags = (rng.random(10_000) < 0.1).astype(float)
    assert psi(flags, flags) == pytest.approx(0, abs=1e-12)
    assert psi(flags, (rng.random(10_000) < 0.4).astype(float)) > 0.25
    # Values never seen in training land in their own bin.
    assert psi(np.zeros(100), np.ones(100)) > 1
    assert np.isnan(psi(np.array([]), a))
    assert [status(x) for x in (0.05, 0.2, 0.3, float("nan"))] == ["stable", "watch", "shift", "n/a"]


@pytest.fixture(scope="module")
def engine_and_model(dataset, tmp_path_factory):
    engine = memory_engine()
    load_to_db(dataset, engine)
    tx, customers, labels = load_frames(engine)
    result = train_and_evaluate(tx, customers, labels, FAST)
    save_run(result, engine)
    path = tmp_path_factory.mktemp("m") / "model.joblib"
    result.model.save(path)
    return engine, path


def test_run_monitoring_end_to_end(engine_and_model):
    engine, path = engine_and_model
    r = monitor.run_monitoring(engine, str(path))
    months = [m["month"] for m in r["drift"]]
    assert months == sorted(months) and len(months) == 3
    assert all(set(m["feature_psi"]) == set(r["drift"][0]["feature_psi"]) for m in r["drift"])
    assert r["backtest"], "expected at least one backtest month"
    for b in r["backtest"]:
        assert b["trained_through"] < b["month"] + "-01"
    cents = next(s for s in r["stress"] if s["factor"] == 100.0)
    # The monitor must notice a units bug: big score drift and many more alerts.
    assert cents["shocked"]["score_psi"] > 0.25
    assert cents["shocked"]["alert_rate"] > 2 * cents["normal"]["alert_rate"]
    assert cents["shocked"]["top_features"][0]["name"] in {"log_amount", "amount_vs_customer", "amount_vs_category"}
    assert "## Rolling backtest" in monitor.render(r)


def test_monitor_refuses_a_model_file_from_another_run(engine_and_model, tmp_path):
    engine, path = engine_and_model
    from app.ml.model import AnomalyModel

    other = AnomalyModel.load(path)
    other.run_id = "someone-else"
    other.save(tmp_path / "other.joblib")
    with pytest.raises(ValueError, match="active run"):
        monitor.run_monitoring(engine, str(tmp_path / "other.joblib"))


def test_monitoring_endpoint(engine_and_model, monkeypatch):
    engine, path = engine_and_model
    with make_client(engine) as c:
        assert c.get("/api/monitoring").status_code == 404
        monkeypatch.setattr(monitor, "get_engine", lambda: engine, raising=False)
        import app.db as db

        monkeypatch.setattr(db, "get_engine", lambda: engine)
        assert monitor.main(["--model", str(path)]) == 0
        body = c.get("/api/monitoring").json()
        assert body["drift"] and body["stress"] and "created_at" in body
        text = c.get("/api/monitoring").text
        assert "NaN" not in text and "card_testing" not in text
