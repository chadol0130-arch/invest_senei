"""Page 11 — 🧩 섹터 분석 (섹터 강도 · 일/주/월 변화 · 중복 종목).

키움 유니버스의 섹터별 최근 상승률을 시각화하고, 매일 갱신되는 세션들의 섹터 구성
변화(추가/제외 종목)를 일·주·월로 정리하며, 이전 세션과 중복된 종목을 보여준다.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import sectors
from core.db import engine, repo
from core.uiutil import session_selector

st.set_page_config(page_title="섹터 분석", page_icon="🧩", layout="wide")
engine.init_db()

st.title("🧩 섹터 분석")

session = session_selector()
if session is None:
    st.warning("먼저 **📥 Universe Upload** 에서 종목을 업로드하세요.")
    st.stop()

# --- 업종 자동 채우기 (키움 CSV에 업종이 없을 때) ----------------------------
_secs = repo.list_securities()
_missing = [s for s in _secs if not (s.get("sector") or "").strip()]
with st.expander(f"🔎 업종 자동 채우기 (미분류 {len(_missing)}종목)",
                 expanded=bool(_missing)):
    st.caption("키움 CSV에 업종이 없어도, 한국은 KRX 상장정보·미국은 yfinance에서 **업종을 자동 조회**해 채웁니다. "
               "미국 종목은 하나씩 조회해 다소 걸릴 수 있습니다.")
    if st.button("업종 조회·채우기 실행", disabled=not _missing):
        prog = st.progress(0.0, text="시작…")

        def _cb(done, total, code, sec):
            prog.progress(done / max(total, 1), text=f"{done}/{total} · {code} · {sec}")

        filled, attempted = sectors.backfill_sectors(only_missing=True, progress_cb=_cb)
        prog.progress(1.0, text="완료")
        st.success(f"{attempted}종목 중 {filled}개 업종을 채웠습니다.")
        st.rerun()

# =============================================================================
# ① 섹터 강도 (최근 상승률)
# =============================================================================
st.subheader("① 섹터 강도 — 최근 상승률")
window = st.radio("기간", list(sectors.WINDOW_DAYS), horizontal=True, index=1)
days = sectors.WINDOW_DAYS[window]

rows = sectors.sector_strength(session["id"], days)
priced = [r for r in rows if r["avg_return"] is not None]
if not priced:
    st.info("가격 데이터가 아직 없어 섹터 강도를 계산할 수 없습니다. "
            "업로드 시 가격이 수집되며, 섹터(업종)가 있는 CSV여야 분류됩니다.")
else:
    fig = go.Figure(go.Bar(
        x=[r["sector"] for r in priced],
        y=[round(r["avg_return"], 1) for r in priced],
        marker_color=["#2e7d32" if r["avg_return"] >= 0 else "#c62828" for r in priced],
        text=[f'{r["avg_return"]:+.1f}%' for r in priced],
        textposition="outside",
    ))
    fig.update_layout(title=f"섹터별 평균 {window} 상승률 (강→약)", height=420,
                      yaxis_title="%", margin=dict(t=50, b=40))
    st.plotly_chart(fig, use_container_width=True)

    df = pd.DataFrame([
        {"섹터": r["sector"], "종목수": r["n"],
         "평균상승%": None if r["avg_return"] is None else round(r["avg_return"], 1),
         "최고%": None if r["max_return"] is None else round(r["max_return"], 1),
         "최저%": None if r["min_return"] is None else round(r["min_return"], 1),
         "대표종목": ", ".join(r["top"])}
        for r in rows
    ])
    st.dataframe(df, use_container_width=True, hide_index=True)
    c1, c2 = st.columns(2)
    c1.metric("가장 강한 섹터", priced[0]["sector"], f'{priced[0]["avg_return"]:+.1f}%')
    c2.metric("가장 약한 섹터", priced[-1]["sector"], f'{priced[-1]["avg_return"]:+.1f}%')

# =============================================================================
# ② 일/주/월 변화 (세션 간 섹터 구성 · 추가/제외)
# =============================================================================
st.divider()
st.subheader("② 시간별 변화 — 섹터 구성 · 추가/제외 종목")
bucket_label = st.radio("단위", ["일별", "주별", "월별"], horizontal=True)
bucket = {"일별": "day", "주별": "week", "월별": "month"}[bucket_label]

timeline = sectors.sector_timeline(bucket)
if len(timeline) < 1:
    st.info("세션 기록이 없습니다.")
else:
    tl_df = pd.DataFrame([
        {"기간": r["bucket"], "종목수": r["n_codes"],
         "섹터구성": ", ".join(f"{s}:{n}" for s, n in
                            sorted(r["sectors"].items(), key=lambda x: -x[1])[:6]),
         "추가": len(r["added"]), "제외": len(r["removed"])}
        for r in timeline
    ])
    st.dataframe(tl_df, use_container_width=True, hide_index=True)

    # 종목수 추이 막대
    st.bar_chart(pd.DataFrame({"종목수": [r["n_codes"] for r in timeline]},
                              index=[r["bucket"] for r in timeline]))

    st.caption("기간별 추가/제외된 종목 (직전 기간 대비)")
    for r in reversed(timeline):
        if r["added"] or r["removed"]:
            with st.expander(f'{r["bucket"]} — ➕ {len(r["added"])} · ➖ {len(r["removed"])}'):
                st.write("**추가:** " + (", ".join(r["added"]) or "—"))
                st.write("**제외:** " + (", ".join(r["removed"]) or "—"))

# =============================================================================
# ③ 중복 종목 (이전 세션에 이미 등장)
# =============================================================================
st.divider()
st.subheader("③ 중복 종목 — 이전 세션에 이미 등장")
info = sectors.duplicate_info(session["id"])
if not info:
    st.success("이 세션에는 이전 세션과 중복된 종목이 없습니다.")
else:
    by_sid = {c["security_id"]: c for c in repo.list_candidates(session["id"])}
    dup_df = pd.DataFrame([
        {"코드": by_sid[sid]["code"], "종목": by_sid[sid]["name"],
         "섹터": by_sid[sid].get("sector") or "미분류",
         "최초 세션": meta.get("session_label"), "최초 일자": meta.get("screening_date")}
        for sid, meta in info.items() if sid in by_sid
    ])
    st.caption(f"{len(dup_df)}개 종목이 이전 세션에 있었습니다. **📈 Chart Review**에서 기본 제외됩니다.")
    st.dataframe(dup_df, use_container_width=True, hide_index=True)
