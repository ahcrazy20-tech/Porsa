"""Tests for the phase 3 backtest (synthetic data, no internet)."""
import numpy as np
import pandas as pd
import pytest

from porsa import backtest, config, scoring, storage
from test_scoring import bars, wave


def test_score_history_matches_score_stock():
    """The backtest must score each day exactly like `analyze` would have."""
    df = bars(wave(300, drift=0.002))
    df["volume"] = 1_000_000 * (1 + 0.5 * np.sin(np.arange(300)))   # vary volume
    h = backtest.score_history(df)
    for t in [29, 30, 60, 120, 199, 200, 250, 299]:
        r = scoring.score_stock(df.iloc[: t + 1])
        assert h["score"][t] == pytest.approx(r["score"])
        assert h["stop"][t] == pytest.approx(r["stop"])
        assert h["target"][t] == pytest.approx(r["target"])
        assert h["rr"][t] == pytest.approx(r["rr"])
    assert h["score"][:29].isna().all()


def test_score_history_does_not_look_ahead():
    df = bars(wave(300))
    full = backtest.score_history(df)
    part = backtest.score_history(df.head(250))
    cols = ["score", "stop", "target", "rr"]
    pd.testing.assert_frame_equal(full[cols].head(250), part[cols])


def _hist(rows, stop=95.0, target=110.0):
    """Tiny price table: signal on bar 0, levels fixed."""
    h = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    h["date"] = pd.bdate_range("2024-01-01", periods=len(h)).date
    h["volume"] = 1000.0
    h["stop"], h["target"], h["score"], h["rr"] = stop, target, 80.0, 2.0
    h["value_med"] = 10e6
    return h


def test_target_hit_is_a_win_after_costs():
    h = _hist([(100, 100, 100, 100), (100, 101, 99, 100), (101, 111, 100, 109)])
    tr = backtest.simulate(h, np.array([0]), last_piece=False)
    assert tr["reason"][0] == "target" and tr["ret_pct"][0] > 0
    assert tr["ret_pct"][0] < 10   # costs + slippage take a bite


def test_bar_touching_stop_and_target_counts_as_stop():
    h = _hist([(100, 100, 100, 100), (100, 112, 94, 100)])
    tr = backtest.simulate(h, np.array([0]), last_piece=False)
    assert tr["reason"][0] == "stop" and tr["ret_pct"][0] < -5


def test_gap_down_exits_at_open_below_stop():
    h = _hist([(100, 100, 100, 100), (100, 101, 99, 100), (90, 91, 88, 89)])
    tr = backtest.simulate(h, np.array([0]), last_piece=False)
    assert tr["reason"][0] == "stop"
    assert tr["exit"][0] == pytest.approx(90 * (1 - config.SLIPPAGE_LIQUID))


def test_no_trade_if_next_open_is_already_past_target():
    h = _hist([(100, 100, 100, 100), (111, 112, 110, 111)])
    assert backtest.simulate(h, np.array([0]), last_piece=False).empty


def test_flat_price_loses_the_costs():
    h = _hist([(100, 100.5, 99.5, 100)] * (config.MAX_HOLD_DAYS + 2))
    tr = backtest.simulate(h, np.array([0]), last_piece=False)
    assert tr["reason"][0] == "time"
    expected = (1 - config.SLIPPAGE_LIQUID) / (1 + config.SLIPPAGE_LIQUID) - 1 \
        - 2 * config.COST_PCT_PER_SIDE
    assert tr["ret_pct"][0] / 100 == pytest.approx(expected, abs=0.001)


def test_open_trade_at_end_of_data_is_skipped():
    h = _hist([(100, 100, 100, 100)] * 5)
    assert backtest.simulate(h, np.array([0]), last_piece=True).empty


def test_segments_split_at_price_jumps(tmp_path):
    conn = storage.connect(tmp_path / "t.db")
    df = bars(wave(300))
    storage.save_prices(conn, "AAA", df, "fake")
    storage.replace_issues(conn, ["AAA"], [
        {"symbol": "AAA", "date": df["date"].iloc[100].isoformat(), "issue": "price_jump"}])
    parts = backtest.segments(conn, "AAA")
    assert [len(p) for p in parts] == [100, 200]
    assert parts[1]["date"].iloc[0] == df["date"].iloc[100]


def test_run_and_summary_on_fake_db(tmp_path):
    conn = storage.connect(tmp_path / "t.db")
    storage.upsert_symbols(conn, pd.DataFrame({"symbol": ["UP"], "name": ["Up"]}))
    storage.save_prices(conn, "UP", bars(wave(400, drift=0.003), volume=1_000_000), "fake")
    res = backtest.run(conn)
    assert not res["days"].empty
    s = backtest.summary_table(res)
    assert {"baseline_all", "baseline_rr"} <= set(s["group"])
    assert (s["trades"] >= 0).all()
