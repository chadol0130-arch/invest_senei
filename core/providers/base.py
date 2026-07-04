"""Provider interfaces + shared result types and OHLCV normalisation."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

import pandas as pd

from core.tickers import TickerInfo


class DataUnavailable(Exception):
    """Raised when no provider could return data for a security."""


@dataclass
class OHLCVResult:
    df: pd.DataFrame  # DatetimeIndex, columns Open/High/Low/Close/Volume
    source: str       # "fdr" | "yfinance"


@dataclass
class FinancialsResult:
    df: pd.DataFrame  # columns period_end, period_type, revenue, operating_profit
    source: str       # "dart" | "yfinance"
    available: bool


_FIELD_MAP = {
    "open": "Open", "high": "High", "low": "Low",
    "close": "Close", "adj close": "Close", "adjclose": "Close",
    "volume": "Volume", "vol": "Volume",
}


def normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce any provider frame into a clean OHLCV DatetimeIndex frame."""
    if df is None or len(df) == 0:
        return pd.DataFrame()
    df = df.copy()
    # Flatten yfinance MultiIndex columns (field, ticker) -> field
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    rename = {}
    for c in df.columns:
        key = str(c).strip().lower()
        if key in _FIELD_MAP:
            rename[c] = _FIELD_MAP[key]
    df = df.rename(columns=rename)
    # yfinance (auto_adjust=False) returns both "Adj Close" and "Close"; both map
    # to "Close", producing duplicate columns. Keep the last (raw Close, matching
    # the FDR primary provider) so each field stays a Series, not a 2-col frame.
    df = df.loc[:, ~df.columns.duplicated(keep="last")]
    keep = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in df.columns]
    if "Close" not in keep:
        return pd.DataFrame()
    df = df[keep].copy()
    df.index = pd.to_datetime(df.index)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    for c in keep:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["Close"])
    return df


class PriceProvider(ABC):
    name: str = "base"

    @abstractmethod
    def fetch_ohlcv(self, t: TickerInfo, start: date, end: date) -> OHLCVResult:
        ...


class FundamentalsProvider(ABC):
    name: str = "base"

    @abstractmethod
    def fetch_financials(self, t: TickerInfo) -> FinancialsResult:
        ...
