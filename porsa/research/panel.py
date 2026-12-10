"""All stocks as wide tables (rows = trading days, columns = symbols).

Data fixes, chosen so a strategy cannot profit from bad data:
- price_jump days (probably unadjusted bonus shares/splits): earlier prices are
  scaled so the jump day has a 0% move (back-adjustment). The move itself is
  never earned or lost. No new entries for JUMP_BLACKOUT days around a jump.
- price_spike days (a print that comes back within days = bad tick): the bars
  are replaced by a flat bar at the previous close with volume 0, so nothing
  can be bought, sold or stopped out on them.
- A day without a trade for a stock has NaN prices (not tradable).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from .. import config, indicators, storage

JUMP_BLACKOUT = 5       # trading days after a jump with no new entries


@dataclass
class Panel:
    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame        # NaN on days without a trade
    close_ff: pd.DataFrame     # forward-filled close, for valuing open positions
    volume: pd.DataFrame
    value_med: pd.DataFrame    # median traded value (EGP) of the last 60 days, no-trade days = 0
    liq_rank: pd.DataFrame     # 1 = most liquid stock that day
    atr: pd.DataFrame
    no_entry: pd.DataFrame     # True = do not open a position (jump blackout)
    extra: dict = field(default_factory=dict)   # more per-symbol columns (sma, rsi, ...)

    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.close.index

    def slice(self, end: date | None = None) -> "Panel":
        """Copy with only the days before `end` (development period)."""
        if end is None:
            return self
        m = self.dates < pd.Timestamp(end)
        cut = lambda df: df.loc[m]
        return Panel(*(cut(getattr(self, f)) for f in
                       ("open", "high", "low", "close", "close_ff", "volume", "value_med",
                        "liq_rank", "atr", "no_entry")),
                     extra={k: cut(v) for k, v in self.extra.items()})


_FIELDS = ("open", "high", "low", "close", "close_ff", "volume", "value_med",
           "liq_rank", "atr", "no_entry")


def subset(p: Panel, symbols: list[str]) -> Panel:
    """Panel with only these stocks. Liquidity ranks are recomputed inside
    the subset, so 'top 25' means the 25 most liquid of these stocks."""
    cols = [s for s in p.close.columns if s in set(symbols)]
    q = Panel(*(getattr(p, f)[cols] for f in _FIELDS),
              extra={k: v[cols] for k, v in p.extra.items()})
    q.liq_rank = q.value_med.rank(axis=1, ascending=False, method="first")
    return q


def split_symbols(symbols, seed: str = "porsa-3b") -> tuple[list[str], list[str]]:
    """Fixed random split of the stocks into two halves (A, B) by a hash of
    the ticker. Same split every time, independent of prices."""
    import hashlib
    a, b = [], []
    for s in sorted(symbols):
        h = int(hashlib.md5(f"{seed}:{s}".encode()).hexdigest(), 16)
        (a if h % 2 == 0 else b).append(s)
    return a, b


def _spike_days(closes: np.ndarray, start: int) -> range:
    """Bars from a spike day until the price is back (within tolerance)."""
    prev = closes[start - 1]
    for j in range(start + 1, min(start + 1 + config.SPIKE_REVERT_DAYS, len(closes))):
        if abs(closes[j] / prev - 1) < config.SPIKE_REVERT_TOLERANCE:
            return range(start, j)
    return range(start, start + 1)


def clean_symbol(df: pd.DataFrame, jumps: list, spikes: list) -> tuple[pd.DataFrame, list]:
    """Back-adjust at jumps and flatten spikes. Returns the fixed frame and
    the row numbers of the jump days."""
    df = df.reset_index(drop=True).copy()
    dates = df["date"].to_numpy()
    for s in spikes:
        i = int(np.searchsorted(dates, s))
        if 0 < i < len(df) and dates[i] == s:
            for k in _spike_days(df["close"].to_numpy(), i):
                pc = df.at[i - 1, "close"]
                df.loc[k, ["open", "high", "low", "close"]] = pc
                df.loc[k, "volume"] = 0.0
    jump_rows = []
    for j in jumps:
        i = int(np.searchsorted(dates, j))
        if 0 < i < len(df) and dates[i] == j:
            f = df.at[i, "close"] / df.at[i - 1, "close"]
            df.loc[:i - 1, ["open", "high", "low", "close"]] *= f
            df.loc[:i - 1, "volume"] /= f
            jump_rows.append(i)
    return df, jump_rows


def _per_symbol_features(d: pd.DataFrame) -> dict[str, pd.Series]:
    c = d["close"]
    out = {
        "sma20": indicators.sma(c, 20), "sma50": indicators.sma(c, 50),
        "sma100": indicators.sma(c, 100), "sma200": indicators.sma(c, 200),
        "rsi2": indicators.rsi(c, 2), "rsi14": indicators.rsi(c, 14),
        "vol_ratio": d["volume"] / indicators.sma(d["volume"], 20).replace(0, np.nan),
    }
    return {k: pd.Series(v.to_numpy(), index=d["date"]) for k, v in out.items()}


def build(conn, symbols: list[str] | None = None, with_score: bool = False) -> Panel:
    symbols = symbols or storage.active_symbols(conn)
    issues = pd.read_sql_query(
        "SELECT symbol, date, issue FROM data_issues WHERE issue IN ('price_jump','price_spike') "
        "AND date IS NOT NULL", conn)
    issues["date"] = pd.to_datetime(issues["date"])
    cols = {k: {} for k in ("open", "high", "low", "close", "volume", "atr", "no_entry")}
    extra: dict[str, dict] = {}
    for sym in symbols:
        df = storage.load_prices(conn, sym)
        if len(df) < 30:
            continue
        df["date"] = pd.to_datetime(df["date"])
        mine = issues[issues["symbol"] == sym]
        jumps = sorted(mine.loc[mine["issue"] == "price_jump", "date"].to_numpy())
        spikes = sorted(mine.loc[mine["issue"] == "price_spike", "date"].to_numpy())
        df, jump_rows = clean_symbol(df, jumps, spikes)
        idx = df["date"]
        for k in ("open", "high", "low", "close", "volume"):
            cols[k][sym] = pd.Series(df[k].to_numpy(), index=idx)
        cols["atr"][sym] = pd.Series(indicators.atr(df, 14).to_numpy(), index=idx)
        blk = np.zeros(len(df), bool)
        for r in jump_rows:
            blk[max(r - 1, 0): r + JUMP_BLACKOUT] = True
        cols["no_entry"][sym] = pd.Series(blk, index=idx)
        for k, v in _per_symbol_features(df).items():
            extra.setdefault(k, {})[sym] = v
        if with_score:
            from .. import backtest
            h = backtest.score_history(df)
            for k in ("score", "rr", "stop", "target"):
                extra.setdefault(k, {})[sym] = pd.Series(h[k].to_numpy(), index=idx)

    w = {k: pd.DataFrame(v).sort_index() for k, v in cols.items()}
    dates = w["close"].index
    w = {k: v.reindex(dates) for k, v in w.items()}
    value = (w["close"] * w["volume"]).fillna(0.0)
    value_med = value.rolling(config.LIQUIDITY_BARS, min_periods=20).median()
    liq_rank = value_med.rank(axis=1, ascending=False, method="first")
    no_entry = w["no_entry"].fillna(False).astype(bool)
    return Panel(open=w["open"], high=w["high"], low=w["low"], close=w["close"],
                 close_ff=w["close"].ffill(), volume=w["volume"].fillna(0.0),
                 value_med=value_med, liq_rank=liq_rank, atr=w["atr"].ffill(),
                 no_entry=no_entry,
                 extra={k: pd.DataFrame(v).reindex(dates) for k, v in extra.items()})


def market_index(p: Panel, top: int = 50, rebalance: int = 1) -> pd.Series:
    """Equal-weight index of the `top` most liquid stocks.

    rebalance=1: back to equal weights every day. Good as a market-trend
    signal, but a poor benchmark: small EGX stocks trend day to day, so daily
    rebalancing loses a lot. rebalance=63 (quarterly, members picked with the
    liquidity known that day) is close to EGX70 EWI and is the realistic "buy
    all liquid stocks and hold" benchmark."""
    cf = p.close_ff.to_numpy(float)
    rk = p.liq_rank.to_numpy(float)
    n = len(cf)
    val = np.ones(n)
    members, base, level = None, None, 1.0
    for i in range(1, n):
        if members is None or (i - 1) % rebalance == 0:
            members = np.flatnonzero((rk[i - 1] <= top) & ~np.isnan(cf[i - 1]))
            base, level = cf[i - 1, members], val[i - 1]
        if members.size == 0:
            val[i] = val[i - 1]
            continue
        rel = cf[i, members] / base
        val[i] = level * np.nanmean(rel)
    return pd.Series(val, index=p.dates, name=f"EW{top}" + ("" if rebalance == 1 else f"r{rebalance}"))


def benchmark_series(conn, name: str, dates: pd.DatetimeIndex) -> pd.Series | None:
    """Close of an index / FX rate from the benchmarks table, on our trading days."""
    df = storage.load_benchmark(conn, name)
    if df.empty:
        return None
    s = pd.Series(df["close"].to_numpy(), index=pd.to_datetime(df["date"]), name=name)
    return s.reindex(s.index.union(dates)).ffill().reindex(dates)
