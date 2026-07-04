"""Page 3 — 정성 분석 (분기/연도 매출·영업이익 추이 + 사업 메모)."""
from __future__ import annotations

import datetime as dt

import streamlit as st

import config
from core import analysis, fundamentals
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
    for ptype, title in (("annual", "연도별"), ("quarter", "분기별")):
        sub = fin[ptype]
        if sub is None or sub.empty:
            continue
        st.markdown(f"#### {title} 매출 · 영업이익")
        chart_df = sub.set_index("period_end")[["revenue", "operating_profit"]]
        st.bar_chart(chart_df)
        show = sub[["period_end", "revenue", "operating_profit", "operating_margin",
                    "revenue_growth", "profit_growth"]].rename(
            columns={
                "period_end": "기간", "revenue": "매출액", "operating_profit": "영업이익",
                "operating_margin": "영업이익률%", "revenue_growth": "매출성장%",
                "profit_growth": "이익성장%",
            }
        )
        st.dataframe(show, use_container_width=True, hide_index=True)
    src = fin.get("source")
    st.caption(f"출처: {src or '캐시'}  ·  단위: 보고 통화(원/달러) 원본 금액")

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
