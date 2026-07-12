"""Universe ingestion: CSV -> securities -> screening session -> price fetch.

The CSV only needs a ticker column (and optionally a name). Everything else —
canonical code, market, prices, price-at-screening — is derived/fetched here.

Supported inputs include plain ``ticker,name`` files and Korean brokerage
HTS exports, which arrive CP949-encoded with a ``Version=1.0`` preamble line
before the header and ticker values prefixed with an apostrophe (``'BDL``)
to stop Excel from mangling them.
"""
from __future__ import annotations

import io
from typing import Callable, Iterable, Optional

import pandas as pd

from core.db import repo
from core.tickers import Market, lookup_kr_name, normalize

_TICKER_HEADERS = ("ticker", "code", "symbol", "종목코드", "코드", "종목",
                   "ticker_code", "단축코드", "코드번호", "종목번호")
_NAME_HEADERS = ("name", "종목명", "회사명", "company", "이름", "기업명")
_SECTOR_HEADERS = ("업종", "섹터", "업종명", "산업", "sector", "industry")
_HEADER_SCAN_LINES = 10  # HTS exports put junk (Version=...) before the header

ProgressCb = Optional[Callable[[int, int, str, str], None]]


def _read_bytes(file) -> bytes:
    if hasattr(file, "read"):
        data = file.read()
        return data if isinstance(data, bytes) else str(data).encode("utf-8")
    with open(file, "rb") as f:
        return f.read()


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("latin-1")  # never raises


def _clean_cell(value) -> str:
    """Strip whitespace plus Excel-guard apostrophes/quotes around a cell."""
    return str(value).strip().strip("'\"").strip()


def _find_header_line(lines: list[str]) -> Optional[int]:
    """Index of the first line whose cells contain a known ticker header."""
    for i, line in enumerate(lines[:_HEADER_SCAN_LINES]):
        cells = {_clean_cell(c).lower() for c in line.split(",")}
        if cells & set(_TICKER_HEADERS):
            return i
    return None


def _detect_cols(df):
    """(ticker, name, sector) column labels from a headered DataFrame."""
    lower = {str(c).strip().lower(): c for c in df.columns}
    return (
        next((lower[h] for h in _TICKER_HEADERS if h in lower), None),
        next((lower[h] for h in _NAME_HEADERS if h in lower), None),
        next((lower[h] for h in _SECTOR_HEADERS if h in lower), None),
    )


def _build_rows(df, tcol, ncol, scol) -> list[tuple[str, Optional[str], Optional[str]]]:
    out: list[tuple[str, Optional[str], Optional[str]]] = []
    if tcol is None:
        return out
    for _, row in df.iterrows():
        ticker = _clean_cell(row[tcol])
        # skip blanks, stray header repeats and preamble junk like "Version=1.0"
        if not ticker or "=" in ticker or ticker.lower() in _TICKER_HEADERS:
            continue
        name = _clean_cell(row[ncol]) if ncol is not None else ""
        sector = _clean_cell(row[scol]) if scol is not None else ""
        out.append((ticker, name or None, sector or None))
    return out


def parse_universe_csv(file) -> list[tuple[str, Optional[str], Optional[str]]]:
    """Return [(ticker, name|None, sector|None), ...] from a CSV or file path.

    The sector (업종) column of Kiwoom/HTS exports is captured when present."""
    text = _decode(_read_bytes(file))
    lines = text.splitlines()
    header_idx = _find_header_line(lines)

    if header_idx is not None:
        df = pd.read_csv(io.StringIO("\n".join(lines[header_idx:])), dtype=str).fillna("")
        tcol, ncol, scol = _detect_cols(df)
    else:
        # No recognised header — treat the file as headerless positional data,
        # skipping any preamble lines that hold no comma-separated fields.
        body = [ln for ln in lines if "," in ln]
        df = pd.read_csv(io.StringIO("\n".join(body)), dtype=str, header=None).fillna("")
        tcol = df.columns[0]
        ncol = df.columns[1] if df.shape[1] > 1 else None
        scol = None
    return _build_rows(df, tcol, ncol, scol)


def _rows_from_excel(raw) -> list[tuple[str, Optional[str], Optional[str]]]:
    """Rows from an Excel sheet read with header=None, tolerating a title/preamble
    row above the real header (common in broker exports)."""
    hdr = None
    for i in range(min(_HEADER_SCAN_LINES, len(raw))):
        cells = {_clean_cell(c).lower() for c in raw.iloc[i].tolist()}
        if cells & set(_TICKER_HEADERS):
            hdr = i
            break
    if hdr is None:
        # No recognised ticker header — return nothing (the UI warns), rather than
        # mis-reading a rank/price column as tickers.
        return []
    df = raw.iloc[hdr + 1:].copy()
    df.columns = [_clean_cell(c) for c in raw.iloc[hdr].tolist()]
    return _build_rows(df, *_detect_cols(df))


def parse_universe_file(file, filename: str = "") -> list[tuple[str, Optional[str], Optional[str]]]:
    """Parse a universe CSV **or** Excel (.xlsx/.xls) into (ticker, name, sector) rows."""
    name = (filename or getattr(file, "name", "") or "").lower()
    if name.endswith((".xlsx", ".xls")):
        raw = pd.read_excel(io.BytesIO(_read_bytes(file)), dtype=str, header=None).fillna("")
        return _rows_from_excel(raw)
    return parse_universe_csv(file)


def ingest_universe(
    rows: Iterable[tuple],  # (ticker, name|None[, sector|None])
    label: str,
    screening_date: str,
    source_csv: Optional[str] = None,
    progress_cb: ProgressCb = None,
) -> tuple[int, list[dict]]:
    """Create a screening session and fetch prices for every ticker.

    Returns ``(session_id, results)`` where each result records the per-ticker
    fetch status (so the UI can report partial failures without crashing).
    """
    rows = list(rows)
    session_id = repo.create_session(label, screening_date, source_csv)
    results: list[dict] = []
    total = len(rows)

    # Import here so the price chain (FDR/yfinance) loads only when ingesting.
    from core import prices

    for i, row in enumerate(rows):
        raw = row[0]
        name = row[1] if len(row) > 1 else None
        sector = row[2] if len(row) > 2 else None
        t = normalize(raw)
        display_name = name
        if not display_name and t.market is Market.KR:
            display_name = lookup_kr_name(t.code)
        display_name = display_name or t.code

        # Sector comes from the CSV (업종) if present; otherwise it's filled later
        # via the '업종 자동 채우기' button (yfinance) — kept out of ingest to stay fast.
        sid = repo.upsert_security(t.code, display_name, t.market.value, t.yf_symbol,
                                   sector or None)
        cid = repo.add_candidate(session_id, sid)

        status = "ok"
        try:
            prices.get_or_fetch(sid, t)
            anchor = repo.close_on_or_before(sid, screening_date)
            if anchor:
                repo.set_candidate_price(cid, anchor[1], anchor[0])
            else:
                status = "no_price_at_screening"
        except Exception as e:  # noqa: BLE001 - record and continue
            status = f"error: {type(e).__name__}: {e}"

        results.append({"code": t.code, "name": display_name, "market": t.market.value,
                        "candidate_id": cid, "status": status})
        if progress_cb:
            progress_cb(i + 1, total, t.code, status)

    return session_id, results
