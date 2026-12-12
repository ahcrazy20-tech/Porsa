"""Files for the app's stock and gold pages: well formed, no NaN, sane numbers."""
import json

import numpy as np
import pandas as pd

from porsa import storage
from porsa.live import appdata


def _bars(n, start=10.0, seed=1, drift=0.0005):
    rng = np.random.default_rng(seed)
    d = pd.bdate_range("2020-01-01", periods=n)
    c = start * np.exp(np.cumsum(rng.normal(drift, 0.015, n)))
    o = c * np.exp(rng.normal(0, 0.005, n))
    return pd.DataFrame({"date": [x.date() for x in d], "open": o, "high": np.maximum(o, c) * 1.01,
                         "low": np.minimum(o, c) * 0.99, "close": c,
                         "volume": rng.uniform(2e5, 6e5, n)})


def _db(tmp_path, n_stocks=4, n=600):
    conn = storage.connect(tmp_path / "t.db")
    storage.upsert_symbols(conn, pd.DataFrame({"symbol": [f"S{k}" for k in range(n_stocks)],
                                               "name": [f"Stock {k}" for k in range(n_stocks)]}))
    for k in range(n_stocks):
        storage.save_prices(conn, f"S{k}", _bars(n, seed=k), "test")
    return conn


def test_forward_ranges_percentiles_are_ordered():
    c = pd.Series(_bars(800)["close"].to_numpy())
    r = appdata.forward_ranges(c)
    assert set(r) == {"5", "20", "60"}
    for row in r.values():
        assert row["p10"] <= row["p25"] <= row["p50"] <= row["p75"] <= row["p90"]
        assert 0 <= row["up_pct"] <= 100
    assert r["60"]["p90"] - r["60"]["p10"] > r["5"]["p90"] - r["5"]["p10"]   # longer = wider


def test_forward_ranges_too_short_gives_nothing():
    assert appdata.forward_ranges(pd.Series(np.linspace(1, 2, 100))) == {}


def test_build_writes_valid_files(tmp_path):
    conn = _db(tmp_path)
    gold = _bars(700, start=1800, seed=9).drop(columns="volume")
    storage.save_benchmark(conn, "XAUUSD", gold, "test")
    fx = _bars(700, start=30, seed=10).drop(columns="volume")
    storage.save_benchmark(conn, "USDEGP", fx, "test")
    out = tmp_path / "app"
    res = appdata.build(conn, out)
    assert res["stocks"] == 4 and res["gold"]

    idx = json.loads((out / "index.json").read_text())
    assert idx["count"] == 4 and [r["s"] for r in idx["stocks"]] == ["S0", "S1", "S2", "S3"]
    s = json.loads((out / "stocks" / "S0.json").read_text())
    assert s["name"] == "Stock 0" and len(s["bars"]["c"]) == appdata.BARS
    assert s["close"] == round(s["bars"]["c"][-1], 4)
    assert s["score"]["total"] == sum(s["score"][k] for k in s["score"]["max"])
    assert set(s["f5"]) >= {"signal", "breakout", "above_sma200", "prior_high", "to_breakout_pct"}
    if (out / "strategies.json").exists():     # needs EGX30 history; must be valid JSON when written
        cmp_doc = json.loads((out / "strategies.json").read_text())
        assert all({"id", "how", "stats", "picks"} <= set(x) for x in cmp_doc["strategies"])
    assert s["levels"]["stop"] < s["close"]

    g = json.loads((out / "gold.json").read_text())
    assert g["symbol"] == "XAUUSD" and "v" not in g["bars"]
    oz, rate = gold["close"].iloc[-1], fx["close"].iloc[-1]
    assert abs(g["egp"]["gram24"] - oz * rate / appdata.TROY_OZ_G) < 0.01
    assert abs(g["egp"]["gram21"] - g["egp"]["gram24"] * 21 / 24) < 0.01
    assert g["ranges"]["20"]["same_trend"]["n"] > 0
    # strict JSON: no NaN anywhere (the app's JSON.parse would fail)
    for f in [out / "gold.json", out / "index.json", *sorted((out / "stocks").glob("*.json"))]:
        json.loads(f.read_text(), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))


def test_no_gold_data_is_fine(tmp_path):
    conn = _db(tmp_path, n_stocks=2)
    res = appdata.build(conn, tmp_path / "app")
    assert not res["gold"] and not (tmp_path / "app" / "gold.json").exists()


