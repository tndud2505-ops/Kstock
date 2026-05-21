import sys
import threading
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.kiwoom_session_port import InProcessKiwoomSessionAdapter

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_gateway_contract", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService

_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_API_SERVER_SPEC = spec_from_file_location("kiwom_api_server_gateway_contract", _API_SERVER_PATH)
if _API_SERVER_SPEC is None or _API_SERVER_SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
_API_SERVER_MODULE = module_from_spec(_API_SERVER_SPEC)
_API_SERVER_SPEC.loader.exec_module(_API_SERVER_MODULE)


class _StateStore:
    def __init__(self, payload):
        self.payload = dict(payload)

    def load(self):
        return dict(self.payload)

    def save(self, payload):
        self.payload = dict(payload)


class _RiskService:
    def buy_window_status(self, now=None):
        return True, None


class _OrderStore:
    def has_working_order(self, *, code: str, action: str):
        return False


class _PendingOrderStore(_OrderStore):
    def list_pending(self, limit: int = 200):
        return [
            {
                "broker_mode": "real",
                "status": "SUBMITTED",
                "code": "005930",
                "remaining_qty": 1,
                "order_no": "1",
            }
        ]

    def realized_pnl_today(self):
        return 0.0


class _EmptyPositionService:
    def list_positions(self):
        return []


class _ExecutionConfig:
    max_new_buys_per_cycle = 2


class _ExecutionService:
    config = _ExecutionConfig()


class _FailingCancelExecutionService(_ExecutionService):
    def cancel_working_live_orders(self, **payload):
        raise AssertionError("external Gateway cancel must not fall back to legacy execution service")


class _FakeKiwoomClient:
    def is_connected(self):
        return True

    def backend_status(self):
        return {"backend": "real", "connected": True, "server_mode": "real"}

    def get_server_gubun(self):
        return "0"


class _SimulationFallbackKiwoomClient(_FakeKiwoomClient):
    def backend_status(self):
        return {"backend": "real", "connected": True}

    def get_server_gubun(self):
        return "1"


class _ExternalGatewayClient:
    external_session_gateway = True
    kiwoom_session_port = True

    def __init__(self):
        self.actions = []
        self.last_request = None

    @property
    def raw_client(self):
        return None

    def backend_status(self):
        self.actions.append("status")
        return {
            "ok": True,
            "session_id": "gateway-session-1",
            "connected": True,
            "primary_connected": True,
            "backend": "external_gateway",
            "server_mode": "real",
            "accounts": ["0000009999"],
            "capabilities": {
                "quotes": True,
                "account_snapshot": True,
                "order_preview_basic": True,
                "order_preview_hard_blockers": False,
                "order_submit": False,
            },
        }

    def is_connected(self):
        return True

    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot_refresh" if payload.get("refresh") else "account_snapshot")
        return {
            "ok": True,
            "generated_at": "2026-05-21T09:05:00+09:00",
            "resolved_account_no": "0000009999",
            "snapshot": {
                "account_no": "0000009999",
                "resolved_account_no": "0000009999",
                "deposit": 1000,
                "orderable_cash": 900,
                "financial_snapshot_ready": True,
                "password_configured": True,
            },
            "holdings": [{"code": "005930", "qty": 1}],
            "open_orders": [{"code": "005930", "order_no": "1"}],
            "errors": {},
        }

    def request(self, payload):
        self.last_request = dict(payload)
        self.actions.append(payload["action"])
        if payload["action"] == "quotes":
            return {
                "ok": True,
                "quotes": [{"code": "005930", "price": 71000, "source": "live", "at": "2026-05-21T09:05:00+09:00"}],
                "feed_status": "LIVE",
                "errors": [],
            }
        if payload["action"] == "order_preview":
            return {
                "ok": True,
                "accepted": False,
                "submitted": False,
                "status": "PREVIEW_BLOCKED",
                "blockers": ["working order already exists"],
                "capabilities": {"order_preview_hard_blockers": True, "order_submit": False},
            }
        return {"ok": False, "error": "unexpected action"}


class _DisconnectedExternalGatewayClient(_ExternalGatewayClient):
    def backend_status(self):
        self.actions.append("status")
        return {
            "ok": True,
            "session_id": "gateway-session-1",
            "connected": False,
            "primary_connected": False,
            "backend": "external_gateway",
            "server_mode": None,
            "accounts": [],
            "account_resolved": False,
            "financial_snapshot_ready": False,
            "capabilities": {
                "quotes": False,
                "account_snapshot": False,
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": False,
            },
        }


