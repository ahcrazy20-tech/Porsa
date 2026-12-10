"""Pick the data provider by name (see config.PROVIDER)."""
from .. import config
from .base import DataProvider, ProviderError


def get_provider(name: str | None = None) -> DataProvider:
    name = (name or config.PROVIDER).lower()
    if name == "tradingview":
        from .tradingview import TradingViewProvider
        return TradingViewProvider(config.TV_USERNAME, config.TV_PASSWORD)
    # Future: elif name == "eodhd": return EODHDProvider(api_key=...)
    raise ValueError(f"Unknown data provider: {name}")


__all__ = ["DataProvider", "ProviderError", "get_provider"]
