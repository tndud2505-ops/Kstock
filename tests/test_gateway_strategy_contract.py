import sys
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


class _FakeService:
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
        _API_SERVER_MODULE._get_web_shell_service = lambda: _FakeService()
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
                    )
                )["data"]["accepted"]
            )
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


if __name__ == "__main__":
    unittest.main()
