"""Phase 4 daily job: today's F5 signals, one more day of the paper
portfolio, and the JSON file the phone app reads.

    python -m porsa.cli daily

Files written:
    data/paper/portfolio.json   the paper portfolio (state, committed to the repo)
    docs/data/latest.json       everything the dashboard needs (schema in PROJECT_STATUS.md)
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .. import config
from ..backtest import _side_cost
from ..research import engine, panel, report, runner, strategies
from . import paper

SCHEMA_VERSION = 1
QUOTE_BARS = 130          # bars of history per stock in latest.json (trailing stop needs ~120)
CLOSED_IN_JSON = 50       # last closed paper trades shown in latest.json


def final_setup() -> tuple[dict, engine.Rules]:
    """The strategy chosen in phase 3b (F5 + idle money in a money market fund)."""
    exp = runner.final_experiment()
    return dict(exp["params"]), engine.Rules(**exp["rules"])


FINAL_PARAMS, FINAL_RULES = final_setup()


def signals_for(p: panel.Panel) -> engine.Signals:
    always = pd.Series(True, index=p.dates)          # F5 has no market filter
    return strategies.breakout(p, always, **FINAL_PARAMS)


def compute_stats(p: panel.Panel, sig: engine.Signals, egx30: pd.Series | None) -> dict:
    """Backtest of the same rules on the whole history (refreshed every day).
    Honest fills (fill="close"): the data's open is fake on EGX, so orders
    fill at the next day's close. The paper portfolio itself is unchanged."""
    honest = {**FINAL_RULES.__dict__, "fill": "close"}
    allsig = engine.simulate(p, sig, engine.Rules(**{**honest, "slots": None}))
    port = engine.simulate(p, sig, engine.Rules(**honest))
    tr = allsig.trades
    r = tr["ret_pct"] if not tr.empty else pd.Series(dtype=float)
    eq = port.equity
    first = eq.index[eq.index >= eq.index[0] + pd.Timedelta(days=365)][0]   # skip the warm-up year
    eq = eq[eq.index >= first]
    out = {
        "period": f"{eq.index[0].date()} -> {eq.index[-1].date()}",
        "trades": int(len(tr)), "win_rate_pct": float((r > 0).mean() * 100) if len(r) else None,
        "avg_ret_pct": float(r.mean()) if len(r) else None,
        "median_ret_pct": float(r.median()) if len(r) else None,
        "avg_win_pct": float(r[r > 0].mean()) if (r > 0).any() else None,
        "avg_loss_pct": float(r[r <= 0].mean()) if (r <= 0).any() else None,
        "avg_days": float(tr["days"].mean()) if len(r) else None,
        "cagr_pct": report._cagr(eq), "max_dd_pct": report._max_dd(eq),
        "egx30_cagr_pct": None,
    }
    if egx30 is not None and egx30.notna().any():
        out["egx30_cagr_pct"] = report._cagr(egx30.reindex(eq.index).ffill().bfill())
    return {k: _r(v, 2) if isinstance(v, (float, np.floating)) else v for k, v in out.items()}


def _net_value(ps: dict) -> float:
    """What the position would bring if sold at the last close (after costs)."""
    gross = ps["shares"] * ps["last_close"] * (1 - ps["slip"])
    return gross - float(_side_cost(np.float64(gross)))


def _r(x, nd=4):
    v = paper._f(x)
    return None if v is None else round(v, nd)


