"""Sector strength + cross-session duplicate / timeline analysis of the universe.

- `sector_strength(session_id, days)` — recent price gain aggregated by sector.
- `duplicate_info(session_id)` — securities in a session that first appeared in an
  OLDER session (used to mark duplicates and exclude them from Chart Review).
- `sector_timeline(bucket)` — sector composition + added/removed tickers over
  day / week / month buckets of screening dates.

All price reads use the cached OHLCV (offline-safe); a security with no cache
simply has no return.
"""
from __future__ import annotations

import datetime as dt
from collections import Counter

from core.db import repo

# Recent-return windows (calendar days) offered in the UI.
WINDOW_DAYS = {"1주": 7, "1개월": 30, "3개월": 90}


# --- sector resolution (auto-lookup; network, offline-safe) ------------------
# yfinance gives complete, consistent (English/GICS-style) sectors for BOTH KR
# (via the .KS/.KQ symbol) and US, so a "Technology" bucket spans Samsung + Apple.
# FDR's KRX-DESC listing was rejected: its Sector column is NaN for many majors
# (e.g. 005930), which would mix Korean + English labels and break grouping.
def resolve_sector(code: str, market: str, yf_symbol: str | None = None) -> str | None:
    """Look up a stock's sector via yfinance. None on failure (offline-safe)."""
    try:
        import yfinance as yf  # lazy so tests stay offline

        info = yf.Ticker(yf_symbol or code).info
        s = info.get("sector")
        return str(s).strip() if s else None
    except Exception:  # noqa: BLE001 - best-effort, never crash the caller
        return None


def fill_session_sectors(session_id: int, progress_cb=None) -> tuple[int, int]:
    """Resolve sectors for a session's candidates that lack one. (filled, attempted)."""
    todo = [c for c in repo.list_candidates(session_id) if not (c.get("sector") or "").strip()]
    filled = 0
    for i, c in enumerate(todo):
        sec = resolve_sector(c["code"], c.get("market"), c.get("yf_symbol"))
        if sec:
            repo.update_security_sector(c["security_id"], sec)
            filled += 1
        if progress_cb:
            progress_cb(i + 1, len(todo), c["code"], sec or "미확인")
    return filled, len(todo)


def backfill_sectors(only_missing: bool = True, progress_cb=None) -> tuple[int, int]:
    """Fill `securities.sector` by auto-lookup. Returns (filled, attempted)."""
    secs = repo.list_securities()
    todo = [s for s in secs if not (s.get("sector") or "").strip()] if only_missing else secs
    filled = 0
    for i, s in enumerate(todo):
        sec = resolve_sector(s["code"], s.get("market"), s.get("yf_symbol"))
        if sec:
            repo.update_security_sector(s["id"], sec)
            filled += 1
        if progress_cb:
            progress_cb(i + 1, len(todo), s["code"], sec or "미확인")
    return filled, len(todo)


# --- recent return -----------------------------------------------------------
def recent_return(security_id: int, days: int) -> float | None:
    """% change from the close ~`days` calendar days ago to the latest close."""
    latest = repo.latest_close(security_id)
    if not latest or not latest[1]:
        return None
    latest_date, latest_price = latest
    try:
        base = (dt.date.fromisoformat(latest_date) - dt.timedelta(days=days)).isoformat()
    except (TypeError, ValueError):
        return None
    prior = repo.close_on_or_before(security_id, base)
    if not prior or not prior[1]:
        return None
    return (latest_price / prior[1] - 1) * 100


# --- sector strength ---------------------------------------------------------
def sector_strength(session_id: int, days: int) -> list[dict]:
    """Per-sector aggregates for a session's universe, sorted strong→weak."""
    groups: dict[str, list[tuple[dict, float | None]]] = {}
    for c in repo.list_candidates(session_id):
        sec = c.get("sector") or "미분류"
        groups.setdefault(sec, []).append((c, recent_return(c["security_id"], days)))

    out: list[dict] = []
    for sec, items in groups.items():
        rets = [r for _, r in items if r is not None]
        ranked = sorted([(c, r) for c, r in items if r is not None],
                        key=lambda x: x[1], reverse=True)
        out.append({
            "sector": sec,
            "n": len(items),
            "n_priced": len(rets),
            "avg_return": (sum(rets) / len(rets)) if rets else None,
            "max_return": max(rets) if rets else None,
            "min_return": min(rets) if rets else None,
            "top": [c["code"] for c, _ in ranked[:3]],
        })
    out.sort(key=lambda d: (d["avg_return"] is None, -(d["avg_return"] or 0)))
    return out


# --- cross-session duplicates ------------------------------------------------
def duplicate_info(session_id: int) -> dict[int, dict]:
    """{security_id: {session_label, screening_date}} for securities in
    `session_id` that FIRST appeared in an older session (smaller session id)."""
    allc = repo.list_all_candidates()
    first: dict[int, dict] = {}
    for c in sorted(allc, key=lambda x: x["session_id"]):
        first.setdefault(c["security_id"], c)  # smallest session_id wins
    out: dict[int, dict] = {}
    for c in allc:
        if c["session_id"] != session_id:
            continue
        f = first.get(c["security_id"])
        if f and f["session_id"] < session_id:
            out[c["security_id"]] = {
                "session_label": f.get("session_label"),
                "screening_date": f.get("screening_date"),
            }
    return out


def duplicate_security_ids(session_id: int) -> set[int]:
    return set(duplicate_info(session_id).keys())


# --- timeline (day / week / month) -------------------------------------------
def _bucket_key(date_iso: str | None, bucket: str) -> str:
    try:
        d = dt.date.fromisoformat(date_iso)
    except (TypeError, ValueError):
        return date_iso or "?"
    if bucket == "week":
        y, w, _ = d.isocalendar()
        return f"{y}-W{w:02d}"
    if bucket == "month":
        return f"{d.year}-{d.month:02d}"
    return d.isoformat()


def sector_timeline(bucket: str = "day") -> list[dict]:
    """Per-bucket sector composition + tickers added/removed vs the prior bucket."""
    allc = repo.list_all_candidates()
    buckets: dict[str, dict[str, str]] = {}  # key -> {code: sector}
    for c in allc:
        key = _bucket_key(c.get("screening_date"), bucket)
        buckets.setdefault(key, {})[c["code"]] = c.get("sector") or "미분류"

    rows: list[dict] = []
    prev: set[str] | None = None
    for key in sorted(buckets):
        code_sector = buckets[key]
        codes = set(code_sector)
        rows.append({
            "bucket": key,
            "n_codes": len(codes),
            "sectors": dict(Counter(code_sector.values())),
            "added": sorted(codes - prev) if prev is not None else [],
            "removed": sorted(prev - codes) if prev is not None else [],
        })
        prev = codes
    return rows
