"""Universe ingestion: CSV -> securities -> screening session -> price fetch.

The CSV only needs a ticker column (and optionally a name). Everything else —
canonical code, market, prices, price-at-screening — is derived/fetched here.
"""
from __future__ import annotations

import io
from typing import Callable, Iterable, Optional

import pandas as pd

from core.db import repo
from core.tickers import Market, lookup_kr_name, normalize

_TICKER_HEADERS = ("ticker", "code", "symbol", "종목코드", "코드", "종목", "ticker_code")
_NAME_HEADERS = ("name", "종목명", "회사명", "company", "이름", "기업명")

ProgressCb = Optional[Callable[[int, int, str, str], None]]


def _read_bytes(file) -> bytes:
    if hasattr(file, "read"):
        data = file.read()
        return data if isinstance(data, bytes) else str(data).encode("utf-8")
    with open(file, "rb") as f:
        return f.read()


def _read_csv(data: bytes, header) -> pd.DataFrame:
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return pd.read_csv(io.BytesIO(data), dtype=str, header=header, encoding=enc).fillna("")
        except (UnicodeDecodeError, UnicodeError):
            continue
    # last resort: latin-1 never raises
    return pd.read_csv(io.BytesIO(data), dtype=str, header=header, encoding="latin-1").fillna("")


def parse_universe_csv(file) -> list[tuple[str, Optional[str]]]:
    """Return [(ticker, name|None), ...] from an uploaded CSV or file path."""
    data = _read_bytes(file)
    df = _read_csv(data, header=0)

    lower = {str(c).strip().lower(): c for c in df.columns}
    tcol = next((lower[h] for h in _TICKER_HEADERS if h in lower), None)
    ncol = next((lower[h] for h in _NAME_HEADERS if h in lower), None)

    if tcol is None:
        # No recognised header — treat the file as headerless positional data.
        df = _read_csv(data, header=None)
        tcol = df.columns[0]
        ncol = df.columns[1] if df.shape[1] > 1 else None

    out: list[tuple[str, Optional[str]]] = []
    for _, row in df.iterrows():
        ticker = str(row[tcol]).strip()
        if not ticker or ticker.lower() in _TICKER_HEADERS:
            continue
        name = str(row[ncol]).strip() if ncol is not None else ""
        out.append((ticker, name or None))
    return out


def ingest_universe(
    rows: Iterable[tuple[str, Optional[str]]],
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

    for i, (raw, name) in enumerate(rows):
        t = normalize(raw)
        display_name = name
        if not display_name and t.market is Market.KR:
            display_name = lookup_kr_name(t.code)
        display_name = display_name or t.code

        sid = repo.upsert_security(t.code, display_name, t.market.value, t.yf_symbol)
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