def test_patterns_basic_shapes():
    from porsa import patterns
    # hammer after a fall: long lower shadow, small body near the top
    c = pd.Series([10, 9.8, 9.6, 9.4, 9.2, 9.0, 8.9])
    o = c.shift().fillna(10.0)
    h = pd.concat([o, c], axis=1).max(axis=1) + 0.02
    l = pd.concat([o, c], axis=1).min(axis=1) - 0.02
    o.iloc[-1], c.iloc[-1], h.iloc[-1], l.iloc[-1] = 8.9, 9.0, 9.02, 8.5
    r = patterns.detect(o, h, l, c)
    assert r["hammer"].iloc[-1] and not r["shooting_star"].iloc[-1]
    # bullish engulfing after a fall
    o2, c2 = o.copy(), c.copy()
    o2.iloc[-2], c2.iloc[-2] = 9.2, 9.0           # red
    o2.iloc[-1], c2.iloc[-1] = 8.95, 9.3          # green, engulfs
    h2 = pd.concat([o2, c2], axis=1).max(axis=1) + 0.01
    l2 = pd.concat([o2, c2], axis=1).min(axis=1) - 0.01
    assert patterns.detect(o2, h2, l2, c2)["bull_engulf"].iloc[-1]


def test_pattern_files(tmp_path):
    conn = _db(tmp_path)
    out = tmp_path / "app"
    appdata.build(conn, out)
    st = json.loads((out / "patterns.json").read_text())
    assert set(st["patterns"]) == set(__import__("porsa.patterns", fromlist=["x"]).PATTERNS)
    assert st["baseline"]["5"]["n"] > 0
    s = json.loads((out / "stocks" / "S1.json").read_text())
    assert all(0 <= i < len(s["bars"]["c"]) for i, _ in s["pat"])


def test_market_block_and_relative_strength(tmp_path):
    conn = _db(tmp_path)
    egx = _bars(600, start=10000, seed=11, drift=0.001).drop(columns="volume")
    storage.save_benchmark(conn, "EGX30", egx, "test")
    fx = _bars(600, start=30, seed=10).drop(columns="volume")
    storage.save_benchmark(conn, "USDEGP", fx, "test")
    out = tmp_path / "app"
    appdata.build(conn, out)
    idx = json.loads((out / "index.json").read_text())
    m = idx["market"]
    assert m["regime"] in ("up", "down", "mixed") and m["usdegp"]["last"] > 0
    assert set(m["hist"]) == {"up", "down", "mixed"}
    s = json.loads((out / "stocks" / "S0.json").read_text())
    assert 0 <= s["rs"]["pctile"] <= 100 and s["rs"]["days"] == 60
    assert all(r["rs"] is not None for r in idx["stocks"])


def test_forecast_lookup_and_stock_file(tmp_path, monkeypatch):
    from porsa.live import forecast
    from porsa.research import panel
    conn = _db(tmp_path, n_stocks=4, n=700)
    storage.save_benchmark(conn, "EGX30", _bars(700, start=10000, seed=11).drop(columns="volume"), "test")
    monkeypatch.setattr(forecast, "MIN_N", 30)
    p = panel.build(conn)
    egx = panel.benchmark_series(conn, "EGX30", p.dates)
    df = forecast.long_table(p, egx)
    assert len(df) and set(df["trend"]) <= {"up", "down", "mixed"}
    # no look-ahead in labels: the last day has a label but no 20-day outcome
    last = df.xs(p.dates[-1], level="date")
    assert last["r20"].isna().all() and last["trend"].notna().all()
    cur = forecast.current(p, egx, df)
    st = cur["S0"]["stats"]
    assert st and st["10"]["p25"] <= st["10"]["median"] <= st["10"]["p75"] and st["10"]["dip_median"] <= 0
    out = tmp_path / "app"
    appdata.build(conn, out)
    s = json.loads((out / "stocks" / "S0.json").read_text())
    assert "fc" in s


def test_stock_file_has_monthly_strategy_rows(tmp_path):
    conn = _db(tmp_path, n_stocks=4, n=700)
    storage.save_benchmark(conn, "EGX30", _bars(700, start=10000, seed=11).drop(columns="volume"), "test")
    out = tmp_path / "app"
    appdata.build(conn, out)
    s = json.loads((out / "stocks" / "S0.json").read_text())
    ids = {x["id"] for x in s["strat"]}
    assert {"F5", "G6", "C3", "MOM", "BBS"} <= ids
    for x in s["strat"]:
        assert x["m20"]["verdict"] in ("edge", "weak", "none") and len(x["me"]) == 5
    assert "_by_symbol" not in (out / "strategies.json").read_text()
