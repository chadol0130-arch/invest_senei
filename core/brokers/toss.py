"""Toss Securities Open API client — READ-ONLY account access.

Only GET endpoints are implemented (accounts, holdings, closed-order history).
Order placement/cancel/modify are intentionally NOT implemented so the app can
never trade on the user's behalf, even though the token technically permits it.

Auth: OAuth2 client_credentials — POST /oauth2/token with the app key/secret in
the form body → a short-lived bearer token (cached in-memory until near expiry).
Field names follow the official OpenAPI spec (openapi.tossinvest.com); mapping
is defensive so minor shape differences degrade gracefully.
"""
from __future__ import annotations

import time
from typing import Iterator, Optional

import requests

import config

_TOKEN_SKEW = 60  # refresh this many seconds before the token actually expires


class TossError(Exception):
    """Friendly error for any Toss API failure (auth, network, rate limit)."""


_ACCOUNT_ID_KEYS = ("accountSeq", "account_seq", "accountNo", "account_no",
                    "accountId", "accountNumber", "id", "seq")


def account_id(acct: dict):
    """The value to send in the ``X-Tossinvest-Account`` header, tolerating
    field-name differences across API responses. None if none found."""
    for key in _ACCOUNT_ID_KEYS:
        v = acct.get(key)
        if v is not None and str(v).strip() != "":
            return v
    return None


def _error_detail(resp) -> str:
    """Best-effort human reason from a Toss error response (OAuth2ErrorResponse)."""
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001 - not JSON
        return (getattr(resp, "text", "") or "")[:200] or "응답 본문 없음"
    if isinstance(body, dict):
        code = body.get("error") or body.get("code") or ""
        desc = body.get("error_description") or body.get("message") or ""
        detail = " ".join(p for p in (str(code), str(desc)) if p).strip()
        if detail:
            return detail
    return str(body)[:200]


class TossClient:
    def __init__(self, app_key: str | None = None, app_secret: str | None = None,
                 base_url: str | None = None, session=None, timeout: int = 20):
        env_key, env_secret = config.toss_credentials()
        self.app_key = (app_key or env_key).strip()
        self.app_secret = (app_secret or env_secret).strip()
        self.base_url = (base_url or config.TOSS_BASE_URL).rstrip("/")
        self._session = session or requests.Session()
        self._timeout = timeout
        self._token: str | None = None
        self._token_exp = 0.0
        if not (self.app_key and self.app_secret):
            raise TossError("토스 App Key/Secret이 설정되지 않았습니다.")

    # --- auth ---------------------------------------------------------------
    def _access_token(self) -> str:
        if self._token and time.monotonic() < self._token_exp - _TOKEN_SKEW:
            return self._token
        try:
            resp = self._session.post(
                f"{self.base_url}/oauth2/token",
                data={"grant_type": "client_credentials",
                      "client_id": self.app_key, "client_secret": self.app_secret},
                headers={"Content-Type": "application/x-www-form-urlencoded",
                         "Accept": "application/json"},
                timeout=self._timeout,
            )
        except requests.RequestException as e:
            raise TossError(f"토큰 요청 실패(네트워크): {e}") from e
        if resp.status_code != 200:
            raise TossError(f"토큰 발급 실패 ({resp.status_code}) — {_error_detail(resp)}")
        try:
            body = resp.json()
        except ValueError as e:
            raise TossError(f"토큰 응답이 JSON이 아닙니다: {resp.text[:200]}") from e
        self._token = body.get("access_token")
        self._token_exp = time.monotonic() + float(body.get("expires_in", 3000) or 3000)
        if not self._token:
            raise TossError("토큰 응답에 access_token이 없습니다.")
        return self._token

    # --- generic GET --------------------------------------------------------
    def _get(self, path: str, account_seq=None, params=None, _retries: int = 2) -> dict:
        headers = {"Authorization": f"Bearer {self._access_token()}"}
        if account_seq is not None:
            headers["X-Tossinvest-Account"] = str(account_seq)
        try:
            resp = self._session.get(f"{self.base_url}{path}", headers=headers,
                                     params=params, timeout=self._timeout)
        except requests.RequestException as e:
            raise TossError(f"요청 실패(네트워크): {e}") from e
        if resp.status_code == 429 and _retries > 0:
            try:  # Retry-After may legally be an HTTP-date, not a number
                delay = float(resp.headers.get("Retry-After", 1) or 1)
            except (TypeError, ValueError):
                delay = 1.0
            time.sleep(min(delay, 5))
            return self._get(path, account_seq, params, _retries - 1)
        if resp.status_code == 401:
            raise TossError(f"인증 실패(401) — {_error_detail(resp)}")
        if resp.status_code != 200:
            raise TossError(f"API 오류 ({resp.status_code}) {path}: {_error_detail(resp)}")
        try:
            data = resp.json()
        except ValueError as e:
            raise TossError(f"응답이 JSON이 아닙니다 ({path}): {resp.text[:200]}") from e
        # Toss wraps every payload in a {"result": ...} envelope — unwrap it.
        if isinstance(data, dict) and "result" in data:
            return data["result"]
        return data

    # --- endpoints (read-only) ---------------------------------------------
    def list_accounts(self) -> list[dict]:
        data = self._get("/api/v1/accounts")
        rows = data.get("accounts", data) if isinstance(data, dict) else data
        return rows if isinstance(rows, list) else [rows]

    def get_holdings(self, account_seq) -> dict:
        data = self._get("/api/v1/holdings", account_seq=account_seq)
        # result may be a dict with "items" or (defensively) a bare list
        raw = data.get("items") if isinstance(data, dict) else data
        items = [normalize_holding(it) for it in (raw or []) if isinstance(it, dict)]
        return {"overview": data if isinstance(data, dict) else {}, "items": items}

    def iter_closed_orders(self, account_seq, date_from=None, date_to=None,
                           page_limit: int = 100, max_pages: int = 50) -> Iterator[dict]:
        cursor = None
        for _ in range(max_pages):
            params = {"status": "CLOSED", "limit": page_limit}
            if date_from:
                params["from"] = date_from
            if date_to:
                params["to"] = date_to
            if cursor:
                params["cursor"] = cursor
            data = self._get("/api/v1/orders", account_seq=account_seq, params=params)
            raw = data.get("orders") if isinstance(data, dict) else data
            for order in (raw or []):
                if isinstance(order, dict):
                    yield order
            if not isinstance(data, dict) or not data.get("hasNext"):
                break
            cursor = data.get("nextCursor")
            if not cursor:
                break
            time.sleep(0.25)  # gentle on the account rate limit


