"""The learning loop — surface relevant past records at decision time.

Pure structured retrieval over the journal (no LLM required). At a new trade
the user sees: prior trades on the same name, trades in the same sector, prior
analyses, lessons from past reviews, aggregate win-rate/expectancy and their
active principles checklist. An optional LLM summary can plug in behind
``config.ENABLE_LLM_SUMMARY`` later — see ``summarize_lessons``.
"""
from __future__ import annotations

import config
from core.db import repo


# --- decision-time retrieval -------------------------------------------------
def relevant_records(security_id: int, sector: str | None = None) -> dict:
    prior_trades = repo.trades_for_security(security_id)

    sector_trades = []
    if sector:
        sector_trades = [
            t for t in repo.trades_by_sector(sector)
            if t["security_id"] != security_id
        ]

    prior_analyses = repo.qualitative_for_security(security_id)

    prior_reviews = []
    for t in prior_trades:
        prior_reviews.extend(repo.reviews_for_trade(t["id"]))

    return {
        "prior_trades": prior_trades,
        "sector_trades": sector_trades,
        "prior_analyses": prior_analyses,
        "prior_reviews": prior_reviews,
    }


# --- aggregate stats ---------------------------------------------------------
def aggregate_stats(market: str | None = None, sector: str | None = None) -> dict:
    all_trades = repo.list_trades()
    if market:
        all_trades = [t for t in all_trades if t.get("market") == market]
    if sector:
        all_trades = [t for t in all_trades if t.get("sector") == sector]

    closed = [t for t in all_trades if t["status"] == "closed" and t.get("realized_pct") is not None]
    wins = [t["realized_pct"] for t in closed if t["realized_pct"] > 0]
    losses = [t["realized_pct"] for t in closed if t["realized_pct"] <= 0]

    n_closed = len(closed)
    win_rate = (len(wins) / n_closed * 100) if n_closed else None
    avg_gain = (sum(wins) / len(wins)) if wins else None
    avg_loss = (sum(losses) / len(losses)) if losses else None

    expectancy = None
    if n_closed:
        w = len(wins) / n_closed
        expectancy = w * (avg_gain or 0) + (1 - w) * (avg_loss or 0)

    return {
        "n_trades": len(all_trades),
        "n_open": len([t for t in all_trades if t["status"] == "open"]),
        "n_closed": n_closed,
        "win_rate": win_rate,
        "avg_gain": avg_gain,
        "avg_loss": avg_loss,
        "expectancy": expectancy,
    }


# --- principles --------------------------------------------------------------
def active_principles() -> list[dict]:
    return repo.list_principles(active_only=True)


def all_principles() -> list[dict]:
    return repo.list_principles()


def add_principle(text: str, category: str = "entry", sort_order: int = 0) -> int:
    return repo.add_principle(text, category, sort_order)


def set_principle_active(principle_id: int, active: bool) -> None:
    repo.set_principle_active(principle_id, active)


def delete_principle(principle_id: int) -> None:
    repo.delete_principle(principle_id)


# --- reviews / lessons -------------------------------------------------------
def add_review(
    trade_id: int,
    outcome_note: str = "",
    what_worked: str = "",
    what_failed: str = "",
    lesson: str = "",
    tags: str = "",
) -> int:
    return repo.add_review(trade_id, outcome_note, what_worked, what_failed, lesson, tags)


def list_lessons(tag: str | None = None) -> list[dict]:
    reviews = repo.list_reviews()
    if tag:
        tag_l = tag.strip().lower()
        reviews = [
            r for r in reviews
            if tag_l in [x.strip().lower() for x in (r.get("tags") or "").split(",") if x.strip()]
        ]
    return reviews


def all_tags() -> list[str]:
    seen: list[str] = []
    for r in repo.list_reviews():
        for x in (r.get("tags") or "").split(","):
            t = x.strip()
            if t and t not in seen:
                seen.append(t)
    return seen


# --- optional LLM summary (future hook, disabled by default) -----------------
def summarize_lessons(records: dict) -> str | None:
    """Return a one-paragraph 'what past-you would warn current-you' summary.

    No-op unless ``config.ENABLE_LLM_SUMMARY`` is set; wiring an LLM call here
    keeps the rest of the app dependency-free.
    """
    if not config.ENABLE_LLM_SUMMARY:
        return None
    # Placeholder: an LLM client would consume records["prior_reviews"] etc.
    return None
