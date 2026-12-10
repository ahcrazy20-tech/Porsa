"""Tests for indicators and scoring (synthetic data, no internet)."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from porsa import config, indicators, scoring, storage


def bars(closes, volume=1_000_000, spread=0.01) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    days = pd.bdate_range("2024-01-01", periods=len(closes)).date
    return pd.DataFrame({
        "date": days, "open": closes, "high": closes * (1 + spread),
        "low": closes * (1 - spread), "close": closes, "volume": float(volume),
    })


def wave(n=300, drift=0.002, amp=0.06, period=30, base=10.0):
    """Up-trend with regular swings, so swing highs/lows exist."""
    i = np.arange(n)
    return base * (1 + drift) ** i * (1 + amp * np.sin(2 * np.pi * i / period))


# ---------- indicators ----------

def test_rsi_extremes():
    assert indicators.rsi(pd.Series(np.arange(1, 50.0))).iloc[-1] == 100
    assert indicators.rsi(pd.Series(np.arange(50, 1.0, -1))).iloc[-1] == pytest.approx(0)


def test_rsi_flat_after_equal_moves_is_50():
    s = pd.Series([10, 11] * 40, dtype=float)
    assert indicators.rsi(s).iloc[-1] == pytest.approx(50, abs=5)


def test_atr_constant_range():
    df = bars([10.0] * 50, spread=0.05)  # high-low = 1.0 every day
    assert indicators.atr(df).iloc[-1] == pytest.approx(1.0)


def test_macd_positive_in_uptrend():
    m = indicators.macd(pd.Series(np.linspace(10, 20, 100)))
    assert m["macd"].iloc[-1] > 0


def test_indicators_do_not_look_ahead():
    """Values for day N must not change when later days are added."""
    df = bars(wave(300))
    full = indicators.add_indicators(df)
    part = indicators.add_indicators(df.head(250))
    cols = ["sma20", "sma50", "sma200", "rsi", "macd_hist", "atr", "vol_ratio"]
    pd.testing.assert_frame_equal(full[cols].head(250), part[cols])


def test_support_resistance_brackets_close():
    df = bars(wave(300))
    sup, res = indicators.support_resistance(df)
    close = df["close"].iloc[-1]
    assert sup < close < res


def test_no_resistance_at_new_high():
    df = bars(np.linspace(10, 30, 200))
    _, res = indicators.support_resistance(df)
    assert res is None


# ---------- trade levels ----------

def test_stop_is_clamped_between_min_and_max_atr():
    near = scoring.trade_levels(100, 2, support=99.9, resistance=110)
    assert near["stop"] == pytest.approx(100 - config.SL_MIN_ATR * 2)
    far = scoring.trade_levels(100, 2, support=50, resistance=110)
    assert far["stop"] == pytest.approx(100 - config.SL_MAX_ATR * 2)


def test_target_capped_and_rr():
    lv = scoring.trade_levels(100, 2, support=97, resistance=150)
    assert lv["target"] == pytest.approx(100 + config.TARGET_MAX_ATR * 2)
    assert lv["target_basis"] == "atr_cap"
    risk = 100 - lv["stop"]
    assert lv["rr"] == pytest.approx((lv["target"] - 100) / risk)


def test_label_needs_good_rr():
    assert scoring.label(90, rr=0.5) == ""
    assert scoring.label(90, rr=2.0) == "strong"
    assert scoring.label(60, rr=2.0) == "watch"


# ---------- score ----------

def test_uptrend_scores_higher_than_downtrend():
    up = scoring.score_stock(bars(wave(300, drift=0.003)))
    down = scoring.score_stock(bars(wave(300, drift=-0.003)))
    assert up["score"] > down["score"]
    assert 0 <= down["score"] <= up["score"] <= 100


def test_too_short_history_returns_none():
    assert scoring.score_stock(bars([10.0] * 10)) is None


# ---------- analyze_all ----------

@pytest.fixture
def conn(tmp_path):
    c = storage.connect(tmp_path / "t.db")
    storage.upsert_symbols(c, pd.DataFrame({"symbol": ["LIQ", "THIN", "NEW"],
                                            "name": ["Liquid", "Thin", "New"]}))
    storage.save_prices(c, "LIQ", bars(wave(300), volume=1_000_000), "fake")
    storage.save_prices(c, "THIN", bars(wave(300), volume=100), "fake")
    storage.save_prices(c, "NEW", bars(wave(300))[-60:], "fake")
    return c


def test_analyze_all_excludes_illiquid_and_short(conn):
    out = scoring.analyze_all(conn).set_index("symbol")
    assert out.loc["LIQ", "excluded"] == ""
    assert "illiquid" in out.loc["THIN", "excluded"]
    assert "short_history" in out.loc["NEW", "excluded"]
    assert out.index[0] == "LIQ"  # pickable stocks come first


def test_illiquid_filter_can_be_turned_off(conn, monkeypatch):
    monkeypatch.setattr(config, "EXCLUDE_ILLIQUID", False)
    out = scoring.analyze_all(conn).set_index("symbol")
    assert out.loc["THIN", "excluded"] == ""


def test_analyze_uses_only_data_after_last_jump(conn):
    storage.replace_issues(conn, ["LIQ"], [
        {"symbol": "LIQ", "date": bars(wave(300))["date"].iloc[200].isoformat(),
         "issue": "price_jump", "detail": ""}])
    out = scoring.analyze_all(conn).set_index("symbol")
    assert out.loc["LIQ", "bars"] == 100