class _ConnectedExternalGatewayNoSnapshotClient(_ExternalGatewayClient):
    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot_refresh" if payload.get("refresh") else "account_snapshot")
        return {
            "ok": False,
            "generated_at": "2026-05-21T09:05:00+09:00",
            "snapshot": None,
            "holdings": None,
            "open_orders": None,
            "error": "gateway_snapshot_unavailable",
        }


class _LoginCapableExternalGatewayClient(_ExternalGatewayClient):
    def __init__(self, *, connected: bool = False):
        super().__init__()
        self.connected = connected

    def backend_status(self):
        self.actions.append("status")
        return {
            "ok": True,
            "session_id": "gateway-session-login",
            "connected": self.connected,
            "primary_connected": self.connected,
            "backend": "external_gateway",
            "server_mode": "real" if self.connected else None,
            "accounts": ["0000009999"] if self.connected else [],
            "capabilities": {
                "quotes": self.connected,
                "account_snapshot": self.connected,
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": False,
            },
        }

    def is_connected(self):
        self.actions.append("is_connected")
        return self.connected

    def login(self, timeout_sec: float = 60.0):
        self.actions.append(f"login:{timeout_sec:g}")
        self.connected = True

    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot_refresh" if payload.get("refresh") else "account_snapshot")
        if not self.connected:
            return {
                "ok": False,
                "generated_at": "2026-05-21T09:05:00+09:00",
                "snapshot": None,
                "holdings": None,
                "open_orders": None,
                "error": "gateway_disconnected",
            }
        return {
            "ok": True,
            "generated_at": "2026-05-21T09:05:00+09:00",
            "resolved_account_no": "0000009999",
            "snapshot": {
                "account_no": "0000009999",
                "resolved_account_no": "0000009999",
                "deposit": 1000,
                "orderable_cash": 900,
                "financial_snapshot_ready": True,
                "password_configured": True,
            },
            "holdings": [{"code": "005930", "qty": 1}],
            "open_orders": [],
            "errors": {},
        }


class _FakeService:
    def __init__(self):
        self.last_preview_payload = None

    def get_gateway_status(self):
        return {"connected": True}

    def get_strategy_health(self):
        return {"engine_state": "STOPPED"}

    def get_strategy_config(self):
        return {"context_brake": {"enabled": True}}

    def set_context_brake_enabled(self, **payload):
        return {"context_brake_enabled": payload["enabled"]}

    def get_gateway_account_snapshot(self):
        return {"snapshot": {"financial_snapshot_ready": True}}

    def refresh_gateway_account_snapshot(self):
        return {"refresh_result": {"auth_status": "ready"}}

    def get_gateway_quotes(self, **payload):
        return {"quotes": [{"code": payload["codes"][0], "source": payload["mode"]}]}

    def preview_gateway_order(self, **payload):
        self.last_preview_payload = dict(payload)
        return {"accepted": True, "submitted": False, "code": payload["code"]}

    def submit_gateway_order(self, **payload):
        return {"accepted": False, "submitted": False, "reason": "blocked"}


