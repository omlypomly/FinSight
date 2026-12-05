def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "ok"}


def test_summary(client, dataset):
    body = client.get("/api/summary").json()
    assert body["transaction_count"] == len(dataset.transactions)
    assert body["customer_count"] == len(dataset.customers)
    assert body["merchant_count"] == len(dataset.merchants)
    cats = {c["category"] for c in body["by_category"]}
    assert "groceries" in cats and "income" not in cats  # income is a credit
    assert "anomaly" not in str(body).lower()  # labels never exposed


def test_list_paginates(client, dataset):
    r = client.get("/api/transactions", params={"limit": 10, "offset": 5})
    body = r.json()
    assert r.status_code == 200
    assert body["total"] == len(dataset.transactions)
    assert len(body["items"]) == 10
    times = [i["timestamp"] for i in body["items"]]
    assert times == sorted(times, reverse=True)


def test_list_filters(client, dataset):
    cust = dataset.transactions["customer_id"].iloc[0]
    body = client.get(
        "/api/transactions", params={"customer_id": cust, "category": "groceries", "limit": 500}
    ).json()
    expected = dataset.transactions[
        (dataset.transactions["customer_id"] == cust) & (dataset.transactions["category"] == "groceries")
    ]
    assert body["total"] == len(expected)
    assert all(i["customer_id"] == cust and i["category"] == "groceries" for i in body["items"])


def test_amount_filter(client):
    body = client.get("/api/transactions", params={"min_amount": 1000, "limit": 500}).json()
    assert all(float(i["amount"]) >= 1000 for i in body["items"])


def test_get_one_and_404(client, dataset):
    tid = dataset.transactions["transaction_id"].iloc[3]
    assert client.get(f"/api/transactions/{tid}").json()["transaction_id"] == tid
    assert client.get("/api/transactions/T999999999").status_code == 404


def test_validation_errors(client):
    assert client.get("/api/transactions", params={"limit": 0}).status_code == 422
    assert client.get("/api/transactions", params={"limit": 501}).status_code == 422
    assert client.get("/api/transactions", params={"direction": "sideways"}).status_code == 422
    r = client.get("/api/transactions", params={"start": "2026-02-01", "end": "2026-01-01"})
    assert r.status_code == 422
    r = client.get("/api/transactions", params={"min_amount": 50, "max_amount": 10})
    assert r.status_code == 422
