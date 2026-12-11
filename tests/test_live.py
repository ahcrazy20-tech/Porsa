"""Phase 4: the day-by-day paper portfolio must trade exactly like the
research simulator, and the daily JSON / Telegram report must be well formed."""
import json

import numpy as np
import pandas as pd
import pytest

from porsa.live import daily, paper, telegram
from porsa.research import engine, panel


def random_panel(n=400, m=12, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2021-01-03", periods=n)
    cols = [f"S{k:02d}" for k in range(m)]
    drift = rng.normal(0.001, 0.001, m)
    r = rng.normal(drift, 0.025, (n, m))
    c = 10 * np.exp(np.cumsum(r, axis=0))
    o = c * np.exp(rng.normal(0, 0.01, (n, m)))
    h = np.maximum(o, c) * (1 + rng.uniform(0, 0.02, (n, m)))
    lo = np.minimum(o, c) * (1 - rng.uniform(0, 0.02, (n, m)))
    v = rng.uniform(5e4, 5e5, (n, m))
    v[rng.uniform(size=(n, m)) < 0.02] = 0          # some days without a trade
    f = lambda x: pd.DataFrame(x, index=idx, columns=cols)
    close = f(c).where(f(v) > 0)
    opn, high, low = (f(x).where(f(v) > 0) for x in (o, h, lo))
    tr = pd.concat([(high - low), (high - close.shift()).abs(), (low - close.shift()).abs()]).groupby(level=0).max()
    vm = (close * f(v)).fillna(0).rolling(60, min_periods=20).median()
    p = panel.Panel(open=opn, high=high, low=low, close=close, close_ff=close.ffill(), volume=f(v),
                    value_med=vm, liq_rank=vm.rank(axis=1, ascending=False, method="first"),
                    atr=tr.rolling(14).mean().ffill(), no_entry=f(np.zeros((n, m), bool)), extra={})
    entry = (close > high.shift(1).rolling(20).max()) & vm.notna()
    pri = close.ffill() / close.ffill().shift(60) - 1
    return p, engine.Signals(entry=entry.fillna(False), priority=pri)


def test_paper_stepper_matches_engine():
    p, sig = random_panel()
    rules = engine.Rules(slots=3, stop_atr=2.0, trail_atr=4.0, max_hold=30, idle="mmf")
    ref = engine.simulate(p, sig, rules)
    state = paper.new_state(p.dates[0], engine.START_EQUITY, "test")
    state["pending_buys"] = paper.candidates(p, sig, 0)
    paper.advance(state, p, sig, rules)
    got = pd.DataFrame(state["closed"])
    want = ref.trades[ref.trades["reason"] != "end"]
    assert len(want) > 20
    key = ["symbol", "entry_date", "exit_date"]
    got["entry_date"], got["exit_date"] = pd.to_datetime(got["entry_date"]), pd.to_datetime(got["exit_date"])
    a = got.sort_values(key).reset_index(drop=True)
    b = want.sort_values(key).reset_index(drop=True)
    assert a[key].equals(b[key])
    assert a["reason"].tolist() == b["reason"].tolist()
    np.testing.assert_allclose(a["pnl"], b["pnl"], rtol=1e-9)
    np.testing.assert_allclose(a["days"], b["days"])
    curve = pd.Series({pd.Timestamp(r["date"]): r["equity"] for r in state["equity_curve"]})
    np.testing.assert_allclose(curve.to_numpy(), ref.equity.reindex(curve.index).to_numpy(), rtol=1e-9)


def test_paper_split_into_runs_equals_one_run():
    """Running every day separately (the real schedule) gives the same result."""
    p, sig = random_panel(seed=5)
    rules = engine.Rules(slots=3, stop_atr=2.0, trail_atr=4.0, max_hold=30, idle="mmf")
    one = paper.new_state(p.dates[100], engine.START_EQUITY, "t")
    one["pending_buys"] = paper.candidates(p, sig, 100)
    many = json.loads(json.dumps(one))
    paper.advance(one, p, sig, rules)
    for k in range(101, len(p.dates), 37):        # a run every 37 days, data only up to that day
        q = p.slice(p.dates[k])
        many = json.loads(json.dumps(many))       # through JSON like the real file
        paper.advance(many, q, sig, rules)
    paper.advance(many, p, sig, rules)
    assert len(one["closed"]) == len(many["closed"]) > 5
    assert one["equity"] == pytest.approx(many["equity"])


def test_rescale_when_history_is_readjusted():
    p, sig = random_panel()
    state = paper.new_state(p.dates[50], 100_000, "t")
    d = p.dates[50]
    s = p.close.columns[0]
    c = p.close_ff.at[d, s]
    state["positions"] = [{"symbol": s, "entry": c, "stop": c * 0.9, "initial_stop": c * 0.9,
                           "highest_close": c, "last_close": c * 2, "entry_open": c, "shares": 100.0}]
    notes = paper._rescale_for_revisions(state, p)
    ps = state["positions"][0]
    assert notes and ps["last_close"] == pytest.approx(c) and ps["shares"] == pytest.approx(200)


def test_report_json_and_message(tmp_path):
    p, sig = random_panel()
    rules = daily.FINAL_RULES
    state = paper.new_state(p.dates[300], 100_000, "F5_mmf")
    state["pending_buys"] = paper.candidates(p, sig, 300)
    events, notes = paper.advance(state, p, sig, rules)
    egx30 = p.close_ff.mean(axis=1)
    out = daily.build_output(p, sig, state, events, notes, egx30, {"S00": "Stock zero"}, stats={})
    text = json.dumps(out, allow_nan=False)        # strict JSON: no NaN
    back = json.loads(text)
    assert back["schema_version"] == 1 and back["data_date"] == str(p.dates[-1].date())
    assert set(back["paper"]) >= {"start_date", "equity", "cash", "positions", "closed", "equity_curve"}
    assert all(s["max_entry"] == pytest.approx(s["close"] * 1.05, rel=1e-3) for s in back["signals"])
    msg = telegram.format_report(back)
    assert "Porsa" in msg and len(msg) < 4096


def test_paper_stepper_matches_engine_close_fill_with_exit_signal():
    """G6 portfolio: next-close fills, close-checked stop, exit signal."""
    p, sig = random_panel(seed=7)
    cf = p.close_ff
    sig.exit = (p.close < cf.rolling(30).mean()).fillna(False)
    rules = engine.Rules(slots=3, stop_atr=2.0, trail_atr=None, max_hold=60, idle="mmf", fill="close")
    ref = engine.simulate(p, sig, rules)
    state = paper.new_state(p.dates[0], engine.START_EQUITY, "test")
    state["pending_buys"] = paper.candidates(p, sig, 0)
    paper.advance(state, p, sig, rules)
    got = pd.DataFrame(state["closed"])
    want = ref.trades[ref.trades["reason"] != "end"]
    assert len(want) > 20 and (want["reason"] == "exit_signal").any() and (want["reason"] == "stop").any()
    key = ["symbol", "entry_date", "exit_date"]
    got["entry_date"], got["exit_date"] = pd.to_datetime(got["entry_date"]), pd.to_datetime(got["exit_date"])
    a = got.sort_values(key).reset_index(drop=True)
    b = want.sort_values(key).reset_index(drop=True)
    assert a[key].equals(b[key])
    assert a["reason"].tolist() == b["reason"].tolist()
    np.testing.assert_allclose(a["pnl"], b["pnl"], rtol=1e-9)
    curve = pd.Series({pd.Timestamp(r["date"]): r["equity"] for r in state["equity_curve"]})
    np.testing.assert_allclose(curve.to_numpy(), ref.equity.reindex(curve.index).to_numpy(), rtol=1e-9)


def test_g6_block_and_message(tmp_path, monkeypatch):
    from porsa import config
    p, _ = random_panel()
    p.extra = {"sma50": p.close_ff.rolling(50).mean(), "sma100": p.close_ff.rolling(100).mean(),
               "sma200": p.close_ff.rolling(200).mean()}
    monkeypatch.setattr(config, "PAPER_STATE_G6", tmp_path / "g6.json")
    egx30 = p.close_ff.mean(axis=1)
    q = panel.Panel(*(getattr(p, f).iloc[:300] for f in panel._FIELDS), extra={k: v.iloc[:300] for k, v in p.extra.items()})
    first = daily.run_g6(q, egx30, {})                       # starts the portfolio
    assert first["today"]["notes"] == ["paper portfolio started"]
    g = daily.run_g6(p, egx30, {})                           # plays the next 100 days
    back = json.loads(json.dumps(g, allow_nan=False))
    assert back["paper"]["start_date"] == str(q.dates[-1].date())
    assert len(back["paper"]["equity_curve"]) == 101
    lines = telegram._g6_lines(back, 17.0)
    assert any("G6" in x for x in lines)
