"""Phase 2a: stream live BTCUSDT depth + trades to the terminal."""
from __future__ import annotations

import asyncio
import logging
import os
import time

from py_orchestrator.config import load
from py_orchestrator.connectivity.ws import MarketStream
from py_orchestrator.log import setup

log = logging.getLogger("ws_subscribe")


def fmt_depth(d: dict) -> str:
    bids = d.get("b", [])
    asks = d.get("a", [])
    if not bids or not asks:
        return f"depth update bids={len(bids)} asks={len(asks)}"
    best_bid = float(bids[0][0]) if bids else 0.0
    best_ask = float(asks[0][0]) if asks else 0.0
    spread = best_ask - best_bid
    return f"bid={best_bid:>10.2f}  ask={best_ask:>10.2f}  spread={spread:>5.2f}  bids={len(bids):>3}  asks={len(asks):>3}"


def fmt_trade(t: dict) -> str:
    side = "SELL" if t.get("m") else "BUY "  # m=True → buyer is maker → aggressor SOLD
    return f"trade {side} qty={float(t['q']):>9.5f} px={float(t['p']):>10.2f}"


async def main() -> None:
    cfg = load()
    setup(level="INFO")
    duration = float(os.environ.get("WS_DURATION_S", "0"))  # 0 = run forever

    sym = cfg.trading.symbols[0].lower()
    streams = [f"{sym}@aggTrade", f"{sym}@depth20@100ms"]
    market = MarketStream(cfg.endpoints.ws_market_combined, streams)

    start = time.monotonic()
    counts = {"trade": 0, "depth": 0}

    async for stream, data in market.messages():
        if stream.endswith("@aggTrade"):
            counts["trade"] += 1
            log.info(fmt_trade(data))
        elif "@depth" in stream:
            counts["depth"] += 1
            if counts["depth"] % 10 == 1:  # throttle depth print to 1-in-10
                log.info(fmt_depth(data))

        if duration and time.monotonic() - start >= duration:
            log.info("duration elapsed — totals: %s", counts)
            return


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
