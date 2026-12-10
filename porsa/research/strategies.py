"""Signal families. Each function returns engine.Signals for the whole panel.

All signals use data up to the close of day t only (rolling windows and
shifts look backwards). The engine buys at the open of t+1.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .engine import Signals
from .panel import Panel

MIN_VALUE_EGP = 1_000_000     # absolute floor on median daily value


def liquid(p: Panel, top: int) -> pd.DataFrame:
    """Top `top` stocks by 60-day median traded value (ranked each day, so it
    adapts to the pound losing value), and at least 1M EGP a day."""
    return (p.liq_rank <= top) & (p.value_med >= MIN_VALUE_EGP)


def regime(mkt: pd.Series, ma: int | None) -> pd.Series:
    """True when the market index is above its `ma`-day average."""
    if not ma:
        return pd.Series(True, index=mkt.index)
    return (mkt > mkt.rolling(ma, min_periods=ma).mean())


def _apply_regime(entry, exit_, reg: pd.Series, regime_exit: bool):
    entry = entry.mul(reg.reindex(entry.index).fillna(False), axis=0).astype(bool)
    if regime_exit:
        off = pd.DataFrame(np.repeat((~reg.reindex(entry.index).fillna(False)).to_numpy()[:, None],
                                     entry.shape[1], 1), index=entry.index, columns=entry.columns)
        exit_ = off if exit_ is None else (exit_ | off)
    return entry, exit_


def _ret(p: Panel, n: int, skip: int = 0) -> pd.DataFrame:
    cf = p.close_ff
    return cf.shift(skip) / cf.shift(n) - 1


def _uptrend(p: Panel) -> pd.DataFrame:
    x = p.extra
    return (p.close > x["sma200"]) & (x["sma50"] > x["sma200"])


# ---------- 1. the phase 2 score ----------

def score(p: Panel, mkt, s_min=55, rr_min=1.5, top=50, levels=True, regime_ma=None,
          regime_exit=False) -> Signals:
    x = p.extra
    entry = (x["score"] >= s_min) & (x["rr"] >= rr_min) & liquid(p, top)
    entry, ex = _apply_regime(entry, None, regime(mkt, regime_ma), regime_exit)
    return Signals(entry=entry, priority=x["score"], exit=ex,
                   stop_px=x["stop"] if levels else None,
                   target_px=x["target"] if levels else None)


# ---------- 2. breakout to an N-day high ----------

def breakout(p: Panel, mkt, n=55, vol_min=1.5, top=50, trend=True, exit_ma=None,
             regime_ma=None, regime_exit=False) -> Signals:
    x = p.extra
    prior_high = p.high.shift(1).rolling(n, min_periods=n).max()
    entry = (p.close > prior_high) & liquid(p, top)
    if vol_min:
        entry &= x["vol_ratio"] >= vol_min
    if trend:
        entry &= _uptrend(p)
    ex = (p.close < x[f"sma{exit_ma}"]) if exit_ma else None
    entry, ex = _apply_regime(entry, ex, regime(mkt, regime_ma), regime_exit)
    return Signals(entry=entry, priority=_ret(p, 120), exit=ex)


# ---------- 3. near the 52-week high + strong relative strength ----------

def high52(p: Panel, mkt, near=0.0, mom_n=120, mom_q=0.8, top=50, exit_ma=None,
           regime_ma=None, regime_exit=False) -> Signals:
    x = p.extra
    hi250 = p.close_ff.rolling(250, min_periods=200).max()
    liq = liquid(p, top)
    mom = _ret(p, mom_n).where(liq)
    mom_rank = mom.rank(axis=1, pct=True)
    at_high = p.close >= hi250 * (1 - near)
    fresh = at_high & ~at_high.shift(1, fill_value=False)    # first day at the high
    entry = fresh & liq & (mom_rank >= mom_q)
    ex = (p.close < x[f"sma{exit_ma}"]) if exit_ma else None
    entry, ex = _apply_regime(entry, ex, regime(mkt, regime_ma), regime_exit)
    return Signals(entry=entry, priority=mom, exit=ex)


# ---------- 4. pullback in an uptrend (short-term mean reversion) ----------

def pullback(p: Panel, mkt, rsi2_max=10, exit_rsi2=70, top=50, regime_ma=None,
             regime_exit=False) -> Signals:
    x = p.extra
    entry = _uptrend(p) & (x["rsi2"] < rsi2_max) & liquid(p, top)
    ex = x["rsi2"] > exit_rsi2
    entry, ex = _apply_regime(entry, ex, regime(mkt, regime_ma), regime_exit)
    return Signals(entry=entry, priority=-x["rsi2"], exit=ex)


# ---------- 5. momentum rotation (hold the strongest stocks) ----------

def rotation(p: Panel, mkt, lookback=120, skip=5, hold_top=5, exit_rank=10, rebalance=20,
             top=50, vol_adj=False, regime_ma=None, regime_exit=False) -> Signals:
    """Every `rebalance` days rank the `top` most liquid stocks by their return
    over `lookback` days (skipping the last `skip` days, which tend to
    reverse). Buy the best `hold_top`; sell a holding when it falls below rank
    `exit_rank` (the gap between the two cuts trading)."""
    liq = liquid(p, top)
    mom = _ret(p, lookback, skip)
    if vol_adj:
        vol = p.close_ff.pct_change(fill_method=None).rolling(lookback, min_periods=lookback // 2).std()
        mom = mom / vol
    mom = mom.where(liq)
    rank = mom.rank(axis=1, ascending=False)
    rebal = pd.Series(np.arange(len(p.dates)) % rebalance == 0, index=p.dates)
    rb = pd.DataFrame(np.repeat(rebal.to_numpy()[:, None], rank.shape[1], 1),
                      index=rank.index, columns=rank.columns)
    entry = rb & (rank <= hold_top) & (mom > 0)
    ex = rb & ~(rank <= exit_rank)
    entry, ex = _apply_regime(entry, ex, regime(mkt, regime_ma), regime_exit)
    return Signals(entry=entry, priority=mom, exit=ex)


FAMILIES = {"score": score, "breakout": breakout, "high52": high52,
            "pullback": pullback, "rotation": rotation}
