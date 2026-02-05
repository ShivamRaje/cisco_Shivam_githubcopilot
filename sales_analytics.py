from flask import Flask, request, jsonify
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass, asdict
from threading import RLock
from heapq import nlargest
from datetime import datetime


@dataclass
class Transaction:
	id: str
	product_id: str
	customer_id: str
	amount: float
	timestamp: str  # ISO 8601 string

	def to_dict(self) -> Dict[str, Any]:
		return asdict(self)


class SalesStore:
	"""
	Optimized in-memory store with O(1) CRUD and incremental aggregates.

	Time complexity improvements:
	- CRUD: O(1) average via hash maps
	- Total per product: O(1) read via maintained aggregates
	- Top customers: O(C log N) using heap nlargest on maintained aggregates
	- Filtering: O(k) where k is size of intersection of preindexed sets

	Space complexity improvements:
	- No duplicated transaction lists for analytics; only minimal indexes:
	  product_index[product_id] -> set(tx_id)
	  customer_index[customer_id] -> set(tx_id)
	- Aggregates: product_totals, customer_totals.
	"""

	def __init__(self) -> None:
		self._lock = RLock()
		self.transactions: Dict[str, Transaction] = {}
		self.product_index: Dict[str, set[str]] = {}
		self.customer_index: Dict[str, set[str]] = {}
		self.product_totals: Dict[str, float] = {}
		self.customer_totals: Dict[str, float] = {}

	def _index_add(self, tx: Transaction) -> None:
		self.product_index.setdefault(tx.product_id, set()).add(tx.id)
		self.customer_index.setdefault(tx.customer_id, set()).add(tx.id)

	def _index_remove(self, tx: Transaction) -> None:
		if tx.product_id in self.product_index:
			self.product_index[tx.product_id].discard(tx.id)
			if not self.product_index[tx.product_id]:
				del self.product_index[tx.product_id]
		if tx.customer_id in self.customer_index:
			self.customer_index[tx.customer_id].discard(tx.id)
			if not self.customer_index[tx.customer_id]:
				del self.customer_index[tx.customer_id]

	def _agg_add(self, tx: Transaction) -> None:
		self.product_totals[tx.product_id] = self.product_totals.get(tx.product_id, 0.0) + tx.amount
		self.customer_totals[tx.customer_id] = self.customer_totals.get(tx.customer_id, 0.0) + tx.amount

	def _agg_remove(self, tx: Transaction) -> None:
		# Subtract and clean up zeros to avoid dict growth
		new_p = self.product_totals.get(tx.product_id, 0.0) - tx.amount
		if new_p <= 0:
			self.product_totals.pop(tx.product_id, None)
		else:
			self.product_totals[tx.product_id] = new_p

		new_c = self.customer_totals.get(tx.customer_id, 0.0) - tx.amount
		if new_c <= 0:
			self.customer_totals.pop(tx.customer_id, None)
		else:
			self.customer_totals[tx.customer_id] = new_c

	def create(self, tx: Transaction) -> bool:
		with self._lock:
			if tx.id in self.transactions:
				return False
			self.transactions[tx.id] = tx
			self._index_add(tx)
			self._agg_add(tx)
			return True

	def read(self, tx_id: str) -> Optional[Transaction]:
		with self._lock:
			return self.transactions.get(tx_id)

	def update(self, tx_id: str, patch: Dict[str, Any]) -> Optional[Transaction]:
		with self._lock:
			old = self.transactions.get(tx_id)
			if not old:
				return None

			# Create updated transaction
			new = Transaction(
				id=tx_id,
				product_id=patch.get("product_id", old.product_id),
				customer_id=patch.get("customer_id", old.customer_id),
				amount=float(patch.get("amount", old.amount)),
				timestamp=patch.get("timestamp", old.timestamp),
			)

			# Update indexes and aggregates (remove old, add new)
			self._index_remove(old)
			self._agg_remove(old)

			self.transactions[tx_id] = new
			self._index_add(new)
			self._agg_add(new)
			return new

	def delete(self, tx_id: str) -> bool:
		with self._lock:
			tx = self.transactions.pop(tx_id, None)
			if not tx:
				return False
			self._index_remove(tx)
			self._agg_remove(tx)
			return True

	def filter_transactions(
		self,
		product_id: Optional[str] = None,
		customer_id: Optional[str] = None,
		min_amount: Optional[float] = None,
		max_amount: Optional[float] = None,
		start_ts: Optional[str] = None,
		end_ts: Optional[str] = None,
	) -> List[Transaction]:
		"""
		Efficient filtering via indexed intersection first, then attribute checks.
		"""
		with self._lock:
			candidate_ids: Optional[set[str]] = None
			if product_id and product_id in self.product_index:
				candidate_ids = set(self.product_index[product_id])
			if customer_id and customer_id in self.customer_index:
				customer_ids = self.customer_index[customer_id]
				candidate_ids = candidate_ids.intersection(customer_ids) if candidate_ids is not None else set(customer_ids)

			# If no index narrowed candidates, iterate keys (still O(n), but only then)
			if candidate_ids is None:
				candidate_ids = set(self.transactions.keys())

			def in_range(ts: str) -> bool:
				if not start_ts and not end_ts:
					return True
				try:
					dt = datetime.fromisoformat(ts)
					if start_ts:
						if dt < datetime.fromisoformat(start_ts):
							return False
					if end_ts:
						if dt > datetime.fromisoformat(end_ts):
							return False
					return True
				except Exception:
					return False

			out: List[Transaction] = []
			for tx_id in candidate_ids:
				tx = self.transactions.get(tx_id)
				if not tx:
					continue
				if product_id and tx.product_id != product_id:
					continue
				if customer_id and tx.customer_id != customer_id:
					continue
				if min_amount is not None and tx.amount < min_amount:
					continue
				if max_amount is not None and tx.amount > max_amount:
					continue
				if not in_range(tx.timestamp):
					continue
				out.append(tx)
			return out

	def totals_per_product(self) -> Dict[str, float]:
		with self._lock:
			# Return a shallow copy to avoid external mutation
			return dict(self.product_totals)

	def top_customers(self, n: int = 5) -> List[Tuple[str, float]]:
		with self._lock:
			# Use heap selection: O(C log n)
			return nlargest(n, self.customer_totals.items(), key=lambda kv: kv[1])


