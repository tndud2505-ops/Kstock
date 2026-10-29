from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable


class HttpJsonTransport:
    def __init__(self, base_url: str, *, timeout_sec: float = 5.0) -> None:
        self.base_url = str(base_url or "").rstrip("/")
        self.timeout_sec = float(timeout_sec or 5.0)

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_sec) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw or "{}")
                return parsed if isinstance(parsed, dict) else {"ok": False, "error": raw}
            except Exception:
                return {"ok": False, "error": raw or str(exc)}
        except (TimeoutError, socket.timeout) as exc:
            return {"ok": False, "error": str(exc) or "timed out", "error_type": "timeout"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        try:
            parsed = json.loads(raw or "{}")
        except Exception as exc:
            return {"ok": False, "error": f"invalid_gateway_json: {exc}"}
        return parsed if isinstance(parsed, dict) else {"ok": False, "error": "gateway response must be an object"}


class KiwoomGatewayClient:
    kiwoom_session_port = True
    external_session_gateway = True

    def __init__(
        self,
        *,
        base_url: str,
        transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        timeout_sec: float = 5.0,
    ) -> None:
        self.base_url = str(base_url or "").rstrip("/")
        self.transport = transport or HttpJsonTransport(self.base_url, timeout_sec=timeout_sec)
        self._last_status: dict[str, Any] | None = None

    @property
    def raw_client(self) -> None:
        return None

    def request(self, payload: dict[str, Any]) -> dict[str, Any]:
        return dict(self.transport(dict(payload)) or {})

    def gateway_status(self, *, refresh: bool = False) -> dict[str, Any]:
        if self._last_status is not None and not refresh:
            return dict(self._last_status)
        status = self.request({"action": "status"})
        status.setdefault("backend", "external_gateway")
        status.setdefault("connected", False)
        self._last_status = dict(status)
        return status

    def is_connected(self) -> bool:
        return bool(self.gateway_status(refresh=True).get("connected"))

    def ensure_login(self) -> None:
        if not self.is_connected():
            raise RuntimeError(str(self.gateway_status().get("error") or "Kiwoom session gateway is not connected."))

    def login(self, timeout_sec: float = 60.0) -> None:
        payload = self.request({"action": "connect", "timeout_sec": timeout_sec, "confirm_connect": True})
        self._last_status = None
        if not bool(payload.get("ok")):
            raise RuntimeError(str(payload.get("error") or "Gateway connect failed."))

    def backend_status(self) -> dict[str, Any]:
        return self.gateway_status(refresh=True)

    def get_account_numbers(self) -> list[str]:
        return [str(account) for account in list(self.gateway_status().get("accounts") or [])]

    def get_server_gubun(self) -> str:
        mode = str(self.gateway_status().get("server_mode") or "").strip().lower()
        if mode == "simulation":
            return "1"
        if mode == "real":
            return "0"
        return ""

    def get_gateway_account_snapshot(
        self,
        *,
        account_no: str = "",
        password: str = "",
        refresh: bool = False,
        include_holdings: bool = True,
        include_open_orders: bool = True,
        include_order_history: bool = True,
        order_date: str | None = None,
    ) -> dict[str, Any]:
        action = "account_snapshot_refresh" if refresh else "account_snapshot"
        return self.request(
            {
                "action": action,
                "account_no": account_no,
                "password": password,
                "include_holdings": include_holdings,
                "include_open_orders": include_open_orders,
                "include_order_history": include_order_history,
                "order_date": order_date,
            }
        )

    def _require_ok(self, payload: dict[str, Any], *, action: str) -> None:
        if bool(payload.get("ok", True)):
            return
        error = str(payload.get("error") or "").strip()
        reason = str(payload.get("reason") or "").strip()
        if error and reason and reason != error:
            message = f"{error}: {reason}"
        else:
            message = error or reason or f"Gateway {action} failed."

        requested_account_no = str(payload.get("requested_account_no") or "").strip()
        cached_account_no = str(payload.get("cached_account_no") or "").strip()
        requested_order_date = str(payload.get("requested_order_date") or "").strip()
        cached_order_history_date = str(payload.get("cached_order_history_date") or "").strip()
        context_parts: list[str] = []
        if requested_account_no:
            context_parts.append(f"requested_account_no={requested_account_no}")
        if cached_account_no:
            context_parts.append(f"cached_account_no={cached_account_no}")
        if requested_order_date:
            context_parts.append(f"requested_order_date={requested_order_date}")
        if cached_order_history_date:
            context_parts.append(f"cached_order_history_date={cached_order_history_date}")
        if context_parts:
            message = f"{message} ({', '.join(context_parts)})"

        raise RuntimeError(message)

    def _required_list(self, payload: dict[str, Any], *, field: str) -> list[dict[str, Any]]:
        self._require_ok(payload, action="account_snapshot")
        value = payload.get(field)
        if value is None and isinstance(payload.get("snapshot"), dict):
            value = payload["snapshot"].get(field)
        if value is None:
            raise RuntimeError(f"Gateway {field} unavailable.")
        return list(value or [])

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict[str, Any]:
        payload = self.get_gateway_account_snapshot(
            account_no=account_no,
            password=password,
            include_holdings=False,
            include_open_orders=False,
            include_order_history=False,
        )
        self._require_ok(payload, action="account_snapshot")
        snapshot = payload.get("snapshot")
        if not isinstance(snapshot, dict):
            raise RuntimeError("Gateway snapshot unavailable.")
        return dict(snapshot)

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict[str, Any]]:
        payload = self.get_gateway_account_snapshot(
            account_no=account_no,
            password=password,
            include_holdings=True,
            include_open_orders=False,
            include_order_history=False,
        )
        return self._required_list(payload, field="holdings")

    def get_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        payload = self.get_gateway_account_snapshot(
            account_no=account_no,
            include_holdings=False,
            include_open_orders=True,
            include_order_history=False,
        )
        return self._required_list(payload, field="open_orders")

    def get_account_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        return self.get_open_orders(account_no=account_no)

    def get_recent_order_history(
        self,
        *,
        account_no: str,
        password: str = "",
        order_date: str | None = None,
    ) -> list[dict[str, Any]]:
        payload = self.get_gateway_account_snapshot(
            account_no=account_no,
            password=password,
            include_holdings=False,
            include_open_orders=False,
            include_order_history=True,
            order_date=order_date,
        )
        return self._required_list(payload, field="order_history")

    def get_current_price(self, code: str) -> float | None:
        payload = self.request({"action": "quotes", "codes": [code], "mode": "live", "require_live": True})
        self._require_ok(payload, action="quotes")
        quotes = list(payload.get("quotes") or [])
        if not quotes:
            return None
        price = quotes[0].get("price")
        if price is None:
            return None
        return float(price)

    def get_current_prices(self, codes: list[str]) -> dict[str, float | None]:
        normalized_codes = [str(code or "").strip().upper()[-6:] for code in codes if str(code or "").strip()]
        payload = self.request({"action": "quotes", "codes": normalized_codes, "mode": "live", "require_live": True})
        self._require_ok(payload, action="quotes")
        quotes = list(payload.get("quotes") or [])
        price_by_code: dict[str, float | None] = {}
        for row in quotes:
            if not isinstance(row, dict):
                continue
            code = str(row.get("code") or "").strip().upper()[-6:]
            if not code:
                continue
            price = row.get("price")
            if price is None:
                price_by_code[code] = None
                continue
            price_by_code[code] = float(price)
        return price_by_code

    def get_daily(self, code: str, end_yyyymmdd: str | None = None) -> list[dict[str, Any]]:
        payload = self.request(
            {
                "action": "daily_bars",
                "code": code,
                "end_yyyymmdd": end_yyyymmdd,
            }
        )
        self._require_ok(payload, action="daily_bars")
        rows = payload.get("daily")
        if rows is None:
            rows = payload.get("records")
        if rows is None:
            raise RuntimeError("Gateway daily_bars unavailable.")
        return [dict(row) for row in list(rows or []) if isinstance(row, dict)]

    def get_foreign_avg_prices(
        self,
        code: str,
        end_yyyymmdd: str,
        windows: tuple[int, int, int] = (5, 20, 40),
    ) -> dict[str, float | None]:
        payload = self.request(
            {
                "action": "foreign_avg_prices",
                "code": code,
                "end_yyyymmdd": end_yyyymmdd,
                "windows": list(windows),
            }
        )
        self._require_ok(payload, action="foreign_avg_prices")
        foreign_avg = payload.get("foreign_avg")
        if not isinstance(foreign_avg, dict):
            raise RuntimeError("Gateway foreign_avg_prices unavailable.")
        return {
            str(key): (float(value) if value is not None else None)
            for key, value in foreign_avg.items()
        }

    def get_foreign_avg_price_source(
        self,
        code: str,
        end_yyyymmdd: str,
        count: int = 200,
    ) -> list[dict[str, Any]]:
        payload = self.request(
            {
                "action": "foreign_avg_price_source",
                "code": code,
                "end_yyyymmdd": end_yyyymmdd,
                "count": count,
            }
        )
        self._require_ok(payload, action="foreign_avg_price_source")
        rows = payload.get("foreign_source")
        if rows is None:
            raise RuntimeError("Gateway foreign_avg_price_source unavailable.")
        return [dict(row) for row in list(rows or []) if isinstance(row, dict)]

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict[str, Any]]:
        payload = self.request({"action": "chejan_events", "limit": limit})
        return self._required_list(payload, field="events")

    def submit_stock_order(
        self,
        *,
        account_no: str,
        code: str,
        side: str,
        qty: int,
        price: int | float = 0,
        hoga: str = "00",
        screen_no: str = "8200",
        rqname: str | None = None,
        order_no: str = "",
        entry_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        status = self.gateway_status(refresh=True)
        gateway_session_id = str(status.get("session_id") or "").strip()
        idempotency_key = str(rqname or "") or "broker-{session}-{side}-{code}-{ts}-{nonce}".format(
            session=gateway_session_id or "unknown",
            side=str(side or "").strip().lower(),
            code=str(code or "").strip().upper(),
            ts=int(time.time() * 1000),
            nonce=uuid.uuid4().hex[:10],
        )
        normalized_side = str(side or "").strip().lower()
        cancel_requested = normalized_side in {"cancel_buy", "buy_cancel", "cancel_sell", "sell_cancel"}
        normalized_hoga = str(hoga or "00").strip() or "00"
        price_type = "market" if normalized_hoga == "03" and not cancel_requested else "limit"
        payload = self.request(
            {
                "action": "order_cancel" if cancel_requested else "order_submit",
                "account_no": account_no,
                "code": code,
                "side": side,
                "qty": qty,
                "remaining_qty": qty,
                "price": price,
                "price_type": price_type,
                "limit_price": price,
                "hoga": normalized_hoga,
                "screen_no": screen_no,
                "rqname": rqname,
                "order_no": order_no,
                "confirm_live": True,
                "gateway_session_id": gateway_session_id,
                "idempotency_key": idempotency_key,
                "entry_context": dict(entry_context or {}),
            }
        )
        timeout_error = str(payload.get("error_type") or "").strip().lower() == "timeout"
        timeout_text = "timed out" in str(payload.get("error") or "").strip().lower()
        if (timeout_error or timeout_text) and not str(payload.get("status") or "").strip():
            payload.setdefault("accepted", False)
            payload["submitted"] = True
            payload["status"] = "RECONCILIATION_REQUIRED"
            payload["reason"] = str(
                payload.get("reason")
                or payload.get("error")
                or "Gateway order submit timed out. Reconcile Gateway journal, open orders, order history, or Chejan before retrying."
            )
        broker_response = payload.get("broker_response")
        if isinstance(broker_response, dict):
            payload.setdefault("ret_code", broker_response.get("ret_code"))
            payload.setdefault("request_name", broker_response.get("request_name") or payload.get("request_id"))
        else:
            payload.setdefault("request_name", payload.get("request_id") or "")
        payload.setdefault("accepted", False)
        payload.setdefault("submitted", False)
        return payload
