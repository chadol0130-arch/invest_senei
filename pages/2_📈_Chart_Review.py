"""Page 2 — 차트 선별 (일/주봉 캔들 + 이동평균 + Minervini 추세템플릿)."""
from __future__ import annotations

import datetime as dt

import streamlit as st

import config
from core import charts, ingest, performance, prices, screening, sectors, upload_flow
from core.db import engine, repo
from core.session_nav import week_of_month
from core.tickers import normalize
from core.uiutil import DECISION_LABEL, session_folder_nav

st.set_page_config(page_title="차트 선별", page_icon="📈", layout="wide")
engine.init_db()

st.title("📈 차트 선별")

# --- 선별 세션 폴더 (연도/월/주차/일 로 찾아가기) ----------------------------
if not repo.list_sessions():
    st.warning("먼저 **📥 Universe Upload** 에서 종목을 업로드하세요.")
    st.stop()

st.markdown("##### 🗂 선별 세션 폴더 — 연도 › 월 › 주차 › 일 로 찾아가기")

# --- ➕ 새 날짜 추가 (CSV/엑셀 → 자동 분류) ----------------------------------
with st.expander("➕ 새 날짜 추가 — CSV/엑셀 올리면 해당 날짜 폴더로 자동 분류"):
    _ac1, _ac2 = st.columns(2)
    _add_date = _ac1.date_input("선별 기준일", value=dt.date.today(), key="add_date")
    _add_label = _ac2.text_input("세션 이름", value=f"스크리닝 {_add_date.isoformat()}", key="add_label")
    _add_file = st.file_uploader("종목 파일 (CSV/Excel)", type=["csv", "xlsx", "xls"], key="add_file")
    if _add_file is not None:
        try:
            _rows = ingest.parse_universe_file(_add_file, _add_file.name)
        except Exception as e:  # noqa: BLE001
            st.error(f"파일 파싱 실패: {e}")
            _rows = []
        _new_rows, _removed = upload_flow.dedup_rows(_rows) if _rows else ([], 0)
        if not _rows:
            st.warning("이 파일에서 종목을 인식하지 못했습니다. 헤더에 **종목코드/티커** 컬럼이 있는지 "
                       "확인하세요. (제목 줄이 있어도 됩니다.)")
        else:
            st.caption(f"인식 {len(_rows)} · **신규 {len(_new_rows)}** · 이전과 중복 제거 {_removed}")
            if not _new_rows:
                st.info("모두 이전 세션에 이미 있는 종목이라 추가할 신규가 없습니다.")
        if st.button("이 날짜로 추가", type="primary", disabled=not _new_rows):
            _p1 = st.progress(0.0, text="가격 수집…")
            _p2 = st.progress(0.0, text="섹터 조회…")
            _sid, _results, _filled, _att = upload_flow.commit_upload(
                _new_rows, _add_label, _add_date.isoformat(), _add_file.name,
                price_cb=lambda d, t, c, s: _p1.progress(d / max(t, 1), text=f"가격 {d}/{t} · {c}"),
                sector_cb=lambda d, t, c, s: _p2.progress(d / max(t, 1), text=f"섹터 {d}/{t} · {c}"),
            )
            st.session_state["active_session_id"] = _sid
            st.session_state.update(nav_y=_add_date.year, nav_m=_add_date.month,
                                    nav_w=week_of_month(_add_date.day))
            st.success(f"세션 #{_sid} 추가 · 신규 {len(_new_rows)}종목 · 섹터 {_filled}/{_att} 채움")
            st.rerun()

session = session_folder_nav()
if session is None:
    st.info("위 폴더에서 날짜(세션)를 열어 선택하세요. 열려 있는 세션이 아래에서 선별됩니다.")
    st.stop()
st.caption(f'선별 중: **{session["label"]}** ({session["screening_date"]})')
st.divider()

candidates = repo.list_candidates(session["id"])
if not candidates:
    st.warning("이 세션에는 후보 종목이 없습니다.")
    st.stop()

# --- 중복(이전 세션 등장) 제외 ----------------------------------------------
dupes = sectors.duplicate_security_ids(session["id"])
if dupes:
    exclude_dupes = st.checkbox(
        f"♻️ 중복 제외 (이전 세션에 이미 등장한 {len(dupes)}종목)", value=True,
        help="다른 세션에서 이미 검토한 종목을 목록에서 숨깁니다. 끄면 ♻️ 표시와 함께 보입니다.",
    )
    if exclude_dupes:
        candidates = [c for c in candidates if c["security_id"] not in dupes]
        if not candidates:
            st.info("모든 후보가 이전 세션 중복입니다. 위 체크를 끄면 볼 수 있습니다.")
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
    f'{"♻️ " if c["security_id"] in dupes else ""}{c["code"]} · {c["name"]}  '
    f'[{DECISION_LABEL[c["decision"]]}]'
    for c in candidates
]
sel = st.selectbox(
    "종목", range(len(candidates)),
    format_func=lambda i: labels[i], index=st.session_state[idx_key],
)
st.session_state[idx_key] = sel
cand = candidates[sel]

# --- 컨트롤 ------------------------------------------------------------------
TIMEFRAMES = ["주봉+일봉", "일봉", "주봉", "월봉"]
_MA_DEFAULTS = {
    "일봉": config.DAILY_MA_WINDOWS,
    "주봉": config.WEEKLY_MA_WINDOWS,
    "월봉": config.MONTHLY_MA_WINDOWS,
}

