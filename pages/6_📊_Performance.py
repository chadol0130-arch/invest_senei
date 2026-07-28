"""Page 6 — 수익·기회비용 추적 (선택 vs 패스 / 보유 / 청산)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core import performance
from core.db import engine, repo
from core.uiutil import DECISION_LABEL, fmt_pct, session_selector

st.set_page_config(page_title="Performance", page_icon="📊", layout="wide")
engine.init_db()

st.title("📊 수익 · 기회비용 추적")

session = session_selector()
if session is None:
    st.warning("먼저 **📥 Universe Upload** 에서 종목을 업로드하세요.")
    st.stop()

if st.button("🔄 새로고침 (최신 가격 + 재계산)", type="primary"):
    st.cache_data.clear()
    with st.spinner("최신 가격 수집 및 재계산 중…"):
        performance.refresh_all(session["id"], fetch=True)
    st.toast("새로고침 완료", icon="✅")

val = performance.screening_value(session["id"])
rs = performance.universe_rs_percentiles(session["id"])

# --- 헤드라인: 내 선별이 가치를 더했나? --------------------------------------
m1, m2, m3 = st.columns(3)
m1.metric(f"🟢 선택 평균 ({val['n_selected']}종목)", fmt_pct(val["selected_avg"]))
m2.metric(f"🔴 패스 평균 ({val['n_passed']}종목)", fmt_pct(val["passed_avg"]))
spread = (
    None if val["selected_avg"] is None or val["passed_avg"] is None
    else val["selected_avg"] - val["passed_avg"]
)
m3.metric("선별 가치 (선택 − 패스)", fmt_pct(spread),
          help="선택 종목이 패스 종목보다 평균적으로 얼마나 더(덜) 올랐는지")

st.divider()

# --- 기회비용 표 (모든 후보) -------------------------------------------------
st.subheader("기회비용 — 모든 후보 (선별일 → 현재)")
cf_rows = val["rows"]
if cf_rows:
    df = pd.DataFrame(
        [
            {
                "코드": r["code"],
                "종목": r["name"],
                "시장": r["market"],
                "업종": r.get("sector") or "",
                "결정": DECISION_LABEL.get(r["decision"], r["decision"]),
                "선별가": r.get("price_at_screening"),
                "현재가": r.get("latest_price"),
                "수익률%": None if r["counterfactual_pct"] is None else round(r["counterfactual_pct"], 1),
                "RS%": None if r["security_id"] not in rs else round(rs[r["security_id"]], 0),
                "기준일": r.get("price_date_actual"),
                "현재일": r.get("snapshot_date"),
            }
            for r in cf_rows
        ]
    ).sort_values("수익률%", ascending=False, na_position="last")
    st.dataframe(df, use_container_width=True, hide_index=True)
else:
    st.info("후보가 없습니다.")

st.divider()

# --- 보유 포지션 (평가손익 %) ------------------------------------------------
st.subheader("보유 포지션 (평가손익)")
positions = performance.refresh_positions(fetch=False)
if positions:
    pdf = pd.DataFrame(
        [
            {
                "코드": p["code"], "종목": p["name"],
                "매수일": p["entry_date"], "매수가": p["entry_price"],
                "현재가": p.get("latest_price"),
                "평가%": None if p["position_pct"] is None else round(p["position_pct"], 1),
                "수량": p.get("qty"),
            }
            for p in positions
        ]
    )
    st.dataframe(pdf, use_container_width=True, hide_index=True)
else:
    st.info("보유 중인 포지션이 없습니다. **💵 Trade Entry** 에서 매수를 기록하세요.")

st.divider()

# --- 청산 매매 (실현손익 %) --------------------------------------------------
st.subheader("청산 매매 (실현손익)")
closed = performance.closed_trades()
if closed:
    cdf = pd.DataFrame(
        [
            {
                "코드": t["code"], "종목": t["name"],
                "매수일": t["entry_date"], "매수가": t["entry_price"],
                "매도일": t["exit_date"], "매도가": t["exit_price"],
                "실현%": None if t["realized_pct"] is None else round(t["realized_pct"], 1),
            }
            for t in closed
        ]
    )
    st.dataframe(cdf, use_container_width=True, hide_index=True)
else:
    st.info("청산된 매매가 없습니다.")
