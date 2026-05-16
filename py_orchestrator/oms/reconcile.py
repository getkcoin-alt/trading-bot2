"""Boot-time reconciliation — sync local SQLite state against Binance ground truth.

Three passes:
  1. For each non-terminal local order, query Binance: align status or mark REJECTED if absent.
  2. For each Binance open order, ensure we have it locally; record divergences as UNKNOWN.
  3. Pull positionRisk → upsert positions table.
"""
from __future__ import annotations

import logging
import sqlite3

from py_orchestrator.connectivity.rest import RestClient
from py_orchestrator.oms import store
from py_orchestrator.oms.db import transaction

log = logging.getLogger(__name__)

ERR_UNKNOWN_ORDER = -2013  # Binance: "Order does not exist"


def _query_binance_order(rest: RestClient, symbol: str, client_order_id: str) -> dict | None:
    resp = rest.signed("GET", "/fapi/v1/order", {
        "symbol": symbol,
        "origClientOrderId": client_order_id,
    })
    if resp.status_code == 200:
        return resp.json()
    body = resp.json() if resp.text else {}
    if body.get("code") == ERR_UNKNOWN_ORDER:
        return None
    log.error("query failed for %s: HTTP %s body=%s", client_order_id, resp.status_code, resp.text)
    resp.raise_for_status()
    return None


def reconcile_orders(conn: sqlite3.Connection, rest: RestClient) -> dict[str, int]:
    counts = {"checked": 0, "aligned": 0, "rejected_locally": 0, "divergent": 0}
    pre_final = store.list_pre_final(conn)
    for row in pre_final:
        counts["checked"] += 1
        remote = _query_binance_order(rest, row["symbol"], row["client_order_id"])
        if remote is None:
            with transaction(conn):
                store.update_order_status(conn, row["client_order_id"], store.REJECTED)
            counts["rejected_locally"] += 1
            log.info("local %s never reached Binance → REJECTED", row["client_order_id"])
            continue
        if remote["status"] != row["status"] or remote.get("executedQty"):
            with transaction(conn):
                store.update_order_status(
                    conn, row["client_order_id"], remote["status"],
                    binance_order_id=int(remote["orderId"]),
                    executed_qty=float(remote.get("executedQty", 0)),
                    raw_response=remote,
                )
            counts["aligned"] += 1
            log.info(
                "aligned %s: local=%s → remote=%s executed=%s",
                row["client_order_id"], row["status"], remote["status"], remote.get("executedQty"),
            )
    return counts


def reconcile_open_orders(conn: sqlite3.Connection, rest: RestClient, symbol: str) -> int:
    """Find Binance-open orders we have no record of."""
    resp = rest.signed("GET", "/fapi/v1/openOrders", {"symbol": symbol})
    resp.raise_for_status()
    open_orders = resp.json()
    divergent = 0
    for o in open_orders:
        existing = store.get_order(conn, o["clientOrderId"])
        if existing is None:
            log.warning(
                "Binance has open order we don't know about: id=%s clientId=%s symbol=%s",
                o["orderId"], o["clientOrderId"], o["symbol"],
            )
            divergent += 1
            with transaction(conn):
                store.insert_order(
                    conn,
                    store.Order(
                        client_order_id=o["clientOrderId"],
                        symbol=o["symbol"],
                        side=o["side"],
                        type=o["type"],
                        quantity=float(o["origQty"]),
                        price=float(o.get("price") or 0) or None,
                        status=store.UNKNOWN,
                        binance_order_id=int(o["orderId"]),
                        executed_qty=float(o.get("executedQty", 0)),
                        strategy_id="reconciled",
                        signal_hash="unknown",
                        raw_response=o,
                    ),
                )
    return divergent


def reconcile_positions(conn: sqlite3.Connection, rest: RestClient) -> int:
    resp = rest.signed("GET", "/fapi/v2/positionRisk", {})
    resp.raise_for_status()
    n = 0
    with transaction(conn):
        for p in resp.json():
            qty = float(p["positionAmt"])
            entry = float(p["entryPrice"]) if float(p["entryPrice"]) > 0 else None
            store.upsert_position(conn, p["symbol"], qty, entry)
            if qty != 0:
                n += 1
    return n


def reconcile_all(conn: sqlite3.Connection, rest: RestClient, symbols: list[str]) -> dict:
    log.info("=== reconciliation start ===")
    order_counts = reconcile_orders(conn, rest)
    log.info("orders: %s", order_counts)
    divergences = 0
    for sym in symbols:
        divergences += reconcile_open_orders(conn, rest, sym)
    log.info("divergent open orders found: %d", divergences)
    positions = reconcile_positions(conn, rest)
    log.info("non-zero positions: %d", positions)
    log.info("=== reconciliation done ===")
    return {"orders": order_counts, "divergent": divergences, "positions": positions}
