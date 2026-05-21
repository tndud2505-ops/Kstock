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

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict]:
        return [{"event_type": "order", "limit": limit}]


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
                    {"action": "account_snapshot_refresh", "account_no": "0000009999"}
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
        refreshed = gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999"})
        cached = gateway.handle_request({"action": "account_snapshot", "account_no": "0000009999"})

        self.assertFalse(empty["ok"])
        self.assertEqual(empty["error"], "gateway_snapshot_unavailable")
        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(refreshed["ok"])
        self.assertTrue(cached["ok"])
        self.assertTrue(cached["cached"])
        self.assertEqual(cached["snapshot"]["account_no"], "0000009999")
        self.assertEqual(len(fake.calls), 1)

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

    def test_order_preview_uses_gateway_hard_blockers_without_submitting(self) -> None:
        fake = ConnectedFakeKiwoomClient()
        gateway = KiwoomSessionGateway(fake, session_id="session-1")
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999"})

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
        gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999"})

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


if __name__ == "__main__":
    unittest.main()
