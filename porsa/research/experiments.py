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

# ---------------------------------------------------------------------------
# ROUND 4 (written 2026-12-10, after the 2022-2026 holdout was opened once).
#
# Problem: 2022-2026 has been seen, so it can no longer judge new ideas.
# Protocol, fixed here BEFORE any round 4 run:
#  1. Stocks are split once into halves A and B by a hash of the ticker
#     (panel.split_symbols). Universe = 25 most liquid stocks of the half
#     (about the same depth as top 50 of all stocks).
#  2. Ideas are screened on half A, 2015-2021 only (stage "dev").
#     An idea PASSES the screen if, against the R1 baseline (F5 rules + idle
#     money in a money market fund), Sharpe above cash improves by >= 0.10
#     and CAGR is not lower.
#  3. Ideas that pass are confirmed on half B over the WHOLE history
#     (stage "full"): Sharpe above cash and CAGR must both beat R1 on B too.
#     Half B stocks were never looked at one by one.
#  4. Confirmed ideas are combined into one final strategy, which gets: the
#     deflated Sharpe (all variants ever tried count), a block bootstrap
#     against EGX30, and the walk-forward (validation.py).
#  5. Idle money in a money market fund (idle="mmf", CBE rate - 3 points) is
#     not a tuned setting: it is what a real account can do. It becomes the
#     default from R1 on. Idle money in EGX30 is tested as an alternative.
# ---------------------------------------------------------------------------

F5_A = {"n": 55, "vol_min": 0, "top": 25}


def _r4(eid, params=None, universe="A", stage="dev", **rules):
    e = _exp(eid, "breakout", {**F5_A, **(params or {})}, "s2t4h120", **rules)
    e.update({"universe": universe, "stage": stage})
    return e


def round4_screen() -> list[dict]:
    return [
        _r4("R0"),                                          # F5 on half A, idle cash earns 0
        _r4("R1", idle="mmf"),                              # BASELINE: idle cash in a money market fund
        _r4("R2", idle="egx30"),                            # idle cash in an EGX30 fund
        _r4("R3", {"also_high52": True}, idle="mmf"),       # add 52-week-high signals
        _r4("R4", {"breadth_min": 0.5}, idle="mmf"),        # buy only if >= 50% of stocks above SMA200
        _r4("R5", {"rs_filter": True}, idle="mmf"),         # stock beat the market over 120 days
        _r4("R6", {"prio": "riskadj"}, idle="mmf"),         # slot priority: return / volatility
        _r4("R7", idle="mmf", slots=8),                     # more, smaller positions
        _r4("R8", idle="mmf", slots=3),                     # fewer, bigger positions
        _r4("R9", idle="mmf", slots=10, sizing="risk", risk_pct=1.0, max_weight=0.2),
    ]


# Filled in after the round 4 screen, before any half-B run.
# Screen result (half A, 2015-2021), baseline R1 Sharpe-above-cash 1.03, CAGR 30.9%:
# no idea reached +0.10 Sharpe without losing CAGR. R8 (3 slots) 1.04 / 36.2%,
# R4 (breadth) 1.02, R5 (RS) 1.00, R6 1.01, R3 (add 52w high) 0.74, R7 0.94,
# R9 (risk sizing) 0.79, R2 (idle in EGX30) 0.46 with -54% drawdown.
# Only the money-market idle rule (R0 0.76 -> R1 1.03) helped.
R4_PASSED: list[str] = []


def round4_confirm() -> list[dict]:
    base = {e["id"]: e for e in round4_screen()}
    out = []
    for eid in ["R1"] + R4_PASSED:
        e = {**base[eid], "id": f"{eid}_B", "universe": "B", "stage": "full"}
        out.append(e)
    return out


EXPERIMENTS = _R12 + round3(_R12) + round4_screen() + round4_confirm()

# Frozen before the holdout is opened (2026-12-10, after rounds 1-3 on
# 2015-2021 only). Only these may run on 2022+.
# Pass mark on the holdout, also fixed before looking: all-signal average
# trade > +1% after costs, AND account CAGR above both EGX30 and the EW
# buy-and-hold benchmark over 2022-2026.
FINALISTS: list[str] = ["F5", "C3", "G6"]
