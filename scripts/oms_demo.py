"""End-to-end OMS demo — reconcile, place, idempotency, divergence detection, cleanup."""
from __future__ import annotations

import logging
import math
import time

from py_orchestrator.config import load
from py_orchestrator.connectivity.rest import RestClient
from py_orchestrator.log import setup
from py_orchestrator.oms import store
from py_orchestrator.oms.db import connect, transaction
from py_orchestrator.oms.manager import OMS
from py_orchestrator.oms.reconcile import reconcile_all

log = logging.getLogger("oms_demo")
DB_PATH = "data/oms.db"


def banner(s: str) -> None:
    print()
    print("=" * 76)
    print(f"  {s}")
    print("=" * 76)


def show_orders(conn) -> None:
    rows = conn.execute(
        "SELECT client_order_id, symbol, side, status, executed_qty, binance_order_id "
        "FROM orders ORDER BY submitted_at_ms DESC LIMIT 10"
    ).fetchall()
    if not rows:
        print("  (no orders in DB)")
        return
    for r in rows:
        print(
            f"  {r['client_order_id']:35} {r['symbol']:8} {r['side']:4} "
            f"{r['status']:18} executed={r['executed_qty']:.4f} binanceId={r['binance_order_id']}"
        )


def round_step(v: float, step: float) -> float:
    return math.floor(v / step) * step


def fmt(v: float, step: float) -> str:
    decimals = max(0, -int(math.floor(math.log10(step))))
    return f"{v:.{decimals}f}"


def safe_canary_params(rest: RestClient, symbol: str) -> tuple[str, str]:
    info = rest._client.get("/fapi/v1/exchangeInfo").json()
    sym_info = next(s for s in info["symbols"] if s["symbol"] == symbol)
    filters = {f["filterType"]: f for f in sym_info["filters"]}
    tick = float(filters["PRICE_FILTER"]["tickSize"])
    step = float(filters["LOT_SIZE"]["stepSize"])
    min_qty = float(filters["LOT_SIZE"]["minQty"])
    min_notional = float(filters["MIN_NOTIONAL"]["notional"])

    book = rest._client.get("/fapi/v1/ticker/bookTicker", params={"symbol": symbol}).json()
    bid = float(book["bidPrice"])
    far_price = round_step(bid * 0.7, tick)
    qty = max(min_qty, round_step((min_notional * 1.1) / far_price, step))
    if qty * far_price < min_notional:
        qty = round_step(qty + step, step)
    return fmt(qty, step), fmt(far_price, tick)


def main() -> None:
    setup(level="INFO")
    cfg = load()
    symbol = cfg.trading.symbols[0]
    conn = connect(DB_PATH)

    with RestClient(cfg) as rest:
        oms = OMS(conn, rest)

        banner("Phase 1 — Reconcile boot state")
        reconcile_all(conn, rest, [symbol])
        show_orders(conn)

        qty, price = safe_canary_params(rest, symbol)
        # Deterministic ID — strategy_id + signal_hash + minute-bucket epoch.
        # Same intent within the same minute → same ID → idempotent retry.
        signal_hash = "demo-v1"
        epoch_min = int(time.time()) // 60
        client_id = f"oms-demo-{signal_hash}-{epoch_min}"

        banner(f"Phase 2 — Place via OMS (id={client_id})")
        oms.place_limit(
            symbol=symbol, side="BUY", quantity=qty, price=price,
            client_order_id=client_id, strategy_id="oms-demo", signal_hash=signal_hash,
        )

        banner("Phase 3 — DB state after placement")
        show_orders(conn)

        banner("Phase 4 — Re-place same intent (idempotency check — must NOT double-submit)")
        oms.place_limit(
            symbol=symbol, side="BUY", quantity=qty, price=price,
            client_order_id=client_id, strategy_id="oms-demo", signal_hash=signal_hash,
        )

        banner("Phase 5 — Place out-of-band via raw REST (bypasses OMS, simulates divergence)")
        rogue_id = f"rogue-{int(time.time() * 1000)}"
        rogue_resp = rest.signed("POST", "/fapi/v1/order", {
            "symbol": symbol, "side": "BUY", "type": "LIMIT", "timeInForce": "GTC",
            "quantity": qty, "price": price, "newClientOrderId": rogue_id,
        })
        rogue_resp.raise_for_status()
        log.info("rogue placed: %s", rogue_resp.json()["orderId"])

        banner("Phase 6 — Reconcile again — should detect 1 divergent (UNKNOWN)")
        reconcile_all(conn, rest, [symbol])
        show_orders(conn)

        banner("Phase 7 — Cleanup: cancel both orders")
        oms.cancel(symbol, client_id)
        oms.cancel(symbol, rogue_id)

        banner("Phase 8 — Final reconcile — should be clean")
        reconcile_all(conn, rest, [symbol])
        show_orders(conn)

    conn.close()
    print()
    log.info("demo complete")


if __name__ == "__main__":
    main()