c1, c2 = st.columns([1.4, 1])
timeframe = c1.radio("주기", TIMEFRAMES, horizontal=True)
months = c2.slider("기간(개월)", config.MIN_LOOKBACK_MONTHS, config.MAX_LOOKBACK_MONTHS,
                   config.DEFAULT_LOOKBACK_MONTHS)

# --- 데이터 로드 -------------------------------------------------------------
try:
    daily = load_daily(cand["security_id"], cand["code"], dt.date.today().isoformat())
except Exception as e:  # noqa: BLE001
    st.error(f"가격 데이터를 불러오지 못했습니다: {e}")
    st.stop()

if daily is None or daily.empty:
    st.warning("캐시된 가격이 없습니다. Universe Upload에서 다시 수집해 보세요.")
    st.stop()


def _frame_for(tf: str):
    if tf == "주봉":
        return prices.to_weekly(daily)
    if tf == "월봉":
        return prices.to_monthly(daily)
    return daily


def _render_chart(tf: str, ma_windows):
    frame = prices.slice_lookback(_frame_for(tf), months)
    fig = charts.build_candlestick_figure(
        frame, title=f'{cand["code"]} · {cand["name"]} ({tf})',
        ma_windows=ma_windows, daily=(tf == "일봉"),
    )
    st.plotly_chart(fig, use_container_width=True)


if timeframe == "주봉+일봉":
    # 두 차트를 양옆으로 나란히 배치 (좌: 주봉, 우: 일봉)
    ccols = st.columns(2)
    for col, tf in zip(ccols, ("주봉", "일봉")):
        with col:
            _render_chart(tf, list(_MA_DEFAULTS[tf]))
else:
    default_ma = list(_MA_DEFAULTS[timeframe])
    ma_windows = st.multiselect("이동평균", default_ma, default=default_ma)
    _render_chart(timeframe, ma_windows)

# --- 선별 결정 (차트 바로 아래) ----------------------------------------------
anchor = cand.get("price_at_screening")
if anchor is not None:
    st.caption(f'선별일 종가(기준): {anchor:,.2f}  ·  실제일: {cand.get("price_date_actual")}')


def _decide_and_next(decision: str) -> None:
    repo.set_decision(cand["candidate_id"], decision)
    st.toast(f'{cand["code"]} → {DECISION_LABEL[decision]}', icon="✅")
    st.session_state[idx_key] = (sel + 1) % len(candidates)
    st.rerun()


# 이전 종목으로 되돌아가기 (결정 변경 없이) — ← 방향키
nav_prev, _ = st.columns([1, 3])
if nav_prev.button("◀ 이전 종목", key="btn_prev", shortcut="Left",
                   use_container_width=True):
    st.session_state[idx_key] = (sel - 1) % len(candidates)
    st.rerun()

st.caption("⌨️ 단축키:  ↑ 선택   → 관찰   ↓ 패스   ← 이전  (차트 영역을 한 번 클릭한 뒤 사용하면 안정적)")

# 단축키/클릭 결정 (기록 후 자동으로 다음 종목). 화면 순서는 ↑→↓ 방향과 맞춰 선택/관찰/패스
q1, q2, q3 = st.columns(3)
if q1.button("🟢 선택 → 다음", type="primary", key="btn_select",
             shortcut="Up", use_container_width=True):
    _decide_and_next("selected")
if q2.button("🟡 관찰 → 다음", key="btn_watch",
             shortcut="Right", use_container_width=True):
    _decide_and_next("watch")
if q3.button("🔴 선택안함 → 다음", key="btn_pass",
             shortcut="Down", use_container_width=True):
    _decide_and_next("passed")

# 세밀 조정용 (현재 값 변경만, 이동 없음)
with st.expander("결정 직접 수정"):
    decisions = ["selected", "watch", "passed", "undecided"]
    cur_idx = decisions.index(cand["decision"]) if cand["decision"] in decisions else 3
    new_dec = st.radio(
        "결정", decisions, index=cur_idx, horizontal=True,
        format_func=lambda d: DECISION_LABEL[d], key=f"dec_{cand['candidate_id']}",
    )
    if st.button("💾 저장 (이동 없음)"):
        repo.set_decision(cand["candidate_id"], new_dec)
        st.toast(f'{cand["code"]} → {DECISION_LABEL[new_dec]}', icon="✅")
        st.rerun()

st.divider()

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

st.divider()

# --- 진행 현황 + 안 고른 종목 모으기 -----------------------------------------
done = sum(1 for c in candidates if c["decision"] != "undecided")
st.progress(done / len(candidates), text=f"선별 진행 {done}/{len(candidates)}")

n_undecided = sum(1 for c in candidates if c["decision"] == "undecided")
if st.button(
    f"🟡 안 고른 종목 모두 관찰로 저장  ({n_undecided}개 미정)",
    use_container_width=True, disabled=n_undecided == 0,
):
    moved = screening.collect_unselected_as_watch(session["id"])
    st.toast(f"{moved}개 종목을 관찰로 저장했습니다.", icon="🟡")
    st.rerun()
st.caption("아직 결정하지 않은(미정) 종목을 한 번에 '관찰'로 모아 둡니다. 🔴패스로 표시한 종목은 그대로 유지됩니다.")
