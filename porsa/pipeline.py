"""Download logic: symbol list, full history, and daily incremental update."""
from __future__ import annotations

import logging
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd

from . import config, storage
from .providers import DataProvider, ProviderError

log = logging.getLogger(__name__)
CAIRO = ZoneInfo("Africa/Cairo")


def cairo_now() -> datetime:
    return datetime.now(CAIRO)


# ---------- symbols ----------

def refresh_symbols(conn, provider: DataProvider) -> pd.DataFrame:
    """Get the stock list from the provider and save it to the DB and to
    data/symbols.csv. If the provider fails, fall back to the CSV file."""
    try:
        symbols = provider.list_symbols()
        config.SYMBOLS_CSV.parent.mkdir(parents=True, exist_ok=True)
        symbols.to_csv(config.SYMBOLS_CSV, index=False, encoding="utf-8")
        log.info("Got %d symbols from %s", len(symbols), provider.name)
    except ProviderError as exc:
        if not config.SYMBOLS_CSV.exists():
            raise
        log.warning("%s -> using saved list %s", exc, config.SYMBOLS_CSV.name)
        symbols = pd.read_csv(config.SYMBOLS_CSV, dtype=str)
    storage.upsert_symbols(conn, symbols)
    return symbols


# ---------- prices ----------

def _clean(df: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Drop bars before HISTORY_START and today's bar if the market isn't closed yet."""
    df = df[df["date"] >= config.HISTORY_START]
    if now.hour < config.MARKET_CLOSE_HOUR_CAIRO:
        df = df[df["date"] < now.date()]
    return df.reset_index(drop=True)


def _history_changed(old: pd.DataFrame, new: pd.DataFrame) -> bool:
    """True if overlapping closes differ -> provider re-adjusted the history."""
    merged = old.merge(new, on="date", suffixes=("_old", "_new"))
    if merged.empty:
        return False
    diff = (merged["close_new"] / merged["close_old"] - 1).abs()
    return bool((diff > config.ADJUSTMENT_TOLERANCE).any())


def update_symbol(conn, provider: DataProvider, symbol: str,
                  force_full: bool = False, now: datetime | None = None) -> str:
    """Bring one symbol up to date. Returns the status written to fetch_log."""
    now = now or cairo_now()
    last = storage.last_date(conn, symbol)

    # Gap too large for a short update -> just reload everything.
    too_old = last is None or (now.date() - last).days > config.UPDATE_BARS
    if force_full or too_old:
        new = _clean(provider.get_daily(symbol, config.FULL_HISTORY_BARS), now)
        n = storage.save_prices(conn, symbol, new, provider.name, replace_all=True)
        storage.log_fetch(conn, symbol, "full_reload", n)
        return "full_reload"

    recent = _clean(provider.get_daily(symbol, config.UPDATE_BARS), now)
    stored = storage.load_prices(conn, symbol, start=recent["date"].min() if len(recent) else None)

    if _history_changed(stored, recent):
        log.warning("%s: stored prices differ from provider -> history was re-adjusted, "
                    "reloading full history", symbol)
        full = _clean(provider.get_daily(symbol, config.FULL_HISTORY_BARS), now)
        n = storage.save_prices(conn, symbol, full, provider.name, replace_all=True)
        storage.log_fetch(conn, symbol, "full_reload", n, "history re-adjusted by provider")
        return "full_reload"

    added = int((recent["date"] > last).sum())
    storage.save_prices(conn, symbol, recent, provider.name)
    storage.log_fetch(conn, symbol, "ok", added)
    return "ok"


def run(conn, provider: DataProvider, symbols: list[str] | None = None,
        force_full: bool = False) -> dict:
    """Update many symbols. One failing symbol never stops the others."""
    symbols = symbols or storage.active_symbols(conn)
    summary = {"ok": 0, "full_reload": 0, "error": 0, "errors": []}
    total = len(symbols)
    for i, symbol in enumerate(symbols, start=1):
        try:
            status = update_symbol(conn, provider, symbol, force_full=force_full)
            summary[status] += 1
            last = storage.last_date(conn, symbol)
            log.info("[%d/%d] %s: %s (last bar %s)", i, total, symbol, status, last)
        except ProviderError as exc:
            summary["error"] += 1
            summary["errors"].append(symbol)
            storage.log_fetch(conn, symbol, "error", 0, str(exc))
            log.error("[%d/%d] %s: %s", i, total, symbol, exc)
        if i < total:
            time.sleep(config.REQUEST_DELAY)
    return summary


def fetch_benchmarks(conn, provider) -> dict[str, str]:
    """Download the full history of every index / FX rate in config.BENCHMARKS.
    A failure on one does not stop the others."""
    result = {}
    for name, (ticker, exchange) in config.BENCHMARKS.items():
        try:
            df = provider.get_daily(ticker, config.FULL_HISTORY_BARS, exchange=exchange)
            df = df[df["date"] >= config.HISTORY_START]
            n = storage.save_benchmark(conn, name, df, provider.name)
            result[name] = f"{n} bars ({df['date'].iloc[0]} -> {df['date'].iloc[-1]})" if n else "empty"
        except Exception as exc:  # keep going with the others
            log.warning("benchmark %s failed: %s", name, exc)
            result[name] = f"ERROR: {exc}"
        time.sleep(config.REQUEST_DELAY)
    return result
