import threading
import subprocess
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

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
        return 71000

    def get_daily(self, code: str, end_yyyymmdd: str) -> list[dict]:
        self.calls.append({"method": "get_daily", "code": code, "end_yyyymmdd": end_yyyymmdd})
        return [
            {"date": "20260521", "open": 70000, "high": 72000, "low": 69000, "close": 71000, "volume": 1000},
            {"date": "20260522", "open": 71000, "high": 73000, "low": 70500, "close": 72500, "volume": 1200},
        ]

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict]:
        return [{"event_type": "order", "limit": limit}]


class AccountWindowFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def __init__(self) -> None:
        super().__init__()
        self.account_window_calls = 0

    def show_account_window(self) -> None:
        self.account_window_calls += 1


class ChejanFailureFakeKiwoomClient(ConnectedFakeKiwoomClient):
    def drain_chejan_events(self, *, limit: int = 200) -> list[dict]:
        raise RuntimeError("chejan queue unavailable")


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

    def test_account_window_action_is_owned_by_gateway_process(self) -> None:
        fake = AccountWindowFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")

        payload = gateway.handle_request({"action": "account_window"})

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

    def test_chejan_events_surfaces_gateway_errors(self) -> None:
        gateway = KiwoomSessionGateway(ChejanFailureFakeKiwoomClient(), session_id="session-1")

        payload = gateway.handle_request({"action": "chejan_events", "limit": 200})

        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "chejan queue unavailable")

    def test_live_order_submit_requires_enabled_gateway_and_matching_session_contract(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        journal_path = ROOT / "cache" / "test_live_gateway_order_intents.json"
        journal_path.unlink(missing_ok=True)
        self.addCleanup(lambda: journal_path.unlink(missing_ok=True))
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
        journal_path = ROOT / "cache" / "test_live_gateway_order_intents_duplicate.json"
        journal_path.unlink(missing_ok=True)
        self.addCleanup(lambda: journal_path.unlink(missing_ok=True))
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

    def test_worker_live_order_timeout_cancels_unstarted_queued_submit(self) -> None:
        fake = LiveOrderFakeKiwoomClient()
        journal_path = ROOT / "cache" / "test_live_gateway_order_intents_timeout.json"
        journal_path.unlink(missing_ok=True)
        self.addCleanup(lambda: journal_path.unlink(missing_ok=True))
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
        journal_path = ROOT / "cache" / "test_live_gateway_order_intents_queue_full.json"
        journal_path.unlink(missing_ok=True)
        self.addCleanup(lambda: journal_path.unlink(missing_ok=True))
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
