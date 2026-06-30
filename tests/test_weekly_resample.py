"""Tests for daily->weekly resampling and lookback slicing."""
import numpy as np
import pandas as pd

from core.prices import slice_lookback, to_weekly


def _daily(n=260, end="2026-06-30"):
    idx = pd.bdate_range(end=pd.Timestamp(end), periods=n)
    base = np.linspace(100, 200, n)
    return pd.DataFrame(
        {"Open": base, "High": base * 1.02, "Low": base * 0.98,
         "Close": base, "Volume": np.full(n, 1_000_000.0)},
        index=idx,
    )


def test_to_weekly_aggregates_ohlcv():
    daily = _daily()
    weekly = to_weekly(daily)
    assert not weekly.empty
    assert list(weekly.columns) == ["Open", "High", "Low", "Close", "Volume"]
    # roughly one bar per week of ~52 weeks of business days
    assert 45 <= len(weekly) <= 56
    # weekly high >= weekly close, low <= close (sanity)
    assert (weekly["High"] >= weekly["Close"]).all()
    assert (weekly["Low"] <= weekly["Close"]).all()


def test_to_weekly_first_open_last_close():
    daily = _daily()
    weekly = to_weekly(daily)
    # the very last weekly close equals the last daily close
    assert weekly["Close"].iloc[-1] == daily["Close"].iloc[-1]
    # weekly volume is the sum (>= a single day's volume)
    assert weekly["Volume"].iloc[0] >= 1_000_000.0


def test_to_weekly_empty():
    assert to_weekly(pd.DataFrame()).empty


def test_slice_lookback_trims():
    daily = _daily()
    six = slice_lookback(daily, 6)
    assert six.index.min() >= daily.index.max() - pd.DateOffset(months=6)
    assert len(six) < len(daily)
