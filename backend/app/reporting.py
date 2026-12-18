"""The reporting centre: what the alert queue and the analysts' verdicts add up to.

Everything here is computed from three things a real fraud team has: the
model's alerts, the analysts' verdicts and random audits. It never reads the
synthetic ground truth. That is deliberate. The model lab reports accuracy
against hidden labels; this page reports what a team could actually measure
in production, where the truth only arrives through reviews:

* **Confirmed precision**: of the alerts reviewed, the share confirmed as
  fraud. Measurable from day one.
* **Estimated missed fraud**: recall can't be measured from alerts alone,
  because nobody looks at the purchases the model let through. Random audits
  of unflagged purchases give an unbiased sample of them, so
  ``fraud rate in audits x unflagged purchases`` estimates how much fraud
  slipped past, with a 95% Wilson interval because audits are few.
"""

from __future__ import annotations

import math
from datetime import datetime

import pandas as pd

from .ml.explain import top_reasons
from .ml.features import FEATURE_DESCRIPTIONS


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a proportion that behaves well for small n and p near 0."""
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def build_report(alerts: pd.DataFrame, audits: pd.DataFrame, unflagged_count: int) -> dict:
    """Aggregate the queue.

    ``alerts``: one row per flagged debit with ``transaction_id, timestamp,
    amount, category, merchant_name, score, contributions, verdict,
    reviewed_at`` (verdict and reviewed_at are null while open).
    ``audits``: verdicts on unflagged debits (``verdict`` column).
    """
    a = alerts.copy()
    a["timestamp"] = pd.to_datetime(a["timestamp"])
    a["amount"] = a["amount"].astype(float)
    a["reviewed"] = a["verdict"].notna()
    a["fraud"] = a["verdict"].eq("fraud")
    a["false_alarm"] = a["verdict"].eq("legitimate")
    a["hours_to_review"] = (pd.to_datetime(a["reviewed_at"]) - a["timestamp"]).dt.total_seconds() / 3600
    a["week"] = (a["timestamp"].dt.normalize() - pd.to_timedelta(a["timestamp"].dt.weekday, unit="D"))
    a["top_reason"] = [
        (top_reasons(c)[0][0] if c and top_reasons(c) else None) for c in a["contributions"]
    ]

    def summary(g: pd.DataFrame) -> dict:
        reviewed = int(g["reviewed"].sum())
        fraud = int(g["fraud"].sum())
        return {
            "alerts": int(len(g)),
            "reviewed": reviewed,
            "open": int(len(g) - reviewed),
            "confirmed_fraud": fraud,
            "false_alarms": int(g["false_alarm"].sum()),
            "precision": _ratio(fraud, reviewed),
            "confirmed_amount": round(float(g.loc[g["fraud"], "amount"].sum()), 2),
            "median_hours_to_review": (None if not reviewed
                                       else round(float(g["hours_to_review"].median()), 1)),
        }

    weeks = [{"week_start": wk.date().isoformat(), **summary(g)} for wk, g in a.groupby("week", sort=True)]

    n_audit = int(len(audits))
    audit_fraud = int(audits["verdict"].eq("fraud").sum()) if n_audit else 0
    lo, hi = wilson_interval(audit_fraud, n_audit)
    rate = _ratio(audit_fraud, n_audit)
    totals = summary(a)
    missed = None
    if rate is not None:
        missed = {
            "audited": n_audit,
            "fraud_found": audit_fraud,
            "rate": rate,
            "rate_low": lo,
            "rate_high": hi,
            "unflagged": unflagged_count,
            "estimate": round(rate * unflagged_count),
            "estimate_low": round(lo * unflagged_count),
            "estimate_high": round(hi * unflagged_count),
        }
        # Recall implied by the audit estimate: confirmed / (confirmed + missed).
        caught = totals["confirmed_fraud"]
        missed["implied_recall"] = _ratio(caught, caught + missed["estimate"])

    def breakdown(col: str, describe=None) -> list[dict]:
        rows = []
        for key, g in a[a["reviewed"]].groupby(col, sort=False):
            item = {col: key, "reviewed": int(len(g)), "confirmed_fraud": int(g["fraud"].sum()),
                    "false_alarms": int(g["false_alarm"].sum()), "precision": _ratio(int(g["fraud"].sum()), len(g))}
            if describe:
                item["description"] = describe(key)
            rows.append(item)
        return sorted(rows, key=lambda r: (-r["reviewed"], str(r[col])))

    merchants = (a[a["fraud"]].groupby("merchant_name")
                 .agg(confirmed_fraud=("fraud", "size"), amount=("amount", "sum"))
                 .sort_values(["confirmed_fraud", "amount"], ascending=False).head(8))
    open_alerts = a[~a["reviewed"]]
    return {
        "totals": totals,
        "weeks": weeks,
        "missed_fraud": missed,
        "by_category": breakdown("category"),
        "by_reason": breakdown("top_reason", lambda n: FEATURE_DESCRIPTIONS.get(n, n)),
        "top_merchants": [{"merchant_name": m, "confirmed_fraud": int(r.confirmed_fraud),
                           "amount": round(float(r.amount), 2)} for m, r in merchants.iterrows()],
        "backlog": {
            "open": int(len(open_alerts)),
            "oldest_open": None if open_alerts.empty else open_alerts["timestamp"].min().isoformat(),
            "highest_open_score": None if open_alerts.empty else round(float(open_alerts["score"].max()), 4),
        },
    }


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.1%}"


def render_briefing(report: dict, week: str | None, generated_at: datetime, run_id: str | None) -> str:
    """A one-page Markdown briefing for one week (default: the latest week with alerts)."""
    weeks = {w["week_start"]: w for w in report["weeks"]}
    if not weeks:
        return "# FinSight weekly fraud briefing\n\nNo alerts yet.\n"
    if week is None:
        week = max(weeks)
    if week not in weeks:
        raise KeyError(week)
    w = weeks[week]
    order = sorted(weeks)
    prev = weeks.get(order[order.index(week) - 1]) if order.index(week) > 0 else None
    t = report["totals"]
    lines = [
        f"# FinSight weekly fraud briefing: week of {week}",
        "",
        f"Generated {generated_at:%Y-%m-%d %H:%M} UTC from model run `{run_id or 'none'}`. "
        "Synthetic data; all figures come from alerts and analyst verdicts, not from hidden labels.",
        "",
        "## This week",
        "",
        "| | This week | Previous week |",
        "| --- | ---: | ---: |",
    ]
    for key, label, fmt in (
        ("alerts", "Alerts raised", "{:,}"),
        ("reviewed", "Reviewed", "{:,}"),
        ("confirmed_fraud", "Confirmed fraud", "{:,}"),
        ("false_alarms", "False alarms", "{:,}"),
        ("open", "Still open", "{:,}"),
        ("confirmed_amount", "Confirmed fraud amount (CAD)", "${:,.2f}"),
    ):
        lines.append(f"| {label} | {fmt.format(w[key])} | {fmt.format(prev[key]) if prev else '–'} |")
    lines.append(f"| Confirmed precision | {_pct(w['precision'])} | {_pct(prev['precision']) if prev else '–'} |")
    lines += ["", "## All time", "",
              f"- {t['alerts']:,} alerts, {t['reviewed']:,} reviewed, {t['open']:,} open.",
              f"- Confirmed precision {_pct(t['precision'])}: {t['confirmed_fraud']:,} fraud, "
              f"{t['false_alarms']:,} false alarms."]
    m = report["missed_fraud"]
    if m:
        lines.append(
            f"- Random audits found fraud in {m['fraud_found']} of {m['audited']:,} unflagged purchases "
            f"({_pct(m['rate'])}, 95% interval {_pct(m['rate_low'])} to {_pct(m['rate_high'])}). "
            f"That suggests about {m['estimate']:,} missed frauds among {m['unflagged']:,} unflagged purchases "
            f"({m['estimate_low']:,} to {m['estimate_high']:,}), an implied recall of {_pct(m['implied_recall'])}.")
    if report["by_reason"]:
        lines += ["", "## What the confirmed fraud looked like", "",
                  "Top reason given by the model, for reviewed alerts.", "",
                  "| Top reason | Reviewed | Fraud | False alarms | Precision |", "| --- | ---: | ---: | ---: | ---: |"]
        for r in report["by_reason"][:8]:
            lines.append(f"| {r.get('description') or r['top_reason']} | {r['reviewed']} | {r['confirmed_fraud']} | "
                         f"{r['false_alarms']} | {_pct(r['precision'])} |")
    if report["by_category"]:
        lines += ["", "## By category", "", "| Category | Reviewed | Fraud | False alarms | Precision |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for r in report["by_category"]:
            lines.append(f"| {r['category']} | {r['reviewed']} | {r['confirmed_fraud']} | {r['false_alarms']} | "
                         f"{_pct(r['precision'])} |")
    b = report["backlog"]
    lines += ["", "## Queue", "", f"{b['open']:,} alerts are open."]
    if b["oldest_open"]:
        lines[-1] += f" The oldest was raised {b['oldest_open'][:16].replace('T', ' ')}."
    return "\n".join(lines) + "\n"


__all__ = ["build_report", "render_briefing", "wilson_interval"]
