"""Cached OHLCV access + weekly resampling.

``get_or_fetch`` is the single entry point: it returns the daily history for a
security over the desired lookback window, fetching only the missing head/tail
from the provider chain and caching everything in SQLite.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

import config
from core.db import repo
from core.providers.registry import fetch_ohlcv_with_fallback
from core.tickers import TickerInfo

_OVERLAP = timedelta(days=4)  # small overlap so incremental fetches stay contiguous


def _fetch_and_store(security_id: int, ticker: TickerInfo, start: date, end: date) -> int:
    res = fetch_ohlcv_with_fallback(ticker, start, end)
    return repo.bulk_upsert_ohlcv(security_id, res.df, res.source)


def get_or_fetch(
    security_id: int,
    ticker: TickerInfo,
    lookback_days: int | None = None,
    end: date | None = None,
    force: bool = False,
) -> pd.DataFrame:
    """Return cached daily OHLCV for ``[end - lookback, end]``, fetching gaps."""
    end = end or date.today()
    lookback = lookback_days or config.PRICE_LOOKBACK_DAYS
    start = end - timedelta(days=lookback)

    max_c = repo.max_ohlcv_date(security_id)
    min_c = repo.min_ohlcv_date(security_id)

    if force or max_c is None:
        # No cache yet (or forced): let fetch errors propagate so the caller
        # (ingest) can record the per-ticker failure.
        _fetch_and_store(security_id, ticker, start, end)
    else:
        # We already have cached history — refresh best-effort but never break
        # reads if the network/provider is unavailable.
        max_d = pd.to_datetime(max_c).date()
        min_d = pd.to_datetime(min_c).date()
        try:
            if max_d < end:  # fetch the recent tail
                _fetch_and_store(security_id, ticker, max_d - _OVERLAP, end)
            if min_d > start:  # backfill older history if the window grew
                _fetch_and_store(security_id, ticker, start, min_d + _OVERLAP)
        except Exception:
            pass

    return repo.get_ohlcv(security_id, start.isoformat(), end.isoformat())


_OHLCV_AGG = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}


def _resample(daily: pd.DataFrame, rule: str) -> pd.DataFrame:
    if daily is None or daily.empty:
        return pd.DataFrame()
    cols = [c for c in _OHLCV_AGG if c in daily.columns]
    out = daily.resample(rule).agg({c: _OHLCV_AGG[c] for c in cols})
    return out.dropna(subset=["Close"])


def to_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    """Resample daily OHLCV to weekly candles (week ending Friday)."""
    return _resample(daily, "W-FRI")


def to_monthly(daily: pd.DataFrame) -> pd.DataFrame:
    """Resample daily OHLCV to monthly candles (calendar month end)."""
    return _resample(daily, "ME")


def slice_lookback(df: pd.DataFrame, months: int) -> pd.DataFrame:
    """Return only the trailing ``months`` of a (daily or weekly) frame."""
    if df is None or df.empty:
        return df
    cutoff = df.index.max() - pd.DateOffset(months=months)
    return df[df.index >= cutoff]
