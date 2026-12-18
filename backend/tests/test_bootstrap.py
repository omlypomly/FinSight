"""The one-command bootstrap: from an empty database to a working app, and idempotent."""

from __future__ import annotations

from sqlalchemy import func, select

from app import db
from app.bootstrap import main
from app.config import get_settings
from app.models import AlertReview, ModelRun, MonitoringReport, Transaction


def test_bootstrap_from_empty_then_noop(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'fs.db'}")
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "model.joblib"))
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    try:
        assert main(["--customers", "40", "--trees", "30"]) == 0
        first = capsys.readouterr().out
        assert "training" in first and "simulating" in first and "monitoring" in first
        engine = db.get_engine()
        with engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(Transaction)) > 0
            assert conn.scalar(select(func.count()).select_from(AlertReview)) > 0
            assert conn.scalar(select(func.count()).select_from(MonitoringReport)) == 1
            assert "feedback" in conn.scalar(select(ModelRun.metrics).where(ModelRun.is_active.is_(True)))
        assert main([]) == 0  # second run: every step is already done
        second = capsys.readouterr().out
        assert "training" not in second and "generating" not in second and "ready" in second
    finally:
        get_settings.cache_clear()
        db.get_engine.cache_clear()
