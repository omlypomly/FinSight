"""Real-time scoring: parity with batch scores, explanations, validation and errors."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.config import get_settings
from app.ml.store import load_frames, save_run
from app.ml.train import train_and_evaluate
from app.synthetic.io import load_to_db

from .conftest import make_client, memory_engine
from .test_ml import FAST


@pytest.fixture(scope="module")
def setup(dataset, tmp_path_factory):
    engine = memory_engine()
    load_to_db(dataset, engine)
    tx, customers, labels = load_frames(engine)
    result = train_and_evaluate(tx, customers, labels, FAST)
    save_run(result, engine)
    path = tmp_path_factory.mktemp("rt") / "model.joblib"
    result.model.save(path)
    return engine, path, result


@pytest.fixture()
def client(setup, monkeypatch):
    engine, path, _ = setup
    monkeypatch.setenv("MODEL_PATH", str(path))
    get_settings.cache_clear()
    with make_client(engine) as c:
        yield c
    get_settings.cache_clear()


def _payload(row, **over):
    body = {"customer_id": row["customer_id"], "merchant_id": row["merchant_id"], "amount": f"{row['amount']:.2f}",
            "timestamp": row["timestamp"].isoformat(), "channel": row["channel"], "country": row["country"]}
    return {**body, **over}


def test_realtime_scores_match_batch_scores(setup, client, dataset):
    """No training/serving skew: a stored purchase scored live gets its batch score."""
    _, _, result = setup
    tx = dataset.transactions.set_index("transaction_id")
    debits = tx[(tx["direction"] == "debit") & tx["channel"].isin(["online", "in_store"])]
    sample = debits.sample(25, random_state=1)
    # Plus the highest-scoring purchases, which exercise the explanations.
    top = result.scores.loc[result.scores.index.isin(debits.index)].nlargest(5, "score").index
    for tid in list(sample.index) + list(top):
        row = debits.loc[tid]
        # A purchase at exactly the same second as this one counts as history in
        # batch (ties broken by id) but not live; skip those rare cases.
        same = tx[(tx["customer_id"] == row["customer_id"]) & (tx["timestamp"] == row["timestamp"])]
        if len(same) > 1:
            continue
        body = client.post("/api/score", json=_payload(row.to_dict() | {"amount": float(row["amount"])})).json()
        assert body["score"] == pytest.approx(result.scores.loc[tid, "score"], abs=1e-4), tid
        assert body["flagged"] == bool(result.scores.loc[tid, "is_flagged"])


def test_explanations_add_up(client, dataset):
    row = dataset.transactions.query("direction == 'debit' and channel == 'online'").iloc[50].to_dict()
    body = client.post("/api/score", json=_payload(row, amount="4999.00",
                                                   timestamp=(row["timestamp"] + timedelta(hours=1)).isoformat())).json()
    total = sum(c["contribution"] for c in body["contributions"])
    assert total == pytest.approx(body["score"] - body["baseline_score"], abs=2e-4)
    assert len(body["reasons"]) <= 3 and body["latency_ms"]["total"] > 0
    assert {f["name"] for f in body["features"]} == {c["name"] for c in body["contributions"]}
    quick = client.post("/api/score", json=_payload(row, explain=False)).json()
    assert quick["contributions"] is None and quick["reasons"] == []


def test_history_is_only_the_past(client, dataset):
    """The same payment scored at the very start of the data has no history."""
    row = dataset.transactions.query("direction == 'debit'").iloc[0].to_dict()
    early = client.post("/api/score", json=_payload(row, timestamp="2025-06-01T12:00:00")).json()
    feats = {f["name"]: f["value"] for f in early["features"]}
    assert feats["merchant_is_new"] == 1 and feats["txns_last_24h"] == 0


def test_validation_and_errors(client, dataset, setup, monkeypatch):
    row = dataset.transactions.query("direction == 'debit'").iloc[0].to_dict()
    assert client.post("/api/score", json=_payload(row, amount="-5")).status_code == 422
    assert client.post("/api/score", json=_payload(row, channel="teleport")).status_code == 422
    assert client.post("/api/score", json=_payload(row, country="CAN")).status_code == 422
    assert client.post("/api/score", json=_payload(row, customer_id="C99999")).status_code == 404
    assert client.post("/api/score", json=_payload(row, merchant_id="M99999")).status_code == 404
    monkeypatch.setenv("MODEL_PATH", "/nonexistent/model.joblib")
    get_settings.cache_clear()
    r = client.post("/api/score", json=_payload(row))
    assert r.status_code == 503 and "not found" in r.json()["detail"]


def test_stale_model_file_is_refused(client, dataset, setup, tmp_path, monkeypatch):
    from app.ml.model import AnomalyModel

    _, path, _ = setup
    old = AnomalyModel.load(path)
    old.run_id = "old-run"
    old.save(tmp_path / "old.joblib")
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "old.joblib"))
    get_settings.cache_clear()
    row = dataset.transactions.query("direction == 'debit'").iloc[0].to_dict()
    r = client.post("/api/score", json=_payload(row))
    assert r.status_code == 503 and "active run" in r.json()["detail"]


def test_merchant_lookup(client):
    all_m = client.get("/api/merchants", params={"limit": 100}).json()
    assert 0 < len(all_m) <= 100
    name = all_m[0]["name"]
    hits = client.get("/api/merchants", params={"q": name[:5].lower()}).json()
    assert any(m["name"] == name for m in hits)
    assert client.get("/api/merchants", params={"q": "%"}).json() == []  # % is matched literally
    assert client.get("/api/merchants", params={"limit": 0}).status_code == 422
