"""The experiment list. Written BEFORE looking at the results of each round
and never deleted: every variant that was ever run stays here, so the number
of tries is honest (more tries = more chance that a good result is luck).

Each experiment: id, family (strategies.FAMILIES), params, rules (engine.Rules).
`regime` in params: None, or the moving-average length on EGX30.
"""
from __future__ import annotations

from itertools import product

EXIT_SETS = {
    # name: rules shared by many families
    "orig20": dict(stop_atr=None, max_hold=20),                   # score levels, 20 days (phase 3)
    "s2t3h60": dict(stop_atr=2.0, trail_atr=3.0, max_hold=60),     # wide trailing stop
    "s2t4h120": dict(stop_atr=2.0, trail_atr=4.0, max_hold=120),   # wider + longer
    "s3h10": dict(stop_atr=3.0, max_hold=10),                      # short swing (pullback)
    "rot": dict(stop_atr=None, max_hold=None),                     # rotation: exit by rank only
    "rot_s3": dict(stop_atr=3.0, trail_atr=4.0, max_hold=None),    # rotation + safety stop
}


def _exp(eid, family, params, exits, slots=5, **rules):
    return {"id": eid, "family": family, "params": params,
            "rules": {**EXIT_SETS[exits], "slots": slots, **rules}, "exits": exits}


def round1() -> list[dict]:
    """Round 1: broad scan of every family with a few sensible settings."""
    E = []
    # A. phase 2 score: reproduce phase 3, then bigger moves / filters
    E.append(_exp("A0", "score", dict(top=200), "orig20"))
    E.append(_exp("A1", "score", dict(top=50), "orig20"))
    E.append(_exp("A2", "score", dict(top=50, s_min=70), "orig20"))
    E.append(_exp("A3", "score", dict(top=50, levels=False), "s2t3h60"))
    E.append(_exp("A4", "score", dict(top=50, levels=False, regime_ma=200), "s2t3h60"))
    E.append(_exp("A5", "score", dict(top=50, levels=False, s_min=70, regime_ma=200), "s2t4h120"))
    # B. breakout to an N-day high
    k = 0
    for n, vol, ex, reg in product((20, 55, 120), (0, 1.5), ("s2t3h60", "s2t4h120"), (None, 200)):
        k += 1
        E.append(_exp(f"B{k}", "breakout", dict(n=n, vol_min=vol, regime_ma=reg), ex))
    # C. 52-week high + relative strength
    k = 0
    for near, ex, reg in product((0.0, 0.05), ("s2t3h60", "s2t4h120"), (None, 200)):
        k += 1
        E.append(_exp(f"C{k}", "high52", dict(near=near, regime_ma=reg), ex))
    # D. pullback in an uptrend
    k = 0
    for r2, reg in product((5, 10), (None, 200)):
        k += 1
        E.append(_exp(f"D{k}", "pullback", dict(rsi2_max=r2, regime_ma=reg), "s3h10"))
    # E. momentum rotation
    k = 0
    for lb, hold, vadj, reg in product((60, 120, 250), (5, 10), (False, True), (None, 200)):
        k += 1
        E.append(_exp(f"E{k}", "rotation",
                      dict(lookback=lb, hold_top=hold, exit_rank=2 * hold, vol_adj=vadj,
                           regime_ma=reg, regime_exit=bool(reg)), "rot", slots=hold))
    return E


