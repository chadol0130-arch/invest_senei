"""Shared universe-upload pipeline used by both the Upload page and the
'+ 새 날짜 추가' action in Chart Review: dedup vs prior sessions → ingest
(price fetch) → auto sector fill. Keeps the two entry points consistent.
"""
from __future__ import annotations

from core import ingest, screening, sectors
from core.tickers import normalize


def dedup_rows(rows: list[tuple]) -> tuple[list[tuple], int]:
    """Drop tickers already seen in ANY prior session. Returns (new_rows, removed)."""
    prior = screening.prior_candidate_codes()
    new_rows = [r for r in rows if normalize(r[0]).code not in prior]
    return new_rows, len(rows) - len(new_rows)


def commit_upload(new_rows, label, screening_date, source_csv=None,
                  price_cb=None, sector_cb=None):
    """Create a session for `new_rows`, fetch prices, then auto-fill sectors.
    Returns (session_id, results, sectors_filled, sectors_attempted)."""
    session_id, results = ingest.ingest_universe(
        new_rows, label, screening_date, source_csv, price_cb
    )
    filled, attempted = sectors.fill_session_sectors(session_id, sector_cb)
    return session_id, results, filled, attempted
