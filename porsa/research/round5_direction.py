"""Round 5, addendum B: how often is an up/down call right, and is the range honest?

Rules fixed in reports/research/round5_protocol.md (addendum B) before running.

    python -m porsa.research.round5_direction   # writes reports/research/round5_direction.md
"""
from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

from .. import config
from .panel import build, split_symbols
from .round5 import OUT, features
from .strategies import liquid

HORIZONS = (5, 10, 20)


def dataset(p, conn) -> pd.DataFrame:
    feats = features(p, conn)
    uni = liquid(p, 100) & ~p.no_entry & p.close.notna()
    A, _ = split_symbols(list(p.close.columns))
    long = {k: v.where(uni).stack() for k, v in feats.items()}
    df = pd.DataFrame(long)
    for h in HORIZONS:
        fwd = p.close_ff.shift(-h) / p.close - 1
        df[f"y{h}"] = fwd.where(uni).stack().reindex(df.index)
    df = df.reset_index().rename(columns={"level_0": "date", "level_1": "sym"})
    df.columns = ["date", "sym", *df.columns[2:]]
    df = df[df["date"].dt.year >= 2016]
    df["half"] = np.where(df["sym"].isin(set(A)), "A", "B")
    df["period"] = np.where(df["date"].dt.year <= 2021, "2016-21", "2022-26")
    return df


def run(conn) -> str:
    p = build(conn)
    d = dataset(p, conn)
    FEATS = [c for c in d.columns if c not in ("date", "sym", "half", "period") and not c.startswith("y")]
    d = d.dropna(subset=FEATS)
    out = ["# Round 5B: direction accuracy (up / down) and range", "",
           "Protocol: reports/research/round5_protocol.md, addendum B. Train = half A 2016-21.", ""]
    passes = []
    for h in HORIZONS:
        y = f"y{h}"
        dd = d.dropna(subset=[y])
        tr = dd[(dd["half"] == "A") & (dd["period"] == "2016-21")]
        tests = {"B 2016-21": dd[(dd["half"] == "B") & (dd["period"] == "2016-21")],
                 "B 2022-26": dd[(dd["half"] == "B") & (dd["period"] == "2022-26")],
                 "A 2022-26": dd[(dd["half"] == "A") & (dd["period"] == "2022-26")]}
        X = tr[FEATS].to_numpy(float)
        clf = HistGradientBoostingClassifier(max_depth=3, max_iter=200, learning_rate=0.05,
                                             random_state=0).fit(X, (tr[y] > 0).astype(int))
        q = {a: HistGradientBoostingRegressor(loss="quantile", quantile=a, max_depth=3, max_iter=200,
                                              learning_rate=0.05, random_state=0).fit(X, tr[y])
             for a in (0.1, 0.5, 0.9)}
        ptr = clf.predict_proba(X)[:, 1]
        out += [f"## {h} trading days", "",
                "| test | calls | coverage | base rate up | accuracy all calls | up calls: n / right | down calls: n / right | all days accuracy |",
                "|---|---|---|---|---|---|---|---|"]
        for pct in (5, 10):
            lo, hi = np.percentile(ptr, pct), np.percentile(ptr, 100 - pct)
            ok = True
            for tname, te in tests.items():
                pr = clf.predict_proba(te[FEATS].to_numpy(float))[:, 1]
                up = te[y].to_numpy() > 0
                cu, cd = pr >= hi, pr <= lo
                n = cu.sum() + cd.sum()
                acc = (up[cu].sum() + (~up[cd]).sum()) / max(n, 1)
                base = up.mean()
                alld = ((pr >= 0.5) == up).mean()
                out.append(f"| {tname} (tails {pct}%) | {n} | {100 * n / len(te):.1f}% | {100 * base:.1f}% | "
                           f"**{100 * acc:.1f}%** | {cu.sum()} / {100 * up[cu].mean() if cu.any() else float('nan'):.1f}% | "
                           f"{cd.sum()} / {100 * (~up[cd]).mean() if cd.any() else float('nan'):.1f}% | {100 * alld:.1f}% |")
                if not (acc >= 0.70 and n / len(te) >= 0.05 and acc >= max(base, 1 - base) + 0.10):
                    ok = False
            if ok:
                passes.append(f"{h}d tails {pct}%")
        out += ["", "Range (10%-90% band; an honest band holds ~80% of outcomes):", "",
                "| test | inside band | below | above | median width | median of real move |",
                "|---|---|---|---|---|---|"]
        for tname, te in tests.items():
            Xt = te[FEATS].to_numpy(float)
            lo_, hi_ = q[0.1].predict(Xt), q[0.9].predict(Xt)
            r = te[y].to_numpy()
            out.append(f"| {tname} | {100 * ((r >= lo_) & (r <= hi_)).mean():.1f}% | {100 * (r < lo_).mean():.1f}% | "
                       f"{100 * (r > hi_).mean():.1f}% | {100 * np.median(hi_ - lo_):.1f} pts | {100 * np.median(np.abs(r)):.1f}% |")
        out.append("")
    out += ["## Verdict", "",
            ("PASSED: " + ", ".join(passes)) if passes else
            "No horizon passed: confident calls did not reach >= 70% accuracy in all three tests "
            "while beating 'always up' by 10 points.", ""]
    return "\n".join(out)


def main():
    text = run(sqlite3.connect(config.DB_PATH))
    (OUT / "round5_direction.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
