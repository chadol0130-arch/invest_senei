"""Typed CRUD helpers over the SQLite schema (one section per table).

Domain modules (ingest, screening, analysis, trades, performance, learning)
orchestrate these low-level helpers. All writes go through ``engine.begin()``
transactions; reads return plain dicts or pandas DataFrames.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable, Optional

import pandas as pd
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .engine import get_engine
from .schema import (
    agent_reports,
    coaching_reports,
    financials,
    imported_orders,
    macro_views,
    performance_snapshots,
    price_ohlcv,
    principles,
    qualitative_analysis,
    screening_candidates,
    screening_sessions,
    securities,
    trade_reviews,
    trades,
)


# --- small helpers -----------------------------------------------------------
def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today_iso() -> str:
    return date.today().isoformat()


def _f(v: Any) -> Optional[float]:
    """Coerce to float, mapping NaN/None/blank to None."""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return f


def _row_to_dict(row) -> dict:
    return dict(row._mapping)


def _rows_to_dicts(rows) -> list[dict]:
    return [dict(r._mapping) for r in rows]


# =============================================================================
# securities
# =============================================================================
def upsert_security(
    code: str, name: str | None, market: str, yf_symbol: str | None, sector: str | None = None
) -> int:
    eng = get_engine()
    stmt = sqlite_insert(securities).values(
        code=code, name=name, market=market, yf_symbol=yf_symbol,
        sector=sector, created_at=now_iso(),
    )
    # Keep existing name/sector if the new value is empty; always refresh symbol.
    stmt = stmt.on_conflict_do_update(
        index_elements=["code"],
        set_={
            "name": func.coalesce(stmt.excluded.name, securities.c.name),
            "market": stmt.excluded.market,
            "yf_symbol": stmt.excluded.yf_symbol,
            "sector": func.coalesce(stmt.excluded.sector, securities.c.sector),
        },
    )
    with eng.begin() as conn:
        conn.execute(stmt)
        sid = conn.execute(
            select(securities.c.id).where(securities.c.code == code)
        ).scalar_one()
    return int(sid)


def get_security(code: str) -> Optional[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(securities).where(securities.c.code == code)
        ).first()
    return _row_to_dict(row) if row else None


def get_security_by_id(security_id: int) -> Optional[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(securities).where(securities.c.id == security_id)
        ).first()
    return _row_to_dict(row) if row else None


def list_securities() -> list[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        rows = conn.execute(select(securities).order_by(securities.c.code)).fetchall()
    return _rows_to_dicts(rows)


def update_security_sector(security_id: int, sector: str | None) -> None:
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(
            update(securities).where(securities.c.id == security_id).values(sector=sector)
        )


# =============================================================================
# screening sessions
# =============================================================================
def create_session(
    label: str, screening_date: str, source_csv: str | None = None, notes: str | None = None
) -> int:
    eng = get_engine()
    with eng.begin() as conn:
        res = conn.execute(
            sqlite_insert(screening_sessions).values(
                label=label, screening_date=screening_date,
                source_csv=source_csv, notes=notes, created_at=now_iso(),
            )
        )
        return int(res.inserted_primary_key[0])


def get_session(session_id: int) -> Optional[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(screening_sessions).where(screening_sessions.c.id == session_id)
        ).first()
    return _row_to_dict(row) if row else None


def list_sessions() -> list[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        rows = conn.execute(
            select(screening_sessions).order_by(screening_sessions.c.id.desc())
        ).fetchall()
    return _rows_to_dicts(rows)


def latest_session() -> Optional[dict]:
    sessions = list_sessions()
    return sessions[0] if sessions else None


# =============================================================================
# screening candidates
# =============================================================================
def add_candidate(
    session_id: int,
    security_id: int,
    decision: str = "undecided",
    price_at_screening: float | None = None,
    price_date_actual: str | None = None,
) -> int:
    eng = get_engine()
    stmt = sqlite_insert(screening_candidates).values(
        session_id=session_id, security_id=security_id, decision=decision,
        price_at_screening=price_at_screening, price_date_actual=price_date_actual,
        decided_at=None,
    )
    stmt = stmt.on_conflict_do_nothing(index_elements=["session_id", "security_id"])
    with eng.begin() as conn:
        conn.execute(stmt)
        cid = conn.execute(
            select(screening_candidates.c.id).where(
                screening_candidates.c.session_id == session_id,
                screening_candidates.c.security_id == security_id,
            )
        ).scalar_one()
    return int(cid)


def set_decision(candidate_id: int, decision: str) -> None:
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(
            update(screening_candidates)
            .where(screening_candidates.c.id == candidate_id)
            .values(decision=decision, decided_at=now_iso())
        )


def set_candidate_price(
    candidate_id: int, price: float | None, price_date_actual: str | None
) -> None:
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(
            update(screening_candidates)
            .where(screening_candidates.c.id == candidate_id)
            .values(price_at_screening=price, price_date_actual=price_date_actual)
        )


def list_candidates(session_id: int) -> list[dict]:
    """Candidates for a session joined with their security info."""
    eng = get_engine()
    j = screening_candidates.join(
        securities, screening_candidates.c.security_id == securities.c.id
    )
    q = (
        select(
            screening_candidates.c.id.label("candidate_id"),
            screening_candidates.c.session_id,
            screening_candidates.c.security_id,
            screening_candidates.c.decision,
            screening_candidates.c.price_at_screening,
            screening_candidates.c.price_date_actual,
            securities.c.code,
            securities.c.name,
            securities.c.market,
            securities.c.yf_symbol,
            securities.c.sector,
        )
        .select_from(j)
        .where(screening_candidates.c.session_id == session_id)
        .order_by(securities.c.code)
    )
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


def list_all_candidates() -> list[dict]:
    """Every candidate across all sessions, joined with session + security info.
    Powers cross-session duplicate detection and the sector timeline."""
    eng = get_engine()
    j = screening_candidates.join(
        securities, screening_candidates.c.security_id == securities.c.id
    ).join(screening_sessions, screening_candidates.c.session_id == screening_sessions.c.id)
    q = (
        select(
            screening_candidates.c.id.label("candidate_id"),
            screening_candidates.c.session_id,
            screening_candidates.c.security_id,
            screening_candidates.c.decision,
            securities.c.code, securities.c.name, securities.c.market, securities.c.sector,
            screening_sessions.c.label.label("session_label"),
            screening_sessions.c.screening_date,
        )
        .select_from(j)
        .order_by(screening_candidates.c.session_id)
    )
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


def get_candidate(candidate_id: int) -> Optional[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(screening_candidates).where(
                screening_candidates.c.id == candidate_id
            )
        ).first()
    return _row_to_dict(row) if row else None


# =============================================================================
# price_ohlcv (daily cache)
# =============================================================================
_OHLCV_COLS = ("Open", "High", "Low", "Close", "Volume")


def bulk_upsert_ohlcv(security_id: int, df: pd.DataFrame, source: str) -> int:
    """Upsert a daily OHLCV frame (DatetimeIndex, columns Open/High/Low/Close/Volume)."""
    if df is None or df.empty:
        return 0
    records = []
    for idx, row in df.iterrows():
        try:
            d = pd.Timestamp(idx).date().isoformat()
        except Exception:
            d = str(idx)[:10]
        records.append(
            dict(
                security_id=security_id, date=d,
                open=_f(row.get("Open")), high=_f(row.get("High")),
                low=_f(row.get("Low")), close=_f(row.get("Close")),
                volume=_f(row.get("Volume")), source=source,
            )
        )
    if not records:
        return 0
    eng = get_engine()
    stmt = sqlite_insert(price_ohlcv).values(records)
    stmt = stmt.on_conflict_do_update(
        index_elements=["security_id", "date"],
        set_={
            "open": stmt.excluded.open, "high": stmt.excluded.high,
            "low": stmt.excluded.low, "close": stmt.excluded.close,
            "volume": stmt.excluded.volume, "source": stmt.excluded.source,
        },
    )
    with eng.begin() as conn:
        conn.execute(stmt)
    return len(records)


def get_ohlcv(
    security_id: int, start: str | None = None, end: str | None = None
) -> pd.DataFrame:
    """Return cached daily OHLCV as a DatetimeIndex frame (capitalised columns)."""
    eng = get_engine()
    q = (
        select(
            price_ohlcv.c.date, price_ohlcv.c.open, price_ohlcv.c.high,
            price_ohlcv.c.low, price_ohlcv.c.close, price_ohlcv.c.volume,
        )
        .where(price_ohlcv.c.security_id == security_id)
        .order_by(price_ohlcv.c.date)
    )
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    df = pd.DataFrame(rows, columns=["date", "Open", "High", "Low", "Close", "Volume"])
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()
    if start:
        df = df[df.index >= pd.to_datetime(start)]
    if end:
        df = df[df.index <= pd.to_datetime(end)]
    return df


def max_ohlcv_date(security_id: int) -> Optional[str]:
    eng = get_engine()
    with eng.connect() as conn:
        return conn.execute(
            select(func.max(price_ohlcv.c.date)).where(
                price_ohlcv.c.security_id == security_id
            )
        ).scalar()


def min_ohlcv_date(security_id: int) -> Optional[str]:
    eng = get_engine()
    with eng.connect() as conn:
        return conn.execute(
            select(func.min(price_ohlcv.c.date)).where(
                price_ohlcv.c.security_id == security_id
            )
        ).scalar()


def latest_close(security_id: int) -> Optional[tuple[str, float]]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(price_ohlcv.c.date, price_ohlcv.c.close)
            .where(price_ohlcv.c.security_id == security_id)
            .order_by(price_ohlcv.c.date.desc())
            .limit(1)
        ).first()
    return (row[0], row[1]) if row else None


def close_on_or_before(security_id: int, date_iso: str) -> Optional[tuple[str, float]]:
    """Most recent close on/before ``date_iso`` (nearest prior trading day)."""
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(price_ohlcv.c.date, price_ohlcv.c.close)
            .where(
                price_ohlcv.c.security_id == security_id,
                price_ohlcv.c.date <= date_iso,
            )
            .order_by(price_ohlcv.c.date.desc())
            .limit(1)
        ).first()
    return (row[0], row[1]) if row else None


# =============================================================================
# financials cache
# =============================================================================
def upsert_financials(security_id: int, rows: Iterable[dict], source: str) -> int:
    """Upsert tidy financial rows: keys period_end, period_type, revenue, operating_profit."""
    records = []
    fetched = now_iso()
    for r in rows:
        pe = r.get("period_end")
        pt = r.get("period_type")
        if not pe or not pt:
            continue
        records.append(
            dict(
                security_id=security_id, period_end=str(pe)[:10], period_type=str(pt),
                revenue=_f(r.get("revenue")), operating_profit=_f(r.get("operating_profit")),
                source=source, fetched_at=fetched,
            )
        )
    if not records:
        return 0
    eng = get_engine()
    stmt = sqlite_insert(financials).values(records)
    stmt = stmt.on_conflict_do_update(
        index_elements=["security_id", "period_end", "period_type"],
        set_={
            "revenue": stmt.excluded.revenue,
            "operating_profit": stmt.excluded.operating_profit,
            "source": stmt.excluded.source,
            "fetched_at": stmt.excluded.fetched_at,
        },
    )
    with eng.begin() as conn:
        conn.execute(stmt)
    return len(records)


def get_financials(security_id: int, period_type: str | None = None) -> pd.DataFrame:
    eng = get_engine()
    q = select(
        financials.c.period_end, financials.c.period_type,
        financials.c.revenue, financials.c.operating_profit,
        financials.c.source, financials.c.fetched_at,
    ).where(financials.c.security_id == security_id)
    if period_type:
        q = q.where(financials.c.period_type == period_type)
    q = q.order_by(financials.c.period_end)
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return pd.DataFrame(
        rows,
        columns=["period_end", "period_type", "revenue", "operating_profit", "source", "fetched_at"],
    )


def financials_fetched_at(security_id: int) -> Optional[str]:
    eng = get_engine()
    with eng.connect() as conn:
        return conn.execute(
            select(func.max(financials.c.fetched_at)).where(
                financials.c.security_id == security_id
            )
        ).scalar()


# =============================================================================
# qualitative analysis
# =============================================================================
def save_qualitative(
    security_id: int,
    session_id: int | None,
    business_desc: str = "",
    business_workflow: str = "",
    revenue_trend_note: str = "",
    profit_trend_note: str = "",
    rating: int | None = None,
) -> int:
    eng = get_engine()
    ts = now_iso()
    stmt = sqlite_insert(qualitative_analysis).values(
        security_id=security_id, session_id=session_id,
        business_desc=business_desc, business_workflow=business_workflow,
        revenue_trend_note=revenue_trend_note, profit_trend_note=profit_trend_note,
        rating=rating, created_at=ts, updated_at=ts,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["security_id", "session_id"],
        set_={
            "business_desc": stmt.excluded.business_desc,
            "business_workflow": stmt.excluded.business_workflow,
            "revenue_trend_note": stmt.excluded.revenue_trend_note,
            "profit_trend_note": stmt.excluded.profit_trend_note,
            "rating": stmt.excluded.rating,
            "updated_at": stmt.excluded.updated_at,
        },
    )
    with eng.begin() as conn:
        conn.execute(stmt)
        rid = conn.execute(
            select(qualitative_analysis.c.id).where(
                qualitative_analysis.c.security_id == security_id,
                qualitative_analysis.c.session_id.is_(session_id)
                if session_id is None
                else qualitative_analysis.c.session_id == session_id,
            )
        ).scalar_one()
    return int(rid)


def get_qualitative(security_id: int, session_id: int | None = None) -> Optional[dict]:
    eng = get_engine()
    q = select(qualitative_analysis).where(
        qualitative_analysis.c.security_id == security_id
    )
    q = q.where(
        qualitative_analysis.c.session_id.is_(None)
        if session_id is None
        else qualitative_analysis.c.session_id == session_id
    )
    with eng.connect() as conn:
        row = conn.execute(q).first()
    return _row_to_dict(row) if row else None


# =============================================================================
# macro views
# =============================================================================
def save_macro(
    security_id: int | None,
    session_id: int | None,
    thesis: str = "",
    rationale: str = "",
    regime_tag: str = "",
) -> int:
    eng = get_engine()
    ts = now_iso()
    stmt = sqlite_insert(macro_views).values(
        security_id=security_id, session_id=session_id,
        thesis=thesis, rationale=rationale, regime_tag=regime_tag,
        created_at=ts, updated_at=ts,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["security_id", "session_id"],
        set_={
            "thesis": stmt.excluded.thesis,
            "rationale": stmt.excluded.rationale,
            "regime_tag": stmt.excluded.regime_tag,
            "updated_at": stmt.excluded.updated_at,
        },
    )
    with eng.begin() as conn:
        conn.execute(stmt)
        rid = conn.execute(
            select(macro_views.c.id).where(
                (macro_views.c.security_id.is_(security_id)
                 if security_id is None else macro_views.c.security_id == security_id),
                (macro_views.c.session_id.is_(session_id)
                 if session_id is None else macro_views.c.session_id == session_id),
            )
        ).scalar_one()
    return int(rid)


def get_macro(security_id: int | None, session_id: int | None) -> Optional[dict]:
    eng = get_engine()
    q = select(macro_views).where(
        (macro_views.c.security_id.is_(None)
         if security_id is None else macro_views.c.security_id == security_id),
        (macro_views.c.session_id.is_(None)
         if session_id is None else macro_views.c.session_id == session_id),
    )
    with eng.connect() as conn:
        row = conn.execute(q).first()
    return _row_to_dict(row) if row else None


def list_macro(session_id: int | None = None) -> list[dict]:
    eng = get_engine()
    q = select(macro_views)
    if session_id is not None:
        q = q.where(macro_views.c.session_id == session_id)
    q = q.order_by(macro_views.c.id.desc())
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


# =============================================================================
# trades
# =============================================================================
def insert_trade(
    security_id: int,
    entry_date: str,
    entry_price: float,
    qty: float | None,
    thesis: str | None,
    stop_price: float | None,
    target_price: float | None,
    session_id: int | None = None,
) -> int:
    eng = get_engine()
    with eng.begin() as conn:
        res = conn.execute(
            sqlite_insert(trades).values(
                security_id=security_id, session_id=session_id,
                entry_date=entry_date, entry_price=entry_price, qty=qty,
                thesis=thesis, stop_price=stop_price, target_price=target_price,
                status="open", created_at=now_iso(),
            )
        )
        return int(res.inserted_primary_key[0])


def close_trade(
    trade_id: int, exit_date: str, exit_price: float, realized_pct: float | None
) -> None:
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(
            update(trades)
            .where(trades.c.id == trade_id)
            .values(
                exit_date=exit_date, exit_price=exit_price,
                status="closed", realized_pct=realized_pct,
            )
        )


_TRADE_UPDATABLE = {
    "entry_date", "entry_price", "qty", "thesis", "stop_price", "target_price",
    "exit_date", "exit_price", "status", "realized_pct", "session_id",
}


def update_trade(trade_id: int, **fields) -> None:
    """Update arbitrary trade columns (whitelisted). No-op if nothing valid."""
    vals = {k: v for k, v in fields.items() if k in _TRADE_UPDATABLE}
    if not vals:
        return
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(update(trades).where(trades.c.id == trade_id).values(**vals))


def delete_trade(trade_id: int) -> None:
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(delete(trades).where(trades.c.id == trade_id))


def is_order_imported(source: str, order_id: str) -> bool:
    """True if this external order was already synced (dedup for re-runs)."""
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(imported_orders.c.order_id).where(
                (imported_orders.c.source == source)
                & (imported_orders.c.order_id == str(order_id))
            )
        ).first()
    return row is not None


def mark_order_imported(source: str, order_id: str, trade_id: int | None) -> None:
    eng = get_engine()
    stmt = sqlite_insert(imported_orders).values(
        source=source, order_id=str(order_id), trade_id=trade_id, imported_at=now_iso(),
    ).on_conflict_do_nothing(index_elements=["source", "order_id"])
    with eng.begin() as conn:
        conn.execute(stmt)


def get_trade(trade_id: int) -> Optional[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(select(trades).where(trades.c.id == trade_id)).first()
    return _row_to_dict(row) if row else None


def list_trades(status: str | None = None) -> list[dict]:
    """Trades joined with security code/name/market."""
    eng = get_engine()
    j = trades.join(securities, trades.c.security_id == securities.c.id)
    q = select(
        trades.c.id.label("trade_id"), trades.c.security_id, trades.c.session_id,
        trades.c.entry_date, trades.c.entry_price, trades.c.qty, trades.c.thesis,
        trades.c.stop_price, trades.c.target_price, trades.c.exit_date,
        trades.c.exit_price, trades.c.status, trades.c.realized_pct,
        securities.c.code, securities.c.name, securities.c.market, securities.c.sector,
    ).select_from(j)
    if status:
        q = q.where(trades.c.status == status)
    q = q.order_by(trades.c.entry_date.desc())
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


def trades_for_security(security_id: int) -> list[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        rows = conn.execute(
            select(trades)
            .where(trades.c.security_id == security_id)
            .order_by(trades.c.entry_date.desc())
        ).fetchall()
    return _rows_to_dicts(rows)


def trades_by_sector(sector: str) -> list[dict]:
    """Closed/open trades for all securities sharing a (non-empty) sector."""
    eng = get_engine()
    j = trades.join(securities, trades.c.security_id == securities.c.id)
    q = (
        select(
            trades.c.id.label("trade_id"), trades.c.security_id,
            trades.c.entry_date, trades.c.entry_price, trades.c.exit_date,
            trades.c.exit_price, trades.c.status, trades.c.realized_pct,
            securities.c.code, securities.c.name, securities.c.sector,
        )
        .select_from(j)
        .where(securities.c.sector == sector)
        .order_by(trades.c.entry_date.desc())
    )
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


def qualitative_for_security(security_id: int) -> list[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        rows = conn.execute(
            select(qualitative_analysis)
            .where(qualitative_analysis.c.security_id == security_id)
            .order_by(qualitative_analysis.c.updated_at.desc())
        ).fetchall()
    return _rows_to_dicts(rows)


# =============================================================================
# trade reviews
# =============================================================================
def add_review(
    trade_id: int,
    outcome_note: str = "",
    what_worked: str = "",
    what_failed: str = "",
    lesson: str = "",
    tags: str = "",
) -> int:
    eng = get_engine()
    with eng.begin() as conn:
        res = conn.execute(
            sqlite_insert(trade_reviews).values(
                trade_id=trade_id, outcome_note=outcome_note,
                what_worked=what_worked, what_failed=what_failed,
                lesson=lesson, tags=tags, created_at=now_iso(),
            )
        )
        return int(res.inserted_primary_key[0])


def reviews_for_trade(trade_id: int) -> list[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        rows = conn.execute(
            select(trade_reviews)
            .where(trade_reviews.c.trade_id == trade_id)
            .order_by(trade_reviews.c.id.desc())
        ).fetchall()
    return _rows_to_dicts(rows)


def list_reviews() -> list[dict]:
    """All reviews joined with their trade's security code/name."""
    eng = get_engine()
    j = trade_reviews.join(trades, trade_reviews.c.trade_id == trades.c.id).join(
        securities, trades.c.security_id == securities.c.id
    )
    q = select(
        trade_reviews.c.id, trade_reviews.c.trade_id, trade_reviews.c.outcome_note,
        trade_reviews.c.what_worked, trade_reviews.c.what_failed,
        trade_reviews.c.lesson, trade_reviews.c.tags, trade_reviews.c.created_at,
        trades.c.realized_pct, securities.c.code, securities.c.name, securities.c.sector,
    ).select_from(j).order_by(trade_reviews.c.id.desc())
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


