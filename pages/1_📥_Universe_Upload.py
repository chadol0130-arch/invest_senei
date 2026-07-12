"""Page 1 — 유니버스 업로드 & 데이터 자동 수집 (엑셀·중복제거·섹터 자동)."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from core import ingest, screening, sectors
from core.db import engine
from core.tickers import normalize

st.set_page_config(page_title="유니버스 업로드", page_icon="📥", layout="wide")
engine.init_db()

st.title("📥 유니버스 업로드 & 데이터 수집")
st.markdown(
    "**CSV 또는 Excel(.xlsx)** 에 티커(종목코드) 컬럼만 있으면 됩니다 (선택: 종목명·업종). "
    "한국 6자리(`005930`)·미국 심볼(`AAPL`). 업로드하면 **이전에 올린 종목은 자동 제외**하고 "
    "**섹터를 자동 조회**한 뒤, 📈 차트 선별의 날짜별 자리에 추가됩니다."
)

uploaded = st.file_uploader("종목 리스트 (CSV 또는 Excel)", type=["csv", "xlsx", "xls"])

col1, col2 = st.columns(2)
label = col1.text_input("세션 이름", value=f"스크리닝 {dt.date.today().isoformat()}")
screening_date = col2.date_input(
    "선별 기준일 (기회비용 추적의 기준점)", value=dt.date.today(),
    help="이 날짜의 종가(또는 직전 거래일)를 기준으로 선택/패스 종목의 수익률을 추적합니다.",
)

new_rows: list | None = None
if uploaded is not None:
    try:
        rows = ingest.parse_universe_file(uploaded, uploaded.name)
    except Exception as e:  # noqa: BLE001
        st.error(f"파일 파싱 실패: {e}")
        rows = None

    if rows == []:
        st.warning("종목을 찾지 못했습니다. 헤더에 `ticker`/`종목코드` 컬럼이 있는지 확인하세요.")
    elif rows:
        prior = screening.prior_candidate_codes()
        flags = ["중복(제외)" if normalize(r[0]).code in prior else "신규" for r in rows]
        new_rows = [r for r, f in zip(rows, flags) if f == "신규"]
        removed = len(rows) - len(new_rows)
        st.success(f"{len(rows)}개 인식 · **신규 {len(new_rows)}** · 이전과 중복 제거 {removed}")
        prev = pd.DataFrame(
            [{"ticker": r[0], "name": r[1], "sector": r[2], "구분": f}
             for r, f in zip(rows, flags)]
        )
        st.dataframe(prev, use_container_width=True, height=240, hide_index=True)
        if not new_rows:
            st.info("이 파일의 종목은 모두 이전 세션에 이미 있습니다. 새로 추가할 종목이 없습니다.")

if st.button("🚀 수집 시작 (신규만 · 가격+섹터 자동)", type="primary", disabled=not new_rows):
    prog = st.progress(0.0, text="가격 수집 시작…")

    def cb(done: int, total: int, code: str, status: str) -> None:
        prog.progress(done / max(total, 1), text=f"가격 {done}/{total} · {code} · {status}")

    session_id, results = ingest.ingest_universe(
        new_rows, label, screening_date.isoformat(),
        source_csv=getattr(uploaded, "name", None), progress_cb=cb,
    )
    st.session_state["active_session_id"] = session_id
    prog.progress(1.0, text="가격 완료")

    # 선별 전에 섹터 자동 조회 (신규 종목만)
    sprog = st.progress(0.0, text="섹터 조회 중…")

    def scb(done: int, total: int, code: str, sec: str) -> None:
        sprog.progress(done / max(total, 1), text=f"섹터 {done}/{total} · {code} · {sec}")

    filled, attempted = sectors.fill_session_sectors(session_id, scb)
    sprog.progress(1.0, text="섹터 완료")

    ok = sum(1 for r in results if r["status"] == "ok")
    st.success(f"세션 #{session_id} 생성 · 신규 {len(new_rows)}종목 · "
               f"가격 {ok}/{len(results)} · 섹터 {filled}/{attempted} 채움")

    from core.db import repo
    res_df = pd.DataFrame([
        {"code": c["code"], "name": c["name"], "market": c["market"],
         "섹터": c.get("sector") or "미분류"}
        for c in repo.list_candidates(session_id)
    ])
    st.dataframe(res_df, use_container_width=True, hide_index=True)
    if ok < len(results):
        st.warning("일부 종목 가격 수집 실패 — 티커 형식/네트워크를 확인하세요.")
    st.info("➡️ **📈 Chart Review** 상단의 날짜 자리에서 이 세션을 선별하세요. "
            "**🧩 Sector Analysis**에서 섹터 강도를 봅니다.")
