"""Round 7: position size by market volatility (protocol: reports/research/round7_protocol.md).

    python -m porsa.research.round7     # writes reports/research/round7_results.md
"""
from __future__ import annotations

import dataclasses
import sqlite3

import numpy as np
import pandas as pd

from .. import config
from . import compare, engine
from .panel import build
from .round5 import OUT

PERIODS = (("2016-21", "2016-01-01", "2022-01-01"), ("2022-26", "2022-01-01", None))


def stats(eq: pd.Series) -> dict:
    r = eq.pct_change().dropna()
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    dd = (eq / eq.cummax() - 1).min()
    mon = eq.resample("ME").last().pct_change().dropna()
    return {"cagr": (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1, "dd": dd,
            "sharpe": r.mean() / r.std() * np.sqrt(250) if r.std() > 0 else np.nan,
            "worst_month": mon.min()}


def run(conn) -> str:
    p = build(conn)
    mv = engine.market_vol(p)
    target = float(mv[(mv.index.year >= 2016) & (mv.index.year <= 2021)].median())
    out = ["# Round 7 results: position size by market volatility", "",
           f"Target volatility (median 2016-21) = {100 * target:.1f}% a year. "
           f"Share of 2022-26 days with smaller size: {100 * (mv[mv.index.year >= 2022] > target).mean():.0f}%.", "",
           "| strategy | version | period | CAGR | max drawdown | Sharpe | worst month |", "|---|---|---|---|---|---|---|"]
    passes = []
    for sid in ("F5", "G6"):
        s = compare.BY_ID[sid]
        sig = compare.signals(p, s)
        base = compare.rules_for(s)
        res = {}
        for ver, rules in (("normal", base), ("vol-sized", dataclasses.replace(base, vol_target=target))):
            eq = engine.simulate(p, sig, rules).equity
            for pname, a, b in PERIODS:
                e = compare._period(eq, a, b)
                st = stats(e)
                res[(ver, pname)] = st
                out.append(f"| {sid} | {ver} | {pname} | {100 * st['cagr']:+.1f}% | {100 * st['dd']:.1f}% | "
                           f"{st['sharpe']:.2f} | {100 * st['worst_month']:.1f}% |")
        ok = all(res[("vol-sized", pn)]["sharpe"] > res[("normal", pn)]["sharpe"]
                 and res[("vol-sized", pn)]["dd"] > res[("normal", pn)]["dd"] for pn, _, _ in PERIODS)
        ok &= res[("vol-sized", "2022-26")]["cagr"] >= res[("normal", "2022-26")]["cagr"] - 0.03
        if ok:
            passes.append(sid)
    out += ["", "**Verdict: " + (("PASS for " + ", ".join(passes)) if passes else "nothing passed") + "**", ""]
    return "\n".join(out)


def main():
    text = run(sqlite3.connect(config.DB_PATH))
    (OUT / "round7_results.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
