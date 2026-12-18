"""Choosing the alert threshold the way a fraud team would.

The original pipeline picks the cut-off that maximises F1 on validation. F1
weighs a missed fraud and a false alarm as equally bad, and it ignores how
many alerts people can actually work. A bank usually decides the other way
round, with one of two policies:

* **Capacity.** "We have staff for N alerts a day; give us the N most
  suspicious." The cut-off is the score of the N x days-th highest
  validation row.
* **Cost.** Every alert costs analyst time (``review_cost`` dollars), and
  every missed fraud costs its amount. Pick the cut-off that minimises
  ``review_cost x alerts + amount of fraud missed`` on validation.

Both are chosen on validation and reported once on test, like everything else.

:func:`operating_curve` evaluates many cut-offs at once (one sort and a
cumulative sum, not a loop), so the Model lab can redo the choice in the
browser for any capacity or review cost without the labels leaving the server:
it gets counts per cut-off, never rows.
"""

from __future__ import annotations

import numpy as np

POLICIES = ("f1", "capacity", "cost")


def _sorted(scores: np.ndarray, *cols: np.ndarray) -> tuple[np.ndarray, ...]:
    order = np.argsort(-np.asarray(scores, dtype=float), kind="stable")
    return tuple(np.asarray(c)[order] for c in (scores, *cols))


def capacity_threshold(scores: np.ndarray, n_days: float, per_day: float) -> float:
    """The cut-off that raises at most ``per_day`` alerts a day on these scores.

    Ties at the cut-off would push the count over the budget, so the cut-off
    moves up to the next distinct score when that happens.
    """
    if per_day <= 0 or n_days <= 0:
        raise ValueError("per_day and n_days must be positive")
    s = np.sort(np.asarray(scores, dtype=float))[::-1]
    k = int(np.floor(per_day * n_days))
    if k <= 0:
        return float(np.nextafter(s[0], np.inf)) if len(s) else float("inf")
    if k >= len(s):
        return float(s[-1]) if len(s) else float("inf")
    thr = s[k - 1]
    if s[k] == thr:  # a tie at the boundary: the next distinct score above it
        above = s[s > thr]
        thr = above[-1] if len(above) else np.nextafter(thr, np.inf)
    return float(thr)


def cost_threshold(y: np.ndarray, scores: np.ndarray, amounts: np.ndarray, review_cost: float) -> float:
    """The cut-off minimising ``review_cost x alerts + amount of fraud not alerted``."""
    if review_cost < 0:
        raise ValueError("review_cost must be zero or more")
    s, yy, amt = _sorted(scores, y, amounts)
    if not len(s):
        return float("inf")
    fraud_amt = np.where(yy == 1, amt, 0.0)
    total = fraud_amt.sum()
    # Cost when alerting on the top k rows, k = 0..n. Only cut-offs between
    # distinct scores are reachable, so keep the last row of each tie group.
    k = np.arange(len(s) + 1)
    caught = np.concatenate([[0.0], np.cumsum(fraud_amt)])
    cost = review_cost * k + (total - caught)
    valid = np.concatenate([[True], np.append(s[1:] != s[:-1], True)])
    cost = np.where(valid, cost, np.inf)
    best = int(np.argmin(cost))
    return float(np.nextafter(s[0], np.inf)) if best == 0 else float(s[best - 1])


def threshold_grid(scores: np.ndarray, n_points: int = 160, top_share: float = 0.08) -> np.ndarray:
    """Cut-offs spread over the top ``top_share`` of scores, denser at the very top."""
    s = np.asarray(scores, dtype=float)
    if not len(s):
        return np.array([])
    shares = np.geomspace(1 / max(len(s), 1), top_share, n_points)
    return np.unique(np.quantile(s, 1 - shares))[::-1]


def operating_curve(y: np.ndarray, scores: np.ndarray, amounts: np.ndarray, n_days: float,
                    thresholds: np.ndarray) -> dict:
    """Counts at each cut-off: alerts, true positives and fraud dollars caught."""
    s, yy, amt = _sorted(scores, y, amounts)
    fraud_amt = np.where(yy == 1, amt, 0.0)
    thr = np.asarray(thresholds, dtype=float)
    # Rows with score >= t form a prefix of the descending sort.
    k = np.searchsorted(-s, -thr, side="right")
    cum_tp = np.concatenate([[0], np.cumsum(yy)])
    cum_amt = np.concatenate([[0.0], np.cumsum(fraud_amt)])
    return {
        "n": int(len(s)),
        "days": float(n_days),
        "positives": int(yy.sum()),
        "fraud_amount": round(float(fraud_amt.sum()), 2),
        "thresholds": [round(float(t), 6) for t in thr],
        "alerts": k.astype(int).tolist(),
        "true_positives": cum_tp[k].astype(int).tolist(),
        "caught_amount": [round(float(a), 2) for a in cum_amt[k]],
    }


def outcome(y: np.ndarray, scores: np.ndarray, amounts: np.ndarray, threshold: float, n_days: float,
            review_cost: float) -> dict:
    """What one cut-off does on one split, in the units a team cares about."""
    y = np.asarray(y).astype(int)
    flagged = np.asarray(scores, dtype=float) >= threshold
    amt = np.asarray(amounts, dtype=float)
    tp = int((flagged & (y == 1)).sum())
    alerts = int(flagged.sum())
    caught = float(amt[flagged & (y == 1)].sum())
    total = float(amt[y == 1].sum())
    return {
        "alerts": alerts,
        "alerts_per_day": alerts / n_days if n_days else 0.0,
        "precision": tp / alerts if alerts else 0.0,
        "recall": tp / int(y.sum()) if y.sum() else 0.0,
        "caught_amount": round(caught, 2),
        "missed_amount": round(total - caught, 2),
        "cost": round(review_cost * alerts + (total - caught), 2),
    }
