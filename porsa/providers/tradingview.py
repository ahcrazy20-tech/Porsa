"""TradingView provider using the unofficial `tvdatafeed` library.

Warning: tvdatafeed is not an official API. It can break when TradingView
changes something. Keep this file the ONLY place that knows about it.
"""
from __future__ import annotations

import logging
import re
import time

import pandas as pd
import requests

from .. import config
from .base import DataProvider, ProviderError, normalize_prices

log = logging.getLogger(__name__)

SCANNER_URL = "https://scanner.tradingview.com/egypt/scan"


class TradingViewProvider(DataProvider):
    name = "tradingview"

    def __init__(self, username: str | None = None, password: str | None = None):
        # Imported here so tests and other providers don't need tvdatafeed.
        try:
            from tvDatafeed import Interval, TvDatafeed
        except ImportError as exc:  # pragma: no cover
            raise ProviderError(
                "tvdatafeed is not installed. Run: pip install -r requirements.txt"
            ) from exc
        self._interval = Interval.in_daily
        if username and password:
            self._tv = TvDatafeed(username, password)
        else:
            # Anonymous access works but TradingView may limit how much data it returns.
            self._tv = TvDatafeed()

    def list_symbols(self) -> pd.DataFrame:
        """Ask TradingView's screener for every common stock on EGX."""
        payload = {
            "filter": [{"left": "type", "operation": "equal", "right": "stock"}],
            "columns": ["name", "description", "type", "exchange"],
            "range": [0, 2000],
        }
        try:
            resp = requests.post(SCANNER_URL, json=payload, timeout=30)
            resp.raise_for_status()
            rows = resp.json().get("data", [])
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError(f"Could not download symbol list: {exc}") from exc

        records = []
        for row in rows:
            full = row.get("s", "")  # e.g. "EGX:COMI"
            exchange, _, ticker = full.partition(":")
            if exchange != config.EXCHANGE or not ticker:
                continue
            # Real EGX tickers are short letter codes (COMI, ETEL). The screener
            # also returns ISIN-style codes (EGS30AJ1C016-EGP) for other
            # instruments; skip those.
            if not re.fullmatch(r"[A-Z]{2,6}", ticker):
                continue
            desc = row.get("d", [None, None])[1] or ticker
            records.append({"symbol": ticker, "name": desc})
        if not records:
            raise ProviderError("TradingView returned an empty symbol list")
        return pd.DataFrame(records).drop_duplicates("symbol").sort_values("symbol")

    def get_daily(self, symbol: str, n_bars: int, exchange: str | None = None) -> pd.DataFrame:
        last_error = None
        for attempt in range(1, config.MAX_RETRIES + 1):
            try:
                df = self._tv.get_hist(
                    symbol=symbol,
                    exchange=exchange or config.EXCHANGE,
                    interval=self._interval,
                    n_bars=n_bars,
                )
                if df is not None and not df.empty:
                    # tvdatafeed returns a datetime index named "datetime".
                    df = df.reset_index().rename(columns={"datetime": "date"})
                    return normalize_prices(df)
                last_error = "empty response"
            except Exception as exc:  # tvdatafeed raises many kinds of errors
                last_error = str(exc)
            wait = config.REQUEST_DELAY * attempt * 2
            log.warning("%s: attempt %d failed (%s), retrying in %.0fs",
                        symbol, attempt, last_error, wait)
            time.sleep(wait)
        raise ProviderError(f"{symbol}: no data after {config.MAX_RETRIES} attempts ({last_error})")
