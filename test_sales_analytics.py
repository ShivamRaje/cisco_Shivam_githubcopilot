import json
from sales_analytics import create_app


def make_app_client():
    app = create_app()
    app.testing = True
    return app.test_client()


def test_crud_and_analytics_flow():
    c = make_app_client()

    # Create transactions
    txs = [
        {"id": "t1", "product_id": "p1", "customer_id": "c1", "amount": 100.0, "timestamp": "2025-01-01T10:00:00"},
        {"id": "t2", "product_id": "p1", "customer_id": "c2", "amount": 200.0, "timestamp": "2025-01-02T10:00:00"},
        {"id": "t3", "product_id": "p2", "customer_id": "c1", "amount": 50.0,  "timestamp": "2025-01-03T10:00:00"},
    ]
    for tx in txs:
        r = c.post("/transactions", data=json.dumps(tx), content_type="application/json")
        assert r.status_code == 201

    # Totals per product
    r = c.get("/analytics/totals-per-product")
    assert r.status_code == 200
    totals = r.get_json()
    assert totals["p1"] == 300.0
    assert totals["p2"] == 50.0

    # Top customers
    r = c.get("/analytics/top-customers?n=2")
    assert r.status_code == 200
    top = r.get_json()
    # top is sorted descending by total spend
    assert top[0][0] == "c2" and top[0][1] == 200.0
    assert top[1][0] == "c1" and top[1][1] == 150.0

    # Filtering by product
    r = c.get("/transactions?product_id=p1")
    assert r.status_code == 200
    items = r.get_json()
    assert len(items) == 2

    # Update transaction t1 amount
    r = c.put("/transactions/t1", data=json.dumps({"amount": 120.0}), content_type="application/json")
    assert r.status_code == 200
    r = c.get("/analytics/totals-per-product")
    totals = r.get_json()
    assert totals["p1"] == 320.0

    # Delete t2 and check aggregates
    r = c.delete("/transactions/t2")
    assert r.status_code == 204
    r = c.get("/analytics/totals-per-product")
    totals = r.get_json()
    assert totals["p1"] == 120.0

    # Filter by date range
    r = c.get("/transactions?start_ts=2025-01-02T00:00:00&end_ts=2025-01-03T23:59:59")
    assert r.status_code == 200
    items = r.get_json()
    # Now only t3 remains in range after deleting t2
    assert len(items) == 1
    assert items[0]["id"] == "t3"
