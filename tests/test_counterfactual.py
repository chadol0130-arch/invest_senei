"""Tests for counterfactual (opportunity-cost) computation."""
import numpy as np
import pandas as pd

from core import performance, screening
from core.db import repo


def _seed(code, name, market, start_price, end_price,
          start="2025-09-01", end="2026-06-26"):
    yf = code + (".KS" if code.isdigit() else "")
    sid = repo.upsert_security(code, name, market, yf, "테스트섹터")
    idx = pd.bdate_range(start=start, end=end)
    base = np.linspace(start_price, end_price, len(idx))
    df = pd.DataFrame(
        {"Open": base, "High": base * 1.01, "Low": base * 0.99,
         "Close": base, "Volume": np.full(len(idx), 1e6)},
        index=idx,
    )
    repo.bulk_upsert_ohlcv(sid, df, "synthetic")
    return sid


def test_counterfactual_tracks_selected_and_passed(fresh_db):
    session_id = repo.create_session("t", "2026-02-27", "x.csv")
    s1 = _seed("005930", "삼성", "KR", 60000, 90000)   # +50%
    s2 = _seed("AAPL", "Apple", "US", 200, 150)         # -25%
    c1 = repo.add_candidate(session_id, s1)
    c2 = repo.add_candidate(session_id, s2)
    repo.set_decision(c1, "selected")
    repo.set_decision(c2, "passed")

    filled = screening.ensure_anchor_prices(session_id)
    assert filled == 2

    val = performance.screening_value(session_id)
    rows = {r["code"]: r for r in val["rows"]}
    # passed name (AAPL) is still tracked — that's the whole point
    assert rows["AAPL"]["counterfactual_pct"] < 0
    assert rows["005930"]["counterfactual_pct"] > 0
    # averages computed over the right buckets
    assert val["n_selected"] == 1
    assert val["n_passed"] == 1
    assert val["selected_avg"] > 0
    assert val["passed_avg"] < 0


def test_anchor_uses_nearest_prior_trading_day(fresh_db):
    session_id = repo.create_session("t", "2026-03-15", None)  # 2026-03-15 is a Sunday
    s1 = _seed("005930", "삼성", "KR", 60000, 90000)
    c1 = repo.add_candidate(session_id, s1)
    screening.ensure_anchor_prices(session_id)
    cand = repo.get_candidate(c1)
    # the anchor falls back to the most recent trading day on/before the date
    assert cand["price_date_actual"] <= "2026-03-15"
    assert cand["price_at_screening"] is not None


def test_counterfactual_snapshot_persisted(fresh_db):
    session_id = repo.create_session("t", "2026-02-27", None)
    s1 = _seed("005930", "삼성", "KR", 60000, 90000)
    c1 = repo.add_candidate(session_id, s1)
    repo.set_decision(c1, "selected")
    screening.ensure_anchor_prices(session_id)
    performance.compute_counterfactuals(session_id)
    snap = repo.get_counterfactual(c1)
    assert snap is not None
    assert snap["counterfactual_pct"] > 0
