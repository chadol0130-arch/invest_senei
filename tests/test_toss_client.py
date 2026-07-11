"""Offline tests for the Toss client — a fake session injects canned JSON."""
import pytest

from core.brokers import toss
from core.brokers.toss import TossClient, normalize_holding, order_to_row


class _Resp:
    def __init__(self, status=200, json_data=None, headers=None, text=""):
        self.status_code = status
        self._j = json_data or {}
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._j


class _FakeSession:
    """Minimal requests.Session stand-in with queued /orders pages."""

    def __init__(self, order_pages=None):
        self.token_calls = 0
        self.get_calls = []
        self._pages = list(order_pages or [])

    def post(self, url, data=None, headers=None, timeout=None):
        self.token_calls += 1
        assert url.endswith("/oauth2/token")
        assert data["grant_type"] == "client_credentials"
        assert data["client_id"] == "KEY" and data["client_secret"] == "SECRET"
        return _Resp(200, {"access_token": "tok123", "token_type": "Bearer", "expires_in": 3600})

    def get(self, url, headers=None, params=None, timeout=None):
        self.get_calls.append((url, headers, params))
        assert headers["Authorization"] == "Bearer tok123"
        # Real Toss responses are wrapped in a {"result": ...} envelope.
        if url.endswith("/api/v1/accounts"):
            return _Resp(200, {"result": [{"accountNo": "19701023097",
                                           "accountSeq": 7, "accountType": "BROKERAGE"}]})
        if url.endswith("/api/v1/holdings"):
            assert headers["X-Tossinvest-Account"] == "7"
            return _Resp(200, {"result": {"items": [{
                "symbol": "005930", "name": "삼성전자", "quantity": 10,
                "averagePurchasePrice": 60000, "lastPrice": 66000,
                "marketValue": {"amount": 660000}, "profitLoss": {"amount": 60000},
            }]}})
        if url.endswith("/api/v1/orders"):
            assert headers["X-Tossinvest-Account"] == "7"
            return _Resp(200, {"result": self._pages.pop(0)})
        return _Resp(404, {}, text="not found")


class _TokenErrorSession:
    """Returns an OAuth2 error body on the token call."""

    def __init__(self, status=401, body=None):
        self._status = status
        self._body = body if body is not None else {
            "error": "invalid_client", "error_description": "클라이언트 인증에 실패했습니다.",
        }

    def post(self, url, data=None, headers=None, timeout=None):
        return _Resp(self._status, self._body)


def _client(session):
    return TossClient(app_key="KEY", app_secret="SECRET",
                      base_url="https://openapi.tossinvest.com", session=session)


def test_token_error_surfaces_reason():
    c = _client(_TokenErrorSession())
    with pytest.raises(toss.TossError) as ei:
        c.list_accounts()
    msg = str(ei.value)
    assert "401" in msg
    assert "invalid_client" in msg  # the real Toss reason is shown, not swallowed
    assert "클라이언트 인증" in msg


def test_missing_keys_raises(monkeypatch):
    # No explicit keys and none in the environment → construction fails fast.
    monkeypatch.setattr(toss.config, "toss_credentials", lambda: ("", ""))
    with pytest.raises(toss.TossError):
        TossClient(app_key="", app_secret="", session=_FakeSession())


def test_token_is_cached_across_calls():
    s = _FakeSession()
    c = _client(s)
    c.list_accounts()
    c.list_accounts()
    assert s.token_calls == 1  # token reused, not re-issued


def test_list_accounts_and_holdings():
    s = _FakeSession()
    c = _client(s)
    accts = c.list_accounts()
    assert accts[0]["accountSeq"] == 7

    h = c.get_holdings(7)
    item = h["items"][0]
    assert item["symbol"] == "005930"
    assert item["avg_price"] == 60000 and item["last_price"] == 66000
    assert item["market_value"] == 660000 and item["profit_loss"] == 60000


def test_iter_closed_orders_paginates(monkeypatch):
    monkeypatch.setattr(toss.time, "sleep", lambda *_: None)
    pages = [
        {"orders": [{"orderId": "o1"}], "hasNext": True, "nextCursor": "c2"},
        {"orders": [{"orderId": "o2"}], "hasNext": False, "nextCursor": None},
    ]
    s = _FakeSession(order_pages=pages)
    c = _client(s)
    got = list(c.iter_closed_orders(7, date_from="2026-01-01", date_to="2026-03-31"))
    assert [o["orderId"] for o in got] == ["o1", "o2"]
    # second page requested with the cursor from the first
    assert s.get_calls[-1][2]["cursor"] == "c2"


def test_order_to_row_maps_filled_only():
    filled = {"orderId": "o1", "symbol": "AAPL", "side": "BUY",
              "orderedAt": "2026-01-05T10:00:00",
              "execution": {"filledQuantity": 5, "averageFilledPrice": 180.5,
                            "commission": 1, "tax": 0, "filledAt": "2026-01-05T10:00:01"}}
    row = order_to_row(filled)
    assert row["side"] == "buy" and row["code"] == "AAPL"
    assert row["qty"] == 5 and row["price"] == 180.5 and row["date"] == "2026-01-05"

    # An unfilled / canceled order (no execution) maps to None
    assert order_to_row({"orderId": "o2", "symbol": "AAPL", "side": "BUY",
                         "execution": {"filledQuantity": 0}}) is None


def test_account_id_picks_available_key():
    assert toss.account_id({"accountSeq": 7, "accountNo": "123"}) == 7
    # accountSeq absent → fall back to the next candidate key
    assert toss.account_id({"accountNo": "123-45"}) == "123-45"
    assert toss.account_id({"accountId": "AID"}) == "AID"
    assert toss.account_id({"unknown": 1}) is None
    assert toss.account_id({"accountSeq": ""}) is None  # blank ignored


def test_normalize_holding_handles_plain_numbers():
    row = normalize_holding({"symbol": "AAPL", "quantity": 3,
                             "averagePurchasePrice": 100, "lastPrice": 125,
                             "marketValue": 375, "profitLoss": 75})
    assert row["market_value"] == 375 and row["profit_loss"] == 75
