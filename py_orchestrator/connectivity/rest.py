"""Signed REST client for Binance Futures.

HMAC-SHA256 today (testnet). Migrate to Ed25519 before mainnet (spec §"Cryptographic Security").
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import time
import urllib.parse

import httpx

from py_orchestrator.config import Config

log = logging.getLogger(__name__)


class RestClient:
    def __init__(self, cfg: Config, timeout_s: float = 10.0) -> None:
        self._cfg = cfg
        self._client = httpx.Client(
            base_url=cfg.endpoints.rest,
            timeout=timeout_s,
            headers={"X-MBX-APIKEY": cfg.secrets.api_key},
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> RestClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _sign(self, params: dict) -> str:
        qs = urllib.parse.urlencode(params)
        return hmac.new(self._cfg.secrets.secret_key, qs.encode(), hashlib.sha256).hexdigest()

    def server_time_ms(self) -> int:
        return int(self._client.get("/fapi/v1/time").json()["serverTime"])

    def signed(self, method: str, path: str, params: dict | None = None) -> httpx.Response:
        params = dict(params or {})
        params.setdefault("timestamp", int(time.time() * 1000))
        params.setdefault("recvWindow", self._cfg.trading.recv_window_ms)
        params["signature"] = self._sign(params)

        r = self._client.request(method, path, params=params)
        used = r.headers.get("X-MBX-USED-WEIGHT-1M")
        if used:
            log.debug("X-MBX-USED-WEIGHT-1M=%s", used)
        return r
