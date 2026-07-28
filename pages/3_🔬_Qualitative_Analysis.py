"""Page 3 — 정성 분석 (분기/연도 매출·영업이익 추이 + 사업 메모)."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import config
from core import analysis, fundamentals, growth
from core.db import engine, repo
from core.uiutil import DECISION_LABEL, session_selector

st.set_page_config(page_title="정성 분석", page_icon="🔬", layout="wide")
engine.init_db()

st.title("🔬 정성 분석")

session = session_selector()
if session is None:
    st.warning("먼저 **📥 Universe Upload** 에서 종목을 업로드하세요.")
    st.stop()

candidates = repo.list_candidates(session["id"])
if not candidates:
    st.warning("이 세션에는 후보 종목이 없습니다.")
    st.stop()

# 선택/관찰 종목을 위로 정렬해 분석 우선순위를 노출
order = {"selected": 0, "watch": 1, "undecided": 2, "passed": 3}
candidates = sorted(candidates, key=lambda c: order.get(c["decision"], 9))

# =============================================================================
# 📊 연속 성장 종목 모으기 (전체 후보 필터)
# =============================================================================
with st.expander("📊 연속 성장 종목 모으기 — 매출·영업이익 연속 상승 필터"):
    fc1, fc2, fc3 = st.columns(3)
    f_basis = "YoY" if fc1.radio("기준", ["QoQ(직전분기)", "YoY(전년동기)"],
                                 key="filt_basis").startswith("YoY") else "QoQ"
    f_metric = fc2.radio("지표", ["매출", "영업이익", "둘 다"], key="filt_metric")
    f_min = 3 if fc3.radio("최소 연속", ["2분기 이상", "3분기 이상"], key="filt_min").startswith("3") else 2
    st.caption("전체 후보의 연속 상승을 계산하려면 먼저 재무를 수집해야 합니다 "
               "(한국 종목은 OpenDART 키 필요).")
    if st.button("🔎 재무 일괄 수집 (연속 계산용)"):
        _cands = repo.list_candidates(session["id"])
        _prog = st.progress(0.0, text="재무 수집 시작…")
        _got = 0
        for _i, _c in enumerate(_cands):
            try:
                if fundamentals.get_financials(_c["security_id"], _c["code"]).get("available"):
                    _got += 1
            except Exception:  # noqa: BLE001
                pass
            _prog.progress((_i + 1) / max(len(_cands), 1),
                           text=f"재무 {_i + 1}/{len(_cands)} · {_c['code']}")
        _prog.progress(1.0, text="완료")
        st.success(f"재무 수집: {_got}/{len(_cands)} 종목")
        st.cache_data.clear()

    _key = {"매출": "rev", "영업이익": "op", "둘 다": "both"}[f_metric]
    _colname = {"rev": "매출연속", "op": "영업이익연속", "both": "둘다연속"}[_key]
    _rows = growth.session_streaks(session["id"], f_basis)
    _matched = [r for r in _rows if r[_key] >= f_min]
    st.caption(f"조건 충족 **{len(_matched)}종목** (기준 {f_basis} · {f_metric} {f_min}분기 이상 연속). "
               f"재무 보유 {len(_rows)}종목.")
    if _matched:
        _df = pd.DataFrame([
            {"코드": r["code"], "종목": r["name"], "시장": r["market"],
             "매출연속": r["rev"], "영업이익연속": r["op"], "둘다연속": r["both"]}
            for r in _matched
        ]).sort_values(_colname, ascending=False)
        _styler = _df.style.apply(
            lambda row: [growth.shade_css(row[_colname])] * len(row), axis=1
        )
        st.dataframe(_styler, use_container_width=True, hide_index=True)

labels = [f'{c["code"]} · {c["name"]} [{DECISION_LABEL[c["decision"]]}]' for c in candidates]
sel = st.selectbox("종목", range(len(candidates)), format_func=lambda i: labels[i])
cand = candidates[sel]


@st.cache_data(show_spinner="재무 데이터 불러오는 중…")
def load_fin(security_id: int, code: str, day: str, force_token: int):
    return fundamentals.get_financials(security_id, code, force=force_token > 0)


force_token = st.session_state.get(f"fin_force_{cand['security_id']}", 0)
fin = load_fin(cand["security_id"], cand["code"], dt.date.today().isoformat(), force_token)

cc1, cc2 = st.columns([4, 1])
cc1.subheader(f'{cand["code"]} · {cand["name"]}  ({cand["market"]})')
if cc2.button("🔄 재무 새로고침"):
    st.session_state[f"fin_force_{cand['security_id']}"] = force_token + 1
    st.cache_data.clear()
    st.rerun()

if not fin["available"]:
    if cand["market"] == "KR" and not config.HAS_DART_KEY:
        st.warning(
            "🇰🇷 한국 재무는 **OpenDART 키**가 필요합니다. `.env`에 `OPENDART_API_KEY`를 설정하면 "
            "분기/연도 매출·영업이익이 자동 수집됩니다. (가격·차트·기회비용은 키 없이 동작)",
            icon="🔑",
        )
    else:
        st.info("재무 데이터를 가져오지 못했습니다. (제공 한계 또는 네트워크) 잠시 후 새로고침해 보세요.")
else:
    d_basis = "YoY" if st.radio(
        "연속 상승 기준", ["QoQ(직전분기)", "YoY(전년동기)"], horizontal=True,
        key="detail_basis", help="분기 표의 성장%·연속 색상 기준. 연속 2분기=연한 초록, 3분기+=진한 초록",
    ).startswith("YoY") else "QoQ"

    for ptype, title in (("annual", "연도별"), ("quarter", "분기별")):
        sub = fin[ptype]
        if sub is None or sub.empty:
            continue
        sub = sub.sort_values("period_end")
        lag = growth.lag_for(ptype, d_basis)
        rev = growth._col_list(sub["revenue"])
        op = growth._col_list(sub["operating_profit"])
        rev_rs = growth.running_streaks(rev, lag)
        op_rs = growth.running_streaks(op, lag)

        st.markdown(f"#### {title} 매출 · 영업이익")
        st.bar_chart(sub.set_index("period_end")[["revenue", "operating_profit"]])

        show = pd.DataFrame({
            "기간": sub["period_end"].values,
            "매출액": sub["revenue"].values,
            "영업이익": sub["operating_profit"].values,
            "영업이익률%": sub["operating_margin"].values,
            "매출성장%": (sub["revenue"].pct_change(lag) * 100).values,
            "이익성장%": (sub["operating_profit"].pct_change(lag) * 100).values,
        })

        def _style(_df, _rev_rs=rev_rs, _op_rs=op_rs):
            css = pd.DataFrame("", index=_df.index, columns=_df.columns)
            css["매출성장%"] = [growth.shade_css(x) for x in _rev_rs]
            css["이익성장%"] = [growth.shade_css(x) for x in _op_rs]
            return css

        styler = show.style.apply(_style, axis=None).format({
            "매출액": "{:,.0f}", "영업이익": "{:,.0f}", "영업이익률%": "{:+.1f}",
            "매출성장%": "{:+.1f}", "이익성장%": "{:+.1f}",
        }, na_rep="—")
        st.dataframe(styler, use_container_width=True, hide_index=True)

    src = fin.get("source")
    st.caption(f"출처: {src or '캐시'}  ·  단위: 보고 통화(원/달러) 원본 금액  ·  "
               "성장% 셀: 🟩 연속 2분기, 🟢 3분기+ 상승")

# --- 정성 메모 ---------------------------------------------------------------
st.divider()
st.subheader("정성 메모")
existing = analysis.get_qualitative(cand["security_id"], session["id"]) or {}

with st.form("qual_form"):
    business_desc = st.text_area(
        "사업 내용 (무엇을 파는 회사인가)", value=existing.get("business_desc", ""), height=110
    )
    business_workflow = st.text_area(
        "사업 워크플로우 (밸류체인/수익 흐름)", value=existing.get("business_workflow", ""), height=110
    )
    col1, col2 = st.columns(2)
    revenue_trend_note = col1.text_area(
        "매출 추이 해석", value=existing.get("revenue_trend_note", ""), height=90
    )
    profit_trend_note = col2.text_area(
        "이익 추이 해석", value=existing.get("profit_trend_note", ""), height=90
    )
    rating = st.slider("종합 확신도 (1~5)", 1, 5, int(existing.get("rating") or 3))
    submitted = st.form_submit_button("💾 저장", type="primary")

if submitted:
    analysis.save_qualitative(
        cand["security_id"], session["id"], business_desc, business_workflow,
        revenue_trend_note, profit_trend_note, rating,
    )
    st.success("정성 분석 저장됨")
