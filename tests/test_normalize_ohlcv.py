"""Tests for provider OHLCV normalisation (yfinance MultiIndex + Adj Close)."""
import numpy as np
import pandas as pd

from core.providers.base import normalize_ohlcv


def _yf_frame(n=10, ticker="ALAB"):
    """Mimic yfinance.download output: MultiIndex (field, ticker), incl. Adj Close."""
    idx = pd.bdate_range(end=pd.Timestamp("2026-06-30"), periods=n)
    base = np.linspace(100, 120, n)
    fields = {
        "Adj Close": base * 0.9,   # adjusted differs from raw close
        "Close": base,
        "High": base * 1.02,
        "Low": base * 0.98,
        "Open": base,
        "Volume": np.full(n, 1_000_000.0),
    }
    cols = pd.MultiIndex.from_tuples([(f, ticker) for f in fields])
    return pd.DataFrame(np.column_stack(list(fields.values())), index=idx, columns=cols)


def test_normalize_yfinance_multiindex_with_adj_close():
    """Adj Close + Close must not collide into a duplicate Close column."""
    out = normalize_ohlcv(_yf_frame())
    assert list(out.columns) == ["Open", "High", "Low", "Close", "Volume"]
    # Exactly one Close column — Close must be a Series, not a 2-col frame.
    assert (out.columns == "Close").sum() == 1
    assert isinstance(out["Close"], pd.Series)
    assert out["Close"].notna().all()


def test_normalize_uses_raw_close_not_adjusted():
    """Raw Close is kept (consistent with the FDR primary provider)."""
    frame = _yf_frame(n=5)
    out = normalize_ohlcv(frame)
    raw_close = frame[("Close", "ALAB")].to_numpy()
    assert np.allclose(out["Close"].to_numpy(), raw_close)


def test_normalize_adj_close_only_maps_to_close():
    """A frame with only Adj Close still yields a Close column."""
    idx = pd.bdate_range(end=pd.Timestamp("2026-06-30"), periods=5)
    df = pd.DataFrame(
        {"Open": 1.0, "High": 1.0, "Low": 1.0, "Adj Close": 2.0, "Volume": 10.0},
        index=idx,
    )
    out = normalize_ohlcv(df)
    assert "Close" in out.columns
    assert (out["Close"] == 2.0).all()


def test_normalize_empty():
    assert normalize_ohlcv(pd.DataFrame()).empty
    assert normalize_ohlcv(None).empty
