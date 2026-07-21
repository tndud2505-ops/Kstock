import threading
import subprocess
import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
_GATEWAY_PATH = ROOT / "platform" / "api" / "kiwoom_session_gateway.py"
_GATEWAY_SPEC = spec_from_file_location("kiwom_session_gateway_process", _GATEWAY_PATH)
if _GATEWAY_SPEC is None or _GATEWAY_SPEC.loader is None:
    raise RuntimeError(f"Unable to load KiwoomSessionGateway from {_GATEWAY_PATH}")
_GATEWAY_MODULE = module_from_spec(_GATEWAY_SPEC)
_GATEWAY_SPEC.loader.exec_module(_GATEWAY_MODULE)
KiwoomSessionGateway = _GATEWAY_MODULE.KiwoomSessionGateway


class ConnectedFakeKiwoomClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def is_connected(self) -> bool:
        return True

    def backend_status(self) -> dict:
        return {"backend": "fake", "connected": True, "server_mode": "real"}

    def get_account_numbers(self) -> list[str]:
        return ["0000009999"]

    def get_server_gubun(self) -> str:
        return "0"

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        self.calls.append({"method": "get_account_overview", "account_no": account_no, "password": password})
        return {
            "account_no": account_no,
            "deposit": 100000,
            "orderable_cash": 80000,
            "total_eval_amount": 120000,
        }

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict]:
        return [{"code": "005930", "qty": 3, "sellable_qty": 2}]

    def get_open_orders(self, *, account_no: str) -> list[dict]:
        return [{"code": "005930", "side": "BUY", "remaining_qty": 1, "order_no": "123"}]

    def get_recent_order_history(self, *, account_no: str, password: str = "", order_date: str | None = None) -> list[dict]:
        return [{"code": "005930", "order_no": "123", "order_date": order_date}]

    def get_current_price(self, code: str) -> int:
        self.calls.append({"method": "get_current_price", "code": code})
        return 71000

    def get_current_prices(self, codes: list[str]) -> dict[str, int | None]:
        self.calls.append({"method": "get_current_prices", "codes": list(codes)})
        return {str(code or "").strip().upper()[-6:]: 71000 for code in codes if str(code or "").strip()}

    def get_daily(self, code: str, end_yyyymmdd: str) -> list[dict]:
        self.calls.append({"method": "get_daily", "code": code, "end_yyyymmdd": end_yyyymmdd})
        return [
            {"date": "20260521", "open": 70000, "high": 72000, "low": 69000, "close": 71000, "volume": 1000},
            {"date": "20260522", "open": 71000, "high": 73000, "low": 70500, "close": 72500, "volume": 1200},
        ]

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict]:
        return [{"event_type": "order", "limit": limit}]


class PartialBatchQuoteFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def get_current_prices(self, codes: list[str]) -> dict[str, int | None]:
        self.calls.append({"method": "get_current_prices", "codes": list(codes)})
        if not codes:
            return {}
        first = str(codes[0] or "").strip().upper()[-6:]
        return {first: 71000}


class AccountWindowFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def __init__(self) -> None:
        super().__init__()
        self.account_window_calls = 0

    def show_account_window(self) -> None:
        self.account_window_calls += 1


class ChejanFailureFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def drain_chejan_events(self, *, limit: int = 200) -> list[dict]:
        raise RuntimeError("chejan queue unavailable")


class OrderHistoryFailureFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def get_recent_order_history(self, *, account_no: str, password: str = "", order_date: str | None = None) -> list[dict]:
        raise RuntimeError("order history unavailable")


class EmptyFinancialOverviewFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        self.calls.append({"method": "get_account_overview", "account_no": account_no, "password": password})
        return {
            "account_no": account_no,
            "deposit": None,
            "orderable_cash": None,
            "withdrawable_cash": None,
            "d2_estimated_cash": None,
            "total_eval_amount": None,
            "total_buy_amount": None,
            "total_pnl_amount": None,
            "total_return_pct": None,
        }

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict]:
        self.calls.append({"method": "get_account_holdings", "account_no": account_no, "password": password})
        return []

    def get_open_orders(self, *, account_no: str) -> list[dict]:
        self.calls.append({"method": "get_open_orders", "account_no": account_no})
        return []

    def get_recent_order_history(self, *, account_no: str, password: str = "", order_date: str | None = None) -> list[dict]:
        self.calls.append(
            {
                "method": "get_recent_order_history",
                "account_no": account_no,
                "password": password,
                "order_date": order_date,
            }
        )
        return []


class DisconnectedChejanFakeKiwoomClient:
    def __init__(self) -> None:
        self.drain_calls = 0

    def is_connected(self) -> bool:
        return False

    def backend_status(self) -> dict:
        return {"backend": "fake", "connected": False, "server_mode": None}

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict]:
        self.drain_calls += 1
        return [{"event_type": "order", "limit": limit}]


class DisconnectedQuoteFakeKiwoomClient:
    def __init__(self) -> None:
        self.quote_calls = 0

    def is_connected(self) -> bool:
        return False

    def backend_status(self) -> dict:
        return {"backend": "fake", "connected": False, "server_mode": None}

    def get_current_price(self, code: str) -> int:
        self.quote_calls += 1
        return 71000


class DisconnectedDailyBarsFakeKiwoomClient:
    def __init__(self) -> None:
        self.daily_calls: list[dict] = []

    def is_connected(self) -> bool:
        return False

    def backend_status(self) -> dict:
        return {"backend": "fake", "connected": False, "server_mode": None}

    def get_daily(self, code: str, end_yyyymmdd: str) -> list[dict]:
        self.daily_calls.append({"code": code, "end_yyyymmdd": end_yyyymmdd})
        return [{"date": "20260522", "close": 72500}]


class ToggleConnectionFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def __init__(self) -> None:
        super().__init__()
        self.connected = True

    def is_connected(self) -> bool:
        return self.connected

    def backend_status(self) -> dict:
        return {"backend": "fake", "connected": self.connected, "server_mode": "real" if self.connected else None}

    def get_account_numbers(self) -> list[str]:
        return ["0000009999"] if self.connected else []


class MultiAccountFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def get_account_numbers(self) -> list[str]:
        return ["0000001111", "0000002222"]

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        payload = super().get_account_overview(account_no=account_no, password=password)
        payload["deposit"] = 111000 if account_no == "0000001111" else 222000
        return payload


class LiveOrderFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def __init__(self) -> None:
        super().__init__()
        self.submitted_orders: list[dict] = []

    def get_open_orders(self, *, account_no: str) -> list[dict]:
        return []

    def submit_stock_order(
        self,
        *,
        account_no: str,
        code: str,
        side: str,
        qty: int,
        price: int | float = 0,
        hoga: str = "00",
        order_no: str = "",
    ) -> dict:
        payload = {
            "account_no": account_no,
            "code": code,
            "side": side,
            "qty": qty,
            "price": price,
            "hoga": hoga,
            "order_no": order_no,
            "accepted": True,
            "ret_code": 0,
            "request_name": f"{side}-{code}",
        }
        self.submitted_orders.append(payload)
        return payload


class CancelReconciliationFakeKiwoomClient(LiveOrderFakeKiwoomClient):
    def __init__(self) -> None:
        super().__init__()
        self.open_orders_rows: list[dict] = [
            {"account_no": "0000009999", "code": "005930", "side": "BUY", "remaining_qty": 1, "order_no": "12345"}
        ]
        self.order_history_rows: list[dict] = []
        self.chejan_events_rows: list[dict] = []

    def get_open_orders(self, *, account_no: str) -> list[dict]:
        return [dict(row) for row in self.open_orders_rows]

    def get_recent_order_history(self, *, account_no: str, password: str = "", order_date: str | None = None) -> list[dict]:
        return [dict(row) for row in self.order_history_rows]

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict]:
        return [dict(row) for row in self.chejan_events_rows[:limit]]


class ThreadRecordingFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def __init__(self, owner_thread_id: int) -> None:
        super().__init__()
        self.owner_thread_id = owner_thread_id
        self.called_on_owner_thread = False

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        self.called_on_owner_thread = threading.get_ident() == self.owner_thread_id
        return super().get_account_overview(account_no=account_no, password=password)


class LoginFakeKiwoomClient:
    def __init__(self) -> None:
        self.connected = False
        self.login_calls: list[float] = []

    def is_connected(self) -> bool:
        return self.connected

    def backend_status(self) -> dict:
        return {"backend": "fake", "connected": self.connected, "server_mode": "real" if self.connected else None}

    def login(self, timeout_sec: float = 60.0) -> None:
        self.login_calls.append(timeout_sec)
        self.connected = True

    def get_account_numbers(self) -> list[str]:
        return ["0000009999"] if self.connected else []


class StatusOnlyFakeKiwoomClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def backend_status(self) -> dict:
        self.calls.append("backend_status")
        return {"backend": "fake", "connected": False, "server_mode": None}

    def is_connected(self) -> bool:
        self.calls.append("is_connected")
        return False

    def login(self, timeout_sec: float = 60.0) -> None:
        self.calls.append("login")

    def ensure_login(self) -> None:
        self.calls.append("ensure_login")

    def request_login(self) -> None:
        self.calls.append("request_login")

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        self.calls.append("get_account_overview")
        return {}

    def get_current_price(self, code: str) -> int:
        self.calls.append("get_current_price")
        return 0


