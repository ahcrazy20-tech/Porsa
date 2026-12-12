"""Files for the phone app's "analyse any stock" and "gold" pages.

    python -m porsa.cli appdata [--out app-data]

Written to OUT_DIR (default: app-data/), which the workflow pushes as a
single-commit branch `app-data` (force-pushed every day, so git history does
not grow). The app reads them from raw.githubusercontent.com.

    index.json          one short row per stock (search list + scanner)
    stocks/<SYM>.json   full analysis + about one year of daily bars
    gold.json           gold in USD/oz and an estimate per gram in EGP

Everything here DESCRIBES the past. The "ranges" are how far the price moved
in the past over the same number of days: a spread of outcomes, not a forecast.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .. import backtest, config, indicators, patterns, quality, scoring, storage
from ..research import panel, strategies

SCHEMA_VERSION = 1
VOL_TARGET = 0.194   # round 7: median EW50 volatility 2016-21 (reports/research/round7_results.md)
BARS = 260                     # ~1 year of daily bars per stock
GOLD_BARS = 520                # ~2 years for gold (trades ~5 days a week)
HORIZONS = (5, 20, 60)         # trading days ahead for the ranges
PCTS = (10, 25, 50, 75, 90)
MIN_RANGE_SAMPLES = 150        # fewer past windows than this = no range shown
TROY_OZ_G = 31.1034768
F5 = {"n": 55, "vol_min": 1.5, "top": 50}   # same as the daily strategy (runner.final_experiment)


def _r(x, nd=4):
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else round(v, nd)


def _series(values, nd=4) -> list:
    return [_r(v, nd) for v in values]


def forward_ranges(close: pd.Series, trend_now: bool | None = None,
                   trend: pd.Series | None = None) -> dict:
    """Spread of past returns over each horizon (percent), using every
    overlapping window. If `trend` (a True/False series, e.g. close > SMA200)
    is given, also the same numbers using only days with today's trend state."""
    c = close.dropna()
    out = {}
    for h in HORIZONS:
        fwd = (c.shift(-h) / c - 1).dropna() * 100
        if len(fwd) < MIN_RANGE_SAMPLES:
            continue
        row = {"n": int(len(fwd)), "up_pct": _r((fwd > 0).mean() * 100, 1),
               **{f"p{q}": _r(np.percentile(fwd, q), 2) for q in PCTS}}
        if trend is not None and trend_now is not None:
            same = fwd[trend.reindex(fwd.index).fillna(not trend_now).astype(bool) == trend_now]
            if len(same) >= MIN_RANGE_SAMPLES:
                row["same_trend"] = {"n": int(len(same)), "up_pct": _r((same > 0).mean() * 100, 1),
                                     **{f"p{q}": _r(np.percentile(same, q), 2) for q in PCTS}}
        out[str(h)] = row
    return out


def _chg(c: pd.Series, k: int):
    c = c.dropna()
    return _r((c.iloc[-1] / c.iloc[-1 - k] - 1) * 100, 2) if len(c) > k else None


def trend_label(close, sma20, sma50, sma200) -> str:
    """Plain words for the moving-average picture."""
    ok = lambda x: x is not None and not (isinstance(x, float) and math.isnan(x))
    if ok(sma200) and ok(sma50):
        if close > sma50 > sma200:
            return "up"
        if close < sma50 < sma200:
            return "down"
        return "mixed"
    if ok(sma50):
        return "up" if close > sma50 else "down"
    return "unknown"


def indicator_block(d: pd.DataFrame) -> dict:
    """Last values of the indicators (d = output of indicators.add_indicators)."""
    row = d.iloc[-1]
    prev = d.iloc[-2] if len(d) > 1 else row
    return {
        "rsi": _r(row.rsi, 1), "macd": _r(row.macd), "macd_signal": _r(row.macd_signal),
        "macd_hist": _r(row.macd_hist), "macd_hist_prev": _r(prev.macd_hist),
        "sma20": _r(row.sma20), "sma50": _r(row.sma50), "sma200": _r(row.sma200),
        "atr": _r(row.atr), "atr_pct": _r(row.atr / row.close * 100, 2) if row.atr == row.atr else None,
        "vol_ratio": _r(row.vol_ratio, 2) if "vol_ratio" in d else None,
        "high_52w": _r(d["high"].tail(250).max()), "low_52w": _r(d["low"].tail(250).min()),
        "trend": trend_label(row.close, row.sma20, row.sma50, row.sma200),
    }


