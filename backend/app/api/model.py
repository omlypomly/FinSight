"""Information about the active anomaly model and how well it performed."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_session
from ..ml.features import FEATURE_DESCRIPTIONS
from ..models import AnomalyScore, ModelRun
from ..schemas import FeatureInfo, ModelInfo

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