class KiwoomSessionGatewayProcessTests(unittest.TestCase):
    def _journal_path(self, name: str) -> Path:
        return Path(self.enterContext(tempfile.TemporaryDirectory())) / name

    def test_gateway_script_can_start_from_file_path_import_context(self) -> None:
        result = subprocess.run(
            [sys.executable, str(_GATEWAY_PATH), "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Long-lived Kiwoom session gateway", result.stdout)
        self.assertIn("--max-order-qty", result.stdout)

    def test_gateway_cli_refuses_live_orders_without_hard_caps(self) -> None:
        result = subprocess.run(
            [sys.executable, str(_GATEWAY_PATH), "--enable-live-orders"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--enable-live-orders requires --max-order-qty and --max-order-value", result.stderr)

    def test_gateway_cli_refuses_non_positive_live_order_caps(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(_GATEWAY_PATH),
                "--enable-live-orders",
                "--max-order-qty",
                "0",
                "--max-order-value",
                "100000",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--enable-live-orders requires positive --max-order-qty and --max-order-value", result.stderr)

    def test_status_response_contains_stable_session_id_and_capabilities(self) -> None:
        gateway = KiwoomSessionGateway(ConnectedFakeKiwoomClient(), session_id="session-1")

        first = gateway.handle_request({"action": "status"})
        second = gateway.handle_request({"action": "status"})

        self.assertTrue(first["ok"])
        self.assertEqual(first["session_id"], "session-1")
        self.assertEqual(first["session_id"], second["session_id"])
        self.assertTrue(first["connected"])
        self.assertEqual(first["source"], "external_session_gateway")
        self.assertFalse(first["capabilities"]["account_snapshot"])
        self.assertFalse(first["capabilities"]["order_submit"])
        self.assertTrue(first["capabilities"]["daily_bars"])
        self.assertEqual(first["request_queue_size"], 0)
        self.assertEqual(first["request_queue_limit"], 200)

    def test_status_is_read_only_and_does_not_attempt_login_or_account_queries(self) -> None:
        fake = StatusOnlyFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "status"})

        self.assertTrue(payload["ok"])
        self.assertFalse(payload["connected"])
        self.assertEqual(fake.calls, ["backend_status"])

    def test_connect_requires_explicit_confirmation_before_login_call(self) -> None:
        fake = LoginFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "connect", "timeout_sec": 12})

        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "CONNECT_CONFIRMATION_REQUIRED")
        self.assertEqual(fake.login_calls, [])

    def test_confirmed_connect_calls_client_login_on_owner_thread(self) -> None:
        fake = LoginFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "connect", "confirm_connect": True, "timeout_sec": 12})

        self.assertTrue(payload["ok"])
        self.assertTrue(payload["connected"])
        self.assertEqual(payload["status"], "CONNECTED")
        self.assertEqual(fake.login_calls, [12.0])

    def test_live_orders_can_be_armed_with_explicit_runtime_caps(self) -> None:
        gateway = KiwoomSessionGateway(ConnectedFakeKiwoomClient(), session_id="session-1")

        blocked = gateway.handle_request({"action": "configure_live_orders", "enable_live_orders": True})
        armed = gateway.handle_request(
            {
                "action": "configure_live_orders",
                "enable_live_orders": True,
                "max_order_qty": 10000,
                "max_order_value": 1_500_000,
                "confirm_live_orders": True,
            }
        )
        status = gateway.handle_request({"action": "status"})

        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["status"], "LIVE_ORDER_ARM_CONFIRMATION_REQUIRED")
        self.assertTrue(armed["ok"])
        self.assertEqual(armed["status"], "LIVE_ORDERS_ENABLED")
        self.assertTrue(status["capabilities"]["order_submit"])
        self.assertTrue(status["live_orders_enabled"])
        self.assertEqual(status["max_order_qty"], 10000)
        self.assertEqual(status["max_order_value"], 1_500_000)

    def test_live_orders_runtime_arm_requires_positive_caps(self) -> None:
        gateway = KiwoomSessionGateway(ConnectedFakeKiwoomClient(), session_id="session-1")

        payload = gateway.handle_request(
            {
                "action": "configure_live_orders",
                "enable_live_orders": True,
                "max_order_qty": 0,
                "max_order_value": 1_500_000,
                "confirm_live_orders": True,
            }
        )

        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "LIVE_ORDER_CAPS_INVALID")
        self.assertFalse(payload["capabilities"]["order_submit"])

    def test_request_login_only_returns_without_waiting_for_manual_login(self) -> None:
        fake = StatusOnlyFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "connect", "confirm_connect": True, "request_login_only": True})

        self.assertTrue(payload["ok"])
        self.assertFalse(payload["connected"])
        self.assertEqual(payload["status"], "LOGIN_REQUESTED")
        self.assertTrue(payload["login_requested"])
        self.assertEqual(fake.calls, ["backend_status", "request_login", "backend_status"])

    def test_worker_request_is_drained_on_owner_thread_not_direct_client_call(self) -> None:
        owner_thread_id = threading.get_ident()
        fake = ThreadRecordingFakeKiwoomClient(owner_thread_id=owner_thread_id)
        gateway = KiwoomSessionGateway(fake, session_id="session-1")
        result_holder: dict[str, dict] = {}
        error_holder: dict[str, BaseException] = {}

        def worker() -> None:
            try:
                result_holder["payload"] = gateway.handle_request_from_worker_thread(
                    {"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"}
                )
            except BaseException as exc:  # pragma: no cover - re-raised below
                error_holder["error"] = exc

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(gateway.wait_for_pending_request(timeout_sec=1.0))
        gateway.drain_pending_requests_for_test(limit=1)
        thread.join(timeout=1.0)

        if "error" in error_holder:
            raise error_holder["error"]
        self.assertFalse(thread.is_alive())
        self.assertTrue(fake.called_on_owner_thread)
        self.assertTrue(result_holder["payload"]["ok"])
        self.assertEqual(result_holder["payload"]["snapshot"]["account_no"], "0000009999")

    def test_account_snapshot_read_uses_cache_and_refresh_performs_broker_reads(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        empty = gateway.handle_request({"action": "account_snapshot", "account_no": "0000009999"})
        refreshed = gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"})
        cached = gateway.handle_request({"action": "account_snapshot", "account_no": "0000009999"})

        self.assertFalse(empty["ok"])
        self.assertEqual(empty["error"], "gateway_snapshot_unavailable")
        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(refreshed["ok"])
        self.assertTrue(cached["ok"])
        self.assertTrue(cached["cached"])
        self.assertEqual(cached["snapshot"]["account_no"], "0000009999")
        self.assertEqual(len(fake.calls), 1)

    def test_account_snapshot_refresh_requires_password_before_broker_reads(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999"})

        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "account_password_required")
        self.assertEqual(fake.calls, [])

    def test_account_snapshot_refresh_surfaces_empty_financial_overview_as_error(self) -> None:
        fake = EmptyFinancialOverviewFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"})
        status = gateway.handle_request({"action": "status"})

        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "account_overview_unavailable")
        self.assertFalse(payload["snapshot"]["financial_snapshot_ready"])
        self.assertIn("계좌 비밀번호", payload["reason"])
        self.assertEqual([call["method"] for call in fake.calls], ["get_account_overview"])
        self.assertFalse(status["financial_snapshot_ready"])
        self.assertFalse(status["capabilities"]["account_snapshot"])

    def test_cached_account_snapshot_surfaces_gateway_disconnected_without_new_broker_reads(self) -> None:
        fake = ToggleConnectionFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        refreshed = gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"})
        self.assertTrue(refreshed["ok"])
        self.assertEqual(len(fake.calls), 1)

        fake.connected = False
        cached = gateway.handle_request({"action": "account_snapshot", "account_no": "0000009999"})

        self.assertFalse(cached["ok"])
        self.assertFalse(cached["connected"])
        self.assertTrue(cached["cached"])
        self.assertTrue(cached["snapshot_available"])
        self.assertEqual(cached["error"], "gateway_disconnected")
        self.assertEqual(cached["snapshot"]["account_no"], "0000009999")
        self.assertEqual(len(fake.calls), 1)

    def test_cached_account_snapshot_does_not_reuse_another_account_snapshot(self) -> None:
        fake = MultiAccountFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        refreshed = gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000001111", "password": "1234"})
        cached_other_account = gateway.handle_request({"action": "account_snapshot", "account_no": "0000002222"})

        self.assertTrue(refreshed["ok"])
        self.assertEqual(refreshed["snapshot"]["account_no"], "0000001111")
        self.assertEqual(refreshed["snapshot"]["deposit"], 111000)
        self.assertFalse(cached_other_account["ok"])
        self.assertEqual(cached_other_account["error"], "gateway_snapshot_unavailable")
        self.assertFalse(cached_other_account["snapshot_available"])
        self.assertEqual(len(fake.calls), 1)

    def test_cached_account_snapshot_hides_order_history_when_not_requested(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        refreshed = gateway.handle_request(
            {
                "action": "account_snapshot_refresh",
                "account_no": "0000009999",
                "password": "1234",
                "include_order_history": True,
                "order_date": "20260527",
            }
        )
        cached_without_history = gateway.handle_request(
            {
                "action": "account_snapshot",
                "account_no": "0000009999",
                "include_order_history": False,
            }
        )
        cached_with_history = gateway.handle_request(
            {
                "action": "account_snapshot",
                "account_no": "0000009999",
                "include_order_history": True,
            }
        )

        self.assertTrue(refreshed["ok"])
        self.assertEqual(refreshed["order_history"][0]["order_date"], "20260527")
        self.assertTrue(cached_without_history["ok"])
        self.assertNotIn("order_history", cached_without_history)
        self.assertTrue(cached_with_history["ok"])
        self.assertEqual(cached_with_history["order_history"][0]["order_date"], "20260527")

    def test_cached_account_snapshot_rejects_mismatched_order_history_order_date(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        refreshed = gateway.handle_request(
            {
                "action": "account_snapshot_refresh",
                "account_no": "0000009999",
                "password": "1234",
                "include_order_history": True,
                "order_date": "20260527",
            }
        )
        mismatched = gateway.handle_request(
            {
                "action": "account_snapshot",
                "account_no": "0000009999",
                "include_order_history": True,
                "order_date": "20260528",
            }
        )

        self.assertTrue(refreshed["ok"])
        self.assertEqual(refreshed["order_history"][0]["order_date"], "20260527")
        self.assertFalse(mismatched["ok"])
        self.assertEqual(mismatched["error"], "gateway_snapshot_unavailable")
        self.assertFalse(mismatched["snapshot_available"])
        self.assertEqual(
            mismatched["reason"],
            "Cached gateway snapshot order history belongs to a different order_date; refresh the requested order date first.",
        )

    def test_cached_account_snapshot_hides_order_history_errors_when_not_requested(self) -> None:
        fake = OrderHistoryFailureFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        refreshed = gateway.handle_request(
            {
                "action": "account_snapshot_refresh",
                "account_no": "0000009999",
                "password": "1234",
                "include_order_history": True,
            }
        )
        cached_without_history = gateway.handle_request(
            {
                "action": "account_snapshot",
                "account_no": "0000009999",
                "include_order_history": False,
            }
        )

        self.assertTrue(refreshed["ok"])
        self.assertEqual(refreshed["errors"]["order_history"], "order history unavailable")
        self.assertTrue(cached_without_history["ok"])
        self.assertEqual(cached_without_history["errors"], {})

    def test_account_snapshot_refresh_trims_holdings_and_open_orders_when_not_requested(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        refreshed = gateway.handle_request(
            {
                "action": "account_snapshot_refresh",
                "account_no": "0000009999",
                "password": "1234",
                "include_holdings": False,
                "include_open_orders": False,
                "include_order_history": False,
            }
        )

        self.assertTrue(refreshed["ok"])
        self.assertNotIn("holdings", refreshed["snapshot"])
        self.assertNotIn("open_orders", refreshed["snapshot"])
        self.assertIsNone(refreshed["holdings"])
        self.assertIsNone(refreshed["open_orders"])
        self.assertEqual(refreshed["errors"], {})

    def test_status_returns_cached_payload_when_owner_thread_is_busy(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")
        gateway.handle_request({"action": "status"})
        result_holder: dict[str, dict] = {}

        def worker() -> None:
            result_holder["payload"] = gateway.handle_request_from_worker_thread({"action": "status"}, timeout_sec=0.01)

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(timeout=1.0)
        payload = result_holder["payload"]

        self.assertTrue(payload["ok"])
        self.assertTrue(payload["stale"])
        self.assertTrue(payload["owner_thread_busy"])
        self.assertEqual(payload["session_id"], "session-1")

    def test_configure_account_keeps_credentials_in_gateway_memory_for_snapshot_refresh(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        configured = gateway.handle_request(
            {
                "action": "configure_account",
                "account_no": "0000009999",
                "password": "4321",
            }
        )
        refreshed = gateway.handle_request({"action": "account_snapshot_refresh"})

        self.assertTrue(configured["ok"])
        self.assertTrue(configured["password_configured"])
        self.assertTrue(refreshed["ok"])
        self.assertEqual(refreshed["resolved_account_no"], "0000009999")
        self.assertEqual(fake.calls[0]["password"], "4321")

    def test_configure_account_resolves_unique_account_suffix_before_snapshot_refresh(self) -> None:
        fake = MultiAccountFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        configured = gateway.handle_request(
            {
                "action": "configure_account",
                "account_no": "2222",
                "password": "4321",
            }
        )
        refreshed = gateway.handle_request({"action": "account_snapshot_refresh"})

        self.assertTrue(configured["ok"])
        self.assertEqual(configured["account_no"], "0000002222")
        self.assertTrue(refreshed["ok"])
        self.assertEqual(refreshed["resolved_account_no"], "0000002222")
        self.assertEqual(fake.calls[0]["account_no"], "0000002222")
        self.assertEqual(fake.calls[0]["password"], "4321")

    def test_disconnect_clears_gateway_memory_and_forces_disconnected_status(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
        )

        gateway.handle_request(
            {
                "action": "configure_account",
                "account_no": "0000009999",
                "password": "4321",
            }
        )
        refreshed = gateway.handle_request({"action": "account_snapshot_refresh"})
        disconnected = gateway.handle_request({"action": "disconnect", "confirm_disconnect": True})
        status = gateway.handle_request({"action": "status"})
        cached = gateway.handle_request({"action": "account_snapshot"})

        self.assertTrue(refreshed["ok"])
        self.assertTrue(disconnected["ok"])
        self.assertTrue(disconnected["disconnected"])
        self.assertTrue(disconnected["memory_cleared"])
        self.assertFalse(status["connected"])
        self.assertFalse(status["primary_connected"])
        self.assertEqual(status["status"], "DISCONNECTED")
        self.assertEqual(status["accounts"], [])
        self.assertIsNone(status["resolved_account_no"])
        self.assertFalse(status["password_configured"])
        self.assertFalse(status["capabilities"]["account_snapshot"])
        self.assertFalse(status["capabilities"]["order_submit"])
        self.assertFalse(cached["ok"])
        self.assertEqual(cached["error"], "gateway_snapshot_unavailable")

    def test_disconnect_is_idempotent(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        first = gateway.handle_request({"action": "disconnect", "confirm_disconnect": True})
        second = gateway.handle_request({"action": "disconnect", "confirm_disconnect": True})
        status = gateway.handle_request({"action": "status"})

        self.assertTrue(first["ok"])
        self.assertTrue(second["ok"])
        self.assertTrue(first["disconnected"])
        self.assertTrue(second["disconnected"])
        self.assertFalse(status["connected"])
        self.assertEqual(status["status"], "DISCONNECTED")

    def test_account_window_requires_explicit_confirmation(self) -> None:
        fake = AccountWindowFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "account_window"})

        self.assertFalse(payload["ok"])
        self.assertFalse(payload["account_window_opened"])
        self.assertEqual(payload["status"], "ACCOUNT_WINDOW_CONFIRMATION_REQUIRED")
        self.assertEqual(fake.account_window_calls, 0)

    def test_account_window_action_is_owned_by_gateway_process(self) -> None:
        fake = AccountWindowFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "account_window", "confirm_account_window": True})

        self.assertTrue(payload["ok"])
        self.assertTrue(payload["account_window_opened"])
        self.assertEqual(fake.account_window_calls, 1)

    def test_session_console_html_contains_split_server_controls(self) -> None:
        html = _GATEWAY_MODULE._session_console_html(
            {
                "session_id": "session-1",
                "connected": False,
                "server_mode": None,
                "accounts": [],
                "capabilities": {"order_submit": False},
            }
        )

        self.assertIn("Kiwoom Gateway", html)
        self.assertIn("connect", html)
        self.assertIn("http://127.0.0.1:8000/autotrade", html)
        self.assertIn("configure_account", html)
        self.assertIn("disconnect", html)
        self.assertIn("AbortController", html)
        self.assertIn("account_snapshot_refresh_timeout", html)
        self.assertIn("account_snapshot_refresh", html)
        self.assertIn("4자리 비밀번호", html)
        self.assertIn("잔고/보유 확인", html)

    def test_quotes_and_submit_contracts_are_read_only(self) -> None:
        gateway = KiwoomSessionGateway(ConnectedFakeKiwoomClient(), session_id="session-1")

        quotes = gateway.handle_request({"action": "quotes", "codes": ["A005930"], "mode": "live"})
        submit = gateway.handle_request({"action": "order_submit", "code": "005930", "side": "BUY", "qty": 1})

        self.assertTrue(quotes["ok"])
        self.assertEqual(quotes["quotes"][0]["code"], "005930")
        self.assertEqual(quotes["quotes"][0]["source"], "live")
        self.assertFalse(submit["accepted"])
        self.assertFalse(submit["submitted"])
        self.assertEqual(submit["status"], "NOT_IMPLEMENTED")

    def test_live_quotes_use_batch_client_path_when_available(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "quotes", "codes": ["A005930", "000660"], "mode": "live", "require_live": True})

        self.assertTrue(payload["ok"])
        self.assertEqual([row["code"] for row in payload["quotes"]], ["005930", "000660"])
        self.assertEqual(payload["quotes"][0]["price"], 71000)
        self.assertIn({"method": "get_current_prices", "codes": ["005930", "000660"]}, fake.calls)
        self.assertNotIn({"method": "get_current_price", "code": "005930"}, fake.calls)

    def test_live_quotes_surface_missing_codes_from_batch_response(self) -> None:
        fake = PartialBatchQuoteFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "quotes", "codes": ["005930", "000660"], "mode": "live", "require_live": True})

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["quotes"][0]["source"], "live")
        self.assertEqual(payload["quotes"][1]["source"], "live_partial")
        self.assertEqual(payload["quotes"][1]["error"], "missing_live_quote")
        self.assertIn("000660: missing_live_quote", payload["errors"])

    def test_live_quotes_do_not_touch_client_when_gateway_is_disconnected(self) -> None:
        fake = DisconnectedQuoteFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "quotes", "codes": ["A005930"], "mode": "live", "require_live": True})

        self.assertTrue(payload["ok"])
        self.assertFalse(payload["connected"])
        self.assertEqual(payload["feed_status"], "DISCONNECTED")
        self.assertEqual(payload["quotes"][0]["code"], "005930")
        self.assertIsNone(payload["quotes"][0]["price"])
        self.assertEqual(payload["quotes"][0]["source"], "none")
        self.assertEqual(payload["quotes"][0]["error"], "live_quote_required")
        self.assertEqual(payload["errors"], ["005930: live quote requested but Kiwoom session is disconnected"])
        self.assertEqual(fake.quote_calls, 0)

    def test_daily_bars_delegates_to_existing_session_get_daily(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "daily_bars", "code": "A005930", "end_yyyymmdd": "20260524"})

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["code"], "005930")
        self.assertEqual(payload["end_yyyymmdd"], "20260524")
        self.assertEqual(payload["rows"], 2)
        self.assertEqual(payload["daily"][0]["close"], 71000)
        self.assertEqual(fake.calls[-1], {"method": "get_daily", "code": "005930", "end_yyyymmdd": "20260524"})

    def test_daily_bars_accepts_dataframe_from_existing_session(self) -> None:
        class DataFrameDailyFakeKiwoomClient(ConnectedFakeKiwoomClient):
            def get_daily(self, code: str, end_yyyymmdd: str) -> pd.DataFrame:
                self.calls.append({"method": "get_daily", "code": code, "end_yyyymmdd": end_yyyymmdd})
                return pd.DataFrame(
                    [
                        {
                            "date": "20260522",
                            "open": 71000,
                            "high": 73000,
                            "low": 70500,
                            "close": 72500,
                            "volume": 1200,
                        }
                    ]
                )

        fake = DataFrameDailyFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "daily_bars", "code": "A005930", "end_yyyymmdd": "20260524"})

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["rows"], 1)
        self.assertEqual(payload["columns"], ["date", "open", "high", "low", "close", "volume"])
        self.assertEqual(payload["daily"][0]["close"], 72500)

    def test_daily_bars_do_not_touch_client_when_gateway_is_disconnected(self) -> None:
        fake = DisconnectedDailyBarsFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "daily_bars", "code": "A005930", "end_yyyymmdd": "20260524"})

        self.assertFalse(payload["ok"])
        self.assertFalse(payload["connected"])
        self.assertEqual(payload["code"], "005930")
        self.assertEqual(payload["end_yyyymmdd"], "20260524")
        self.assertEqual(payload["error"], "gateway_disconnected")
        self.assertEqual(fake.daily_calls, [])

    def test_foreign_avg_prices_delegate_to_existing_session(self) -> None:
        class ForeignAvgFakeKiwoomClient(ConnectedFakeKiwoomClient):
            def get_foreign_avg_prices(self, code: str, end_yyyymmdd: str, windows=(5, 20, 40)):
                self.calls.append(
                    {
                        "method": "get_foreign_avg_prices",
                        "code": code,
                        "end_yyyymmdd": end_yyyymmdd,
                        "windows": list(windows),
                    }
                )
                return {"5": 71234.0, "20": 70111.0, "40": None}

        fake = ForeignAvgFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "foreign_avg_prices", "code": "A005930", "end_yyyymmdd": "20260524", "windows": [5, 20, 40]})

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["code"], "005930")
        self.assertEqual(payload["foreign_avg"]["5"], 71234.0)
        self.assertEqual(payload["windows"], [5, 20, 40])
        self.assertEqual(
            fake.calls[-1],
            {"method": "get_foreign_avg_prices", "code": "005930", "end_yyyymmdd": "20260524", "windows": [5, 20, 40]},
        )

    def test_foreign_avg_price_source_accepts_dataframe(self) -> None:
        class ForeignSourceFakeKiwoomClient(ConnectedFakeKiwoomClient):
            def get_foreign_avg_price_source(self, code: str, end_yyyymmdd: str, count: int = 200) -> pd.DataFrame:
                self.calls.append(
                    {
                        "method": "get_foreign_avg_price_source",
                        "code": code,
                        "end_yyyymmdd": end_yyyymmdd,
                        "count": count,
                    }
                )
                return pd.DataFrame(
                    [
                        {"date": "20260523", "foreign_net_qty": 1000, "foreign_net_amt": None},
                        {"date": "20260524", "foreign_net_qty": -500, "foreign_net_amt": None},
                    ]
                )

        fake = ForeignSourceFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "foreign_avg_price_source", "code": "A005930", "end_yyyymmdd": "20260524", "count": 200})

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["code"], "005930")
        self.assertEqual(payload["rows"], 2)
        self.assertEqual(payload["foreign_source"][0]["foreign_net_qty"], 1000)
        self.assertEqual(payload["columns"], ["date", "foreign_net_qty", "foreign_net_amt"])

    def test_chejan_events_surfaces_gateway_errors(self) -> None:
        gateway = KiwoomSessionGateway(ChejanFailureFakeKiwoomClient(), session_id="session-1")

        payload = gateway.handle_request({"action": "chejan_events", "limit": 200})

        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "chejan queue unavailable")

    def test_chejan_events_return_connected_events_and_forward_limit(self) -> None:
        gateway = KiwoomSessionGateway(ConnectedFakeKiwoomClient(), session_id="session-1")

        payload = gateway.handle_request({"action": "chejan_events", "limit": 37})

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["session_id"], "session-1")
        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertEqual(payload["events"], [{"event_type": "order", "limit": 37}])
        self.assertNotIn("error", payload)

    def test_chejan_events_do_not_touch_client_when_gateway_is_disconnected(self) -> None:
        fake = DisconnectedChejanFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "chejan_events", "limit": 200})

        self.assertFalse(payload["ok"])
        self.assertFalse(payload["connected"])
        self.assertEqual(payload["error"], "gateway_disconnected")
        self.assertEqual(payload["events"], [])
        self.assertEqual(fake.drain_calls, 0)

    def test_live_order_submit_requires_enabled_gateway_and_matching_session_contract(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        journal_path = self._journal_path("test_live_gateway_order_intents.json")
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
        )
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

        status = gateway.handle_request({"action": "status"})
        submitted = gateway.handle_request(
            {
                "action": "order_submit",
                "confirm_live": True,
                "gateway_session_id": "session-1",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "qty": 1,
                "price_type": "limit",
                "limit_price": 71000,
                "idempotency_key": "live-submit-1",
            }
        )

        self.assertTrue(status["capabilities"]["order_submit"])
        self.assertTrue(submitted["accepted"])
        self.assertTrue(submitted["submitted"])
        self.assertEqual(submitted["status"], "ACCEPTED")
        self.assertEqual(fake.submitted_orders[0]["code"], "005930")

    def test_live_order_submit_blocks_same_account_code_side_after_acceptance(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        journal_path = self._journal_path("test_live_gateway_order_intents_duplicate.json")
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
        )
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
        base_request = {
            "action": "order_submit",
            "confirm_live": True,
            "gateway_session_id": "session-1",
            "account_no": "0000009999",
            "code": "005930",
            "side": "BUY",
            "qty": 1,
            "price_type": "limit",
            "limit_price": 71000,
        }

        first = gateway.handle_request({**base_request, "idempotency_key": "live-submit-1"})
        second = gateway.handle_request({**base_request, "idempotency_key": "live-submit-2"})

        self.assertTrue(first["accepted"])
        self.assertFalse(second["accepted"])
        self.assertFalse(second["submitted"])
        self.assertEqual(second["status"], "LIVE_SUBMIT_BLOCKED")
        self.assertIn("active gateway order intent already exists", second["blockers"])
        self.assertEqual(len(fake.submitted_orders), 1)

    def test_live_order_cancel_submits_cancel_buy_with_idempotent_replay(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        journal_path = self._journal_path("test_live_gateway_order_cancel_intents.json")
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
        )

        request = {
            "action": "order_cancel",
            "confirm_live": True,
            "gateway_session_id": "session-1",
            "account_no": "0000009999",
            "code": "005930",
            "side": "BUY",
            "remaining_qty": 1,
            "order_no": "12345",
            "idempotency_key": "live-cancel-1",
        }
        first = gateway.handle_request(request)
        replay = gateway.handle_request(request)

        self.assertTrue(first["accepted"])
        self.assertTrue(first["submitted"])
        self.assertEqual(first["status"], "ACCEPTED")
        self.assertTrue(replay["accepted"])
        self.assertTrue(replay["submitted"])
        self.assertEqual(len(fake.submitted_orders), 1)
        self.assertEqual(fake.submitted_orders[0]["side"], "cancel_buy")
        self.assertEqual(fake.submitted_orders[0]["qty"], 1)
        self.assertEqual(fake.submitted_orders[0]["order_no"], "12345")

    def test_live_order_cancel_blocks_invalid_remaining_quantity_without_exception(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
        )

        payload = gateway.handle_request(
            {
                "action": "order_cancel",
                "confirm_live": True,
                "gateway_session_id": "session-1",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "remaining_qty": "bad",
                "order_no": "12345",
                "idempotency_key": "live-cancel-bad-qty",
            }
        )

        self.assertFalse(payload["accepted"])
        self.assertFalse(payload["submitted"])
        self.assertEqual(payload["status"], "CANCEL_BLOCKED")
        self.assertIn("remaining quantity is required", payload["blockers"])
        self.assertEqual(fake.submitted_orders, [])

    def test_live_order_cancel_blocks_second_active_cancel_for_same_order(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        with tempfile.TemporaryDirectory() as temp_dir:
            journal_path = Path(temp_dir) / "test_live_gateway_order_cancel_duplicate.json"
            gateway = KiwoomSessionGateway(
                fake,
                session_id="session-1",
                intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
                live_orders_enabled=True,
                max_order_qty=10,
                max_order_value=1_000_000,
            )
            base_request = {
                "action": "order_cancel",
                "confirm_live": True,
                "gateway_session_id": "session-1",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "remaining_qty": 1,
                "order_no": "12345",
            }

            first = gateway.handle_request({**base_request, "idempotency_key": "live-cancel-1"})
            second = gateway.handle_request({**base_request, "idempotency_key": "live-cancel-2"})

            self.assertTrue(first["accepted"])
            self.assertFalse(second["accepted"])
            self.assertFalse(second["submitted"])
            self.assertEqual(second["status"], "CANCEL_BLOCKED")
            self.assertEqual(second["active_idempotency_key"], "live-cancel-1")
            self.assertIn("active gateway cancel intent already exists", second["blockers"])
            self.assertEqual(len(fake.submitted_orders), 1)

    def test_live_order_cancel_replays_terminal_fill_after_cached_reconciliation(self) -> None:
        fake = CancelReconciliationFakeKiwoomClient()
        with tempfile.TemporaryDirectory() as temp_dir:
            journal_path = Path(temp_dir) / "test_live_gateway_order_cancel_reconciled_fill.json"
            gateway = KiwoomSessionGateway(
                fake,
                session_id="session-1",
                intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
                live_orders_enabled=True,
                max_order_qty=10,
                max_order_value=1_000_000,
            )
            request = {
                "action": "order_cancel",
                "confirm_live": True,
                "gateway_session_id": "session-1",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "remaining_qty": 1,
                "order_no": "12345",
            }

            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            first = gateway.handle_request({**request, "idempotency_key": "live-cancel-1"})

            fake.open_orders_rows = []
            fake.order_history_rows = [
                {
                    "account_no": "0000009999",
                    "code": "005930",
                    "side": "BUY",
                    "order_no": "12345",
                    "status": "FILLED",
                    "remaining_qty": 0,
                }
            ]
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            second = gateway.handle_request({**request, "idempotency_key": "live-cancel-2"})

            self.assertTrue(first["accepted"])
            self.assertEqual(second["status"], "FILLED")
            self.assertFalse(second["submitted"])
            self.assertNotEqual(second["status"], "CANCEL_BLOCKED")
            self.assertEqual(len(fake.submitted_orders), 1)

    def test_live_order_cancel_sell_replays_terminal_fill_without_resubmitting(self) -> None:
        fake = CancelReconciliationFakeKiwoomClient()
        with tempfile.TemporaryDirectory() as temp_dir:
            journal_path = Path(temp_dir) / "test_live_gateway_order_cancel_sell_reconciled_fill.json"
            gateway = KiwoomSessionGateway(
                fake,
                session_id="session-1",
                intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
                live_orders_enabled=True,
                max_order_qty=10,
                max_order_value=1_000_000,
            )
            request = {
                "action": "order_cancel",
                "confirm_live": True,
                "gateway_session_id": "session-1",
                "account_no": "0000009999",
                "code": "005930",
                "side": "SELL",
                "remaining_qty": 1,
                "order_no": "12345",
            }

            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            first = gateway.handle_request({**request, "idempotency_key": "live-cancel-sell-1"})

            fake.open_orders_rows = []
            fake.order_history_rows = [
                {
                    "account_no": "0000009999",
                    "code": "005930",
                    "side": "SELL",
                    "order_no": "12345",
                    "status": "FILLED",
                    "remaining_qty": 0,
                }
            ]
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            second = gateway.handle_request({**request, "idempotency_key": "live-cancel-sell-2"})

            self.assertTrue(first["accepted"])
            self.assertEqual(second["status"], "FILLED")
            self.assertFalse(second["submitted"])
            self.assertNotEqual(second["status"], "CANCEL_BLOCKED")
            self.assertEqual(len(fake.submitted_orders), 1)

    def test_live_order_cancel_replays_us_spelling_canceled_terminal_status(self) -> None:
        fake = CancelReconciliationFakeKiwoomClient()
        with tempfile.TemporaryDirectory() as temp_dir:
            journal_path = Path(temp_dir) / "test_live_gateway_order_cancel_reconciled_canceled.json"
            gateway = KiwoomSessionGateway(
                fake,
                session_id="session-1",
                intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
                live_orders_enabled=True,
                max_order_qty=10,
                max_order_value=1_000_000,
            )
            request = {
                "action": "order_cancel",
                "confirm_live": True,
                "gateway_session_id": "session-1",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "remaining_qty": 1,
                "order_no": "12345",
            }

            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            first = gateway.handle_request({**request, "idempotency_key": "live-cancel-canceled-1"})

            fake.open_orders_rows = []
            fake.order_history_rows = [
                {
                    "account_no": "0000009999",
                    "code": "005930",
                    "side": "BUY",
                    "order_no": "12345",
                    "status": "CANCELED",
                    "remaining_qty": 0,
                }
            ]
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            second = gateway.handle_request({**request, "idempotency_key": "live-cancel-canceled-2"})

            self.assertTrue(first["accepted"])
            self.assertEqual(second["status"], "CANCELLED")
            self.assertFalse(second["submitted"])
            self.assertNotEqual(second["status"], "CANCEL_BLOCKED")
            self.assertEqual(len(fake.submitted_orders), 1)

    def test_live_order_cancel_replays_terminal_fill_after_cached_chejan_reconciliation(self) -> None:
        fake = CancelReconciliationFakeKiwoomClient()
        with tempfile.TemporaryDirectory() as temp_dir:
            journal_path = Path(temp_dir) / "test_live_gateway_order_cancel_reconciled_chejan_fill.json"
            gateway = KiwoomSessionGateway(
                fake,
                session_id="session-1",
                intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
                live_orders_enabled=True,
                max_order_qty=10,
                max_order_value=1_000_000,
            )
            request = {
                "action": "order_cancel",
                "confirm_live": True,
                "gateway_session_id": "session-1",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "remaining_qty": 1,
                "order_no": "12345",
            }

            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            first = gateway.handle_request({**request, "idempotency_key": "live-cancel-chejan-1"})

            fake.open_orders_rows = []
            fake.order_history_rows = []
            fake.chejan_events_rows = [
                {
                    "account_no": "0000009999",
                    "code": "005930",
                    "side": "BUY",
                    "order_no": "12345",
                    "status": "FILLED",
                    "remaining_qty": 0,
                }
            ]
            gateway.handle_request({"action": "chejan_events", "limit": 20})
            second = gateway.handle_request({**request, "idempotency_key": "live-cancel-chejan-2"})

            self.assertTrue(first["accepted"])
            self.assertEqual(second["status"], "FILLED")
            self.assertEqual(second["reconciliation_source"], "chejan_events")
            self.assertFalse(second["submitted"])
            self.assertNotEqual(second["status"], "CANCEL_BLOCKED")
            self.assertEqual(len(fake.submitted_orders), 1)

    def test_live_order_cancel_replays_terminal_cancelled_after_cached_chejan_reconciliation(self) -> None:
        fake = CancelReconciliationFakeKiwoomClient()
        with tempfile.TemporaryDirectory() as temp_dir:
            journal_path = Path(temp_dir) / "test_live_gateway_order_cancel_reconciled_chejan_cancelled.json"
            gateway = KiwoomSessionGateway(
                fake,
                session_id="session-1",
                intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
                live_orders_enabled=True,
                max_order_qty=10,
                max_order_value=1_000_000,
            )
            request = {
                "action": "order_cancel",
                "confirm_live": True,
                "gateway_session_id": "session-1",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "remaining_qty": 1,
                "order_no": "12345",
            }

            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            first = gateway.handle_request({**request, "idempotency_key": "live-cancel-chejan-cancelled-1"})

            fake.open_orders_rows = []
            fake.order_history_rows = []
            fake.chejan_events_rows = [
                {
                    "account_no": "0000009999",
                    "code": "005930",
                    "side": "BUY",
                    "order_no": "12345",
                    "status": "CANCELED",
                    "remaining_qty": 0,
                }
            ]
            gateway.handle_request({"action": "chejan_events", "limit": 20})
            second = gateway.handle_request({**request, "idempotency_key": "live-cancel-chejan-cancelled-2"})

            self.assertTrue(first["accepted"])
            self.assertEqual(second["status"], "CANCELLED")
            self.assertEqual(second["reconciliation_source"], "chejan_events")
            self.assertFalse(second["submitted"])
            self.assertNotEqual(second["status"], "CANCEL_BLOCKED")
            self.assertEqual(len(fake.submitted_orders), 1)

    def test_worker_live_order_timeout_cancels_unstarted_queued_submit(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        journal_path = self._journal_path("test_live_gateway_order_intents_timeout.json")
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
        )
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
        result_holder: dict[str, dict] = {}

        def worker() -> None:
            result_holder["payload"] = gateway.handle_request_from_worker_thread(
                {
                    "action": "order_submit",
                    "confirm_live": True,
                    "gateway_session_id": "session-1",
                    "account_no": "0000009999",
                    "code": "005930",
                    "side": "BUY",
                    "qty": 1,
                    "price_type": "limit",
                    "limit_price": 71000,
                    "idempotency_key": "timeout-submit-1",
                },
                timeout_sec=0.01,
            )

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(timeout=1.0)
        self.assertFalse(thread.is_alive())

        payload = result_holder["payload"]
        self.assertFalse(payload["accepted"])
        self.assertFalse(payload["submitted"])
        self.assertEqual(payload["status"], "ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED")

        gateway.drain_pending_requests_for_test(limit=1)
        self.assertEqual(fake.submitted_orders, [])

    def test_worker_live_order_queue_full_rejects_without_submission(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        journal_path = self._journal_path("test_live_gateway_order_intents_queue_full.json")
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            intent_journal=_GATEWAY_MODULE.OrderIntentJournal(journal_path),
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
            max_request_queue_size=1,
        )
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
        blocker_result: dict[str, dict] = {}
        submit_result: dict[str, dict] = {}

        def blocked_worker() -> None:
            blocker_result["payload"] = gateway.handle_request_from_worker_thread(
                {"action": "quotes", "codes": ["005930"], "mode": "live"},
                timeout_sec=1.0,
            )

        first_thread = threading.Thread(target=blocked_worker)
        first_thread.start()
        self.assertTrue(gateway.wait_for_pending_request(timeout_sec=1.0))

        def submit_worker() -> None:
            submit_result["payload"] = gateway.handle_request_from_worker_thread(
                {
                    "action": "order_submit",
                    "confirm_live": True,
                    "gateway_session_id": "session-1",
                    "account_no": "0000009999",
                    "code": "005930",
                    "side": "BUY",
                    "qty": 1,
                    "price_type": "limit",
                    "limit_price": 71000,
                    "idempotency_key": "queue-full-submit-1",
                },
                timeout_sec=1.0,
            )

        second_thread = threading.Thread(target=submit_worker)
        second_thread.start()
        second_thread.join(timeout=1.0)
        self.assertFalse(second_thread.is_alive())

        payload = submit_result["payload"]
        self.assertFalse(payload["accepted"])
        self.assertFalse(payload["submitted"])
        self.assertEqual(payload["status"], "GATEWAY_QUEUE_FULL")
        self.assertEqual(payload["request_queue_limit"], 1)
        self.assertGreaterEqual(payload["request_queue_size"], 1)

        gateway.drain_pending_requests_for_test(limit=1)
        first_thread.join(timeout=1.0)
        self.assertFalse(first_thread.is_alive())
        self.assertEqual(fake.submitted_orders, [])

    def test_order_preview_uses_gateway_hard_blockers_without_submitting(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"})

        preview = gateway.handle_request(
            {
                "action": "order_preview",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "qty": 1,
                "price_type": "limit",
                "limit_price": 71000,
                "idempotency_key": "preview-key",
            }
        )

        self.assertFalse(preview["accepted"])
        self.assertFalse(preview["submitted"])
        self.assertIn("working order already exists", preview["blockers"])
        self.assertTrue(preview["capabilities"]["order_preview_hard_blockers"])
        self.assertEqual(len(fake.calls), 1)

    def test_order_preview_requires_cached_snapshot_without_broker_read(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        preview = gateway.handle_request(
            {
                "action": "order_preview",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "qty": 1,
                "price_type": "limit",
                "limit_price": 71000,
                "idempotency_key": "preview-key",
            }
        )

        self.assertFalse(preview["accepted"])
        self.assertIn("gateway snapshot is unavailable; refresh account snapshot first", preview["blockers"])
        self.assertEqual(len(fake.calls), 0)

    def test_order_preview_applies_gateway_max_order_limits(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            max_order_qty=1,
            max_order_value=50000,
        )
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"})

        preview = gateway.handle_request(
            {
                "action": "order_preview",
                "account_no": "0000009999",
                "code": "000660",
                "side": "BUY",
                "qty": 2,
                "price_type": "limit",
                "limit_price": 71000,
                "idempotency_key": "preview-key",
            }
        )

        self.assertFalse(preview["accepted"])
        self.assertIn("order quantity exceeds gateway max quantity", preview["blockers"])
        self.assertIn("order value exceeds gateway max value", preview["blockers"])
        self.assertEqual(len(fake.calls), 1)

    def test_order_preview_capability_reflects_live_submit_arming(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
        )
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"})

        preview = gateway.handle_request(
            {
                "action": "order_preview",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "qty": 1,
                "price_type": "limit",
                "limit_price": 71000,
                "idempotency_key": "preview-key",
            }
        )

        self.assertTrue(preview["accepted"])
        self.assertTrue(preview["capabilities"]["order_submit"])

    def test_order_preview_accepts_market_sell_without_limit_price(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            live_orders_enabled=True,
            max_order_qty=10,
            max_order_value=1_000_000,
        )
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"})

        preview = gateway.handle_request(
            {
                "action": "order_preview",
                "account_no": "0000009999",
                "code": "005930",
                "side": "SELL",
                "qty": 1,
                "price_type": "market",
                "limit_price": 0,
                "hoga": "03",
                "idempotency_key": "preview-key",
            }
        )

        self.assertTrue(preview["accepted"])
        self.assertNotIn("positive limit_price is required for limit preview", list(preview.get("blockers") or []))

    def test_order_preview_blocks_live_submit_when_hard_caps_are_missing(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        gateway = KiwoomSessionGateway(
            fake,
            session_id="session-1",
            live_orders_enabled=True,
        )
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "1234"})

        preview = gateway.handle_request(
            {
                "action": "order_preview",
                "account_no": "0000009999",
                "code": "005930",
                "side": "BUY",
                "qty": 1,
                "price_type": "limit",
                "limit_price": 71000,
                "idempotency_key": "preview-key",
            }
        )

        self.assertFalse(preview["accepted"])
        self.assertFalse(preview["capabilities"]["order_submit"])
        self.assertIn("gateway max order quantity/value caps are required before live submit", preview["blockers"])

        status = gateway.handle_request({"action": "status"})
        self.assertFalse(status["capabilities"]["order_submit"])


if __name__ == "__main__":
    unittest.main()
