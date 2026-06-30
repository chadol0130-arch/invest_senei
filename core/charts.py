"""Plotly candlestick charts + Minervini trend-template evaluation."""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import config


def moving_averages(close: pd.Series, windows) -> dict[int, pd.Series]:
    return {int(w): close.rolling(int(w)).mean() for w in windows}


def build_candlestick_figure(
    df: pd.DataFrame,
    *,
    title: str = "",
    ma_windows=(50, 150, 200),
    show_volume: bool = True,
    daily: bool = True,
) -> go.Figure:
    """Two-row figure: candles + MAs on top, volume bars below."""
    if df is None or df.empty:
        fig = go.Figure()
        fig.update_layout(title=f"{title} — 데이터 없음", height=300)
        return fig

    rows = 2 if show_volume else 1
    row_heights = [0.76, 0.24] if show_volume else [1.0]
    fig = make_subplots(
        rows=rows, cols=1, shared_xaxes=True,
        vertical_spacing=0.03, row_heights=row_heights,
    )

    fig.add_trace(
        go.Candlestick(
            x=df.index, open=df["Open"], high=df["High"],
            low=df["Low"], close=df["Close"], name="OHLC",
            increasing_line_color="#e8453c", decreasing_line_color="#1d6fe0",
        ),
        row=1, col=1,
    )

    mas = moving_averages(df["Close"], ma_windows)
    palette = {0: "#f5a623", 1: "#7b61ff", 2: "#2bb673"}
    for i, (w, series) in enumerate(mas.items()):
        if series.notna().sum() == 0:
            continue
        fig.add_trace(
            go.Scatter(
                x=df.index, y=series, mode="lines", name=f"MA{w}",
                line=dict(width=1.3, color=palette.get(i, "#888")),
            ),
            row=1, col=1,
        )

    if show_volume and "Volume" in df.columns:
        up = df["Close"] >= df["Open"]
        colors = np.where(up, "rgba(232,69,60,0.5)", "rgba(29,111,224,0.5)")
        fig.add_trace(
            go.Bar(x=df.index, y=df["Volume"], name="Vol", marker_color=colors),
            row=rows, col=1,
        )

    fig.update_layout(
        title=title,
        height=620,
        margin=dict(l=10, r=10, t=40, b=10),
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        hovermode="x unified",
    )
    # Hide weekend gaps on daily charts (weekly candles need no break).
    if daily:
        fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    fig.update_yaxes(title_text="가격", row=1, col=1)
    if show_volume:
        fig.update_yaxes(title_text="거래량", row=rows, col=1)
    return fig


# --- Minervini trend template ------------------------------------------------
def _last(series: pd.Series) -> Optional[float]:
    s = series.dropna()
    return float(s.iloc[-1]) if len(s) else None


def trend_template_check(
    daily: pd.DataFrame, rs_score: Optional[float] = None
) -> dict:
    """Evaluate Minervini's 8-point trend template on a daily OHLCV frame.

    ``rs_score`` is the (approximate) relative-strength percentile 0-100; pass
    None when a ranking universe is unavailable (criterion 8 -> N/A).
    Returns a dict with per-criterion booleans, an overall pass flag and a score.
    """
    out = {"criteria": [], "passed": False, "n_pass": 0, "n_total": 8, "rs_score": rs_score}
    if daily is None or daily.empty or len(daily) < 30:
        out["criteria"] = [{"key": "data", "label": "데이터 부족", "passed": False,
                            "detail": "최소 ~200거래일 필요"}]
        return out

    close = daily["Close"]
    price = _last(close)
    ma50 = _last(close.rolling(50).mean())
    ma150 = _last(close.rolling(150).mean())
    ma200_series = close.rolling(200).mean()
    ma200 = _last(ma200_series)

    ma200_prior = None
    valid200 = ma200_series.dropna()
    if len(valid200) > config.TT_MA200_TREND_DAYS:
        ma200_prior = float(valid200.iloc[-(config.TT_MA200_TREND_DAYS + 1)])

    win = daily.tail(252)
    low52 = float(win["Low"].min()) if "Low" in win else None
    high52 = float(win["High"].max()) if "High" in win else None

    def crit(key, label, passed, detail=""):
        out["criteria"].append(
            {"key": key, "label": label, "passed": bool(passed) if passed is not None else None,
             "detail": detail}
        )

    c1 = price is not None and ma150 is not None and ma200 is not None and price > ma150 and price > ma200
    crit("c1", "종가 > 150일·200일 이동평균", c1)

    c2 = ma150 is not None and ma200 is not None and ma150 > ma200
    crit("c2", "150일선 > 200일선", c2)

    c3 = ma200 is not None and ma200_prior is not None and ma200 > ma200_prior
    crit("c3", "200일선 1개월 상승추세", c3,
         "" if ma200_prior is not None else "데이터 부족")

    c4 = (ma50 is not None and ma150 is not None and ma200 is not None
          and ma50 > ma150 > ma200)
    crit("c4", "50일 > 150일 > 200일 정배열", c4)

    c5 = price is not None and ma50 is not None and price > ma50
    crit("c5", "종가 > 50일선", c5)

    c6 = price is not None and low52 is not None and price >= low52 * (1 + config.TT_PCT_ABOVE_52W_LOW / 100)
    crit("c6", f"종가 ≥ 52주 저점 +{config.TT_PCT_ABOVE_52W_LOW:.0f}%", c6,
         f"저점 {low52:,.0f}" if low52 else "")

    c7 = price is not None and high52 is not None and price >= high52 * (1 - config.TT_PCT_WITHIN_52W_HIGH / 100)
    crit("c7", f"종가 ≥ 52주 고점의 {100 - config.TT_PCT_WITHIN_52W_HIGH:.0f}%", c7,
         f"고점 {high52:,.0f}" if high52 else "")

    if rs_score is None:
        crit("c8", f"상대강도 RS ≥ {config.TT_RS_THRESHOLD:.0f} (근사)", None, "랭킹 유니버스 없음 → N/A")
        c8 = None
    else:
        c8 = rs_score >= config.TT_RS_THRESHOLD
        crit("c8", f"상대강도 RS ≥ {config.TT_RS_THRESHOLD:.0f} (근사)", c8, f"RS≈{rs_score:.0f}")

    bool_results = [c1, c2, c3, c4, c5, c6, c7] + ([c8] if c8 is not None else [])
    out["n_pass"] = sum(1 for b in bool_results if b)
    out["n_total"] = len(bool_results)
    # Overall pass: criteria 1-7 all true, and RS (if known) >= threshold.
    out["passed"] = all([c1, c2, c3, c4, c5, c6, c7]) and (c8 is not False)
    return out


def relative_strength_score(
    close: pd.Series, benchmark: Optional[pd.Series] = None, lookback: int = 252
) -> Optional[float]:
    """Approximate RS as the 12-month return, optionally relative to a benchmark.

    NOTE: this is a single-name proxy, not an IBD-style cross-sectional rank.
    Percentile ranking across the uploaded universe is computed in performance.
    """
    s = close.dropna()
    if len(s) < 2:
        return None
    window = s.tail(lookback)
    stock_ret = window.iloc[-1] / window.iloc[0] - 1
    if benchmark is not None and len(benchmark.dropna()) >= 2:
        b = benchmark.dropna().tail(lookback)
        bench_ret = b.iloc[-1] / b.iloc[0] - 1
        return float((stock_ret - bench_ret) * 100)
    return float(stock_ret * 100)
