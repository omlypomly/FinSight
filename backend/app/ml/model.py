"""The anomaly detector: an Isolation Forest over behavioural features.

How an Isolation Forest works
-----------------------------
It builds many random trees. Each tree repeatedly picks a random feature and a
random cut point between that feature's min and max, splitting the data until
every point sits alone in a leaf. Unusual points are *easy to isolate*: a
$4,000 purchase at a new merchant at 3 AM gets separated from the crowd in a
few cuts, while a $6 morning coffee needs many. The anomaly score is based on
the average path length across trees, so a short path means a high score.

Why this model:

* **Unsupervised.** Real fraud labels arrive late (chargebacks take weeks) and
  are incomplete. The forest learns only what normal looks like, so it never
  trains on labels; they are used only to evaluate it.
* **No scaling needed.** Splits are thresholds on one feature at a time, so a
  0/1 flag and a log-amount can sit side by side.
* **Fast.** Training on ~50k rows takes a second or two.

Its main weakness: it scores how *unusual* a row is, not how *fraudulent*.
Legitimate but rare behaviour (a first trip abroad, a new laptop) also scores
high. Those false positives are measured and reported, not hidden.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .features import FEATURE_COLUMNS


@dataclass
class AnomalyModel:
    """A fitted forest plus everything needed to use its scores consistently."""

    forest: IsolationForest
    feature_columns: tuple[str, ...] = FEATURE_COLUMNS
    threshold: float = float("inf")
    # Sorted training scores, to turn a score into "higher than X% of training rows".
    reference_scores: np.ndarray = field(default_factory=lambda: np.array([]))
    # The model run this file belongs to (set when training finishes), so code
    # that loads the file can check it matches the active run in the database.
    run_id: str | None = None

    @classmethod
    def fit(cls, features: pd.DataFrame, *, columns: tuple[str, ...] = FEATURE_COLUMNS,
            n_estimators: int = 300, max_samples: int = 256, max_features: float = 1.0,
            random_state: int = 0) -> "AnomalyModel":
        if features.empty:
            raise ValueError("cannot fit on an empty training set")
        X = cls._matrix(features, tuple(columns))
        forest = IsolationForest(
            n_estimators=n_estimators,
            max_samples=min(max_samples, len(X)),
            max_features=max_features,
            random_state=random_state,
            n_jobs=-1,
        ).fit(X)
        model = cls(forest=forest, feature_columns=tuple(columns))
        model.reference_scores = np.sort(model.score(features))
        return model

    @staticmethod
    def _matrix(features: pd.DataFrame, columns: tuple[str, ...]) -> np.ndarray:
        missing = set(columns) - set(features.columns)
        if missing:
            raise ValueError(f"features missing columns: {sorted(missing)}")
        X = features[list(columns)].to_numpy(dtype=float)
        if not np.isfinite(X).all():
            raise ValueError("features contain NaN or infinite values")
        return X

    def score(self, features: pd.DataFrame) -> np.ndarray:
        """Anomaly score in (0, 1]: higher means more unusual. Around 0.5 is
        ordinary; scores near 1 are isolated almost immediately."""
        return -self.forest.score_samples(self._matrix(features, self.feature_columns))

    def percentile(self, scores: np.ndarray) -> np.ndarray:
        """Percent of training rows with a lower score (0 to 100)."""
        if not len(self.reference_scores):
            raise ValueError("model has no reference scores")
        return 100.0 * np.searchsorted(self.reference_scores, scores, side="left") / len(self.reference_scores)

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)
        return path

    @staticmethod
    def load(path: str | Path) -> "AnomalyModel":
        model = joblib.load(path)
        if not isinstance(model, AnomalyModel):
            raise TypeError(f"{path} does not contain an AnomalyModel")
        return model
