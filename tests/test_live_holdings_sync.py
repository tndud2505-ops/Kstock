import unittest
import threading
import tempfile
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from domains.execution.account_service_application import AccountService
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore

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
        return ["0000009999"]

    def is_connected(self) -> bool:
        return True

    def get_server_gubun(self) -> str:
        return "0"


class _UninitializedPrimaryClient:
    kiwoom = None

    def backend_status(self) -> dict:
        raise AssertionError("primary backend probe should not run before ActiveX initialization")

    def is_connected(self) -> bool:
        raise AssertionError("primary connection probe should not run before ActiveX initialization")

    def login(self, timeout_sec: float = 60.0) -> None:
        raise AssertionError("primary login should stay deferred until a live helper session exists")


class _PrimedDisconnectedPrimaryClient:
    kiwoom = object()

    def is_connected(self) -> bool:
        return False

    def login(self, timeout_sec: float = 60.0) -> None:
        raise AssertionError("primary login should stay deferred until a live helper session exists")


class _HoldingOnlyAccountService:
    holdings: list[dict] = []

    def __init__(self, *_args, **_kwargs) -> None:
        pass

    def get_open_orders(self) -> list[dict]:
        return []

    def get_recent_order_history(self, order_date=None) -> list[dict]:
        return []

    def get_holdings(self) -> list[dict]:
        return list(self.holdings)


