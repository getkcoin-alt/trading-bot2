"""High-level OMS — idempotent order placement and cancellation.

Flow:
  1. Persist intent (LOCAL_PENDING) — survives any crash from this point.
  2. Submit to Binance.
  3. On success → update to NEW + binance_order_id.
  4. On exception → mark SUBMITTED (status unknown). Reconciliation fixes it on next boot.
"""
from __future__ import annotations

import logging
import sqlite3
from typing import Any

from py_orchestrator.connectivity.rest import RestClient
from py_orchestrator.oms import store
from py_orchestrator.oms.db import transaction

log = logging.getLogger(__name__)


class OMS:
    def __init__(self, conn: sqlite3.Connection, rest: RestClient) -> None:
        self._conn = conn
        self._rest = rest

    def place_limit(
        self,
        *,
        symbol: str,
        side: str,
        quantity: str,
        price: str,
        client_order_id: str,
        strategy_id: str,
        signal_hash: str,
        time_in_force: str = "GTC",
    ) -> dict[str, Any]:
        existing = store.get_order(self._conn, client_order_id)
        if existing is not None:
            log.info("idempotent hit — client_order_id=%s already exists status=%s",
                     client_order_id, existing["status"])
            return dict(existing)

        order = store.Order(
            client_order_id=client_order_id,
            symbol=symbol,
            side=side,
            type="LIMIT",
            quantity=float(quantity),
            price=float(price),
            strategy_id=strategy_id,
            signal_hash=signal_hash,
            status=store.LOCAL_PENDING,
        )
        with transaction(self._conn):
            store.insert_order(self._conn, order)

        try:
            resp = self._rest.signed("POST", "/fapi/v1/order", {
                "symbol": symbol,
                "side": side,
                "type": "LIMIT",
                "timeInForce": time_in_force,
                "quantity": quantity,
                "price": price,
                "newClientOrderId": client_order_id,
            })
        except Exception as e:
            log.error("submit threw %s — marking SUBMITTED for reconciliation", e)
            with transaction(self._conn):
                store.update_order_status(self._conn, client_order_id, store.SUBMITTED)
            raise

        if resp.status_code != 200:
            log.error("submit rejected: HTTP %s body=%s", resp.status_code, resp.text)
            with transaction(self._conn):
                store.update_order_status(
                    self._conn, client_order_id, store.REJECTED,
                    raw_response={"http": resp.status_code, "body": resp.text},
                )
            resp.raise_for_status()

        body = resp.json()
        with transaction(self._conn):
            store.update_order_status(
                self._conn, client_order_id, body["status"],
                binance_order_id=int(body["orderId"]),
                executed_qty=float(body.get("executedQty", 0)),
                raw_response=body,
            )
        log.info("placed: %s status=%s binanceId=%s", client_order_id, body["status"], body["orderId"])
        return body

    def cancel(self, symbol: str, client_order_id: str) -> dict[str, Any]:
        resp = self._rest.signed("DELETE", "/fapi/v1/order", {
            "symbol": symbol,
            "origClientOrderId": client_order_id,
        })
        if resp.status_code != 200:
            log.error("cancel failed: HTTP %s body=%s", resp.status_code, resp.text)
            resp.raise_for_status()
        body = resp.json()
        with transaction(self._conn):
            store.update_order_status(
                self._conn, client_order_id, body["status"],
                executed_qty=float(body.get("executedQty", 0)),
                raw_response=body,
            )
        log.info("canceled: %s status=%s", client_order_id, body["status"])
        return body
