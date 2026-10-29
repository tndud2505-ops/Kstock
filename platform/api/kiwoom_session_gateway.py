from __future__ import annotations

import argparse
import contextlib
import html
import json
import math
import os
import queue
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from domains.execution.gateway_order_safety import GatewayOrderRequest, preview_gateway_order
from domains.execution.order_intent_journal import OrderIntentJournal
from domains.execution.order_store_infra import OrderStore

_KST = timezone(timedelta(hours=9))
_LIVE_MUTATING_ACTIONS = {"order_submit", "order_cancel"}


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _normalize_code(code: Any) -> str:
    text = str(code or "").strip().upper()
    if text.startswith("A") and len(text) >= 7:
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


def _normalize_order_side(side: Any) -> str:
    text = str(side or "").strip().upper()
    if text in {"BUY", "B"}:
        return "BUY"
    if text in {"SELL", "S"}:
        return "SELL"
    return text


def _safe_bool_call(default: bool, func: Callable[[], Any]) -> bool:
    with contextlib.suppress(Exception):
        return bool(func())
    return default


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    return text in {"1", "true", "yes", "y", "on"}


class KiwoomSessionGateway:
    """Long-lived owner of the Kiwoom session.

    HTTP/IPC worker threads enqueue requests here. The owner thread drains the
    queue and is the only thread that touches the Kiwoom client.
    """

    def __init__(
        self,
        client: Any,
        *,
        session_id: str | None = None,
        intent_journal: OrderIntentJournal | None = None,
        order_store: OrderStore | None = None,
        live_orders_enabled: bool = False,
        max_order_qty: int | None = None,
        max_order_value: float | None = None,
        max_request_queue_size: int = 200,
    ) -> None:
        self.client = client
        self.session_id = session_id or uuid.uuid4().hex
        self.started_at = _now_iso()
        self.intent_journal = intent_journal or OrderIntentJournal()
        self.order_store = order_store or OrderStore()
        self.live_orders_enabled = bool(live_orders_enabled)
        self.max_order_qty = max_order_qty
        self.max_order_value = max_order_value
        self.max_request_queue_size = max(0, int(max_request_queue_size or 0))
        self._last_account_snapshot_payload: dict[str, Any] | None = None
        self._last_account_snapshot_order_history_date: str | None = None
        self._last_status_payload: dict[str, Any] | None = None
        self._recent_chejan_events: list[dict[str, Any]] = []
        self._account_no_hint = ""
        self._account_password = ""
        self._soft_disconnect_active = False
        self.owner_thread_id = threading.get_ident()
        self._requests: queue.Queue[tuple[dict[str, Any], queue.Queue[dict[str, Any]]]] = queue.Queue(
            maxsize=self.max_request_queue_size
        )

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any]:
        action = str(request.get("action") or "status").strip().lower()
        if action == "status":
            return self._status()
        if action in {"connect", "login"}:
            return self._connect(request)
        if action == "disconnect":
            return self._disconnect(request)
        if action == "configure_live_orders":
            return self._configure_live_orders(request)
        if action == "configure_account":
            return self._configure_account(request)
        if action == "account_window":
            return self._account_window(request)
        if action == "account_snapshot":
            return self._cached_account_snapshot(request)
        if action == "account_snapshot_refresh":
            return self._account_snapshot(request)
        if action == "quotes":
            return self._quotes(request)
        if action in {"daily", "daily_bars"}:
            return self._daily_bars(request)
        if action == "foreign_avg_prices":
            return self._foreign_avg_prices(request)
        if action == "foreign_avg_price_source":
            return self._foreign_avg_price_source(request)
        if action == "order_preview":
            return self._order_preview_basic(request)
        if action == "order_submit":
            return self.submit_order(request) if self.live_orders_enabled else self._order_submit_blocked()
        if action == "order_cancel":
            return self.cancel_order(request)
        if action == "chejan_events":
            return self._chejan_events(request)
        return self._base(ok=False, error=f"unknown action: {action}")

    def handle_request_from_worker_thread(self, request: dict[str, Any], *, timeout_sec: float = 30.0) -> dict[str, Any]:
        if threading.get_ident() == self.owner_thread_id:
            return self.handle_request(request)
        action = str(request.get("action") or "status").strip().lower()
        response_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
        queued_request = dict(request)
        queued_request["_gateway_started"] = False
        try:
            self._requests.put_nowait((queued_request, response_queue))
        except queue.Full:
            return self._queue_full_response(action)
        try:
            response = response_queue.get(timeout=timeout_sec)
        except queue.Empty:
            if action in _LIVE_MUTATING_ACTIONS:
                idempotency_key = str(request.get("idempotency_key") or "").strip()
                if bool(queued_request.get("_gateway_started")):
                    entry = self.intent_journal.get(idempotency_key) if idempotency_key else None
                    return self._base(
                        ok=False,
                        accepted=False,
                        status="RECONCILIATION_REQUIRED",
                        request_id=str((entry or {}).get("request_id") or ""),
                        idempotency_key=idempotency_key,
                        reason="Gateway owner thread started the live order request but did not return before the HTTP timeout. Reconcile via open orders, order history, or Chejan before retrying.",
                        submitted=True,
                    )
                queued_request["_gateway_cancelled"] = True
                return self._base(
                    ok=False,
                    accepted=False,
                    status="ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED",
                    idempotency_key=idempotency_key,
                    reason="Gateway owner thread did not start this live order request before timeout; the queued request was cancelled before broker submit.",
                    submitted=False,
                )
            if action == "status" and self._last_status_payload:
                payload = dict(self._last_status_payload)
                payload["generated_at"] = _now_iso()
                payload["stale"] = True
                payload["owner_thread_busy"] = True
                payload.update(self._request_queue_metrics())
                return payload
            return self._base(ok=False, error="gateway_owner_thread_timeout")
        return response

    def wait_for_pending_request(self, *, timeout_sec: float = 1.0) -> bool:
        deadline = time.monotonic() + max(0.0, timeout_sec)
        while time.monotonic() <= deadline:
            if not self._requests.empty():
                return True
            time.sleep(0.01)
        return not self._requests.empty()

    def drain_pending_requests_for_test(self, *, limit: int = 20) -> int:
        drained = 0
        for _ in range(max(0, int(limit or 0))):
            try:
                request, response_queue = self._requests.get_nowait()
            except queue.Empty:
                break
            try:
                action = str(request.get("action") or "status").strip().lower()
                if action in _LIVE_MUTATING_ACTIONS and bool(request.get("_gateway_cancelled")):
                    response = self._base(
                        ok=False,
                        accepted=False,
                        status="ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED",
                        idempotency_key=str(request.get("idempotency_key") or "").strip(),
                        reason="Timed-out live order request was cancelled before owner-thread execution.",
                        submitted=False,
                    )
                else:
                    request["_gateway_started"] = True
                    response = self.handle_request(request)
            except Exception as exc:  # pragma: no cover - defensive boundary
                response = self._base(ok=False, error=str(exc))
            response_queue.put(response)
            drained += 1
        return drained

    def _base(self, *, ok: bool = True, error: str | None = None, **extra: Any) -> dict[str, Any]:
        payload = {
            "ok": ok,
            "generated_at": _now_iso(),
            "session_id": self.session_id,
            "started_at": self.started_at,
            "source": "external_session_gateway",
        }
        if error:
            payload["error"] = error
        payload.update(extra)
        return payload

    def _request_queue_metrics(self) -> dict[str, int]:
        return {
            "request_queue_size": int(self._requests.qsize()),
            "request_queue_limit": int(self.max_request_queue_size),
        }

    def _queue_full_response(self, action: str) -> dict[str, Any]:
        metrics = self._request_queue_metrics()
        if action == "status" and self._last_status_payload:
            payload = dict(self._last_status_payload)
            payload["generated_at"] = _now_iso()
            payload["stale"] = True
            payload["owner_thread_busy"] = True
            payload["queue_full"] = True
            payload.update(metrics)
            return payload
        reason = "Gateway owner request queue is full."
        if action in _LIVE_MUTATING_ACTIONS:
            return self._base(
                ok=False,
                accepted=False,
                status="GATEWAY_QUEUE_FULL",
                reason=reason + " Live order was not queued or submitted.",
                submitted=False,
                **metrics,
            )
        return self._base(
            ok=False,
            status="GATEWAY_QUEUE_FULL",
            error="gateway_request_queue_full",
            reason=reason,
            **metrics,
        )

    def _underlying_backend_status(self) -> dict[str, Any]:
        if hasattr(self.client, "backend_status"):
            with contextlib.suppress(Exception):
                status = self.client.backend_status()
                if isinstance(status, dict):
                    return dict(status)
        connected = _safe_bool_call(False, self.client.is_connected) if hasattr(self.client, "is_connected") else False
        return {"backend": "unknown", "connected": connected}

    def _backend_status(self) -> dict[str, Any]:
        status = self._underlying_backend_status()
        if not self._soft_disconnect_active:
            return status
        actual_connected = bool(status.get("connected")) if "connected" in status else False
        payload = dict(status)
        payload["connected"] = False
        payload["primary_connected"] = False
        payload["server_mode"] = None
        payload["accounts"] = []
        payload["resolved_account_no"] = None
        payload["account_resolved"] = False
        payload["financial_snapshot_ready"] = False
        payload["password_configured"] = False
        payload["soft_disconnect_active"] = True
        payload["disconnect_mode"] = "session_cleared"
        payload["underlying_connected"] = actual_connected
        payload["reason"] = "Gateway 연결을 해제했습니다. 다시 로그인하기 전까지 조회와 Trading Center 연동을 차단합니다."
        return payload

    def _connected(self, backend_status: dict[str, Any] | None = None) -> bool:
        backend = backend_status if backend_status is not None else self._backend_status()
        if "connected" in backend:
            return bool(backend.get("connected"))
        return _safe_bool_call(False, self.client.is_connected) if hasattr(self.client, "is_connected") else False

    def _live_order_submit_available(self) -> bool:
        try:
            max_qty_ok = int(self.max_order_qty) > 0 if self.max_order_qty is not None else False
            max_value_ok = float(self.max_order_value) > 0 if self.max_order_value is not None else False
        except (TypeError, ValueError):
            return False
        return bool(
            self.live_orders_enabled
            and max_qty_ok
            and max_value_ok
        )

    def _accounts(self, *, connected: bool) -> list[str]:
        if not connected or not hasattr(self.client, "get_account_numbers"):
            return []
        with contextlib.suppress(Exception):
            return [str(account) for account in list(self.client.get_account_numbers() or [])]
        return []

    def _resolve_account_hint(self, account_hint: str, accounts: list[str]) -> str:
        hint = str(account_hint or "").strip()
        if not accounts:
            return hint if hint.isdigit() and len(hint) == 10 else ""
        if hint:
            exact = next((account for account in accounts if account == hint), None)
            if exact is not None:
                return exact
            prefix_matches = [account for account in accounts if account.startswith(hint)]
            if len(prefix_matches) == 1:
                return prefix_matches[0]
            contains_matches = [account for account in accounts if hint in account]
            if len(contains_matches) == 1:
                return contains_matches[0]
            return hint if hint.isdigit() and len(hint) == 10 else ""
        return accounts[0] if len(accounts) == 1 else ""

    def _server_mode(self, backend_status: dict[str, Any], *, connected: bool) -> str | None:
        mode = str(backend_status.get("server_mode") or "").strip()
        if mode:
            return mode
        if connected and hasattr(self.client, "get_server_gubun"):
            with contextlib.suppress(Exception):
                gubun = str(self.client.get_server_gubun() or "").strip()
                if gubun == "1":
                    return "simulation"
                if gubun:
                    return "real"
        if connected and str(backend_status.get("backend") or "").strip().lower() == "real":
            return "real"
        return None

    def _status(self) -> dict[str, Any]:
        backend = self._backend_status()
        connected = self._connected(backend)
        accounts = self._accounts(connected=connected)
        cached_payload = self._last_account_snapshot_payload or {}
        cached_snapshot = cached_payload.get("snapshot") if isinstance(cached_payload.get("snapshot"), dict) else {}
        resolved_account_no = str(
            cached_payload.get("resolved_account_no")
            or cached_snapshot.get("resolved_account_no")
            or cached_snapshot.get("account_no")
            or self._resolve_account_hint(self._account_no_hint, accounts)
            or self._account_no_hint
            or (accounts[0] if len(accounts) == 1 else "")
            or ""
        ).strip()
        payload = self._base(
            connected=connected,
            primary_connected=connected,
            backend=str(backend.get("backend") or "unknown"),
            server_mode=self._server_mode(backend, connected=connected),
            account_resolved=bool(resolved_account_no or accounts),
            resolved_account_no=resolved_account_no or None,
            financial_snapshot_ready=bool(cached_snapshot.get("financial_snapshot_ready")),
            password_configured=bool(cached_snapshot.get("password_configured")) or bool(self._account_password),
            last_account_snapshot_at=cached_payload.get("generated_at") or cached_snapshot.get("generated_at"),
            live_orders_enabled=bool(self.live_orders_enabled),
            max_order_qty=self.max_order_qty,
            max_order_value=self.max_order_value,
            accounts=accounts,
            capabilities={
                "quotes": connected,
                "daily_bars": connected and hasattr(self.client, "get_daily"),
                "account_snapshot": connected and bool(self._last_account_snapshot_payload),
                "order_preview": True,
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": connected and self._live_order_submit_available(),
                "chejan_events": connected and hasattr(self.client, "drain_chejan_events"),
            },
            **self._request_queue_metrics(),
        )
        if self._soft_disconnect_active:
            payload["status"] = "DISCONNECTED"
            payload["soft_disconnect_active"] = True
            payload["reason"] = "Gateway 연결을 해제했습니다. 다시 로그인하기 전까지 조회와 Trading Center 연동을 차단합니다."
        self._last_status_payload = dict(payload)
        return payload

    def _connect(self, request: dict[str, Any]) -> dict[str, Any]:
        if self._soft_disconnect_active:
            actual_backend = self._underlying_backend_status()
            actual_connected = bool(actual_backend.get("connected")) if isinstance(actual_backend, dict) else False
            if actual_connected:
                self._soft_disconnect_active = False
                payload = self._status()
                payload["status"] = "CONNECTED"
                payload["login_requested"] = False
                payload["reconnected"] = True
                return payload
        if self._connected():
            payload = self._status()
            payload["status"] = "ALREADY_CONNECTED"
            payload["login_requested"] = False
            return payload
        if not _truthy(request.get("confirm_connect")):
            return self._base(
                ok=False,
                connected=False,
                status="CONNECT_CONFIRMATION_REQUIRED",
                reason="confirm_connect=true is required before Gateway can request Kiwoom login.",
                login_requested=False,
            )
        self._soft_disconnect_active = False
        timeout_sec = float(request.get("timeout_sec") or 60.0)
        try:
            request_login_only = _truthy(request.get("request_login_only"))
            if request_login_only and hasattr(self.client, "request_login"):
                self.client.request_login()
                payload = self._status()
                payload["status"] = "CONNECTED" if bool(payload.get("connected")) else "LOGIN_REQUESTED"
                payload["login_requested"] = True
                return payload
            elif hasattr(self.client, "login"):
                self.client.login(timeout_sec=timeout_sec)
            elif hasattr(self.client, "ensure_login"):
                self.client.ensure_login()
            else:
                return self._base(
                    ok=False,
                    connected=False,
                    status="CONNECT_UNSUPPORTED",
                    reason="Gateway client does not support login or ensure_login.",
                    login_requested=False,
                )
        except Exception as exc:
            return self._base(
                ok=False,
                connected=self._connected(),
                status="CONNECT_FAILED",
                error=str(exc),
                login_requested=True,
            )
        payload = self._status()
        payload["status"] = "CONNECTED" if bool(payload.get("connected")) else "CONNECT_FAILED"
        payload["login_requested"] = True
        if not bool(payload.get("connected")):
            payload["ok"] = False
            payload["reason"] = "Kiwoom login request completed but Gateway is still disconnected."
        return payload

    def _disconnect(self, request: dict[str, Any]) -> dict[str, Any]:
        if not _truthy(request.get("confirm_disconnect")):
            return self._base(
                ok=False,
                connected=self._connected(),
                status="DISCONNECT_CONFIRMATION_REQUIRED",
                reason="confirm_disconnect=true is required before Gateway can clear the current session state.",
                disconnected=False,
            )
        underlying_backend = self._underlying_backend_status()
        self._soft_disconnect_active = True
        self._account_no_hint = ""
        self._account_password = ""
        self._last_account_snapshot_payload = None
        self._last_account_snapshot_order_history_date = None
        self._recent_chejan_events = []
        payload = self._status()
        payload["status"] = "DISCONNECTED"
        payload["disconnected"] = True
        payload["memory_cleared"] = True
        payload["underlying_connected"] = bool(underlying_backend.get("connected")) if isinstance(underlying_backend, dict) else False
        payload["reason"] = "Gateway 연결을 해제했습니다. 다시 로그인하기 전까지 조회와 Trading Center 연동을 차단합니다."
        return payload

    def _configure_live_orders(self, request: dict[str, Any]) -> dict[str, Any]:
        if not _truthy(request.get("confirm_live_orders")):
            return self._base(
                ok=False,
                status="LIVE_ORDER_ARM_CONFIRMATION_REQUIRED",
                reason="confirm_live_orders=true is required before changing Gateway live order submit.",
                capabilities={"order_submit": self._live_order_submit_available()},
            )

        enable = _truthy(request.get("enable_live_orders"))
        if not enable:
            self.live_orders_enabled = False
            return self._base(
                status="LIVE_ORDERS_DISABLED",
                live_orders_enabled=False,
                max_order_qty=self.max_order_qty,
                max_order_value=self.max_order_value,
                capabilities={"order_submit": self._live_order_submit_available()},
            )

        try:
            max_order_qty = int(request.get("max_order_qty") or 0)
            max_order_value = float(request.get("max_order_value") or 0)
        except (TypeError, ValueError):
            return self._base(
                ok=False,
                status="LIVE_ORDER_CAPS_INVALID",
                reason="positive max_order_qty and max_order_value are required before live submit.",
                capabilities={"order_submit": self._live_order_submit_available()},
            )
        if max_order_qty <= 0 or max_order_value <= 0:
            return self._base(
                ok=False,
                status="LIVE_ORDER_CAPS_INVALID",
                reason="positive max_order_qty and max_order_value are required before live submit.",
                capabilities={"order_submit": self._live_order_submit_available()},
            )

        self.max_order_qty = max_order_qty
        self.max_order_value = max_order_value
        self.live_orders_enabled = True
        return self._base(
            status="LIVE_ORDERS_ENABLED",
            live_orders_enabled=True,
            max_order_qty=self.max_order_qty,
            max_order_value=self.max_order_value,
            capabilities={"order_submit": self._live_order_submit_available()},
        )

    def _configure_account(self, request: dict[str, Any]) -> dict[str, Any]:
        clear_requested = _truthy(request.get("clear"))
        requested_account_no = str(request.get("account_no") or request.get("account_hint") or "").strip()
        password = str(request.get("password") or "")
        connected = self._connected()
        accounts = self._accounts(connected=connected)
        account_no = self._resolve_account_hint(requested_account_no, accounts) or requested_account_no
        if clear_requested:
            self._account_no_hint = ""
            self._account_password = ""
            self._last_account_snapshot_payload = None
        else:
            if "account_no" in request or "account_hint" in request:
                self._account_no_hint = account_no
            if "password" in request:
                self._account_password = password
        return self._base(
            configured=True,
            account_no=self._account_no_hint or None,
            password_configured=bool(self._account_password),
            storage="process_memory",
        )

    def _account_window(self, request: dict[str, Any]) -> dict[str, Any]:
        if not hasattr(self.client, "show_account_window"):
            return self._base(
                ok=False,
                account_window_opened=False,
                reason="Gateway client does not support the Kiwoom account password window.",
            )
        if not _truthy(request.get("confirm_account_window")):
            return self._base(
                ok=False,
                account_window_opened=False,
                status="ACCOUNT_WINDOW_CONFIRMATION_REQUIRED",
                reason="confirm_account_window=true is required before Gateway can open the Kiwoom account password window.",
            )
        try:
            self.client.show_account_window()
        except Exception as exc:
            return self._base(ok=False, account_window_opened=False, error=str(exc))
        return self._base(account_window_opened=True, connected=self._connected())

    def _resolve_account_no(self, request: dict[str, Any], *, connected: bool) -> str:
        accounts = self._accounts(connected=connected)
        requested = str(request.get("account_no") or request.get("account_hint") or "").strip()
        if requested:
            return self._resolve_account_hint(requested, accounts)
        if self._account_no_hint:
            return self._resolve_account_hint(self._account_no_hint, accounts)
        cached_payload = self._last_account_snapshot_payload or {}
        cached_snapshot = cached_payload.get("snapshot") if isinstance(cached_payload.get("snapshot"), dict) else {}
        cached_hint = str(
            cached_payload.get("resolved_account_no")
            or cached_snapshot.get("resolved_account_no")
            or cached_snapshot.get("account_no")
            or ""
        ).strip()
        cached = self._resolve_account_hint(cached_hint, accounts)
        if cached:
            return cached
        return accounts[0] if len(accounts) == 1 else ""

    def _cached_account_snapshot(self, request: dict[str, Any] | None = None) -> dict[str, Any]:
        request = request or {}
        include_holdings = bool(request.get("include_holdings", True))
        include_open_orders = bool(request.get("include_open_orders", True))
        include_order_history = bool(request.get("include_order_history", True))
        if not self._last_account_snapshot_payload:
            return self._base(
                ok=False,
                connected=self._connected(),
                snapshot=None,
                holdings=None,
                open_orders=None,
                snapshot_available=False,
                cached=True,
                error="gateway_snapshot_unavailable",
            )
        payload = dict(self._last_account_snapshot_payload)
        snapshot = payload.get("snapshot") if isinstance(payload.get("snapshot"), dict) else {}
        requested_account_no = str(request.get("account_no") or request.get("account_hint") or "").strip()
        cached_account_no = str(
            payload.get("resolved_account_no")
            or snapshot.get("resolved_account_no")
            or snapshot.get("account_no")
            or ""
        ).strip()
        if requested_account_no and cached_account_no and requested_account_no != cached_account_no:
            return self._base(
                ok=False,
                connected=self._connected(),
                primary_connected=self._connected(),
                snapshot=None,
                holdings=None,
                open_orders=None,
                order_history=None,
                snapshot_available=False,
                cached=True,
                requested_account_no=requested_account_no,
                cached_account_no=cached_account_no,
                error="gateway_snapshot_unavailable",
                reason="Cached gateway snapshot belongs to a different account; refresh the requested account first.",
            )
        requested_order_date = str(request.get("order_date") or "").strip()
        cached_order_history_date = str(self._last_account_snapshot_order_history_date or "").strip()
        if include_order_history and requested_order_date and cached_order_history_date != requested_order_date:
            return self._base(
                ok=False,
                connected=self._connected(),
                primary_connected=self._connected(),
                snapshot=None,
                holdings=None,
                open_orders=None,
                order_history=None,
                snapshot_available=False,
                cached=True,
                requested_order_date=requested_order_date,
                cached_order_history_date=cached_order_history_date or None,
                error="gateway_snapshot_unavailable",
                reason="Cached gateway snapshot order history belongs to a different order_date; refresh the requested order date first.",
            )
        if not self._connected():
            payload["ok"] = False
            payload["connected"] = False
            payload["primary_connected"] = False
            payload["stale"] = True
            payload["error"] = "gateway_disconnected"
        if not include_holdings:
            payload.pop("holdings", None)
            if isinstance(snapshot, dict):
                snapshot = dict(snapshot)
                snapshot.pop("holdings", None)
                payload["snapshot"] = snapshot
            if isinstance(payload.get("errors"), dict) and "holdings" in payload["errors"]:
                trimmed_errors = dict(payload["errors"])
                trimmed_errors.pop("holdings", None)
                payload["errors"] = trimmed_errors
        if not include_open_orders:
            payload.pop("open_orders", None)
            if isinstance(snapshot, dict):
                snapshot = dict(payload.get("snapshot") or snapshot)
                snapshot.pop("open_orders", None)
                payload["snapshot"] = snapshot
            if isinstance(payload.get("errors"), dict) and "open_orders" in payload["errors"]:
                trimmed_errors = dict(payload["errors"])
                trimmed_errors.pop("open_orders", None)
                payload["errors"] = trimmed_errors
        if not include_order_history:
            payload.pop("order_history", None)
            if isinstance(payload.get("errors"), dict) and "order_history" in payload["errors"]:
                trimmed_errors = dict(payload["errors"])
                trimmed_errors.pop("order_history", None)
                payload["errors"] = trimmed_errors
        payload["cached"] = True
        payload["snapshot_available"] = bool(payload.get("snapshot"))
        return payload

    def _account_snapshot(self, request: dict[str, Any]) -> dict[str, Any]:
        backend = self._backend_status()
        connected = self._connected(backend)
        account_no = self._resolve_account_no(request, connected=connected)
        if not connected:
            return self._base(ok=False, connected=False, snapshot=None, holdings=None, open_orders=None, error="gateway_disconnected")
        if not account_no:
            return self._base(ok=False, connected=True, snapshot=None, holdings=None, open_orders=None, error="account_not_resolved")
        password = str(request.get("password") or self._account_password or "")
        if not password:
            return self._base(
                ok=False,
                connected=True,
                resolved_account_no=account_no,
                account_no=account_no,
                password_configured=False,
                snapshot=None,
                holdings=None,
                open_orders=None,
                error="account_password_required",
            )
        if str(request.get("account_no") or request.get("account_hint") or "").strip():
            self._account_no_hint = account_no
        if str(request.get("password") or ""):
            self._account_password = str(request.get("password") or "")
        snapshot: dict[str, Any] = {"account_no": account_no, "financial_snapshot_ready": False}
        holdings: list[dict[str, Any]] | None = None
        open_orders: list[dict[str, Any]] | None = None
        order_history: list[dict[str, Any]] | None = None
        errors: dict[str, str] = {}

        try:
            overview = self.client.get_account_overview(account_no=account_no, password=password)
            if isinstance(overview, dict):
                snapshot.update(dict(overview))
                financial_values = [
                    snapshot.get("deposit"),
                    snapshot.get("orderable_cash"),
                    snapshot.get("withdrawable_cash"),
                    snapshot.get("d2_estimated_cash"),
                    snapshot.get("total_eval_amount"),
                    snapshot.get("total_buy_amount"),
                    snapshot.get("total_pnl_amount"),
                ]
                snapshot["financial_snapshot_ready"] = any(value is not None for value in financial_values)
        except Exception as exc:
            errors["snapshot"] = str(exc)

        if not bool(snapshot.get("financial_snapshot_ready")):
            failure_reason = (
                "예수금/주문가능금 조회 결과가 비어 있습니다. 4자리 계좌 비밀번호를 다시 확인하거나 "
                "키움 계좌 비밀번호 창의 조회 비밀번호/AUTO를 확인하세요."
            )
            self._last_account_snapshot_payload = None
            self._last_account_snapshot_order_history_date = None
            return self._base(
                ok=False,
                connected=True,
                resolved_account_no=account_no,
                account_no=account_no,
                snapshot=snapshot,
                holdings=None,
                open_orders=None,
                order_history=None,
                errors=errors,
                cached=False,
                snapshot_available=False,
                password_configured=bool(password),
                financial_snapshot_ready=False,
                error="account_overview_unavailable",
                reason=failure_reason,
                next_step="계좌 비밀번호를 다시 확인한 뒤 잔고/보유 조회를 다시 실행하세요.",
            )

        if bool(request.get("include_holdings", True)):
            try:
                if hasattr(self.client, "get_account_holdings"):
                    holdings = list(self.client.get_account_holdings(account_no=account_no, password=password) or [])
            except Exception as exc:
                errors["holdings"] = str(exc)

        if bool(request.get("include_open_orders", True)):
            try:
                if hasattr(self.client, "get_open_orders"):
                    open_orders = list(self.client.get_open_orders(account_no=account_no) or [])
                elif hasattr(self.client, "get_account_open_orders"):
                    open_orders = list(self.client.get_account_open_orders(account_no=account_no) or [])
            except Exception as exc:
                errors["open_orders"] = str(exc)

        if bool(request.get("include_order_history", True)) and hasattr(self.client, "get_recent_order_history"):
            try:
                order_history = list(
                    self.client.get_recent_order_history(
                        account_no=account_no,
                        password=password,
                        order_date=request.get("order_date"),
                    )
                    or []
                )
            except Exception as exc:
                errors["order_history"] = str(exc)

        snapshot.setdefault("generated_at", _now_iso())
        snapshot.setdefault("resolved_account_no", account_no)
        snapshot["password_configured"] = bool(password) or bool(snapshot.get("password_configured"))
        if holdings is not None:
            snapshot["holdings"] = holdings
        if open_orders is not None:
            snapshot["open_orders"] = open_orders
        payload = self._base(
            connected=True,
            resolved_account_no=account_no,
            snapshot=snapshot,
            holdings=holdings,
            open_orders=open_orders,
            order_history=order_history,
            errors=errors,
            cached=False,
            snapshot_available=True,
        )
        self._last_account_snapshot_payload = dict(payload)
        self._last_account_snapshot_order_history_date = (
            str(request.get("order_date") or "").strip() if bool(request.get("include_order_history", True)) else None
        ) or None
        return payload

    def _quotes(self, request: dict[str, Any]) -> dict[str, Any]:
        codes = [_normalize_code(code) for code in list(request.get("codes") or []) if _normalize_code(code)]
        mode = str(request.get("mode") or "cache").strip().lower()
        live_requested = mode == "live" or bool(request.get("require_live"))
        connected = self._connected()
        quotes: list[dict[str, Any]] = []
        errors: list[str] = []
        if live_requested and connected and hasattr(self.client, "get_current_prices"):
            try:
                price_map = dict(self.client.get_current_prices(codes) or {})
                for code in codes:
                    missing = code not in price_map
                    if missing:
                        errors.append(f"{code}: missing_live_quote")
                    quotes.append(
                        {
                            "code": code,
                            "price": price_map.get(code),
                            "source": "live_partial" if missing else "live",
                            "at": _now_iso(),
                            "error": "missing_live_quote" if missing else None,
                        }
                    )
                return self._base(
                    connected=connected,
                    quotes=quotes,
                    feed_status="LIVE",
                    errors=errors,
                )
            except Exception as exc:
                errors.append(f"batch_quotes_failed: {exc}")
        for code in codes:
            if live_requested and connected and hasattr(self.client, "get_current_price"):
                try:
                    price = self.client.get_current_price(code)
                    quotes.append({"code": code, "price": price, "source": "live", "at": _now_iso(), "error": None})
                    continue
                except Exception as exc:
                    errors.append(f"{code}: {exc}")
                    quotes.append({"code": code, "price": None, "source": "live_error", "at": _now_iso(), "error": str(exc)})
                    continue
            reason = "live_quote_required" if live_requested else "cache_quote_unavailable"
            if live_requested and not connected:
                errors.append(f"{code}: live quote requested but Kiwoom session is disconnected")
            quotes.append({"code": code, "price": None, "source": "none", "at": _now_iso(), "error": reason})
        return self._base(
            connected=connected,
            quotes=quotes,
            feed_status="LIVE" if live_requested and connected else "DISCONNECTED" if live_requested else "CACHE_UNAVAILABLE",
            errors=errors,
        )

    def _json_safe_value(self, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool | int | str):
            return value
        if isinstance(value, float):
            return value if math.isfinite(value) else None
        if hasattr(value, "item"):
            with contextlib.suppress(Exception):
                return self._json_safe_value(value.item())
        if hasattr(value, "isoformat"):
            with contextlib.suppress(Exception):
                return value.isoformat()
        if isinstance(value, dict):
            return {str(key): self._json_safe_value(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._json_safe_value(item) for item in value]
        return str(value)

    def _daily_records(self, raw: Any) -> tuple[list[dict[str, Any]], list[str]]:
        raw_columns = getattr(raw, "columns", [])
        columns = [str(column) for column in list(raw_columns)]
        records: Any
        if hasattr(raw, "to_dict"):
            records = raw.to_dict("records")
        elif isinstance(raw, dict):
            records = raw.get("daily") or raw.get("records") or []
            if not columns and isinstance(records, list) and records and isinstance(records[0], dict):
                columns = [str(column) for column in records[0].keys()]
        elif isinstance(raw, (list, tuple)):
            records = list(raw)
            if not columns and records and isinstance(records[0], dict):
                columns = [str(column) for column in records[0].keys()]
        else:
            records = []
        safe_records: list[dict[str, Any]] = []
        for row in list(records or []):
            if isinstance(row, dict):
                safe_records.append({str(key): self._json_safe_value(value) for key, value in row.items()})
        return safe_records, columns

    def _daily_bars(self, request: dict[str, Any]) -> dict[str, Any]:
        code = _normalize_code(request.get("code"))
        end_yyyymmdd = str(
            request.get("end_yyyymmdd")
            or request.get("end_date")
            or datetime.now(_KST).strftime("%Y%m%d")
        ).strip()
        connected = self._connected()
        if not connected:
            return self._base(
                ok=False,
                connected=False,
                code=code or None,
                end_yyyymmdd=end_yyyymmdd,
                error="gateway_disconnected",
            )
        if not code:
            return self._base(ok=False, connected=True, error="code_required")
        if not hasattr(self.client, "get_daily"):
            return self._base(
                ok=False,
                connected=True,
                code=code,
                end_yyyymmdd=end_yyyymmdd,
                error="gateway_daily_bars_unavailable",
            )
        try:
            raw = self.client.get_daily(code, end_yyyymmdd=end_yyyymmdd)
        except TypeError:
            raw = self.client.get_daily(code, end_yyyymmdd)
        except Exception as exc:
            return self._base(
                ok=False,
                connected=True,
                code=code,
                end_yyyymmdd=end_yyyymmdd,
                error=str(exc),
            )
        records, columns = self._daily_records(raw)
        return self._base(
            connected=True,
            code=code,
            end_yyyymmdd=end_yyyymmdd,
            daily=records,
            rows=len(records),
            columns=columns,
            source="live_daily",
        )

    def _foreign_avg_prices(self, request: dict[str, Any]) -> dict[str, Any]:
        code = _normalize_code(request.get("code"))
        end_yyyymmdd = str(
            request.get("end_yyyymmdd")
            or request.get("end_date")
            or datetime.now(_KST).strftime("%Y%m%d")
        ).strip()
        windows = [int(window) for window in list(request.get("windows") or [5, 20, 40]) if str(window).strip()]
        connected = self._connected()
        if not connected:
            return self._base(ok=False, connected=False, code=code or None, end_yyyymmdd=end_yyyymmdd, error="gateway_disconnected")
        if not code:
            return self._base(ok=False, connected=True, error="code_required")
        if not hasattr(self.client, "get_foreign_avg_prices"):
            return self._base(
                ok=False,
                connected=True,
                code=code,
                end_yyyymmdd=end_yyyymmdd,
                error="gateway_foreign_avg_prices_unavailable",
            )
        try:
            raw = self.client.get_foreign_avg_prices(code, end_yyyymmdd=end_yyyymmdd, windows=tuple(windows))
        except TypeError:
            raw = self.client.get_foreign_avg_prices(code, end_yyyymmdd, tuple(windows))
        except Exception as exc:
            return self._base(ok=False, connected=True, code=code, end_yyyymmdd=end_yyyymmdd, error=str(exc))
        prices = self._json_safe_value(dict(raw or {}))
        return self._base(
            connected=True,
            code=code,
            end_yyyymmdd=end_yyyymmdd,
            windows=windows,
            foreign_avg=prices,
            source="live_foreign_avg_prices",
        )

    def _foreign_avg_price_source(self, request: dict[str, Any]) -> dict[str, Any]:
        code = _normalize_code(request.get("code"))
        end_yyyymmdd = str(
            request.get("end_yyyymmdd")
            or request.get("end_date")
            or datetime.now(_KST).strftime("%Y%m%d")
        ).strip()
        count = max(1, int(request.get("count") or 200))
        connected = self._connected()
        if not connected:
            return self._base(ok=False, connected=False, code=code or None, end_yyyymmdd=end_yyyymmdd, error="gateway_disconnected")
        if not code:
            return self._base(ok=False, connected=True, error="code_required")
        if not hasattr(self.client, "get_foreign_avg_price_source"):
            return self._base(
                ok=False,
                connected=True,
                code=code,
                end_yyyymmdd=end_yyyymmdd,
                error="gateway_foreign_avg_price_source_unavailable",
            )
        try:
            raw = self.client.get_foreign_avg_price_source(code, end_yyyymmdd=end_yyyymmdd, count=count)
        except TypeError:
            raw = self.client.get_foreign_avg_price_source(code, end_yyyymmdd, count)
        except Exception as exc:
            return self._base(ok=False, connected=True, code=code, end_yyyymmdd=end_yyyymmdd, error=str(exc))
        records, columns = self._daily_records(raw)
        return self._base(
            connected=True,
            code=code,
            end_yyyymmdd=end_yyyymmdd,
            count=count,
            foreign_source=records,
            rows=len(records),
            columns=columns,
            source="live_foreign_avg_source",
        )

    def _order_preview_basic(self, request: dict[str, Any]) -> dict[str, Any]:
        account_no = str(request.get("account_no") or "").strip()
        snapshot_payload = self._cached_account_snapshot()
        snapshot = snapshot_payload.get("snapshot") if isinstance(snapshot_payload.get("snapshot"), dict) else {}
        if not account_no:
            account_no = str(
                snapshot_payload.get("resolved_account_no")
                or snapshot.get("resolved_account_no")
                or snapshot.get("account_no")
                or ""
            ).strip()
        order_request = GatewayOrderRequest(
            account_no=account_no,
            code=str(request.get("code") or ""),
            side=str(request.get("side") or ""),
            qty=int(request.get("qty") or 0),
            price_type=str(request.get("price_type") or "limit"),
            limit_price=request.get("limit_price"),
            idempotency_key=str(request.get("idempotency_key") or ""),
            strategy_ref=str(request.get("strategy_ref") or ""),
        )
        preview = preview_gateway_order(
            snapshot=snapshot,
            request=order_request,
            max_order_qty=self.max_order_qty,
            max_order_value=self.max_order_value,
        )
        payload = preview.to_dict()
        if not bool(snapshot_payload.get("ok")):
            blockers = list(payload.get("blockers") or [])
            blockers.insert(0, "gateway snapshot is unavailable; refresh account snapshot first")
            payload["accepted"] = False
            payload["status"] = "PREVIEW_BLOCKED"
            payload["blockers"] = blockers
        elif account_no and str(snapshot.get("account_no") or snapshot.get("resolved_account_no") or "").strip() not in {
            "",
            account_no,
        }:
            blockers = list(payload.get("blockers") or [])
            blockers.insert(0, "cached gateway snapshot account does not match request account")
            payload["accepted"] = False
            payload["status"] = "PREVIEW_BLOCKED"
            payload["blockers"] = blockers
        if self.live_orders_enabled and not self._live_order_submit_available():
            blockers = list(payload.get("blockers") or [])
            blockers.append("gateway max order quantity/value caps are required before live submit")
            payload["accepted"] = False
            payload["status"] = "PREVIEW_BLOCKED"
            payload["blockers"] = blockers
        return self._base(
            **payload,
            capabilities={
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": self._live_order_submit_available(),
            },
        )

    def _order_submit_blocked(self) -> dict[str, Any]:
        return self._base(
            ok=False,
            accepted=False,
            status="NOT_IMPLEMENTED",
            reason="Gateway live order submit is disabled. Restart the Gateway with --live-orders only when live trading is intentionally armed.",
            submitted=False,
        )

    def _live_submit_contract_blockers(self, request: dict[str, Any]) -> list[str]:
        blockers: list[str] = []
        if not _truthy(request.get("confirm_live")):
            blockers.append("confirm_live=true is required before live gateway submit")
        if str(request.get("gateway_session_id") or "").strip() != self.session_id:
            blockers.append("gateway_session_id must match the active Gateway session")
        if not str(request.get("account_no") or "").strip():
            blockers.append("account_no is required before live gateway submit")
        if not self._live_order_submit_available():
            blockers.append("gateway max order quantity/value caps are required before live submit")
        return blockers

    def retry_allowed(self, idempotency_key: str) -> bool:
        return self.intent_journal.retry_allowed(idempotency_key)

    def _order_request_fingerprint(self, request: dict[str, Any]) -> dict[str, Any]:
        try:
            qty = int(request.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0
        try:
            limit_price = int(float(request.get("limit_price") or request.get("price") or 0))
        except (TypeError, ValueError):
            limit_price = 0
        return {
            "account_no": str(request.get("account_no") or "").strip(),
            "code": _normalize_code(request.get("code")),
            "side": _normalize_order_side(request.get("side")),
            "qty": qty,
            "price_type": str(request.get("price_type") or "limit").strip().lower(),
            "limit_price": limit_price,
            "hoga": str(request.get("hoga") or "00").strip() or "00",
            "order_no": str(request.get("order_no") or "").strip(),
            "entry_context": dict(request.get("entry_context") or {}),
        }

    def _order_signature(self, request: dict[str, Any]) -> tuple[str, str, str]:
        account_no = str(request.get("account_no") or "").strip()
        code = _normalize_code(request.get("code"))
        side = _normalize_order_side(request.get("side"))
        return account_no, code, side

    def _cancel_signature(self, request: dict[str, Any]) -> tuple[str, str, str, str]:
        account_no = str(request.get("account_no") or "").strip()
        code = _normalize_code(request.get("code"))
        side = str(request.get("side") or "").strip().lower()
        if side in {"buy", "b", "cancel_buy", "buy_cancel"}:
            normalized_side = "cancel_buy"
        elif side in {"sell", "s", "cancel_sell", "sell_cancel"}:
            normalized_side = "cancel_sell"
        else:
            normalized_side = side
        order_no = str(request.get("order_no") or "").strip()
        return account_no, code, normalized_side, order_no

    def _active_order_intent_for_request(
        self,
        request: dict[str, Any],
        *,
        exclude_idempotency_key: str = "",
    ) -> dict[str, Any] | None:
        account_no, code, side = self._order_signature(request)
        if not account_no or not code or side not in {"BUY", "SELL"}:
            return None
        excluded = str(exclude_idempotency_key or "").strip()
        for entry in self.intent_journal.active_entries():
            if excluded and str(entry.get("idempotency_key") or "").strip() == excluded:
                continue
            entry_request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
            entry_account, entry_code, entry_side = self._order_signature(entry_request)
            if (entry_account, entry_code, entry_side) == (account_no, code, side):
                return dict(entry)
        return None

    def _active_cancel_intent_for_request(
        self,
        request: dict[str, Any],
        *,
        exclude_idempotency_key: str = "",
    ) -> dict[str, Any] | None:
        account_no, code, side, order_no = self._cancel_signature(request)
        if not account_no or not code or side not in {"cancel_buy", "cancel_sell"} or not order_no:
            return None
        excluded = str(exclude_idempotency_key or "").strip()
        for entry in self.intent_journal.active_entries():
            if excluded and str(entry.get("idempotency_key") or "").strip() == excluded:
                continue
            entry_request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
            entry_account, entry_code, entry_side, entry_order_no = self._cancel_signature(entry_request)
            if (entry_account, entry_code, entry_side, entry_order_no) == (account_no, code, side, order_no):
                return dict(entry)
        return None

    def _cached_cancel_reconciliation_rows(self, request: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        payload = self._last_account_snapshot_payload or {}
        snapshot = payload.get("snapshot") if isinstance(payload.get("snapshot"), dict) else {}
        request_account = str(request.get("account_no") or "").strip()
        cached_account = str(
            payload.get("resolved_account_no")
            or snapshot.get("resolved_account_no")
            or snapshot.get("account_no")
            or ""
        ).strip()
        if request_account and cached_account and request_account != cached_account:
            return [], []
        open_orders_raw = payload.get("open_orders")
        if not isinstance(open_orders_raw, list):
            open_orders_raw = snapshot.get("open_orders") if isinstance(snapshot.get("open_orders"), list) else []
        order_history_raw = payload.get("order_history") if isinstance(payload.get("order_history"), list) else []
        open_orders = [dict(row) for row in list(open_orders_raw or []) if isinstance(row, dict)]
        order_history = [dict(row) for row in list(order_history_raw or []) if isinstance(row, dict)]
        return open_orders, order_history

    def _cached_chejan_reconciliation_rows(self, request: dict[str, Any]) -> list[dict[str, Any]]:
        request_account = str(request.get("account_no") or "").strip()
        rows: list[dict[str, Any]] = []
        for row in list(self._recent_chejan_events or []):
            if not isinstance(row, dict):
                continue
            row_account = str(row.get("account_no") or "").strip()
            if request_account and row_account and row_account != request_account:
                continue
            rows.append(dict(row))
        return rows

    def _reconcile_cached_cancel_intent(self, entry: dict[str, Any]) -> dict[str, Any]:
        idempotency_key = str(entry.get("idempotency_key") or "").strip()
        request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
        if not idempotency_key or str(request.get("action") or "").strip().lower() != "order_cancel":
            return dict(entry)
        open_orders, order_history = self._cached_cancel_reconciliation_rows(request)
        chejan_events = self._cached_chejan_reconciliation_rows(request)
        if not open_orders and not order_history and not chejan_events:
            return dict(entry)
        try:
            return self.intent_journal.reconcile_cancel_intent(
                idempotency_key,
                open_orders=open_orders,
                order_history=order_history,
                chejan_events=chejan_events,
            )
        except KeyError:
            return dict(entry)

    def _reconcile_order_store_order_intent(self, entry: dict[str, Any]) -> dict[str, Any]:
        idempotency_key = str(entry.get("idempotency_key") or "").strip()
        request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
        if not idempotency_key or str(request.get("action") or "").strip().lower() != "order_submit":
            return dict(entry)
        try:
            row = self.order_store.find_by_intent_idempotency_key(idempotency_key)
        except Exception:
            return dict(entry)
        if not isinstance(row, dict):
            return dict(entry)
        raw_status = str(row.get("status") or "").strip().upper()
        if not raw_status:
            return dict(entry)
        if raw_status == "PARTIAL":
            status = "PARTIALLY_FILLED"
        elif raw_status == "CANCELED":
            status = "CANCELLED"
        else:
            status = raw_status
        if status not in {"PARTIALLY_FILLED", "FILLED", "CANCELLED", "REJECTED", "EXPIRED"}:
            return dict(entry)
        try:
            return self.intent_journal.update(
                idempotency_key,
                status=status,
                reconciliation_source="order_store",
                reconciled_at=_now_iso(),
                broker_order_no=str(row.get("order_no") or "").strip() or None,
            )
        except KeyError:
            return dict(entry)

    def _reconcile_cached_order_submit_intent(self, entry: dict[str, Any]) -> dict[str, Any]:
        reconciled = self._reconcile_order_store_order_intent(entry)
        return reconciled if isinstance(reconciled, dict) else dict(entry)

    def _reconcile_cached_intent(self, entry: dict[str, Any]) -> dict[str, Any]:
        request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
        action = str(request.get("action") or "").strip().lower()
        if action == "order_cancel":
            return self._reconcile_cached_cancel_intent(entry)
        if action == "order_submit":
            return self._reconcile_cached_order_submit_intent(entry)
        return dict(entry)

    def _intent_is_terminal(self, entry: dict[str, Any]) -> bool:
        status = str(entry.get("status") or "").strip().upper()
        return status in {"FILLED", "CANCELLED", "REJECTED", "EXPIRED"}

    def _cancel_intent_is_terminal(self, entry: dict[str, Any]) -> bool:
        status = str(entry.get("status") or "").strip().upper()
        return status in {"FILLED", "CANCELLED", "REJECTED", "EXPIRED"}

    def _journal_entry_response(self, entry: dict[str, Any], *, submitted: bool = False) -> dict[str, Any]:
        status = str(entry.get("status") or "UNKNOWN").upper()
        effective_submitted = submitted or status in {
            "SUBMITTING",
            "RECONCILIATION_REQUIRED",
            "ACCEPTED",
            "PARTIALLY_FILLED",
        }
        return self._base(
            ok=status in {"ACCEPTED", "PREPARED", "SUBMITTING"},
            accepted=status == "ACCEPTED",
            status=status,
            request_id=str(entry.get("request_id") or ""),
            idempotency_key=str(entry.get("idempotency_key") or ""),
            entry_context=dict((entry.get("request") or {}).get("entry_context") or {}),
            broker_response=dict(entry.get("broker_response") or {}),
            reason=entry.get("reason"),
            submitted=effective_submitted,
            reconciliation_source=entry.get("reconciliation_source"),
        )

    def submit_order(self, request: dict[str, Any]) -> dict[str, Any]:
        request = dict(request)
        request.setdefault("action", "order_submit")
        if not self.live_orders_enabled:
            return self._order_submit_blocked()
        contract_blockers = self._live_submit_contract_blockers(request)
        if contract_blockers:
            return self._base(
                ok=False,
                accepted=False,
                status="LIVE_SUBMIT_BLOCKED",
                blockers=contract_blockers,
                submitted=False,
            )
        idempotency_key = str(request.get("idempotency_key") or "").strip()
        if not idempotency_key:
            return self._base(
                ok=False,
                accepted=False,
                status="REJECTED",
                reason="idempotency_key is required before live gateway submit",
                submitted=False,
            )
        existing = self.intent_journal.get(idempotency_key)
        if existing and str(existing.get("status") or "").upper() != "PREPARED":
            return self._journal_entry_response(self._reconcile_cached_intent(existing), submitted=False)
        if existing:
            existing_request = existing.get("request") if isinstance(existing.get("request"), dict) else {}
            if self._order_request_fingerprint(existing_request) != self._order_request_fingerprint(request):
                return self._base(
                    ok=False,
                    accepted=False,
                    status="IDEMPOTENCY_KEY_CONFLICT",
                    request_id=str(existing.get("request_id") or ""),
                    idempotency_key=idempotency_key,
                    reason="idempotency_key was already prepared for a different order request",
                    submitted=False,
                )
        active_duplicate = self._active_order_intent_for_request(
            request,
            exclude_idempotency_key=idempotency_key,
        )
        if active_duplicate:
            active_duplicate = self._reconcile_cached_intent(active_duplicate)
        if active_duplicate and self._intent_is_terminal(active_duplicate):
            active_duplicate = None
        if active_duplicate:
            return self._base(
                ok=False,
                accepted=False,
                status="LIVE_SUBMIT_BLOCKED",
                request_id=str(active_duplicate.get("request_id") or ""),
                idempotency_key=idempotency_key,
                active_idempotency_key=str(active_duplicate.get("idempotency_key") or ""),
                active_status=str(active_duplicate.get("status") or "").upper(),
                blockers=["active gateway order intent already exists"],
                submitted=False,
            )

        preview = self._order_preview_basic(request)
        if not bool(preview.get("accepted")):
            return self._base(
                ok=False,
                accepted=False,
                status="PREVIEW_BLOCKED",
                request_id=str(existing.get("request_id") or "") if existing else "",
                idempotency_key=idempotency_key,
                blockers=list(preview.get("blockers") or []),
                submitted=False,
            )

        entry = self.intent_journal.prepare(idempotency_key=idempotency_key, request=dict(request))
        self.intent_journal.mark_submitting(idempotency_key)
        try:
            broker_response = dict(
                self.client.submit_stock_order(
                    account_no=str(request.get("account_no") or ""),
                    code=_normalize_code(request.get("code")),
                    side=str(request.get("side") or "").strip().lower(),
                    qty=int(request.get("qty") or 0),
                    price=request.get("limit_price") or request.get("price") or 0,
                    hoga=str(request.get("hoga") or "00"),
                    order_no=str(request.get("order_no") or ""),
                )
                or {}
            )
        except TimeoutError as exc:
            updated = self.intent_journal.mark_reconciliation_required(idempotency_key, reason=str(exc))
            return self._base(
                ok=False,
                accepted=False,
                status="RECONCILIATION_REQUIRED",
                request_id=str(updated.get("request_id") or entry.get("request_id") or ""),
                idempotency_key=idempotency_key,
                reason=str(exc),
                submitted=True,
            )
        except Exception as exc:
            updated = self.intent_journal.mark_reconciliation_required(idempotency_key, reason=str(exc))
            return self._base(
                ok=False,
                accepted=False,
                status="RECONCILIATION_REQUIRED",
                request_id=str(updated.get("request_id") or entry.get("request_id") or ""),
                idempotency_key=idempotency_key,
                reason=str(exc),
                submitted=True,
            )

        if bool(broker_response.get("accepted")):
            updated = self.intent_journal.mark_accepted(idempotency_key, broker_response=broker_response)
            response = self._journal_entry_response(updated, submitted=True)
            response["broker_response"] = broker_response
            return response
        reason = f"Kiwoom order rejected (ret_code={broker_response.get('ret_code')})."
        updated = self.intent_journal.mark_rejected(idempotency_key, reason=reason, broker_response=broker_response)
        return self._journal_entry_response(updated, submitted=False)

    def cancel_order(self, request: dict[str, Any]) -> dict[str, Any]:
        request = dict(request)
        request.setdefault("action", "order_cancel")
        blockers: list[str] = []
        if not _truthy(request.get("confirm_live")):
            blockers.append("confirm_live=true is required before live gateway cancel")
        if str(request.get("gateway_session_id") or "").strip() != self.session_id:
            blockers.append("gateway_session_id must match the active Gateway session")
        if not str(request.get("account_no") or "").strip():
            blockers.append("account_no is required")
        code = _normalize_code(request.get("code"))
        if not code:
            blockers.append("code is required")
        order_no = str(request.get("order_no") or "").strip()
        if not order_no:
            blockers.append("original order number is required")
        try:
            remaining_qty = int(request.get("remaining_qty") or request.get("qty") or 0)
        except (TypeError, ValueError):
            remaining_qty = 0
        if remaining_qty <= 0:
            blockers.append("remaining quantity is required")
        idempotency_key = str(request.get("idempotency_key") or "").strip()
        if not idempotency_key:
            blockers.append("idempotency_key is required before live gateway cancel")
        if blockers:
            return self._base(ok=False, accepted=False, status="CANCEL_BLOCKED", blockers=blockers, submitted=False)
        if not self.live_orders_enabled:
            return self._base(
                ok=False,
                accepted=False,
                status="NOT_IMPLEMENTED",
                reason="Gateway live cancel is blocked until cancellation reconciliation tests pass.",
                submitted=False,
            )
        side = str(request.get("side") or "").strip().lower()
        if side in {"buy", "b"}:
            side = "cancel_buy"
        elif side in {"sell", "s"}:
            side = "cancel_sell"
        elif side not in {"cancel_buy", "buy_cancel", "cancel_sell", "sell_cancel"}:
            return self._base(
                ok=False,
                accepted=False,
                status="CANCEL_BLOCKED",
                blockers=["side must identify the original BUY or SELL order"],
                submitted=False,
            )
        existing = self.intent_journal.get(idempotency_key)
        if existing and str(existing.get("status") or "").upper() != "PREPARED":
            return self._journal_entry_response(existing, submitted=False)
        if existing:
            existing_request = existing.get("request") if isinstance(existing.get("request"), dict) else {}
            if self._order_request_fingerprint(existing_request) != self._order_request_fingerprint(request):
                return self._base(
                    ok=False,
                    accepted=False,
                    status="IDEMPOTENCY_KEY_CONFLICT",
                    request_id=str(existing.get("request_id") or ""),
                    idempotency_key=idempotency_key,
                    reason="idempotency_key was already prepared for a different cancel request",
                    submitted=False,
                )
        active_duplicate = self._active_cancel_intent_for_request(
            request,
            exclude_idempotency_key=idempotency_key,
        )
        if active_duplicate:
            active_duplicate = self._reconcile_cached_intent(active_duplicate)
            if self._cancel_intent_is_terminal(active_duplicate):
                return self._journal_entry_response(active_duplicate, submitted=False)
            return self._base(
                ok=False,
                accepted=False,
                status="CANCEL_BLOCKED",
                request_id=str(active_duplicate.get("request_id") or ""),
                idempotency_key=idempotency_key,
                active_idempotency_key=str(active_duplicate.get("idempotency_key") or ""),
                active_status=str(active_duplicate.get("status") or "").upper(),
                blockers=["active gateway cancel intent already exists"],
                submitted=False,
            )
        entry = self.intent_journal.prepare(idempotency_key=idempotency_key, request=dict(request))
        self.intent_journal.mark_submitting(idempotency_key)
        try:
            broker_response = dict(
                self.client.submit_stock_order(
                    account_no=str(request.get("account_no") or ""),
                    code=code,
                    side=side,
                    qty=remaining_qty,
                    price=0,
                    hoga=str(request.get("hoga") or "00"),
                    order_no=order_no,
                )
                or {}
            )
        except TimeoutError as exc:
            updated = self.intent_journal.mark_reconciliation_required(idempotency_key, reason=str(exc))
            return self._base(
                ok=False,
                accepted=False,
                status="RECONCILIATION_REQUIRED",
                request_id=str(updated.get("request_id") or entry.get("request_id") or ""),
                idempotency_key=idempotency_key,
                reason=str(exc),
                submitted=True,
            )
        except Exception as exc:
            updated = self.intent_journal.mark_reconciliation_required(idempotency_key, reason=str(exc))
            return self._base(
                ok=False,
                accepted=False,
                status="RECONCILIATION_REQUIRED",
                request_id=str(updated.get("request_id") or entry.get("request_id") or ""),
                idempotency_key=idempotency_key,
                reason=str(exc),
                submitted=True,
            )
        if bool(broker_response.get("accepted")):
            updated = self.intent_journal.mark_accepted(idempotency_key, broker_response=broker_response)
            response = self._journal_entry_response(updated, submitted=True)
            response["broker_response"] = broker_response
            return response
        reason = f"Kiwoom cancel rejected (ret_code={broker_response.get('ret_code')})."
        updated = self.intent_journal.mark_rejected(idempotency_key, reason=reason, broker_response=broker_response)
        return self._journal_entry_response(updated, submitted=False)

    def _chejan_events(self, request: dict[str, Any]) -> dict[str, Any]:
        limit = int(request.get("limit") or 200)
        connected = self._connected()
        if not connected:
            return self._base(
                ok=False,
                connected=False,
                events=[],
                error="gateway_disconnected",
            )
        if not hasattr(self.client, "drain_chejan_events"):
            return self._base(ok=False, events=[], error="chejan_events_unavailable")
        try:
            events = list(self.client.drain_chejan_events(limit=limit) or [])
        except Exception as exc:
            return self._base(ok=False, events=[], error=str(exc))
        if events:
            self._recent_chejan_events.extend(dict(row) for row in events if isinstance(row, dict))
            self._recent_chejan_events = self._recent_chejan_events[-500:]
        return self._base(events=events)


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _gateway_status_code(action: str, payload: dict[str, Any]) -> int:
    if action == "account_snapshot":
        return 200
    return 200 if payload.get("ok", True) else 409


def _html_response(handler: BaseHTTPRequestHandler, status: int, body_text: str) -> None:
    body = body_text.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _session_console_html(status: dict[str, Any]) -> str:
    status_json = json.dumps(status, ensure_ascii=False)
    session_id = html.escape(str(status.get("session_id") or ""))
    connected_label = "연결됨" if bool(status.get("connected")) else "로그인 필요"
    connected_class = " connected" if bool(status.get("connected")) else ""
    trading_url = "http://127.0.0.1:8000/autotrade"
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Kiwoom Gateway</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f4f7fb;
      --ink: #142033;
      --muted: #66758a;
      --line: #d8e0ea;
      --accent: #126c68;
      --danger: #b42318;
      --warn: #b76505;
      --ok: #16845f;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: Segoe UI, Malgun Gothic, Arial, sans-serif;
      letter-spacing: 0;
    }}
    header {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 18px;
      padding: 24px 34px 18px;
      border-bottom: 1px solid var(--line);
      background: #fff;
    }}
    h1 {{ margin: 0 0 6px; font-size: 24px; font-weight: 760; }}
    h2 {{ margin: 0 0 12px; font-size: 15px; }}
    p {{ margin: 0; color: var(--muted); line-height: 1.5; }}
    main {{
      display: grid;
      grid-template-columns: minmax(280px, 360px) minmax(0, 1fr);
      gap: 28px;
      padding: 24px 34px 34px;
    }}
    button, a.button {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 38px;
      padding: 0 14px;
      border: 1px solid var(--accent);
      border-radius: 6px;
      background: var(--accent);
      color: #fff;
      font: inherit;
      font-weight: 760;
      text-decoration: none;
      cursor: pointer;
    }}
    button.secondary, a.secondary {{ background: #fff; color: var(--accent); }}
    button:disabled {{ opacity: .55; cursor: wait; }}
    label {{ display: grid; gap: 6px; color: var(--muted); font-size: 12px; font-weight: 760; }}
    input, select {{
      width: 100%;
      height: 40px;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 0 10px;
      background: #fff;
      color: var(--ink);
      font: inherit;
    }}
    .status-pill {{
      align-self: start;
      min-width: 104px;
      padding: 8px 12px;
      border-left: 3px solid var(--warn);
      color: var(--warn);
      text-align: right;
      font-weight: 800;
    }}
    .status-pill.connected {{ border-left-color: var(--ok); color: var(--ok); }}
    .session-rail {{ display: grid; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }}
    .session-row {{
      display: grid;
      grid-template-columns: 104px minmax(0, 1fr);
      gap: 12px;
      padding: 11px 0 11px 12px;
      border-left: 2px solid rgba(102, 117, 138, .28);
      border-bottom: 1px solid rgba(216, 224, 234, .7);
    }}
    .session-row:last-child {{ border-bottom: 0; }}
    .session-row.ready {{ border-left-color: var(--ok); }}
    .session-row.warn {{ border-left-color: var(--warn); }}
    .session-row.danger {{ border-left-color: var(--danger); }}
    .session-row span, .result-line span {{ color: var(--muted); font-size: 12px; font-weight: 800; }}
    .session-row strong, .result-line strong {{ min-width: 0; font-size: 14px; overflow-wrap: anywhere; }}
    .workspace {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(280px, 360px); gap: 28px; align-items: start; }}
    .panel {{ padding: 18px 0 0; border-top: 1px solid var(--line); }}
    .credential-grid {{ display: grid; grid-template-columns: minmax(180px, 1fr) minmax(120px, .55fr); gap: 10px; margin-top: 12px; }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }}
    .message {{ margin-top: 12px; min-height: 22px; color: var(--muted); }}
    .message.error {{ color: var(--danger); }}
    .message.ok {{ color: var(--ok); }}
    .result-list {{ display: grid; gap: 0; margin-top: 10px; border-top: 1px solid var(--line); }}
    .result-line {{ display: grid; grid-template-columns: 128px minmax(0, 1fr); gap: 12px; padding: 10px 0; border-bottom: 1px solid rgba(216, 224, 234, .75); }}
    .result-empty {{ padding: 12px 0; color: var(--muted); }}
    .fineprint {{ margin-top: 10px; font-size: 12px; }}
    @media (max-width: 900px) {{
      header {{ grid-template-columns: 1fr; padding: 22px; }}
      main {{ grid-template-columns: 1fr; padding: 18px; }}
      .workspace, .credential-grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Kiwoom Gateway</h1>
      <p>키움 로그인과 계좌 조회 준비를 여기서 끝냅니다. Trading Center는 준비 결과만 받아서 매매와 스캔을 진행합니다.</p>
    </div>
    <div id="conn-pill" class="status-pill{connected_class}">{connected_label}</div>
  </header>
  <main>
    <section>
      <h2>세션 상태</h2>
      <div id="status-rail" class="session-rail"></div>
      <div class="actions">
        <button id="login">키움 로그인</button>
        <button id="disconnect" class="secondary">연결 해제</button>
        <button id="refresh-status" class="secondary">상태 새로고침</button>
        <a class="button secondary" href="{trading_url}" target="_blank" rel="noreferrer">Trading Center</a>
      </div>
      <p id="message" class="message"></p>
    </section>
    <section class="workspace">
      <div class="panel">
        <h2>계좌 조회 준비</h2>
        <p>계좌번호와 4자리 조회 비밀번호는 Gateway 메모리에만 적용됩니다. 준비 후 잔고/보유 조회 결과가 Trading Center에 반영됩니다.</p>
        <div class="credential-grid">
          <label>
            사용할 계좌
            <select id="account-select"></select>
            <input id="account-input" inputmode="numeric" autocomplete="off" placeholder="계좌번호 또는 뒤 4자리">
          </label>
          <label>
            4자리 비밀번호
            <input id="password-input" inputmode="numeric" autocomplete="off" type="password" maxlength="4" placeholder="0000">
          </label>
        </div>
        <div class="actions">
          <button id="save-account">조회 정보 적용</button>
          <button id="refresh-account" class="secondary">잔고/보유 확인</button>
        </div>
        <p class="fineprint">로그인 서버를 재시작하면 이 메모리 값은 사라집니다.</p>
      </div>
      <div class="panel">
        <h2>조회 결과</h2>
        <div id="result-list" class="result-list"></div>
      </div>
    </section>
  </main>
  <script>
    const initialStatus = {status_json};
    const state = {{ status: initialStatus, snapshot: null }};
    const $ = (id) => document.getElementById(id);
    const fmt = (value) => value === null || value === undefined || value === "" ? "-" : String(value);
    const money = (value) => value === null || value === undefined || value === "" ? "-" : Number(value).toLocaleString("ko-KR");
    const normalizeDigits = (value, max) => String(value || "").replace(/\\D/g, "").slice(0, max || 32);
    async function gateway(action, body = {{}}, options = {{}}) {{
      const timeoutMs = Number(options.timeoutMs || 0);
      const controller = timeoutMs > 0 && typeof AbortController !== "undefined" ? new AbortController() : null;
      const timeoutId = controller
        ? window.setTimeout(() => controller.abort("account_snapshot_refresh_timeout"), timeoutMs)
        : 0;
      try {{
        const response = await fetch("/", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ action, ...body }}),
          signal: controller ? controller.signal : undefined,
        }});
        const payload = await response.json();
        if (!response.ok && !payload.ok) throw payload;
        return payload;
      }} catch (error) {{
        if (controller && controller.signal && controller.signal.aborted) {{
          throw {{
            ok: false,
            error: "account_snapshot_refresh_timeout",
            reason: "잔고/보유 조회가 시간 안에 끝나지 않았습니다. 계좌 비밀번호를 다시 확인하거나 키움 계좌 비밀번호 창의 조회 비밀번호/AUTO를 확인해 주세요.",
          }};
        }}
        throw error;
      }} finally {{
        if (timeoutId) window.clearTimeout(timeoutId);
      }}
    }}
    function setBusy(busy) {{ document.querySelectorAll("button").forEach((button) => button.disabled = busy); }}
    function showMessage(text, tone = "") {{
      $("message").textContent = text || "";
      $("message").className = tone ? "message " + tone : "message";
    }}
    function row(label, value, tone) {{
      return '<div class="session-row ' + (tone || "") + '"><span>' + label + '</span><strong>' + fmt(value) + '</strong></div>';
    }}
    function resultLine(label, value) {{
      return '<div class="result-line"><span>' + label + '</span><strong>' + fmt(value) + '</strong></div>';
    }}
    function selectedAccount() {{
      return $("account-select").value || $("account-input").value.trim();
    }}
    function renderAccounts(accounts, resolved) {{
      const select = $("account-select");
      const input = $("account-input");
      const options = Array.isArray(accounts) ? accounts.filter(Boolean) : [];
      const previous = select.value || input.value.trim();
      select.innerHTML = '<option value="">직접 입력</option>' + options.map((account) => '<option value="' + account + '">' + account + '</option>').join("");
      const target = resolved || previous;
      if (target && options.includes(target)) {{
        select.value = target;
        input.value = "";
      }} else {{
        select.value = "";
        if (target && !input.value) input.value = target;
      }}
      select.style.display = options.length ? "block" : "none";
      input.style.display = options.length && select.value ? "none" : "block";
    }}
    function renderResult() {{
      const payload = state.snapshot || {{}};
      const snapshot = payload.snapshot || {{}};
      const errors = payload.errors || {{}};
      const holdingsCount = Array.isArray(payload.holdings) ? payload.holdings.length : snapshot.holdings_count;
      const openOrdersCount = Array.isArray(payload.open_orders) ? payload.open_orders.length : snapshot.open_orders_count;
      if (!payload.snapshot && !payload.error) {{
        $("result-list").innerHTML = '<div class="result-empty">아직 조회 결과가 없습니다.</div>';
        return;
      }}
      if (payload.error) {{
        $("result-list").innerHTML = resultLine("상태", payload.error) + resultLine("계좌", payload.resolved_account_no || snapshot.account_no);
        return;
      }}
      $("result-list").innerHTML =
        resultLine("계좌", payload.resolved_account_no || snapshot.account_no) +
        resultLine("예수금", money(snapshot.deposit)) +
        resultLine("주문가능", money(snapshot.orderable_cash)) +
        resultLine("평가금액", money(snapshot.total_eval_amount)) +
        resultLine("보유", holdingsCount === undefined ? "-" : holdingsCount + "건") +
        resultLine("미체결", openOrdersCount === undefined ? "-" : openOrdersCount + "건") +
        resultLine("오류", Object.values(errors).filter(Boolean).join(" / ") || "-");
    }}
    function render() {{
      const s = state.status || {{}};
      const connected = Boolean(s.connected);
      const softDisconnected = Boolean(s.soft_disconnect_active);
      const snapshot = state.snapshot && state.snapshot.snapshot ? state.snapshot.snapshot : {{}};
      const account = s.resolved_account_no || snapshot.resolved_account_no || snapshot.account_no || "";
      $("conn-pill").textContent = connected ? "연결됨" : (softDisconnected ? "연결 해제됨" : "로그인 필요");
      $("conn-pill").className = "status-pill" + (connected ? " connected" : "");
      renderAccounts(s.accounts || [], account);
      $("status-rail").innerHTML =
        row("로그인", connected ? "키움 API 연결됨" : (softDisconnected ? "연결 해제됨" : "로그인 필요"), connected ? "ready" : "danger") +
        row("계좌", account || (softDisconnected ? "연결 해제됨" : ((s.accounts || []).length ? "선택 필요" : "로그인 후 확인")), account ? "ready" : "warn") +
        row("조회 준비", s.password_configured ? "비밀번호 적용됨" : "비밀번호 필요", s.password_configured ? "ready" : "warn") +
        row("주문 전송", s.capabilities && s.capabilities.order_submit ? "활성" : "잠금", s.capabilities && s.capabilities.order_submit ? "ready" : "warn") +
        row("세션", s.session_id || "{session_id}", "");
      renderResult();
    }}
    async function refreshStatus() {{
      state.status = await gateway("status");
      render();
    }}
    $("login").addEventListener("click", async () => {{
      setBusy(true);
      let loginErrorMessage = "";
      try {{
        const payload = await gateway("connect", {{ confirm_connect: true, request_login_only: true, timeout_sec: 5 }});
        const waitingForLogin = !payload.connected && payload.login_requested;
        showMessage(payload.connected ? "로그인 연결 확인됨" : (waitingForLogin ? "키움 로그인 창을 완료한 뒤 상태를 새로고침하세요" : "로그인 창을 완료한 뒤 상태를 새로고침하세요"), (payload.connected || waitingForLogin) ? "ok" : "error");
      }} catch (error) {{
        loginErrorMessage = error.error || error.reason || "로그인 요청 실패";
        showMessage(loginErrorMessage, "error");
      }} finally {{
        setBusy(false);
        await refreshStatus();
        if (state.status && state.status.connected) {{
          showMessage("로그인 연결 확인됨", "ok");
        }} else if (loginErrorMessage) {{
          showMessage(loginErrorMessage, "error");
        }}
      }}
    }});
    $("disconnect").addEventListener("click", async () => {{
      setBusy(true);
      try {{
        state.snapshot = null;
        $("account-select").value = "";
        $("account-input").value = "";
        $("password-input").value = "";
        const payload = await gateway("disconnect", {{ confirm_disconnect: true }});
        showMessage(payload.reason || "Gateway 연결을 해제했습니다. 다시 로그인하기 전까지 조회와 Trading Center 연동을 차단합니다.", "ok");
        await refreshStatus();
        renderResult();
      }} catch (error) {{
        showMessage(error.error || error.reason || "연결 해제 실패", "error");
      }} finally {{
        setBusy(false);
      }}
    }});
    $("refresh-status").addEventListener("click", async () => {{
      setBusy(true);
      try {{
        await refreshStatus();
        showMessage("세션 상태를 새로고침했습니다", "ok");
      }} catch (error) {{
        showMessage(error.error || error.reason || "상태 새로고침 실패", "error");
      }} finally {{
        setBusy(false);
      }}
    }});
    $("account-select").addEventListener("change", () => {{
      $("account-input").style.display = $("account-select").value ? "none" : "block";
    }});
    $("account-input").addEventListener("input", (event) => {{ event.target.value = normalizeDigits(event.target.value); }});
    $("password-input").addEventListener("input", (event) => {{ event.target.value = normalizeDigits(event.target.value, 4); }});
    $("save-account").addEventListener("click", async () => {{
      const accountNo = selectedAccount();
      const password = $("password-input").value;
      if (!accountNo) {{ showMessage("사용할 계좌를 입력하거나 선택하세요", "error"); return; }}
      if (!/^\\d{{4}}$/.test(password)) {{ showMessage("4자리 비밀번호가 필요합니다", "error"); return; }}
      setBusy(true);
      try {{
        await gateway("configure_account", {{ account_no: accountNo, password }});
        showMessage("계좌 조회 정보를 Gateway에 적용했습니다", "ok");
        await refreshStatus();
      }} catch (error) {{
        showMessage(error.error || error.reason || "조회 정보 적용 실패", "error");
      }} finally {{
        setBusy(false);
      }}
    }});
    $("refresh-account").addEventListener("click", async () => {{
      const accountNo = selectedAccount();
      const password = $("password-input").value;
      if (!accountNo) {{ showMessage("사용할 계좌를 입력하거나 선택하세요", "error"); return; }}
      if (!/^\\d{{4}}$/.test(password)) {{ showMessage("4자리 비밀번호가 필요합니다", "error"); return; }}
      setBusy(true);
      try {{
        showMessage("잔고/보유 조회 중입니다. 오래 걸리면 계좌 비밀번호 오류나 조회 비밀번호/AUTO 미설정일 수 있습니다.");
        state.snapshot = await gateway("account_snapshot_refresh", {{ account_no: accountNo, password, include_order_history: false }}, {{ timeoutMs: 15000 }});
        if (!state.snapshot.ok && state.snapshot.reason) {{
          state.snapshot.error = state.snapshot.reason;
        }}
        showMessage(state.snapshot.ok ? "잔고/보유 조회를 완료했습니다" : (state.snapshot.error || "조회 결과를 확인하세요"), state.snapshot.ok ? "ok" : "error");
        await refreshStatus();
        renderResult();
      }} catch (error) {{
        state.snapshot = error;
        if (state.snapshot && state.snapshot.reason) {{
          state.snapshot.error = state.snapshot.reason;
        }}
        renderResult();
        showMessage(error.error || error.reason || "잔고/보유 조회 실패", "error");
      }} finally {{
        setBusy(false);
      }}
    }});
    render();
    if (window.location.protocol === "file:") {{
      showMessage("Preview mode: 서버 요청 없이 정적 화면만 표시합니다.");
    }} else {{
      refreshStatus();
      setInterval(refreshStatus, 5000);
    }}
  </script>
