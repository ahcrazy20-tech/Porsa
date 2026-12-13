from types import SimpleNamespace

import numpy as np
import pandas as pd

from porsa.live import forecast_log as fl


def _panel(n):
    d = pd.bdate_range("2026-01-01", periods=n)
    c = pd.DataFrame({"AAA": np.linspace(10, 10 + (n - 1) * 0.1, n), "BBB": np.full(n, 5.0)}, index=d)
    return SimpleNamespace(dates=d, close=c, close_ff=c)


def _rng(p, lo, hi):
    day = str(p.dates[-1].date())
    return {s: {"date": day, "h": {k: {"lo": lo, "hi": hi} for k in ("5", "10", "20")}} for s in ("AAA", "BBB")}


def test_scores_ranges_and_top10(tmp_path):
    pend, log, sd = tmp_path / "p.json", tmp_path / "l.json", tmp_path / "flog"
    scores = pd.DataFrame({"symbol": ["AAA", "BBB"], "score": [80.0, 60.0], "signal": ["strong", ""],
                           "excluded": ["", ""]})
    p0 = _panel(30)
    fl.update(p0, _rng(p0, 4.0, 10.6), scores, pend, log, sd)
    fl.update(p0, _rng(p0, 4.0, 10.6), scores, pend, log, sd)        # same day twice: logged once
    p1 = _panel(36)                                             # 6 more days: only the 5-day horizon matured
    L = fl.update(p1, {}, scores, pend, log, sd)
    assert L["totals"]["5"]["n"] == 2 and L["totals"]["10"]["n"] == 0
    # AAA rose 12.9 -> 13.4 (above 10.6), BBB stayed 5 (inside)
    assert L["totals"]["5"]["above"] == 1 and L["totals"]["5"]["inside"] == 1
    top = [e for e in L["top10"]]
    assert [e["sym"] for e in top] == ["AAA", "BBB"] and top[0]["r5"] > 0 and top[0]["in5"] is False
    assert "r10" not in top[0]
    # previous close, the day's move and the next day's move
    assert top[0]["pc"] == 12.8 and top[0]["chg"] == round((12.9 / 12.8 - 1) * 100, 2)
    assert top[0]["r1"] == round((13.0 / 12.9 - 1) * 100, 2) and top[1]["r1"] == 0.0

    import json
    a = json.loads((sd / "AAA.json").read_text())["days"]
    assert len(a) == 1 and a[0]["w5"] == "above" and "a20" not in a[0]
