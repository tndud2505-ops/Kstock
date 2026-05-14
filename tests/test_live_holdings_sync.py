import unittest
import threading
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from domains.execution.account_service_application import AccountService

_WEB_SHELL_SERVICE_PATH = Path(__file__).resolve().parents[1] / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class _NoAccountsClient:
    def get_account_numbers(self) -> list[str]:
        return []


class _ConnectedPrimaryClient:
    def backend_status(self) -> dict:
        return {"backend": "real", "connected": True}

    def get_account_numbers(self) -> list[str]:
        return ["1234567602"]

    def is_connected(self) -> bool:
        return True

    def get_server_gubun(self) -> str:
        return "0"


class LiveHoldingsSyncTests(unittest.TestCase):
    def test_account_service_uses_explicit_full_account_when_account_list_is_temporarily_empty(self) -> None:
        service = AccountService(_NoAccountsClient(), account_no="1234567602", password="1234")

        resolved = service.resolve_account_no()

        self.assertEqual(resolved, "1234567602")

    def test_account_service_does_not_treat_partial_hint_as_resolved_account(self) -> None:
        service = AccountService(_NoAccountsClient(), account_no="7602", password="1234")

        resolved = service.resolve_account_no()

        self.assertIsNone(resolved)

    def test_autotrade_summary_refreshes_live_positions_in_real_mode(self) -> None:
        service = object.__new__(WebShellService)
        refresh_flags: list[bool] = []

        service.get_autotrade_state = lambda: {"mode": "real"}
        service.list_autotrade_candidates = lambda limit, allow_live_prices: []
        service.list_orders = lambda limit: []

        def _list_positions(*, refresh_live: bool = False) -> list[dict]:
            refresh_flags.append(refresh_live)
            return [{"code": "217270", "qty": 1}]

        service.list_positions = _list_positions

        summary = WebShellService.get_autotrade_summary(service, limit=5)

        self.assertEqual(refresh_flags, [True])
        self.assertEqual(summary["positions"], [{"code": "217270", "qty": 1}])

    def test_autotrade_summary_keeps_cached_positions_in_paper_mode(self) -> None:
        service = object.__new__(WebShellService)
        refresh_flags: list[bool] = []

        service.get_autotrade_state = lambda: {"mode": "paper"}
        service.list_autotrade_candidates = lambda limit, allow_live_prices: []
        service.list_orders = lambda limit: []

        def _list_positions(*, refresh_live: bool = False) -> list[dict]:
            refresh_flags.append(refresh_live)
            return [{"code": "005930", "qty": 2}]

        service.list_positions = _list_positions

        summary = WebShellService.get_autotrade_summary(service, limit=5)

        self.assertEqual(refresh_flags, [False])
        self.assertEqual(summary["positions"], [{"code": "005930", "qty": 2}])

    def test_account_connect_does_not_open_account_window_automatically(self) -> None:
        service = object.__new__(WebShellService)
        actions: list[str] = []

        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._is_simulation_account_payload = lambda payload: False
        service._openapi_login_automation_enabled = lambda: True
        service._stop_account_bundle_service = lambda: None
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "needs_password",
            "password_configured": False,
            "accounts_total": 3,
            "resolved_account_no": None,
        }

        def _request_action(action: str, **kwargs):
            actions.append(action)
            return {"ok": True}

        service._request_account_bundle_action = _request_action

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(actions, ["connect"])
        self.assertFalse(payload["account_window_opened"])
        self.assertTrue(payload["account_window_required"])

    def test_account_prepare_does_not_open_login_window_when_automation_is_disabled(self) -> None:
        service = object.__new__(WebShellService)
        actions: list[str] = []

        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: False
        service._build_account_overview_payload = lambda **kwargs: {
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "password_configured": True,
        }
        service._request_account_bundle_action = lambda action, **kwargs: actions.append(action) or {"ok": True}

        payload = WebShellService.connect_account_api(service, request_login_if_manual=False)

        self.assertEqual(actions, [])
        self.assertFalse(payload["login_requested"])
        self.assertFalse(payload["login_automation_enabled"])
        self.assertIn("automation is disabled", payload["next_step"])

    def test_manual_account_connect_requests_login_without_blocking_connect(self) -> None:
        service = object.__new__(WebShellService)
        actions: list[str] = []

        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: False
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "password_configured": True,
        }
        service._build_account_overview_payload = lambda **kwargs: {
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "password_configured": True,
        }

        def _request_action(action: str, **kwargs):
            actions.append(action)
            return {"ok": True}

        service._request_account_bundle_action = _request_action

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(actions, ["request_login"])
        self.assertTrue(payload["login_requested"])
        self.assertFalse(payload["login_completed"])

    def test_prepare_opens_account_window_only_after_refresh_confirms_auth_failure(self) -> None:
        service = object.__new__(WebShellService)
        account_window_calls: list[bool] = []

        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {"connected": False, "auth_status": "disconnected"}
        service.connect_account_api = lambda open_account_window=False, request_login_if_manual=True: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "connected",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "7602",
            "financial_snapshot_ready": False,
        }

        service.show_account_window = lambda: account_window_calls.append(True) or {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "7602",
            "financial_snapshot_ready": True,
            "account_window_opened": True,
            "account_window_automation_success": True,
        }
        service._needs_account_window = lambda payload: not bool(payload.get("financial_snapshot_ready"))
        service._is_simulation_account_payload = lambda payload: False
        service.refresh_account_overview = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "connected",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "7602",
            "financial_snapshot_ready": False,
            "next_step": "Account refresh failed; open the account password window if this keeps failing.",
        }

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(payload["prepare_steps"][:3], ["connect", "refresh", "show_account_window"])
        self.assertEqual(account_window_calls, [True])
        self.assertTrue(payload["account_window_opened"])
        self.assertTrue(payload["prepare_completed"])

    def test_account_session_reset_stops_helper_and_clears_account_cache(self) -> None:
        service = object.__new__(WebShellService)
        stopped: list[bool] = []
        patches: list[dict] = []

        service._account_refresh_lock = threading.Lock()
        service._account_refresh_worker = object()
        service._account_refresh_started_at = "started"
        service._account_refresh_result_payload = {"ok": True}
        service._last_account_overview = {"connected": True}
        service._last_account_error = "old error"
        service._stop_account_bundle_service = lambda: stopped.append(True)
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)
        service._save_state_patch = lambda **kwargs: patches.append(kwargs)

        payload = WebShellService.reset_account_session(service)

        self.assertEqual(stopped, [True])
        self.assertIsNone(service._account_refresh_worker)
        self.assertIsNone(service._last_account_overview)
        self.assertIsNone(service._last_account_error)
        self.assertTrue(payload["session_reset"])
        self.assertEqual(patches[-1]["last_live_sync_status"], "RESET")

    def test_live_account_bundle_stops_helper_after_snapshot_request(self) -> None:
        service = object.__new__(WebShellService)
        stopped: list[bool] = []

        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._account_bundle_service_stderr_lines = []
        service._request_account_bundle_service = lambda request_payload, timeout_sec: {
            "connected": True,
            "server_mode": "real",
            "accounts": ["1234567602"],
            "resolved_account_no": "1234567602",
            "snapshot": {"account_no": "1234567602", "deposit": 1000},
            "errors": {},
        }
        service._stop_account_bundle_service = lambda: stopped.append(True)

        bundle = WebShellService._load_live_account_bundle(service, include_holdings=False, include_open_orders=False)

        self.assertEqual(bundle["resolved_account_no"], "1234567602")
        self.assertEqual(stopped, [True])

    def test_prepare_skips_refresh_when_account_is_already_ready(self) -> None:
        service = object.__new__(WebShellService)
        refresh_calls: list[bool] = []

        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "1234567602",
            "financial_snapshot_ready": True,
        }
        service._is_simulation_account_payload = lambda payload: False
        service.refresh_account_overview = lambda: refresh_calls.append(True) or {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "1234567602",
        }

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(refresh_calls, [])
        self.assertEqual(payload["prepare_steps"], [])
        self.assertTrue(payload["prepare_completed"])

    def test_account_overview_prefers_connected_primary_client_over_helper_status(self) -> None:
        service = object.__new__(WebShellService)

        service.client = _ConnectedPrimaryClient()
        service._runtime_credentials_updated_at = None
        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._get_account_bundle_status = lambda: {
            "backend": "real",
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "accounts": [],
            "account_options": [],
        }

        payload = WebShellService._build_account_overview_payload(
            service,
            allow_live_probe=True,
            persist=False,
        )

        self.assertTrue(payload["connected"])
        self.assertEqual(payload["resolved_account_no"], "1234567602")
        self.assertNotEqual(payload["auth_status"], "disconnected")

    def test_account_connect_logs_primary_client_after_helper_ready(self) -> None:
        service = object.__new__(WebShellService)
        primary_logins: list[bool] = []

        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: True
        service._request_account_bundle_action = lambda action, **kwargs: {"ok": True}
        service._load_live_account_bundle = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "1234567602",
            "snapshot": {"account_no": "1234567602", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["1234567602"],
        }
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "1234567602",
            "financial_snapshot_ready": True,
        }
        service._needs_account_window = lambda payload: False
        service._stop_account_bundle_service = lambda: None
        service._ensure_primary_client_login = lambda timeout_sec=90.0: primary_logins.append(True) or {
            "attempted": True,
            "connected": True,
        }
        service._build_account_overview_payload = lambda allow_live_probe=True, persist=False: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "1234567602",
            "financial_snapshot_ready": True,
        }

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(primary_logins, [True])
        self.assertTrue(payload["primary_connected"])
        self.assertTrue(payload["login_completed"])

    def test_account_connect_starts_primary_session_after_successful_helper_refresh(self) -> None:
        service = object.__new__(WebShellService)
        primary_logins: list[float] = []

        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: True
        service._ensure_primary_client_login = lambda timeout_sec=90.0: primary_logins.append(timeout_sec) or {
            "attempted": True,
            "connected": True,
        }
        service._build_account_overview_payload = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "1234567602",
            "financial_snapshot_ready": False,
        }
        service._request_account_bundle_action = lambda action, **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "1234567602",
            "snapshot": {"account_no": "1234567602", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["1234567602"],
        }
        service._is_simulation_account_payload = lambda payload: False
        service._needs_account_window = lambda payload: False
        service._load_live_account_bundle = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "1234567602",
            "snapshot": {"account_no": "1234567602", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["1234567602"],
        }
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "1234567602",
            "financial_snapshot_ready": True,
        }
        service._stop_account_bundle_service = lambda: None

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(primary_logins, [90.0])
        self.assertTrue(payload["primary_connected"])
        self.assertTrue(payload["login_completed"])

    def test_cached_account_payload_prefers_ready_state_snapshot_over_incomplete_memory(self) -> None:
        service = object.__new__(WebShellService)

        service._last_account_overview = {
            "connected": True,
            "auth_status": "connected",
            "financial_snapshot_ready": False,
            "resolved_account_no": "1234567602",
        }
        service.state_store = type(
            "StateStore",
            (),
            {
                "load": lambda _self: {
                    "account_snapshot": {
                        "connected": True,
                        "auth_status": "ready",
                        "financial_snapshot_ready": True,
                        "resolved_account_no": "1234567602",
                        "deposit": 1000,
                        "orderable_cash": 1000,
                        "withdrawable_cash": 1000,
                        "d2_estimated_cash": 0,
                        "total_eval_amount": 0,
                        "total_buy_amount": 0,
                        "total_pnl_amount": 0,
                    }
                }
            },
        )()

        payload = WebShellService._cached_account_payload(service)

        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])


if __name__ == "__main__":
    unittest.main()
