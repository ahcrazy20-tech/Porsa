"""Round 5: can a selective subset reach a >=70% win rate after costs?

Rules are fixed in reports/research/round5_protocol.md (committed before any
result). Trade-level study: every signal is one trade, no portfolio limits.

    python -m porsa.research.round5            # writes reports/research/round5_results.md
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config
from ..backtest import _side_cost
from .panel import benchmark_series, build, market_index, split_symbols
from .strategies import liquid

ORDER_EGP = 20_000.0
EXITS = ("H10", "H20", "T10", "T5")
OUT = config.ROOT_DIR / "reports" / "research"


# ---------- trades ----------

def _trade(c, h, atr_e, e, n, kind, slip, fixed_pct):
    """Net return of one trade bought at close[e]. Returns (net, days) or None."""
    buy = c[e] * (1 + slip)
    if kind in ("H10", "H20"):
        k = e + (10 if kind == "H10" else 20)
        if k >= n or np.isnan(c[k]):
            return None
        sell = c[k] * (1 - slip)
        return sell / buy - 1 - fixed_pct, k - e
    tgt = c[e] * (1.10 if kind == "T10" else 1.05)
    stop = c[e] - 2 * atr_e
    last = e + 20
    if last + 1 >= n:
        return None
    for k in range(e + 1, last + 1):
        if not np.isnan(h[k]) and h[k] >= tgt:
            return tgt * (1 - slip) / buy - 1 - fixed_pct, k - e
        if not np.isnan(c[k]) and c[k] < stop:
            j = k + 1
            while j < n and np.isnan(c[j]):
                j += 1
            if j >= n:
                return None
            return c[j] * (1 - slip) / buy - 1 - fixed_pct, j - e
    k = last
    while k < n and np.isnan(c[k]):
        k += 1
    if k >= n:
        return None
    return c[k] * (1 - slip) / buy - 1 - fixed_pct, k - e


def features(p, conn) -> dict[str, pd.DataFrame]:
    x, cf = p.extra, p.close_ff
    liq = liquid(p, 50)
    r = lambda k: cf / cf.shift(k) - 1
    f = {
        "ret5": r(5), "ret20": r(20), "ret60": r(60), "ret120": r(120),
        "ret120_rank": r(120).where(liq).rank(axis=1, pct=True),
        "to_high55": p.close / p.high.shift(1).rolling(55, min_periods=55).max(),
        "c_sma20": p.close / x["sma20"], "c_sma50": p.close / x["sma50"],
        "c_sma200": p.close / x["sma200"], "rsi14": x["rsi14"], "rsi2": x["rsi2"],
        "vol_ratio": x["vol_ratio"], "atr_pct": p.atr / p.close,
        "log_value": np.log(p.value_med.clip(lower=1)),
    }
    m = market_index(p, 50)
    br_members = p.liq_rank <= 100
    above = (p.close_ff > x["sma50"]) & x["sma50"].notna()
    breadth = (above & br_members).sum(axis=1) / (br_members & x["sma50"].notna()).sum(axis=1).replace(0, np.nan)
    usd = benchmark_series(conn, "USDEGP", p.dates)
    usd20 = (usd.ffill() / usd.ffill().shift(20) - 1) if usd is not None else pd.Series(0.0, index=p.dates)
    for name, s in {"mkt_ret20": m / m.shift(20) - 1, "mkt_c_sma50": m / m.rolling(50).mean(),
                    "breadth50": breadth, "usd20": usd20}.items():
        f[name] = pd.DataFrame(np.repeat(s.reindex(p.dates).to_numpy()[:, None], cf.shape[1], 1),
                               index=p.dates, columns=cf.columns)
    return f


def signal_sets(p) -> dict[str, pd.DataFrame]:
    x = p.extra
    liq = liquid(p, 50) & ~p.no_entry
    up = (p.close > x["sma200"]) & (x["sma50"] > x["sma200"])
    bo = (p.close > p.high.shift(1).rolling(55, min_periods=55).max()) & up & liq
    hi = p.close_ff.rolling(252, min_periods=200).max()
    at = p.close >= hi
    fresh = at & ~at.shift(1, fill_value=False)
    mom = (p.close_ff / p.close_ff.shift(120) - 1).where(liq).rank(axis=1, pct=True)
    h52 = fresh & liq & (mom >= 0.8)
    return {"ALL": liq & p.close.notna(), "BO": bo, "H52": h52}


def build_trades(p, conn) -> pd.DataFrame:
    sets = signal_sets(p)
    feats = features(p, conn)
    A, B = split_symbols(list(p.close.columns))
    half = {s: "A" for s in A} | {s: "B" for s in B}
    rows = []
    dates = p.dates
    for j, sym in enumerate(p.close.columns):
        c = p.close[sym].to_numpy(float)
        h = p.high[sym].to_numpy(float)
        atr = p.atr[sym].to_numpy(float)
        vm = p.value_med[sym].to_numpy(float)
        sig = sets["ALL"][sym].to_numpy(bool)
        n = len(c)
        for t in np.flatnonzero(sig):
            if dates[t].year < 2016:
                continue
            e = t + 1
            if e >= n or np.isnan(c[e]) or np.isnan(c[t]) or c[e] > c[t] * 1.05 or np.isnan(atr[t]):
                continue
            slip = config.SLIPPAGE_LIQUID if vm[t] >= config.SLIPPAGE_LIQUID_EGP else config.SLIPPAGE_THIN
            fixed = 2 * float(_side_cost(np.float64(ORDER_EGP))) / ORDER_EGP
            row = {"sym": sym, "date": dates[t], "half": half[sym],
                   "BO": bool(sets["BO"].iat[t, j]), "H52": bool(sets["H52"].iat[t, j])}
            ok = True
            for kind in EXITS:
                r = _trade(c, h, atr[t], e, n, kind, slip, fixed)
                if r is None:
                    ok = False
                    break
                row[kind] = r[0]
            if ok:
                for k, df in feats.items():
                    row[k] = df.iat[t, j]
                rows.append(row)
    return pd.DataFrame(rows)


# ---------- report ----------

def _stats(r: pd.Series) -> str:
    if len(r) == 0:
        return "0 | - | - | -"
    w, l = r[r > 0], r[r <= 0]
    payoff = (w.mean() / -l.mean()) if len(w) and len(l) and l.mean() < 0 else float("nan")
    return f"{len(r)} | {100 * (r > 0).mean():.1f}% | {100 * r.mean():+.2f}% | {payoff:.2f}"


def _period(d):
    return np.where(d["date"].dt.year <= 2021, "2016-21", "2022-26")


def run(conn) -> str:
    p = build(conn)
    t = build_trades(p, conn)
    t["period"] = _period(t)
    FEATS = [c for c in t.columns if c not in ("sym", "date", "half", "BO", "H52", "period", *EXITS)]
    out = ["# Round 5 results", "",
           "Protocol: reports/research/round5_protocol.md. Win = net > 0 after costs.",
           "Columns: trades | win rate | average net per trade | avg win / avg loss.", ""]

    out += ["## 1. Raw signal sets (all stocks, all years)", ""]
    for kind in EXITS:
        out += [f"### Exit {kind}", "", "| set | period | trades | win | avg | payoff |", "|---|---|---|---|---|---|"]
        for name, m in (("ALL", slice(None)), ("BO", t["BO"]), ("H52", t["H52"])):
            sub = t.loc[m]
            for per in ("2016-21", "2022-26"):
                out.append(f"| {name} | {per} | " + _stats(sub.loc[sub["period"] == per, kind]) + " |")
        out.append("")

    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    tr = t[(t["half"] == "A") & (t["period"] == "2016-21")].dropna(subset=FEATS)
    testB = t[t["half"] == "B"].dropna(subset=FEATS)
    testA22 = t[(t["half"] == "A") & (t["period"] == "2022-26")].dropna(subset=FEATS)
    models = {
        "M1 logistic": lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=1.0)),
        "M2 boosting": lambda: HistGradientBoostingClassifier(max_depth=3, max_iter=200, learning_rate=0.05,
                                                              random_state=0),
    }
    out += ["## 2. Probability models (trained on half A 2016-21 only)", "",
            "Threshold = 90th / 95th percentile of predicted win probability on the training data.", ""]
    passes = []
    for kind in EXITS:
        y = (tr[kind] > 0).astype(int)
        for mname, mk in models.items():
            mdl = mk().fit(tr[FEATS].to_numpy(float), y)
            ptr = mdl.predict_proba(tr[FEATS].to_numpy(float))[:, 1]
            out += [f"### {kind} / {mname}", "",
                    "| subset | test | period | trades | win | avg | payoff | mean predicted |",
                    "|---|---|---|---|---|---|---|---|"]
            for q in (90, 95):
                thr = np.percentile(ptr, q)
                ok_all = True
                for tname, df in (("B", testB), ("A22", testA22)):
                    pr = mdl.predict_proba(df[FEATS].to_numpy(float))[:, 1]
                    sel = df[pr >= thr]
                    pp = pr[pr >= thr]
                    pers = ("2016-21", "2022-26") if tname == "B" else ("2022-26",)
                    for per in pers:
                        s = sel.loc[sel["period"] == per, kind]
                        mp = pp[(sel["period"] == per).to_numpy()]
                        out.append(f"| top {100 - q}% | {tname} | {per} | " + _stats(s)
                                   + f" | {100 * mp.mean() if len(mp) else float('nan'):.1f}% |")
                        if not (len(s) >= 100 and (s > 0).mean() >= 0.70 and s.mean() >= 0.01):
                            ok_all = False
                if ok_all:
                    passes.append(f"{kind} {mname} top {100 - q}%")
            # calibration on test B: deciles of predicted probability
            pr = mdl.predict_proba(testB[FEATS].to_numpy(float))[:, 1]
            dec = pd.qcut(pr, 10, labels=False, duplicates="drop")
            cal = pd.DataFrame({"p": pr, "w": (testB[kind] > 0).to_numpy(), "r": testB[kind].to_numpy(), "d": dec})
            g = cal.groupby("d").agg(p=("p", "mean"), w=("w", "mean"), r=("r", "mean"), n=("w", "size"))
            out += ["", "Calibration on test B (deciles, predicted vs actual win, avg net):", "",
                    "| decile | n | predicted | actual win | avg |", "|---|---|---|---|---|"]
            for d, rr in g.iterrows():
                out.append(f"| {int(d) + 1} | {int(rr.n)} | {100 * rr.p:.1f}% | {100 * rr.w:.1f}% | {100 * rr.r:+.2f}% |")
            out.append("")
    out += ["## 3. Verdict", "",
            ("PASSED: " + ", ".join(passes)) if passes else
            "No setup passed the pre-registered >=70% criterion (win >= 70% and avg >= +1% in every test period, >= 100 trades).",
            ""]
    return "\n".join(out)


def main(argv=None):
    conn = sqlite3.connect(config.DB_PATH)
    text = run(conn)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "round5_results.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main(sys.argv[1:])
