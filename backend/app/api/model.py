"""Information about the active anomaly model and how well it performed."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_session
from ..ml.features import FEATURE_DESCRIPTIONS
from ..models import AnomalyScore, ModelRun, MonitoringReport
from ..schemas import FeatureInfo, FeatureImpact, LabInfo, ModelInfo

router = APIRouter(tags=["model"])


@router.get("/model", response_model=ModelInfo)
def active_model(session: Session = Depends(get_session)) -> ModelInfo:
    run = session.scalar(select(ModelRun).where(ModelRun.is_active.is_(True)))
    if run is None:
        raise HTTPException(
            status_code=404, detail="No anomaly model trained yet. Run: python -m app.ml.cli"
        )
    scored, flagged = session.execute(
        select(func.count(), func.count().filter(AnomalyScore.is_flagged.is_(True))).where(
            AnomalyScore.run_id == run.run_id
        )
    ).one()
    return ModelInfo(
        run_id=run.run_id,
        created_at=run.created_at,
        model_type=run.model_type,
        threshold=run.threshold,
        params=run.params,
        split=run.split,
        features=[
            FeatureInfo(name=c, description=FEATURE_DESCRIPTIONS.get(c, c))
            for c in run.feature_columns
        ],
        scored_count=scored,
        flagged_count=flagged or 0,
        metrics=run.metrics,
    )


IEEE_SUMMARY = Path(__file__).resolve().parent.parent / "ml" / "data" / "ieee_cis_summary.json"


@lru_cache(maxsize=1)
def ieee_summary() -> dict:
    """Aggregate IEEE-CIS results (no dataset rows), shipped with the code."""
    return json.loads(IEEE_SUMMARY.read_text())


@router.get("/lab", response_model=LabInfo)
def model_lab(session: Session = Depends(get_session)) -> LabInfo:
    """Everything the Model Lab page shows beyond /api/model, read-only.

    Feature impact is aggregated over the stored Shapley contributions of the
    active run's alerts: the mean absolute contribution of each feature, and
    how often it is the top reason. Nothing per transaction is returned.
    """
    run = session.scalar(select(ModelRun).where(ModelRun.is_active.is_(True)))
    impact: list[FeatureImpact] = []
    n = 0
    if run is not None:
        rows = session.scalars(
            select(AnomalyScore.contributions).where(
                AnomalyScore.run_id == run.run_id,
                AnomalyScore.is_flagged.is_(True),
                AnomalyScore.contributions.is_not(None),
            )
        ).all()
        totals: dict[str, float] = {}
        tops: dict[str, int] = {}
        for contrib in rows:
            for name, value in contrib.items():
                totals[name] = totals.get(name, 0.0) + abs(value)
            top = max(contrib, key=lambda k: contrib[k])
            tops[top] = tops.get(top, 0) + 1
        n = len(rows)
        impact = sorted(
            (
                FeatureImpact(
                    name=name,
                    description=FEATURE_DESCRIPTIONS.get(name, name),
                    mean_abs=round(total / n, 5),
                    top_reason_share=round(tops.get(name, 0) / n, 4),
                )
                for name, total in totals.items()
            ),
            key=lambda f: f.mean_abs,
            reverse=True,
        )
    return LabInfo(explained_alerts=n if impact else 0, feature_impact=impact, ieee=ieee_summary())


@router.get("/monitoring")
def monitoring(session: Session = Depends(get_session)) -> dict:
    """The latest drift / backtest / stress report for the active run (aggregates only).

    404 until ``python -m app.ml.monitor`` has run for this model.
    """
    row = session.execute(
        select(MonitoringReport.created_at, MonitoringReport.payload)
        .join(ModelRun, ModelRun.run_id == MonitoringReport.run_id)
        .where(ModelRun.is_active.is_(True))
        .order_by(MonitoringReport.created_at.desc(), MonitoringReport.report_id.desc())
        .limit(1)
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="No monitoring report for the active model. Run: python -m app.ml.monitor")
    return {"created_at": row.created_at.isoformat(), **row.payload}
