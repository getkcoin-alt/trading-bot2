"""WebSocket market data subscriber for Binance Futures.

Combined-stream wire format: {"stream": "<name>", "data": {...}}.
Reconnects with exponential backoff on disconnect.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterable

import websockets
from websockets.exceptions import ConnectionClosed

log = logging.getLogger(__name__)


class MarketStream:
    def __init__(self, base_combined_url: str, streams: Iterable[str]) -> None:
        self._url = f"{base_combined_url}?streams=" + "/".join(streams)
        self._streams = list(streams)

    async def messages(self) -> AsyncIterator[tuple[str, dict]]:
        backoff = 1.0
        while True:
            try:
                log.info("connecting %d streams: %s", len(self._streams), ", ".join(self._streams))
                async with websockets.connect(
                    self._url,
                    ping_interval=20,
                    ping_timeout=20,
                    max_queue=1024,
                ) as ws:
                    log.info("connected")
                    backoff = 1.0
                    async for raw in ws:
                        msg = json.loads(raw)
                        yield msg["stream"], msg["data"]
            except (ConnectionClosed, OSError) as e:
                log.warning("disconnected (%s) — reconnecting in %.1fs", e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30.0)
