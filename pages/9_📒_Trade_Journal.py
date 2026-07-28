"""Page 9 — 매매일지 (엑셀형 편집 표 + 거래내역 파일 가져오기).

Trade Entry(page 5)가 '결정 시점 한 건 입력' 워크플로라면, 여기는 전체 매매를
노션/엑셀처럼 한 표에서 보고 직접 편집(추가·수정·삭제)하고, 증권사에서 내보낸
거래내역 CSV/Excel을 올려 자동 기록하는 곳이다. 세션에 종속되지 않는다.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import config
from core import env_store, ingest_trades, learning, trades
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
    # --- 저장 전 검증: 문제가 하나라도 있으면 아무것도 쓰지 않는다 -----------
    problems = []
    for _, row in edited.iterrows():
        rid = row.get("id")
        if pd.isna(rid) or _s(rid) == "":
            continue  # new rows are validated separately below
        label = f'#{int(rid)} {_s(row.get("코드")) or "?"}'
        if _num(row.get("매수가")) is None:
            problems.append(f"{label}: 매수가는 비우거나 0으로 둘 수 없습니다")
        if not _s(row.get("매수일")):
            problems.append(f"{label}: 매수일은 비울 수 없습니다")

    if problems:
        st.error("**저장 취소** — 아래 셀을 고친 뒤 다시 저장하세요 (아무것도 변경되지 않았습니다):\n\n"
                 + "\n".join(f"- {p}" for p in problems))
        st.stop()

    orig_ids = {int(i) for i in original["id"].dropna()}
    seen, inserted, updated = set(), 0, 0
    try:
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
    except Exception as e:  # noqa: BLE001 — show a friendly error, not a traceback
        st.error(f"저장 중 오류가 났습니다 (일부만 반영되었을 수 있음): {e}\n\n"
                 "표를 새로고침해 현재 상태를 확인한 뒤 다시 저장하세요.")
        st.stop()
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

# =============================================================================
# 토스증권 연동 (읽기 전용)
# =============================================================================
st.divider()
st.subheader("🔗 토스증권 연동 (읽기 전용)")
st.caption("체결내역을 매매일지로 자동 기록하고 보유종목을 조회합니다. "
           "**앱은 절대 주문을 내지 않습니다** (읽기 전용).")


def _toss_client():
    from core.brokers.toss import TossClient
    return TossClient()


def _toss_help():
    st.info(
        "연결이 안 되면 확인하세요:\n"
        "- **Client ID / Client Secret** 값을 정확히(앞뒤 공백 없이) 입력했는지\n"
        "- developers.tossinvest.com 콘솔에서 해당 앱이 **활성/승인** 상태인지\n"
        "- 콘솔에 **IP 허용목록(allowlist)** 을 설정했다면 현재 접속 IP가 포함됐는지\n"
        "- 잠시 후 재시도(요청이 몰리면 429). 위 빨간 메시지의 사유를 알려주시면 맞춰 도와드려요."
    )


with st.expander("① 키 설정 (Client ID / Client Secret)", expanded=not config.has_toss_keys()):
    st.caption("developers.tossinvest.com 콘솔의 **Client ID / Client Secret**. **로컬 .env 에만** 저장되고 "
               "화면·기록에 표시되지 않습니다.")
    in_key = st.text_input("Client ID", type="password", value="", key="toss_key_in")
    in_secret = st.text_input("Client Secret", type="password", value="", key="toss_secret_in")
    if st.button("저장"):
        if in_key:
            env_store.set_env_var("TOSS_APP_KEY", in_key)
        if in_secret:
            env_store.set_env_var("TOSS_APP_SECRET", in_secret)
        st.success("저장했습니다.")
        st.rerun()
    st.write("상태:", "🟢 설정됨" if config.has_toss_keys() else "⚪ 키 없음")

if not config.has_toss_keys():
    st.info("먼저 위 **① API 키 설정**에서 키를 저장하세요.")
else:
    if st.button("② 연결 테스트 · 계좌 불러오기"):
        try:
            st.session_state["toss_accounts"] = _toss_client().list_accounts()
            st.success(f"{len(st.session_state['toss_accounts'])}개 계좌 확인")
        except Exception as e:  # noqa: BLE001
            st.error(f"연결 실패: {e}")
            _toss_help()

    accts = st.session_state.get("toss_accounts") or []
    if accts:
        from core.brokers import toss as _toss
        sel = st.selectbox(
            "계좌 선택", accts,
            format_func=lambda a: f"{_toss.account_id(a)} · {a.get('accountNo', a.get('name', ''))}",
        )
        account_seq = _toss.account_id(sel)
        with st.expander("🔍 계좌 원본 (문제 있을 때 확인)"):
            st.json(accts)
            st.caption(f"X-Tossinvest-Account 헤더로 보낼 값: {account_seq}")
        if account_seq is None:
            st.error("계좌 식별자를 찾지 못했습니다. 위 '계좌 원본'에 보이는 키 이름을 알려주세요.")

        c1, c2 = st.columns([1, 1])
        with c2:
            months = st.number_input("체결내역 기간(개월)", 1, 24, 3)
        with c1:
            if st.button("③ 보유종목 불러오기", use_container_width=True):
                try:
                    items = _toss_client().get_holdings(account_seq)["items"]
                    st.session_state["toss_holdings"] = pd.DataFrame([
                        {"코드": it["symbol"], "종목": it["name"], "수량": it["quantity"],
                         "평균단가": it["avg_price"], "현재가": it["last_price"],
                         "평가금액": it["market_value"], "평가손익": it["profit_loss"]}
                        for it in items
                    ]) if items else pd.DataFrame()
                except Exception as e:  # noqa: BLE001
                    st.error(f"보유종목 조회 실패: {e}")

        if st.button("④ 체결내역 가져오기 → 매매일지", type="primary"):
            try:
                from core import toss_sync
                today = dt.date.today()
                frm = (today - dt.timedelta(days=int(months) * 31)).isoformat()
                orders = list(_toss_client().iter_closed_orders(
                    account_seq, date_from=frm, date_to=today.isoformat()))
                st.session_state["trade_import_result"] = toss_sync.import_toss_orders(orders)
                st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"체결내역 가져오기 실패: {e}")

        hdf = st.session_state.get("toss_holdings")
        if hdf is not None:
            st.caption("보유종목")
            if hdf.empty:
                st.info("보유종목이 없습니다.")
            else:
                st.dataframe(hdf, use_container_width=True, hide_index=True)
