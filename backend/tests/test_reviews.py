"""Analyst verdicts, the review simulator and the reporting centre."""

from __future__ import annotations

import pandas as pd
import pytest

from app.ml.review_sim import SimConfig, run as run_sim, simulate_reviews
from app.ml.store import load_frames, save_run
from app.ml.train import train_and_evaluate
from app.reporting import build_report, render_briefing, wilson_interval
from app.synthetic.io import load_to_db

from .conftest import make_client, memory_engine
from .test_ml import FAST


@pytest.fixture(scope="module")
def engine(dataset):
    eng = memory_engine()
    load_to_db(dataset, eng)
    tx, customers, labels = load_frames(eng)
    save_run(train_and_evaluate(tx, customers, labels, FAST), eng)
    return eng


@pytest.fixture()
def client(engine):
    with make_client(engine) as c:
        yield c


def _first_alert(client, status="open"):
    return client.get("/api/alerts", params={"status": status, "limit": 1}).json()["items"][0]


def test_review_round_trip(client):
    before = client.get("/api/alerts").json()
    alert = before["items"][0]
    tid = alert["transaction_id"]
    assert alert["review"] is None and before["counts"]["open"] == before["total"]

    r = client.put(f"/api/alerts/{tid}/review", json={"verdict": "fraud", "note": "  called customer  "})
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "fraud" and body["source"] == "analyst" and body["note"] == "called customer"
    assert body["was_flagged"] is True and body["score_at_review"] == pytest.approx(alert["anomaly_score"], abs=1e-4)

    after = client.get("/api/alerts").json()
    assert after["total"] == before["total"] - 1
    assert after["counts"] == {"open": before["total"] - 1, "reviewed": 1}
    reviewed = client.get("/api/alerts", params={"status": "reviewed"}).json()["items"]
    assert [i["transaction_id"] for i in reviewed] == [tid] and reviewed[0]["review"]["verdict"] == "fraud"

    # A second verdict replaces the first; deleting reopens the alert.
    assert client.put(f"/api/alerts/{tid}/review", json={"verdict": "legitimate"}).json()["verdict"] == "legitimate"
    assert client.delete(f"/api/alerts/{tid}/review").status_code == 204
    assert client.delete(f"/api/alerts/{tid}/review").status_code == 404
    assert client.get("/api/alerts").json()["total"] == before["total"]


def test_review_validation(client, dataset):
    tid = _first_alert(client)["transaction_id"]
    assert client.put(f"/api/alerts/{tid}/review", json={"verdict": "maybe"}).status_code == 422
    assert client.put(f"/api/alerts/{tid}/review", json={"verdict": "fraud", "note": "x" * 501}).status_code == 422
    assert client.put(f"/api/alerts/{tid}/review", json={"verdict": "fraud", "reviewer": "<script>"}).status_code == 422
    assert client.put("/api/alerts/T999999999/review", json={"verdict": "fraud"}).status_code == 404
    credit = dataset.transactions.loc[dataset.transactions["direction"] == "credit", "transaction_id"].iloc[0]
    assert client.put(f"/api/alerts/{credit}/review", json={"verdict": "fraud"}).status_code == 409


# --------------------------------------------------------------------------- #
# Simulator
# --------------------------------------------------------------------------- #

def _scored(n_days=10, per_day=6, flagged_per_day=4):
    rows = []
    for d in range(n_days):
        for i in range(per_day):
            rows.append({"transaction_id": f"T{d:02d}{i}", "timestamp": pd.Timestamp(2026, 1, 1 + d, 10 + i),
                         "score": 0.9 - i * 0.05, "is_flagged": i < flagged_per_day, "run_id": "r"})
    return pd.DataFrame(rows)


def test_simulator_respects_capacity_and_carries_a_backlog():
    scored = _scored()
    fraud = set(scored["transaction_id"][::2])
    out = simulate_reviews(scored, fraud, SimConfig(capacity=3, audits=0, miss_rate=0, false_confirm_rate=0,
                                                    leave_open_days=0))
    per_day = out.groupby(pd.to_datetime(out["reviewed_at"]).dt.normalize()).size()
    assert len(out) == 3 * 10 and (out["was_flagged"]).all()
    assert per_day.max() <= 3 * 2  # verdicts can land the next day, but capacity caps each day's picks
    # Perfect analysts: verdicts equal the truth.
    assert (out["verdict"].eq("fraud") == out["transaction_id"].isin(fraud)).all()
    assert (pd.to_datetime(out["reviewed_at"]) > scored.set_index("transaction_id")
            .loc[out["transaction_id"], "timestamp"].to_numpy()).all()


def test_simulator_audits_leave_open_and_skip():
    scored = _scored()
    cfg = SimConfig(capacity=10, audits=1, leave_open_days=3, miss_rate=0, false_confirm_rate=0)
    skip = {"T000"}
    out = simulate_reviews(scored, set(), cfg, skip=skip)
    assert "T000" not in set(out["transaction_id"])
    audits = out[~out["was_flagged"]]
    assert len(audits) == 7 and not scored.set_index("transaction_id").loc[audits["transaction_id"], "is_flagged"].any()
    last_open = pd.Timestamp(2026, 1, 8)
    picked_days = scored.set_index("transaction_id").loc[out["transaction_id"], "timestamp"].dt.normalize()
    assert picked_days.max() < last_open


