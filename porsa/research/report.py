"""Numbers that decide if a strategy is worth anything."""
from __future__ import annotations

import numpy as np
import pandas as pd


def trade_stats(tr: pd.DataFrame) -> dict:
    if tr is None or tr.empty:
        return {"trades": 0}
    r = tr["ret_pct"]
    wins, losses = r[r > 0].sum(), -r[r <= 0].sum()
    return {"trades": len(tr), "win_rate": (r > 0).mean() * 100, "avg_ret": r.mean(),
            "median_ret": r.median(), "profit_factor": wins / losses if losses > 0 else np.nan,
            "avg_days": tr["days"].mean()}


def _cagr(s: pd.Series) -> float:
    s = s.dropna()
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    return ((s.iloc[-1] / s.iloc[0]) ** (1 / yrs) - 1) * 100 if yrs > 0.2 else np.nan


def _max_dd(s: pd.Series) -> float:
    return float((s / s.cummax() - 1).min() * 100)


def equity_stats(eq: pd.Series, bench: pd.Series, exposure: pd.Series | None = None) -> dict:
    """Strategy account vs buy-and-hold of the benchmark over the same days."""
    b = bench.reindex(eq.index).ffill().bfill()
    d = eq.pct_change().dropna()
    yearly = yearly_returns(eq, {"bench": b})
    beat = (yearly["strategy"] > yearly["bench"]).sum() if not yearly.empty else 0
    from .engine import cash_rate_daily
    rf = pd.Series(cash_rate_daily(eq.index), index=eq.index).reindex(d.index)
    x = d - rf
    return {"cagr": _cagr(eq), "max_dd": _max_dd(eq),
            "sharpe": d.mean() / d.std() * np.sqrt(250) if d.std() > 0 else np.nan,
            # Sharpe above what a money market fund paid: the fair yardstick in Egypt,
            # where cash paid 6-24% a year.
            "sharpe_rf": x.mean() / d.std() * np.sqrt(250) if d.std() > 0 else np.nan,
            "bench_cagr": _cagr(b), "bench_dd": _max_dd(b), "excess_cagr": _cagr(eq) - _cagr(b),
            "years_beat": f"{beat}/{len(yearly)}",
            "exposure": float(exposure.mean() * 100) if exposure is not None else np.nan}


def yearly_returns(eq: pd.Series, benches: dict[str, pd.Series]) -> pd.DataFrame:
    df = pd.DataFrame({"strategy": eq, **{k: v.reindex(eq.index).ffill() for k, v in benches.items()}})
    last = df.groupby(df.index.year).last()
    first = df.iloc[0]
    prev = last.shift(1)
    prev.iloc[0] = first
    return ((last / prev - 1) * 100).rename_axis("year")
