"""Typed persistence layer for orders, positions, fills."""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any

# Order status — local-only states are LOCAL_PENDING, SUBMITTED, UNKNOWN.
# Everything else mirrors Binance ExecutionReport status values.
LOCAL_PENDING = "LOCAL_PENDING"   # written to DB, not yet submitted
SUBMITTED = "SUBMITTED"           # submission in flight, response unknown (e.g. network timeout)
NEW = "NEW"                       # Binance accepted
PARTIALLY_FILLED = "PARTIALLY_FILLED"
FILLED = "FILLED"
CANCELED = "CANCELED"
REJECTED = "REJECTED"
EXPIRED = "EXPIRED"
UNKNOWN = "UNKNOWN"               # reconciliation needed — divergence detected

TERMINAL_STATUSES = {FILLED, CANCELED, REJECTED, EXPIRED}
PRE_FINAL_STATUSES = {LOCAL_PENDING, SUBMITTED, NEW, PARTIALLY_FILLED, UNKNOWN}


@dataclass
class Order:
    client_order_id: str
    symbol: str
    side: str
    type: str
    quantity: float
    strategy_id: str
    signal_hash: str
    status: str = LOCAL_PENDING
    price: float | None = None
    binance_order_id: int | None = None
    executed_qty: float = 0.0
    submitted_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    last_update_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    raw_response: dict[str, Any] | None = None


def insert_order(conn: sqlite3.Connection, order: Order) -> None:
    conn.execute(
        """
        INSERT INTO orders (
            client_order_id, binance_order_id, symbol, side, type,
            price, quantity, status, executed_qty,
            strategy_id, signal_hash,
            submitted_at_ms, last_update_ms, raw_response
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            order.client_order_id, order.binance_order_id, order.symbol, order.side, order.type,
            order.price, order.quantity, order.status, order.executed_qty,
            order.strategy_id, order.signal_hash,
            order.submitted_at_ms, order.last_update_ms,
            json.dumps(order.raw_response) if order.raw_response else None,
        ),
    )


def update_order_status(
    conn: sqlite3.Connection,
    client_order_id: str,
    status: str,
    *,
    binance_order_id: int | None = None,
    executed_qty: float | None = None,
    raw_response: dict[str, Any] | None = None,
) -> None:
    fields = ["status = ?", "last_update_ms = ?"]
    values: list[Any] = [status, int(time.time() * 1000)]
    if binance_order_id is not None:
        fields.append("binance_order_id = ?")
        values.append(binance_order_id)
    if executed_qty is not None:
        fields.append("executed_qty = ?")
        values.append(executed_qty)
    if raw_response is not None:
        fields.append("raw_response = ?")
        values.append(json.dumps(raw_response))
    values.append(client_order_id)
    conn.execute(f"UPDATE orders SET {', '.join(fields)} WHERE client_order_id = ?", values)


def get_order(conn: sqlite3.Connection, client_order_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM orders WHERE client_order_id = ?", (client_order_id,)
    ).fetchone()


def list_pre_final(conn: sqlite3.Connection, symbol: str | None = None) -> list[sqlite3.Row]:
    placeholders = ",".join("?" * len(PRE_FINAL_STATUSES))
    sql = f"SELECT * FROM orders WHERE status IN ({placeholders})"
    args: list[Any] = list(PRE_FINAL_STATUSES)
    if symbol:
        sql += " AND symbol = ?"
        args.append(symbol)
    return conn.execute(sql, args).fetchall()


def upsert_position(
    conn: sqlite3.Connection, symbol: str, quantity: float, entry_price: float | None
) -> None:
    conn.execute(
        """
        INSERT INTO positions (symbol, quantity, entry_price, last_update_ms)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            quantity = excluded.quantity,
            entry_price = excluded.entry_price,
            last_update_ms = excluded.last_update_ms
        """,
        (symbol, quantity, entry_price, int(time.time() * 1000)),
    )


def list_positions(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM positions WHERE quantity != 0").fetchall()