def f5_status(p: panel.Panel) -> pd.DataFrame:
    """Each condition of the daily breakout strategy (F5) on the last day."""
    x = p.extra
    n = F5["n"]
    prior_high = p.high.shift(1).rolling(n, min_periods=n).max().iloc[-1]
    close = p.close.iloc[-1]
    liq = strategies.liquid(p, F5["top"]).iloc[-1]
    st = pd.DataFrame({
        "close": close, "prior_high": prior_high,
        "breakout": close > prior_high,
        "volume_ok": x["vol_ratio"].iloc[-1] >= F5["vol_min"],
        "vol_ratio": x["vol_ratio"].iloc[-1],
        "above_sma200": close > x["sma200"].iloc[-1],
        "sma50_above_200": x["sma50"].iloc[-1] > x["sma200"].iloc[-1],
        "liquid_top50": liq, "liq_rank": p.liq_rank.iloc[-1],
    })
    st["signal"] = st[["breakout", "volume_ok", "above_sma200", "sma50_above_200", "liquid_top50"]].all(axis=1)
    st["to_breakout_pct"] = (st["prior_high"] / p.close_ff.iloc[-1] - 1) * 100   # no trade today: last close
    return st


def _bars(df: pd.DataFrame, n: int, volume=True) -> dict:
    t = df.tail(n)
    out = {"d": [str(pd.Timestamp(x).date()) for x in t["date"]],
           "o": _series(t["open"]), "h": _series(t["high"]), "l": _series(t["low"]), "c": _series(t["close"])}
    if volume and "volume" in t:
        out["v"] = [int(v) if v == v else 0 for v in t["volume"]]
    for k in ("sma20", "sma50", "sma200"):
        if k in t:
            out[k] = _series(t[k])
    if "rsi" in t:
        out["rsi"] = _series(t["rsi"], 1)
    return out


def stock_file(sym: str, name: str, scored: dict | None, excluded: str, signal: str,
               full: pd.DataFrame, f5: pd.Series | None, hist: dict) -> dict:
    """full = panel-cleaned bars of the stock (date, open, high, low, close, volume)."""
    d = indicators.add_indicators(full.reset_index(drop=True))
    close = d.set_index("date")["close"]
    above200 = (d["close"] > d["sma200"]).set_axis(d["date"])
    now_above = bool(d["close"].iloc[-1] > d["sma200"].iloc[-1]) if d["sma200"].notna().iloc[-1] else None
    out = {
        "schema_version": SCHEMA_VERSION, "symbol": sym, "name": name,
        "date": str(pd.Timestamp(d["date"].iloc[-1]).date()), "close": _r(d["close"].iloc[-1]),
        "chg": {"1d": _chg(close, 1), "5d": _chg(close, 5), "20d": _chg(close, 20),
                "60d": _chg(close, 60), "250d": _chg(close, 250)},
        "ind": indicator_block(d),
        "score": None, "levels": None, "signal": signal, "excluded": excluded,
        "hist": hist.get(signal) if signal else None,
        "f5": None,
        "ranges": forward_ranges(close, now_above, above200 if now_above is not None else None),
        "bars": _bars(d, BARS),
        "pat": patterns.recent_events(d, BARS),     # [[index in bars, pattern code], ...]
    }
    if scored:
        out["score"] = {"total": _r(scored["score"], 1),
                        **{k: _r(scored[k], 1) for k in scoring.WEIGHTS},
                        "max": dict(scoring.WEIGHTS)}
        out["levels"] = {k: _r(scored[k]) for k in ("support", "resistance", "target", "stop")}
        out["levels"].update({"target_pct": _r(scored["target_pct"], 2), "stop_pct": _r(scored["stop_pct"], 2),
                              "rr": _r(scored["rr"], 2), "target_basis": scored["target_basis"],
                              "value_m_egp": _r(scored["value_m_egp"], 2)})
    if f5 is not None:
        out["f5"] = {"signal": bool(f5["signal"]), "breakout": bool(f5["breakout"]),
                     "volume_ok": bool(f5["volume_ok"]), "vol_ratio": _r(f5["vol_ratio"], 2),
                     "above_sma200": bool(f5["above_sma200"]), "sma50_above_200": bool(f5["sma50_above_200"]),
                     "liquid_top50": bool(f5["liquid_top50"]),
                     "liq_rank": int(f5["liq_rank"]) if f5["liq_rank"] == f5["liq_rank"] else None,
                     "prior_high": _r(f5["prior_high"]), "to_breakout_pct": _r(f5["to_breakout_pct"], 2),
                     "days": F5["n"]}
    return out


