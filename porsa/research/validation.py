"""Round 4 robustness tools: is a result skill or luck?

- deflated_sharpe: the chance the true Sharpe is above zero AFTER correcting
  for how many variants were tried (Bailey & Lopez de Prado, 2014).
- block_bootstrap: re-draws the daily history in 20-day blocks thousands of
  times -> a range for CAGR and for the excess over EGX30, not one number.
- walk_forward: every year, pick the candidate with the best Sharpe over the
  previous 3 years and trade it for the next year. Nobody chooses by hand,
  so every traded year is out-of-sample for the selection rule.
"""
from __future__ import annotations

from statistics import NormalDist

import numpy as np
import pandas as pd

from . import engine, report, strategies

_N = NormalDist()
EULER = 0.5772156649


def deflated_sharpe(daily: pd.Series, trial_sharpes_annual: np.ndarray) -> dict:
    """daily: the chosen strategy's daily returns. trial_sharpes_annual: the
    annualised Sharpe of EVERY variant tried (including the chosen one)."""
    r = daily.dropna().to_numpy()
    t = len(r)
    sr = r.mean() / r.std()
    skew = ((r - r.mean()) ** 3).mean() / r.std() ** 3
    kurt = ((r - r.mean()) ** 4).mean() / r.std() ** 4
    trials = np.asarray(trial_sharpes_annual, float)
    trials = trials[np.isfinite(trials)] / np.sqrt(250)
    n = len(trials)
    v = trials.var(ddof=1)
    sr0 = np.sqrt(v) * ((1 - EULER) * _N.inv_cdf(1 - 1 / n) + EULER * _N.inv_cdf(1 - 1 / (n * np.e)))
    denom = np.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr ** 2, 1e-12))
    dsr = _N.cdf((sr - sr0) * np.sqrt(t - 1) / denom)
    psr = _N.cdf(sr * np.sqrt(t - 1) / denom)
    return {"sharpe_annual": sr * np.sqrt(250), "trials": n,
            "expected_best_by_luck_annual": sr0 * np.sqrt(250),
            "prob_sharpe_gt0": psr, "deflated_sharpe_prob": dsr}


def block_bootstrap(eq: pd.Series, bench: pd.Series, runs: int = 2000, block: int = 20,
                    seed: int = 0) -> dict:
    """Paired stationary-block bootstrap of daily returns (strategy and EGX30
    resampled on the same days, so their link is kept)."""
    b = bench.reindex(eq.index).ffill().bfill()
    rs = eq.pct_change().dropna().to_numpy()
    rb = b.pct_change().reindex(eq.index).dropna().to_numpy()
    n = len(rs)
    yrs = n / 250
    rng = np.random.default_rng(seed)
    cs, cb = np.empty(runs), np.empty(runs)
    for k in range(runs):
        idx = np.empty(n, int)
        i = 0
        while i < n:
            start = rng.integers(0, n)
            length = min(rng.geometric(1 / block), n - i)
            idx[i:i + length] = (start + np.arange(length)) % n
            i += length
        cs[k] = (np.prod(1 + rs[idx]) ** (1 / yrs) - 1) * 100
        cb[k] = (np.prod(1 + rb[idx]) ** (1 / yrs) - 1) * 100
    ex = cs - cb
    q = lambda a, p: float(np.percentile(a, p))
    return {"cagr_p5": q(cs, 5), "cagr_p50": q(cs, 50), "cagr_p95": q(cs, 95),
            "excess_p5": q(ex, 5), "excess_p50": q(ex, 50), "excess_p95": q(ex, 95),
            "prob_beats_egx30": float((ex > 0).mean() * 100),
            "prob_cagr_below_0": float((cs < 0).mean() * 100)}


def candidate_grid() -> list[dict]:
    """Fixed list for the walk-forward. It includes families that lost in
    round 1, so the selection rule can also pick badly: that is the point."""
    g = []
    for n in (20, 40, 55, 80, 120, 250):
        for tr in (3.0, 4.0, 5.0):
            g.append({"name": f"brk{n}_t{tr:g}", "family": "breakout",
                      "params": {"n": n, "vol_min": 0}, "trail": tr})
    for near in (0.0, 0.02, 0.05):
        for tr in (3.0, 4.0, 5.0):
            g.append({"name": f"h52_{near:g}_t{tr:g}", "family": "high52",
                      "params": {"near": near}, "trail": tr})
    g.append({"name": "score_t3", "family": "score", "params": {"top": 50, "levels": False},
              "trail": 3.0})
    g.append({"name": "pullback", "family": "pullback", "params": {"rsi2_max": 10}, "trail": None,
              "rules": {"stop_atr": 3.0, "max_hold": 10}})
    g.append({"name": "rotation120", "family": "rotation",
              "params": {"lookback": 120, "hold_top": 5, "exit_rank": 10}, "trail": None,
              "rules": {"stop_atr": None, "max_hold": None}})
    return g


def walk_forward(p, egx30: pd.Series, idle: str = "mmf", train_years: int = 3,
                 first_test_year: int = 2018, slots: int = 5) -> dict:
    grid = candidate_grid()
    rets = {}
    for c in grid:
        sig = strategies.FAMILIES[c["family"]](p, egx30, **c["params"])
        rules = c.get("rules") or {"stop_atr": 2.0, "trail_atr": c["trail"], "max_hold": 120}
        res = engine.simulate(p, sig, engine.Rules(slots=slots, idle=idle, **rules),
                              idle_index=egx30)
        rets[c["name"]] = res.equity.pct_change().fillna(0.0)
    R = pd.DataFrame(rets)
    years = sorted(set(R.index.year))
    picks, oos = [], []
    for y in [y for y in years if y >= first_test_year]:
        train = R[(R.index.year >= y - train_years) & (R.index.year < y)]
        sh = train.mean() / train.std().replace(0, np.nan)
        best = sh.idxmax()
        test = R.loc[R.index.year == y, best]
        picks.append({"year": y, "picked": best, "train_sharpe": sh[best] * np.sqrt(250),
                      "year_return": (np.prod(1 + test) - 1) * 100})
        oos.append(test)
    oos = pd.concat(oos)
    eq = (1 + oos).cumprod()
    return {"picks": pd.DataFrame(picks), "equity": eq, "all_returns": R}