def paper_block(state: dict, egx30, names: dict) -> dict:
    """The 'paper' part of latest.json for one paper portfolio."""
    positions = []
    for ps in state["positions"]:
        paid = ps["alloc"] + ps["buy_cost"]
        positions.append({
            "symbol": ps["symbol"], "name": names.get(ps["symbol"]), "signal_date": ps["signal_date"],
            "entry_date": ps["entry_date"], "entry": _r(ps["entry"]), "shares": _r(ps["shares"], 2),
            "cost_egp": _r(paid, 2), "stop": _r(ps["stop"]), "initial_stop": _r(ps["initial_stop"]),
            "highest_close": _r(ps["highest_close"]), "days_held": ps["days_held"],
            "last_close": _r(ps["last_close"]), "value_egp": _r(_net_value(ps), 2),
            "unrealized_pct": _r((_net_value(ps) - paid) / paid * 100, 2),
            "stop_distance_pct": _r((ps["stop"] / ps["last_close"] - 1) * 100, 2),
            "exit_pending": ps.get("exit_pending")})
    closed = [{k2: (_r(v, 4) if isinstance(v, float) else v) for k2, v in t.items()
               if k2 in ("symbol", "signal_date", "entry_date", "exit_date", "entry", "exit", "reason",
                         "days", "ret_pct", "pnl")} for t in state["closed"][-CLOSED_IN_JSON:]]
    eb = None
    if egx30 is not None:
        eb = egx30.reindex(pd.to_datetime([r["date"] for r in state["equity_curve"]])).ffill().bfill()
    curve = []
    for k2, r in enumerate(state["equity_curve"]):
        row = {"date": r["date"], "equity": _r(r["equity"], 2), "cash": _r(r["cash"], 2)}
        if eb is not None and pd.notna(eb.iloc[0]) and pd.notna(eb.iloc[k2]):
            row["egx30"] = _r(state["start_equity"] * eb.iloc[k2] / eb.iloc[0], 2)
        curve.append(row)
    ret = (state["equity"] / state["start_equity"] - 1) * 100
    ctr = pd.DataFrame(state["closed"])
    summary = {
        "return_pct": _r(ret, 2),
        "egx30_return_pct": _r((curve[-1]["egx30"] / state["start_equity"] - 1) * 100, 2)
        if curve and "egx30" in curve[-1] else None,
        "trades": int(len(ctr)),
        "win_rate_pct": _r((ctr["ret_pct"] > 0).mean() * 100, 1) if len(ctr) else None,
        "realized_pnl": _r(ctr["pnl"].sum(), 2) if len(ctr) else 0.0,
        "days": len(state["equity_curve"]) - 1,
    }
    return {"start_date": state["start_date"], "start_equity": state["start_equity"],
            "equity": _r(state["equity"], 2), "cash": _r(state["cash"], 2),
            "summary": summary, "positions": positions, "closed": closed, "equity_curve": curve}


