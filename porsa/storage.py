"""SQLite storage. All database reads/writes go through this module."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS symbols (
    symbol      TEXT PRIMARY KEY,
    name        TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL
);

-- Daily prices, adjusted for splits / bonus shares.
CREATE TABLE IF NOT EXISTS prices (
    symbol  TEXT NOT NULL,
    date    TEXT NOT NULL,      -- YYYY-MM-DD
    open    REAL NOT NULL,
    high    REAL NOT NULL,
    low     REAL NOT NULL,
    close   REAL NOT NULL,
    volume  REAL NOT NULL,
    source  TEXT NOT NULL,
    PRIMARY KEY (symbol, date)
) WITHOUT ROWID;

-- One row per symbol: result of the last fetch.
CREATE TABLE IF NOT EXISTS fetch_log (
    symbol      TEXT PRIMARY KEY,
    last_run    TEXT NOT NULL,
    status      TEXT NOT NULL,  -- ok / full_reload / error
    rows_added  INTEGER NOT NULL DEFAULT 0,
    message     TEXT
);

-- Market indexes and FX rates used as benchmarks (EGX30, USD/EGP, ...).
-- Kept apart from `prices` so they are never analysed as stocks.
CREATE TABLE IF NOT EXISTS benchmark_prices (
    symbol  TEXT NOT NULL,      -- e.g. EGX30, USDEGP
    date    TEXT NOT NULL,
    open    REAL NOT NULL,
    high    REAL NOT NULL,
    low     REAL NOT NULL,
    close   REAL NOT NULL,
    source  TEXT NOT NULL,
    PRIMARY KEY (symbol, date)
) WITHOUT ROWID;

-- Problems found by the data quality check (rebuilt on every check).
CREATE TABLE IF NOT EXISTS data_issues (
    symbol      TEXT NOT NULL,
    date        TEXT,
    issue       TEXT NOT NULL,
    detail      TEXT,
    detected_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


# ---------- symbols ----------

def upsert_symbols(conn: sqlite3.Connection, symbols: pd.DataFrame) -> None:
    """Insert new symbols, refresh names, and mark missing ones as inactive."""
    now = _now()
    with conn:
        conn.execute("UPDATE symbols SET active = 0")
        for row in symbols.itertuples(index=False):
            conn.execute(
                """INSERT INTO symbols (symbol, name, active, first_seen, last_seen)
                   VALUES (?, ?, 1, ?, ?)
                   ON CONFLICT(symbol) DO UPDATE SET
                       name = excluded.name, active = 1, last_seen = excluded.last_seen""",
                (row.symbol, row.name, now, now),
            )


def active_symbols(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute("SELECT symbol FROM symbols WHERE active = 1 ORDER BY symbol")
    return [r[0] for r in rows]


# ---------- prices ----------

def last_date(conn: sqlite3.Connection, symbol: str) -> date | None:
    row = conn.execute("SELECT MAX(date) FROM prices WHERE symbol = ?", (symbol,)).fetchone()
    return date.fromisoformat(row[0]) if row and row[0] else None


def load_prices(conn: sqlite3.Connection, symbol: str, start: date | None = None) -> pd.DataFrame:
    sql = "SELECT date, open, high, low, close, volume FROM prices WHERE symbol = ?"
    params: list = [symbol]
    if start:
        sql += " AND date >= ?"
        params.append(start.isoformat())
    df = pd.read_sql_query(sql + " ORDER BY date", conn, params=params)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def save_prices(conn: sqlite3.Connection, symbol: str, df: pd.DataFrame,
                source: str, replace_all: bool = False) -> int:
    """Write bars for one symbol. replace_all=True deletes old history first
    (used when the provider re-adjusted the whole history)."""
    rows = [
        (symbol, r.date.isoformat(), float(r.open), float(r.high), float(r.low),
         float(r.close), float(r.volume), source)
        for r in df.itertuples(index=False)
    ]
    with conn:
        if replace_all:
            conn.execute("DELETE FROM prices WHERE symbol = ?", (symbol,))
        conn.executemany(
            """INSERT OR REPLACE INTO prices
               (symbol, date, open, high, low, close, volume, source)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )
    return len(rows)


def log_fetch(conn: sqlite3.Connection, symbol: str, status: str,
              rows_added: int = 0, message: str | None = None) -> None:
    with conn:
        conn.execute(
            """INSERT INTO fetch_log (symbol, last_run, status, rows_added, message)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(symbol) DO UPDATE SET last_run = excluded.last_run,
                   status = excluded.status, rows_added = excluded.rows_added,
                   message = excluded.message""",
            (symbol, _now(), status, rows_added, message),
        )


# ---------- data issues ----------

def replace_issues(conn: sqlite3.Connection, symbols: list[str], issues: list[dict]) -> None:
    """Delete old issues of the checked symbols and store the new ones."""
    now = _now()
    with conn:
        conn.executemany("DELETE FROM data_issues WHERE symbol = ?", [(s,) for s in symbols])
        conn.executemany(
            "INSERT INTO data_issues (symbol, date, issue, detail, detected_at) VALUES (?, ?, ?, ?, ?)",
            [(i["symbol"], i.get("date"), i["issue"], i.get("detail"), now) for i in issues],
        )


# ---------- benchmarks (indexes, FX) ----------

def save_benchmark(conn: sqlite3.Connection, symbol: str, df: pd.DataFrame, source: str) -> int:
    rows = [(symbol, r.date.isoformat(), float(r.open), float(r.high), float(r.low),
             float(r.close), source) for r in df.itertuples(index=False)]
    with conn:
        conn.execute("DELETE FROM benchmark_prices WHERE symbol = ?", (symbol,))
        conn.executemany(
            """INSERT OR REPLACE INTO benchmark_prices
               (symbol, date, open, high, low, close, source) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            rows)
    return len(rows)


def load_benchmark(conn: sqlite3.Connection, symbol: str) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT date, open, high, low, close FROM benchmark_prices WHERE symbol = ? ORDER BY date",
        conn, params=[symbol])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df