# =============================================================================
# principles
# =============================================================================
def add_principle(text: str, category: str = "entry", sort_order: int = 0) -> int:
    eng = get_engine()
    with eng.begin() as conn:
        res = conn.execute(
            sqlite_insert(principles).values(
                text=text, category=category, active=1,
                sort_order=sort_order, created_at=now_iso(),
            )
        )
        return int(res.inserted_primary_key[0])


def add_coaching_report(persona: str, model: str | None, report_md: str,
                        n_trades: int | None) -> int:
    eng = get_engine()
    with eng.begin() as conn:
        res = conn.execute(
            sqlite_insert(coaching_reports).values(
                persona=persona, model=model, report_md=report_md,
                n_trades=n_trades, created_at=now_iso(),
            )
        )
        return int(res.inserted_primary_key[0])


def list_coaching_reports(persona: str | None = None) -> list[dict]:
    eng = get_engine()
    q = select(coaching_reports)
    if persona:
        q = q.where(coaching_reports.c.persona == persona)
    q = q.order_by(coaching_reports.c.id.desc())
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


def list_principles(active_only: bool = False) -> list[dict]:
    eng = get_engine()
    q = select(principles)
    if active_only:
        q = q.where(principles.c.active == 1)
    q = q.order_by(principles.c.sort_order, principles.c.id)
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