def gold_file(conn) -> dict | None:
    g = storage.load_benchmark(conn, "XAUUSD")
    if len(g) < 250:
        return None
    g["date"] = pd.to_datetime(g["date"])
    g["volume"] = np.nan
    d = indicators.add_indicators(g)
    d = d.drop(columns=["vol_avg", "vol_ratio", "value_egp"], errors="ignore")
    close = d.set_index("date")["close"]
    above200 = (d["close"] > d["sma200"]).set_axis(d["date"])
    now_above = bool(d["close"].iloc[-1] > d["sma200"].iloc[-1])
    row = d.iloc[-1]
    support, resistance = indicators.support_resistance(d, min_gap=config.SR_MIN_GAP_ATR * row.atr)
    out = {
        "schema_version": SCHEMA_VERSION, "symbol": "XAUUSD", "name": "Gold (USD per troy ounce)",
        "date": str(row.date.date()), "close": _r(row.close, 2),
        "chg": {"1d": _chg(close, 1), "5d": _chg(close, 5), "20d": _chg(close, 20),
                "60d": _chg(close, 60), "250d": _chg(close, 250)},
        "ind": indicator_block(d),
        "levels": {"support": _r(support, 2), "resistance": _r(resistance, 2)},
        "ranges": forward_ranges(close, now_above, above200),
        "bars": _bars(d, GOLD_BARS, volume=False),
        "pat": patterns.recent_events(d, GOLD_BARS),
        "egp": None,
    }
    fx = storage.load_benchmark(conn, "USDEGP")
    if len(fx):
        fx["date"] = pd.to_datetime(fx["date"])
        rate = fx.set_index("date")["close"].reindex(close.index.union(fx["date"])).ffill().reindex(close.index)
        g24 = close * rate / TROY_OZ_G
        g24 = g24.dropna()
        if len(g24):
            g21 = g24 * 21 / 24
            out["egp"] = {
                "usdegp": _r(rate.dropna().iloc[-1], 4), "usdegp_date": str(fx["date"].iloc[-1].date()),
                "gram24": _r(g24.iloc[-1], 2), "gram21": _r(g21.iloc[-1], 2), "gram18": _r(g24.iloc[-1] * 0.75, 2),
                "chg21": {"20d": _chg(g21, 20), "250d": _chg(g21, 250)},
                "ranges21": forward_ranges(g21),
                "d": [str(x.date()) for x in g21.tail(GOLD_BARS).index],
                "gram21_hist": _series(g21.tail(GOLD_BARS), 2),
            }
    return out