def build_output(p, sig, state, events, notes, egx30, names, stats) -> dict:
    d = p.dates[-1]
    rules = FINAL_RULES
    # --- today's signals (= tomorrow's buy list of the paper portfolio)
    free = paper.free_slots_tomorrow(state, rules)
    held = {x["symbol"] for x in state["positions"]}
    signals, buys = [], []
    ret120 = (p.close_ff.iloc[-1] / p.close_ff.iloc[-121] - 1) if len(p.dates) > 120 else None
    k = 0
    for c in state["pending_buys"] if state["last_date"] == str(d.date()) else []:
        s = c["symbol"]
        row = {"symbol": s, "name": names.get(s), "signal_date": c["signal_date"],
               "close": _r(c["close"]), "atr": _r(c["atr"]),
               "max_entry": _r(c["close"] * (1 + rules.max_gap)),
               "est_stop": _r(c["close"] - rules.stop_atr * c["atr"]),
               "est_stop_pct": _r(-rules.stop_atr * c["atr"] / c["close"] * 100, 2),
               "ret120_pct": _r(ret120[s] * 100, 2) if ret120 is not None else None,
               "value_med_egp": _r(c["value_med"], 0), "slippage_pct": _r(c["slip"] * 100, 2),
               "rank": c["rank"], "already_held": s in held}
        signals.append(row)
        if s not in held:
            k += 1
            buys.append({"symbol": s, "rank": c["rank"], "max_entry": row["max_entry"],
                         "est_stop": row["est_stop"], "backup": k > free})
    sells = [{"symbol": x["symbol"], "reason": x["exit_pending"]}
             for x in state["positions"] if x.get("exit_pending")]

    paper_out = paper_block(state, egx30, names)

    # --- recent closes for the app (trailing stops of the user's own positions)
    last = p.liq_rank.iloc[-1]
    universe = set(last.index[last <= FINAL_PARAMS.get("top", 50)]) | held | {s["symbol"] for s in signals}
    tail = p.close_ff.iloc[-QUOTE_BARS:]
    dates = [str(x.date()) for x in tail.index]
    quotes = {}
    for s in sorted(universe):
        if s not in tail.columns:
            continue
        cl = [_r(x) for x in tail[s].to_numpy()]
        quotes[s] = {"name": names.get(s), "close": _r(p.close_ff[s].iloc[-1]), "atr": _r(p.atr[s].iloc[-1]),
                     "liq_rank": int(last[s]) if pd.notna(last[s]) else None, "dates": dates, "closes": cl}

    # money market rate used for idle cash today (CBE deposit rate - spread)
    rate_now = engine.cash_rate_daily(pd.DatetimeIndex([d - pd.Timedelta(days=1), d]))[1] * 365 * 100
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_date": str(d.date()),
        "strategy": {"id": runner.FINAL_ID,
                     "rules": {"breakout_days": FINAL_PARAMS["n"], "universe_top": FINAL_PARAMS.get("top", 50),
                               "min_value_egp": strategies.MIN_VALUE_EGP, "stop_atr": rules.stop_atr,
                               "trail_atr": rules.trail_atr, "max_hold_days": rules.max_hold,
                               "slots": rules.slots, "max_gap_pct": rules.max_gap * 100},
                     "stats": stats},
        "cash_rate_pct": _r(rate_now, 2),
        "costs": {"pct_per_side": _r(config.COST_PCT_PER_SIDE * 100, 4), "fixed_egp": config.COST_FIXED_EGP,
                  "fra_pct": _r(config.FRA_PCT * 100, 4), "fra_min_egp": config.FRA_MIN_EGP,
                  "slippage_liquid_pct": config.SLIPPAGE_LIQUID * 100,
                  "slippage_thin_pct": config.SLIPPAGE_THIN * 100},
        "signals": signals,
        "orders": {"buy": buys, "sell": sells, "free_slots": free},
        "today": {"bought": [b["symbol"] for e in events if e["date"] == str(d.date()) for b in e["bought"]],
                  "sold": [{"symbol": t["symbol"], "reason": t["reason"], "ret_pct": _r(t["ret_pct"], 2)}
                           for e in events if e["date"] == str(d.date()) for t in e["sold"]],
                  "skipped": [x for e in events if e["date"] == str(d.date()) for x in e["skipped"]],
                  "days_played": [e["date"] for e in events], "notes": notes},
        "quotes": quotes,
        "paper": paper_out,
    }


# ---------- second paper portfolio: G6 (honest next-close fills) ----------

def g6_setup() -> tuple[dict, engine.Rules]:
    from ..research import compare
    s = compare.BY_ID["G6"]
    return s, compare.rules_for(s)


