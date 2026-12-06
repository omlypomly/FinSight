"""A rule-based baseline, the kind of thing an analyst might write in an afternoon.

A model is only worth its complexity if it beats simple rules. These four
rules use the same features as the model, so the comparison is about *how*
the features are combined (fixed cut-offs versus a learned notion of
"normal"), not about what information each side gets.

The score is the number of rules that fire, plus a small tie-breaker from the
amount ratio so the rows can be ranked for PR-AUC. A transaction is flagged
when at least one rule fires.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

RULES: dict[str, str] = {
    "large_for_customer": "amount is at least 5x the customer's typical amount in the category, and over $100",
    "rapid_fire": "3 or more purchases by the customer in the previous hour",
    "new_country": "first purchase ever in this country",
    "big_new_merchant": "first purchase at this merchant, and over $500",
}

FLAG_THRESHOLD = 1.0


def rule_hits(features: pd.DataFrame) -> pd.DataFrame:
    """One boolean column per rule."""
    return pd.DataFrame(
        {
            "large_for_customer": (features["amount_vs_category"] >= np.log(5))
            & (features["log_amount"] > np.log1p(100)),
            "rapid_fire": features["txns_last_1h"] >= 3,
            "new_country": features["country_is_new"] == 1,
            "big_new_merchant": (features["merchant_is_new"] == 1)
            & (features["log_amount"] > np.log1p(500)),
        },
        index=features.index,
    )


def rule_scores(features: pd.DataFrame) -> pd.Series:
    hits = rule_hits(features).sum(axis=1).astype(float)
    tiebreak = 0.01 * features["amount_vs_category"].clip(0, 10) / 10
    return hits + tiebreak