def market_block(conn, p) -> dict | None:
    """Market regime (EGX30 vs its 200-day average), breadth, USD/EGP, and how stocks did
    historically in each regime (median 20-day forward move of all stocks, before costs)."""
    egx = panel.benchmark_series(conn, "EGX30", p.dates)
    if egx is None or egx.notna().sum() < 260:
        return None
    sma200 = egx.rolling(200).mean()
    last = egx.iloc[-1]
    above = bool(last > sma200.iloc[-1])
    rising = bool(sma200.iloc[-1] > sma200.iloc[-21])
    regime = "up" if above and rising else "down" if not above and not rising else "mixed"
    stock_sma200 = p.close.rolling(200, min_periods=150).mean()
    valid = stock_sma200.iloc[-1].notna()
    breadth = float((p.close.iloc[-1][valid] > stock_sma200.iloc[-1][valid]).mean() * 100) if valid.any() else None
    # history: in which regime did stocks do better over the next 20 days?
    fwd = (p.close.shift(-20) / p.close - 1).clip(-0.6, 0.6) * 100
    med = fwd.median(axis=1)
    up_days = (egx > sma200) & (sma200 > sma200.shift(20))
    down_days = (egx <= sma200) & (sma200 <= sma200.shift(20))
    hist = {}
    for k, m in (("up", up_days), ("down", down_days), ("mixed", ~up_days & ~down_days & sma200.notna())):
        x = med[m & med.notna()]
        hist[k] = {"days": int(len(x)), "median_20d": _r(x.mean(), 2) if len(x) else None,
                   "pos_share": _r((x > 0).mean() * 100, 1) if len(x) else None}
    out = {"egx30": _r(last, 2), "sma200": _r(sma200.iloc[-1], 2), "above_sma200": above,
           "dist_pct": _r((last / sma200.iloc[-1] - 1) * 100, 2), "sma200_rising": rising,
           "chg20": _chg(egx, 20), "chg60": _chg(egx, 60), "regime": regime,
           "breadth_above200_pct": _r(breadth, 1), "hist": hist}
    fx = panel.benchmark_series(conn, "USDEGP", p.dates)
    if fx is not None and fx.notna().any():
        out["usdegp"] = {"last": _r(fx.iloc[-1], 4), "chg20": _chg(fx, 20), "chg60": _chg(fx, 60),
                         "chg250": _chg(fx, 250)}
    return out


def rel_strength(conn, p, days: int = 60) -> dict:
    """Each stock's move over `days` minus EGX30's, and its percentile (0-100) among all stocks."""
    egx = panel.benchmark_series(conn, "EGX30", p.dates)
    if len(p.dates) <= days:
        return {}
    r = (p.close.iloc[-1] / p.close.iloc[-1 - days] - 1) * 100
    r = r[r.notna()]
    base = float((egx.iloc[-1] / egx.iloc[-1 - days] - 1) * 100) if egx is not None else 0.0
    rank = r.rank(pct=True) * 100
    return {sym: {"ret": _r(r[sym], 2), "vs_egx30": _r(r[sym] - base, 2), "pctile": int(round(rank[sym])),
                  "days": days} for sym in r.index}


