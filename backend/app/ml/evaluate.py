"""Time-based splitting and evaluation against the hidden ground-truth labels.

Why a *time-based* split? A random split would put March transactions in the
training set and February ones in the test set, so the model (and the
threshold) would be tuned on the future it is then "predicting". A real
detector is trained on the past and judged on what happens next, so the
split here is chronological:

``warmup``      the first days, when every customer still has almost no
                history and every merchant looks "new". Scored, not trained on.
``train``       the Isolation Forest is fitted here. No labels are used.
``validation``  labels are used here, and only here, to pick hyper-parameters
                and the alert threshold.
``test``        touched once, at the end, to report the final numbers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score

SPLITS = ("warmup", "train", "validation", "test")


@dataclass(frozen=True)
class TimeSplit:
    """Chronological boundaries. Each split runs from its start up to the next."""

    train_start: pd.Timestamp
    validation_start: pd.Timestamp
    test_start: pd.Timestamp

    @classmethod
    def from_range(
        cls,
        first: pd.Timestamp,
        last: pd.Timestamp,
        warmup_days: int = 14,
        train_frac: float = 0.5,
        validation_frac: float = 2 / 3,
    ) -> "TimeSplit":
        """Place the boundaries at fractions of the data's time span, on day
        boundaries. For January to June that gives: warm-up to 15 Jan, train to
        1 Apr, validation in April, test in May and June."""
        if not 0 < train_frac < validation_frac < 1:
            raise ValueError("need 0 < train_frac < validation_frac < 1")
        first = pd.Timestamp(first).normalize()
        span = pd.Timestamp(last).normalize() + pd.Timedelta(days=1) - first
        if span < pd.Timedelta(days=7):
            raise ValueError("need at least a week of data for a time-based split")
        day = lambda frac: (first + span * frac).floor("D")  # noqa: E731
        # Short datasets get a shorter warm-up, so training keeps some data.
        train_start = min(first + pd.Timedelta(days=warmup_days), day(train_frac / 2))
        return cls(train_start, day(train_frac), day(validation_frac))

    def assign(self, timestamps: pd.Series) -> pd.Series:
        ts = pd.to_datetime(timestamps)
        out = pd.Series("test", index=timestamps.index, dtype=object)
        out[ts < self.test_start] = "validation"
        out[ts < self.validation_start] = "train"
        out[ts < self.train_start] = "warmup"
        return out

    def to_dict(self) -> dict[str, str]:
        return {k: v.isoformat() for k, v in asdict(self).items()}


def best_f1_threshold(y_true: np.ndarray, scores: np.ndarray) -> float:
    """The score cut-off that maximises F1 on this data (use validation only)."""
    precision, recall, thresholds = precision_recall_curve(y_true, scores)
    # The last precision/recall pair has no threshold; drop it.
    p, r = precision[:-1], recall[:-1]
    f1 = np.divide(2 * p * r, p + r, out=np.zeros_like(p), where=(p + r) > 0)
    return float(thresholds[int(np.argmax(f1))])


def precision_target_threshold(y_true: np.ndarray, scores: np.ndarray, target: float) -> float:
    """The lowest cut-off whose alerts are at least ``target`` precise (use validation only).

    Maximising F1 on rare fraud tends to pick a low cut-off with many false
    alarms. A team usually works the other way round: "at least 7 in 10
    alerts must be real; catch as much as you can under that". The lowest
    such cut-off gives the most recall. If no cut-off reaches the target,
    the most precise one is returned, so the caller still gets a usable
    threshold (and the reported precision shows the target was missed).
    """
    if not 0 < target < 1:
        raise ValueError("target precision must be between 0 and 1")
    precision, _, thresholds = precision_recall_curve(y_true, scores)
    p = precision[:-1]
    ok = np.flatnonzero(p >= target)
    return float(thresholds[ok[0]] if ok.size else thresholds[int(np.argmax(p))])


def classification_metrics(y_true: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    """Ranking metrics (threshold-free) plus metrics at the chosen threshold.

    * **PR-AUC** (average precision) is the headline number. With 1%
      positives, ROC-AUC looks excellent even for weak models because it
      rewards ranking the 99% normal rows correctly; PR-AUC focuses on the
      rare class, which is what an analyst's alert queue is made of.
    * **Precision** = share of alerts that are real. **Recall** = share of
      real anomalies that raised an alert.
    """
    y = np.asarray(y_true).astype(int)
    s = np.asarray(scores, dtype=float)
    flagged = s >= threshold
    tp = int((flagged & (y == 1)).sum())
    fp = int((flagged & (y == 0)).sum())
    fn = int((~flagged & (y == 1)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    has_both = 0 < y.sum() < len(y)
    return {
        "n": int(len(y)),
        "positives": int(y.sum()),
        "pr_auc": float(average_precision_score(y, s)) if has_both else None,
        "roc_auc": float(roc_auc_score(y, s)) if has_both else None,
        "flagged": int(flagged.sum()),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
    }


def recall_by_type(anomaly_type: pd.Series, flagged: pd.Series) -> dict[str, dict]:
    """Recall per anomaly pattern. ``anomaly_type`` is NaN for normal rows."""
    out = {}
    for kind, idx in anomaly_type.dropna().groupby(anomaly_type.dropna()).groups.items():
        hits = int(flagged.loc[idx].sum())
        out[str(kind)] = {"count": len(idx), "detected": hits, "recall": hits / len(idx)}
    return dict(sorted(out.items()))


def event_recall(event_id: pd.Series, flagged: pd.Series) -> dict:
    """Share of fraud *events* with at least one flagged transaction.

    A card-testing burst is 4 to 11 rows. An analyst who sees any one of them
    will investigate the account, so per-event recall is closer to what
    matters operationally than per-row recall.
    """
    ev = event_id.dropna()
    if ev.empty:
        return {"events": 0, "detected": 0, "recall": 0.0}
    caught = flagged.loc[ev.index].groupby(ev).any()
    return {"events": int(len(caught)), "detected": int(caught.sum()), "recall": float(caught.mean())}


def false_positives_by_category(
    category: pd.Series, y_true: pd.Series, flagged: pd.Series, top: int = 6
) -> list[dict]:
    """Which kinds of *normal* purchases get flagged most. Useful to explain
    the false alarms (big legitimate purchases, trips abroad, ...)."""
    fp = category[flagged & (y_true == 0)]
    counts = fp.value_counts().head(top)
    return [{"category": str(k), "false_positives": int(v)} for k, v in counts.items()]