def create_app() -> Flask:
	app = Flask(__name__)
	store = SalesStore()

	@app.route("/transactions", methods=["POST"])
	def create_transaction():
		data = request.get_json(force=True, silent=True) or {}
		required = ["id", "product_id", "customer_id", "amount", "timestamp"]
		missing = [k for k in required if k not in data]
		if missing:
			return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400
		try:
			tx = Transaction(
				id=str(data["id"]),
				product_id=str(data["product_id"]),
				customer_id=str(data["customer_id"]),
				amount=float(data["amount"]),
				timestamp=str(data["timestamp"]),
			)
		except Exception as e:
			return jsonify({"error": f"Invalid payload: {e}"}), 400

		ok = store.create(tx)
		if not ok:
			return jsonify({"error": "Transaction with this id already exists"}), 409
		return jsonify(tx.to_dict()), 201

	@app.route("/transactions/<tx_id>", methods=["GET"])
	def get_transaction(tx_id: str):
		tx = store.read(tx_id)
		if not tx:
			return jsonify({"error": "Not found"}), 404
		return jsonify(tx.to_dict())

	@app.route("/transactions", methods=["GET"])
	def list_transactions():
		args = request.args
		product_id = args.get("product_id")
		customer_id = args.get("customer_id")
		min_amount = float(args.get("min_amount")) if args.get("min_amount") else None
		max_amount = float(args.get("max_amount")) if args.get("max_amount") else None
		start_ts = args.get("start_ts")
		end_ts = args.get("end_ts")
		out = [t.to_dict() for t in store.filter_transactions(product_id, customer_id, min_amount, max_amount, start_ts, end_ts)]
		return jsonify(out)

	@app.route("/transactions/<tx_id>", methods=["PUT"])
	def update_transaction(tx_id: str):
		data = request.get_json(force=True, silent=True) or {}
		updated = store.update(tx_id, data)
		if not updated:
			return jsonify({"error": "Not found"}), 404
		return jsonify(updated.to_dict())

	@app.route("/transactions/<tx_id>", methods=["DELETE"])
	def delete_transaction(tx_id: str):
		ok = store.delete(tx_id)
		if not ok:
			return jsonify({"error": "Not found"}), 404
		return ("", 204)

	@app.route("/analytics/totals-per-product", methods=["GET"])
	def totals_per_product():
		return jsonify(store.totals_per_product())

	@app.route("/analytics/top-customers", methods=["GET"])
	def top_customers():
		n = int(request.args.get("n", 5))
		return jsonify([[cid, total] for cid, total in store.top_customers(n)])

	# Health route for benchmarking
	@app.route("/health", methods=["GET"])
	def health():
		return jsonify({"status": "ok"})

	return app


if __name__ == "__main__":
	app = create_app()
	# Default port 5000
	app.run(host="0.0.0.0", port=5000)

