"""Phase 2b canary: set leverage 1x, place a BUY limit far below market, then cancel.

Goal is end-to-end signed-order plumbing — the order must NOT fill.
"""
from __future__ import annotations

import logging
import math
import time

from py_orchestrator.config import load
from py_orchestrator.connectivity.rest import RestClient
from py_orchestrator.log import setup

log = logging.getLogger("canary")


def round_step(value: float, step: float) -> float:
    return math.floor(value / step) * step


def fmt(v: float, step: float) -> str:
    decimals = max(0, -int(math.floor(math.log10(step))))
    return f"{v:.{decimals}f}"


def main() -> None:
    setup(level="INFO")
    cfg = load()
    symbol = cfg.trading.symbols[0]

    with RestClient(cfg) as rest:
        info = rest._client.get("/fapi/v1/exchangeInfo").json()
        sym_info = next(s for s in info["symbols"] if s["symbol"] == symbol)
        filters = {f["filterType"]: f for f in sym_info["filters"]}
        tick = float(filters["PRICE_FILTER"]["tickSize"])
        step = float(filters["LOT_SIZE"]["stepSize"])
        min_qty = float(filters["LOT_SIZE"]["minQty"])
        min_notional = float(filters["MIN_NOTIONAL"]["notional"])
        log.info(
            "%s filters: tick=%s step=%s minQty=%s minNotional=%s",
            symbol, tick, step, min_qty, min_notional,
        )

        ticker = rest._client.get("/fapi/v1/ticker/bookTicker", params={"symbol": symbol}).json()
        best_bid = float(ticker["bidPrice"])
        best_ask = float(ticker["askPrice"])
        log.info("market: bid=%s ask=%s", best_bid, best_ask)

        lev_resp = rest.signed("POST", "/fapi/v1/leverage", {
            "symbol": symbol,
            "leverage": cfg.trading.leverage_cap,
        })
        lev_resp.raise_for_status()
        log.info("leverage set: %s", lev_resp.json())

        far_price = round_step(best_bid * 0.7, tick)
        qty_for_notional = (min_notional * 1.1) / far_price
        qty = max(min_qty, round_step(qty_for_notional, step))
        if qty * far_price < min_notional:
            qty = round_step(qty + step, step)
        notional = qty * far_price
        log.info("canary: BUY %s @ %s (notional=%.2f)", fmt(qty, step), fmt(far_price, tick), notional)

        client_order_id = f"canary-{int(time.time() * 1000)}"
        place_resp = rest.signed("POST", "/fapi/v1/order", {
            "symbol": symbol,
            "side": "BUY",
            "type": "LIMIT",
            "timeInForce": "GTC",
            "quantity": fmt(qty, step),
            "price": fmt(far_price, tick),
            "newClientOrderId": client_order_id,
        })
        if place_resp.status_code != 200:
            log.error("place failed: HTTP %s body=%s", place_resp.status_code, place_resp.text)
            raise SystemExit(1)
        order = place_resp.json()
        log.info(
            "PLACED: orderId=%s status=%s clientOrderId=%s",
            order["orderId"], order["status"], order["clientOrderId"],
        )
        assert order["status"] == "NEW", f"expected NEW, got {order['status']}"

        cancel_resp = rest.signed("DELETE", "/fapi/v1/order", {
            "symbol": symbol,
            "origClientOrderId": client_order_id,
        })
        if cancel_resp.status_code != 200:
            log.error("cancel failed: HTTP %s body=%s", cancel_resp.status_code, cancel_resp.text)
            raise SystemExit(1)
        cancelled = cancel_resp.json()
        log.info(
            "CANCELED: orderId=%s status=%s executedQty=%s",
            cancelled["orderId"], cancelled["status"], cancelled["executedQty"],
        )
        assert cancelled["status"] == "CANCELED", f"expected CANCELED, got {cancelled['status']}"
        assert float(cancelled["executedQty"]) == 0.0, "canary should not have filled"

        log.info("OK — full signed order lifecycle verified")


if __name__ == "__main__":
    main()
