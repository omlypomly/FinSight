"""Injection of labelled anomalous behaviour into normal transaction data.

Each *event* is one realistic fraud or misuse pattern for one customer and may
produce several transactions. Every injected row carries ``anomaly_type`` and
``anomaly_event_id`` so a model can later be evaluated per transaction and per
event. The labels are ground truth for evaluation only: the anomaly detector
must never see them as input features.

Event types
-----------
``amount_spike``
    One purchase far above what this customer normally spends in that category.
``card_testing``
    A burst of tiny online charges minutes apart at an unfamiliar merchant,
    often followed by one large purchase once the card is "confirmed".
``impossible_travel``
    An in-store purchase abroad within a few hours of an in-store purchase at
    home - physically impossible for the real card-holder.
``unusual_hour``
    A high-value online purchase between 01:00 and 05:00 at a merchant the
    customer has never used.
``account_takeover``
    Several round-number money-service charges (gift cards, crypto,
    transfers) in quick succession.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import catalog

EVENT_WEIGHTS: dict[str, float] = {
    "amount_spike": 0.25,
    "card_testing": 0.20,
    "impossible_travel": 0.20,
    "unusual_hour": 0.15,
    "account_takeover": 0.20,
}

ANOMALY_TYPES = tuple(EVENT_WEIGHTS)


class _Builder:
    def __init__(self, rng, normal, customers, merchants, window):
        self.rng = rng
        self.normal = normal
        self.customers = customers.set_index("customer_id")
        self.merchants = merchants
        self.start, self.end = window
        self.rows: list[dict] = []
        self.n_events = 0
        # per-customer median amount per category - "what is typical for them"
        disc = normal[normal["category"].isin(catalog.CATEGORIES)]
        self.typical = disc.groupby(["customer_id", "category"])["amount"].median()
        self.used = normal.groupby("customer_id")["merchant_id"].agg(set)
        self.in_store_home = normal[
            (normal["channel"] == "in_store")
            & (normal["country"] == "CA")
        ]
        self.online_by_cat = {
            c: merchants[(merchants["category"] == c) & merchants["online_only"]]
            for c in ("shopping", "electronics", "entertainment", "money_services")
        }

    # -- helpers ----------------------------------------------------------- #
    def _typical(self, cust_id: str, category: str) -> float:
        try:
            return float(self.typical.loc[(cust_id, category)])
        except KeyError:
            mult = float(self.customers.at[cust_id, "spend_multiplier"])
            return catalog.CATEGORIES[category].median_amount * mult

    def _random_time(self) -> pd.Timestamp:
        span = (self.end - self.start).total_seconds()
        return self.start + pd.Timedelta(seconds=int(self.rng.uniform(0, span - 4 * 3600)))

    def _unfamiliar_online(self, cust_id: str, category: str) -> pd.Series:
        pool = self.online_by_cat[category]
        used = self.used.get(cust_id, set())
        fresh = pool[~pool["merchant_id"].isin(used)]
        pool = fresh if len(fresh) else pool
        return pool.iloc[int(self.rng.integers(len(pool)))]

    def _add(self, cust_id, ts, amount, merchant, channel, city, country, kind, event):
        self.rows.append(
            {
                "customer_id": cust_id,
                "timestamp": ts,
                "amount": round(float(max(amount, 0.5)), 2),
                "direction": "debit",
                "merchant_id": merchant["merchant_id"],
                "merchant_name": merchant["name"],
                "category": merchant["category"],
                "channel": channel,
                "city": city,
                "country": country,
                "anomaly_type": kind,
                "anomaly_event_id": event,
            }
        )

    def _home(self, cust_id):
        c = self.customers.loc[cust_id]
        return c["home_city"], c["home_country"]

    # -- event generators -------------------------------------------------- #
    def amount_spike(self, cust_id, event):
        category = str(self.rng.choice(["shopping", "electronics", "travel"]))
        amount = self._typical(cust_id, category) * self.rng.uniform(15, 45)
        city, country = self._home(cust_id)
        if self.rng.random() < 0.5 and category != "travel":
            local = self.merchants[(self.merchants["category"] == category)
                                   & (self.merchants["city"] == city)]
            m, channel = local.iloc[int(self.rng.integers(len(local)))], "in_store"
        else:
            pool = self.merchants[(self.merchants["category"] == category)
                                  & self.merchants["online_only"]]
            if pool.empty:
                pool = self.merchants[self.merchants["category"] == category]
            m, channel = pool.iloc[int(self.rng.integers(len(pool)))], "online"
        self._add(cust_id, self._random_time(), amount, m, channel, city, country,
                  "amount_spike", event)

    def card_testing(self, cust_id, event):
        city, country = self._home(cust_id)
        m = self._unfamiliar_online(cust_id, str(self.rng.choice(["shopping", "entertainment"])))
        ts = self._random_time()
        for _ in range(int(self.rng.integers(4, 11))):
            ts += pd.Timedelta(seconds=int(self.rng.integers(20, 600)))
            self._add(cust_id, ts, self.rng.uniform(0.5, 4.99), m, "online", city, country,
                      "card_testing", event)
        if self.rng.random() < 0.6:
            big = self._unfamiliar_online(cust_id, "electronics")
            ts += pd.Timedelta(minutes=int(self.rng.integers(5, 90)))
            self._add(cust_id, ts, self.rng.uniform(300, 2500), big, "online", city, country,
                      "card_testing", event)

    def impossible_travel(self, cust_id, event):
        anchors = self.in_store_home[self.in_store_home["customer_id"] == cust_id]
        if anchors.empty:
            return self.amount_spike(cust_id, event)
        anchor_ts = anchors["timestamp"].iloc[int(self.rng.integers(len(anchors)))]
        ts = pd.Timestamp(anchor_ts) + pd.Timedelta(minutes=int(self.rng.integers(30, 180)))
        if ts >= self.end:
            ts = pd.Timestamp(anchor_ts) - pd.Timedelta(minutes=int(self.rng.integers(30, 180)))
        loc = catalog.FRAUD_LOCATIONS[int(self.rng.integers(len(catalog.FRAUD_LOCATIONS)))]
        pool = self.merchants[self.merchants["city"] == loc.name]
        m = pool.iloc[int(self.rng.integers(len(pool)))]
        self._add(cust_id, ts, self.rng.uniform(150, 1500), m, "in_store", loc.name, loc.country,
                  "impossible_travel", event)

    def unusual_hour(self, cust_id, event):
        city, country = self._home(cust_id)
        category = str(self.rng.choice(["electronics", "money_services"]))
        m = self._unfamiliar_online(cust_id, category)
        day = self._random_time().normalize()
        ts = day + pd.Timedelta(seconds=int(self.rng.integers(1 * 3600, 5 * 3600)))
        amount = self._typical(cust_id, category) * self.rng.uniform(5, 20)
        self._add(cust_id, ts, amount, m, "online", city, country, "unusual_hour", event)

    def account_takeover(self, cust_id, event):
        city, country = self._home(cust_id)
        ts = self._random_time()
        for _ in range(int(self.rng.integers(2, 6))):
            ts += pd.Timedelta(minutes=int(self.rng.integers(3, 40)))
            m = self._unfamiliar_online(cust_id, "money_services")
            amount = float(self.rng.choice([200, 250, 300, 500, 750, 1000]))
            self._add(cust_id, ts, amount, m, "online", city, country, "account_takeover", event)


def inject_anomalies(
    rng: np.random.Generator,
    normal: pd.DataFrame,
    customers: pd.DataFrame,
    merchants: pd.DataFrame,
    target_rows: int,
    window: tuple[pd.Timestamp, pd.Timestamp],
) -> pd.DataFrame:
    """Create anomaly events until roughly ``target_rows`` rows exist."""
    if target_rows <= 0 or customers.empty:
        return pd.DataFrame()
    b = _Builder(rng, normal, customers, merchants, window)
    kinds = list(EVENT_WEIGHTS)
    probs = np.array(list(EVENT_WEIGHTS.values()))
    probs = probs / probs.sum()
    cust_ids = customers["customer_id"].to_numpy()
    while len(b.rows) < target_rows:
        kind = kinds[rng.choice(len(kinds), p=probs)]
        cust = str(cust_ids[rng.integers(len(cust_ids))])
        b.n_events += 1
        getattr(b, kind)(cust, f"E{b.n_events:06d}")
    return pd.DataFrame(b.rows)
