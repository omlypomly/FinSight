"""The Model Lab endpoint: aggregates only, and the IEEE-CIS numbers match the reports."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.api.model import IEEE_SUMMARY

DOCS = Path(__file__).resolve().parents[2] / "docs"


def test_lab_before_training(client):
    lab = client.get("/api/lab").json()
    assert lab["explained_alerts"] == 0 and lab["feature_impact"] == []
    assert lab["ieee"]["leaderboard"]


def test_lab_is_read_only(client):
    for method in ("post", "put", "delete"):
        assert getattr(client, method)("/api/lab").status_code == 405


def _rows(markdown: str) -> dict[str, list[str]]:
    """Table rows keyed by their first cell (bold and italics stripped)."""
    out = {}
    for line in markdown.splitlines():
        if line.startswith("| ") and not line.startswith("| ---"):
            cells = [c.strip().strip("*") for c in line.strip("|").split("|")]
            out.setdefault(cells[0], cells[1:])
    return out


def _pct(cell: str) -> float:
    return round(float(cell.rstrip("%")) / 100, 3)


def test_ieee_summary_matches_generated_reports():
    summary = json.loads(IEEE_SUMMARY.read_text())
    sup = _rows((DOCS / "ieee-cis-supervised.md").read_text())
    names = {"Supervised model": "Supervised model (this module)"}
    for row in summary["leaderboard"]:
        pr, roc, prec, rec = sup[names.get(row["model"], row["model"])][:4]
        assert (row["pr_auc"], row["roc_auc"]) == (float(pr), float(roc))
        assert (row["precision"], row["recall"]) == (_pct(prec), _pct(rec))
    for row in summary["ablations"]:
        cells = sup[row["group"]]
        assert row["features"] == int(cells[0]) and row["pr_auc"] == float(cells[1])
        assert (row["precision"], row["recall"]) == (_pct(cells[-2]), _pct(cells[-1]))
    for row in summary["seen_vs_new"]:
        n, rate, pr, prec, rec, forest = sup[row["rows"]]
        assert row["transactions"] == int(n.replace(",", "")) and row["fraud_rate"] == _pct(rate)
        assert (row["pr_auc"], row["forest_pr_auc"]) == (float(pr), float(forest))
        assert (row["precision"], row["recall"]) == (_pct(prec), _pct(rec))

    # The external-validation report has one section per customer key, with the same model names.
    text = (DOCS / "ieee-cis-validation.md").read_text()
    sections = re.split(r"^## Customer proxy: ", text, flags=re.M)[1:]
    assert len(sections) == len(summary["forest_by_key"])
    for section, key in zip(sections, summary["forest_by_key"]):
        assert section.startswith(key["key"].replace("first-use day", "first-use day (")) or section.startswith(key["key"])
        rows = _rows(section)
        for model, pr in key["models"].items():
            assert float(rows[model][0]) == pr
        assert f"{key['customers']:,} pseudo-customers" in section
