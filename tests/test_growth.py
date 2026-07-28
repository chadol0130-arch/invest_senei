"""Tests for consecutive-growth streak logic."""
from core import growth
from core.db import repo


def test_running_streaks_qoq():
    assert growth.running_streaks([1, 2, 3, 4], 1) == [0, 1, 2, 3]
    assert growth.running_streaks([1, 2, 1, 2], 1) == [0, 1, 0, 1]
    assert growth.running_streaks([None, 2, 3], 1) == [0, 0, 1]


def test_streaks_rev_op_both():
    rev = [10, 11, 12, 13]   # all up
    op = [5, 4, 6, 7]        # down, then up, up
    s = growth.streaks(rev, op, 1)
    assert s["rev"] == 3
    assert s["op"] == 2      # trailing: 6>4, 7>6
    assert s["both"] == 2    # last two quarters both up


def test_yoy_lag4():
    vals = [1, 1, 1, 1, 2, 2, 2, 2]   # each quarter up vs 4 ago
    assert growth.running_streaks(vals, 4) == [0, 0, 0, 0, 1, 2, 3, 4]
    assert growth.streaks(vals, vals, 4)["rev"] == 4


def test_lag_for():
    assert growth.lag_for("quarter", "YoY") == 4
    assert growth.lag_for("quarter", "QoQ") == 1
    assert growth.lag_for("annual", "YoY") == 1


def test_shade_css():
    assert growth.shade_css(1) == ""
    assert "a5d6a7" in growth.shade_css(2)
    assert "2e7d32" in growth.shade_css(3)


def test_session_streaks(fresh_db):
    s1 = repo.create_session("s1", "2026-01-01", None)
    sid = repo.upsert_security("AAA", "Alpha", "US", "AAA", None)
    repo.add_candidate(s1, sid)
    repo.upsert_financials(sid, [
        {"period_end": "2025-03-31", "period_type": "quarter", "revenue": 10, "operating_profit": 5},
        {"period_end": "2025-06-30", "period_type": "quarter", "revenue": 11, "operating_profit": 6},
        {"period_end": "2025-09-30", "period_type": "quarter", "revenue": 12, "operating_profit": 7},
    ], "test")
    rows = growth.session_streaks(s1, "QoQ")
    assert len(rows) == 1
    assert rows[0]["rev"] == 2 and rows[0]["op"] == 2 and rows[0]["both"] == 2
