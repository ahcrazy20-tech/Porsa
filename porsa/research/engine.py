"""Portfolio simulator used by every strategy.

Timing: a signal is known at the CLOSE of day t (after the report runs); the
order is placed for the OPEN of day t+1. Exit signals work the same way.

Realism rules (all make results worse, never better):
- Thndr + exchange fees on both sides, fixed fees included (backtest._side_cost).
- Slippage per side: 0.3% for liquid stocks (top 30 by value, or median value
  >= 5M EGP), 0.6% otherwise. Measured on the signal day.
- A stock locked at its limit (high == low) cannot be bought on a limit-up
  day or sold on a limit-down day. Exits wait for the next tradable day.
- No buy if the open gaps up more than `max_gap` (you would chase).
- Stops: a gap through the stop fills at the open. If one bar touches both
  stop and target, the stop counts.
- Position size is capped at 10% of the stock's median daily value.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .. import config
from ..backtest import _side_cost
from .panel import Panel

LIQUID_TOP_RANK = 30
MAX_SHARE_OF_VOLUME = 0.10
START_EQUITY = 100_000.0
MIN_ORDER_EGP = 2_000.0


@dataclass
class Rules:
    slots: int | None = 5            # None = take every signal with a fixed size (trade statistics)
    stop_atr: float | None = 2.0     # initial stop = entry open - k x ATR (signal day)
    trail_atr: float | None = None   # trailing stop = highest close since entry - k x ATR
    target_atr: float | None = None  # take profit at entry + k x ATR
    target_pct: float | None = None  # take profit at entry + k % (a resting limit sell)
    max_hold: int | None = 20        # exit at the next open after this many days
    sizing: str = "equal"            # equal | risk
    risk_pct: float = 1.0            # sizing=risk: % of equity lost if the stop is hit
    max_weight: float = 0.25         # sizing=risk: cap per position
    max_gap: float = 0.05            # skip the buy if the open is > 5% above the signal close
    slip_mult: float = 1.0           # stress test: multiply slippage
    idle: str = "cash"               # what uninvested money does: cash (0%) | mmf | egx30
    vol_target: float | None = None  # round 7: size x clip(vol_target / market vol, 0.25, 1) (annualised)
    fill: str = "open"               # open = legacy (data open, which is FAKE on EGX: it equals the
                                     # previous close on most days) | close = honest: every order fills
                                     # at the NEXT day's close and stops are checked on the close
                                     # | typical = like close, but fills at (high+low+close)/3

    def label(self) -> str:
        parts = [f"slots={self.slots}", f"stop={self.stop_atr}", f"trail={self.trail_atr}",
                 f"tgt={self.target_atr}", f"hold={self.max_hold}", f"size={self.sizing}"]
        if self.sizing == "risk":
            parts.append(f"risk={self.risk_pct}")
        if self.idle != "cash":
            parts.append(f"idle={self.idle}")
        if self.fill != "open":
            parts.append(f"fill={self.fill}")
        return " ".join(parts)


IDLE_SWITCH_COST = 0.005   # idle=egx30: cost of selling/buying the index fund per EGP moved


def cash_rate_daily(dates: pd.DatetimeIndex) -> np.ndarray:
    """Daily return of a money market fund: (CBE deposit rate - spread) / 365
    per calendar day elapsed."""
    ch = pd.Series({pd.Timestamp(d): r for d, r in config.CBE_DEPOSIT_RATE}).sort_index()
    rate = ch.reindex(ch.index.union(dates)).ffill().reindex(dates).bfill().to_numpy()
    gap = np.diff(dates.values).astype("timedelta64[D]").astype(float)
    out = np.zeros(len(dates))
    out[1:] = np.maximum(rate[1:] - config.CASH_SPREAD, 0) / 100 * gap / 365
    return out


@dataclass
class Signals:
    entry: pd.DataFrame                    # bool, signal at close of t
    priority: pd.DataFrame                 # higher = taken first when slots are short
    exit: pd.DataFrame | None = None       # bool, exit at next open if held
    stop_px: pd.DataFrame | None = None    # optional custom stop price (overrides stop_atr)
    target_px: pd.DataFrame | None = None  # optional custom target price


@dataclass
class Result:
    trades: pd.DataFrame
    equity: pd.Series | None               # account value at each close (slots mode)
    exposure: pd.Series | None = None      # share of equity invested
    info: dict = field(default_factory=dict)


def market_vol(p: Panel, window: int = 20) -> pd.Series:
    """Annualised volatility of the equal-weight top-50 index (round 7)."""
    from .panel import market_index
    m = market_index(p, 50)
    return m.pct_change().rolling(window, min_periods=window).std() * np.sqrt(250)


def simulate(p: Panel, sig: Signals, rules: Rules, idle_index: pd.Series | None = None) -> Result:
    """idle_index: price series of the index fund (needed when rules.idle == "egx30")."""
    O, H, L, C = (x.to_numpy(float) for x in (p.open, p.high, p.low, p.close))
    CF, V, A = p.close_ff.to_numpy(float), p.volume.to_numpy(float), p.atr.to_numpy(float)
    VM, LR = p.value_med.to_numpy(float), p.liq_rank.to_numpy(float)
    NOE = p.no_entry.to_numpy(bool)
    ENT = sig.entry.reindex(index=p.dates, columns=p.close.columns).fillna(False).to_numpy(bool)
    PRI = sig.priority.reindex(index=p.dates, columns=p.close.columns).to_numpy(float)
    EXT = None if sig.exit is None else sig.exit.reindex(
        index=p.dates, columns=p.close.columns).fillna(False).to_numpy(bool)
    SPX = None if sig.stop_px is None else sig.stop_px.reindex(
        index=p.dates, columns=p.close.columns).to_numpy(float)
    TPX = None if sig.target_px is None else sig.target_px.reindex(
        index=p.dates, columns=p.close.columns).to_numpy(float)
    dates, syms = p.dates, p.close.columns
    n, m = C.shape
    at_close = rules.fill in ("close", "typical")
    X = {"open": O, "close": C, "typical": (H + L + C) / 3}[rules.fill]  # execution price of orders decided yesterday
    unlimited = rules.slots is None

    if rules.idle == "mmf":
        idle_ret = cash_rate_daily(dates)
    elif rules.idle == "egx30":
        if idle_index is None:
            raise ValueError("idle='egx30' needs idle_index")
        idle_ret = idle_index.reindex(dates).ffill().bfill().pct_change().fillna(0.0).to_numpy()
    else:
        idle_ret = np.zeros(n)
    switch_cost = IDLE_SWITCH_COST if rules.idle == "egx30" else 0.0

    vol_scale = np.ones(n)
    if rules.vol_target:
        vol_scale = np.clip(rules.vol_target / market_vol(p).to_numpy(), 0.25, 1.0)
        vol_scale = np.where(np.isfinite(vol_scale), vol_scale, 1.0)

    cash = START_EQUITY
    pos: dict[int, dict] = {}
    trades: list[dict] = []
    equity = np.full(n, np.nan)
    invested = np.full(n, np.nan)
    equity[0] = cash

    def close_pos(j: int, i: int, px: float, reason: str):
        nonlocal cash
        ps = pos.pop(j)
        sell_px = px * (1 - ps["slip"])
        proceeds = ps["shares"] * sell_px
        cost = float(_side_cost(np.float64(proceeds)))
        cash += proceeds - cost
        cash -= switch_cost * proceeds          # money goes back into the index fund
        paid = ps["alloc"] + ps["buy_cost"]
        trades.append({
            "symbol": syms[j], "signal_date": dates[ps["sig_i"]], "entry_date": dates[ps["i"]],
            "exit_date": dates[i], "entry": ps["buy_px"], "exit": sell_px, "reason": reason,
            "days": i - ps["i"] + 1, "alloc": ps["alloc"],
            "ret_pct": (proceeds - cost - paid) / paid * 100, "pnl": proceeds - cost - paid,
        })

    for i in range(1, n):
        if not unlimited and cash > 0:
            cash *= 1 + idle_ret[i]             # idle money earns overnight
        o, h, l, c, v = O[i], H[i], L[i], C[i], V[i]
        x = X[i]
        pc = CF[i - 1]
        tradable = (v > 0) & ~np.isnan(x)
        lock_dn = tradable & (h == l) & (c < pc)
        lock_up = tradable & (h == l) & (c > pc)

        # 1) exits decided at yesterday's close -> sell at today's open
        for j in [j for j, ps in pos.items() if ps["pending"]]:
            if tradable[j] and not lock_dn[j]:
                close_pos(j, i, x[j], pos[j]["pending"])

        # 2) new entries at today's open
        eq_prev = equity[i - 1]
        cand = np.flatnonzero(ENT[i - 1])
        if cand.size:
            free = len(cand) if unlimited else rules.slots - len(pos)
            if free > 0:
                cand = cand[np.argsort(-np.nan_to_num(PRI[i - 1, cand], nan=-1e18), kind="stable")]
                for j in cand:
                    if free <= 0:
                        break
                    if j in pos or not tradable[j] or lock_up[j] or NOE[i - 1, j]:
                        continue
                    a = A[i - 1, j]
                    if np.isnan(a) or a <= 0 or np.isnan(C[i - 1, j]):
                        continue
                    if x[j] / C[i - 1, j] - 1 > rules.max_gap:
                        continue
                    stop = SPX[i - 1, j] if SPX is not None else (
                        x[j] - rules.stop_atr * a if rules.stop_atr else -np.inf)
                    if np.isnan(stop):
                        stop = -np.inf
                    target = TPX[i - 1, j] if TPX is not None else (
                        x[j] + rules.target_atr * a if rules.target_atr else np.inf)
                    if np.isnan(target):
                        target = np.inf
                    if rules.target_pct:
                        target = min(target, x[j] * (1 + rules.target_pct / 100))
                    if x[j] <= stop or x[j] >= target:
                        continue
                    slip = config.SLIPPAGE_LIQUID if (LR[i - 1, j] <= LIQUID_TOP_RANK or
                                                      VM[i - 1, j] >= config.SLIPPAGE_LIQUID_EGP) \
                        else config.SLIPPAGE_THIN
                    slip *= rules.slip_mult
                    buy_px = x[j] * (1 + slip)
                    if unlimited:
                        alloc = float(config.POSITION_EGP)
                    else:
                        if rules.sizing == "risk" and np.isfinite(stop):
                            dist = max((buy_px - stop) / buy_px, 0.005)
                            alloc = min(eq_prev * rules.risk_pct / 100 / dist, eq_prev * rules.max_weight)
                        else:
                            alloc = eq_prev / rules.slots
                        alloc *= vol_scale[i - 1]            # signal day's market volatility
                        alloc = min(alloc, MAX_SHARE_OF_VOLUME * np.nan_to_num(VM[i - 1, j]),
                                    (cash - 10) / (1 + config.COST_PCT_PER_SIDE + config.FRA_PCT))
                        if alloc < MIN_ORDER_EGP:
                            continue
                    buy_cost = float(_side_cost(np.float64(alloc)))
                    cash -= alloc + buy_cost + switch_cost * alloc
                    pos[j] = {"i": i, "sig_i": i - 1, "shares": alloc / buy_px, "buy_px": buy_px,
                              "alloc": alloc, "buy_cost": buy_cost, "slip": slip, "stop": stop,
                              "target": target, "hc": x[j], "pending": None}
                    free -= 1

        # 3) stops and targets during the day
        for j in list(pos):
            ps = pos[j]
            if not tradable[j] or lock_dn[j]:
                continue
            if at_close:
                # honest mode: a close at/below the stop -> sell at the next close
                # (the daily report runs after the close); a target is a resting limit order
                if ps["i"] == i or ps["pending"]:
                    continue
                if h[j] >= ps["target"]:
                    close_pos(j, i, ps["target"], "target")
                elif c[j] <= ps["stop"]:
                    ps["pending"] = "stop"
                continue
            gap_ok = i > ps["i"]
            if gap_ok and o[j] <= ps["stop"]:
                close_pos(j, i, o[j], "stop")
            elif l[j] <= ps["stop"]:
                close_pos(j, i, ps["stop"], "stop")
            elif gap_ok and o[j] >= ps["target"]:
                close_pos(j, i, o[j], "target")
            elif h[j] >= ps["target"]:
                close_pos(j, i, ps["target"], "target")

        # 4) end of day: trailing stop, time exit, exit signals
        for j, ps in pos.items():
            if not np.isnan(c[j]):
                ps["hc"] = max(ps["hc"], c[j])
            if rules.trail_atr and not np.isnan(A[i, j]):
                ps["stop"] = max(ps["stop"], ps["hc"] - rules.trail_atr * A[i, j])
            if rules.max_hold and i - ps["i"] + 1 >= rules.max_hold:
                ps["pending"] = ps["pending"] or "time"
            if EXT is not None and EXT[i, j]:
                ps["pending"] = ps["pending"] or "exit_signal"

        val = sum(ps["shares"] * CF[i, j] for j, ps in pos.items())
        equity[i] = cash + val
        invested[i] = val / equity[i] if equity[i] > 0 else 0.0

    for j in list(pos):                       # still open at the end
        close_pos(j, n - 1, CF[n - 1, j], "end")
    tr = pd.DataFrame(trades)
    if unlimited:
        return Result(tr, None, None)
    eq = pd.Series(equity, index=dates).ffill()
    return Result(tr, eq, pd.Series(invested, index=dates).fillna(0.0))
