"""Tests for phase 3b research code: data fixes, the simulator's execution
rules, and no look-ahead in signals."""
import numpy as np
import pandas as pd
import pytest

from porsa import config
from porsa.research import engine, panel, strategies


def make_panel(o, h, l, c, v=None, atr=1.0):
    n = len(c)
    idx = pd.bdate_range("2020-01-01", periods=n)
    f = lambda x: pd.DataFrame({"AAA": np.asarray(x, float)}, index=idx)
    v = v if v is not None else [1e6] * n
    close = f(c)
    return panel.Panel(
        open=f(o), high=f(h), low=f(l), close=close, close_ff=close.ffill(), volume=f(v),
        value_med=f([1e8] * n), liq_rank=f([1] * n), atr=f([atr] * n),
        no_entry=pd.DataFrame({"AAA": [False] * n}, index=idx), extra={})


def signal_on(p, day):
    e = pd.DataFrame(False, index=p.dates, columns=p.close.columns)
    e.iloc[day] = True
    return engine.Signals(entry=e, priority=e.astype(float))


def test_back_adjust_makes_jump_day_flat():
    df = pd.DataFrame({"date": pd.bdate_range("2020-01-01", periods=4),
                       "open": [10, 10, 5, 5], "high": [10, 10, 5, 5], "low": [10, 10, 5, 5],
                       "close": [10.0, 10, 5, 5], "volume": [100.0] * 4})
    fixed, rows = panel.clean_symbol(df, [df["date"][2].to_datetime64()], [])
    assert rows == [2]
    assert fixed["close"].tolist() == [5, 5, 5, 5]
    assert fixed["volume"].tolist()[:2] == [200, 200]       # value is unchanged


def test_buy_next_open_with_slippage_and_costs():
    c = [10, 10, 10, 10, 10]
    p = make_panel(o=[10, 10.2, 10, 10, 10], h=[10, 10.2, 10, 10, 10], l=[10, 10, 10, 10, 10], c=c)
    res = engine.simulate(p, signal_on(p, 0), engine.Rules(slots=None, stop_atr=2, max_hold=2))
    t = res.trades.iloc[0]
    assert t["entry_date"] == p.dates[1]
    assert t["entry"] == pytest.approx(10.2 * (1 + config.SLIPPAGE_LIQUID))
    assert t["reason"] == "time" and t["exit_date"] == p.dates[3]   # next open after 2 days
    assert t["ret_pct"] < 0                       # flat price -> costs make it a loss


def test_stop_fills_at_stop_or_worse_on_gap():
    # entry at 10 (day 1), stop = 10 - 2*1 = 8; day 3 gaps down to 7
    p = make_panel(o=[10, 10, 9, 7, 7], h=[10, 10, 9.5, 7, 7], l=[10, 9.5, 8.5, 6.5, 7],
                   c=[10, 10, 9, 7, 7])
    res = engine.simulate(p, signal_on(p, 0), engine.Rules(slots=None, stop_atr=2, max_hold=None))
    t = res.trades.iloc[0]
    assert t["reason"] == "stop" and t["exit_date"] == p.dates[3]
    assert t["exit"] == pytest.approx(7 * (1 - config.SLIPPAGE_LIQUID))


def test_cannot_sell_on_limit_down_lock():
    # day 2 is locked limit down (high == low, below previous close): no exit possible
    p = make_panel(o=[10, 10, 8, 7, 7], h=[10, 10, 8, 7.5, 7], l=[10, 10, 8, 6.9, 7],
                   c=[10, 10, 8, 7, 7])
    res = engine.simulate(p, signal_on(p, 0), engine.Rules(slots=None, stop_atr=1, max_hold=None))
    t = res.trades.iloc[0]
    assert t["exit_date"] == p.dates[3]           # waited one day, sold at the next open


def test_trailing_stop_follows_highest_close():
    o = [10, 10, 12, 14, 14, 12]
    p = make_panel(o=o, h=[10, 10, 12, 14, 14, 12], l=[10, 10, 12, 14, 14, 11],
                   c=[10, 10, 12, 14, 14, 12])
    res = engine.simulate(p, signal_on(p, 0), engine.Rules(slots=None, stop_atr=2, trail_atr=2,
                                                            max_hold=None))
    t = res.trades.iloc[0]
    # highest close 14 -> stop 12; day 5 opens at 12 -> stopped at the open
    assert t["reason"] == "stop" and t["exit"] == pytest.approx(12 * (1 - config.SLIPPAGE_LIQUID))


