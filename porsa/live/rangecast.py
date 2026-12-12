"""Expected range of each stock over the next 5 / 10 / 20 trading days.

Quantile models (gradient boosting) give the 10% and 90% points of the
coming move, plus the middle (50%). Tested in round 5 (protocol and results
in reports/research/round5_protocol.md, round5_direction.md): trained on half
the stocks for 2016-21, the 10-90% band held 72-73% of the real moves in
2022-26 for the other stocks (80% in the training years). So the app calls it
"about 70% confidence".

The same study found NO skill in calling up vs down on 2022-26 (47-56% right),
so this block gives a range only, never a direction.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..research.round5 import features
from ..research.strategies import liquid

HORIZONS = (5, 10, 20)
QUANTS = (0.1, 0.5, 0.9)
MIN_VALUE = 1_000_000
# measured out-of-time share of real moves inside the band (round5_direction.md, 2022-26, half B / half A)
MEASURED_INSIDE = {"5": 73.4, "10": 72.5, "20": 72.5}


def _model(q: float):
    from sklearn.ensemble import HistGradientBoostingRegressor
    return HistGradientBoostingRegressor(loss="quantile", quantile=q, max_depth=3, max_iter=200,
                                         learning_rate=0.05, random_state=0)


def current(p, conn) -> dict[str, dict]:
    feats = features(p, conn)
    names = list(feats)
    uni = liquid(p, 100) & ~p.no_entry & p.close.notna()
    uni &= pd.DataFrame(np.repeat((p.dates.year >= 2016)[:, None], uni.shape[1], 1),
                        index=uni.index, columns=uni.columns)
    X_all = pd.DataFrame({k: v.where(uni).stack() for k, v in feats.items()})
    last = p.dates[-1]
    today = pd.DataFrame({k: v.loc[last] for k, v in feats.items()})[names]
    ok_today = (p.value_med.loc[last] >= MIN_VALUE) & p.close.loc[last].notna()
    today = today[ok_today.reindex(today.index).fillna(False)]
    if today.empty:
        return {}
    out = {s: {"h": {}} for s in today.index}
    for h in HORIZONS:
        y = (p.close_ff.shift(-h) / p.close - 1).where(uni).stack().reindex(X_all.index)
        d = X_all.assign(y=y).dropna()
        X = d[names].to_numpy(float)
        preds = {q: _model(q).fit(X, d["y"].to_numpy(float)).predict(today.to_numpy(float)) for q in QUANTS}
        lo = np.minimum(preds[0.1], preds[0.5])
        hi = np.maximum(preds[0.9], preds[0.5])
        for i, s in enumerate(today.index):
            c = float(p.close.at[last, s])
            out[s]["h"][str(h)] = {"lo_pct": round(float(lo[i]) * 100, 1), "mid_pct": round(float(preds[0.5][i]) * 100, 1),
                                   "hi_pct": round(float(hi[i]) * 100, 1), "lo": round(c * (1 + lo[i]), 3),
                                   "hi": round(c * (1 + hi[i]), 3), "inside_pct": MEASURED_INSIDE[str(h)]}
    for s in out:
        out[s]["date"] = str(last.date())
    return out
