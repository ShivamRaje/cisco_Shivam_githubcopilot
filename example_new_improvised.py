"""Improvised transaction aggregation utilities.

This module improves on `example_new.py` with the following concerns addressed:
- Bug detection and input validation via `Order.from_mapping()`.
- Static-analysis friendly types and dataclasses.
- Code-review improvements: clear function boundaries, explicit error handling.
- Runtime monitoring: a lightweight `Metrics` collector and timing decorator.
- Security / operational hardening: `max_records` guard, amount bounds, strict mode.

The module intentionally avoids external dependencies so it can be used in
constrained environments; when available `psutil` will be used for an enhanced
health snapshot but it is optional.

API highlights:
- `total_per_customer(records, *, strict=False, max_records=None, metrics=None)`
- `Order.from_mapping(mapping, *, allow_partial=False)`
- `get_metrics()` returns a snapshot of runtime metrics

Designed for static analysis (mypy/pyright) and easy unit testing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Tuple
import logging
import time
import threading
import sys
import os

try:
    import psutil  # optional, for enhanced health checks
except Exception:
    psutil = None  # type: ignore

logger = logging.getLogger(__name__)
_LOG_HANDLER_CONFIGURED = False


def _ensure_logging():
    """Configure a basic logger if no handler is present (safe default)."""
    global _LOG_HANDLER_CONFIGURED
    if _LOG_HANDLER_CONFIGURED:
        return
    if not logger.handlers:
        h = logging.StreamHandler()
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        h.setFormatter(fmt)
        logger.addHandler(h)
        logger.setLevel(logging.INFO)
    _LOG_HANDLER_CONFIGURED = True


@dataclass(frozen=True)
class Order:
    order_id: int
    customer_id: int
    amount: float

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any], *, allow_partial: bool = False) -> "Order":
        """Safely construct an `Order` from an untrusted mapping.

        Validation / coercion rules:
        - `order_id` and `customer_id` are coerced to `int` and must be present
          unless `allow_partial` is True (in which case missing fields raise).
        - `amount` is coerced to `float`; missing amounts default to 0.0.
        - Rejects clearly invalid values and enforces sane bounds to prevent
          accidental DoS via extreme numbers.
        """
        if not isinstance(mapping, Mapping):
            raise TypeError("mapping must be a Mapping[str, Any]")

        # order_id
        if "order_id" not in mapping and not allow_partial:
            raise ValueError("order_id missing")
        try:
            order_id = int(mapping.get("order_id", 0))
        except (TypeError, ValueError):
            raise ValueError("invalid order_id")

        # customer_id
        if "customer_id" not in mapping and not allow_partial:
            raise ValueError("customer_id missing")
        try:
            customer_id = int(mapping.get("customer_id"))
        except (TypeError, ValueError):
            raise ValueError("invalid customer_id")

        # amount: default 0.0 when absent
        raw_amount = mapping.get("amount", 0)
        try:
            amount = float(raw_amount)
        except (TypeError, ValueError):
            raise ValueError("invalid amount")

        # Sane bounds: prevent huge numbers from causing issues downstream
        if abs(amount) > 1e12:
            raise ValueError("amount out of allowed range")

        return cls(order_id=order_id, customer_id=customer_id, amount=amount)


@dataclass
class Metrics:
    processed: int = 0
    skipped: int = 0
    errors: int = 0
    durations: List[float] = None

    def __post_init__(self):
        if self.durations is None:
            self.durations = []
        self._lock = threading.Lock()

    def record_processed(self) -> None:
        with self._lock:
            self.processed += 1

    def record_skipped(self) -> None:
        with self._lock:
            self.skipped += 1

    def record_error(self) -> None:
        with self._lock:
            self.errors += 1

    def record_duration(self, seconds: float) -> None:
        with self._lock:
            self.durations.append(seconds)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "processed": self.processed,
                "skipped": self.skipped,
                "errors": self.errors,
                "count_durations": len(self.durations),
                "avg_duration": (sum(self.durations) / len(self.durations)) if self.durations else 0.0,
            }


_GLOBAL_METRICS = Metrics()


def timeit_and_monitor(metrics: Optional[Metrics] = None):
    """Simple decorator factory to time function execution and capture exceptions."""

    def decorator(fn):
        def wrapper(*args, **kwargs):
            _ensure_logging()
            start = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
            except Exception:
                if metrics is not None:
                    metrics.record_error()
                _GLOBAL_METRICS.record_error()
                logger.exception("Exception in monitored function %s", fn.__name__)
                raise
            finally:
                elapsed = time.perf_counter() - start
                if metrics is not None:
                    metrics.record_duration(elapsed)
                _GLOBAL_METRICS.record_duration(elapsed)
            return result

        wrapper.__name__ = fn.__name__
        wrapper.__doc__ = fn.__doc__
        return wrapper

    return decorator


@timeit_and_monitor(metrics=_GLOBAL_METRICS)
def total_per_customer(
    records: Iterable[Mapping[str, Any]],
    *,
    strict: bool = False,
    max_records: Optional[int] = 100_000,
    metrics: Optional[Metrics] = None,
) -> Dict[int, float]:
    """Aggregate totals per customer with robust validation and monitoring.

    Parameters
    ----------
    records: Iterable[Mapping[str, Any]]
        Iterable of mappings representing orders.
    strict: bool
        When True, the function raises on the first malformed record. When
        False (default) malformed records are skipped and counted.
    max_records: Optional[int]
        If set, processing stops with an error if more than `max_records`
        records are supplied to protect against accidental DoS.
    metrics: Optional[Metrics]
        Optional per-call metrics collector; if provided it will be updated
        alongside the global collector.

    Returns
    -------
    Dict[int, float]
        Mapping from `customer_id` to the aggregated total amount.
    """
    _ensure_logging()
    totals: MutableMapping[int, float] = defaultdict(float)
    seen = 0

    for rec in records:
        seen += 1
        if max_records is not None and seen > max_records:
            logger.error("Exceeded max_records=%s, aborting", max_records)
            raise RuntimeError("exceeded max_records")

        try:
            order = Order.from_mapping(rec)
        except Exception as exc:  # defensive: capture ValueError/TypeError
            if strict:
                logger.error("Strict mode: invalid record at index %d: %s", seen - 1, exc)
                raise
            logger.debug("Skipping invalid record at index %d: %s", seen - 1, exc)
            _GLOBAL_METRICS.record_skipped()
            if metrics is not None:
                metrics.record_skipped()
            continue

        totals[order.customer_id] += order.amount
        _GLOBAL_METRICS.record_processed()
        if metrics is not None:
            metrics.record_processed()

    return dict(totals)


def get_metrics() -> Dict[str, Any]:
    """Return a snapshot of global runtime metrics and a light health report."""
    out = {"metrics": _GLOBAL_METRICS.snapshot(), "pid": os.getpid()}
    if psutil is not None:
        try:
            p = psutil.Process(os.getpid())
            mem = p.memory_info().rss
            out["memory_rss"] = mem
        except Exception:
            logger.debug("psutil failed to provide memory info")
    else:
        # best-effort approximate memory size of global objects
        try:
            out["approx_mem_bytes"] = sys.getsizeof(_GLOBAL_METRICS) + sum(sys.getsizeof(d) for d in _GLOBAL_METRICS.durations)
        except Exception:
            out["approx_mem_bytes"] = None
    return out


__all__ = ["Order", "total_per_customer", "Metrics", "get_metrics", "_GLOBAL_METRICS"]


if __name__ == "__main__":
    # Quick demo / smoke-run for developers
    _ensure_logging()
    logger.info("Running example demo for example_new_improvised")
    demo_orders = [
        {"order_id": 1, "customer_id": 101, "amount": 250},
        {"order_id": 2, "customer_id": "102", "amount": "300"},
        {"order_id": 3, "customer_id": 101, "amount": 450},
        {"order_id": 4, "customer_id": 103, "amount": 200},
        {"order_id": 5, "customer_id": 102, "amount": 150},
    ]

    metrics = Metrics()
    totals = total_per_customer(demo_orders, metrics=metrics)
    logger.info("Totals: %s", totals)
    logger.info("Metrics snapshot: %s", metrics.snapshot())