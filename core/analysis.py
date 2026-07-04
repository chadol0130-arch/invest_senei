"""Qualitative analysis + macro-view CRUD (thin wrappers over repo)."""
from __future__ import annotations

from core.db import repo


# --- qualitative analysis ----------------------------------------------------
def save_qualitative(
    security_id: int,
    session_id: int | None,
    business_desc: str = "",
    business_workflow: str = "",
    revenue_trend_note: str = "",
    profit_trend_note: str = "",
    rating: int | None = None,
) -> int:
    return repo.save_qualitative(
        security_id, session_id, business_desc, business_workflow,
        revenue_trend_note, profit_trend_note, rating,
    )


def get_qualitative(security_id: int, session_id: int | None = None) -> dict | None:
    return repo.get_qualitative(security_id, session_id)


# --- macro views -------------------------------------------------------------
def save_macro(
    security_id: int | None,
    session_id: int | None,
    thesis: str = "",
    rationale: str = "",
    regime_tag: str = "",
) -> int:
    return repo.save_macro(security_id, session_id, thesis, rationale, regime_tag)


def get_macro(security_id: int | None, session_id: int | None) -> dict | None:
    return repo.get_macro(security_id, session_id)


def list_macro_for_session(session_id: int) -> list[dict]:
    return repo.list_macro(session_id)
