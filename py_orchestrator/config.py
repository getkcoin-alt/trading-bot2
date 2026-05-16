"""Config loader — merges YAML environment config with .env secrets."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"


@dataclass(frozen=True)
class Endpoints:
    rest: str
    ws_market: str
    ws_market_combined: str
    ws_api: str


@dataclass(frozen=True)
class Trading:
    symbols: list[str]
    leverage_cap: int
    recv_window_ms: int


@dataclass(frozen=True)
class Risk:
    max_position_btc: float
    max_daily_drawdown_usdt: float
    circuit_breaker_seconds: int


@dataclass(frozen=True)
class Secrets:
    api_key: str
    secret_key: bytes


@dataclass(frozen=True)
class Config:
    environment: str
    endpoints: Endpoints
    trading: Trading
    risk: Risk
    secrets: Secrets


def load(env: str | None = None) -> Config:
    env = env or os.environ.get("BOT_ENV", "testnet")
    cfg_path = CONFIG_DIR / f"{env}.yaml"
    if not cfg_path.exists():
        raise FileNotFoundError(f"missing config: {cfg_path}")

    raw = yaml.safe_load(cfg_path.read_text())
    load_dotenv(REPO_ROOT / ".env")

    return Config(
        environment=raw["environment"],
        endpoints=Endpoints(**raw["endpoints"]),
        trading=Trading(**raw["trading"]),
        risk=Risk(**raw["risk"]),
        secrets=Secrets(
            api_key=os.environ["BINANCE_API_KEY"],
            secret_key=os.environ["BINANCE_SECRET_KEY"].encode(),
        ),
    )
