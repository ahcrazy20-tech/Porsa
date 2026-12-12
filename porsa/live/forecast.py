"""Simple "what usually happened next" forecast for one stock.

For every stock and every past day we label the setup with 4 plain features:
    trend   up (close > SMA50 > SMA200) / down (close < SMA50 < SMA200) / mixed
    rsi     RSI(14) in <35 / 35-50 / 50-65 / >65
    vol     ATR(14) as % of price: <2.5 / 2.5-4 / >4
    market  EGX30 regime: up / down / mixed (same rule as appdata.market_block)
Then, for each setup, we measure what the stock did over the next 5/10/20
trading days (close to close, before costs) and the deepest dip on the way
(lowest low / today's close). Only liquid days count (median value >= 1M EGP).

Today's setup of a stock is looked up in that table. The buckets were fixed
before looking at results (no tuning), and `check()` measures on 2022+ data
whether a table built only from 2015-2021 told anything useful.

This is a spread of past outcomes in similar setups, not a promise.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HORIZONS = (5, 10, 20)
MIN_N = 300            # fewer past cases than this: fall back to fewer features
MIN_VALUE = 1_000_000  # EGP/day, same liquidity floor as the rest of the project
CLIP = 0.6             # ignore moves beyond +-60% (data errors)


def _regime(egx: pd.Series) -> pd.Series:
    sma = egx.rolling(200).mean()
    up = (egx > sma) & (sma > sma.shift(20))
    down = (egx <= sma) & (sma <= sma.shift(20))
    r = pd.Series("mixed", index=egx.index)
    r[up] = "up"
    r[down] = "down"
    r[sma.isna()] = ""
    return r


def labels(p, egx: pd.Series | None) -> dict[str, pd.DataFrame]:
    """Setup labels per (date, symbol) as small string frames ('' = unknown)."""
    c = p.close
    s50, s200, rsi = p.extra["sma50"], p.extra["sma200"], p.extra["rsi14"]
    trend = pd.DataFrame("mixed", index=c.index, columns=c.columns)
    trend[(c > s50) & (s50 > s200)] = "up"
    trend[(c < s50) & (s50 < s200)] = "down"
    trend[s200.isna() | c.isna()] = ""
    rb = pd.DataFrame("", index=c.index, columns=c.columns)
    rb[rsi < 35] = "<35"
    rb[(rsi >= 35) & (rsi < 50)] = "35-50"
    rb[(rsi >= 50) & (rsi < 65)] = "50-65"
    rb[rsi >= 65] = ">65"
    atrp = p.atr / c * 100
    vb = pd.DataFrame("", index=c.index, columns=c.columns)
    vb[atrp < 2.5] = "<2.5"
    vb[(atrp >= 2.5) & (atrp < 4)] = "2.5-4"
    vb[atrp >= 4] = ">4"
    reg = _regime(egx.reindex(c.index).ffill()) if egx is not None else pd.Series("", index=c.index)
    mk = pd.DataFrame(np.repeat(reg.to_numpy()[:, None], c.shape[1], axis=1), index=c.index, columns=c.columns)
    return {"trend": trend, "rsi": rb, "vol": vb, "market": mk}


def outcomes(p) -> dict[str, pd.DataFrame]:
    """Forward % move and deepest dip for each horizon."""
    c = p.close_ff.where(p.close.notna())
    out = {}
    for h in HORIZONS:
        out[f"r{h}"] = ((p.close_ff.shift(-h) / c - 1).clip(-CLIP, CLIP)) * 100
        low_ahead = p.low.ffill().iloc[::-1].rolling(h, min_periods=1).min().iloc[::-1].shift(-1)
        out[f"dd{h}"] = ((low_ahead / c - 1).clip(-CLIP, 0)) * 100
    return out


def long_table(p, egx) -> pd.DataFrame:
    lab = labels(p, egx)
    out = outcomes(p)
    ok = (p.value_med >= MIN_VALUE) & p.close.notna() & ~p.no_entry
    frames = {k: v.where(ok) for k, v in {**lab, **out}.items()}
    df = pd.concat({k: v.stack(future_stack=True) for k, v in frames.items()}, axis=1)
    df = df.dropna(subset=["trend"])
    df = df[(df["trend"] != "") & (df["rsi"] != "") & (df["vol"] != "") & (df["market"] != "")]
    df.index.names = ["date", "symbol"]
    return df


LEVELS = (("trend", "rsi", "vol", "market"), ("trend", "rsi", "market"), ("trend", "rsi"), ("trend",))


def _stats(x: pd.DataFrame) -> dict:
    res = {"n": int(len(x))}
    for h in HORIZONS:
        r = x[f"r{h}"].dropna()
        d = x[f"dd{h}"].dropna()
        if len(r) < 50:
            continue
        res[str(h)] = {"median": round(float(r.median()), 2), "up_pct": round(float((r > 0).mean() * 100), 1),
                       "p25": round(float(r.quantile(.25)), 2), "p75": round(float(r.quantile(.75)), 2),
                       "dip_median": round(float(d.median()), 2), "n": int(len(r))}
    return res


def lookup(df: pd.DataFrame, setup: dict) -> dict | None:
    """Stats of past cases with the same setup (dropping features until there are enough)."""
    for keys in LEVELS:
        m = np.ones(len(df), bool)
        for k in keys:
            m &= (df[k] == setup.get(k)).to_numpy()
        if m.sum() >= MIN_N:
            st = _stats(df[m])
            st["matched_on"] = list(keys)
            return st
    return None


def verdict(st: dict | None, h: str = "20") -> str:
    """up / down / unclear, deliberately strict. Used only by check(): on 2022+ data these calls
    had no skill (rank corr -0.07), so the app shows ranges, not a direction, from this table."""
    if not st or h not in st:
        return "unclear"
    x = st[h]
    if x["median"] >= 1.5 and x["up_pct"] >= 55:
        return "up"
    if x["median"] <= -1.5 and x["up_pct"] <= 45:
        return "down"
    return "unclear"


def current(p, egx, df: pd.DataFrame | None = None) -> dict[str, dict]:
    """Forecast block for every stock's last trading day."""
    df = long_table(p, egx) if df is None else df
    lab = labels(p, egx)
    out = {}
    for sym in p.close.columns:
        col = p.close[sym]
        if col.notna().sum() == 0:
            continue
        last = col.last_valid_index()
        setup = {k: lab[k].at[last, sym] for k in lab}
        if any(v == "" for v in setup.values()):
            out[sym] = {"setup": setup, "stats": None, "own": None}
            continue
        st = lookup(df, setup)
        own = df.xs(sym, level="symbol", drop_level=True) if sym in df.index.get_level_values(1) else None
        own_st = None
        if own is not None:
            m = np.ones(len(own), bool)
            for k in ("trend", "rsi"):
                m &= (own[k] == setup[k]).to_numpy()
            if m.sum() >= 60:
                own_st = _stats(own[m])
        out[sym] = {"setup": setup, "stats": st, "own": own_st}
    return out


