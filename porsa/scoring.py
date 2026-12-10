"""Score every stock 0-100 for a short swing trade (days to weeks) and
propose a target, a stop-loss and the reward/risk ratio.

The weights below are a reasonable starting point, NOT a proven edge.
Phase 3 (backtest) must check whether higher scores actually win more often,
and the weights will be changed based on that, not on feelings."""
from __future__ import annotations

import math
from datetime import date

import pandas as pd

from . import config, indicators, quality, storage

# Max points of each part. Sum = 100.
WEIGHTS = {"trend": 30, "momentum": 20, "macd": 20, "volume": 15, "setup": 15}


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def score_trend(row, sma50_10d_ago) -> float:
    """Is the stock in an up-trend? Swing trades work best with the trend."""
    pts = 0.0
    if _ok(row.sma20) and row.close > row.sma20:
        pts += 5
    if _ok(row.sma50) and row.close > row.sma50:
        pts += 10
    if _ok(row.sma50) and _ok(sma50_10d_ago) and row.sma50 > sma50_10d_ago:
        pts += 5   # the 50-day average itself is rising
    if _ok(row.sma200):
        if _ok(row.sma50) and row.sma50 > row.sma200:
            pts += 10
    elif _ok(row.sma20) and _ok(row.sma50) and row.sma20 > row.sma50:
        pts += 5   # short clean history: no 200-day average, half credit
    return pts


def score_momentum(rsi: float) -> float:
    """RSI 50-65 = healthy strength. Above 70 = late / stretched entry.
    Below 40 = weak; buying weakness is a different strategy (mean reversion)
    that we do not score here."""
    if not _ok(rsi):
        return 0.0
    if 50 <= rsi < 65:
        return 20
    if 65 <= rsi < 70:
        return 14
    if 40 <= rsi < 50:
        return 10
    if 70 <= rsi < 80:
        return 6
    if 30 <= rsi < 40:
        return 4
    return 0   # >= 80 (very stretched) or < 30 (falling knife)


def score_macd(df: pd.DataFrame) -> float:
    hist = df["macd_hist"]
    if hist.isna().iloc[-1] or len(hist) < 6:
        return 0.0
    pts = 0.0
    if hist.iloc[-1] > 0:
        pts += 8
    if hist.iloc[-1] > hist.iloc[-2]:
        pts += 6   # momentum improving
    if df["macd"].iloc[-1] > 0:
        pts += 3
    last6 = hist.tail(6)
    if (last6.iloc[:-1] <= 0).any() and last6.iloc[-1] > 0:
        pts += 3   # fresh bullish cross in the last 5 days
    return pts


def score_volume(row, prev_close: float) -> float:
    """Volume confirms the move: big volume on an up day = buyers.
    Big volume on a down day = sellers (distribution) = 0 points."""
    if not _ok(row.vol_ratio):
        return 0.0
    up = row.close > prev_close
    if up and row.vol_ratio >= 1.5:
        return 15
    if up and row.vol_ratio >= 1.0:
        return 10
    if not up and row.vol_ratio >= 1.5:
        return 0
    return 5


def trade_levels(close: float, atr: float, support, resistance) -> dict:
    """Stop, target and reward/risk for buying at today's close."""
    # Stop below support, kept between SL_MIN_ATR and SL_MAX_ATR away.
    raw_risk = (close - (support - config.SL_ATR_BUFFER * atr)) if _ok(support) \
        else config.SL_MAX_ATR * atr
    risk = min(max(raw_risk, config.SL_MIN_ATR * atr), config.SL_MAX_ATR * atr)
    stop = close - risk

    if _ok(resistance):
        target = min(resistance, close + config.TARGET_MAX_ATR * atr)
        basis = "resistance" if target == resistance else "atr_cap"
    else:
        target = close + config.TARGET_ATR * atr
        basis = "atr_new_high"
    reward = target - close
    return {"stop": stop, "target": target, "target_basis": basis,
            "rr": reward / risk if risk > 0 else float("nan")}