def set_principle_active(principle_id: int, active: bool) -> None:
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(
            update(principles)
            .where(principles.c.id == principle_id)
            .values(active=1 if active else 0)
        )


def delete_principle(principle_id: int) -> None:
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(delete(principles).where(principles.c.id == principle_id))


# =============================================================================
# agent reports
# =============================================================================
def add_agent_report(
    security_id: int,
    session_id: int | None,
    persona: str,
    model: str | None,
    verdict: str | None,
    confidence: int | None,
    report_md: str,
) -> int:
    eng = get_engine()
    with eng.begin() as conn:
        res = conn.execute(
            sqlite_insert(agent_reports).values(
                security_id=security_id, session_id=session_id, persona=persona,
                model=model, verdict=verdict, confidence=confidence,
                report_md=report_md, created_at=now_iso(),
            )
        )
        return int(res.inserted_primary_key[0])


def list_agent_reports(
    security_id: int | None = None, session_id: int | None = None
) -> list[dict]:
    """Agent reports (newest first), optionally filtered, joined with security."""
    eng = get_engine()
    j = agent_reports.join(securities, agent_reports.c.security_id == securities.c.id)
    q = select(
        agent_reports.c.id, agent_reports.c.security_id, agent_reports.c.session_id,
        agent_reports.c.persona, agent_reports.c.model, agent_reports.c.verdict,
        agent_reports.c.confidence, agent_reports.c.report_md, agent_reports.c.created_at,
        securities.c.code, securities.c.name,
    ).select_from(j)
    if security_id is not None:
        q = q.where(agent_reports.c.security_id == security_id)
    if session_id is not None:
        q = q.where(agent_reports.c.session_id == session_id)
    q = q.order_by(agent_reports.c.id.desc())
    with eng.connect() as conn:
        rows = conn.execute(q).fetchall()
    return _rows_to_dicts(rows)


