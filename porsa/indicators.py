"""Technical indicators. Pure functions: they take a price DataFrame
(columns date, open, high, low, close, volume, oldest first) and return
new columns. No database or network access here, so the backtest in phase 3
can reuse exactly the same code."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


def sma(series: pd.Series, n: int) -> pd.Series:
    return series.rolling(n, min_periods=n).mean()


def ema(series: pd.Series, n: int) -> pd.Series:
    return series.ewm(span=n, adjust=False, min_periods=n).mean()


def _wilder(series: pd.Series, n: int) -> pd.Series:
    """Wilder's smoothing (used by RSI and ATR in most charting apps)."""
    return series.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = _wilder(delta.clip(lower=0), n)
    loss = _wilder(-delta.clip(upper=0), n)
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    # No losses at all in the window -> RSI is 100.
    return out.where(loss != 0, 100.0).where(gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "macd_signal": sig, "macd_hist": line - sig})


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev_close = df["close"].shift()
    true_range = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return _wilder(true_range, n)


def swing_points(df: pd.DataFrame, k: int) -> tuple[pd.Series, pd.Series]:
    """A swing high is a high that is the highest of the k bars on each side
    (a local top). Same for swing lows. The last k bars can never be confirmed
    yet, which is correct: using them would peek into the future in a backtest."""
    window = 2 * k + 1
    hi = df["high"]
    lo = df["low"]
    is_high = hi == hi.rolling(window, center=True).max()
    is_low = lo == lo.rolling(window, center=True).min()
    return hi.where(is_high), lo.where(is_low)


def support_resistance(df: pd.DataFrame, lookback: int | None = None,
                       k: int | None = None, min_gap: float = 0.0
                       ) -> tuple[float | None, float | None]:
    """Nearest support below and nearest resistance above the last close,
    from swing points in the last `lookback` bars. Levels closer than
    `min_gap` (in price units) to the close are ignored: they are noise, not
    a real floor/ceiling. None = nothing found (e.g. price at a new high has
    no resistance above)."""
    lookback = lookback or config.SR_LOOKBACK
    k = k or config.SR_SWING_BARS
    recent = df.tail(lookback).reset_index(drop=True)
    if len(recent) < 2 * k + 1:
        return None, None
    highs, lows = swing_points(recent, k)
    close = float(recent["close"].iloc[-1])
    levels = pd.concat([highs.dropna(), lows.dropna()])
    # An old resistance that was broken becomes support and vice versa,
    # so both swing highs and lows count on both sides.
    below = levels[levels < close - min_gap]
    above = levels[levels > close + min_gap]
    support = float(below.max()) if not below.empty else None
    resistance = float(above.min()) if not above.empty else None
    return support, resistance


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of df with all indicator columns added."""
    out = df.copy()
    c = out["close"]
    for n in config.MA_PERIODS:
        out[f"sma{n}"] = sma(c, n)
    out["rsi"] = rsi(c, config.RSI_PERIOD)
    out = out.join(macd(c, *config.MACD_PARAMS))
    out["atr"] = atr(out, config.ATR_PERIOD)
    out["vol_avg"] = sma(out["volume"], config.VOLUME_AVG_BARS)
    out["vol_ratio"] = out["volume"] / out["vol_avg"].replace(0, np.nan)
    out["value_egp"] = c * out["volume"]
    return out