# --- defensive field mapping -------------------------------------------------
def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _amount(v):
    """Numeric amount from a value that may be a number or a {'amount': ..} object."""
    if isinstance(v, dict):
        return _num(v.get("amount", v.get("amountAfterCost")))
    return _num(v)


def normalize_holding(item: dict) -> dict:
    return {
        "symbol": str(item.get("symbol", "")).strip(),
        "name": item.get("name"),
        "market": item.get("marketCountry") or item.get("currency"),
        "quantity": _num(item.get("quantity")),
        "avg_price": _num(item.get("averagePurchasePrice")),
        "last_price": _num(item.get("lastPrice")),
        "market_value": _amount(item.get("marketValue")),
        "profit_loss": _amount(item.get("profitLoss")),
    }


def order_to_row(order: dict) -> Optional[dict]:
    """Map a *filled* order to a normalized row, or None if not actually filled."""
    ex = order.get("execution") or {}
    qty, price = _num(ex.get("filledQuantity")), _num(ex.get("averageFilledPrice"))
    if not qty or not price:
        return None
    side = str(order.get("side", "")).upper()
    side = "buy" if side == "BUY" else ("sell" if side == "SELL" else "")
    if not side:
        return None
    when = ex.get("filledAt") or order.get("orderedAt") or ""
    # Tolerate id-field renames the same way account ids are tolerated —
    # an empty id would silently defeat the imported_orders dedup ledger.
    order_id = next(
        (str(order[k]) for k in ("orderId", "order_id", "orderNo", "order_no", "id")
         if order.get(k) not in (None, "")),
        "",
    )
    return {
        "order_id": order_id,
        "date": str(when)[:10],
        "code": str(order.get("symbol", "")).strip(),
        "side": side, "qty": qty, "price": price,
        "commission": _num(ex.get("commission")), "tax": _num(ex.get("tax")),
    }
