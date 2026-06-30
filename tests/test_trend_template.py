"""Tests for the Minervini trend-template evaluation."""
import numpy as np
import pandas as pd

from core.charts import relative_strength_score, trend_template_check


def _frame(values):
    idx = pd.bdate_range(end=pd.Timestamp("2026-06-30"), periods=len(values))
    v = np.asarray(values, dtype=float)
    return pd.DataFrame(
        {"Open": v, "High": v * 1.01, "Low": v * 0.99, "Close": v,
         "Volume": np.full(len(v), 1e6)},
        index=idx,
    )


def test_strong_uptrend_passes():
    df = _frame(np.linspace(100, 220, 260))
    res = trend_template_check(df)
    assert res["passed"] is True
    assert res["n_pass"] >= 7


def test_downtrend_fails():
    df = _frame(np.linspace(220, 100, 260))
    res = trend_template_check(df)
    assert res["passed"] is False


def test_insufficient_data_does_not_crash():
    df = _frame(np.linspace(100, 110, 10))
    res = trend_template_check(df)
    assert res["passed"] is False
    assert res["criteria"]  # returns a reason, not an exception


def test_rs_criterion_na_when_score_none():
    df = _frame(np.linspace(100, 220, 260))
    res = trend_template_check(df, rs_score=None)
    c8 = [c for c in res["criteria"] if c["key"] == "c8"][0]
    assert c8["passed"] is None  # N/A, not pass/fail


def test_rs_criterion_evaluates_when_score_given():
    df = _frame(np.linspace(100, 220, 260))
    high = trend_template_check(df, rs_score=90)
    low = trend_template_check(df, rs_score=10)
    c8_high = [c for c in high["criteria"] if c["key"] == "c8"][0]
    c8_low = [c for c in low["criteria"] if c["key"] == "c8"][0]
    assert c8_high["passed"] is True
    assert c8_low["passed"] is False


def test_relative_strength_score_uptrend_positive():
    s = pd.Series(np.linspace(100, 200, 260))
    assert relative_strength_score(s) > 0
