from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from domains.execution.account_service_application import AccountService  # noqa: E402
from kiwoom_client import KiwoomClient, _ensure_qt_application_main_thread  # noqa: E402

_KST = timezone(timedelta(hours=9))
_ACCOUNT_TR_WARMUP_SEC = 12.0


def _env_flag_enabled(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    return str(raw).strip().lower() in {"1", "true", "yes", "y", "on"}


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _safe_number(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _load_request() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    payload = json.loads(raw)
    return payload if isinstance(payload, dict) else {}


def _mark_login_completed(client: KiwoomClient) -> None:
    setattr(client, "_bundle_last_login_completed_at", time.monotonic())


def _maybe_wait_for_account_tr_warmup(client: KiwoomClient, requested_delay_sec: float) -> None:
    last_login_at = getattr(client, "_bundle_last_login_completed_at", None)
    if not isinstance(last_login_at, (int, float)):
        return
    required_delay = max(_ACCOUNT_TR_WARMUP_SEC, float(requested_delay_sec or 0.0))
    elapsed = max(0.0, time.monotonic() - float(last_login_at))
    remaining = required_delay - elapsed
    if remaining > 0:
        time.sleep(remaining)


def _execute_request(client: KiwoomClient, request: dict[str, Any]) -> dict[str, Any]:
    action = str(request.get("action") or "bundle").strip().lower() or "bundle"
    account_hint = str(request.get("account_hint") or "").strip()
    password = str(request.get("password") or "").strip()
    order_date = str(request.get("order_date") or "").strip() or None
    default_include_account_data = action not in {"status", "connect", "request_login", "show_account_window"}
    include_snapshot = bool(request.get("include_snapshot", default_include_account_data))
    include_holdings = bool(request.get("include_holdings", default_include_account_data))
    include_open_orders = bool(request.get("include_open_orders", default_include_account_data))
    include_order_history = bool(request.get("include_order_history", default_include_account_data))
    post_login_delay_sec = max(0.0, float(request.get("post_login_delay_sec", 0.0) or 0.0))
    enable_auto_requested = bool(request.get("enable_auto", True))
    enable_auto = enable_auto_requested and _env_flag_enabled("KIWOOM_ENABLE_ACCOUNT_WINDOW_AUTOMATION")

    result: dict[str, Any] = {
        "ok": False,
        "generated_at": _now_iso(),
        "account_hint": account_hint,
        "connected": False,
        "backend": "unknown",
        "server_gubun": "",
        "server_mode": "unknown",
        "accounts": [],
        "resolved_account_no": None,
        "snapshot": None,
        "holdings": [],
        "open_orders": [],
        "order_history": [],
        "errors": {},
        "error": None,
        "account_window_automation": None,
        "account_window_automation_enabled": enable_auto,
        "account_window_automation_requested": enable_auto_requested,
        "include_snapshot": bool(include_snapshot),
        "include_holdings": bool(include_holdings),
        "include_open_orders": bool(include_open_orders),
        "include_order_history": bool(include_order_history),
    }

    try:
        was_connected = client.is_connected()
        if action == "status":
            pass
        elif action == "request_login":
            client.request_login()
        elif action == "connect":
            client.login(timeout_sec=180.0)
            if client.is_connected():
                _mark_login_completed(client)
            if (not was_connected) and post_login_delay_sec > 0:
                time.sleep(post_login_delay_sec)
        elif action in {"show_account_window", "prepare"}:
            client.ensure_login()
            if client.is_connected():
                _mark_login_completed(client)
            if hasattr(client, "show_account_window"):
                client.show_account_window()
            if (
                enable_auto
                and len(password) == 4
                and password.isdigit()
                and hasattr(client, "automate_account_password_window")
            ):
                result["account_window_automation"] = client.automate_account_password_window(
                    password=password,
                    account_hint=account_hint,
                    enable_auto=True,
                    timeout_sec=12.0,
                )
            if (not was_connected) and post_login_delay_sec > 0:
                time.sleep(post_login_delay_sec)
        else:
            client.ensure_login()
            if (not was_connected) and client.is_connected():
                _mark_login_completed(client)
            if (not was_connected) and post_login_delay_sec > 0:
                time.sleep(post_login_delay_sec)
        backend_status = client.backend_status() if hasattr(client, "backend_status") else {}
        result["backend"] = str(backend_status.get("backend") or "unknown")
        result["connected"] = bool(backend_status.get("connected"))
        accounts = list(client.get_account_numbers() or []) if result["connected"] else []
        result["accounts"] = accounts
        try:
            server_gubun = client.get_server_gubun() if (result["connected"] and hasattr(client, "get_server_gubun")) else ""
        except Exception:
            server_gubun = ""
        result["server_gubun"] = server_gubun
        result["server_mode"] = "simulation" if server_gubun == "1" else ("real" if result["connected"] else "unknown")

        if action == "status":
            if result["connected"]:
                account_service = AccountService(client, account_no=account_hint, password=password)
                result["resolved_account_no"] = account_service.resolve_account_no()
            result["ok"] = True
            return result

        account_service = AccountService(client, account_no=account_hint, password=password)
        if result["connected"]:
            result["resolved_account_no"] = account_service.resolve_account_no()
            if include_snapshot or include_holdings or include_open_orders or include_order_history:
                _maybe_wait_for_account_tr_warmup(client, post_login_delay_sec)

        if include_snapshot:
            try:
                snapshot = account_service.get_snapshot()
                result["snapshot"] = _snapshot_to_dict(snapshot)
                if result["snapshot"] is None and getattr(account_service, "last_snapshot_error", None):
                    result["errors"]["snapshot"] = str(getattr(account_service, "last_snapshot_error"))
            except Exception as exc:
                result["errors"]["snapshot"] = str(exc)

        if include_holdings:
            try:
                result["holdings"] = list(account_service.get_holdings() or [])
            except Exception as exc:
                result["errors"]["holdings"] = str(exc)

        if include_open_orders:
            try:
                result["open_orders"] = list(account_service.get_open_orders() or [])
            except Exception as exc:
                result["errors"]["open_orders"] = str(exc)

        if include_order_history:
            try:
                result["order_history"] = list(account_service.get_recent_order_history(order_date=order_date) or [])
            except Exception as exc:
                result["errors"]["order_history"] = str(exc)

        result["ok"] = True
    except Exception as exc:
        result["error"] = str(exc)

    return result


def _snapshot_to_dict(snapshot: Any) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    return {
        "account_no": getattr(snapshot, "account_no", None),
        "deposit": _safe_number(getattr(snapshot, "deposit", None), 4),
        "orderable_cash": _safe_number(getattr(snapshot, "orderable_cash", None), 4),
        "withdrawable_cash": _safe_number(getattr(snapshot, "withdrawable_cash", None), 4),
        "d2_estimated_cash": _safe_number(getattr(snapshot, "d2_estimated_cash", None), 4),
        "total_eval_amount": _safe_number(getattr(snapshot, "total_eval_amount", None), 4),
        "total_buy_amount": _safe_number(getattr(snapshot, "total_buy_amount", None), 4),
        "total_pnl_amount": _safe_number(getattr(snapshot, "total_pnl_amount", None), 4),
        "total_return_pct": _safe_number(getattr(snapshot, "total_return_pct", None), 4),
    }


def _main() -> int:
    request = _load_request()
    _ensure_qt_application_main_thread()
    client = KiwoomClient()
    result = _execute_request(client, request)
    sys.stdout.write(json.dumps(result, ensure_ascii=True))
    return 0 if result.get("ok") else 1


def _serve() -> int:
    try:
        from PyQt5.QtCore import QTimer
    except Exception:
        client = KiwoomClient()
        for raw in sys.stdin:
            text = str(raw or "").strip()
            if not text:
                continue
            try:
                request = json.loads(text)
                if not isinstance(request, dict):
                    raise ValueError("request must be an object")
            except Exception as exc:
                response = {"ok": False, "generated_at": _now_iso(), "error": f"invalid_request: {exc}"}
            else:
                response = _execute_request(client, request)
            sys.stdout.write(json.dumps(response, ensure_ascii=True) + "\n")
            sys.stdout.flush()
        return 0

    app = _ensure_qt_application_main_thread()
    client = KiwoomClient()
    request_queue: queue.Queue[str | None] = queue.Queue()
    reader_done = threading.Event()

    def _reader() -> None:
        try:
            for raw in sys.stdin:
                request_queue.put(str(raw or ""))
        finally:
            reader_done.set()
            request_queue.put(None)

    threading.Thread(target=_reader, name="account-bundle-cli-stdin", daemon=True).start()
    timer = QTimer()

    def _drain_request_queue() -> None:
        try:
            raw = request_queue.get_nowait()
        except queue.Empty:
            if reader_done.is_set():
                timer.stop()
                if app is not None:
                    app.quit()
            return
        if raw is None:
            timer.stop()
            if app is not None:
                app.quit()
            return
        text = str(raw or "").strip()
        if not text:
            return
        try:
            request = json.loads(text)
            if not isinstance(request, dict):
                raise ValueError("request must be an object")
        except Exception as exc:
            response = {"ok": False, "generated_at": _now_iso(), "error": f"invalid_request: {exc}"}
        else:
            response = _execute_request(client, request)
        sys.stdout.write(json.dumps(response, ensure_ascii=True) + "\n")
        sys.stdout.flush()
        if reader_done.is_set() and request_queue.empty():
            timer.stop()
            if app is not None:
                app.quit()

    timer.timeout.connect(_drain_request_queue)
    timer.start(50)
    return int(app.exec_()) if app is not None else 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        raise SystemExit(_serve())
    raise SystemExit(_main())
