"""Page 9 — 매매일지 (엑셀형 편집 표 + 거래내역 파일 가져오기).

Trade Entry(page 5)가 '결정 시점 한 건 입력' 워크플로라면, 여기는 전체 매매를
노션/엑셀처럼 한 표에서 보고 직접 편집(추가·수정·삭제)하고, 증권사에서 내보낸
거래내역 CSV/Excel을 올려 자동 기록하는 곳이다. 세션에 종속되지 않는다.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from core import ingest_trades, learning, trades
from core.db import engine, repo
from core.uiutil import fmt_pct

st.set_page_config(page_title="매매일지", page_icon="📒", layout="wide")
engine.init_db()

st.title("📒 매매일지")
st.caption("전체 매매를 표에서 직접 편집(추가·수정·삭제)하고, 증권사 거래내역 파일을 가져올 수 있습니다.")

_COLS = ["id", "매수일", "코드", "종목", "수량", "매수가", "손절가",
         "목표가", "매도일", "매도가", "상태", "실현%", "논거"]


def _s(v) -> str:
    """Cell → clean string ('' for NaN/None)."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    s = str(v).strip()
    return "" if s.lower() == "nan" else s


def _num(v):
    """Cell → float, treating blank/NaN/0 as 'not set' (matches page-5 convention)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if (pd.isna(f) or f == 0) else f


def _trades_to_df(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=_COLS)
    return pd.DataFrame([
        {
            "id": t["trade_id"], "매수일": t["entry_date"], "코드": t["code"],
            "종목": t["name"], "수량": t["qty"], "매수가": t["entry_price"],
            "손절가": t["stop_price"], "목표가": t["target_price"],
            "매도일": t["exit_date"], "매도가": t["exit_price"], "상태": t["status"],
            "실현%": None if t["realized_pct"] is None else round(t["realized_pct"], 1),
            "논거": t["thesis"],
        }
        for t in rows
    ])


# --- 직전 가져오기 결과 (import 후 rerun을 견뎌 한 번 표시) -------------------
_last = st.session_state.pop("trade_import_result", None)
if _last is not None:
    st.success(f"가져오기 완료 — {len(_last)}건 처리")
    st.dataframe(pd.DataFrame(_last), use_container_width=True, hide_index=True)

# --- 요약 -------------------------------------------------------------------
stats = learning.aggregate_stats()
m1, m2, m3, m4 = st.columns(4)
m1.metric("전체 승률", fmt_pct(stats["win_rate"]) if stats["win_rate"] is not None else "—")
m2.metric("평균 수익(승)", fmt_pct(stats["avg_gain"]))
m3.metric("평균 손실(패)", fmt_pct(stats["avg_loss"]))
m4.metric("기대값", fmt_pct(stats["expectancy"]))

# =============================================================================
# 편집 표
# =============================================================================
st.subheader("매매 기록 (엑셀처럼 편집)")
st.caption("셀을 클릭해 수정 · 맨 아래 빈 행에 입력하면 추가 · 행 선택 후 휴지통으로 삭제. "
           "**매도가**를 채우면 상태가 자동으로 closed·실현%가 계산됩니다. 수정 후 반드시 **💾 저장**.")

original = _trades_to_df(trades.all_trades())

col_cfg = {
    "id": st.column_config.NumberColumn("id", disabled=True, help="내부 번호(자동)"),
    "매수일": st.column_config.TextColumn("매수일", help="YYYY-MM-DD"),
    "코드": st.column_config.TextColumn("코드", help="예: 005930 · AAPL"),
    "종목": st.column_config.TextColumn("종목"),
    "수량": st.column_config.NumberColumn("수량", format="%.0f"),
    "매수가": st.column_config.NumberColumn("매수가", format="%.2f"),
    "손절가": st.column_config.NumberColumn("손절가", format="%.2f"),
    "목표가": st.column_config.NumberColumn("목표가", format="%.2f"),
    "매도일": st.column_config.TextColumn("매도일", help="YYYY-MM-DD (비우면 보유중)"),
    "매도가": st.column_config.NumberColumn("매도가", format="%.2f", help="채우면 자동 청산"),
    "상태": st.column_config.TextColumn("상태", disabled=True),
    "실현%": st.column_config.NumberColumn("실현%", disabled=True, format="%.1f"),
    "논거": st.column_config.TextColumn("논거", width="large"),
}

edited = st.data_editor(
    original, num_rows="dynamic", use_container_width=True, hide_index=True,
    column_config=col_cfg, disabled=["id", "상태", "실현%"], key="trade_editor",
)

if st.button("💾 저장", type="primary"):
    orig_ids = {int(i) for i in original["id"].dropna()}
    seen, inserted, updated = set(), 0, 0
    for _, row in edited.iterrows():
        rid = row.get("id")
        code, entry_price = _s(row.get("코드")), _num(row.get("매수가"))
        if pd.isna(rid) or _s(rid) == "":  # new row
            if not code or not entry_price:
                continue  # incomplete new row — skip silently
            trades.add_trade(
                code, _s(row.get("종목")) or None,
                entry_date=_s(row.get("매수일")) or dt.date.today().isoformat(),
                entry_price=entry_price, qty=_num(row.get("수량")),
                thesis=_s(row.get("논거")),
                stop_price=_num(row.get("손절가")), target_price=_num(row.get("목표가")),
                exit_date=_s(row.get("매도일")) or None, exit_price=_num(row.get("매도가")),
            )
            inserted += 1
        else:
            rid = int(rid)
            seen.add(rid)
            trades.update_trade(
                rid, entry_date=_s(row.get("매수일")) or None, entry_price=entry_price,
                qty=_num(row.get("수량")), stop_price=_num(row.get("손절가")),
                target_price=_num(row.get("목표가")), exit_date=_s(row.get("매도일")) or None,
                exit_price=_num(row.get("매도가")), thesis=_s(row.get("논거")),
            )
            updated += 1
    deleted = 0
    for rid in orig_ids - seen:
        trades.delete_trade(rid)
        deleted += 1
    st.toast(f"저장됨 — 추가 {inserted} · 수정 {updated} · 삭제 {deleted}", icon="💾")
    st.rerun()

# =============================================================================
# 거래내역 파일 가져오기
# =============================================================================
st.divider()
st.subheader("📥 거래내역 파일 가져오기 (토스·증권사)")
st.caption("토스/증권사 앱·웹에서 내려받은 **거래내역(매매내역) CSV 또는 Excel**을 올리세요. "
           "매수는 새 기록으로, 매도는 같은 종목의 오래된 보유분과 자동으로 짝지어 청산됩니다.")

up = st.file_uploader("거래내역 파일", type=["csv", "xlsx", "xls"])
if up is not None:
    try:
        rows = ingest_trades.parse_trades_file(up, up.name)
    except Exception as e:  # noqa: BLE001
        st.error(f"파일을 읽지 못했습니다: {e}")
        rows = []
    if not rows:
        st.warning("매수/매도 행을 찾지 못했습니다. 컬럼명에 "
                   "**거래일자·종목코드·매매구분·수량·단가**가 있는지 확인하세요.")
    else:
        prev = pd.DataFrame([
            {"날짜": r.date, "코드": r.code, "종목": r.name,
             "구분": "매수" if r.side == "buy" else "매도", "수량": r.qty, "단가": r.price}
            for r in rows
        ])
        st.caption(f"{len(rows)}건 인식됨 — 미리보기")
        st.dataframe(prev, use_container_width=True, hide_index=True)
        if st.button("이 내용을 가져오기", type="primary"):
            st.session_state["trade_import_result"] = ingest_trades.import_trades(rows)
            st.rerun()
