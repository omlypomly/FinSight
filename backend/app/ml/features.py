"""Behavioural feature engineering for anomaly detection.

Every feature compares a transaction with the *same customer's earlier
history*. "Is $900 unusual?" has no global answer: it is routine for one
customer's rent and wildly out of character for another's coffee habit.

Two rules keep the features honest:

* **Causal (past-only).** A feature for a transaction at time *t* uses only
  that customer's transactions strictly before *t*. This matches how a real
  system scores a payment as it happens, and it stops information from the
  future (including later fraud) leaking into earlier rows.
* **No labels.** This module reads the ``transactions`` and ``customers``
  tables only. Ground-truth labels are joined in by :mod:`app.ml.evaluate`.

Only debits are scored. Credits here are pay cheques and pensions, and none of
the anomaly patterns involve money coming in.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURE_COLUMNS: tuple[str, ...] = (
    "log_amount",
    "amount_vs_category",
    "amount_vs_customer",
    "hour_rarity",
    "category_rarity",
    "merchant_is_new",
    "country_is_new",
    "is_foreign",
    "is_online",
    "is_round_amount",
    "txns_last_1h",
    "txns_last_24h",
    "same_merchant_last_1h",
    "log_minutes_since_prev",
    "country_switch_speed",
)

# Human-readable descriptions, used by the API and the model card.
FEATURE_DESCRIPTIONS: dict[str, str] = {
    "log_amount": "log(1 + amount)",
    "amount_vs_category": "log of amount / this customer's typical amount in this category",
    "amount_vs_customer": "log of amount / this customer's typical purchase overall",
    "hour_rarity": "how rarely this customer transacts in this 3-hour slot of the day",
    "category_rarity": "how rarely this customer spends in this category",
    "merchant_is_new": "first purchase from this merchant",
    "country_is_new": "first purchase in this country",
    "is_foreign": "country differs from the customer's home country",
    "is_online": "card-not-present (online) purchase",
    "is_round_amount": "amount of $100 or more that is a multiple of $50",
    "txns_last_1h": "this customer's purchases in the previous hour",
    "txns_last_24h": "this customer's purchases in the previous 24 hours",
    "same_merchant_last_1h": "purchases at this same merchant in the previous hour",
    "log_minutes_since_prev": "log(1 + minutes since this customer's previous purchase)",
    "country_switch_speed": "1 / (1 + hours) since an in-store purchase in a different country",
}

HOUR_SLOTS = 8  # 3-hour slots
# Smoothing for category rarity. A fixed constant, not "number of categories in
# the data": counting categories across the whole dataset would let future
# rows change past features (a test caught exactly that).
CATEGORY_PRIOR = 12
REQUIRED_TX_COLUMNS = {
    "transaction_id", "customer_id", "timestamp", "amount", "direction",
    "merchant_id", "category", "channel", "country",
}


def _prior_in_window(keys: np.ndarray, seconds: np.ndarray, window_s: int) -> np.ndarray:
    """Count earlier rows in the same group within ``window_s`` seconds.

    ``keys`` are integer group ids, and rows must be sorted by (key, seconds).
    Each group is shifted onto its own stretch of a single number line, far
    enough apart that windows never cross groups, so one vectorised
    ``searchsorted`` answers every row at once instead of a Python loop.
    """
    span = int(seconds.max() - seconds.min()) + window_s + 1 if len(seconds) else 1
    line = keys.astype(np.int64) * span + (seconds - (seconds.min() if len(seconds) else 0))
    first_in_window = np.searchsorted(line, line - window_s, side="left")
    return np.arange(len(line)) - first_in_window


def _prior_count(df: pd.DataFrame, by: list[str]) -> np.ndarray:
    """How many earlier rows share the values in ``by`` (df sorted by time)."""
    return df.groupby(by, sort=False).cumcount().to_numpy()


def _past_log_mean(df: pd.DataFrame, by: list[str]) -> pd.Series:
    """Mean of log(amount) over each group's *earlier* rows (NaN if none).

    The exponent of this is the geometric mean, a "typical amount" that one
    huge past purchase can't drag up as far as it would an arithmetic mean.
    """
    g = df.groupby(by, sort=False)["_log_amt"]
    prior_sum = g.cumsum() - df["_log_amt"]
    prior_n = g.cumcount()
    return (prior_sum / prior_n.replace(0, np.nan)).astype(float)


def build_features(transactions: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    """Return one row of features per debit, indexed by ``transaction_id``.

    Rows come back in the same order as the debits appear in ``transactions``
    sorted by time. Customers with no history yet get neutral values (a
    ratio of 0 on the log scale, i.e. "typical").
    """
    missing = REQUIRED_TX_COLUMNS - set(transactions.columns)
    if missing:
        raise ValueError(f"transactions is missing columns: {sorted(missing)}")
    if "home_country" not in customers.columns or "customer_id" not in customers.columns:
        raise ValueError("customers needs customer_id and home_country columns")

    df = transactions.loc[transactions["direction"] == "debit"].copy()
    if df.empty:
        return pd.DataFrame(columns=list(FEATURE_COLUMNS), index=pd.Index([], name="transaction_id"))

    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["amount"] = df["amount"].astype(float)
    df = df.sort_values(["customer_id", "timestamp", "transaction_id"], kind="stable").reset_index(drop=True)
    df["_log_amt"] = np.log1p(df["amount"])
    secs = (df["timestamp"].astype("datetime64[s]").astype(np.int64)).to_numpy()
    cust_key = df["customer_id"].astype("category").cat.codes.to_numpy()
    n_prior = _prior_count(df, ["customer_id"])

    out = pd.DataFrame(index=pd.Index(df["transaction_id"], name="transaction_id"))
    out["log_amount"] = df["_log_amt"].to_numpy()

    # Amount relative to what is normal for this customer.
    cust_mean = _past_log_mean(df, ["customer_id"])
    cat_mean = _past_log_mean(df, ["customer_id", "category"]).fillna(cust_mean)
    out["amount_vs_category"] = (df["_log_amt"] - cat_mean).fillna(0.0).to_numpy()
    out["amount_vs_customer"] = (df["_log_amt"] - cust_mean).fillna(0.0).to_numpy()

    # Rarity = -log(smoothed share of this customer's past purchases). Add-one
    # smoothing keeps a customer's first purchases from looking infinitely rare.
    df["_slot"] = df["timestamp"].dt.hour // (24 // HOUR_SLOTS)
    slot_n = _prior_count(df, ["customer_id", "_slot"])
    out["hour_rarity"] = -np.log((slot_n + 1) / (n_prior + HOUR_SLOTS))
    cat_n = _prior_count(df, ["customer_id", "category"])
    out["category_rarity"] = -np.log((cat_n + 1) / (n_prior + CATEGORY_PRIOR))

    # Novelty and context.
    out["merchant_is_new"] = (_prior_count(df, ["customer_id", "merchant_id"]) == 0).astype(float)
    out["country_is_new"] = (_prior_count(df, ["customer_id", "country"]) == 0).astype(float)
    home = df["customer_id"].map(customers.set_index("customer_id")["home_country"])
    out["is_foreign"] = (df["country"] != home).astype(float).to_numpy()
    out["is_online"] = (df["channel"] == "online").astype(float).to_numpy()
    amt = df["amount"].to_numpy()
    out["is_round_amount"] = ((amt >= 100) & (np.round(amt, 2) % 50 == 0)).astype(float)

    # Velocity. df is sorted by (customer, timestamp), which _prior_in_window needs.
    out["txns_last_1h"] = _prior_in_window(cust_key, secs, 3600)
    out["txns_last_24h"] = _prior_in_window(cust_key, secs, 86400)
    prev_secs = pd.Series(secs).groupby(cust_key).shift()
    out["log_minutes_since_prev"] = np.log1p(((secs - prev_secs) / 60).fillna(60 * 24 * 30)).to_numpy()

    # Same merchant in the last hour: needs (customer, merchant, time) order.
    pair_key = df.groupby(["customer_id", "merchant_id"], sort=False).ngroup().to_numpy()
    order = np.lexsort((secs, pair_key))
    same = np.empty(len(df), dtype=np.int64)
    same[order] = _prior_in_window(pair_key[order], secs[order], 3600)
    out["same_merchant_last_1h"] = same

    # Impossible travel: an in-store purchase shortly after an in-store
    # purchase in another country. Online purchases say nothing about where
    # the card-holder is, so only in-store rows count on both sides.
    in_store = df["channel"] == "in_store"
    store = df.loc[in_store, ["customer_id", "country"]].assign(_s=secs[in_store.to_numpy()])
    g = store.groupby("customer_id", sort=False)
    last_country = g["country"].shift()
    last_secs = g["_s"].shift()
    hours = (store["_s"] - last_secs) / 3600
    speed = np.where(
        last_country.notna() & (last_country != store["country"]), 1.0 / (1.0 + hours), 0.0
    )
    switch = np.zeros(len(df))
    switch[in_store.to_numpy()] = np.nan_to_num(speed)
    out["country_switch_speed"] = switch

    return out[list(FEATURE_COLUMNS)].astype(float)
