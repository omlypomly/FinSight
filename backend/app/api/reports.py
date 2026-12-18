"""The reporting centre's endpoints: queue statistics and a weekly briefing."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import AlertReview, AnomalyScore, ModelRun, Transaction
from ..reporting import build_report, render_briefing
from ..schemas import ReportOut

router = APIRouter(tags=["reports"])


def _load(session: Session) -> tuple[dict, str | None]:
    run_id = session.scalar(select(ModelRun.run_id).where(ModelRun.is_active.is_(True)))
    alerts = pd.DataFrame(
        session.execute(
            select(Transaction.transaction_id, Transaction.timestamp, Transaction.amount, Transaction.category,
                   Transaction.merchant_name, AnomalyScore.score, AnomalyScore.contributions,
                   AlertReview.verdict, AlertReview.reviewed_at)
            .join(AnomalyScore, AnomalyScore.transaction_id == Transaction.transaction_id)
            .outerjoin(AlertReview, AlertReview.transaction_id == Transaction.transaction_id)
            .where(AnomalyScore.is_flagged.is_(True))
        ).all(),
        columns=["transaction_id", "timestamp", "amount", "category", "merchant_name", "score",
                 "contributions", "verdict", "reviewed_at"],
    )
    audits = pd.DataFrame(
        session.execute(
            select(AlertReview.verdict)
            .join(AnomalyScore, AnomalyScore.transaction_id == AlertReview.transaction_id)
            .where(AnomalyScore.is_flagged.is_(False))
        ).all(),
        columns=["verdict"],
    )
    unflagged = session.scalar(select(func.count()).where(AnomalyScore.is_flagged.is_(False))) or 0
    return build_report(alerts, audits, unflagged), run_id


@router.get("/reports/summary", response_model=ReportOut)
def report_summary(session: Session = Depends(get_session)) -> ReportOut:
    """Weekly queue statistics, confirmed precision, missed-fraud estimate and breakdowns."""
    report, run_id = _load(session)
    return ReportOut(run_id=run_id, **report)


@router.get("/reports/briefing.md", response_class=Response, responses={200: {"content": {"text/markdown": {}}}})
def weekly_briefing(
    week: date | None = Query(None, description="Monday of the week; default: the latest week with alerts"),
    session: Session = Depends(get_session),
) -> Response:
    """A one-page Markdown briefing for one week, ready to paste into an email or wiki."""
    report, run_id = _load(session)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        text = render_briefing(report, week.isoformat() if week else None, now, run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="no alerts in that week (weeks start on Monday)") from None
    name = f"finsight-briefing-{week or 'latest'}.md"
    return Response(content=text, media_type="text/markdown",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
