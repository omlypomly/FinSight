"""Synthetic card-transaction generator.

How the data is built
---------------------
1. **Merchants** - a fixed fictional catalogue: one branch per home city for
   store brands, one national record for online-only brands, plus local
   merchants in travel destinations and in fraud-only locations.
2. **Customers** - each gets a persona (student, family, ...), a home city, a
   personal spend scale, personal category preferences, and a short list of
   *favourite* merchants per category (people are creatures of habit).
3. **Normal behaviour** - per customer, per day:
   * discretionary purchases: Poisson daily counts (busier on weekends),
     category drawn from the customer's preferences, amount drawn from a
     log-normal distribution, hour drawn from a category-specific daily rhythm;
   * recurring flows: pay cheques, rent/mortgage, utilities (seasonal) and
     subscriptions (fixed price, fixed day);
   * legitimate oddities: trips (domestic and abroad) and occasional
     big-ticket purchases. These are *not* labelled anomalous, so a future
     model cannot cheat by flagging "anything foreign" or "anything large".
4. **Anomalies** - injected afterwards by :mod:`app.synthetic.anomalies` and
   returned as a separate ground-truth label table.

Everything is driven by one ``numpy.random.Generator`` seeded from the
config, so the same config always reproduces the same dataset.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, model_validator

from . import catalog
from .anomalies import inject_anomalies

TRANSACTION_COLUMNS = [
    "transaction_id",
    "customer_id",
    "timestamp",
    "amount",
    "direction",
    "currency",
    "merchant_id",
    "merchant_name",
    "category",
    "channel",
    "city",
    "country",
]

MAX_SPAN_DAYS = 3 * 366


class GeneratorConfig(BaseModel):
    """Validated parameters for one generation run."""

    n_customers: int = Field(500, ge=1, le=50_000)
    start_date: date = date(2026, 1, 1)
    end_date: date = date(2026, 6, 30)  # inclusive
    seed: int = 42
    anomaly_rate: float = Field(
        0.01, ge=0.0, le=0.2, description="Target share of transactions that are injected anomalies."
    )

    @model_validator(mode="after")
    def _check_dates(self) -> "GeneratorConfig":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        if (self.end_date - self.start_date).days > MAX_SPAN_DAYS:
            raise ValueError(f"date range must be at most {MAX_SPAN_DAYS} days")
        return self

    @property
    def n_days(self) -> int:
        return (self.end_date - self.start_date).days + 1


@dataclass
class SyntheticDataset:
    customers: pd.DataFrame
    merchants: pd.DataFrame
    transactions: pd.DataFrame  # features only, no labels
    labels: pd.DataFrame  # ground truth: transaction_id, anomaly_type, anomaly_event_id


# --------------------------------------------------------------------------- #
# Merchants
# --------------------------------------------------------------------------- #


def build_merchants() -> pd.DataFrame:
    rows: list[dict] = []

    def add(name: str, category: str, city: str | None, country: str, online_only: bool) -> None:
        rows.append(
            {
                "merchant_id": f"M{len(rows) + 1:05d}",
                "name": name,
                "category": category,
                "city": city,
                "country": country,
                "online_only": online_only,
            }
        )

    for category, names in catalog.MERCHANT_NAMES.items():
        for name in names:
            if name in catalog.ONLINE_ONLY_MERCHANTS:
                add(name, category, None, "CA", True)
            else:
                for city in catalog.HOME_CITIES:
                    add(name, category, city.name, city.country, False)

    for city in catalog.TRAVEL_DESTINATIONS:
        for category, suffix in catalog.DESTINATION_SUFFIXES.items():
            if category != "electronics":
                add(f"{city.name} {suffix}", category, city.name, city.country, False)

    for city in catalog.FRAUD_LOCATIONS:
        for category in ("shopping", "electronics"):
            add(f"{city.name} {catalog.DESTINATION_SUFFIXES[category]}", category,
                city.name, city.country, False)

    for name, _price in catalog.SUBSCRIPTION_SERVICES:
        add(name, "subscriptions", None, "CA", True)
    for name in catalog.UTILITY_PROVIDERS:
        add(name, "utilities", None, "CA", False)
    add("Payroll Deposit", "income", None, "CA", False)
    add("Pension Deposit", "income", None, "CA", False)
    add("Rent / Mortgage Payment", "housing", None, "CA", False)

    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Customers
# --------------------------------------------------------------------------- #


def build_customers(cfg: GeneratorConfig, rng: np.random.Generator) -> pd.DataFrame:
    personas = list(catalog.PERSONAS.values())
    shares = np.array([p.share for p in personas])
    persona_idx = rng.choice(len(personas), size=cfg.n_customers, p=shares / shares.sum())

    city_w = np.array(catalog.HOME_CITY_WEIGHTS, dtype=float)
    city_idx = rng.choice(len(catalog.HOME_CITIES), size=cfg.n_customers, p=city_w / city_w.sum())

    rows = []
    for i in range(cfg.n_customers):
        p = personas[persona_idx[i]]
        city = catalog.HOME_CITIES[city_idx[i]]
        tenure_days = int(rng.integers(60, 365 * 12))
        rows.append(
            {
                "customer_id": f"C{i + 1:05d}",
                "persona": p.name,
                "home_city": city.name,
                "home_region": city.region,
                "home_country": city.country,
                "annual_income": round(float(rng.uniform(*p.annual_income)), -2),
                "spend_multiplier": round(float(rng.uniform(*p.spend_multiplier)), 3),
                "account_opened": cfg.start_date - timedelta(days=tenure_days),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Per-customer behaviour
# --------------------------------------------------------------------------- #


@dataclass
class _Ctx:
    """Shared lookup tables for one run."""

    cfg: GeneratorConfig
    rng: np.random.Generator
    merchants: pd.DataFrame
    days: pd.DatetimeIndex
    hour_p: dict[str, np.ndarray]
    by_cat_city: dict[tuple[str, str], list[int]]  # (category, city) -> merchant row idx
    online_by_cat: dict[str, list[int]]
    named: dict[str, int]  # merchant name (national) -> row idx


def _make_ctx(cfg: GeneratorConfig, rng: np.random.Generator, merchants: pd.DataFrame) -> _Ctx:
    by_cat_city: dict[tuple[str, str], list[int]] = {}
    online_by_cat: dict[str, list[int]] = {}
    named: dict[str, int] = {}
    for idx, m in merchants.iterrows():
        if m["online_only"]:
            online_by_cat.setdefault(m["category"], []).append(idx)
        if pd.isna(m["city"]):
            named[m["name"]] = idx
        else:
            by_cat_city.setdefault((m["category"], m["city"]), []).append(idx)
    hour_p = {}
    for name, c in catalog.CATEGORIES.items():
        w = np.asarray(c.hours, dtype=float) + 0.05  # tiny floor: any hour is possible
        hour_p[name] = w / w.sum()
    days = pd.date_range(cfg.start_date, cfg.end_date, freq="D")
    return _Ctx(cfg, rng, merchants, days, hour_p, by_cat_city, online_by_cat, named)


def _zipf_pick(rng: np.random.Generator, pool: list[int], k: int) -> tuple[list[int], np.ndarray]:
    """Choose k favourite merchants from pool with Zipf-like preference weights."""
    k = min(k, len(pool))
    chosen = list(rng.choice(pool, size=k, replace=False))
    w = 1.0 / np.arange(1, k + 1) ** 1.3
    return chosen, w / w.sum()


def _times(rng: np.random.Generator, day_ts: np.ndarray, hour_p: np.ndarray) -> np.ndarray:
    n = len(day_ts)
    hours = rng.choice(24, size=n, p=hour_p)
    secs = hours * 3600 + rng.integers(0, 3600, size=n)
    return day_ts + secs.astype("timedelta64[s]")


def _plan_trips(ctx: _Ctx, persona: catalog.Persona, home_city: str) -> list[tuple[int, int, catalog.City]]:
    """Return (start_day_idx, end_day_idx_exclusive, destination) trips."""
    rng = ctx.rng
    n_days = len(ctx.days)
    n_trips = rng.poisson(persona.trips_per_year * n_days / 365)
    trips = []
    for _ in range(n_trips):
        length = int(rng.integers(2, 9))
        if n_days <= length:
            continue
        start = int(rng.integers(0, n_days - length))
        if rng.random() < 0.5:
            options = [c for c in catalog.HOME_CITIES if c.name != home_city]
            dest = options[rng.integers(len(options))]
        else:
            w = np.array(catalog.TRAVEL_DESTINATION_WEIGHTS, dtype=float)
            dest = catalog.TRAVEL_DESTINATIONS[rng.choice(len(w), p=w / w.sum())]
        trips.append((start, start + length, dest))
    return trips


def _discretionary(ctx: _Ctx, cust: pd.Series) -> pd.DataFrame:
    rng = ctx.rng
    persona = catalog.PERSONAS[cust["persona"]]
    home = cust["home_city"]
    mult = cust["spend_multiplier"]

    # Personal category preferences = persona weights x multiplicative noise.
    cats = [c for c in persona.category_weights if c in catalog.CATEGORIES]
    base_w = np.array([persona.category_weights[c] for c in cats])
    pref = base_w * rng.gamma(shape=4.0, scale=0.25, size=len(cats))
    pref = pref / pref.sum()

    # Daily counts: Poisson with weekend boost and a personal activity level.
    activity = rng.lognormal(0.0, 0.25)
    dow = ctx.days.day_of_week.to_numpy()
    lam = persona.daily_txn_rate * activity * np.where(dow >= 5, persona.weekend_boost, 1.0)
    counts = rng.poisson(lam)
    day_idx = np.repeat(np.arange(len(ctx.days)), counts)
    n = len(day_idx)
    if n == 0:
        return pd.DataFrame()

    cat_arr = np.array(cats)[rng.choice(len(cats), size=n, p=pref)]

    # Location: home unless the day falls inside a trip.
    loc_city = np.full(n, home, dtype=object)
    loc_country = np.full(n, cust["home_country"], dtype=object)
    for start, end, dest in _plan_trips(ctx, persona, home):
        mask = (day_idx >= start) & (day_idx < end)
        loc_city[mask] = dest.name
        loc_country[mask] = dest.country

    # Favourite merchants per (category, city) are chosen lazily.
    favourites: dict[tuple[str, str], tuple[list[int], np.ndarray]] = {}
    merchant_idx = np.empty(n, dtype=np.int64)
    online = np.zeros(n, dtype=bool)
    amount = np.empty(n)
    ts = np.empty(n, dtype="datetime64[s]")
    day_ts = ctx.days.to_numpy().astype("datetime64[s]")

    for cat in np.unique(cat_arr):
        c = catalog.CATEGORIES[cat]
        sel = np.flatnonzero(cat_arr == cat)
        # amounts: log-normal around the personally scaled median
        amt = rng.lognormal(np.log(c.median_amount * mult), c.sigma, size=len(sel))
        amount[sel] = np.maximum(amt, c.min_amount)
        ts[sel] = _times(rng, day_ts[day_idx[sel]], ctx.hour_p[cat])
        is_online = rng.random(len(sel)) < c.online_share
        for j, row in zip(sel, is_online):
            city = loc_city[j]
            local = ctx.by_cat_city.get((cat, city), [])
            web = ctx.online_by_cat.get(cat, [])
            if (row or not local) and web:
                pool_key, pool = (cat, "__online__"), web
            elif local:
                pool_key, pool = (cat, city), local
            else:  # e.g. fuel while abroad: fall back to a home-city merchant
                pool_key, pool = (cat, home), ctx.by_cat_city[(cat, home)]
            if pool_key not in favourites:
                favourites[pool_key] = _zipf_pick(rng, pool, int(rng.integers(2, 5)))
            favs, w = favourites[pool_key]
            # 7% of the time people try somewhere new
            m = pool[rng.integers(len(pool))] if rng.random() < 0.07 else favs[rng.choice(len(favs), p=w)]
            merchant_idx[j] = m
            online[j] = bool(ctx.merchants.at[m, "online_only"]) or bool(row)

    # Big-ticket but legitimate purchases (furniture, laptops, flights).
    n_big = rng.poisson(1.0 * len(ctx.days) / 365)
    if n_big:
        big = rng.choice(n, size=min(n_big, n), replace=False)
        for j in big:
            if cat_arr[j] in ("shopping", "electronics", "travel"):
                amount[j] *= rng.uniform(5, 14)

    m = ctx.merchants.loc[merchant_idx]
    channel = np.where(online, "online", "in_store")
    # online merchants are national: report the card-holder's home location
    city = np.where(online, home, loc_city)
    country = np.where(online, cust["home_country"], loc_country)
    return pd.DataFrame(
        {
            "customer_id": cust["customer_id"],
            "timestamp": ts,
            "amount": np.round(amount, 2),
            "direction": "debit",
            "merchant_id": m["merchant_id"].to_numpy(),
            "merchant_name": m["name"].to_numpy(),
            "category": cat_arr,
            "channel": channel,
            "city": city,
            "country": country,
        }
    )


def _recurring(ctx: _Ctx, cust: pd.Series) -> pd.DataFrame:
    rng = ctx.rng
    persona = catalog.PERSONAS[cust["persona"]]
    rows: list[dict] = []
    m = ctx.merchants

    def add(day: pd.Timestamp, hour: int, amount: float, direction: str, midx: int,
            channel: str, category: str) -> None:
        rows.append(
            {
                "timestamp": day + pd.Timedelta(hours=hour, minutes=int(rng.integers(0, 60))),
                "amount": round(amount, 2),
                "direction": direction,
                "merchant_id": m.at[midx, "merchant_id"],
                "merchant_name": m.at[midx, "name"],
                "category": category,
                "channel": channel,
            }
        )

    days = ctx.days
    # --- income (net pay ~72% of gross) ---
    net_annual = cust["annual_income"] * 0.72
    if persona.pay_frequency == "biweekly":
        fridays = days[days.day_of_week == 4]
        pay_days = fridays[int(rng.integers(0, 2))::2]  # every second Friday
        per = net_annual / 26
        payer = ctx.named["Payroll Deposit"]
    else:
        pay_days = [d for d in days if d.day == 25]
        per = net_annual / 12
        payer = ctx.named["Pension Deposit"]
    for d in pay_days:
        add(d, int(rng.integers(2, 6)), per * rng.uniform(0.985, 1.015), "credit", payer,
            "transfer", "income")

    # --- housing: 1st of month, fixed amount ---
    rent = rng.uniform(*persona.housing_cost)
    for d in days[days.day == 1]:
        add(d, 6, rent, "debit", ctx.named["Rent / Mortgage Payment"], "pre_authorized", "housing")

    # --- utilities: seasonal (heating peaks in January) ---
    for provider in rng.choice(catalog.UTILITY_PROVIDERS, size=int(rng.integers(2, 5)), replace=False):
        base = rng.uniform(45, 140)
        bill_day = int(rng.integers(5, 26))
        for d in days[days.day == bill_day]:
            season = 1 + 0.35 * np.cos(2 * np.pi * (d.month - 1) / 12)
            amt = base * (season if "Gas" in provider or "Hydro" in provider else 1.0)
            add(d, 7, amt * rng.uniform(0.9, 1.1), "debit", ctx.named[provider], "pre_authorized",
                "utilities")

    # --- subscriptions: fixed price, fixed day ---
    k = int(rng.integers(persona.subscriptions[0], persona.subscriptions[1] + 1))
    picks = rng.choice(len(catalog.SUBSCRIPTION_SERVICES), size=min(k, len(catalog.SUBSCRIPTION_SERVICES)),
                       replace=False)
    for p in picks:
        name, price = catalog.SUBSCRIPTION_SERVICES[p]
        sub_day = int(rng.integers(1, 29))
        for d in days[days.day == sub_day]:
            add(d, int(rng.integers(0, 24)), price, "debit", ctx.named[name], "online", "subscriptions")

    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["customer_id"] = cust["customer_id"]
    df["city"] = cust["home_city"]
    df["country"] = cust["home_country"]
    return df


def _calibrate_to_budget(rng: np.random.Generator, disc: pd.DataFrame, recurring: pd.DataFrame) -> pd.DataFrame:
    """Scale discretionary spending so it fits the customer's income.

    Category amounts are sampled independently of income, so without this step
    a student could easily "spend" three times what they earn. Here each
    customer gets a target: their disposable income (pay minus rent, bills and
    subscriptions) times a personal saving/overspending factor. Discretionary
    The budget is met mainly by thinning the number of purchases (keeping
    each with probability ``target / total``) rather than shrinking every
    amount, so a coffee still costs what a coffee costs. A gentle amount
    adjustment (at most -25% / +50%) then closes the remaining gap.
    """
    if disc.empty or recurring.empty:
        return disc
    income = recurring.loc[recurring["direction"] == "credit", "amount"].sum()
    fixed = recurring.loc[recurring["direction"] == "debit", "amount"].sum()
    disposable = max(income - fixed, 0.15 * income)
    # Most people spend 60-95% of what is left; a few overspend slightly.
    target = disposable * rng.uniform(0.6, 1.05)
    keep_p = float(np.clip(target / disc["amount"].sum(), 0.2, 1.0))
    disc = disc[rng.random(len(disc)) < keep_p].copy()
    if disc.empty:
        return disc
    adjust = float(np.clip(target / disc["amount"].sum(), 0.75, 1.5))
    disc["amount"] = np.maximum(np.round(disc["amount"] * adjust, 2), 1.0)
    return disc


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #


def generate_dataset(cfg: GeneratorConfig | None = None) -> SyntheticDataset:
    """Generate customers, merchants, transactions and ground-truth labels."""
    cfg = cfg or GeneratorConfig()
    rng = np.random.default_rng(cfg.seed)

    merchants = build_merchants()
    customers = build_customers(cfg, rng)
    ctx = _make_ctx(cfg, rng, merchants)

    frames = []
    for _, cust in customers.iterrows():
        recurring = _recurring(ctx, cust)
        frames.append(recurring)
        frames.append(_calibrate_to_budget(rng, _discretionary(ctx, cust), recurring))
    normal = pd.concat([f for f in frames if not f.empty], ignore_index=True)
    normal["timestamp"] = pd.to_datetime(normal["timestamp"]).astype("datetime64[s]")
    normal["anomaly_type"] = None
    normal["anomaly_event_id"] = None

    injected = inject_anomalies(
        rng=rng,
        normal=normal,
        customers=customers,
        merchants=merchants,
        target_rows=int(round(cfg.anomaly_rate * len(normal))),
        window=(pd.Timestamp(cfg.start_date), pd.Timestamp(cfg.end_date) + pd.Timedelta(days=1)),
    )
    df = pd.concat([normal, injected], ignore_index=True) if not injected.empty else normal
    df["timestamp"] = pd.to_datetime(df["timestamp"]).astype("datetime64[s]")
    df["currency"] = "CAD"
    df = df.sort_values(["timestamp", "customer_id"], kind="stable").reset_index(drop=True)
    df["transaction_id"] = [f"T{i + 1:09d}" for i in range(len(df))]

    labels = df.loc[df["anomaly_type"].notna(), ["transaction_id", "anomaly_type", "anomaly_event_id"]]
    return SyntheticDataset(
        customers=customers,
        merchants=merchants,
        transactions=df[TRANSACTION_COLUMNS].reset_index(drop=True),
        labels=labels.reset_index(drop=True),
    )

