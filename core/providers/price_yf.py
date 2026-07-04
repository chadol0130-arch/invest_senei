"""yfinance price provider — fallback when FinanceDataReader returns nothing."""
from __future__ import annotations

from datetime import date, timedelta

from core.tickers import TickerInfo, refine_kr_yf_symbol

from .base import OHLCVResult, PriceProvider, normalize_ohlcv


class YfPriceProvider(PriceProvider):
    name = "yfinance"

    def fetch_ohlcv(self, t: TickerInfo, start: date, end: date) -> OHLCVResult:
        import yfinance as yf

        # Resolve .KS vs .KQ for KR symbols before hitting yfinance.
        t = refine_kr_yf_symbol(t)
        # yfinance end is exclusive — extend by a day to include `end`.
        df = yf.download(
            t.yf_symbol,
            start=str(start),
            end=str(end + timedelta(days=1)),
            progress=False,
            auto_adjust=False,
            threads=False,
        )
        return OHLCVResult(df=normalize_ohlcv(df), source=self.name)
