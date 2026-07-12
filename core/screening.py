"""Screening-session helpers: decisions and price-at-screening anchoring."""
from __future__ import annotations

from core.db import repo


def set_decision(candidate_id: int, decision: str) -> None:
    repo.set_decision(candidate_id, decision)


def ensure_anchor_prices(session_id: int) -> int:
    """Fill any missing ``price_at_screening`` from the cached price history.

    Uses the close on/before the session's screening date (nearest prior
    trading day). Returns how many candidates were newly filled.
    """
    session = repo.get_session(session_id)
    if not session:
        return 0
    screening_date = session["screening_date"]
    filled = 0
    for c in repo.list_candidates(session_id):
        if c.get("price_at_screening") is None:
            anchor = repo.close_on_or_before(c["security_id"], screening_date)
            if anchor:
                repo.set_candidate_price(c["candidate_id"], anchor[1], anchor[0])
                filled += 1
    return filled


def collect_unselected_as_watch(session_id: int) -> int:
    """Move every still-undecided candidate to ``watch`` so nothing you skipped
    is lost. Explicit ``selected``/``passed``/``watch`` decisions are preserved.
    Returns how many candidates were moved.
    """
    moved = 0
    for c in repo.list_candidates(session_id):
        if c["decision"] == "undecided":
            repo.set_decision(c["candidate_id"], "watch")
            moved += 1
    return moved


def prior_candidate_codes() -> set[str]:
    """Canonical ticker codes that already appear in ANY screening session.
    Used to drop repeats from a new upload before screening."""
    return {c["code"] for c in repo.list_all_candidates()}


def decision_counts(session_id: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    for c in repo.list_candidates(session_id):
        counts[c["decision"]] = counts.get(c["decision"], 0) + 1
    return counts