class GatewayStrategyContractTests(unittest.TestCase):
    def _service(self):
        state = {
            "engine_state": "STOPPED",
            "mode": "paper",
            "account_snapshot": {
                "resolved_account_no": "0000009999",
                "password_configured": True,
                "financial_snapshot_ready": True,
                "deposit": 1000,
                "holdings": [{"code": "005930", "qty": 1}],
                "open_orders": [{"code": "005930", "order_no": "1"}],
            },
            "last_account_sync_at": "2026-05-21T09:00:00+09:00",
            "last_live_sync_at": "2026-05-21T09:01:00+09:00",
            "candidate_snapshot": {"candidate_count": 3},
            "context_brake_enabled": True,
        }
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(state)
        service._last_account_overview = None
        service.client = InProcessKiwoomSessionAdapter(_FakeKiwoomClient())
        service.risk_service = _RiskService()
        service.order_store = _OrderStore()
        return service

    def test_gateway_status_is_session_only_and_does_not_require_autotrade_state(self):
        payload = WebShellService.get_gateway_status(self._service())

        self.assertTrue(payload["connected"])
        self.assertTrue(payload["primary_connected"])
        self.assertEqual(payload["server_mode"], "real")
        self.assertEqual(payload["source"], "in_process_session_port")
        self.assertTrue(payload["capabilities"]["quotes"])
        self.assertFalse(payload["capabilities"]["order_preview"])
        self.assertTrue(payload["capabilities"]["order_preview_basic"])
        self.assertFalse(payload["capabilities"]["order_preview_hard_blockers"])
        self.assertFalse(payload["capabilities"]["order_submit"])
        self.assertTrue(payload["account_resolved"])

    def test_gateway_status_handles_no_cached_account_snapshot(self):
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service._last_account_overview = None
        service.client = InProcessKiwoomSessionAdapter(_FakeKiwoomClient())

        payload = WebShellService.get_gateway_status(service)

        self.assertTrue(payload["connected"])
        self.assertFalse(payload["account_resolved"])
        self.assertFalse(payload["password_configured"])
        self.assertFalse(payload["financial_snapshot_ready"])

    def test_gateway_status_maps_kiwoom_simulation_gubun_correctly(self):
        service = self._service()
        service.client = InProcessKiwoomSessionAdapter(_SimulationFallbackKiwoomClient())

        payload = WebShellService.get_gateway_status(service)

        self.assertEqual(payload["server_mode"], "simulation")

    def test_strategy_health_is_state_only_contract(self):
        payload = WebShellService.get_strategy_health(self._service())

        self.assertEqual(payload["engine_state"], "STOPPED")
        self.assertEqual(payload["mode"], "paper")
        self.assertTrue(payload["buy_window_open"])
        self.assertTrue(payload["context_brake_enabled"])
        self.assertEqual(payload["readiness"]["source"], "strategy_state_only")

    def test_strategy_health_prefers_current_live_watch_set_feed_status(self):
        service = self._service()
        state = service.state_store.load()
        state["live_watch_set"] = {"feed_status": "LIVE"}
        state["last_live_watch_set"] = {"feed_status": "STALE"}
        service.state_store.save(state)

        payload = WebShellService.get_strategy_health(service)

        self.assertEqual(payload["context_feed_status"], "LIVE")

    def test_strategy_config_reports_context_brake(self):
        payload = WebShellService.get_strategy_config(self._service())

        self.assertTrue(payload["context_brake"]["enabled"])
        self.assertTrue(payload["context_brake"]["supported"])
        self.assertFalse(payload["context_brake"]["disable_blocked"])

    def test_gateway_account_snapshot_quotes_and_order_preview_contracts(self):
        service = self._service()

        snapshot = WebShellService.get_gateway_account_snapshot(service)
        quotes = WebShellService.get_gateway_quotes(service, codes=["A005930"], mode="cache")
        preview = WebShellService.preview_gateway_order(
            service,
            side="BUY",
            code="A005930",
            qty=1,
            price_type="limit",
            limit_price=71000,
            idempotency_key="test-key",
        )
        submit = WebShellService.submit_gateway_order(service)

        self.assertTrue(snapshot["snapshot"]["financial_snapshot_ready"])
        self.assertTrue(snapshot["holdings_available"])
        self.assertTrue(snapshot["open_orders_available"])
        self.assertEqual(snapshot["holdings"][0]["code"], "005930")
        self.assertEqual(snapshot["open_orders"][0]["order_no"], "1")
        self.assertEqual(quotes["quotes"][0]["code"], "005930")
        self.assertFalse(quotes["quotes"][0]["price"])
        self.assertTrue(preview["accepted"])
        self.assertFalse(preview["submitted"])
        self.assertEqual(submit["status"], "NOT_IMPLEMENTED")

    def test_api_gateway_and_strategy_functions_wrap_service_payloads(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            self.assertTrue(_API_SERVER_MODULE.gateway_status()["data"]["connected"])
            self.assertTrue(_API_SERVER_MODULE.gateway_account_snapshot()["data"]["snapshot"]["financial_snapshot_ready"])
            self.assertEqual(
                _API_SERVER_MODULE.gateway_quotes(_API_SERVER_MODULE._GatewayQuotesBody(codes=["005930"]))["data"]["quotes"][0]["code"],
                "005930",
            )
            self.assertTrue(
                _API_SERVER_MODULE.gateway_order_preview(
                    _API_SERVER_MODULE._GatewayOrderBody(
                        side="BUY",
                        code="005930",
                        qty=1,
                        limit_price=71000,
                        idempotency_key="test-key",
                        account_no="0000009999",
                        gateway_session_id="gateway-session-1",
                    )
                )["data"]["accepted"]
            )
            self.assertEqual(fake_service.last_preview_payload["account_no"], "0000009999")
            self.assertEqual(fake_service.last_preview_payload["gateway_session_id"], "gateway-session-1")
            self.assertEqual(_API_SERVER_MODULE.strategy_health()["data"]["engine_state"], "STOPPED")
            self.assertTrue(_API_SERVER_MODULE.strategy_config()["data"]["context_brake"]["enabled"])
            body = _API_SERVER_MODULE._AutotradeContextBrakeBody(enabled=True, source="test")
            self.assertTrue(_API_SERVER_MODULE.strategy_context_brake(body)["data"]["context_brake_enabled"])
            with self.assertRaises(_API_SERVER_MODULE.ApiError):
                _API_SERVER_MODULE.gateway_order_submit(
                    _API_SERVER_MODULE._GatewayOrderBody(
                        side="BUY",
                        code="005930",
                        qty=1,
                        limit_price=71000,
                        idempotency_key="test-key",
                    )
                )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

    def test_gateway_account_snapshot_does_not_invent_empty_holdings_when_unavailable(self):
        service = self._service()
        state = service.state_store.load()
        state["account_snapshot"].pop("holdings", None)
        state["account_snapshot"].pop("open_orders", None)
        service.state_store.save(state)

        snapshot = WebShellService.get_gateway_account_snapshot(service)

        self.assertFalse(snapshot["holdings_available"])
        self.assertFalse(snapshot["open_orders_available"])
        self.assertIsNone(snapshot["holdings"])
        self.assertIsNone(snapshot["open_orders"])

    def test_external_gateway_account_auth_status_uses_gateway_snapshot_without_login_side_effect(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.get_account_auth_status(service)

        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])
        self.assertEqual(payload["resolved_account_no"], "0000009999")
        self.assertEqual(client.actions, ["status", "account_snapshot"])

    def test_external_gateway_account_auth_status_keeps_connected_when_snapshot_cache_missing(self):
        client = _ConnectedExternalGatewayNoSnapshotClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.get_account_auth_status(service)

        self.assertTrue(payload["connected"])
        self.assertEqual(payload["auth_status"], "connected")
        self.assertEqual(payload["resolved_account_no"], "0000009999")
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertEqual(payload["last_error"], "gateway_snapshot_unavailable")

    def test_external_gateway_account_connect_uses_gateway_login_and_refresh(self):
        client = _LoginCapableExternalGatewayClient(connected=False)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.connect_account_api(service)

        self.assertIn("login:90", client.actions)
        self.assertIn("account_snapshot_refresh", client.actions)
        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertTrue(payload["login_requested"])
        self.assertTrue(payload["login_completed"])
        self.assertTrue(payload["primary_connected"])
        self.assertEqual(payload["auth_status"], "ready")
        self.assertEqual(payload["resolved_account_no"], "0000009999")

    def test_external_gateway_account_connect_status_probe_does_not_login_when_disabled(self):
        client = _LoginCapableExternalGatewayClient(connected=False)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.connect_account_api(service, request_login_if_manual=False)

        self.assertNotIn("login:90", client.actions)
        self.assertIn("account_snapshot", client.actions)
        self.assertFalse(payload["login_requested"])
        self.assertFalse(payload["login_completed"])
        self.assertEqual(payload["auth_status"], "disconnected")

    def test_external_gateway_account_refresh_uses_gateway_snapshot_refresh(self):
        client = _LoginCapableExternalGatewayClient(connected=True)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.refresh_account_overview(service)

        self.assertIn("account_snapshot_refresh", client.actions)
        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])

    def test_external_gateway_prepare_connects_and_marks_prepare_complete(self):
        client = _LoginCapableExternalGatewayClient(connected=False)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.prepare_account_session(service)

        self.assertIn("login:90", client.actions)
        self.assertIn("account_snapshot_refresh", client.actions)
        self.assertTrue(payload["prepare_requested"])
        self.assertTrue(payload["prepare_completed"])
        self.assertEqual(payload["prepare_steps"], ["connect", "refresh"])
        self.assertEqual(payload["next_step"], "External Gateway account session is ready.")

    def test_external_gateway_account_window_does_not_use_legacy_helper(self):
        client = _LoginCapableExternalGatewayClient(connected=True)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)
        service._request_account_bundle_action = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("external Gateway account window must not use legacy helper")
        )

        payload = WebShellService.show_account_window(service)

        self.assertFalse(payload["account_window_opened"])
        self.assertFalse(payload["account_window_required"])
        self.assertIn("External Gateway", payload["next_step"])
        self.assertNotIn("show_account_window", client.actions)

    def test_external_gateway_live_quote_request_preserves_source_per_symbol(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_quotes(service, codes=["A005930"], mode="live", require_live=True)

        self.assertEqual(payload["quotes"][0]["code"], "005930")
        self.assertEqual(payload["quotes"][0]["source"], "live")
        self.assertEqual(payload["quotes"][0]["price"], 71000)
        self.assertEqual(client.actions, ["quotes"])

    def test_external_gateway_order_preview_uses_gateway_hard_blocker_response(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service.order_store = _OrderStore()

        payload = WebShellService.preview_gateway_order(
            service,
            side="BUY",
            code="005930",
            qty=1,
            price_type="limit",
            limit_price=71000,
            idempotency_key="key-1",
            account_no="0000009999",
            gateway_session_id="gateway-session-1",
        )

        self.assertFalse(payload["accepted"])
        self.assertIn("working order already exists", payload["blockers"])
        self.assertTrue(payload["capabilities"]["order_preview_hard_blockers"])
        self.assertEqual(client.actions, ["order_preview"])
        self.assertEqual(client.last_request["account_no"], "0000009999")
        self.assertEqual(client.last_request["gateway_session_id"], "gateway-session-1")

    def test_external_gateway_status_marks_owner_and_api_restart_safety(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"engine_state": "STOPPED", "mode": "paper"})
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_status(service)

        self.assertEqual(payload["gateway_owner"], "external")
        self.assertTrue(payload["api_strategy_restart_safe"])
        self.assertFalse(payload["gateway_restart_safe"])

    def test_real_readiness_blocks_external_gateway_without_live_order_submit(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "engine_state": "STOPPED",
                "mode": "real",
                "last_live_sync_status": "OK",
                "last_live_sync_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
            }
        )
        service.client = client
        service._last_account_overview = None

        readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            account_payload={
                "backend": "real",
                "connected": True,
                "primary_connected": True,
                "server_mode": "real",
                "resolved_account_no": "0000009999",
                "password_configured": True,
                "auth_status": "ready",
                "financial_snapshot_ready": True,
            },
            candidate_snapshot={"scanned_at": _WEB_SHELL_SERVICE_MODULE._now_iso()},
        )

        self.assertFalse(readiness["live_ready"])
        self.assertIn("External Kiwoom Gateway live order submission is not enabled.", readiness["live_blockers"])

    def test_real_start_external_gateway_does_not_fall_back_to_legacy_prepare(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"engine_state": "STOPPED", "mode": "real"})
        service.client = client
        service._last_account_overview = None

        with self.assertRaisesRegex(RuntimeError, "External Kiwoom Gateway live order submission is not enabled"):
            WebShellService.start_autotrade(service, mode="real", confirm_live=True)

    def test_external_gateway_real_state_disables_live_cancel_visibility(self):
        now = _WEB_SHELL_SERVICE_MODULE._now_iso()
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "engine_state": "STOPPED",
                "mode": "real",
                "last_live_sync_status": "OK",
                "last_live_sync_at": now,
            }
        )
        service.client = client
        service.position_service = _EmptyPositionService()
        service.order_store = _PendingOrderStore()
        service.execution_service = _ExecutionService()
        service._last_account_overview = None
        service._start_scan_refresh_lock = threading.Lock()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": now,
            "scanned_at": now,
            "candidate_count": 0,
            "candidates": [],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        payload = WebShellService.get_autotrade_state(service)

        self.assertEqual(payload["working_live_orders_count"], 1)
        self.assertFalse(payload["cancel_live_orders_available"])
        self.assertFalse(payload["controls"]["cancel_live_orders"]["enabled"])
        self.assertIn("Gateway live cancel is not implemented", payload["cancel_live_orders_reason"])

    def test_external_gateway_cancel_api_does_not_use_legacy_execution_service(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real"})
        service.client = client
        service.order_store = _PendingOrderStore()
        service.execution_service = _FailingCancelExecutionService()

        with self.assertRaisesRegex(RuntimeError, "External Gateway live cancel is not implemented"):
            WebShellService.cancel_live_working_orders(service, confirm_live=True)

    def test_external_gateway_disconnected_status_does_not_borrow_cached_account_readiness(self):
        client = _DisconnectedExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "engine_state": "STOPPED",
                "mode": "real",
                "account_snapshot": {
                    "resolved_account_no": "0000009999",
                    "password_configured": True,
                    "financial_snapshot_ready": True,
                },
            }
        )
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_status(service)

        self.assertFalse(payload["connected"])
        self.assertFalse(payload["account_resolved"])
        self.assertIsNone(payload["resolved_account_no"])
        self.assertFalse(payload["password_configured"])
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertFalse(payload["capabilities"]["account_snapshot"])


if __name__ == "__main__":
    unittest.main()
