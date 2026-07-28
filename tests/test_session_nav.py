"""Tests for the Year/Month/Week/Day session-folder tree (pure logic)."""
from core.session_nav import build_tree, week_of_month


def test_week_of_month():
    assert week_of_month(1) == 1
    assert week_of_month(7) == 1
    assert week_of_month(8) == 2
    assert week_of_month(14) == 2
    assert week_of_month(15) == 3
    assert week_of_month(31) == 5


def test_build_tree_groups_by_year_month_week_day():
    sessions = [
        {"id": 1, "screening_date": "2026-07-05", "label": "a"},   # 7월 1주차 5일
        {"id": 2, "screening_date": "2026-07-12", "label": "b"},   # 7월 2주차 12일
        {"id": 3, "screening_date": "2026-08-03", "label": "c"},   # 8월 1주차 3일
        {"id": 4, "screening_date": "bad-date", "label": "skip"},  # ignored
    ]
    t = build_tree(sessions)
    assert set(t[2026]) == {7, 8}
    assert set(t[2026][7]) == {1, 2}            # two weeks in July
    assert 5 in t[2026][7][1] and 12 in t[2026][7][2]
    assert t[2026][7][1][5][0]["id"] == 1
    assert t[2026][8][1][3][0]["id"] == 3


def test_build_tree_multiple_sessions_same_day():
    sessions = [
        {"id": 1, "screening_date": "2026-07-05", "label": "morning"},
        {"id": 2, "screening_date": "2026-07-05", "label": "evening"},
    ]
    t = build_tree(sessions)
    assert len(t[2026][7][1][5]) == 2
