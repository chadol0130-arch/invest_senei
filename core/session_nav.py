"""Organise screening sessions into a Year / Month / Week-of-month / Day tree
for folder-style navigation. Pure functions (no Streamlit) so they're testable.
"""
from __future__ import annotations

from datetime import date


def week_of_month(day: int) -> int:
    """1st–7th → 1주차, 8th–14th → 2주차, … (day-based, predictable)."""
    return (day - 1) // 7 + 1


def build_tree(sessions: list[dict]) -> dict:
    """{year: {month: {week: {day: [session, ...]}}}} from list_sessions() rows."""
    tree: dict = {}
    for s in sessions:
        try:
            d = date.fromisoformat(str(s.get("screening_date")))
        except (TypeError, ValueError):
            continue
        (tree.setdefault(d.year, {})
             .setdefault(d.month, {})
             .setdefault(week_of_month(d.day), {})
             .setdefault(d.day, [])
             .append(s))
    return tree
