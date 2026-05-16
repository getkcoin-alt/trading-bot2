"""SQLite connection helper — WAL mode, schema bootstrap.

WAL: writers don't block readers, durable across crashes (per spec §"SQLite WAL").
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY);

CREATE TABLE IF NOT EXISTS orders (
    client_order_id   TEXT PRIMARY KEY,
    binance_order_id  INTEGER,
    symbol            TEXT NOT NULL,
    side              TEXT NOT NULL,
    type              TEXT NOT NULL,
    price             REAL,
    quantity          REAL NOT NULL,
    status            TEXT NOT NULL,
    executed_qty      REAL NOT NULL DEFAULT 0,
    strategy_id       TEXT NOT NULL,
    signal_hash       TEXT NOT NULL,
    submitted_at_ms   INTEGER NOT NULL,
    last_update_ms    INTEGER NOT NULL,
    raw_response      TEXT
);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_binance_id ON orders(binance_order_id);
CREATE INDEX IF NOT EXISTS idx_orders_strategy ON orders(strategy_id);

CREATE TABLE IF NOT EXISTS positions (
    symbol           TEXT PRIMARY KEY,
    quantity         REAL NOT NULL,
    entry_price      REAL,
    last_update_ms   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS fills (
    fill_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    client_order_id   TEXT NOT NULL,
    binance_trade_id  INTEGER,
    symbol            TEXT NOT NULL,
    side              TEXT NOT NULL,
    quantity          REAL NOT NULL,
    price             REAL NOT NULL,
    fee               REAL,
    fee_asset         TEXT,
    timestamp_ms      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fills_client_order ON fills(client_order_id);
"""

CURRENT_VERSION = 1


def connect(path: Path | str) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    cur = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
    if cur is None:
        conn.execute("INSERT INTO schema_version (version) VALUES (?)", (CURRENT_VERSION,))
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """SQLite isolation_level=None means autocommit; wrap in BEGIN/COMMIT explicitly."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except Exception:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")