</body>
</html>"""


def _make_handler(gateway: KiwoomSessionGateway) -> type[BaseHTTPRequestHandler]:
    class GatewayHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            clean_path = parsed.path.rstrip("/") or "/"
            if clean_path in {"/", "/session"}:
                status = gateway.handle_request_from_worker_thread({"action": "status"}, timeout_sec=1.0)
                _html_response(self, 200, _session_console_html(status))
                return
            action = "status" if clean_path == "/status" else clean_path.strip("/").replace("-", "_")
            timeout_sec = 1.0 if action == "status" else 30.0
            payload = gateway.handle_request_from_worker_thread({"action": action}, timeout_sec=timeout_sec)
            _json_response(self, _gateway_status_code(action, payload), payload)

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
                if not isinstance(payload, dict):
                    raise ValueError("request must be a JSON object")
            except Exception as exc:
                _json_response(self, 400, {"ok": False, "generated_at": _now_iso(), "error": f"invalid_request: {exc}"})
                return
            if "action" not in payload:
                payload["action"] = self.path.strip("/").replace("-", "_") or "status"
            action = str(payload.get("action") or "status").strip().lower()
            timeout_sec = 1.0 if action == "status" else 30.0
            response = gateway.handle_request_from_worker_thread(payload, timeout_sec=timeout_sec)
            _json_response(self, _gateway_status_code(action, response), response)

    return GatewayHandler


def serve_gateway(gateway: KiwoomSessionGateway, *, host: str = "127.0.0.1", port: int = 18765) -> int:
    server = ThreadingHTTPServer((host, port), _make_handler(gateway))
    server_thread = threading.Thread(target=server.serve_forever, name="kiwoom-gateway-http", daemon=True)
    server_thread.start()
    try:
        from PyQt5.QtCore import QTimer
    except Exception:
        try:
            while True:
                gateway.drain_pending_requests_for_test(limit=20)
                time.sleep(0.05)
        except KeyboardInterrupt:
            server.shutdown()
            return 0

    try:
        from kiwoom_client import _ensure_qt_application_main_thread

        app = _ensure_qt_application_main_thread()
    except Exception:
        app = None
    timer = QTimer()
    timer.timeout.connect(lambda: gateway.drain_pending_requests_for_test(limit=20))
    timer.start(50)
    return int(app.exec_()) if app is not None else 0


def _build_live_client() -> Any:
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from kiwoom_client import KiwoomClient, _ensure_qt_application_main_thread

    _ensure_qt_application_main_thread()
    return KiwoomClient()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Long-lived Kiwoom session gateway")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18765)
    parser.add_argument("--max-order-qty", type=int, default=None)
    parser.add_argument("--max-order-value", type=float, default=None)
    parser.add_argument("--max-request-queue-size", type=int, default=200)
    parser.add_argument(
        "--enable-live-orders",
        action="store_true",
        default=_truthy(os.getenv("KIWOM_GATEWAY_ENABLE_LIVE_ORDERS")),
        help="Enable live order submit after Gateway preview/idempotency checks.",
    )
    args = parser.parse_args(argv)
    if args.enable_live_orders and (args.max_order_qty is None or args.max_order_value is None):
        parser.error("--enable-live-orders requires --max-order-qty and --max-order-value")
    if args.enable_live_orders and (int(args.max_order_qty) <= 0 or float(args.max_order_value) <= 0):
        parser.error("--enable-live-orders requires positive --max-order-qty and --max-order-value")
    gateway = KiwoomSessionGateway(
        _build_live_client(),
        live_orders_enabled=bool(args.enable_live_orders),
        max_order_qty=args.max_order_qty,
        max_order_value=args.max_order_value,
        max_request_queue_size=args.max_request_queue_size,
    )
    return serve_gateway(gateway, host=args.host, port=args.port)


if __name__ == "__main__":
    raise SystemExit(main())
