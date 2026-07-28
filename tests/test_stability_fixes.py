"""Regression tests for the stability-audit fixes (journal, imports, env)."""
from core import ingest_trades, toss_sync, trades
from core.db import repo
from core.env_store import set_env_var
from core.ingest_trades import TradeRow


# --- H1: journal edit must never null NOT-NULL columns ------------------------
def test_update_trade_keeps_entry_when_cleared(fresh_db):
    tid = trades.add_trade("AAPL", "Apple", entry_date="2026-07-01", entry_price=100.0, qty=10)
    # simulate the editor clearing 매수가/매수일 (page 9 maps blank/0 → None)
    trades.update_trade(tid, entry_price=None, entry_date=None, qty=7.0)
    t = repo.get_trade(tid)
    assert t["entry_price"] == 100.0   # kept, not nulled
    assert t["entry_date"] == "2026-07-01"
    assert t["qty"] == 7.0             # real edit applied


def test_update_trade_close_and_reopen(fresh_db):
    tid = trades.add_trade("AAPL", None, entry_date="2026-07-01", entry_price=100.0)
    trades.update_trade(tid, exit_date="2026-07-10", exit_price=110.0)
    t = repo.get_trade(tid)
    assert t["status"] == "closed" and round(t["realized_pct"], 1) == 10.0
    trades.update_trade(tid, exit_price=None)
    t = repo.get_trade(tid)
    assert t["status"] == "open" and t["realized_pct"] is None


# --- H2: file import is idempotent -------------------------------------------
def _buy(code="005930", date="2026-07-01", price=60000.0, qty=10.0):
    return TradeRow(date=date, code=code, name=None, side="buy", qty=qty, price=price)


def _sell(code="005930", date="2026-07-15", price=66000.0, qty=10.0):
    return TradeRow(date=date, code=code, name=None, side="sell", qty=qty, price=price)


def test_file_import_twice_no_duplicates(fresh_db):
    rows = [_buy(), _sell()]
    r1 = ingest_trades.import_trades(rows)
    assert [x["status"] for x in r1] == ["매수 기록", "매도 청산 (+10.0%)"]
    assert len(repo.list_trades()) == 1

    r2 = ingest_trades.import_trades(rows)  # same file again
    assert all(x["status"] == "이미 반영됨 (건너뜀)" for x in r2)
    assert len(repo.list_trades()) == 1     # still one trade, still closed once


def test_file_import_identical_fills_are_distinct(fresh_db):
    # two genuinely identical fills in ONE file must create two trades…
    rows = [_buy(), _buy()]
    ingest_trades.import_trades(rows)
    assert len(repo.list_trades()) == 2
    # …but re-importing the same file adds nothing
    ingest_trades.import_trades(rows)
    assert len(repo.list_trades()) == 2


def test_file_import_unmatched_sell_retries_later(fresh_db):
    only_sell = [_sell()]
    r1 = ingest_trades.import_trades(only_sell)
    assert "매칭 실패" in r1[0]["status"]
    # buy arrives later (wider export); re-importing the sell now closes it
    ingest_trades.import_trades([_buy()])
    r2 = ingest_trades.import_trades(only_sell)
    assert "매도 청산" in r2[0]["status"]
    assert repo.list_trades()[0]["status"] == "closed"


# --- M1/M2: toss sync dedup without order ids ---------------------------------
def _toss_order(side="BUY", order_id=None, price=100.0, qty=5.0,
                symbol="AAPL", when="2026-07-01T10:00:00"):
    o = {
        "side": side, "symbol": symbol,
        "execution": {"filledQuantity": qty, "averageFilledPrice": price,
                      "filledAt": when},
    }
    if order_id is not None:
        o["orderId"] = order_id
    return o


def test_toss_sync_without_order_ids_is_idempotent(fresh_db):
    orders = [_toss_order()]  # no orderId at all
    toss_sync.import_toss_orders(orders)
    toss_sync.import_toss_orders(orders)
    assert len(repo.list_trades()) == 1


def test_toss_unmatched_sell_not_consumed(fresh_db):
    sell = [_toss_order(side="SELL", order_id="S1", price=120.0,
                        when="2026-07-20T10:00:00")]
    r1 = toss_sync.import_toss_orders(sell)
    assert "매칭 실패" in r1[0]["status"]
    # after the buy syncs (wider window), the same sell must apply
    toss_sync.import_toss_orders([_toss_order(order_id="B1")])
    r2 = toss_sync.import_toss_orders(sell)
    assert "매도 청산" in r2[0]["status"]


def test_toss_order_id_aliases():
    from core.brokers.toss import order_to_row
    row = order_to_row(_toss_order() | {"order_no": "X99"})
    assert row["order_id"] == "X99"


# --- M4: env store encoding + atomicity ---------------------------------------
def test_env_store_survives_cp949_file(tmp_path):
    env = tmp_path / ".env"
    env.write_bytes("OPENDART_API_KEY=키123\n".encode("cp949"))  # hand-edited ANSI file
    set_env_var("NEW_KEY", "abc", env_path=env)
    text = env.read_text(encoding="utf-8")
    assert "NEW_KEY=abc" in text
    assert "OPENDART_API_KEY=" in text  # other keys preserved


def test_env_store_updates_in_place(tmp_path):
    env = tmp_path / ".env"
    set_env_var("A", "1", env_path=env)
    set_env_var("B", "2", env_path=env)
    set_env_var("A", "9", env_path=env)
    lines = env.read_text(encoding="utf-8").strip().splitlines()
    assert lines == ["A=9", "B=2"]
    assert not env.with_name(".env.tmp").exists()  # atomic temp cleaned up
