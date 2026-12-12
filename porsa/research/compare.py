"""Several strategies side by side, tested HONESTLY (2026-12-11).

Why this file exists: TradingView's EGX "open" equals the previous close on
most days, so every earlier backtest that "bought at the next open" really
bought at the signal-day close, which nobody can do. Here every strategy is
re-run with engine.Rules(fill="close"): orders fill at the NEXT day's close
(+ slippage + Thndr fees) and stops are checked on the close and sold at the
next close.

The list below was written BEFORE running anything in this round and is not
tuned afterwards. Every entry counts as one more try (multiple testing):
F5, C3 and G6 come from phase 3b (rounds 1-4: ~130 tries), the other three
are textbook families with textbook settings. Nothing here is fitted on
2022-2026, but that period was already looked at in phase 3b, so for F5, C3
and G6 it is NOT a clean test any more.

    python -m porsa.cli compare           -> reports/research/compare_*.csv
    (the app file docs/data/strategies.json is written by `appdata`)
"""
from __future__ import annotations

import dataclasses

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .. import config
from . import engine, panel, report, strategies

FILL = "close"
OUT_DIR = config.REPORTS_DIR / "research"


# ---------- two textbook families not tried in phase 3b ----------

def bollinger_squeeze(p: panel.Panel, mkt, n=20, k=2.0, squeeze_q=0.25, look=120, top=50) -> engine.Signals:
    """Volatility breakout: the 20-day Bollinger band was unusually narrow
    (bottom quarter of the last 120 days) in the last 5 days, and today the
    close breaks above the upper band, in an uptrend."""
    c = p.close_ff
    mid = c.rolling(n, min_periods=n).mean()
    sd = c.rolling(n, min_periods=n).std()
    upper = mid + k * sd
    width = (2 * k * sd / mid)
    pct = width.rolling(look, min_periods=look // 2).rank(pct=True)
    squeezed = (pct <= squeeze_q).rolling(5, min_periods=1).max().astype(bool)
    x = p.extra
    entry = (p.close > upper) & squeezed & strategies.liquid(p, top) & \
        (p.close > x["sma200"]) & (x["sma50"] > x["sma200"])
    return engine.Signals(entry=entry.fillna(False), priority=strategies._ret(p, 120))


def momentum_rotation(p: panel.Panel, mkt) -> engine.Signals:
    """Textbook 6-month momentum: every month hold the 5 strongest of the 50
    most liquid stocks (6-month return, last week skipped); sell when a stock
    drops out of the top 10."""
    return strategies.rotation(p, mkt, lookback=120, skip=5, hold_top=5, exit_rank=10,
                               rebalance=20, top=50)


def _bo(p, mkt, **kw):
    return strategies.breakout(p, mkt, **kw)


def _h52(p, mkt, **kw):
    return strategies.high52(p, mkt, **kw)


# id -> builder, params, rules, and the plain explanation shown in the app.
STRATEGIES: list[dict] = [
    {"id": "F5", "build": _bo, "params": {"n": 55, "vol_min": 0},
     "rules": {"slots": 5, "stop_atr": 2.0, "trail_atr": 4.0, "max_hold": 120},
     "name_ar": "F5 - كسر قمة 55 يوم",
     "family": "breakout", "origin": "phase3b",
     "how_ar": "السهم يقفل أعلى من أعلى سعر في آخر 55 يوم وهو في اتجاه صاعد (فوق متوسط 200، ومتوسط 50 فوق 200). "
               "وقف أول تحت الشراء بـ 2 ATR، وبعدين وقف متحرك = أعلى إقفال ناقص 4 ATR. أقصى مسك 120 يوم. 5 أسهم بالتساوي.",
     "idea_ar": "بتركب الأسهم اللي بدأت تطلع بقوة. بتخسر كتير صغير وتكسب قليل كبير."},
    {"id": "C3", "build": _h52, "params": {"near": 0.0},
     "rules": {"slots": 5, "stop_atr": 2.0, "trail_atr": 4.0, "max_hold": 120},
     "name_ar": "C3 - قمة 52 أسبوع + قوة",
     "family": "high52", "origin": "phase3b",
     "how_ar": "أول يوم السهم يقفل عند أعلى سعر في سنة، وبشرط يكون من أقوى 20% في الصعود آخر 6 شهور. "
               "نفس الوقف بتاع F5 (2 ATR ثم متحرك 4 ATR)، أقصى 120 يوم.",
     "idea_ar": "الأسهم اللي عند قمة السنة غالبًا عندها خبر أو طلب قوي ومكمّلة."},
    {"id": "G6", "build": _bo, "params": {"n": 55, "vol_min": 0, "exit_ma": 100},
     "rules": {"slots": 5, "stop_atr": 2.0, "trail_atr": None, "max_hold": 250},
     "name_ar": "G6 - كسر قمة + خروج تحت متوسط 100",
     "family": "breakout", "origin": "phase3b",
     "how_ar": "نفس دخول F5، بس الخروج لما السهم يقفل تحت متوسط 100 يوم (أو الوقف الأول 2 ATR). بيمسك لحد سنة.",
     "idea_ar": "بيسيب الصفقة الكسبانة تجري أطول، بس بيرجّع جزء أكبر من الربح قبل ما يخرج."},
    {"id": "MOM", "build": momentum_rotation, "params": {},
     "rules": {"slots": 5, "stop_atr": None, "trail_atr": None, "max_hold": None},
     "name_ar": "مومنتم شهري - أقوى 5 أسهم",
     "family": "rotation", "origin": "textbook",
     "how_ar": "كل 20 يوم تداول (حوالي شهر) بنرتب أعلى 50 سهم سيولة حسب صعودهم آخر 6 شهور، ونمسك أقوى 5. "
               "السهم يتباع لما يطلع بره أقوى 10.",
     "idea_ar": "اللي طالع بيكمّل طالع لفترة. مفيش وقف خسارة، فالنزول ممكن يبقى كبير."},
    {"id": "BBS", "build": bollinger_squeeze, "params": {},
     "rules": {"slots": 5, "stop_atr": 2.0, "trail_atr": 3.0, "max_hold": 60},
     "name_ar": "انفجار بعد هدوء (بولينجر)",
     "family": "volatility", "origin": "textbook",
     "how_ar": "السهم كان هادي جدًا (حزام بولينجر ضيق) وبعدين يقفل فوق الحزام العلوي وهو في اتجاه صاعد. "
               "وقف 2 ATR، متحرك 3 ATR، أقصى 60 يوم.",
     "idea_ar": "بعد فترة هدوء السهم بيتحرك حركة كبيرة، وبندخل أول ما يتحرك لفوق."},
]
BY_ID = {s["id"]: s for s in STRATEGIES}


def rules_for(s: dict, slots_override=..., fill: str = FILL) -> engine.Rules:
    r = {**s["rules"], "idle": "mmf", "fill": fill}
    if slots_override is not ...:
        r["slots"] = slots_override
    return engine.Rules(**r)


def signals(p: panel.Panel, s: dict, mkt: pd.Series | None = None) -> engine.Signals:
    mkt = mkt if mkt is not None else pd.Series(True, index=p.dates)
    return s["build"](p, mkt, **s["params"])


def _period(eq: pd.Series, start=None, end=None) -> pd.Series:
    e = eq
    if start is not None:
        e = e[e.index >= pd.Timestamp(start)]
    if end is not None:
        e = e[e.index < pd.Timestamp(end)]
    return e


def evaluate(p: panel.Panel, s: dict, egx30: pd.Series | None, fill: str = FILL) -> dict:
    """Whole-history numbers of one strategy (first year = indicator warm-up)."""
    sig = signals(p, s)
    port = engine.simulate(p, sig, rules_for(s, fill=fill))
    allsig = engine.simulate(p, sig, rules_for(s, slots_override=None, fill=fill))
    eq = port.equity
    first = eq.index[eq.index >= eq.index[0] + pd.Timedelta(days=365)][0]
    eq = eq[eq.index >= first]
    tr = allsig.trades
    r = tr["ret_pct"] if not tr.empty else pd.Series(dtype=float)
    out = {"id": s["id"], "fill": fill, "period": f"{eq.index[0].date()} -> {eq.index[-1].date()}",
           "trades": int(len(tr)),
           "win_rate_pct": float((r > 0).mean() * 100) if len(r) else None,
           "avg_ret_pct": float(r.mean()) if len(r) else None,
           "median_ret_pct": float(r.median()) if len(r) else None,
           "avg_days": float(tr["days"].mean()) if len(r) else None,
           "avg_win_pct": float(r[r > 0].mean()) if (r > 0).any() else None,
           "avg_loss_pct": float(r[r <= 0].mean()) if (r <= 0).any() else None,
           "median_days": float(tr["days"].median()) if len(r) else None,
           "cagr_pct": report._cagr(eq), "max_dd_pct": report._max_dd(eq),
           "exposure_pct": float(port.exposure.reindex(eq.index).mean() * 100)}
    sub = {"dev": (None, config.OOS_START), "recent": (config.OOS_START, None)}
    for k, (a, b) in sub.items():
        e = _period(eq, a, b)
        out[f"cagr_{k}_pct"] = report._cagr(e)
        out[f"dd_{k}_pct"] = report._max_dd(e)
        if egx30 is not None:
            out[f"egx30_cagr_{k}_pct"] = report._cagr(egx30.reindex(e.index).ffill().bfill())
    if egx30 is not None:
        b = egx30.reindex(eq.index).ffill().bfill()
        out["egx30_cagr_pct"] = report._cagr(b)
        out["egx30_dd_pct"] = report._max_dd(b)
        y = report.yearly_returns(eq, {"EGX30": b})
        out["years_beat_egx30"] = f"{int((y['strategy'] > y['EGX30']).sum())}/{len(y)}"
        out["yearly"] = [{"year": int(i), "strategy": float(row["strategy"]), "egx30": float(row["EGX30"])}
                         for i, row in y.iterrows()]
    ew = panel.market_index(p, 50, 63).reindex(eq.index)
    out["ew50_cagr_pct"] = report._cagr(ew)
    mmf = pd.Series(np.cumprod(1 + engine.cash_rate_daily(eq.index)), index=eq.index)
    out["mmf_cagr_pct"] = report._cagr(mmf)
    out["_equity"] = eq
    out["_trades"] = port.trades
    out["_all_trades"] = tr
    return out


def today_picks(p: panel.Panel, s: dict, max_n: int = 10) -> list[dict]:
    """Stocks that gave this strategy's buy signal at the last close, best first.
    For rotation: the current top-5 list (what it would hold now)."""
    sig = signals(p, s)
    i = len(p.dates) - 1
    if s["family"] == "rotation":
        mom = strategies._ret(p, 120, 5).where(strategies.liquid(p, 50)).iloc[i]
        mom = mom[mom > 0].sort_values(ascending=False).head(5)
        hits = list(mom.index)
        prio = mom
    else:
        row = sig.entry.iloc[i]
        hits = list(row.index[row.fillna(False).to_numpy(bool)])
        prio = sig.priority.iloc[i]
        hits.sort(key=lambda x: -np.nan_to_num(prio.get(x, np.nan), nan=-1e18))
    rules = rules_for(s)
    out = []
    for rank, sym in enumerate(hits[:max_n], 1):
        c, a = float(p.close_ff[sym].iloc[i]), float(p.atr[sym].iloc[i])
        stop = c - rules.stop_atr * a if rules.stop_atr else None
        r120 = strategies._ret(p, 120)[sym].iloc[i]
        out.append({"symbol": sym, "rank": rank, "close": round(c, 4), "atr": round(a, 4),
                    "est_stop": round(stop, 4) if stop else None,
                    "est_stop_pct": round((stop / c - 1) * 100, 2) if stop else None,
                    "ret120_pct": round(float(r120) * 100, 2) if pd.notna(r120) else None})
    return out


def per_symbol(p: panel.Panel, s: dict, picks: list[dict], all_trades: pd.DataFrame) -> dict:
    """For every stock: [signal today 0/1, % the price must still rise to trigger (breakout-type, else None),
    past trades of this strategy on this stock, their win %, their average %]."""
    i = len(p.dates) - 1
    c = p.close_ff.iloc[i]
    gap = None
    if s["family"] in ("breakout", "high52"):
        nn = s["params"].get("n", 55)
        if s["build"] is _h52:
            prior = p.close_ff.rolling(250, min_periods=200).max().shift(1).iloc[i]
        else:
            prior = p.high.shift(1).rolling(nn, min_periods=nn).max().iloc[i]
        gap = (prior / c - 1) * 100
    hits = {x["symbol"] for x in picks}
    by = all_trades.groupby("symbol")["ret_pct"] if not all_trades.empty else None
    out = {}
    for sym in p.close.columns:
        g = _clean(gap.get(sym)) if gap is not None else None
        row = [1 if sym in hits else 0, round(max(g, 0.0), 2) if g is not None else None, 0, None, None]
        if by is not None and sym in by.groups:
            t = by.get_group(sym)
            row[2:] = [int(len(t)), round(float((t > 0).mean() * 100), 1), round(float(t.mean()), 2)]
        out[sym] = row
    return out


MONTH = 20   # trading days: AHMED's holding period (about one month)


def _trade_stats(tr: pd.DataFrame, start) -> dict:
    t = tr[pd.to_datetime(tr["entry_date"]) >= start] if not tr.empty else tr
    r = t["ret_pct"] if not t.empty else pd.Series(dtype=float)
    oos = pd.Timestamp(config.OOS_START)
    ed = pd.to_datetime(t["entry_date"]) if not t.empty else pd.Series(dtype="datetime64[ns]")
    f = lambda x: _clean(float(x)) if len(r) and pd.notna(x) else None
    return {"n": int(len(r)), "win": f((r > 0).mean() * 100), "avg": f(r.mean()),
            "aw": f(r[r > 0].mean()), "al": f(r[r <= 0].mean()), "days": f(t["days"].median()) if len(r) else None,
            "avg_dev": f(r[ed < oos].mean()), "avg_recent": f(r[ed >= oos].mean())}


def monthly_baseline(p: panel.Panel) -> dict:
    """Any top-50 liquid stock, bought every 20th day, same stop as F5, sold after 20 days."""
    liq = strategies.liquid(p, 50)
    every = np.repeat((np.arange(len(p.dates)) % MONTH == 0)[:, None], p.close.shape[1], axis=1)
    sig = engine.Signals(entry=liq & every, priority=pd.DataFrame(0.0, index=p.dates, columns=p.close.columns))
    r = dataclasses.replace(rules_for(BY_ID["F5"], slots_override=None), max_hold=MONTH)
    return _trade_stats(engine.simulate(p, sig, r).trades, p.dates[0] + pd.Timedelta(days=365))


def monthly(p: panel.Panel, s: dict, base: dict) -> tuple[dict, pd.DataFrame]:
    """Every signal of the strategy, same stops, but sold after at most 20 trading days.
    Verdict rule fixed before looking (no tuning): 'edge' if the average trade after costs beats the
    baseline by >= 1 point in BOTH 2016-2021 and 2022+, 'weak' if it beats it in both, else 'none'."""
    sig = signals(p, s)
    r = dataclasses.replace(rules_for(s, slots_override=None), max_hold=MONTH)
    tr = engine.simulate(p, sig, r).trades
    st = _trade_stats(tr, p.dates[0] + pd.Timedelta(days=365))
    d = [(st[k] or -99) - (base[k] or 0) for k in ("avg_dev", "avg_recent")]
    st["verdict"] = "edge" if min(d) >= 1 else "weak" if min(d) > 0 else "none"
    # AHMED's short style: sell at +10% (limit order) or after 5 trading days, whichever first
    rs = dataclasses.replace(rules_for(s, slots_override=None), max_hold=5, target_pct=10.0, trail_atr=None)
    ts = engine.simulate(p, sig, rs).trades
    ts = ts[pd.to_datetime(ts["entry_date"]) >= p.dates[0] + pd.Timedelta(days=365)] if not ts.empty else ts
    st["short"] = {"n": int(len(ts)), "avg": _clean(float(ts["ret_pct"].mean())) if len(ts) else None,
                   "win": _clean(float((ts["ret_pct"] > 0).mean() * 100)) if len(ts) else None,
                   "hit10": _clean(float((ts["reason"] == "target").mean() * 100)) if len(ts) else None}
    return st, tr


def near_misses(p: panel.Panel, s: dict, n: int = 5) -> list[dict]:
    """Breakout-type strategies: liquid uptrend stocks closest to their trigger
    level (so the user sees what is 'almost there' on days with no signal)."""
    if s["family"] not in ("breakout",):
        return []
    i = len(p.dates) - 1
    nn = s["params"].get("n", 55)
    prior = p.high.shift(1).rolling(nn, min_periods=nn).max().iloc[i]
    x = p.extra
    up = ((p.close_ff > x["sma200"]) & (x["sma50"] > x["sma200"])).iloc[i]
    liq = strategies.liquid(p, s["params"].get("top", 50)).iloc[i]
    c = p.close_ff.iloc[i]
    dist = (prior / c - 1) * 100
    ok = up & liq & (dist > 0)
    d = dist[ok].sort_values().head(n)
    return [{"symbol": k, "close": round(float(c[k]), 4), "trigger": round(float(prior[k]), 4),
             "gap_pct": round(float(v), 2)} for k, v in d.items()]


def run(conn, write_csv: bool = True) -> list[dict]:
    p = panel.build(conn)
    egx30 = panel.benchmark_series(conn, "EGX30", p.dates)
    rows = []
    for s in STRATEGIES:
        for fill in ("close", "open"):
            r = evaluate(p, s, egx30, fill)
            rows.append(r)
            print(f"{s['id']:>4} fill={fill:<5} trades {r['trades']:>5} avg {r['avg_ret_pct']:+6.2f}% "
                  f"win {r['win_rate_pct']:4.1f}% | CAGR {r['cagr_pct']:+6.1f}% DD {r['max_dd_pct']:6.1f}% "
                  f"(dev {r['cagr_dev_pct']:+6.1f} / recent {r['cagr_recent_pct']:+6.1f}) "
                  f"EGX30 {r.get('egx30_cagr_pct', np.nan):+6.1f} (dev {r.get('egx30_cagr_dev_pct', np.nan):+5.1f}"
                  f" / recent {r.get('egx30_cagr_recent_pct', np.nan):+5.1f}) beat {r.get('years_beat_egx30')}",
                  flush=True)
    if write_csv:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        flat = pd.DataFrame([{k: v for k, v in r.items() if not k.startswith("_") and k != "yearly"}
                             for r in rows])
        flat["run_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
        flat.round(3).to_csv(OUT_DIR / "compare_summary.csv", index=False)
        yr = [{"id": r["id"], "fill": r["fill"], **y} for r in rows for y in r.get("yearly", [])]
        pd.DataFrame(yr).round(2).to_csv(OUT_DIR / "compare_yearly.csv", index=False)
    return rows


# ---------- file for the phone app ----------

def verdict(r: dict) -> tuple[str, str]:
    """Plain label, fixed rule (written before looking at the results):
    strong = beats EGX30 over the whole history AND since 2022;
    mixed = beats EGX30 over the whole history only; weak = otherwise."""
    whole = (r.get("cagr_pct") or -1e9) > (r.get("egx30_cagr_pct") or 1e9)
    recent = (r.get("cagr_recent_pct") or -1e9) > (r.get("egx30_cagr_recent_pct") or 1e9)
    if whole and recent:
        return "strong", "الأقوى في الاختبار"
    if whole:
        return "mixed", "كسبت المؤشر زمان، وخسرت قدامه آخر 5 سنين"
    return "weak", "أضعف من إنك تشتري المؤشر وتسيبه"


def _clean(v):
    if isinstance(v, (float, np.floating)):
        return None if not np.isfinite(v) else round(float(v), 2)
    return v


def app_file(p: panel.Panel, egx30: pd.Series | None, names: dict) -> dict:
    out = []
    base = monthly_baseline(p)
    for s in STRATEGIES:
        r = evaluate(p, s, egx30, FILL)
        trades = r["_trades"]
        v, v_ar = verdict(r)
        picks = today_picks(p, s, max_n=1000)
        m20, m20_trades = monthly(p, s, base)
        by_sym = per_symbol(p, s, picks, m20_trades)
        picks = picks[:10]
        for x in picks:
            x["name"] = names.get(x["symbol"])
        recent = []
        if not trades.empty:
            t = trades.sort_values("exit_date").tail(8)
            recent = [{"symbol": a.symbol, "entry_date": str(pd.Timestamp(a.entry_date).date()),
                       "exit_date": str(pd.Timestamp(a.exit_date).date()), "ret_pct": round(float(a.ret_pct), 2),
                       "reason": a.reason} for a in t.itertuples()]
        held = []
        if not trades.empty:
            for a in trades[trades["reason"] == "end"].itertuples():
                held.append({"symbol": a.symbol, "name": names.get(a.symbol),
                             "entry_date": str(pd.Timestamp(a.entry_date).date()),
                             "entry": round(float(a.entry), 4), "ret_pct": round(float(a.ret_pct), 2)})
        stats = {k: _clean(val) for k, val in r.items() if not k.startswith("_") and k != "yearly"}
        rules = rules_for(s)
        out.append({
            "id": s["id"], "name": s["name_ar"], "family": s["family"], "origin": s["origin"],
            "how": s["how_ar"], "idea": s["idea_ar"], "verdict": v, "verdict_ar": v_ar,
            "rules": {"slots": rules.slots, "stop_atr": rules.stop_atr, "trail_atr": rules.trail_atr,
                      "max_hold": rules.max_hold},
            "stats": stats,
            "yearly": [{k: _clean(val) for k, val in y.items()} for y in r.get("yearly", [])],
            "picks": picks, "near": near_misses(p, s), "recent_trades": recent, "holding": held,
            "rotation": s["family"] == "rotation",
            "m20": m20,
            "_by_symbol": by_sym,
        })
    order = {"strong": 0, "mixed": 1, "weak": 2}
    out.sort(key=lambda x: (order[x["verdict"]], -(x["stats"].get("cagr_pct") or -1e9)))
    return {
        "schema_version": 1, "data_date": str(p.dates[-1].date()),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fill": FILL, "tries_total": 130 + len(STRATEGIES),
        "note": "every order fills at the next day's close (+slippage + Thndr fees); stops checked on the close; "
                "idle money in a money market fund; first year of data = indicator warm-up",
        "strategies": out,
        "m20_baseline": base,
    }
