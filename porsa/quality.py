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

    # Very low traded value -> not tradable in practice, and its data is noisy.
    recent = df.tail(config.LIQUIDITY_BARS)
    median_value = float((recent["close"] * recent["volume"]).median())
    if median_value < config.MIN_DAILY_VALUE_EGP:
        add("illiquid", df["date"].iloc[-1],
            f"median daily value {median_value:,.0f} EGP over last {len(recent)} bars")

    # Moves bigger than the EGX daily limit.
    #  - price_spike: price comes back within a few days -> bad tick / thin trade.
    #  - price_jump: price stays at the new level -> possibly bonus shares / split
    #    that the provider did NOT adjust. These matter most.
    closes = df["close"].reset_index(drop=True)
    move = closes.pct_change()
    skip: set[int] = set()  # the "way back" days of a spike already reported
    for idx in move[move.abs() > config.MAX_DAILY_MOVE].index:
        if idx in skip:
            continue
        prev = closes.iloc[idx - 1]
        after = closes.iloc[idx + 1: idx + 1 + config.SPIKE_REVERT_DAYS]
        back = after[(after / prev - 1).abs() < config.SPIKE_REVERT_TOLERANCE]
        text = f"close {prev:g} -> {closes.iloc[idx]:g} ({move.iloc[idx]:+.0%})"
        if not back.empty:
            skip.update(range(idx + 1, back.index[0] + 1))
            add("price_spike", df["date"].iloc[idx], text + ", came back within days")
        else:
            add("price_jump", df["date"].iloc[idx],
                text + "; check for bonus shares / split not adjusted")

    return issues


def run_checks(conn, today: date, symbols: list[str] | None = None) -> pd.DataFrame:
    symbols = symbols or storage.active_symbols(conn)
    all_issues: list[dict] = []
    for symbol in symbols:
        all_issues.extend(check_symbol(symbol, storage.load_prices(conn, symbol), today))
    storage.replace_issues(conn, symbols, all_issues)
    return pd.DataFrame(all_issues, columns=["symbol", "date", "issue", "detail"])


# ---------- clean data for analysis ----------

def analysis_start(conn, symbol: str) -> date | None:
    """Date from which the symbol's data is trusted: the day of its last
    price_jump (unadjusted bonus shares, split, or a real re-pricing). Earlier
    bars are on a different price scale, so analysis must ignore them.
    None = no jump, use the full history. Needs `check` to have run."""
    row = conn.execute(
        "SELECT MAX(date) FROM data_issues WHERE symbol = ? AND issue = 'price_jump'",
        (symbol,),
    ).fetchone()
    return date.fromisoformat(row[0]) if row and row[0] else None


def load_clean_prices(conn, symbol: str) -> pd.DataFrame:
    """Prices to use for indicators/backtest: only the bars after the last
    suspicious jump (the jump day itself is the first bar kept)."""
    return storage.load_prices(conn, symbol, start=analysis_start(conn, symbol))
