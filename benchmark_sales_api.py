import time
import json
import random
import threading
from typing import List
import requests


def produce_transactions(base_url: str, count: int) -> List[str]:
    ids = []
    for i in range(count):
        tx_id = f"btx-{i}-{int(time.time()*1000)}"
        payload = {
            "id": tx_id,
            "product_id": f"p{random.randint(1, 50)}",
            "customer_id": f"c{random.randint(1, 200)}",
            "amount": round(random.random() * 500, 2),
            "timestamp": "2025-01-01T00:00:00",
        }
        r = requests.post(f"{base_url}/transactions", json=payload)
        if r.status_code == 201:
            ids.append(tx_id)
    return ids


def benchmark(base_url: str, total: int = 5000, concurrency: int = 10):
    start = time.time()

    # Concurrent producers
    threads = []
    per_thread = total // concurrency
    for _ in range(concurrency):
        t = threading.Thread(target=produce_transactions, args=(base_url, per_thread))
        t.start()
        threads.append(t)
    for t in threads:
        t.join()

    mid = time.time()
    # Analytics endpoints latency
    r1 = requests.get(f"{base_url}/analytics/totals-per-product")
    r2 = requests.get(f"{base_url}/analytics/top-customers?n=10")
    r3 = requests.get(f"{base_url}/transactions?product_id=p1")
    end = time.time()

    print(json.dumps({
        "ingest_seconds": round(mid - start, 4),
        "analytics_seconds": round(end - mid, 4),
        "totals_products_count": len(r1.json()),
        "top_customers_count": len(r2.json()),
        "p1_filtered_count": len(r3.json()),
    }, indent=2))


if __name__ == "__main__":
    base = "http://127.0.0.1:5000"
    # Ensure server is running: python sales_analytics.py
    benchmark(base_url=base, total=5000, concurrency=10)