def run_g6(p: panel.Panel, egx30, names: dict, start_equity: float | None = None) -> dict:
    """Play the G6 paper portfolio forward and return its block for latest.json.
    Orders are for the NEXT day's close: buy in the last part of the session if
    the price is at most 5% above the signal close; sell positions marked for
    exit (close below the stop, close below SMA100, or 250 days)."""
    from ..research import compare
    s, rules = g6_setup()
    sig = compare.signals(p, s)
    st = paper.load_state(config.PAPER_STATE_G6)
    if st is None:
        st = paper.new_state(p.dates[-1], start_equity or config.PAPER_START_EQUITY, "G6_mmf_close")
        st["pending_buys"] = paper.candidates(p, sig, len(p.dates) - 1)
        events, notes = [], ["paper portfolio started"]
    else:
        events, notes = paper.advance(st, p, sig, rules)
    paper.save_state(st, config.PAPER_STATE_G6)
    d = str(p.dates[-1].date())
    free = paper.free_slots_tomorrow(st, rules)
    held = {x["symbol"] for x in st["positions"]}
    buys, k = [], 0
    for c in st["pending_buys"] if st["last_date"] == d else []:
        if c["symbol"] in held:
            continue
        k += 1
        buys.append({"symbol": c["symbol"], "name": names.get(c["symbol"]), "rank": c["rank"],
                     "close": _r(c["close"]), "max_entry": _r(c["close"] * (1 + rules.max_gap)),
                     "est_stop": _r(c["close"] - rules.stop_atr * c["atr"]), "backup": k > free})
    sells = [{"symbol": x["symbol"], "reason": x["exit_pending"]} for x in st["positions"] if x.get("exit_pending")]
    stats, stats_err = None, None
    try:
        r = compare.evaluate(p, s, egx30)
        stats = {k2: (_r(v, 2) if isinstance(v, (float, np.floating)) else v) for k2, v in r.items()
                 if not k2.startswith("_") and k2 != "yearly"}
    except Exception as e:   # noqa: BLE001  stats are nice to have, never fatal
        stats_err = str(e)
    return {
        "id": "G6_mmf_close", "name": s["name_ar"], "how": s["how_ar"], "fill": "close",
        "rules": {"breakout_days": s["params"]["n"], "stop_atr": rules.stop_atr, "exit_sma": s["params"]["exit_ma"],
                  "max_hold_days": rules.max_hold, "slots": rules.slots, "max_gap_pct": rules.max_gap * 100},
        "stats": stats, "stats_error": stats_err,
        "orders": {"buy": buys, "sell": sells, "free_slots": free},
        "today": {"bought": [b["symbol"] for e in events if e["date"] == d for b in e["bought"]],
                  "sold": [{"symbol": t["symbol"], "reason": t["reason"], "ret_pct": _r(t["ret_pct"], 2)}
                           for e in events if e["date"] == d for t in e["sold"]],
                  "skipped": [x for e in events if e["date"] == d for x in e["skipped"]],
                  "days_played": [e["date"] for e in events], "notes": notes},
        "paper": paper_block(st, egx30, names),
    }


def run(conn, start_equity: float | None = None) -> dict:
    p = panel.build(conn)
    egx30 = panel.benchmark_series(conn, "EGX30", p.dates)
    sig = signals_for(p)
    names = dict(conn.execute("SELECT symbol, COALESCE(name, '') FROM symbols").fetchall())
    state = paper.load_state(config.PAPER_STATE)
    if state is None:   # first run: start the paper account today (signals become tomorrow's buys)
        state = paper.new_state(p.dates[-1], start_equity or config.PAPER_START_EQUITY, runner.FINAL_ID)
        state["pending_buys"] = paper.candidates(p, sig, len(p.dates) - 1)
        events, notes = [], ["paper portfolio started"]
    else:
        events, notes = paper.advance(state, p, sig, FINAL_RULES)
    paper.save_state(state, config.PAPER_STATE)
    stats = compute_stats(p, sig, egx30)
    out = build_output(p, sig, state, events, notes, egx30, names, stats)
    try:
        out["g6"] = run_g6(p, egx30, names, start_equity)
    except Exception as e:   # noqa: BLE001  the F5 report must still go out
        out["g6"] = None
        out["today"]["notes"].append(f"G6 paper portfolio failed: {e}")
    try:   # live record of the ~70% ranges + untested top 10 by score; never break the report
        from .. import scoring
        from . import forecast_log, rangecast
        flog = forecast_log.update(p, rangecast.current(p, conn), scoring.analyze_all(conn))
        out["forecast_log"] = {"data_date": flog["data_date"], "totals": flog["totals"]}
    except Exception as e:   # noqa: BLE001
        out["today"]["notes"].append(f"forecast log failed: {e}")
    config.LATEST_JSON.parent.mkdir(parents=True, exist_ok=True)
    config.LATEST_JSON.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False, indent=1) + "\n",
                                  encoding="utf-8")
    return out