def check(p, egx, split: str = "2022-01-01") -> dict:
    """Honesty test: build the table on data before `split`, judge on data after it.
    Returns realized 20-day results grouped by what the table said."""
    df = long_table(p, egx)
    dates = df.index.get_level_values("date")
    train, test = df[dates < pd.Timestamp(split)], df[dates >= pd.Timestamp(split)]
    keys = ["trend", "rsi", "vol", "market"]
    verd, pred = {}, {}
    for key, _ in test.groupby(keys):
        st = lookup(train, dict(zip(keys, key)))
        verd[key] = verdict(st)
        pred[key] = st["20"]["median"] if st and "20" in st else np.nan
    k = pd.MultiIndex.from_frame(test[keys])
    t = test.assign(verdict=[verd[x] for x in k], pred=[pred[x] for x in k]).dropna(subset=["r20"])
    res = {"test_all": {"median_20d": round(float(t["r20"].median()), 2),
                        "up_pct": round(float((t["r20"] > 0).mean() * 100), 1), "n": int(len(t))}}
    for v, g in t.groupby("verdict"):
        res[v] = {"n": int(len(g)), "median_20d": round(float(g["r20"].median()), 2),
                  "mean_20d": round(float(g["r20"].mean()), 2),
                  "up_pct": round(float((g["r20"] > 0).mean() * 100), 1)}
    g = t.dropna(subset=["pred"]).groupby(keys).agg(pred=("pred", "first"), real=("r20", "median"))
    res["rank_corr"] = round(float(g["pred"].rank().corr(g["real"].rank())), 3)
    return res
