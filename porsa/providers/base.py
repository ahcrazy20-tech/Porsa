"""Provider interface. Every data source (TradingView, EODHD, ...) implements this,
so the rest of the program never knows where the data came from."""
from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd

# Every provider must return a DataFrame with exactly these columns:
#   date (datetime.date), open, high, low, close, volume
PRICE_COLUMNS = ["date", "open", "high", "low", "close", "volume"]


class ProviderError(Exception):
    """Raised when a provider cannot return data for a request."""


class DataProvider(ABC):
    name: str = "base"

    @abstractmethod
    def list_symbols(self) -> pd.DataFrame:
        """Return all listed stocks: columns symbol, name."""

    @abstractmethod
    def get_daily(self, symbol: str, n_bars: int, exchange: str | None = None) -> pd.DataFrame:
        """Return the last `n_bars` daily bars, adjusted for splits/bonus shares,
        oldest first, with PRICE_COLUMNS. `exchange` overrides the default
        exchange (used for indexes / FX rates). Raise ProviderError on failure."""


def normalize_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Clean a provider DataFrame into the standard shape."""
    if df is None or df.empty:
        return pd.DataFrame(columns=PRICE_COLUMNS)
    out = df[PRICE_COLUMNS].copy()
    out["date"] = pd.to_datetime(out["date"]).dt.date
    for col in ["open", "high", "low", "close", "volume"]:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["open", "high", "low", "close"])
    out["volume"] = out["volume"].fillna(0)
    # Keep the last row if the provider sent the same date twice.
    out = out.drop_duplicates(subset="date", keep="last").sort_values("date")
    return out.reset_index(drop=True)
