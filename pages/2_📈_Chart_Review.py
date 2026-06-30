"""Page 2 — 차트 선별 (일/주봉 캔들 + 이동평균 + Minervini 추세템플릿)."""
from __future__ import annotations

import datetime as dt

import streamlit as st

import config
from core import charts, performance, prices
from core.db import engine, repo
from core.tickers import normalize
from core.uiutil import DECISION_LABEL, session_selector

st.set_page_config(page_title="차트 선별", page_icon="📈", layout="wide")
engine.init_db()

st.title("📈 차트 선별")

session = session_selector()
if session is None:
    st.warning("먼저 **📥 Universe Upload** 에서 종목을 업로드하세요.")
    st.stop()

candidates = repo.list_candidates(session["id"])
if not candidates:
    st.warning("이 세션에는 후보 종목이 없습니다.")
    st.stop()


@st.cache_data(show_spinner="가격 불러오는 중…")
def load_daily(security_id: int, code: str, day: str):
    return prices.get_or_fetch(security_id, normalize(code))


@st.cache_data(show_spinner=False)
def load_rs(session_id: int, day: str) -> dict:
    return performance.universe_rs_percentiles(session_id)


# --- 종목 선택 ---------------------------------------------------------------
idx_key = f"chart_idx_{session['id']}"
st.session_state.setdefault(idx_key, 0)
st.session_state[idx_key] = min(st.session_state[idx_key], len(candidates) - 1)

labels = [
    f'{c["code"]} · {c["name"]}  [{DECISION_LABEL[c["decision"]]}]' for c in candidates
]
sel = st.selectbox(
    "종목", range(len(candidates)),
    format_func=lambda i: labels[i], index=st.session_state[idx_key],
)
st.session_state[idx_key] = sel
cand = candidates[sel]

# --- 컨트롤 ------------------------------------------------------------------
c1, c2, c3 = st.columns([1, 1, 2])
timeframe = c1.radio("주기", ["일봉", "주봉"], horizontal=True)
months = c2.slider("기간(개월)", config.MIN_LOOKBACK_MONTHS, config.MAX_LOOKBACK_MONTHS,
                   config.DEFAULT_LOOKBACK_MONTHS)
is_daily = timeframe == "일봉"
default_ma = list(config.DAILY_MA_WINDOWS if is_daily else config.WEEKLY_MA_WINDOWS)
ma_windows = c3.multiselect("이동평균", default_ma, default=default_ma)

# --- 데이터 로드 -------------------------------------------------------------
try:
    daily = load_daily(cand["security_id"], cand["code"], dt.date.today().isoformat())
except Exception as e:  # noqa: BLE001
    st.error(f"가격 데이터를 불러오지 못했습니다: {e}")
    st.stop()

if daily is None or daily.empty:
    st.warning("캐시된 가격이 없습니다. Universe Upload에서 다시 수집해 보세요.")
    st.stop()

frame = prices.to_weekly(daily) if not is_daily else daily
frame = prices.slice_lookback(frame, months)

fig = charts.build_candlestick_figure(
    frame, title=f'{cand["code"]} · {cand["name"]} ({timeframe})',
    ma_windows=ma_windows, daily=is_daily,
)
st.plotly_chart(fig, use_container_width=True)

# --- Minervini 추세템플릿 (일봉 기준) ----------------------------------------
rs_map = load_rs(session["id"], dt.date.today().isoformat())
rs_score = rs_map.get(cand["security_id"])
tt = charts.trend_template_check(daily, rs_score=rs_score)
badge = "✅ 통과" if tt["passed"] else "❌ 미통과"
st.subheader(f"Minervini 추세템플릿: {badge}  ({tt['n_pass']}/{tt['n_total']})")
cols = st.columns(2)
for i, cr in enumerate(tt["criteria"]):
    mark = "✅" if cr["passed"] else ("➖" if cr["passed"] is None else "❌")
    detail = f"  ·  {cr['detail']}" if cr.get("detail") else ""
    cols[i % 2].markdown(f"{mark} {cr['label']}{detail}")
st.caption("RS(상대강도)는 업로드한 유니버스 내 12개월 수익률 백분위로 근사한 값입니다 (IBD 정식 RS 아님).")

# --- 선별 결정 ---------------------------------------------------------------
st.divider()
anchor = cand.get("price_at_screening")
if anchor is not None:
    st.caption(f'선별일 종가(기준): {anchor:,.2f}  ·  실제일: {cand.get("price_date_actual")}')

decisions = ["selected", "watch", "passed", "undecided"]
cur_idx = decisions.index(cand["decision"]) if cand["decision"] in decisions else 3
d1, d2, d3 = st.columns([2, 1, 1])
new_dec = d1.radio(
    "결정", decisions, index=cur_idx, horizontal=True,
    format_func=lambda d: DECISION_LABEL[d], key=f"dec_{cand['candidate_id']}",
)
if d2.button("💾 저장", use_container_width=True):
    repo.set_decision(cand["candidate_id"], new_dec)
    st.toast(f'{cand["code"]} → {DECISION_LABEL[new_dec]}', icon="✅")
    st.rerun()
if d3.button("저장 후 다음 ➡", type="primary", use_container_width=True):
    repo.set_decision(cand["candidate_id"], new_dec)
    st.session_state[idx_key] = (sel + 1) % len(candidates)
    st.rerun()
