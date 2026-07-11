"""Page 1 — 유니버스 업로드 & 데이터 자동 수집."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from core import ingest, sectors
from core.db import engine, repo

st.set_page_config(page_title="유니버스 업로드", page_icon="📥", layout="wide")
engine.init_db()

st.title("📥 유니버스 업로드 & 데이터 수집")
st.markdown(
    "CSV에 **티커(종목코드)** 컬럼만 있으면 됩니다 (선택: 종목명). "
    "한국은 6자리 코드(`005930`), 미국은 심볼(`AAPL`). "
    "예시 파일: `data/samples/sample_universe.csv`"
)

uploaded = st.file_uploader("종목 리스트 CSV", type=["csv"])

col1, col2 = st.columns(2)
label = col1.text_input("세션 이름", value=f"스크리닝 {dt.date.today().isoformat()}")
screening_date = col2.date_input(
    "선별 기준일 (기회비용 추적의 기준점)", value=dt.date.today(),
    help="이 날짜의 종가(또는 직전 거래일)를 기준으로 선택/패스 종목의 수익률을 추적합니다.",
)

rows = None
if uploaded is not None:
    try:
        rows = ingest.parse_universe_csv(uploaded)
        if not rows:
            st.warning("CSV에서 종목을 찾지 못했습니다. 헤더에 `ticker` 컬럼이 있는지 확인하세요.")
        else:
            st.success(f"{len(rows)}개 종목 인식됨")
            st.dataframe(
                pd.DataFrame(rows, columns=["ticker", "name", "sector"]),
                use_container_width=True, height=240,
            )
    except Exception as e:  # noqa: BLE001
        st.error(f"CSV 파싱 실패: {e}")

disabled = not rows
if st.button("🚀 수집 시작 (Ingest & Fetch)", type="primary", disabled=disabled):
    prog = st.progress(0.0, text="시작…")

    def cb(done: int, total: int, code: str, status: str) -> None:
        prog.progress(done / max(total, 1), text=f"{done}/{total} · {code} · {status}")

    session_id, results = ingest.ingest_universe(
        rows, label, screening_date.isoformat(),
        source_csv=getattr(uploaded, "name", None), progress_cb=cb,
    )
    st.session_state["active_session_id"] = session_id
    prog.progress(1.0, text="완료")

    ok = sum(1 for r in results if r["status"] == "ok")
    st.success(f"세션 #{session_id} 생성 · 가격 수집 성공 {ok}/{len(results)}")

    # 섹터·중복(이전 세션 등장) 표기
    cands = repo.list_candidates(session_id)
    status_by_code = {r["code"]: r["status"] for r in results}
    dupes = sectors.duplicate_security_ids(session_id)
    res_df = pd.DataFrame([
        {
            "code": c["code"], "name": c["name"], "market": c["market"],
            "섹터": c.get("sector") or "미분류",
            "중복": "♻️ 중복" if c["security_id"] in dupes else "",
            "status": status_by_code.get(c["code"], ""),
        }
        for c in cands
    ])
    st.dataframe(res_df, use_container_width=True, hide_index=True)
    n_dupe = len(dupes)
    if n_dupe:
        st.caption(f"♻️ 이전 세션에 이미 등장한 종목 {n_dupe}개 — **📈 Chart Review**에서 기본 제외됩니다.")
    if ok < len(results):
        st.warning("일부 종목 수집 실패 — 티커 형식을 확인하거나 네트워크/시장을 점검하세요.")
    st.info("➡️ 좌측 **📈 Chart Review** 에서 차트를 확인하고 선별하세요. **🧩 Sector Analysis**에서 섹터 강도를 봅니다.")
