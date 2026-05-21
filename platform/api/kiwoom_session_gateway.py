from __future__ import annotations

import argparse
import contextlib
import json
import queue
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from domains.execution.gateway_order_safety import GatewayOrderRequest, preview_gateway_order
from domains.execution.order_intent_journal import OrderIntentJournal

_KST = timezone(timedelta(hours=9))


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _normalize_code(code: Any) -> str:
    text = str(code or "").strip().upper()
    if text.startswith("A") and len(text) >= 7:
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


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
        live_orders_enabled: bool = False,
        max_order_qty: int | None = None,
        max_order_value: float | None = None,
    ) -> None:
        self.client = client
        self.session_id = session_id or uuid.uuid4().hex
        self.started_at = _now_iso()
        self.intent_journal = intent_journal or OrderIntentJournal()
        self.live_orders_enabled = bool(live_orders_enabled)
        self.max_order_qty = max_order_qty
        self.max_order_value = max_order_value
        self._last_account_snapshot_payload: dict[str, Any] | None = None
        self.owner_thread_id = threading.get_ident()
        self._requests: queue.Queue[tuple[dict[str, Any], queue.Queue[dict[str, Any]]]] = queue.Queue()

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any]:
        action = str(request.get("action") or "status").strip().lower()
        if action == "status":
            return self._status()
        if action in {"connect", "login"}:
            return self._connect(request)
        if action == "account_snapshot":
            return self._cached_account_snapshot()
        if action == "account_snapshot_refresh":
            return self._account_snapshot(request)
        if action == "quotes":
            return self._quotes(request)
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
        response_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
        self._requests.put((dict(request), response_queue))
        try:
            response = response_queue.get(timeout=timeout_sec)
        except queue.Empty:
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

    def _backend_status(self) -> dict[str, Any]:
        if hasattr(self.client, "backend_status"):
            with contextlib.suppress(Exception):
                status = self.client.backend_status()
                if isinstance(status, dict):
                    return dict(status)
        connected = _safe_bool_call(False, self.client.is_connected) if hasattr(self.client, "is_connected") else False
        return {"backend": "unknown", "connected": connected}

    def _connected(self, backend_status: dict[str, Any] | None = None) -> bool:
        backend = backend_status if backend_status is not None else self._backend_status()
        if "connected" in backend:
            return bool(backend.get("connected"))
        return _safe_bool_call(False, self.client.is_connected) if hasattr(self.client, "is_connected") else False

    def _accounts(self, *, connected: bool) -> list[str]:
        if not connected or not hasattr(self.client, "get_account_numbers"):
            return []
        with contextlib.suppress(Exception):
            return [str(account) for account in list(self.client.get_account_numbers() or [])]
        return []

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
            or (accounts[0] if len(accounts) == 1 else "")
            or ""
        ).strip()
        return self._base(
            connected=connected,
            primary_connected=connected,
            backend=str(backend.get("backend") or "unknown"),
            server_mode=self._server_mode(backend, connected=connected),
            account_resolved=bool(resolved_account_no or accounts),
            resolved_account_no=resolved_account_no or None,
            financial_snapshot_ready=bool(cached_snapshot.get("financial_snapshot_ready")),
            password_configured=bool(cached_snapshot.get("password_configured")),
            last_account_snapshot_at=cached_payload.get("generated_at") or cached_snapshot.get("generated_at"),
            accounts=accounts,
            capabilities={
                "quotes": connected,
                "account_snapshot": bool(self._last_account_snapshot_payload),
                "order_preview": True,
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": False,
                "chejan_events": connected and hasattr(self.client, "drain_chejan_events"),
            },
        )

    def _connect(self, request: dict[str, Any]) -> dict[str, Any]:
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
        timeout_sec = float(request.get("timeout_sec") or 60.0)
        try:
            if _truthy(request.get("request_login_only")) and hasattr(self.client, "request_login"):
                self.client.request_login()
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

    def _resolve_account_no(self, request: dict[str, Any], *, connected: bool) -> str:
        requested = str(request.get("account_no") or request.get("account_hint") or "").strip()
        if requested:
            return requested
        accounts = self._accounts(connected=connected)
        return accounts[0] if len(accounts) == 1 else ""

    def _cached_account_snapshot(self) -> dict[str, Any]:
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
        password = str(request.get("password") or "")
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

        try:
            if hasattr(self.client, "get_account_holdings"):
                holdings = list(self.client.get_account_holdings(account_no=account_no, password=password) or [])
        except Exception as exc:
            errors["holdings"] = str(exc)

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
        return payload

    def _quotes(self, request: dict[str, Any]) -> dict[str, Any]:
        codes = [_normalize_code(code) for code in list(request.get("codes") or []) if _normalize_code(code)]
        mode = str(request.get("mode") or "cache").strip().lower()
        live_requested = mode == "live" or bool(request.get("require_live"))
        connected = self._connected()
        quotes: list[dict[str, Any]] = []
        errors: list[str] = []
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
        return self._base(
            **payload,
            capabilities={
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": False,
            },
        )

    def _order_submit_blocked(self) -> dict[str, Any]:
        return self._base(
            ok=False,
            accepted=False,
            status="NOT_IMPLEMENTED",
            reason="Gateway live order submit is blocked until idempotency and reconciliation tests pass.",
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
        return blockers

    def retry_allowed(self, idempotency_key: str) -> bool:
        return self.intent_journal.retry_allowed(idempotency_key)

    def _journal_entry_response(self, entry: dict[str, Any], *, submitted: bool = False) -> dict[str, Any]:
        status = str(entry.get("status") or "UNKNOWN").upper()
        return self._base(
            ok=status in {"ACCEPTED", "PREPARED", "SUBMITTING"},
            accepted=status == "ACCEPTED",
            status=status,
            request_id=str(entry.get("request_id") or ""),
            idempotency_key=str(entry.get("idempotency_key") or ""),
            broker_response=dict(entry.get("broker_response") or {}),
            reason=entry.get("reason"),
            submitted=submitted,
        )

    def submit_order(self, request: dict[str, Any]) -> dict[str, Any]:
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
            return self._journal_entry_response(existing, submitted=False)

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
            updated = self.intent_journal.mark_rejected(idempotency_key, reason=str(exc))
            return self._base(
                ok=False,
                accepted=False,
                status="REJECTED",
                request_id=str(updated.get("request_id") or entry.get("request_id") or ""),
                idempotency_key=idempotency_key,
                reason=str(exc),
                submitted=False,
            )

        if bool(broker_response.get("accepted")):
            updated = self.intent_journal.mark_accepted(idempotency_key, broker_response=broker_response)
            response = self._journal_entry_response(updated, submitted=True)
            response["broker_response"] = broker_response
            return response
        reason = f"Kiwoom order rejected (ret_code={broker_response.get('ret_code')})."
        updated = self.intent_journal.mark_rejected(idempotency_key, reason=reason, broker_response=broker_response)
        return self._journal_entry_response(updated, submitted=True)

    def cancel_order(self, request: dict[str, Any]) -> dict[str, Any]:
        blockers: list[str] = []
        if not str(request.get("account_no") or "").strip():
            blockers.append("account_no is required")
        if not _normalize_code(request.get("code")):
            blockers.append("code is required")
        if not str(request.get("order_no") or "").strip():
            blockers.append("original order number is required")
        if int(request.get("remaining_qty") or 0) <= 0:
            blockers.append("remaining quantity is required")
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
        return self._base(
            ok=False,
            accepted=False,
            status="NOT_IMPLEMENTED",
            reason="Gateway live cancel submit is not implemented yet.",
            submitted=False,
        )

    def _chejan_events(self, request: dict[str, Any]) -> dict[str, Any]:
        limit = int(request.get("limit") or 200)
        events: list[dict[str, Any]] = []
        if hasattr(self.client, "drain_chejan_events"):
            with contextlib.suppress(Exception):
                events = list(self.client.drain_chejan_events(limit=limit) or [])
        return self._base(events=events)


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _make_handler(gateway: KiwoomSessionGateway) -> type[BaseHTTPRequestHandler]:
    class GatewayHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            action = "status" if self.path.rstrip("/") in {"", "/status"} else self.path.strip("/").replace("-", "_")
            payload = gateway.handle_request_from_worker_thread({"action": action})
            _json_response(self, 200 if payload.get("ok", True) else 409, payload)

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
            response = gateway.handle_request_from_worker_thread(payload)
            _json_response(self, 200 if response.get("ok", True) else 409, response)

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
    args = parser.parse_args(argv)
    gateway = KiwoomSessionGateway(
        _build_live_client(),
        max_order_qty=args.max_order_qty,
        max_order_value=args.max_order_value,
    )
    return serve_gateway(gateway, host=args.host, port=args.port)


if __name__ == "__main__":
    raise SystemExit(main())
