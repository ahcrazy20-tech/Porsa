"""Japanese candlestick patterns, for the app's chart markers and lessons.

Pure functions on wide tables (rows = days, columns = symbols) or on one
stock (Series). No look-ahead: a pattern on day t uses bars t-2..t only, and
the "trend before" check uses closes up to t.

IMPORTANT data caveat: in TradingView's EGX data the OPEN is usually just the
previous close (see the big-gainers note in PROJECT_STATUS). Patterns that
depend on the body (open vs close) are therefore approximate here. The app
says so, and shows how each pattern actually did on this data.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TREND_BARS = 5          # "after a fall / rise" = close vs close 5 bars ago

# code -> (Arabic name, English name, bullish?)  bullish None = neutral
PATTERNS = {
    "hammer": ("المطرقة", "Hammer", True),
    "bull_engulf": ("الابتلاع الشرائي", "Bullish engulfing", True),
    "morning_star": ("نجمة الصباح", "Morning star", True),
    "three_soldiers": ("الجنود الثلاثة", "Three white soldiers", True),
    "shooting_star": ("الشهاب", "Shooting star", False),
    "bear_engulf": ("الابتلاع البيعي", "Bearish engulfing", False),
    "evening_star": ("نجمة المساء", "Evening star", False),
    "three_crows": ("الغربان الثلاثة", "Three black crows", False),
    "doji": ("الدوجي", "Doji", None),
}


def detect(o, h, l, c) -> dict[str, pd.DataFrame | pd.Series]:
    """Boolean table per pattern. Inputs: DataFrames (or Series) of the same shape."""
    rng = (h - l)
    body = (c - o).abs()
    top = np.maximum(o, c)
    bot = np.minimum(o, c)
    upper = h - top
    lower = bot - l
    green = c > o
    red = c < o
    ok = rng > 0
    avg_body = body.rolling(10, min_periods=5).mean()
    fell = c < c.shift(TREND_BARS)
    rose = c > c.shift(TREND_BARS)
    sh = lambda x, k=1: x.shift(k)

    out = {}
    out["doji"] = ok & (body <= 0.1 * rng) & (rng > 0.5 * avg_body)
    small_body = body <= 0.35 * rng
    out["hammer"] = ok & small_body & (lower >= 2 * body) & (upper <= 0.25 * rng) & sh(fell).fillna(False) & ~out["doji"]
    out["shooting_star"] = ok & small_body & (upper >= 2 * body) & (lower <= 0.25 * rng) & sh(rose).fillna(False) & ~out["doji"]
    out["bull_engulf"] = sh(red) & green & (o <= sh(c)) & (c >= sh(o)) & (body > sh(body)) & sh(fell)
    out["bear_engulf"] = sh(green) & red & (o >= sh(c)) & (c <= sh(o)) & (body > sh(body)) & sh(rose)
    big2 = sh(body, 2) >= sh(avg_body, 2)
    small1 = sh(body) <= 0.3 * sh(body, 2)
    mid2 = (sh(o, 2) + sh(c, 2)) / 2
    out["morning_star"] = sh(red, 2) & big2 & small1 & green & (c > mid2) & sh(fell, 2)
    out["evening_star"] = sh(green, 2) & big2 & small1 & red & (c < mid2) & sh(rose, 2)

    def three(col, up):
        g = green if up else red
        step = (c > sh(c)) if up else (c < sh(c))
        inside = (o >= sh(bot)) & (o <= sh(top))           # opens inside the previous body
        clean = (upper <= 0.3 * rng) if up else (lower <= 0.3 * rng)
        one = g & step & inside & clean & (body >= 0.5 * avg_body)
        return one & sh(one) & sh(one, 2)
    out["three_soldiers"] = three("three_soldiers", True) & sh(fell, 3)
    out["three_crows"] = three("three_crows", False) & sh(rose, 3)
    return {k: v.fillna(False).astype(bool) if hasattr(v, "fillna") else v for k, v in out.items()}


def forward_stats(p, horizons=(5, 10), min_value=1_000_000) -> dict:
    """How the market did after each pattern: % of times up and average move,
    over all liquid stocks and days. Same numbers for 'any day' as a baseline."""
    pats = detect(p.open, p.high, p.low, p.close)
    liquid = (p.value_med >= min_value) & p.close.notna()
    res = {"baseline": {}, "patterns": {}}
    fwd = {h: (p.close_ff.shift(-h) / p.close - 1) * 100 for h in horizons}
    for h in horizons:
        f = fwd[h].where(liquid)
        v = f.stack().dropna()
        res["baseline"][str(h)] = {"n": int(len(v)), "up_pct": round(float((v > 0).mean() * 100), 1),
                                   "avg_pct": round(float(v.mean()), 2), "med_pct": round(float(v.median()), 2)}
    for code, mask in pats.items():
        row = {}
        for h in horizons:
            v = fwd[h].where(mask & liquid).stack().dropna()
            v = v.clip(-60, 60)          # one bad print must not drive the average
            row[str(h)] = {"n": int(len(v)), "up_pct": round(float((v > 0).mean() * 100), 1) if len(v) else None,
                           "avg_pct": round(float(v.mean()), 2) if len(v) else None,
                           "med_pct": round(float(v.median()), 2) if len(v) else None}
        res["patterns"][code] = row
    # how often the open is just yesterday's close (the data caveat), last 2 years
    recent = p.open.index >= p.open.index[-1] - pd.Timedelta(days=730)
    eq = ((p.open - p.close.shift()).abs() <= 1e-9 * p.close.abs().fillna(1) + 1e-6)[recent]
    has = p.open.notna() & p.close.shift().notna()
    res["open_equals_prev_close_pct"] = round(float(eq[has[recent]].stack().mean() * 100), 1)
    return res


def recent_events(df: pd.DataFrame, n: int) -> list[list]:
    """Patterns in the last n bars of one stock: [[bar index within the last n, code], ...]."""
    pats = detect(df["open"], df["high"], df["low"], df["close"])
    start = max(0, len(df) - n)
    out = []
    for code, s in pats.items():
        for i in np.flatnonzero(s.to_numpy()[start:]):
            out.append([int(i), code])
    return sorted(out)