def latest_agent_reports(security_id: int, session_id: int | None = None) -> dict[str, dict]:
    """Most recent report per persona for a security."""
    out: dict[str, dict] = {}
    for r in list_agent_reports(security_id=security_id, session_id=session_id):
        out.setdefault(r["persona"], r)  # rows are newest-first
    return out


# =============================================================================
# performance snapshots
# =============================================================================
def upsert_counterfactual(
    candidate_id: int, snapshot_date: str, latest_price: float | None,
    counterfactual_pct: float | None,
) -> None:
    eng = get_engine()
    stmt = sqlite_insert(performance_snapshots).values(
        candidate_id=candidate_id, snapshot_date=snapshot_date,
        latest_price=latest_price, counterfactual_pct=counterfactual_pct,
        created_at=now_iso(),
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["candidate_id"],
        set_={
            "snapshot_date": stmt.excluded.snapshot_date,
            "latest_price": stmt.excluded.latest_price,
            "counterfactual_pct": stmt.excluded.counterfactual_pct,
            "created_at": stmt.excluded.created_at,
        },
    )
    with eng.begin() as conn:
        conn.execute(stmt)


def upsert_position_snapshot(
    trade_id: int, snapshot_date: str, latest_price: float | None,
    position_pct: float | None,
) -> None:
    eng = get_engine()
    stmt = sqlite_insert(performance_snapshots).values(
        trade_id=trade_id, snapshot_date=snapshot_date,
        latest_price=latest_price, position_pct=position_pct, created_at=now_iso(),
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["trade_id"],
        set_={
            "snapshot_date": stmt.excluded.snapshot_date,
            "latest_price": stmt.excluded.latest_price,
            "position_pct": stmt.excluded.position_pct,
            "created_at": stmt.excluded.created_at,
        },
    )
    with eng.begin() as conn:
        conn.execute(stmt)


def get_counterfactual(candidate_id: int) -> Optional[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(performance_snapshots).where(
                performance_snapshots.c.candidate_id == candidate_id
            )
        ).first()
    return _row_to_dict(row) if row else None


def get_position_snapshot(trade_id: int) -> Optional[dict]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            select(performance_snapshots).where(
                performance_snapshots.c.trade_id == trade_id
            )
        ).first()
    return _row_to_dict(row) if row else None