def build(conn, out_dir: Path) -> dict:
    """Write all app files. Returns a short summary."""
    out_dir = Path(out_dir)
    (out_dir / "stocks").mkdir(parents=True, exist_ok=True)
    names = dict(conn.execute("SELECT symbol, COALESCE(name, '') FROM symbols").fetchall())
    scores = scoring.analyze_all(conn)
    hist = backtest.hist_win_rates()
    p = panel.build(conn)
    f5 = f5_status(p)
    market = market_block(conn, p)
    rs = rel_strength(conn, p)
    try:   # "what usually happened next" for the simple forecast screen; never break the other files
        from . import forecast
        fc = forecast.current(p, panel.benchmark_series(conn, "EGX30", p.dates))
    except Exception as e:   # noqa: BLE001
        print(f"forecast failed: {e}")
        fc = {}
    try:   # expected 70% range per stock (round 5 quantile models); never break the other files
        from . import rangecast
        rng = rangecast.current(p, conn)
    except Exception as e:   # noqa: BLE001
        print(f"range forecast failed: {e}")
        rng = {}
    cmp_doc, strat_rows = None, []
    try:   # several strategies side by side (research/compare.py); never break the other files
        from ..research import compare
        egx30 = panel.benchmark_series(conn, "EGX30", p.dates)
        cmp_doc = compare.app_file(p, egx30, names)
        for s in cmp_doc["strategies"]:
            st = s["stats"]
            strat_rows.append(({"id": s["id"], "name": s["name"], "verdict": s["verdict"], "rot": s["rotation"],
                                "win": st.get("win_rate_pct"), "avg": st.get("avg_ret_pct"),
                                "aw": st.get("avg_win_pct"), "al": st.get("avg_loss_pct"),
                                "days": st.get("median_days"), "n": st.get("trades"), "m20": s["m20"],
                                "base20": cmp_doc["m20_baseline"]}, s.pop("_by_symbol")))
    except Exception as e:   # noqa: BLE001
        print(f"strategies.json failed: {e}")
    srows = {r["symbol"]: r for r in scores.to_dict("records")} if "symbol" in scores else {}
    index, written = [], 0
    for sym in p.close.columns:
        c = p.close[sym]
        mask = c.notna()
        if mask.sum() < 30:
            continue
        full = pd.DataFrame({"date": p.dates[mask], "open": p.open[sym][mask].to_numpy(),
                             "high": p.high[sym][mask].to_numpy(), "low": p.low[sym][mask].to_numpy(),
                             "close": c[mask].to_numpy(), "volume": p.volume[sym][mask].to_numpy()})
        sr = srows.get(sym, {})
        scored = sr if sr.get("score") == sr.get("score") and sr.get("score") is not None else None
        excluded = sr.get("excluded") or ""
        signal = sr.get("signal") or ""
        f = f5.loc[sym] if sym in f5.index else None
        doc = stock_file(sym, names.get(sym, ""), scored, excluded, signal, full, f, hist)
        doc["rs"] = rs.get(sym)
        doc["fc"] = fc.get(sym)
        doc["rng"] = rng.get(sym)
        doc["strat"] = [{**info, "me": by.get(sym)} for info, by in strat_rows]
        (out_dir / "stocks" / f"{sym}.json").write_text(
            json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        written += 1
        index.append({"s": sym, "n": names.get(sym, ""), "d": doc["date"], "c": doc["close"],
                      "ch": doc["chg"]["1d"], "ch20": doc["chg"]["20d"],
                      "sc": doc["score"]["total"] if doc["score"] else None,
                      "rr": doc["levels"]["rr"] if doc["levels"] else None,
                      "rsi": doc["ind"]["rsi"], "tr": doc["ind"]["trend"], "sg": signal, "ex": excluded,
                      "f5": bool(doc["f5"]["signal"]) if doc["f5"] else False,
                      "tb": doc["f5"]["to_breakout_pct"] if doc["f5"] else None,
                      "lr": doc["f5"]["liq_rank"] if doc["f5"] else None,
                      "rs": rs[sym]["pctile"] if sym in rs else None})
    index.sort(key=lambda r: r["s"])
    pstats = patterns.forward_stats(p)
    pstats.update({"schema_version": SCHEMA_VERSION, "data_date": str(p.dates[-1].date()),
                   "names": {k: {"ar": v[0], "en": v[1], "bullish": v[2]} for k, v in patterns.PATTERNS.items()},
                   "note": "forward % move from the pattern day's close, liquid stocks (>= 1M EGP/day), "
                           "before costs; opens in this data are often just the previous close"})
    (out_dir / "patterns.json").write_text(
        json.dumps(pstats, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    gold = gold_file(conn)
    if gold:
        (out_dir / "gold.json").write_text(
            json.dumps(gold, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    if cmp_doc:
        (out_dir / "strategies.json").write_text(
            json.dumps(cmp_doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    meta_sizing = None
    try:   # round 7: money-market hurdle + market-volatility size hint for the stock page
        from ..research import engine as _engine
        mv = _engine.market_vol(p)
        cbe = sorted(config.CBE_DEPOSIT_RATE)[-1][1]
        vol = float(mv.iloc[-1])
        meta_sizing = {"mmf_rate_pct": round(max(cbe - config.CASH_SPREAD, 0), 2),
                       "mkt_vol_pct": round(vol * 100, 1), "vol_target_pct": round(VOL_TARGET * 100, 1),
                       "size_factor": round(float(np.clip(VOL_TARGET / vol, 0.25, 1.0)), 2) if vol > 0 else 1.0}
    except Exception as e:   # noqa: BLE001
        print(f"sizing block failed: {e}")
    meta = {"schema_version": SCHEMA_VERSION, "sizing": meta_sizing,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "data_date": str(p.dates[-1].date()), "count": len(index), "gold": bool(gold),
            "score_note": "phase 3 backtest: the score alone had no edge after costs",
            "market": market, "stocks": index}
    (out_dir / "index.json").write_text(
        json.dumps(meta, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {"stocks": written, "gold": bool(gold), "data_date": meta["data_date"], "out": str(out_dir)}
