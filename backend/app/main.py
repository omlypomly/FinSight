"""FastAPI application entry point.

Run locally with:  uvicorn app.main:app --reload
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import health, model, reports, reviews, scoring, transactions
from .config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="FinSight API",
        version="0.1.0",
        description="Synthetic transaction analytics and anomaly detection.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
    )
    app.include_router(health.router, prefix="/api")
    app.include_router(transactions.router, prefix="/api")
    app.include_router(model.router, prefix="/api")
    app.include_router(reviews.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    app.include_router(scoring.router, prefix="/api")
    return app


app = create_app()