def test_simulator_noise_and_config_validation():
    scored = _scored(n_days=30, per_day=10, flagged_per_day=10)
    fraud = set(scored["transaction_id"])
    out = simulate_reviews(scored, fraud, SimConfig(capacity=10, audits=0, miss_rate=0.3, leave_open_days=0))
    assert 0.55 < out["verdict"].eq("fraud").mean() < 0.85
    with pytest.raises(ValueError):
        SimConfig(miss_rate=0.6)
    with pytest.raises(ValueError):
        SimConfig(capacity=-1)


def test_simulator_keeps_analyst_verdicts(engine, client):
    tid = _first_alert(client)["transaction_id"]
    client.put(f"/api/alerts/{tid}/review", json={"verdict": "legitimate", "reviewer": "om"})
    reviews = run_sim(engine, SimConfig(leave_open_days=5))
    assert tid not in set(reviews["transaction_id"]) and len(reviews) > 0
    item = client.get("/api/alerts", params={"status": "reviewed", "limit": 200}).json()["items"]
    sources = {i["review"]["source"] for i in item}
    assert sources == {"analyst", "simulated"}
    assert item[0]["transaction_id"] == tid  # latest verdict first
    run_sim(engine, SimConfig(leave_open_days=5))  # rerun replaces simulated rows only
    mine = [i for i in client.get("/api/alerts", params={"status": "reviewed", "limit": 200}).json()["items"]
            if i["transaction_id"] == tid]
    assert mine and mine[0]["review"]["reviewer"] == "om"


# --------------------------------------------------------------------------- #
# Reporting centre
# --------------------------------------------------------------------------- #

def test_wilson_interval():
    lo, hi = wilson_interval(0, 100)
    assert lo == 0 and 0.03 < hi < 0.04
    lo, hi = wilson_interval(50, 100)
    assert lo < 0.5 < hi and hi - lo < 0.2
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_build_report_by_hand():
    alerts = pd.DataFrame({
        "transaction_id": ["a", "b", "c", "d"],
        "timestamp": pd.to_datetime(["2026-03-02 10:00", "2026-03-03 10:00", "2026-03-10 10:00", "2026-03-11 10:00"]),
        "amount": [100.0, 50.0, 20.0, 5.0],
        "category": ["shopping", "shopping", "travel", "coffee"],
        "merchant_name": ["M1", "M2", "M1", "M3"],
        "score": [0.8, 0.7, 0.75, 0.65],
        "contributions": [{"txns_last_1h": 0.2}, {"is_foreign": 0.1}, None, {"txns_last_1h": 0.05}],
        "verdict": ["fraud", "legitimate", "fraud", None],
        "reviewed_at": pd.to_datetime(["2026-03-02 12:00", "2026-03-04 10:00", "2026-03-10 11:00", None]),
    })
    audits = pd.DataFrame({"verdict": ["legitimate"] * 99 + ["fraud"]})
    r = build_report(alerts, audits, unflagged_count=10_000)
    t = r["totals"]
    assert (t["alerts"], t["reviewed"], t["open"], t["confirmed_fraud"], t["false_alarms"]) == (4, 3, 1, 2, 1)
    assert t["precision"] == pytest.approx(2 / 3) and t["confirmed_amount"] == 120.0
    assert [w["week_start"] for w in r["weeks"]] == ["2026-03-02", "2026-03-09"]
    assert r["weeks"][0]["median_hours_to_review"] == pytest.approx(13.0)
    m = r["missed_fraud"]
    assert m["estimate"] == 100 and m["estimate_low"] < 100 < m["estimate_high"]
    assert m["implied_recall"] == pytest.approx(2 / 102)
    assert r["top_merchants"][0] == {"merchant_name": "M1", "confirmed_fraud": 2, "amount": 120.0}
    assert r["backlog"]["open"] == 1 and r["backlog"]["oldest_open"].startswith("2026-03-11")
    assert {x["top_reason"] for x in r["by_reason"]} == {"txns_last_1h", "is_foreign"}

    md = render_briefing(r, None, pd.Timestamp("2026-03-15").to_pydatetime(), "run-x")
    assert "week of 2026-03-09" in md and "| Alerts raised | 2 | 2 |" in md and "run-x" in md
    with pytest.raises(KeyError):
        render_briefing(r, "2026-01-05", pd.Timestamp("2026-03-15").to_pydatetime(), None)


def test_report_endpoints(client, engine):
    run_sim(engine, SimConfig(leave_open_days=5))
    body = client.get("/api/reports/summary").json()
    assert body["totals"]["reviewed"] > 0 and body["weeks"] and body["missed_fraud"]["audited"] > 0
    assert body["totals"]["open"] == body["backlog"]["open"]
    text = client.get("/api/reports/summary").text.lower()
    assert "anomaly_type" not in text and "card_testing" not in text
    md = client.get("/api/reports/briefing.md")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert md.text.startswith("# FinSight weekly fraud briefing")
    assert client.get("/api/reports/briefing.md", params={"week": "2020-01-06"}).status_code == 404
