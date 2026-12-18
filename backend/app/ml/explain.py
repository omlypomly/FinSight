"""Why did the forest score this transaction so high? Per-feature contributions.

An Isolation Forest gives one number per transaction. To explain it, this
module splits the score into one *contribution* per feature, using Shapley
values from cooperative game theory:

* Start from a **typical transaction**: every feature at its training median
  (an ordinary amount, a known merchant, no recent burst, ...).
* Switch this transaction's real feature values in one at a time, in a random
  order, and record how much the score rises or falls at each step.
* Average each feature's change over many orders.

Averaging over orders matters because features interact: "new merchant" adds
little on its own but a lot together with "5 purchases in the last hour". A
Shapley value shares such joint effects fairly between the features involved.
The contributions always add up exactly to *score of this transaction minus
score of the typical transaction*, so nothing is hidden or double counted.

Exact Shapley values need every subset of the 15 features (32,768 model calls
per transaction), so they are estimated from random orders. Each order is also
used reversed ("antithetic" sampling), which cancels much of the noise. The
estimate's error is measured in the tests and the model report.

Explanations are computed at training time for the highest-scoring share of
transactions (every alert plus the near-misses), because those are the rows an
analyst reads. Computing them for all rows would multiply training time for
explanations nobody looks at.

The method is model-agnostic: it only calls ``model.score``. No new
dependency is needed (the ``shap`` package implements the same idea).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .model import AnomalyModel

DEFAULT_PERMUTATIONS = 12  # each also used reversed, so 24 orders per row
DEFAULT_TOP_SHARE = 0.05   # explain the top 5% of scores (alerts are ~0.3% to 1%)


@dataclass
class Explanations:
    baseline: dict[str, float]      # the "typical transaction": training medians
    baseline_score: float
    contributions: pd.DataFrame     # index transaction_id, one column per feature


def typical_transaction(train_features: pd.DataFrame, columns: tuple[str, ...]) -> pd.Series:
    """Training medians: a reference point the model sees as ordinary."""
    return train_features[list(columns)].median()


def shapley_values(model: AnomalyModel, features: pd.DataFrame, baseline: pd.Series,
                   n_permutations: int = DEFAULT_PERMUTATIONS, random_state: int = 0) -> np.ndarray:
    """Estimated Shapley contributions, shape (rows, model features).

    Rows of the result sum to ``score(row) - score(baseline)`` exactly, for
    any number of permutations: each order telescopes from the baseline to
    the row, and the estimate is an average of such orders.
    """
    cols = list(model.feature_columns)
    x = features[cols].to_numpy(dtype=float)
    n, d = x.shape
    if n == 0:
        return np.zeros((0, d))
    base = baseline[cols].to_numpy(dtype=float)
    rng = np.random.default_rng(random_state)
    orders = []
    for _ in range(max(1, n_permutations)):
        p = rng.permutation(d)
        orders += [p, p[::-1]]
    total = np.zeros((n, d))
    # Each model call has a fixed overhead (300 trees), so few rows (real-time
    # scoring) are explained with every order in one call; many rows (training)
    # one order at a time, to bound memory.
    group = len(orders) if n * len(orders) * (d + 1) <= 50_000 else 1
    for g in range(0, len(orders), group):
        chunk = orders[g:g + group]
        steps = np.empty((len(chunk), d + 1, n, d))
        for o, order in enumerate(chunk):
            cur = np.broadcast_to(base, (n, d)).copy()
            steps[o, 0] = cur
            for k, j in enumerate(order, start=1):
                cur[:, j] = x[:, j]
                steps[o, k] = cur
        s = model.score(pd.DataFrame(steps.reshape(-1, d), columns=cols)).reshape(len(chunk), d + 1, n)
        for o, order in enumerate(chunk):
            deltas = np.diff(s[o], axis=0)  # (d, n): change when feature order[k] is switched in
            total[:, order] += deltas.T
    return total / len(orders)


def explain(model: AnomalyModel, features: pd.DataFrame, scores: np.ndarray, train_mask: np.ndarray,
            top_share: float = DEFAULT_TOP_SHARE, n_permutations: int = DEFAULT_PERMUTATIONS,
            random_state: int = 0) -> Explanations:
    """Contributions for every row at or above the ``1 - top_share`` score quantile,
    and every flagged row, whichever set is larger."""
    if not 0 < top_share <= 1:
        raise ValueError("top_share must be in (0, 1]")
    cols = model.feature_columns
    baseline = typical_transaction(features[train_mask], cols)
    cut = min(np.quantile(scores, 1 - top_share), model.threshold)
    chosen = features[scores >= cut]
    values = shapley_values(model, chosen, baseline, n_permutations, random_state)
    base_score = float(model.score(pd.DataFrame([baseline[list(cols)]]))[0])
    return Explanations(
        baseline={c: float(baseline[c]) for c in cols},
        baseline_score=base_score,
        contributions=pd.DataFrame(values, index=chosen.index, columns=list(cols)),
    )


# --------------------------------------------------------------------------- #
# Checking the explanations against the injected patterns (evaluation only)
# --------------------------------------------------------------------------- #

# Which features *should* explain each synthetic anomaly pattern, written from
# the pattern descriptions in app/synthetic/anomalies.py before looking at
# any explanation. Used only to evaluate: never as model input.
PATTERN_FEATURES: dict[str, frozenset[str]] = {
    "amount_spike": frozenset({"amount_vs_category", "amount_vs_customer", "log_amount"}),
    "card_testing": frozenset({"txns_last_1h", "txns_last_24h", "same_merchant_last_1h",
                               "log_minutes_since_prev", "merchant_is_new"}),
    "impossible_travel": frozenset({"country_switch_speed", "is_foreign", "country_is_new"}),
    "unusual_hour": frozenset({"hour_rarity", "merchant_is_new"}),
    "account_takeover": frozenset({"is_round_amount", "category_rarity", "txns_last_1h", "txns_last_24h",
                                   "same_merchant_last_1h", "merchant_is_new"}),
}


def top_reasons(contributions: Mapping[str, float] | pd.Series, k: int = 3) -> list[tuple[str, float]]:
    """The ``k`` features that pushed the score up the most (positive only)."""
    items = contributions.items()
    pos = sorted(((str(n), float(v)) for n, v in items if v > 0), key=lambda nv: nv[1], reverse=True)
    return pos[:k]


def explanation_agreement(contributions: pd.DataFrame, anomaly_type: pd.Series, rows: pd.Index,
                          flagged: pd.Series) -> dict[str, dict]:
    """For flagged, labelled anomalies in ``rows``: how often is the top reason
    (and any of the top three) a feature that fits the injected pattern?

    A sanity check that the explanations point at the right evidence. High
    agreement doesn't prove the explanation is "true" (the features were
    designed with these patterns in mind), but low agreement would show that
    the model flags anomalies for the wrong reasons.
    """
    out: dict[str, dict] = {}
    idx = rows.intersection(contributions.index)
    kinds = anomaly_type.reindex(idx)
    for kind, expected in PATTERN_FEATURES.items():
        ids = kinds.index[(kinds == kind).to_numpy() & flagged.reindex(kinds.index).fillna(False).to_numpy()]
        if len(ids) == 0:
            continue
        reasons = [top_reasons(contributions.loc[i]) for i in ids]
        top1 = sum(1 for r in reasons if r and r[0][0] in expected)
        top3 = sum(1 for r in reasons if any(n in expected for n, _ in r))
        out[kind] = {"explained": len(ids), "top1": top1 / len(ids), "top3": top3 / len(ids)}
    return out
