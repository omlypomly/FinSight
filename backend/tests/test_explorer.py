"""Tests for the transaction explorer API: search, filters, sorting, paging,
facets and CSV export. Expected values are computed independently with
pandas from the generated dataset and compared to what the API returns."""

import csv
import io
from decimal import Decimal

import pandas as pd
import pytest

from app.schemas import TransactionOut

URL = "/api/transactions"


@pytest.fixture(scope="module")
def df(dataset) -> pd.DataFrame:
    return dataset.transactions


def get(client, **params):
    r = client.get(URL, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_no_label_fields_leak(client, dataset):
    """The API must never reveal the ground-truth anomaly labels."""
    body = get(client, limit=500)
    allowed = set(TransactionOut.model_fields)
    assert all(set(item) == allowed for item in body["items"])
    labelled = dataset.labels["transaction_id"].iloc[0]
    one = client.get(f"{URL}/{labelled}").json()
    assert set(one) == allowed
    text = client.get(f"{URL}/export.csv", params={"q": labelled}).text.lower()
    # The model's score columns are allowed; the label columns and values are not.
    assert "anomaly_type" not in text and "anomaly_event_id" not in text
    assert not any(kind in text for kind in dataset.labels["anomaly_type"].unique())


def test_search_is_case_insensitive_over_merchant_names(client, df):
    merchant = df["merchant_name"].iloc[10]
    word = merchant.split()[0]
    body = get(client, q=word.lower(), limit=500)
    expected = df[
        df["merchant_name"].str.contains(word, case=False, regex=False)
        | df["transaction_id"].str.contains(word, case=False, regex=False)
        | df["customer_id"].str.contains(word, case=False, regex=False)
        | df["city"].str.contains(word, case=False, regex=False)
    ]
    assert body["total"] == len(expected) > 0


def test_search_by_transaction_id(client, df):
    tid = df["transaction_id"].iloc[42]
    body = get(client, q=tid)
    assert body["total"] == 1
    assert body["items"][0]["transaction_id"] == tid


def test_search_treats_wildcards_literally(client):
    # '%' and '_' are LIKE wildcards; escaped, they match nothing here.
    assert get(client, q="%")["total"] == 0
    assert get(client, q="_")["total"] == 0


def test_blank_search_is_ignored(client, df):
    assert get(client, q="   ")["total"] == len(df)


def test_multiple_categories(client, df):
    body = client.get(URL, params=[("category", "dining"), ("category", "coffee"), ("limit", 500)]).json()
    assert body["total"] == int(df["category"].isin(["dining", "coffee"]).sum())
    assert {i["category"] for i in body["items"]} <= {"dining", "coffee"}


def test_merchant_channel_country_filters(client, df):
    row = df[df["channel"] == "in_store"].iloc[0]
    body = get(client, merchant_id=row["merchant_id"], channel="in_store", country=row["country"].lower())
    expected = df[
        (df["merchant_id"] == row["merchant_id"])
        & (df["channel"] == "in_store")
        & (df["country"] == row["country"])
    ]
    assert body["total"] == len(expected)


def test_date_range_is_start_inclusive_end_exclusive(client, df):
    body = get(client, start="2026-02-01", end="2026-02-08")
    ts = pd.to_datetime(df["timestamp"])
    expected = df[(ts >= "2026-02-01") & (ts < "2026-02-08")]
    assert body["total"] == len(expected)


def test_totals_cover_all_matches_not_just_the_page(client, df):
    cust = df["customer_id"].iloc[0]
    body = get(client, customer_id=cust, limit=5)
    sub = df[df["customer_id"] == cust]
    debits = sub.loc[sub["direction"] == "debit", "amount"].sum()
    credits = sub.loc[sub["direction"] == "credit", "amount"].sum()
    assert len(body["items"]) == 5
    assert Decimal(body["debit_total"]) == pytest.approx(Decimal(str(round(debits, 2))), abs=Decimal("0.05"))
    assert Decimal(body["credit_total"]) == pytest.approx(Decimal(str(round(credits, 2))), abs=Decimal("0.05"))


def test_empty_result(client):
    body = get(client, q="no-such-merchant-xyz")
    assert body["total"] == 0 and body["items"] == []
    assert body["debit_total"] == "0.00"


@pytest.mark.parametrize("field", ["amount", "merchant_name", "category", "customer_id", "timestamp"])
@pytest.mark.parametrize("order", ["asc", "desc"])
def test_sorting(client, field, order):
    body = get(client, sort=field, order=order, limit=200)
    values = [i[field] for i in body["items"]]
    if field == "amount":
        values = [Decimal(v) for v in values]
    assert values == sorted(values, reverse=order == "desc")
    assert body["sort"] == field and body["order"] == order


def test_pages_do_not_overlap_or_skip(client, df):
    """Sorting by amount has many ties; the ID tiebreaker keeps pages stable."""
    seen: list[str] = []
    params = {"category": "coffee", "sort": "amount", "order": "asc", "limit": 37}
    total = get(client, **params)["total"]
    for offset in range(0, total, 37):
        seen += [i["transaction_id"] for i in get(client, offset=offset, **params)["items"]]
    assert len(seen) == len(set(seen)) == total


def test_offset_past_the_end(client, df):
    body = get(client, offset=len(df) + 10)
    assert body["items"] == [] and body["total"] == len(df)


@pytest.mark.parametrize(
    "params",
    [
        {"sort": "password"},
        {"order": "sideways"},
        {"channel": "fax"},
        {"country": "CAN"},
        {"q": "x" * 65},
        {"start": "2026-02-01", "end": "2026-02-01"},
        {"start": "not-a-date"},
        {"min_amount": -1},
    ],
)
def test_bad_parameters_are_rejected(client, params):
    assert client.get(URL, params=params).status_code == 422


def test_too_many_categories_rejected(client):
    params = [("category", f"c{i}") for i in range(21)]
    assert client.get(URL, params=params).status_code == 422


def test_facets(client, df):
    body = client.get(f"{URL}/facets").json()
    assert body["categories"] == sorted(df["category"].unique())
    assert {"online", "in_store"} <= set(body["channels"])
    assert "CA" in body["countries"]
    assert Decimal(body["max_amount"]) == pytest.approx(Decimal(str(df["amount"].max())), abs=Decimal("0.01"))
    assert body["timestamp"]["first"] <= body["timestamp"]["last"]


def test_facets_route_is_not_shadowed_by_id_route(client):
    # /transactions/{id} must not swallow /transactions/facets.
    assert client.get(f"{URL}/facets").status_code == 200


def test_export_csv_matches_filters(client, df):
    cust = df["customer_id"].iloc[0]
    r = client.get(f"{URL}/export.csv", params={"customer_id": cust, "sort": "amount", "order": "desc"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == int((df["customer_id"] == cust).sum()) == int(r.headers["x-total-count"])
    assert r.headers["x-truncated"] == "false"
    assert list(rows[0]) == list(TransactionOut.model_fields)
    amounts = [Decimal(x["amount"]) for x in rows]
    assert amounts == sorted(amounts, reverse=True)


def test_export_is_capped(client, df, monkeypatch):
    from app.api import transactions

    monkeypatch.setattr(transactions, "EXPORT_LIMIT", 10)
    r = client.get(f"{URL}/export.csv")
    assert len(list(csv.DictReader(io.StringIO(r.text)))) == 10
    assert r.headers["x-truncated"] == "true"
    assert int(r.headers["x-total-count"]) == len(df)


def test_export_validates_like_the_list(client):
    assert client.get(f"{URL}/export.csv", params={"sort": "nope"}).status_code == 422