class LiveHoldingsSyncTests(unittest.TestCase):
    def test_live_holdings_sync_restores_trade_plan_from_candidate_snapshot(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            order_store.add(
                {
                    "action": "BUY",
                    "code": "108320",
                    "qty": 1,
                    "price": 61200.0,
                    "reason": "rule_engine_buy",
                    "status": "SUBMITTED",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "name": "LX세미콘",
                }
            )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **_kwargs: None
            service.state_store = type(
                "StateStore",
                (),
                {
                    "load": lambda _self: {
                        "candidate_snapshot": {
                            "candidates": [
                                {
                                    "code": "108320",
                                    "name": "LX세미콘",
                                    "group_key": "semiconductor",
                                    "trade_plan": {
                                        "stop_loss": 59306.4,
                                        "target_1": 66401.68,
                                        "target_2": 69239.79,
                                    },
                                }
                            ]
                        }
                    }
                },
            )()

            _HoldingOnlyAccountService.holdings = [
                {
                    "code": "108320",
                    "name": "LX세미콘",
                    "qty": 1,
                    "sellable_qty": 1,
                    "avg_price": 61200.0,
                    "current_price": 61100.0,
                }
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _HoldingOnlyAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("108320")
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertIsNotNone(synced)
        self.assertEqual(synced["group_key"], "semiconductor")
        self.assertEqual(synced["stop_loss"], 59306.4)
        self.assertEqual(synced["target_1"], 66401.68)
        self.assertEqual(synced["target_2"], 69239.79)

    def test_live_holdings_sync_restores_trade_plan_from_recent_buy_order(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            order_store.add(
                {
                    "action": "BUY",
                    "code": "005850",
                    "qty": 1,
                    "price": 64998.11,
                    "reason": "rule_engine_buy",
                    "status": "SUBMITTED",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "name": "에스엘",
                    "group_key": "auto",
                    "stop_loss": 62977.39,
                    "target_1": 70555.11,
                    "target_2": 73586.2,
                }
            )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **_kwargs: None
            service.state_store = type("StateStore", (), {"load": lambda _self: {}})()

            _HoldingOnlyAccountService.holdings = [
                {
                    "code": "005850",
                    "name": "에스엘",
                    "qty": 1,
                    "sellable_qty": 1,
                    "avg_price": 64998.11,
                    "current_price": 64998.11,
                }
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _HoldingOnlyAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("005850")
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertIsNotNone(synced)
        self.assertEqual(synced["group_key"], "auto")
        self.assertEqual(synced["stop_loss"], 62977.39)
        self.assertEqual(synced["target_1"], 70555.11)
        self.assertEqual(synced["target_2"], 73586.2)

    def test_account_service_uses_explicit_full_account_when_account_list_is_temporarily_empty(self) -> None:
        service = AccountService(_NoAccountsClient(), account_no="0000009999", password="1234")

        resolved = service.resolve_account_no()

        self.assertEqual(resolved, "0000009999")

    def test_account_service_does_not_treat_partial_hint_as_resolved_account(self) -> None:
        service = AccountService(_NoAccountsClient(), account_no="9999", password="1234")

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

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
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

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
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

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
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

    def test_prepare_does_not_auto_open_account_window_after_refresh_failure(self) -> None:
        service = object.__new__(WebShellService)
        account_window_calls: list[bool] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {"connected": False, "auth_status": "disconnected"}
        service.connect_account_api = lambda open_account_window=False, request_login_if_manual=True: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "connected",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "9999",
            "financial_snapshot_ready": False,
        }

        service.show_account_window = lambda: account_window_calls.append(True) or {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "9999",
            "financial_snapshot_ready": True,
            "account_window_opened": True,
            "account_window_automation_success": True,
        }
        service._needs_account_window = lambda payload: not bool(payload.get("financial_snapshot_ready"))
        service._is_simulation_account_payload = lambda payload: False
        service._last_account_overview = None
        service._account_auth_cache_payload = None
        service.state_store = type("StateStore", (), {"load": lambda _self: {}})()
        service._cached_runtime_account_context = lambda: {}
        service.refresh_account_overview = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "connected",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "9999",
            "financial_snapshot_ready": False,
            "next_step": "Account refresh failed; open the account password window if this keeps failing.",
        }

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(payload["prepare_steps"][:2], ["connect", "refresh"])
        self.assertEqual(account_window_calls, [])
        self.assertFalse(payload["account_window_opened"])
        self.assertTrue(payload["account_window_required"])
        self.assertTrue(payload["account_window_auto_open_suppressed"])
        self.assertFalse(payload["prepare_completed"])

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

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._account_bundle_service_stderr_lines = []
        service._request_account_bundle_service = lambda request_payload, timeout_sec: {
            "connected": True,
            "server_mode": "real",
            "accounts": ["0000009999"],
            "resolved_account_no": "0000009999",
            "snapshot": {"account_no": "0000009999", "deposit": 1000},
            "errors": {},
        }
        service._stop_account_bundle_service = lambda: stopped.append(True)

        bundle = WebShellService._load_live_account_bundle(service, include_holdings=False, include_open_orders=False)

        self.assertEqual(bundle["resolved_account_no"], "0000009999")
        self.assertEqual(stopped, [True])

    def test_prepare_skips_refresh_when_account_is_already_ready(self) -> None:
        service = object.__new__(WebShellService)
        refresh_calls: list[bool] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
        }
        service._is_simulation_account_payload = lambda payload: False
        service.refresh_account_overview = lambda: refresh_calls.append(True) or {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
        }
        service._ensure_primary_ready_payload = lambda payload: {
            **payload,
            "primary_connected": True,
        }

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(refresh_calls, [])
        self.assertEqual(payload["prepare_steps"], [])
        self.assertTrue(payload["prepare_completed"])

    def test_prepare_restores_primary_client_before_trusting_cached_ready_context(self) -> None:
        service = object.__new__(WebShellService)
        primary_logins: list[float] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {
            "connected": False,
            "auth_status": "disconnected",
            "server_mode": "unknown",
        }
        service._cached_runtime_account_context = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
            "deposit": 1000,
            "orderable_cash": 900,
        }
        service._ensure_primary_client_login = lambda timeout_sec=90.0: primary_logins.append(timeout_sec) or {
            "attempted": True,
            "connected": True,
        }
        service._build_account_overview_payload = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": False,
        }
        service._merge_current_auth_with_snapshot = lambda auth, snap: {
            **auth,
            "financial_snapshot_ready": True,
            "auth_status": "ready",
            "deposit": snap.get("deposit"),
            "orderable_cash": snap.get("orderable_cash"),
        }
        service._is_simulation_account_payload = lambda payload: False

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(primary_logins, [90.0])
        self.assertTrue(payload["prepare_completed"])
        self.assertTrue(payload["primary_connected"])
        self.assertTrue(payload["login_requested"])

    def test_restore_cached_position_strategy_context_from_candidate_snapshot(self) -> None:
        service = object.__new__(WebShellService)
        positions = [
            {
                "code": "108320",
                "group_key": "",
                "stop_loss": None,
                "target_1": None,
                "target_2": None,
                "partial_taken": False,
            }
        ]
        updates: list[dict[str, dict[str, object]]] = []

        service.position_service = type(
            "PositionServiceStub",
            (),
            {
                "list_positions": lambda _self: positions,
                "merge_strategy_contexts": lambda _self, payload: updates.append(payload) or list(payload.keys()),
            },
        )()
        service.order_store = type("OrderStoreStub", (), {"list_recent": lambda _self, _limit: []})()

        payload = WebShellService._restore_cached_position_strategy_context(
            service,
            {
                "candidates": [
                    {
                        "code": "108320",
                        "group_key": "semiconductor",
                        "stop_loss": 59306.4,
                        "target_1": 66401.68,
                        "target_2": 69239.79,
                    }
                ]
            },
        )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["updated"], 1)
        self.assertEqual(updates[0]["108320"]["stop_loss"], 59306.4)
        self.assertEqual(updates[0]["108320"]["group_key"], "semiconductor")

    def test_restore_cached_position_strategy_context_ignores_partial_taken_only(self) -> None:
        service = object.__new__(WebShellService)
        positions = [
            {
                "code": "108320",
                "group_key": "",
                "stop_loss": None,
                "target_1": None,
                "target_2": None,
                "partial_taken": False,
            }
        ]
        updates: list[dict[str, dict[str, object]]] = []

        service.position_service = type(
            "PositionServiceStub",
            (),
            {
                "list_positions": lambda _self: positions,
                "merge_strategy_contexts": lambda _self, payload: updates.append(payload) or list(payload.keys()),
            },
        )()
        service.order_store = type("OrderStoreStub", (), {"list_recent": lambda _self, _limit: []})()

        payload = WebShellService._restore_cached_position_strategy_context(
            service,
            {"candidates": [{"code": "108320", "partial_taken": False}]},
        )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["updated"], 0)
        self.assertEqual(updates, [])

    def test_account_overview_prefers_connected_primary_client_over_helper_status(self) -> None:
        service = object.__new__(WebShellService)

        service.client = _ConnectedPrimaryClient()
        service._runtime_credentials_updated_at = None
        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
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
        self.assertEqual(payload["resolved_account_no"], "0000009999")
        self.assertNotEqual(payload["auth_status"], "disconnected")

    def test_account_overview_uses_helper_status_when_primary_client_is_not_initialized(self) -> None:
        service = object.__new__(WebShellService)

        service.client = _UninitializedPrimaryClient()
        service._runtime_credentials_updated_at = None
        service._last_account_overview = None
        service._last_account_error = None
        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._get_account_bundle_status = lambda: {
            "backend": "real",
            "connected": False,
            "server_mode": "unknown",
            "accounts": [],
            "resolved_account_no": None,
            "password_configured": True,
        }
        service._invalidate_account_auth_cache = lambda: None
        service._save_state_patch = lambda **_kwargs: None

        payload = WebShellService._build_account_overview_payload(
            service,
            allow_live_probe=True,
            persist=False,
        )

        self.assertFalse(payload["connected"])
        self.assertEqual(payload["auth_status"], "disconnected")
        self.assertTrue(payload["primary_probe_deferred"])

    def test_primary_login_defers_when_primary_client_is_not_initialized(self) -> None:
        service = object.__new__(WebShellService)
        service.client = _UninitializedPrimaryClient()
        service._get_account_bundle_status = lambda: {"connected": False}

        payload = WebShellService._ensure_primary_client_login(service)

        self.assertFalse(payload["attempted"])
        self.assertFalse(payload["connected"])
        self.assertTrue(payload["deferred"])

    def test_primary_login_defers_when_helper_session_is_not_connected(self) -> None:
        service = object.__new__(WebShellService)
        service.client = _PrimedDisconnectedPrimaryClient()
        service._get_account_bundle_status = lambda: {"connected": False}

        payload = WebShellService._ensure_primary_client_login(service)

        self.assertFalse(payload["attempted"])
        self.assertFalse(payload["connected"])
        self.assertTrue(payload["deferred"])

    def test_account_connect_logs_primary_client_after_helper_ready(self) -> None:
        service = object.__new__(WebShellService)
        primary_logins: list[bool] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: True
        service._request_account_bundle_action = lambda action, **kwargs: {"ok": True}
        service._load_live_account_bundle = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "snapshot": {"account_no": "0000009999", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["0000009999"],
        }
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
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
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
        }

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(primary_logins, [True])
        self.assertTrue(payload["primary_connected"])
        self.assertTrue(payload["login_completed"])

    def test_account_connect_starts_primary_session_after_successful_helper_refresh(self) -> None:
        service = object.__new__(WebShellService)
        primary_logins: list[float] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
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
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": False,
        }
        service._request_account_bundle_action = lambda action, **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "snapshot": {"account_no": "0000009999", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["0000009999"],
        }
        service._is_simulation_account_payload = lambda payload: False
        service._needs_account_window = lambda payload: False
        service._load_live_account_bundle = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "snapshot": {"account_no": "0000009999", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["0000009999"],
        }
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
        }
        service._stop_account_bundle_service = lambda: None

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(primary_logins, [90.0])
        self.assertTrue(payload["primary_connected"])
        self.assertTrue(payload["login_completed"])

    def test_account_connect_uses_status_probe_when_blocking_login_is_disabled(self) -> None:
        service = object.__new__(WebShellService)
        actions: list[str] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: True
        service._request_account_bundle_action = lambda action, **kwargs: actions.append(action) or {
            "backend": "real",
            "connected": False,
            "server_mode": "unknown",
            "accounts": [],
            "resolved_account_no": None,
            "password_configured": True,
        }
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "password_configured": True,
        }
        service._stop_account_bundle_service = lambda: None

        payload = WebShellService.connect_account_api(service, request_login_if_manual=False)

        self.assertEqual(actions, ["status"])
        self.assertFalse(payload["login_requested"])
        self.assertFalse(payload["login_completed"])
        self.assertIn("login is required", payload["next_step"].lower())

    def test_cached_account_payload_prefers_ready_state_snapshot_over_incomplete_memory(self) -> None:
        service = object.__new__(WebShellService)

        service._last_account_overview = {
            "connected": True,
            "auth_status": "connected",
            "financial_snapshot_ready": False,
            "resolved_account_no": "0000009999",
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
                        "resolved_account_no": "0000009999",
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
