"""Tests with a fake provider, so they run without internet."""
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from porsa import config, pipeline, quality, storage
from porsa.pipeline import CAIRO
from porsa.providers.base import DataProvider, normalize_prices


class FakeProvider(DataProvider):
    name = "fake"

    def __init__(self, bars: dict[str, pd.DataFrame]):
        self.bars = bars
        self.calls = []

    def list_symbols(self):
        return pd.DataFrame({"symbol": list(self.bars), "name": list(self.bars)})

    def get_daily(self, symbol, n_bars):
        self.calls.append((symbol, n_bars))
        return normalize_prices(self.bars[symbol].tail(n_bars))


def make_bars(start: date, n: int, price: float = 10.0) -> pd.DataFrame:
    days = pd.bdate_range(start, periods=n)
    closes = [price * (1 + 0.001 * i) for i in range(n)]
    return pd.DataFrame({
        "date": days, "open": closes, "high": [c * 1.01 for c in closes],
        "low": [c * 0.99 for c in closes], "close": closes, "volume": 1_000_000,
    })


AFTER_CLOSE = datetime(2026, 12, 10, 16, 0, tzinfo=CAIRO)


@pytest.fixture
def conn(tmp_path):
    return storage.connect(tmp_path / "test.db")


def test_first_run_downloads_full_history(conn):
    p = FakeProvider({"AAA": make_bars(date(2026, 1, 1), 200)})
    assert pipeline.update_symbol(conn, p, "AAA", now=AFTER_CLOSE) == "full_reload"
    assert len(storage.load_prices(conn, "AAA")) == 200


def test_incremental_update_appends_only_new_bars(conn):
    full = make_bars(date(2026, 1, 1), 240)
    p = FakeProvider({"AAA": full.head(230)})
    pipeline.update_symbol(conn, p, "AAA", now=AFTER_CLOSE)
    p.bars["AAA"] = full
    assert pipeline.update_symbol(conn, p, "AAA", now=AFTER_CLOSE) == "ok"
    assert p.calls[-1] == ("AAA", config.UPDATE_BARS)
    assert len(storage.load_prices(conn, "AAA")) == 240


def test_readjusted_history_triggers_full_reload(conn):
    full = make_bars(date(2026, 1, 1), 240)
    p = FakeProvider({"AAA": full.head(235)})
    pipeline.update_symbol(conn, p, "AAA", now=AFTER_CLOSE)
    # Provider now returns everything halved (e.g. 1:1 bonus shares adjusted).
    adjusted = full.copy()
    for c in ["open", "high", "low", "close"]:
        adjusted[c] = adjusted[c] / 2
    p.bars["AAA"] = adjusted
    assert pipeline.update_symbol(conn, p, "AAA", now=AFTER_CLOSE) == "full_reload"
    stored = storage.load_prices(conn, "AAA")
    assert len(stored) == 240
    assert stored["close"].iloc[0] == pytest.approx(5.0)


def test_incomplete_today_bar_is_dropped(conn):
    bars = make_bars(date(2026, 11, 1), 30)
    today = bars["date"].iloc[-1].date()
    p = FakeProvider({"AAA": bars})
    during_session = datetime.combine(today, datetime.min.time(), CAIRO).replace(hour=12)
    pipeline.update_symbol(conn, p, "AAA", now=during_session)
    assert storage.last_date(conn, "AAA") < today


def test_old_bars_before_history_start_dropped(conn):
    p = FakeProvider({"AAA": make_bars(config.HISTORY_START - timedelta(days=60), 100)})
    pipeline.update_symbol(conn, p, "AAA", now=AFTER_CLOSE)
    assert storage.load_prices(conn, "AAA")["date"].min() >= config.HISTORY_START


def test_run_continues_after_error(conn, monkeypatch):
    class Broken(FakeProvider):
        def get_daily(self, symbol, n_bars):
            if symbol == "BAD":
                from porsa.providers import ProviderError
                raise ProviderError("boom")
            return super().get_daily(symbol, n_bars)

    p = Broken({"BAD": make_bars(date(2026, 1, 1), 10), "AAA": make_bars(date(2026, 1, 1), 150)})
    monkeypatch.setattr(config, "REQUEST_DELAY", 0)
    summary = pipeline.run(conn, p, ["BAD", "AAA"])
    assert summary["error"] == 1 and summary["errors"] == ["BAD"]
    assert storage.last_date(conn, "AAA") is not None


def test_quality_flags_unadjusted_bonus_shares():
    bars = normalize_prices(make_bars(date(2026, 1, 1), 200))
    for c in ["open", "high", "low", "close"]:
        bars.loc[100:, c] = bars.loc[100:, c] / 2  # price halves overnight
    issues = quality.check_symbol("AAA", bars, bars["date"].iloc[-1])
    kinds = [i["issue"] for i in issues]
    assert kinds == ["price_jump"]
    assert issues[0]["date"] == bars["date"].iloc[100].isoformat()


def test_quality_flags_bad_ohlc_stale_and_short():
    bars = normalize_prices(make_bars(date(2026, 1, 1), 50))
    bars.loc[10, "high"] = bars.loc[10, "close"] * 0.5
    issues = quality.check_symbol("AAA", bars, bars["date"].iloc[-1] + timedelta(days=30))
    kinds = {i["issue"] for i in issues}
    assert kinds == {"short_history", "stale", "bad_ohlc"}


def test_refresh_symbols_marks_delisted_inactive(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SYMBOLS_CSV", tmp_path / "symbols.csv")
    pipeline.refresh_symbols(conn, FakeProvider({"AAA": None, "BBB": None}))
    pipeline.refresh_symbols(conn, FakeProvider({"AAA": None}))
    assert storage.active_symbols(conn) == ["AAA"]


def test_quality_separates_spike_from_jump_and_flags_illiquid():
    bars = normalize_prices(make_bars(date(2026, 1, 1), 200))
    bars["volume"] = 10  # ~100 EGP/day -> illiquid
    bars.loc[50, "close"] = bars.loc[50, "close"] * 1.5  # one-day spike
    bars.loc[50, "high"] = bars.loc[50, "close"]
    issues = quality.check_symbol("AAA", bars, bars["date"].iloc[-1])
    kinds = sorted(i["issue"] for i in issues)
    # spike up and the drop back the next day = one spike, not a jump
    assert kinds == ["illiquid", "price_spike"]


def test_load_clean_prices_starts_at_last_jump(conn):
    bars = normalize_prices(make_bars(date(2025, 1, 1), 300))
    for c in ["open", "high", "low", "close"]:
        bars.loc[100:, c] = bars.loc[100:, c] / 2   # first jump
        bars.loc[200:, c] = bars.loc[200:, c] / 2   # last jump
    storage.save_prices(conn, "AAA", bars, "fake")
    quality.run_checks(conn, bars["date"].iloc[-1], ["AAA"])
    clean = quality.load_clean_prices(conn, "AAA")
    assert len(clean) == 100
    assert clean["date"].iloc[0] == bars["date"].iloc[200]
