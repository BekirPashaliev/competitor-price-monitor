from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from competitor_price_monitor.models import PriceRecord

SCHEMA_VERSION = 2

BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS price_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    day TEXT NOT NULL,
    shop TEXT NOT NULL,
    product_name TEXT NOT NULL,
    url TEXT NOT NULL,

    price REAL,
    currency TEXT NOT NULL,
    is_available INTEGER NOT NULL,

    raw_price_text TEXT,
    parsed_title TEXT,

    fetch_mode TEXT,
    user_agent TEXT,
    fetch_ms INTEGER,
    parse_ms INTEGER,

    error_stage TEXT,
    error TEXT
);

CREATE INDEX IF NOT EXISTS idx_price_records_day_shop ON price_records(day, shop);
CREATE INDEX IF NOT EXISTS idx_price_records_url ON price_records(url);
CREATE INDEX IF NOT EXISTS idx_price_records_product ON price_records(product_name, shop);
"""


def _get_user_version(con: sqlite3.Connection) -> int:
    cur = con.execute("SELECT value FROM meta WHERE key='schema_version'")
    row = cur.fetchone()
    if not row:
        return 0
    try:
        return int(row[0])
    except Exception:
        return 0


def _set_user_version(con: sqlite3.Connection, v: int) -> None:
    con.execute(
        "INSERT INTO meta(key,value) VALUES('schema_version', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(v),),
    )
    con.commit()


def _col_exists(con: sqlite3.Connection, table: str, col: str) -> bool:
    cur = con.execute(f"PRAGMA table_info({table})")
    cols = [r[1] for r in cur.fetchall()]
    return col in cols


def _migrate(con: sqlite3.Connection) -> None:
    # Ensure base tables
    con.executescript(BASE_SCHEMA)
    con.commit()

    v = _get_user_version(con)
    if v >= SCHEMA_VERSION:
        return

    # v0 -> v1: add observability columns (if missing)
    # v1 -> v2: add error_stage if missing, etc (idempotent)
    needed_cols = [
        ("price_records", "fetch_mode", "TEXT"),
        ("price_records", "user_agent", "TEXT"),
        ("price_records", "fetch_ms", "INTEGER"),
        ("price_records", "parse_ms", "INTEGER"),
        ("price_records", "error_stage", "TEXT"),
        ("price_records", "error", "TEXT"),
        ("price_records", "raw_price_text", "TEXT"),
        ("price_records", "parsed_title", "TEXT"),
    ]
    for table, col, typ in needed_cols:
        if not _col_exists(con, table, col):
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    con.commit()

    _set_user_version(con, SCHEMA_VERSION)


@dataclass
class SQLiteRepo:
    path: str

    def __post_init__(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            _migrate(con)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return con

    def insert(self, rec: PriceRecord) -> None:
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO price_records
                (ts, day, shop, product_name, url, price, currency, is_available,
                 raw_price_text, parsed_title,
                 fetch_mode, user_agent, fetch_ms, parse_ms,
                 error_stage, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.ts.isoformat(timespec="seconds"),
                    rec.day.isoformat(),
                    rec.shop,
                    rec.product_name,
                    rec.url,
                    rec.price,
                    rec.currency,
                    1 if rec.is_available else 0,
                    rec.raw_price_text,
                    rec.parsed_title,
                    rec.fetch_mode,
                    rec.user_agent,
                    rec.fetch_ms,
                    rec.parse_ms,
                    rec.error_stage,
                    rec.error,
                ),
            )
            con.commit()

    def fetch_day(self, day: date) -> list[dict[str, Any]]:
        with self._connect() as con:
            cur = con.execute(
                """
                SELECT ts, day, shop, product_name, url, price, currency, is_available,
                       raw_price_text, parsed_title,
                       fetch_mode, user_agent, fetch_ms, parse_ms,
                       error_stage, error
                FROM price_records
                WHERE day = ?
                ORDER BY ts ASC
                """,
                (day.isoformat(),),
            )
            return [dict(r) for r in cur.fetchall()]

    def fetch_latest_by_url(self, url: str) -> dict[str, Any] | None:
        with self._connect() as con:
            cur = con.execute(
                """
                SELECT *
                FROM price_records
                WHERE url = ?
                ORDER BY ts DESC
                LIMIT 1
                """,
                (url,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def fetch_prev_by_url(self, url: str, ts_iso: str) -> dict[str, Any] | None:
        with self._connect() as con:
            cur = con.execute(
                """
                SELECT *
                FROM price_records
                WHERE url = ? AND ts < ?
                ORDER BY ts DESC
                LIMIT 1
                """,
                (url, ts_iso),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def fetch_history(self, url: str, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as con:
            cur = con.execute(
                """
                SELECT ts, day, shop, product_name, url, price, is_available
                FROM price_records
                WHERE url = ?
                ORDER BY ts ASC
                LIMIT ?
                """,
                (url, limit),
            )
            return [dict(r) for r in cur.fetchall()]
