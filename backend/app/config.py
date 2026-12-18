"""Application settings, read from environment variables.

Only the standard library and pydantic are used here, so no extra settings
package is needed. Values can be put in a ``.env`` file and exported, or set by
docker compose.
"""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic import BaseModel

DEFAULT_DATABASE_URL = "postgresql+psycopg://finsight:finsight@localhost:5432/finsight"
DEFAULT_MODEL_PATH = "artifacts/anomaly_model.joblib"


class Settings(BaseModel):
    database_url: str = DEFAULT_DATABASE_URL
    cors_origins: list[str] = ["http://localhost:5173"]
    # The fitted model, for real-time scoring. python -m app.ml.cli writes it here.
    model_path: str = DEFAULT_MODEL_PATH


@lru_cache
def get_settings() -> Settings:
    origins = os.getenv("CORS_ORIGINS")
    return Settings(
        database_url=os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL),
        cors_origins=[o.strip() for o in origins.split(",")] if origins else Settings().cors_origins,
        model_path=os.getenv("MODEL_PATH", DEFAULT_MODEL_PATH),
    )
