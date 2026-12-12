"""Expected range of each stock over the next 5 / 10 / 20 trading days.

Quantile models (gradient boosting) give the 10% and 90% points of the
coming move, plus the middle (50%). Tested in round 5 (protocol and results
in reports/research/round5_protocol.md, round5_direction.md): trained on half
the stocks for 2016-21, the 10-90% band held 72-73% of the real moves in
2022-26 for the other stocks (80% in the training years). So the app calls it
"about 70% confidence".

Round 6 (reports/research/round6_protocol.md, part B) added a rolling
calibration: the models are trained on data up to 60 trading days before the
newest known outcome, and the band is widened by the 80th percentile of how far
the real moves of those last 60 days fell outside it (split conformal). On
2022-26 the calibrated band held 78.5-79.5% of real moves (target 80%), at
about 20% more width. So the app now says "about 80% confidence".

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
MEASURED_INSIDE = {"5": 79.3, "10": 79.1, "20": 79.4}   # round 6 part B, half B 2022-26
CAL_DAYS = 60          # trading days of matured outcomes used to calibrate
CAL_Q = 0.80           # target share of real moves inside the band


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
    dates = X_all.index.get_level_values(0)
    for h in HORIZONS:
        y = (p.close_ff.shift(-h) / p.close - 1).where(uni).stack().reindex(X_all.index)
        d = X_all.assign(y=y).dropna()
        dd = d.index.get_level_values(0)
        known = p.dates[-1 - h]                      # newest signal date with a known outcome
        cut = p.dates[-1 - h - CAL_DAYS]             # training ends here; the next 60 days calibrate
        tr, cal = d[dd <= cut], d[(dd > cut) & (dd <= known)]
        X = tr[names].to_numpy(float)
        models = {q: _model(q).fit(X, tr["y"].to_numpy(float)) for q in QUANTS}
        Xc = cal[names].to_numpy(float)
        yc = cal["y"].to_numpy(float)
        sc = np.maximum(models[0.1].predict(Xc) - yc, yc - models[0.9].predict(Xc))
        c = float(np.quantile(sc, CAL_Q)) if len(sc) >= 200 else 0.0
        preds = {q: models[q].predict(today.to_numpy(float)) for q in QUANTS}
        lo = np.minimum(preds[0.1], preds[0.5]) - c
        hi = np.maximum(preds[0.9], preds[0.5]) + c
        for i, s in enumerate(today.index):
            cl = float(p.close.at[last, s])
            out[s]["h"][str(h)] = {"lo_pct": round(float(lo[i]) * 100, 1), "mid_pct": round(float(preds[0.5][i]) * 100, 1),
                                   "hi_pct": round(float(hi[i]) * 100, 1), "lo": round(cl * (1 + lo[i]), 3),
                                   "hi": round(cl * (1 + hi[i]), 3), "inside_pct": MEASURED_INSIDE[str(h)],
                                   "cal_pts": round(c * 100, 2)}
    for s in out:
        out[s]["date"] = str(last.date())
    return out
