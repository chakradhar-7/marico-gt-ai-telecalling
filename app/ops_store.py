"""SQLite operational store: everything the agent writes during calls.

Master data stays in the workbook; this store holds the outcomes of calls:
orders (and the stock they reserve), callbacks, complaints, escalations,
do-not-call updates, market insights and call logs. A production system would
put these behind the distributor OMS / CRM APIs; the table shapes mirror those
integration payloads.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    call_id TEXT PRIMARY KEY,
    retailer_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    outcome TEXT,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    call_id TEXT,
    retailer_id TEXT NOT NULL,
    distributor_id TEXT NOT NULL,
    status TEXT NOT NULL,
    order_value_inr INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    order_id TEXT NOT NULL,
    distributor_id TEXT NOT NULL,
    sku_id TEXT NOT NULL,
    units INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,              -- callback | escalation | complaint | insight | dnc
    call_id TEXT,
    retailer_id TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_res ON reservations(distributor_id, sku_id);
CREATE INDEX IF NOT EXISTS idx_tasks ON tasks(kind, retailer_id);
"""

TASK_KINDS = ("callback", "escalation", "complaint", "insight", "dnc")


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


class OpsStore:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    # ------------------------------------------------------------ utilities
    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def reset(self) -> None:
        """Clear all operational data (demo / test helper)."""
        with self._lock:
            for t in ("calls", "orders", "reservations", "tasks"):
                self._conn.execute(f"DELETE FROM {t}")
            self._conn.commit()

    # --------------------------------------------------------- reservations
    def reserved_units(self, distributor_id: str, sku_id: str) -> int:
        rows = self._query(
            "SELECT COALESCE(SUM(units), 0) AS u FROM reservations WHERE distributor_id=? AND sku_id=?",
            (distributor_id, sku_id),
        )
        return int(rows[0]["u"])

    # --------------------------------------------------------------- orders
    def save_order(self, order: dict[str, Any]) -> None:
        """Persist a confirmed order and reserve its stock atomically."""
        with self._lock:
            self._conn.execute(
                "INSERT INTO orders(order_id, call_id, retailer_id, distributor_id, status, order_value_inr, "
                "created_at, payload) VALUES (?,?,?,?,?,?,?,?)",
                (
                    order["order_id"], order.get("call_id"), order["retailer"]["retailer_id"],
                    order["distributor_id"], order["status"], int(order["order_value_inr"]),
                    order["created_at"], json.dumps(order, ensure_ascii=False),
                ),
            )
            for line in order["lines"]:
                self._conn.execute(
                    "INSERT INTO reservations(order_id, distributor_id, sku_id, units, created_at) VALUES (?,?,?,?,?)",
                    (order["order_id"], order["distributor_id"], line["sku_id"], int(line["quantity_units"]),
                     order["created_at"]),
                )
            self._conn.commit()

    def update_order_payload(self, order: dict[str, Any]) -> None:
        self._exec(
            "UPDATE orders SET status=?, payload=? WHERE order_id=?",
            (order["status"], json.dumps(order, ensure_ascii=False), order["order_id"]),
        )

    def count_orders_for_day(self, day: str) -> int:
        rows = self._query("SELECT COUNT(*) AS n FROM orders WHERE order_id LIKE ?", (f"ORD-{day}-%",))
        return int(rows[0]["n"])

    def list_orders(self, retailer_id: str | None = None) -> list[dict[str, Any]]:
        if retailer_id:
            rows = self._query("SELECT payload FROM orders WHERE retailer_id=? ORDER BY created_at", (retailer_id,))
        else:
            rows = self._query("SELECT payload FROM orders ORDER BY created_at")
        return [json.loads(r["payload"]) for r in rows]

    # ---------------------------------------------------------------- tasks
    def add_task(self, kind: str, retailer_id: str, call_id: str | None, payload: dict[str, Any],
                 status: str = "OPEN") -> dict[str, Any]:
        assert kind in TASK_KINDS, kind
        task_id = f"{kind[:3].upper()}-{uuid.uuid4().hex[:8].upper()}"
        record = {"task_id": task_id, "kind": kind, "retailer_id": retailer_id, "call_id": call_id,
                  "status": status, "created_at": now_iso(), **payload}
        self._exec(
            "INSERT INTO tasks(task_id, kind, call_id, retailer_id, status, created_at, payload) VALUES (?,?,?,?,?,?,?)",
            (task_id, kind, call_id, retailer_id, status, record["created_at"], json.dumps(record, ensure_ascii=False)),
        )
        return record

    def list_tasks(self, kind: str | None = None, retailer_id: str | None = None) -> list[dict[str, Any]]:
        sql, params = "SELECT payload FROM tasks WHERE 1=1", []
        if kind:
            sql += " AND kind=?"
            params.append(kind)
        if retailer_id:
            sql += " AND retailer_id=?"
            params.append(retailer_id)
        sql += " ORDER BY created_at"
        return [json.loads(r["payload"]) for r in self._query(sql, tuple(params))]

    def dnc_override(self, retailer_id: str) -> bool:
        return bool(self._query("SELECT 1 FROM tasks WHERE kind='dnc' AND retailer_id=? LIMIT 1", (retailer_id,)))

    # ---------------------------------------------------------------- calls
    def save_call(self, call: dict[str, Any]) -> None:
        self._exec(
            "INSERT OR REPLACE INTO calls(call_id, retailer_id, started_at, ended_at, outcome, payload) "
            "VALUES (?,?,?,?,?,?)",
            (call["call_id"], call["retailer_id"], call["started_at"], call.get("ended_at"), call.get("outcome"),
             json.dumps(call, ensure_ascii=False)),
        )

    def list_calls(self) -> list[dict[str, Any]]:
        rows = self._query("SELECT payload FROM calls ORDER BY started_at")
        return [json.loads(r["payload"]) for r in rows]

    def get_call(self, call_id: str) -> dict[str, Any] | None:
        rows = self._query("SELECT payload FROM calls WHERE call_id=?", (call_id,))
        return json.loads(rows[0]["payload"]) if rows else None
