"""Data quality checks. They do not change data, they only flag problems
so a human can look at them before trusting the numbers."""
from __future__ import annotations

from datetime import date

import pandas as pd

from . import config, storage


def check_symbol(symbol: str, df: pd.DataFrame, today: date) -> list[dict]:
    issues: list[dict] = []

    def add(issue: str, d=None, detail: str = ""):
        issues.append({"symbol": symbol, "date": d.isoformat() if d else None,
                       "issue": issue, "detail": detail})

    if df.empty:
        add("no_data")
        return issues

    if len(df) < config.MIN_BARS:
        add("short_history", detail=f"only {len(df)} bars")

    days_since = (today - df["date"].iloc[-1]).days
    if days_since > config.STALE_DAYS:
        add("stale", df["date"].iloc[-1], f"no new bar for {days_since} days (suspended or delisted?)")

    # Broken candles: high must be the highest price, low the lowest, all > 0.
    bad = df[(df[["open", "high", "low", "close"]] <= 0).any(axis=1)
             | (df["high"] < df[["open", "close"]].max(axis=1) * 0.999)
             | (df["low"] > df[["open", "close"]].min(axis=1) * 1.001)]
    for r in bad.itertuples(index=False):
        add("bad_ohlc", r.date, f"O={r.open} H={r.high} L={r.low} C={r.close}")

    # Moves bigger than the EGX daily limit -> likely unadjusted bonus shares/split.
    move = df["close"].pct_change()
    big = df[move.abs() > config.MAX_DAILY_MOVE]
    for idx, r in big.iterrows():
        prev = df["close"].iloc[idx - 1]
        add("big_move", r["date"],
            f"close {prev:g} -> {r['close']:g} ({move.iloc[idx]:+.0%}); "
            "check for bonus shares / split not adjusted")

    return issues


def run_checks(conn, today: date, symbols: list[str] | None = None) -> pd.DataFrame:
    symbols = symbols or storage.active_symbols(conn)
    all_issues: list[dict] = []
    for symbol in symbols:
        all_issues.extend(check_symbol(symbol, storage.load_prices(conn, symbol), today))
    storage.replace_issues(conn, symbols, all_issues)
    return pd.DataFrame(all_issues, columns=["symbol", "date", "issue", "detail"])
