from collections import defaultdict
from typing import List, Dict, Mapping, Any


# Example dataset (small) used by the module when run directly.
orders = [
    {"order_id": 1, "customer_id": 101, "amount": 250},
    {"order_id": 2, "customer_id": 102, "amount": 300},
    {"order_id": 3, "customer_id": 101, "amount": 450},
    {"order_id": 4, "customer_id": 103, "amount": 200},
    {"order_id": 5, "customer_id": 102, "amount": 150},
]


def total_per_customer(records: List[Mapping[str, Any]]) -> Dict[int, float]:
    """Aggregate total `amount` per `customer_id`.

    This function is robust to common data issues:
    - skips records missing or invalid `customer_id`;
    - accepts numeric or numeric-string `amount` values (casts to float when possible);
    - treats missing `amount` as 0.

    Returns a mapping `customer_id -> total_amount` (floats).
    """
    totals: Dict[int, float] = defaultdict(float)
    for record in records:
        cid = record.get("customer_id")
        if cid is None:
            # skip malformed entries
            continue
        try:
            cid_int = int(cid)
        except (TypeError, ValueError):
            # skip entries with non-integer customer identifiers
            continue

        amt_raw = record.get("amount", 0)
        try:
            amt = float(amt_raw)
        except (TypeError, ValueError):
            # skip entries with non-numeric amounts
            continue

        totals[cid_int] += amt

    return dict(totals)


if __name__ == "__main__":
    print(total_per_customer(orders))