def test_breakout_signal_has_no_look_ahead():
    rng = np.random.default_rng(1)
    n = 300
    c = 10 * np.exp(np.cumsum(rng.normal(0.001, 0.02, n)))
    p = make_panel(o=c, h=c * 1.01, l=c * 0.99, c=c)
    p.extra = {"sma50": p.close.rolling(50).mean(), "sma200": p.close.rolling(200).mean(),
               "vol_ratio": p.close * 0 + 1}
    mkt = p.close["AAA"]
    a = strategies.breakout(p, mkt, n=20, vol_min=0).entry
    c2 = c.copy()
    c2[250:] *= 3                                 # change the future only
    p2 = make_panel(o=c2, h=c2 * 1.01, l=c2 * 0.99, c=c2)
    p2.extra = {"sma50": p2.close.rolling(50).mean(), "sma200": p2.close.rolling(200).mean(),
                "vol_ratio": p2.close * 0 + 1}
    b = strategies.breakout(p2, mkt, n=20, vol_min=0).entry
    assert a.iloc[:250].equals(b.iloc[:250])


def test_split_is_fixed_and_complete():
    syms = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]
    a, b = panel.split_symbols(syms)
    assert sorted(a + b) == syms and not set(a) & set(b)
    assert (a, b) == panel.split_symbols(list(reversed(syms)))


def test_money_market_cash_grows_at_cbe_rate_minus_spread():
    dates = pd.DatetimeIndex(["2024-06-02", "2024-06-03"])     # one calendar day
    r = engine.cash_rate_daily(dates)
    assert r[0] == 0
    assert r[1] == pytest.approx((27.25 - config.CASH_SPREAD) / 100 / 365)


def test_idle_cash_earns_only_when_not_invested():
    c = [10.0] * 5
    p = make_panel(o=c, h=c, l=c, c=c)
    none = engine.Signals(entry=pd.DataFrame(False, index=p.dates, columns=p.close.columns),
                          priority=pd.DataFrame(0.0, index=p.dates, columns=p.close.columns))
    flat = engine.simulate(p, none, engine.Rules(slots=5, idle="cash")).equity
    mmf = engine.simulate(p, none, engine.Rules(slots=5, idle="mmf")).equity
    assert flat.iloc[-1] == engine.START_EQUITY and mmf.iloc[-1] > engine.START_EQUITY


def test_close_fill_buys_at_next_close_not_the_fake_open():
    # the data's open (9) is not tradable info; close fill buys at the next CLOSE (10.4)
    p = make_panel(o=[10, 9, 10, 10, 10], h=[10, 10.6, 10.6, 10.6, 10.6], l=[10, 9, 10, 10, 10],
                   c=[10, 10.4, 10.4, 10.4, 10.4])
    res = engine.simulate(p, signal_on(p, 0), engine.Rules(slots=None, stop_atr=2, max_hold=2, fill="close"))
    t = res.trades.iloc[0]
    assert t["entry_date"] == p.dates[1]
    assert t["entry"] == pytest.approx(10.4 * (1 + config.SLIPPAGE_LIQUID))
    assert t["reason"] == "time" and t["exit_date"] == p.dates[3]


def test_close_fill_stop_checked_on_close_and_sold_next_close():
    # entry close 10 (day 1), stop 8. Day 2 low 7.5 but close 9 -> no stop.
    # Day 3 closes 7.9 -> stop triggered, sold at day 4 close (7).
    p = make_panel(o=[10] * 6, h=[10, 10, 9.5, 8, 7.5, 7], l=[10, 10, 7.5, 7.8, 6.5, 7],
                   c=[10, 10, 9, 7.9, 7, 7])
    res = engine.simulate(p, signal_on(p, 0), engine.Rules(slots=None, stop_atr=2, max_hold=None, fill="close"))
    t = res.trades.iloc[0]
    assert t["reason"] == "stop" and t["exit_date"] == p.dates[4]
    assert t["exit"] == pytest.approx(7 * (1 - config.SLIPPAGE_LIQUID))


def test_close_fill_skips_chasing_a_big_up_day():
    p = make_panel(o=[10] * 4, h=[10, 11, 11, 11], l=[10, 10, 10, 10], c=[10, 10.8, 10.8, 10.8])
    res = engine.simulate(p, signal_on(p, 0), engine.Rules(slots=None, stop_atr=2, max_hold=2, fill="close"))
    assert res.trades.empty                     # +8% > max_gap 5%


def test_compare_strategies_have_explanations():
    from porsa.research import compare
    ids = [s["id"] for s in compare.STRATEGIES]
    assert len(ids) == len(set(ids)) and "F5" in ids
    for s in compare.STRATEGIES:
        assert s["how_ar"] and s["idea_ar"] and s["name_ar"]
    assert compare.verdict({"cagr_pct": 30, "egx30_cagr_pct": 20, "cagr_recent_pct": 40,
                            "egx30_cagr_recent_pct": 30})[0] == "strong"
    assert compare.verdict({"cagr_pct": 30, "egx30_cagr_pct": 20, "cagr_recent_pct": 10,
                            "egx30_cagr_recent_pct": 30})[0] == "mixed"
    assert compare.verdict({"cagr_pct": 10, "egx30_cagr_pct": 20})[0] == "weak"
