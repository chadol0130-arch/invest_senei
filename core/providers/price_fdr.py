"""FinanceDataReader price provider — unified KR + US daily OHLCV (primary)."""
from __future__ import annotations

from datetime import date

from core.tickers import TickerInfo

from .base import OHLCVResult, PriceProvider, normalize_ohlcv


class FdrPriceProvider(PriceProvider):
    name = "fdr"

    def fetch_ohlcv(self, t: TickerInfo, start: date, end: date) -> OHLCVResult:
        import FinanceDataReader as fdr

        df = fdr.DataReader(t.fdr_symbol, str(start), str(end))
        return OHLCVResult(df=normalize_ohlcv(df), source=self.name)
