"""Provider resolution + price fallback chain.

Prices always resolve (FDR -> yfinance). Fundamentals resolve per market:
US -> yfinance, KR -> OpenDART only when an API key is configured; otherwise the
caller gets ``FinancialsResult(available=False)`` and the UI degrades gracefully.
"""
from __future__ import annotations

from datetime import date

import config
from core.tickers import Market, TickerInfo

from .base import DataUnavailable, FinancialsResult, OHLCVResult, PriceProvider
from .price_fdr import FdrPriceProvider
from .price_yf import YfPriceProvider


def price_chain() -> list[PriceProvider]:
    """Ordered price providers; first non-empty result wins."""
    return [FdrPriceProvider(), YfPriceProvider()]


def fetch_ohlcv_with_fallback(t: TickerInfo, start: date, end: date) -> OHLCVResult:
    last_err: Exception | None = None
    for provider in price_chain():
        try:
            res = provider.fetch_ohlcv(t, start, end)
            if res.df is not None and not res.df.empty:
                return res
        except Exception as e:  # try the next provider
            last_err = e
    raise DataUnavailable(
        f"No price data for {t.code} ({t.market}). Last error: {last_err}"
    )


def resolve_fundamentals_provider(t: TickerInfo):
    """Return a fundamentals provider for the ticker, or None if unavailable.

    Providers are imported lazily so the price-only path never needs the
    fundamentals dependencies loaded.
    """
    if t.market is Market.US:
        from .fundamentals_yf import YfFundamentalsProvider

        return YfFundamentalsProvider()
    if t.market is Market.KR:
        if not config.HAS_DART_KEY:
            return None
        from .fundamentals_dart import DartFundamentalsProvider

        return DartFundamentalsProvider(config.OPENDART_API_KEY)
    return None


def fetch_financials(t: TickerInfo) -> FinancialsResult:
    """Fetch fundamentals via the resolved provider, degrading gracefully."""
    import pandas as pd

    provider = resolve_fundamentals_provider(t)
    if provider is None:
        return FinancialsResult(df=pd.DataFrame(), source="none", available=False)
    try:
        return provider.fetch_financials(t)
    except Exception:
        return FinancialsResult(df=pd.DataFrame(), source=provider.name, available=False)
