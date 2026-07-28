"""Ticker normalisation and market detection for KR + US securities.

Korean tickers are 6-digit codes (e.g. ``005930``); US tickers are alphabetic
symbols (e.g. ``AAPL``). ``normalize`` is pure/offline — it never touches the
network — so the canonical code, market and provider symbols are always
available. The ``.KS`` (KOSPI) vs ``.KQ`` (KOSDAQ) suffix needed by yfinance is
refined lazily via a cached KRX listing lookup in ``refine_kr_yf_symbol``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import Enum

_KR_CODE_RE = re.compile(r"^\d{1,6}$")
# Kiwoom HTS exports Korean codes with a type/market prefix: A005930 (stock),
# KP005930 / KQ035720 (full code with exchange). Strip these before detection.
_KR_PREFIXED_RE = re.compile(r"^(?:A|KP|KQ)(\d{6})$", re.IGNORECASE)
_KR_SUFFIXES = (".KS", ".KQ")


class Market(str, Enum):
    KR = "KR"
    US = "US"


@dataclass(frozen=True)
class TickerInfo:
    raw: str          # exactly as the user typed it
    code: str         # canonical: "005930" or "AAPL"
    market: Market
    fdr_symbol: str   # symbol for FinanceDataReader
    yf_symbol: str    # symbol for yfinance ("005930.KS" / "AAPL")


def detect_market(raw: str) -> Market:
    """6-digit (or shorter, zero-paddable) numeric code -> KR, else US."""
    s = str(raw).strip().strip("'\"").strip().upper()
    if s.endswith(_KR_SUFFIXES):
        return Market.KR
    if _KR_CODE_RE.match(s) or _KR_PREFIXED_RE.match(s):
        return Market.KR
    return Market.US


def normalize(raw: str) -> TickerInfo:
    """Return canonical ticker info. Pure function — no network access."""
    # Strip whitespace plus Excel-guard apostrophes/quotes (HTS exports emit 'BDL)
    s = str(raw).strip().strip("'\"").strip()
    upper = s.upper()

    # Already-suffixed Korean symbol (e.g. "005930.KS")
    if upper.endswith(_KR_SUFFIXES):
        suffix = upper[-3:]
        code = upper[:-3].zfill(6)
        return TickerInfo(raw=raw, code=code, market=Market.KR,
                          fdr_symbol=code, yf_symbol=f"{code}{suffix}")

    # Kiwoom-prefixed Korean code (A005930 / KP005930 / KQ035720)
    m = _KR_PREFIXED_RE.match(upper)
    if m:
        code = m.group(1)
        suffix = ".KQ" if upper.startswith("KQ") else ".KS"
        return TickerInfo(raw=raw, code=code, market=Market.KR,
                          fdr_symbol=code, yf_symbol=f"{code}{suffix}")

    market = detect_market(s)
    if market is Market.KR:
        code = upper.zfill(6)  # restore leading zeros lost by spreadsheets
        return TickerInfo(raw=raw, code=code, market=Market.KR,
                          fdr_symbol=code, yf_symbol=f"{code}.KS")

    # US: uppercase, strip; yfinance uses '-' where some sources use '.'
    code = upper
    yf = code.replace(".", "-")
    return TickerInfo(raw=raw, code=code, market=Market.US,
                      fdr_symbol=code, yf_symbol=yf)


# Listing fetches are memoised manually (not lru_cache) so that FAILURES are
# also remembered: lru_cache does not cache exceptions, and without negative
# caching an offline session re-attempts the slow network call for every
# single Korean ticker, freezing the UI.
_LISTING_TTL_FAIL = 600.0  # retry a failed listing fetch after 10 minutes
_listing_cache: dict[str, tuple[object, float]] = {}


def _cached_listing(name: str):
    """Return the FDR listing ``name`` (or None on failure, cached briefly)."""
    import time

    hit = _listing_cache.get(name)
    if hit is not None:
        value, ts = hit
        if value is not None or (time.monotonic() - ts) < _LISTING_TTL_FAIL:
            return value
    value = None
    try:
        import FinanceDataReader as fdr  # imported lazily so tests stay offline

        value = fdr.StockListing(name)
    except Exception:
        value = None
    _listing_cache[name] = (value, time.monotonic())
    return value


def _krx_listing():
    """KRX listing (code -> market segment). Cached; touches the network once."""
    listing = _cached_listing("KRX")
    if listing is None:
        raise RuntimeError("KRX listing unavailable")
    return listing


def refine_kr_yf_symbol(info: TickerInfo) -> TickerInfo:
    """Resolve .KS vs .KQ for a KR ticker using the cached KRX listing.

    Falls back to the default (.KS) on any error so callers never crash.
    """
    if info.market is not Market.KR:
        return info
    try:
        listing = _krx_listing()
        col = "Code" if "Code" in listing.columns else listing.columns[0]
        row = listing[listing[col].astype(str).str.zfill(6) == info.code]
        if not row.empty and "Market" in listing.columns:
            mkt = str(row.iloc[0]["Market"]).upper()
            suffix = ".KQ" if "KOSDAQ" in mkt else ".KS"
            return replace(info, yf_symbol=f"{info.code}{suffix}")
    except Exception:
        pass
    return info


def lookup_kr_name(code: str) -> str | None:
    """Best-effort Korean company name from the KRX listing (None on failure)."""
    try:
        listing = _krx_listing()
        col = "Code" if "Code" in listing.columns else listing.columns[0]
        name_col = "Name" if "Name" in listing.columns else None
        if name_col is None:
            return None
        row = listing[listing[col].astype(str).str.zfill(6) == str(code).zfill(6)]
        if not row.empty:
            return str(row.iloc[0][name_col])
    except Exception:
        pass
    return None


def _krx_desc_listing():
    """KRX descriptive listing (has Sector/Industry columns). Cached, network-once."""
    listing = _cached_listing("KRX-DESC")
    if listing is None:
        raise RuntimeError("KRX-DESC listing unavailable")
    return listing


def lookup_kr_sector(code: str) -> str | None:
    """Best-effort sector for a Korean code from KRX listings (None on failure)."""
    code6 = str(code).zfill(6)
    for loader in (_krx_listing, _krx_desc_listing):
        try:
            listing = loader()
            sec_col = next((c for c in ("Sector", "Industry") if c in listing.columns), None)
            if sec_col is None:
                continue
            col = next((c for c in ("Code", "Symbol") if c in listing.columns),
                       listing.columns[0])
            row = listing[listing[col].astype(str).str.zfill(6) == code6]
            if not row.empty:
                val = row.iloc[0][sec_col]
                if val is not None and str(val).strip() and str(val).lower() != "nan":
                    return str(val).strip()
        except Exception:
            continue
    return None
