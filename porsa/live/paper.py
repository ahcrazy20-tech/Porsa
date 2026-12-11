"""Forward paper trading of the final strategy, one trading day at a time.

The portfolio is a small JSON file (data/paper/portfolio.json) that is
committed to the repo. Every daily run reads it, plays the new trading days
with exactly the same rules as research.engine.simulate (a test checks that
both give the same trades), and writes it back. What was decided on a day is
never recomputed later: this is the honest forward record.

Day d, in this order (same as the engine):
  1. idle cash earns the money market rate since the last day
  2. sells decided at yesterday's close -> sell at today's open
  3. buys from yesterday's signals -> buy at today's open (priority order,
     only free slots, skip if the open gaps up more than 5%)
  4. stops during the day (a gap below the stop fills at the open)
  5. at the close: update highest close and trailing stop, time exit,
     value the account, and list today's signals as tomorrow's buy orders

rules.fill == "close" (honest mode, used by the G6 portfolio): steps 2 and 3
fill at today's CLOSE instead of the open, and step 4 only marks a position
whose close is at/below its stop, to be sold at the next close. Exit signals
(sig.exit, e.g. G6's close below SMA100) are marked at the close in step 5.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config
from ..backtest import _side_cost
from ..research import engine
from ..research.engine import LIQUID_TOP_RANK, MAX_SHARE_OF_VOLUME, MIN_ORDER_EGP, Rules, Signals
from ..research.panel import Panel

STATE_VERSION = 1


def _f(x) -> float | None:
    """float for JSON (NaN -> None)."""
    if x is None:
        return None
    x = float(x)
    return None if np.isnan(x) or np.isinf(x) else x


def new_state(start_date, start_equity: float, strategy: str) -> dict:
    return {
        "version": STATE_VERSION, "strategy": strategy,
        "start_date": str(pd.Timestamp(start_date).date()), "start_equity": float(start_equity),
        "last_date": str(pd.Timestamp(start_date).date()),
        "cash": float(start_equity), "equity": float(start_equity),
        "positions": [], "pending_buys": [], "closed": [],
        "equity_curve": [{"date": str(pd.Timestamp(start_date).date()), "equity": float(start_equity),
                          "cash": float(start_equity), "invested": 0.0}],
        "log": [],
    }


def load_state(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(state: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def candidates(p: Panel, sig: Signals, i: int) -> list[dict]:
    """Signals at the close of day i, in buy priority order (best first).
    Signals the engine would skip anyway (jump blackout, no ATR, no close)
    are left out here."""
    d = p.dates[i]
    ent = sig.entry.loc[d].reindex(p.close.columns).fillna(False)
    syms = list(ent.index[ent.to_numpy(bool)])
    out = []
    for s in syms:
        a, c = p.atr.at[d, s], p.close.at[d, s]
        if p.no_entry.at[d, s] or np.isnan(a) or a <= 0 or np.isnan(c):
            continue
        lr, vm = p.liq_rank.at[d, s], p.value_med.at[d, s]
        slip = config.SLIPPAGE_LIQUID if (lr <= LIQUID_TOP_RANK or vm >= config.SLIPPAGE_LIQUID_EGP) \
            else config.SLIPPAGE_THIN
        pri = sig.priority.at[d, s] if s in sig.priority.columns else np.nan
        out.append({"symbol": s, "signal_date": str(d.date()), "close": float(c), "atr": float(a),
                    "slip": slip, "value_med": _f(vm), "priority": _f(pri)})
    # same order as the engine: priority high -> low, NaN last, ties by column order
    order = {s: k for k, s in enumerate(p.close.columns)}
    out.sort(key=lambda r: (-(r["priority"] if r["priority"] is not None else -1e18), order[r["symbol"]]))
    for k, r in enumerate(out, 1):
        r["rank"] = k
    return out


def _rescale_for_revisions(state: dict, p: Panel) -> list[str]:
    """If the data provider re-adjusted a held stock's history (bonus shares,
    split) since the last run, the stored prices are in the old units. Rescale
    the position so its value is unchanged. Returns a note per change."""
    d = pd.Timestamp(state["last_date"])
    if d not in p.dates:
        return []
    notes = []
    for ps in state["positions"]:
        s = ps["symbol"]
        if s not in p.close_ff.columns:
            continue
        new = p.close_ff.at[d, s]
        old = ps.get("last_close")
        if not old or np.isnan(new) or abs(new / old - 1) <= config.ADJUSTMENT_TOLERANCE:
            continue
        f = new / old
        for k in ("entry", "stop", "initial_stop", "highest_close", "last_close", "entry_open"):
            if ps.get(k) is not None:
                ps[k] *= f
        ps["shares"] /= f
        notes.append(f"{s}: history re-adjusted x{f:.4f} (bonus shares / split), position rescaled")
    return notes


def step(state: dict, p: Panel, i: int, sig: Signals, rules: Rules) -> dict:
    """Play trading day i of the panel. Returns what happened that day."""
    d = p.dates[i]
    ds = str(d.date())
    ev = {"date": ds, "sold": [], "bought": [], "skipped": []}
    cols = p.close.columns

    def bar(s):
        if s not in cols:
            return np.nan, np.nan, np.nan, np.nan, 0.0
        return (p.open.at[d, s], p.high.at[d, s], p.low.at[d, s], p.close.at[d, s], p.volume.at[d, s])

    at_close = rules.fill in ("close", "typical")

    def status(s):
        o, h, l, c, v = bar(s)
        if at_close:        # execution price = close (or typical price)
            o = c if rules.fill == "close" else (h + l + c) / 3
        tradable = v > 0 and not np.isnan(o)
        pc = p.close_ff.iat[i - 1, cols.get_loc(s)] if s in cols and i > 0 else np.nan
        lock_dn = tradable and h == l and c < pc
        lock_up = tradable and h == l and c > pc
        return o, h, l, c, tradable, lock_dn, lock_up

    # 1) idle money earns since the last day
    if state["cash"] > 0:
        prev = pd.Timestamp(state["last_date"])
        if rules.idle == "mmf":
            state["cash"] *= 1 + engine.cash_rate_daily(pd.DatetimeIndex([prev, d]))[1]

    def close_pos(ps, px, reason):
        state["positions"].remove(ps)
        sell_px = px * (1 - ps["slip"])
        proceeds = ps["shares"] * sell_px
        cost = float(_side_cost(np.float64(proceeds)))
        state["cash"] += proceeds - cost
        paid = ps["alloc"] + ps["buy_cost"]
        tr = {"symbol": ps["symbol"], "signal_date": ps["signal_date"], "entry_date": ps["entry_date"],
              "exit_date": ds, "entry": ps["entry"], "exit": sell_px, "reason": reason,
              "days": ps["days_held"] + 1, "alloc": ps["alloc"], "shares": ps["shares"],
              "ret_pct": (proceeds - cost - paid) / paid * 100, "pnl": proceeds - cost - paid}
        state["closed"].append(tr)
        ev["sold"].append(tr)

    # 2) exits decided at yesterday's close
    for ps in [x for x in state["positions"] if x.get("exit_pending")]:
        o, h, l, c, tradable, lock_dn, _ = status(ps["symbol"])
        if tradable and not lock_dn:
            close_pos(ps, o, ps["exit_pending"])

    # 3) buys at the open
    eq_prev = state["equity"]
    free = rules.slots - len(state["positions"])
    held = {x["symbol"] for x in state["positions"]}
    for cand in state["pending_buys"]:
        if free <= 0:
            break
        s = cand["symbol"]
        o, h, l, c, tradable, lock_dn, lock_up = status(s)
        if s in held:
            continue
        if not tradable or lock_up:
            ev["skipped"].append({"symbol": s, "why": "not tradable / locked limit up"})
            continue
        if o / cand["close"] - 1 > rules.max_gap:
            ev["skipped"].append({"symbol": s, "why": f"opened {o / cand['close'] - 1:+.1%} (gap > "
                                                      f"{rules.max_gap:.0%})"})
            continue
        stop = o - rules.stop_atr * cand["atr"]
        if o <= stop:
            continue
        buy_px = o * (1 + cand["slip"])
        alloc = eq_prev / rules.slots
        alloc = min(alloc, MAX_SHARE_OF_VOLUME * (cand["value_med"] or 0.0),
                    (state["cash"] - 10) / (1 + config.COST_PCT_PER_SIDE + config.FRA_PCT))
        if alloc < MIN_ORDER_EGP:
            ev["skipped"].append({"symbol": s, "why": "not enough cash / liquidity"})
            continue
        buy_cost = float(_side_cost(np.float64(alloc)))
        state["cash"] -= alloc + buy_cost
        ps = {"symbol": s, "signal_date": cand["signal_date"], "entry_date": ds,
              "entry_open": float(o), "entry": buy_px, "shares": alloc / buy_px, "alloc": alloc,
              "buy_cost": buy_cost, "slip": cand["slip"], "initial_stop": stop, "stop": stop,
              "highest_close": float(o), "days_held": 0, "last_close": float(o), "exit_pending": None}
        state["positions"].append(ps)
        held.add(s)
        ev["bought"].append(dict(ps))
        free -= 1

    # 4) stops during the day
    for ps in list(state["positions"]):
        o, h, l, c, tradable, lock_dn, _ = status(ps["symbol"])
        if not tradable or lock_dn:
            continue
        if at_close:          # stop checked on the close, sold at the next close
            if ps["entry_date"] != ds and not ps.get("exit_pending") and c <= ps["stop"]:
                ps["exit_pending"] = "stop"
            continue
        gap_ok = ps["entry_date"] != ds
        if gap_ok and o <= ps["stop"]:
            close_pos(ps, o, "stop")
        elif l <= ps["stop"]:
            close_pos(ps, ps["stop"], "stop")

    # 5) end of day
    val = 0.0
    for ps in state["positions"]:
        s = ps["symbol"]
        c = p.close.at[d, s]
        if not np.isnan(c):
            ps["highest_close"] = max(ps["highest_close"], float(c))
        a = p.atr.at[d, s]
        if rules.trail_atr and not np.isnan(a):
            ps["stop"] = max(ps["stop"], ps["highest_close"] - rules.trail_atr * float(a))
        ps["days_held"] += 1
        if rules.max_hold and ps["days_held"] >= rules.max_hold:
            ps["exit_pending"] = ps["exit_pending"] or "time"
        if sig.exit is not None and s in sig.exit.columns and bool(sig.exit.at[d, s]):
            ps["exit_pending"] = ps["exit_pending"] or "exit_signal"
        cf = p.close_ff.at[d, s]
        if not np.isnan(cf):
            ps["last_close"] = float(cf)
        val += ps["shares"] * ps["last_close"]
    state["equity"] = state["cash"] + val
    state["last_date"] = ds
    state["equity_curve"].append({"date": ds, "equity": state["equity"], "cash": state["cash"],
                                  "invested": val / state["equity"] if state["equity"] > 0 else 0.0})
    state["pending_buys"] = candidates(p, sig, i)
    return ev


def advance(state: dict, p: Panel, sig: Signals, rules: Rules) -> tuple[list[dict], list[str]]:
    """Play every panel day after state['last_date']. Returns (events, notes)."""
    notes = _rescale_for_revisions(state, p)
    last = pd.Timestamp(state["last_date"])
    days = np.flatnonzero(p.dates > last)
    events = []
    for i in days:
        if i == 0:
            continue
        events.append(step(state, p, int(i), sig, rules))
    if events:
        state.setdefault("log", []).extend(
            {"date": e["date"], "bought": [b["symbol"] for b in e["bought"]],
             "sold": [s["symbol"] for s in e["sold"]], "skipped": e["skipped"]} for e in events)
        state["log"] = state["log"][-400:]
    return events, notes


def free_slots_tomorrow(state: dict, rules: Rules) -> int:
    """Slots free at the next open: empty slots + positions that will be sold first."""
    selling = sum(1 for x in state["positions"] if x.get("exit_pending"))
    return rules.slots - len(state["positions"]) + selling
