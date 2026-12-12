"""Round 6 (protocol: reports/research/round6_protocol.md).

    python -m porsa.research.round6      # writes reports/research/round6_results.md
A needs reports/research/cbkd.csv (fetched by the round6-fetch workflow).
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .. import config
from .panel import benchmark_series, build, market_index
from .round5 import OUT
from .round5_direction import dataset

DEV_END = 2021

# Ramadan first day (Egypt), 2015-2026. Length taken as 30 days.
RAMADAN_START = ["2015-06-18", "2016-06-06", "2017-05-27", "2018-05-16", "2019-05-06", "2020-04-24",
                 "2021-04-13", "2022-04-02", "2023-03-23", "2024-03-11", "2025-03-01", "2026-02-18"]


def _period(d: pd.DatetimeIndex) -> np.ndarray:
    return np.where(d.year <= DEV_END, "dev", "test")


# ---------- B. rolling calibration ----------

def part_b(p, conn) -> list[str]:
    d = dataset(p, conn)
    feats = [c for c in d.columns if c not in ("date", "sym", "half", "period") and not c.startswith("y")]
    d = d.dropna(subset=feats)
    out = ["## B. Rolling calibration of the 10-90% range (target 80%)", "",
           "| test | H | raw inside | calibrated inside | raw median width | calibrated median width |",
           "|---|---|---|---|---|---|"]
    ok = True
    for h in (5, 10, 20):
        y = f"y{h}"
        dd = d.dropna(subset=[y])
        tr = dd[(dd["half"] == "A") & (dd["period"] == "2016-21")]
        X = tr[feats].to_numpy(float)
        m = {q: HistGradientBoostingRegressor(loss="quantile", quantile=q, max_depth=3, max_iter=200,
                                              learning_rate=0.05, random_state=0).fit(X, tr[y]) for q in (0.1, 0.9)}
        for tname, te in (("B 2022-26", dd[(dd["half"] == "B") & (dd["period"] == "2022-26")]),
                          ("A 2022-26", dd[(dd["half"] == "A") & (dd["period"] == "2022-26")])):
            # the rolling window also needs the matured cases just before 2022 (same half)
            half = te["half"].iat[0]
            ctx = dd[(dd["half"] == half) & (dd["date"] >= pd.Timestamp("2021-07-01"))]
            Xc = ctx[feats].to_numpy(float)
            lo, hi = m[0.1].predict(Xc), m[0.9].predict(Xc)
            yy = ctx[y].to_numpy()
            s = np.maximum(lo - yy, yy - hi)
            dates = np.sort(ctx["date"].unique())
            di = {v: i for i, v in enumerate(dates)}
            idx = ctx["date"].map(di).to_numpy()
            by = [s[idx == i] for i in range(len(dates))]
            c = np.full(len(dates), np.nan)
            for i in range(len(dates)):
                a, b = i - h - 59, i - h
                if b < 0:
                    continue
                w = np.concatenate(by[max(a, 0): b + 1])
                if len(w) >= 200:
                    c[i] = np.quantile(w, 0.80)
            ct = c[idx]
            sel = (ctx["period"] == "2022-26").to_numpy() & np.isfinite(ct)
            raw_in = ((yy >= lo) & (yy <= hi))[sel].mean()
            cal_in = ((yy >= lo - ct) & (yy <= hi + ct))[sel].mean()
            w_raw = np.median((hi - lo)[sel])
            w_cal = np.median((hi - lo + 2 * ct)[sel])
            out.append(f"| {tname} | {h} | {100 * raw_in:.1f}% | **{100 * cal_in:.1f}%** | {100 * w_raw:.1f} pts | {100 * w_cal:.1f} pts |")
            if not (0.78 <= cal_in <= 0.82 and w_cal <= 1.25 * w_raw):
                ok = False
    out += ["", f"**B verdict: {'PASS' if ok else 'FAIL'}**", ""]
    return out


# ---------- C. calendar ----------

def day_types(dates: pd.DatetimeIndex) -> dict[str, np.ndarray]:
    ram = np.zeros(len(dates), bool)
    for s in RAMADAN_START:
        a = pd.Timestamp(s)
        ram |= (dates >= a) & (dates < a + pd.Timedelta(days=30))
    gap_after = np.r_[(dates[1:] - dates[:-1]).days, 1]
    gap_before = np.r_[1, (dates[1:] - dates[:-1]).days]
    pre = gap_after > 3
    post = gap_before > 3
    ym = dates.year * 12 + dates.month
    last = np.r_[ym[1:] != ym[:-1], False]
    first_rank = pd.Series(1, index=dates).groupby(ym).cumsum().to_numpy()
    tom = last | (first_rank <= 3)
    return {"Ramadan": ram, "pre-holiday": pre, "post-holiday": post, "turn of month": tom}


def part_c(p) -> list[str]:
    m = market_index(p, 50)
    r = (m / m.shift(1) - 1).iloc[1:] * 100
    dates = r.index
    keep = dates.year >= 2016
    r, dates = r[keep], dates[keep]
    types = day_types(p.dates)
    pos = {d: i for i, d in enumerate(p.dates)}
    per = _period(dates)
    out = ["## C. Egypt calendar (EW50 daily return)", "",
           "| day type | period | days | mean | others mean | t | mean abs ratio |", "|---|---|---|---|---|---|---|"]
    passes = []
    for name, mask_all in types.items():
        mask = np.array([mask_all[pos[d]] for d in dates])
        res = {}
        for pr in ("dev", "test"):
            sel = per == pr
            a, b = r[sel & mask].to_numpy(), r[sel & ~mask].to_numpy()
            if len(a) < 5:
                res[pr] = None
                continue
            t = (a.mean() - b.mean()) / np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
            ratio = np.abs(a).mean() / np.abs(b).mean()
            res[pr] = (a.mean() - b.mean(), t, ratio)
            out.append(f"| {name} | {pr} | {len(a)} | {a.mean():+.3f}% | {b.mean():+.3f}% | {t:+.2f} | {ratio:.2f} |")
        dv, ts = res.get("dev"), res.get("test")
        if dv and ts:
            if np.sign(dv[0]) == np.sign(ts[0]) and abs(dv[1]) >= 2 and abs(ts[1]) >= 2:
                passes.append(f"{name}: return")
            if (dv[2] >= 1.15 and ts[2] >= 1.15) or (dv[2] <= 0.87 and ts[2] <= 0.87):
                passes.append(f"{name}: volatility")
    out += ["", "**C verdict: " + (("PASS for " + ", ".join(passes)) if passes else "nothing passed") + "**", ""]
    return out


# ---------- A. CIB GDR ----------

def part_a(p, conn) -> list[str]:
    path = OUT / "cbkd.csv"
    if not path.exists():
        return ["## A. CIB GDR", "", "cbkd.csv missing (run the round6-fetch workflow).", ""]
    g = pd.read_csv(path, parse_dates=["date"])
    g["date"] = g["date"].dt.normalize()
    g = g.groupby("date")["close"].last().sort_index()
    fx = benchmark_series(conn, "USDEGP", p.dates).ffill()
    comi = p.close_ff["COMI"]
    egx = benchmark_series(conn, "EGX30", p.dates).ffill()
    ew = market_index(p, 50)
    dates = p.dates
    # G(t) = GDR close on the latest London date strictly before date(t)
    gi = g.index.searchsorted(dates, side="left") - 1
    G = pd.Series(np.where(gi >= 0, g.to_numpy()[np.clip(gi, 0, None)], np.nan), index=dates)
    P = np.log(G.shift(-1)) - np.log(comi / fx)
    S = P - P.rolling(60, min_periods=40).median().shift(1)
    fxch = (fx / fx.shift(1) - 1).abs()
    S[fxch > 0.03] = np.nan
    tgts = {"COMI": comi.shift(-1) / comi - 1, "EGX30": egx.shift(-1) / egx - 1, "EW50": ew.shift(-1) / ew - 1}
    per = _period(dates)
    dev = (per == "dev") & (dates.year >= 2016)
    thr = np.nanpercentile(np.abs(S[dev]), 80)
    out = ["## A. CIB GDR premium after the EGX close -> next EGX day", "",
           f"GDR data: {g.index.min().date()} .. {g.index.max().date()} ({len(g)} days). Strong = |S| > {thr:.4f}.", "",
           "| target | period | days | corr | strong days | strong accuracy |", "|---|---|---|---|---|---|"]
    passes = []
    for name, y in tgts.items():
        ok = True
        for pr in ("dev", "test"):
            m = ((per == pr) & (dates.year >= 2016)) & S.notna().to_numpy() & y.notna().to_numpy()
            s, yy = S[m].to_numpy(), y[m].to_numpy()
            corr = np.corrcoef(s, yy)[0, 1] if len(s) > 30 else np.nan
            st = np.abs(s) > thr
            acc = (np.sign(s[st]) == np.sign(yy[st])).mean() if st.any() else np.nan
            out.append(f"| {name} | {pr} | {len(s)} | {corr:+.3f} | {st.sum()} | **{100 * acc:.1f}%** |")
            if not (corr >= 0.10 and acc >= 0.60):
                ok = False
        if ok:
            passes.append(name)
    out += ["", "**A verdict: " + (("PASS for " + ", ".join(passes)) if passes else "nothing passed") + "**", ""]
    return out


def main():
    conn = sqlite3.connect(config.DB_PATH)
    p = build(conn)
    text = "\n".join(["# Round 6 results", "", "Protocol: reports/research/round6_protocol.md", ""]
                     + part_a(p, conn) + part_b(p, conn) + part_c(p) + part_d(p, conn))
    (OUT / "round6_results.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()


# ---------- D. up/down balance of the range ----------

def part_d(p, conn) -> list[str]:
    from sklearn.ensemble import HistGradientBoostingClassifier
    d = dataset(p, conn)
    feats = [c for c in d.columns if c not in ("date", "sym", "half", "period") and not c.startswith("y")]
    d = d.dropna(subset=feats)
    out = ["## D. Up/down balance of the range (skew quintiles; Q5 = most room up)", ""]
    passes = []
    mk = lambda q: HistGradientBoostingRegressor(loss="quantile", quantile=q, max_depth=3, max_iter=200,
                                                 learning_rate=0.05, random_state=0)
    for h in (5, 10, 20):
        y = f"y{h}"
        dd = d.dropna(subset=[y])
        tr = dd[(dd["half"] == "A") & (dd["period"] == "2016-21")]
        X = tr[feats].to_numpy(float)
        q10, q90 = mk(0.1).fit(X, tr[y]), mk(0.9).fit(X, tr[y])
        clf = HistGradientBoostingClassifier(max_depth=3, max_iter=200, learning_rate=0.05,
                                             random_state=0).fit(X, (tr[y] > 0).astype(int))
        skew = lambda Z: (q90.predict(Z) + q10.predict(Z)) / (q90.predict(Z) - q10.predict(Z))
        cuts = np.quantile(skew(X), [0.2, 0.4, 0.6, 0.8])
        out += [f"### {h} days", "", "| test | quintile | n | rose | mean move | mean P(up) model | skew range |",
                "|---|---|---|---|---|---|---|"]
        ok = True
        for tname, te in (("B 2022-26", dd[(dd["half"] == "B") & (dd["period"] == "2022-26")]),
                          ("A 2022-26", dd[(dd["half"] == "A") & (dd["period"] == "2022-26")])):
            Z = te[feats].to_numpy(float)
            sk = skew(Z)
            qi = np.searchsorted(cuts, sk)
            pu = clf.predict_proba(Z)[:, 1]
            r = te[y].to_numpy()
            ups = {}
            for k in range(5):
                m = qi == k
                ups[k] = ((r[m] > 0).mean(), r[m].mean())
                out.append(f"| {tname} | Q{k + 1} | {m.sum()} | {100 * ups[k][0]:.1f}% | {100 * ups[k][1]:+.2f}% | "
                           f"{100 * pu[m].mean():.1f}% | {sk[m].min():+.2f}..{sk[m].max():+.2f} |")
            if not (ups[4][0] - ups[0][0] >= 0.05 and ups[4][1] - ups[0][1] >= 0.01):
                ok = False
        if ok:
            passes.append(f"{h}d")
        out.append("")
    out += ["**D verdict: " + (("PASS for " + ", ".join(passes)) if passes else "nothing passed") + "**", ""]
    return out