def score_setup(rr: float, close: float, sma20: float, atr: float) -> float:
    """Is the trade worth taking at this price?"""
    pts = 0.0
    if _ok(rr):
        if rr >= 2:
            pts = 15
        elif rr >= 1.5:
            pts = 10
        elif rr >= 1:
            pts = 5
    # Chasing: price far above its 20-day average tends to pull back first.
    if _ok(sma20) and atr > 0 and (close - sma20) / atr > 3:
        pts -= 5
    return max(pts, 0.0)


def score_stock(df: pd.DataFrame) -> dict | None:
    """Score the last bar of one stock. df = clean prices, oldest first."""
    if len(df) < 30:
        return None
    d = indicators.add_indicators(df)
    row = d.iloc[-1]
    if not _ok(row.atr) or row.atr <= 0:
        return None
    support, resistance = indicators.support_resistance(
        d, min_gap=config.SR_MIN_GAP_ATR * row.atr)
    lv = trade_levels(row.close, row.atr, support, resistance)
    sma50_old = d["sma50"].iloc[-11] if len(d) > 11 else float("nan")

    parts = {
        "trend": score_trend(row, sma50_old),
        "momentum": score_momentum(row.rsi),
        "macd": score_macd(d),
        "volume": score_volume(row, d["close"].iloc[-2]),
        "setup": score_setup(lv["rr"], row.close, row.sma20, row.atr),
    }
    recent_value = d["value_egp"].tail(config.LIQUIDITY_BARS).median()
    return {
        "date": row.date, "close": row.close, "score": sum(parts.values()), **parts,
        "rsi": row.rsi, "atr_pct": row.atr / row.close * 100, "vol_ratio": row.vol_ratio,
        "support": support, "resistance": resistance,
        "target": lv["target"], "stop": lv["stop"], "target_basis": lv["target_basis"],
        "target_pct": (lv["target"] / row.close - 1) * 100,
        "stop_pct": (lv["stop"] / row.close - 1) * 100,
        "rr": lv["rr"], "value_m_egp": recent_value / 1e6, "bars": len(d),
    }


def label(score: float, rr: float) -> str:
    if not _ok(rr) or rr < config.MIN_RR:
        return ""
    if score >= config.SCORE_STRONG:
        return "strong"
    if score >= config.SCORE_WATCH:
        return "watch"
    return ""


def analyze_all(conn, symbols: list[str] | None = None) -> pd.DataFrame:
    """Score all active stocks. Returns one row per stock, best first.
    Column `excluded` says why a stock can't be picked (empty = pickable)."""
    symbols = symbols or storage.active_symbols(conn)
    names = dict(conn.execute("SELECT symbol, name FROM symbols"))
    newest = conn.execute("SELECT MAX(date) FROM prices").fetchone()[0]
    newest = date.fromisoformat(newest) if newest else None

    rows = []
    for sym in symbols:
        df = quality.load_clean_prices(conn, sym)
        res = score_stock(df) if not df.empty else None
        if res is None:
            rows.append({"symbol": sym, "name": names.get(sym), "bars": len(df),
                         "excluded": "no_data" if df.empty else "too_few_bars"})
            continue
        reasons = []
        if len(df) < config.MIN_BARS:
            reasons.append("short_history")
        if config.EXCLUDE_ILLIQUID and res["value_m_egp"] * 1e6 < config.MIN_DAILY_VALUE_EGP:
            reasons.append("illiquid")
        if newest and (newest - res["date"]).days > config.MAX_LAG_DAYS:
            reasons.append("stale")
        rows.append({"symbol": sym, "name": names.get(sym), **res,
                     "excluded": ",".join(reasons)})

    out = pd.DataFrame(rows)
    if "score" not in out:
        return out
    out["signal"] = [label(s, rr) if not ex and _ok(s) else ""
                     for s, rr, ex in zip(out["score"], out["rr"], out["excluded"])]
    out["pickable"] = out["excluded"] == ""
    out = out.sort_values(["pickable", "score", "rr"], ascending=False, na_position="last")
    return out.drop(columns="pickable").reset_index(drop=True)
