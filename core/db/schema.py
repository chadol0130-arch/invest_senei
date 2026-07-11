"""SQLAlchemy Core table definitions for the trading journal.

A single SQLite file (``config.DB_PATH``) holds both the durable data cache
(prices, fundamentals) and the journal (screening, analysis, trades, reviews).
Dates are stored as ISO strings (``YYYY-MM-DD``) to keep SQLite simple and
timezone-free; ``created_at``/``updated_at`` are ISO datetime strings.
"""
from __future__ import annotations

from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData()

# --- master list -------------------------------------------------------------
securities = Table(
    "securities",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("code", Text, nullable=False, unique=True),  # canonical: 005930 / AAPL
    Column("name", Text),
    Column("market", Text, nullable=False),             # KR / US
    Column("yf_symbol", Text),
    Column("sector", Text),
    Column("created_at", Text),
)

# --- screening sessions (the counterfactual anchor) --------------------------
screening_sessions = Table(
    "screening_sessions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("label", Text),
    Column("screening_date", Text, nullable=False),  # opportunity-cost freeze date
    Column("source_csv", Text),
    Column("notes", Text),
    Column("created_at", Text),
)

# --- per-candidate decision + price at screening -----------------------------
screening_candidates = Table(
    "screening_candidates",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("session_id", Integer, ForeignKey("screening_sessions.id"), nullable=False),
    Column("security_id", Integer, ForeignKey("securities.id"), nullable=False),
    Column("decision", Text, nullable=False, default="undecided"),
    Column("price_at_screening", Float),
    Column("price_date_actual", Text),  # nearest prior trading day actually used
    Column("decided_at", Text),
    UniqueConstraint("session_id", "security_id", name="uq_candidate_session_security"),
)

# --- qualitative analysis ----------------------------------------------------
qualitative_analysis = Table(
    "qualitative_analysis",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("security_id", Integer, ForeignKey("securities.id"), nullable=False),
    Column("session_id", Integer, ForeignKey("screening_sessions.id")),
    Column("business_desc", Text),
    Column("business_workflow", Text),
    Column("revenue_trend_note", Text),
    Column("profit_trend_note", Text),
    Column("rating", Integer),
    Column("created_at", Text),
    Column("updated_at", Text),
    UniqueConstraint("security_id", "session_id", name="uq_analysis_security_session"),
)

# --- fundamentals time-series cache -----------------------------------------
financials = Table(
    "financials",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("security_id", Integer, ForeignKey("securities.id"), nullable=False),
    Column("period_end", Text, nullable=False),   # YYYY-MM-DD
    Column("period_type", Text, nullable=False),  # annual / quarter
    Column("revenue", Float),
    Column("operating_profit", Float),
    Column("source", Text),
    Column("fetched_at", Text),
    UniqueConstraint(
        "security_id", "period_end", "period_type", name="uq_fin_security_period"
    ),
)

# --- daily price cache (weekly is derived, not stored) -----------------------
price_ohlcv = Table(
    "price_ohlcv",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("security_id", Integer, ForeignKey("securities.id"), nullable=False),
    Column("date", Text, nullable=False),  # YYYY-MM-DD
    Column("open", Float),
    Column("high", Float),
    Column("low", Float),
    Column("close", Float),
    Column("volume", Float),
    Column("source", Text),
    UniqueConstraint("security_id", "date", name="uq_ohlcv_security_date"),
)

# --- macro views -------------------------------------------------------------
macro_views = Table(
    "macro_views",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("security_id", Integer, ForeignKey("securities.id")),  # NULL = global note
    Column("session_id", Integer, ForeignKey("screening_sessions.id")),
    Column("thesis", Text),
    Column("rationale", Text),
    Column("regime_tag", Text),
    Column("created_at", Text),
    Column("updated_at", Text),
    UniqueConstraint("security_id", "session_id", name="uq_macro_security_session"),
)

# --- trades (entry + exit) ---------------------------------------------------
trades = Table(
    "trades",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("security_id", Integer, ForeignKey("securities.id"), nullable=False),
    Column("session_id", Integer, ForeignKey("screening_sessions.id")),
    Column("entry_date", Text, nullable=False),
    Column("entry_price", Float, nullable=False),
    Column("qty", Float),
    Column("thesis", Text),
    Column("stop_price", Float),
    Column("target_price", Float),
    Column("exit_date", Text),
    Column("exit_price", Float),
    Column("status", Text, nullable=False, default="open"),  # open / closed
    Column("realized_pct", Float),
    Column("created_at", Text),
)

# --- imported orders (dedup ledger for broker-API / file syncs) --------------
# Records which external order ids have already been turned into a trade so that
# re-running a sync (e.g. Toss order history) is idempotent — no duplicates.
imported_orders = Table(
    "imported_orders",
    metadata,
    Column("source", Text, nullable=False),     # e.g. "toss"
    Column("order_id", Text, nullable=False),    # broker order id
    Column("trade_id", Integer),                 # resulting trade (null if a sell/skip)
    Column("imported_at", Text),
    UniqueConstraint("source", "order_id", name="uq_imported_order"),
)

# --- trade reviews / lessons -------------------------------------------------
trade_reviews = Table(
    "trade_reviews",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("trade_id", Integer, ForeignKey("trades.id"), nullable=False),
    Column("outcome_note", Text),
    Column("what_worked", Text),
    Column("what_failed", Text),
    Column("lesson", Text),
    Column("tags", Text),  # comma-separated
    Column("created_at", Text),
)

# --- principles (user trading rules / checklist) -----------------------------
principles = Table(
    "principles",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("text", Text, nullable=False),
    Column("category", Text),  # entry / exit / risk / psychology
    Column("active", Integer, nullable=False, default=1),
    Column("sort_order", Integer, default=0),
    Column("created_at", Text),
)

# --- AI agent analysis reports (Minervini / Buffett / ... personas) ----------
agent_reports = Table(
    "agent_reports",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("security_id", Integer, ForeignKey("securities.id"), nullable=False),
    Column("session_id", Integer, ForeignKey("screening_sessions.id")),
    Column("persona", Text, nullable=False),   # minervini / buffett / lynch / oneil
    Column("model", Text),
    Column("verdict", Text),                   # 매수적합 / 관망 / 회피
    Column("confidence", Integer),             # 1-10
    Column("report_md", Text),
    Column("created_at", Text),
)

# --- coaching reports (whole-journal persona coaching) -----------------------
coaching_reports = Table(
    "coaching_reports",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("persona", Text, nullable=False),   # minervini / ryan / synthesis
    Column("model", Text),
    Column("report_md", Text),
    Column("n_trades", Integer),               # closed trades analysed
    Column("created_at", Text),
)

# --- performance snapshots (counterfactual + position marks) -----------------
performance_snapshots = Table(
    "performance_snapshots",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("candidate_id", Integer, ForeignKey("screening_candidates.id")),
    Column("trade_id", Integer, ForeignKey("trades.id")),
    Column("snapshot_date", Text),
    Column("latest_price", Float),
    Column("counterfactual_pct", Float),  # for candidates
    Column("position_pct", Float),        # for open trades (mark-to-market)
    Column("created_at", Text),
    UniqueConstraint("candidate_id", name="uq_snapshot_candidate"),
    UniqueConstraint("trade_id", name="uq_snapshot_trade"),
)