def round2() -> list[dict]:
    """Round 2 (written after round 1): round 1 showed that only trend
    following works (breakout, 52-week high). Pullbacks lose badly, the score
    loses with its own tight targets, rotation has huge drawdowns, and the
    EGX30 trend filter HURTS (EGX30 fell in 2019-2021 while mid caps rallied).
    Now: is the breakout edge a plateau (many nearby settings work) or one
    lucky setting? Plus universe size, a market filter built from our own
    stocks, an MA exit instead of a trailing stop, position count and sizing.

    Pre-declared rule to pick finalists (development period only):
      all-signal avg trade > +1.5%, still > 0 without the 10 best trades,
      CAGR above both EGX30 and EW buy-and-hold, beats EW in >= 4 of 6 full
      years, max drawdown better than -45%, and its neighbours pass too.
      At most 3 finalists."""
    E = []
    k = 0
    for n, tr in product((40, 55, 80, 120, 250), (3.0, 4.0, 5.0)):      # neighbourhood grid
        k += 1
        E.append(_exp(f"F{k}", "breakout", dict(n=n, vol_min=0), "s2t4h120", trail_atr=tr))
    E.append(_exp("G1", "breakout", dict(n=55, vol_min=0, top=30), "s2t4h120"))
    E.append(_exp("G2", "breakout", dict(n=55, vol_min=0, top=100), "s2t4h120"))
    E.append(_exp("G3", "breakout", dict(n=55, vol_min=0, regime_ma=100, regime_src="ew50"), "s2t4h120"))
    E.append(_exp("G4", "breakout", dict(n=55, vol_min=0, regime_ma=200, regime_src="ew50"), "s2t4h120"))
    E.append(_exp("G5", "breakout", dict(n=55, vol_min=0, exit_ma=50), "s2t4h120", trail_atr=None,
                  max_hold=250))
    E.append(_exp("G6", "breakout", dict(n=55, vol_min=0, exit_ma=100), "s2t4h120", trail_atr=None,
                  max_hold=250))
    E.append(_exp("G7", "breakout", dict(n=55, vol_min=0), "s2t4h120", slots=3))
    E.append(_exp("G8", "breakout", dict(n=55, vol_min=0), "s2t4h120", slots=8))
    E.append(_exp("G9", "breakout", dict(n=55, vol_min=0), "s2t4h120", slots=10))
    E.append(_exp("G10", "breakout", dict(n=55, vol_min=0), "s2t4h120", slots=10, sizing="risk",
                  risk_pct=1.0, max_weight=0.2))
    E.append(_exp("G11", "breakout", dict(n=55, vol_min=0, trend=False), "s2t4h120"))
    k = 0
    for near, q, tr in product((0.0, 0.02, 0.05), (0.7, 0.9), (3.0, 4.0)):
        k += 1
        E.append(_exp(f"H{k}", "high52", dict(near=near, mom_q=q), "s2t4h120", trail_atr=tr))
    return E


def _stress(base: dict, tag: str, stress: dict | None = None, **rules) -> dict:
    e = {**base, "id": f"{base['id']}_{tag}", "rules": {**base["rules"], **rules}}
    if stress:
        e["stress"] = stress
    return e


def round3(prev: list[dict]) -> list[dict]:
    """Round 3: stress tests of the candidate finalists (development period).
    Candidates are the CENTRE of the plateau with default settings, not the
    best score: F5 (55-day breakout, trailing 4 ATR), C3 (52-week high with
    default settings, trailing 4 ATR) and G6 (breakout, exit below SMA100).
    Each must survive: double slippage, buying one day late, no stocks under
    1 EGP, and only the 30 most liquid stocks."""
    by_id = {e["id"]: e for e in prev}
    E = []
    for cid in ("F5", "C3", "G6"):
        b = by_id[cid]
        E.append(_stress(b, "slip2", slip_mult=2.0))
        E.append(_stress(b, "late1", {"delay": 1}))
        E.append(_stress(b, "min1egp", {"min_price": 1.0}))
        E.append({**_stress(b, "top30"), "params": {**b["params"], "top": 30}})
        E.append(_stress(b, "slots10", slots=10))
    return E


_R12 = round1() + round2()
EXPERIMENTS = _R12 + round3(_R12)

# Frozen before the holdout is opened (2026-12-10, after rounds 1-3 on
# 2015-2021 only). Only these may run on 2022+.
# Pass mark on the holdout, also fixed before looking: all-signal average
# trade > +1% after costs, AND account CAGR above both EGX30 and the EW
# buy-and-hold benchmark over 2022-2026.
FINALISTS: list[str] = ["F5", "C3", "G6"]
