import asyncio
import unittest
import threading
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from domains.execution.kiwoom_rest_execution_factory import KiwoomRestLiveGeneralClient


_MODULE_PATH = Path(__file__).resolve().parents[1] / "platform" / "api" / "web_shell_service.py"
_SPEC = spec_from_file_location("rest_web_shell_account_contract", _MODULE_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_MODULE_PATH}")
_MODULE = module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
WebShellService = _MODULE.WebShellService
_effective_cycle_buy_cap = _MODULE._effective_cycle_buy_cap


class _StateStore:
    def __init__(self, state: dict | None = None) -> None:
        self.state = dict(state or {})

    def load(self) -> dict:
        return dict(self.state)

    def save(self, state: dict) -> None:
        self.state = dict(state)


class _ExecutionService:
    def __init__(self, state_store: _StateStore) -> None:
        self.state_store = state_store

    def set_engine_state(self, state: str) -> None:
        payload = self.state_store.load()
        payload["engine_state"] = str(state or "").upper()
        self.state_store.save(payload)

    def stop(self) -> None:
        self.set_engine_state("STOPPED")


class _RestClient:
    kiwoom_rest_execution_adapter = True
    interactive_login_required = False
    account_password_required = False
    strict_account_query_errors = True

    def __init__(self, *, connected: bool = True, reconciliation_required: bool = False) -> None:
        self.connected = connected
        self.reconciliation_required = reconciliation_required
        self.ensure_login_calls = 0

    def ensure_login(self) -> None:
        self.ensure_login_calls += 1
        self.connected = True

    def is_connected(self) -> bool:
        return self.connected

    def get_account_numbers(self) -> list[str]:
        return ["1234567890"] if self.connected else []

    def backend_status(self) -> dict:
        return {
            "provider": "kiwoom_rest",
            "backend": "kiwoom_rest_execution",
            "connected": self.connected,
            "server_mode": "real",
            "accounts": ["1234567890"],
            "resolved_account_no": "1234567890",
            "financial_snapshot_ready": True,
            "reconciliation_required": self.reconciliation_required,
            "live_orders_enabled": True,
            "max_buy_qty": 1,
            "max_buy_notional": 100_000,
            "capabilities": {
                "account_snapshot": True,
                "interactive_login": False,
                "account_password_required": False,
                "buy_submit": True,
                "sell_submit": True,
                "order_cancel": True,
            },
        }


class RestWebShellAccountContractTests(unittest.TestCase):
    def _service(self, client: _RestClient | None = None):
        service = object.__new__(WebShellService)
        service.client = client or _RestClient()
        service.state_store = _StateStore(
            {
                "mode": "real",
                "last_live_sync_status": "OK",
                "last_live_sync_at": datetime.now(timezone(timedelta(hours=9))).isoformat(),
            }
        )
        service._last_account_overview = None
        service._last_account_error = None
        service._runtime_account_hint = None
        service._runtime_account_password = None
        service._runtime_credentials_updated_at = None
        return service

    def test_complete_account_bundle_recovers_readiness_after_transient_failure(self) -> None:
        class BatchClient(_RestClient):
            _record_readiness = KiwoomRestLiveGeneralClient._record_readiness
            _begin_readiness_cycle = KiwoomRestLiveGeneralClient._begin_readiness_cycle
            _record_read_failure = KiwoomRestLiveGeneralClient._record_read_failure

            def __init__(self, fail_holdings=False):
                super().__init__()
                self._general_lock = threading.Lock()
                self._readiness_parts = set()
                self._financial_snapshot_ready = False
                self._last_preflight_error = 'The read operation timed out'
                self.account_reads = 0
                self.fail_holdings = fail_holdings

            def get_account_numbers(self):
                self.account_reads += 1
                self._begin_readiness_cycle()
                self._record_readiness('accounts')
                return super().get_account_numbers()

            def get_account_overview(self, **_kwargs):
                self._record_readiness('overview')
                return {'deposit': 2_000_000, 'orderable_cash': 2_000_000}

            def get_account_holdings(self, **_kwargs):
                if self.fail_holdings:
                    error = RuntimeError('holdings failed')
                    self._record_read_failure(error)
                    raise error
                self._record_readiness('holdings')
                return []

            def get_open_orders(self, **_kwargs):
                self._record_readiness('open_orders')
                return []

            def get_recent_order_history(self, **_kwargs):
                self._record_readiness('history')
                return []

        for fail_holdings in (False, True):
            with self.subTest(fail_holdings=fail_holdings):
                client = BatchClient(fail_holdings)
                service = self._service(client)
                result = service._load_live_account_bundle_from_primary_session(
                    account_hint='1234567890', password='', credential_source='runtime',
                    include_snapshot=True, include_holdings=True, include_open_orders=True,
                    include_order_history=True, order_date='20260908',
                )
                self.assertEqual(client.account_reads, 1)
                self.assertEqual(client._financial_snapshot_ready, not fail_holdings)
                self.assertEqual(bool(result['errors']), fail_holdings)
                self.assertEqual(client._last_preflight_error, 'holdings failed' if fail_holdings else '')

    def test_rest_provider_never_requires_password_window(self) -> None:
        service = self._service()

        self.assertFalse(service._interactive_login_required())
        self.assertFalse(service._account_password_required())
        self.assertFalse(
            service._needs_account_window(
                {
                    "connected": True,
                    "server_mode": "real",
                    "auth_status": "needs_password",
                    "password_configured": False,
                }
            )
        )

    def test_rest_auth_is_not_ready_while_order_journal_needs_reconciliation(self) -> None:
        service = self._service(_RestClient(reconciliation_required=True))
        service._load_account_credentials = lambda: ("1234567890", "", "runtime")
        service._cached_account_payload = lambda: {
            "resolved_account_no": "1234567890",
            "deposit": 20_000_000,
            "orderable_cash": 19_000_000,
            "withdrawable_cash": 19_000_000,
            "d2_estimated_cash": 19_000_000,
            "total_eval_amount": 1_000_000,
            "total_buy_amount": 1_000_000,
            "total_pnl_amount": 0,
        }

        payload = service._external_gateway_account_auth_payload(refresh=False)

        self.assertEqual(payload["auth_status"], "error")
        self.assertTrue(payload["reconciliation_required"])
        self.assertIn("reconciliation", str(payload["last_error"]).lower())

    def test_rest_overview_is_not_ready_while_order_journal_needs_reconciliation(self) -> None:
        service = self._service(_RestClient(reconciliation_required=True))
        service._load_account_credentials = lambda: ("1234567890", "", "runtime")
        service._snapshot_to_dict = lambda _snapshot: {
            "account_no": "1234567890",
            "deposit": 20_000_000,
            "orderable_cash": 19_000_000,
            "withdrawable_cash": 19_000_000,
            "d2_estimated_cash": 19_000_000,
            "total_eval_amount": 1_000_000,
            "total_buy_amount": 1_000_000,
            "total_pnl_amount": 0,
        }
        service._build_account_pipeline = lambda *_args, **_kwargs: {"ready": False}
        service._next_step_from_account_pipeline = lambda _pipeline: None
        service._invalidate_account_auth_cache = lambda: None

        payload = service._build_account_overview_payload(snapshot=object(), persist=False)

        self.assertEqual(payload["auth_status"], "error")
        self.assertTrue(payload["reconciliation_required"])
        self.assertIn("reconciliation", str(payload["last_error"]).lower())

    def test_rest_login_uses_oauth_without_helper_probe(self) -> None:
        client = _RestClient(connected=False)
        service = self._service(client)
        service._get_account_bundle_status = lambda: (_ for _ in ()).throw(
            AssertionError("legacy helper must not be used")
        )

        result = service._ensure_primary_client_login(timeout_sec=1)

        self.assertTrue(result["connected"])
        self.assertEqual(client.ensure_login_calls, 1)

    def test_rest_prepare_reads_all_account_surfaces_without_gui_helper(self) -> None:
        client = _RestClient(connected=False)
        service = self._service(client)
        service._load_account_credentials = lambda: ("1234567890", "", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._request_account_bundle_action = lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("legacy GUI helper must not be used")
        )
        service._load_live_account_bundle = lambda **_kwargs: {"ok": True}
        service._build_payload_from_bundle = lambda *_args, **_kwargs: {
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "resolved_account_no": "1234567890",
            "holdings": [],
            "open_orders": [],
            "order_history": [],
            "sync_errors": {},
        }
        service._build_account_overview_payload = lambda **_kwargs: {
            "connected": client.connected,
            "server_mode": "real" if client.connected else "unknown",
        }
        live_sync_calls: list[bool] = []
        service._maybe_sync_positions_from_live_account = (
            lambda force=False: live_sync_calls.append(force)
            or {"ok": True, "positions": 0, "open_orders": 0}
        )

        payload = service.prepare_account_session()

        self.assertTrue(payload["prepare_completed"])
        self.assertTrue(payload["account_queries_complete"])
        self.assertFalse(payload["interactive_login_required"])
        self.assertFalse(payload["account_window_required"])
        self.assertEqual(client.ensure_login_calls, 1)
        self.assertEqual(live_sync_calls, [True])
        self.assertTrue(payload["live_sync_result"]["ok"])

    def test_rest_prepare_returns_fail_closed_payload_when_8005_repeats_during_error_build(self) -> None:
        service = self._service(_RestClient(connected=False))
        service._load_account_credentials = lambda: ("1234567890", "", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._load_live_account_bundle = lambda **_kwargs: (_ for _ in ()).throw(
            RuntimeError("Kiwoom REST execution error (3): 8005 Token is invalid")
        )

        def build_overview(**kwargs):
            if kwargs.get("allow_live_probe", True):
                raise RuntimeError("Kiwoom REST execution error (3): 8005 Token is invalid")
            return {
                "connected": True,
                "primary_connected": True,
                "server_mode": "real",
                "auth_status": "ready",
                "financial_snapshot_ready": True,
            }

        service._build_account_overview_payload = build_overview
        service._build_account_pipeline = lambda *_args, **_kwargs: {"ready": False}

        payload = service.prepare_account_session()

        self.assertFalse(payload["prepare_completed"])
        self.assertFalse(payload["connected"])
        self.assertFalse(payload["primary_connected"])
        self.assertEqual(payload["auth_status"], "error")
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertEqual(payload["failure"]["code"], 8005)
        self.assertTrue(payload["failure"]["retryable"])

    def test_rest_backend_name_does_not_block_real_readiness(self) -> None:
        service = self._service()
        service._buy_window_status = lambda: (True, None)
        now = datetime.now(timezone(timedelta(hours=9))).isoformat()
        overview = {
            "backend": "kiwoom_rest_execution",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "1234567890",
            "password_configured": False,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        readiness = service._build_autotrade_readiness(
            target_mode="real",
            account_payload=overview,
            order_side="buy",
            candidate_snapshot={"scanned_at": now},
            buy_window_open=True,
        )

        self.assertTrue(readiness["live_ready"], readiness["live_blockers"])

    def test_unknown_backend_name_blocks_real_readiness(self) -> None:
        service = self._service()
        service._buy_window_status = lambda: (True, None)
        now = datetime.now(timezone(timedelta(hours=9))).isoformat()
        overview = {
            "backend": "mock",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "1234567890",
            "password_configured": False,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        readiness = service._build_autotrade_readiness(
            target_mode="real",
            account_payload=overview,
            order_side="buy",
            candidate_snapshot={"scanned_at": now},
            buy_window_open=True,
        )

        self.assertFalse(readiness["live_ready"])
        self.assertIn("Kiwoom real backend is unavailable in this runtime.", readiness["live_blockers"])

    def test_rest_startup_disarms_persisted_active_engine_before_runtime_loop(self) -> None:
        service = self._service()
        service.state_store.state["engine_state"] = "RUNNING"
        service.execution_service = _ExecutionService(service.state_store)
        service._runtime_task = None
        service._stop_account_bundle_service = lambda: None
        service.run_autotrade_cycle = lambda: (_ for _ in ()).throw(
            AssertionError("REST runtime must not resume a persisted active engine before explicit start")
        )

        async def scenario() -> None:
            service.attach_runtime_loop()
            await asyncio.sleep(0)
            await service.shutdown_runtime_loop()

        asyncio.run(scenario())

        self.assertEqual(service.state_store.load().get("engine_state"), "STOPPED")
        self.assertEqual(service.state_store.load().get("last_cycle_status"), "STOPPED")

    def test_gateway_compat_status_exposes_rest_provider_and_side_caps(self) -> None:
        service = self._service()
        service._cached_account_payload = lambda: {
            "resolved_account_no": "1234567890",
            "financial_snapshot_ready": True,
        }

        status = service.get_gateway_status()

        self.assertEqual(status["source"], "kiwoom_rest")
        self.assertEqual(status["provider"], "kiwoom_rest")
        self.assertEqual(status["max_buy_qty"], 1)
        self.assertEqual(status["max_buy_notional"], 100_000)
        self.assertTrue(status["capabilities"]["buy_submit"])
        self.assertTrue(status["capabilities"]["sell_submit"])
        self.assertTrue(status["capabilities"]["order_cancel"])

    def test_gateway_status_uses_matching_cached_financial_snapshot(self) -> None:
        service = self._service()
        original_backend_status = service.client.backend_status

        def backend_status_without_snapshot() -> dict:
            payload = original_backend_status()
            payload["financial_snapshot_ready"] = False
            payload["capabilities"] = dict(payload["capabilities"])
            payload["capabilities"]["account_snapshot"] = False
            return payload

        service.client.backend_status = backend_status_without_snapshot
        service._cached_account_payload = lambda: {
            "resolved_account_no": "1234567890",
            "deposit": 1,
            "orderable_cash": 1,
            "withdrawable_cash": 1,
            "d2_estimated_cash": 1,
            "total_eval_amount": 1,
            "total_buy_amount": 1,
            "total_pnl_amount": 0,
        }

        status = service.get_gateway_status()

        self.assertTrue(status["financial_snapshot_ready"])
        self.assertTrue(status["capabilities"]["account_snapshot"])

    def test_gateway_status_rejects_cached_snapshot_for_different_account(self) -> None:
        service = self._service()
        original_backend_status = service.client.backend_status

        def backend_status_without_snapshot() -> dict:
            payload = original_backend_status()
            payload["financial_snapshot_ready"] = False
            return payload

        service.client.backend_status = backend_status_without_snapshot
        service._cached_account_payload = lambda: {
            "resolved_account_no": "9999999999",
            "deposit": 1,
            "orderable_cash": 1,
            "withdrawable_cash": 1,
            "d2_estimated_cash": 1,
            "total_eval_amount": 1,
            "total_buy_amount": 1,
            "total_pnl_amount": 0,
        }

        status = service.get_gateway_status()

        self.assertFalse(status["financial_snapshot_ready"])

    def test_rest_execution_limits_override_large_legacy_minimum(self) -> None:
        service = self._service()
        service.state_store.state.update(
            {
                "capital_deployment_profile": "seed_15m_fast",
                "minimum_order_notional_krw": 300_000,
            }
        )

        limits = service._effective_execution_limits(service.state_store.load())

        self.assertEqual(limits["source"], "kiwoom_rest")
        self.assertEqual(limits["capital_deployment_profile"], "current_safe")
        self.assertEqual(limits["minimum_order_notional_krw"], 0.0)
        self.assertEqual(limits["max_buy_qty"], 1)
        self.assertEqual(limits["max_buy_notional"], 100_000)
        self.assertEqual(limits["max_new_buys_per_cycle"], 1)

    def test_rest_general_execution_preserves_fast_seed_profile(self) -> None:
        service = self._service()
        original_backend_status = service.client.backend_status

        def general_backend_status() -> dict:
            payload = original_backend_status()
            payload["execution_mode"] = "general"
            payload["max_buy_qty"] = 10
            payload["max_buy_notional"] = 1_000_000
            payload["max_new_buys_per_cycle"] = 4
            return payload

        service.client.backend_status = general_backend_status
        service.state_store.state.update(
            {
                "capital_deployment_profile": "seed_15m_fast",
                "minimum_order_notional_krw": 300_000,
            }
        )

        limits = service._effective_execution_limits(service.state_store.load())

        self.assertEqual(limits["source"], "kiwoom_rest")
        self.assertEqual(limits["execution_mode"], "general")
        self.assertEqual(limits["capital_deployment_profile"], "seed_15m_fast")
        self.assertEqual(limits["minimum_order_notional_krw"], 0.0)
        self.assertEqual(limits["max_buy_qty"], 10)
        self.assertEqual(limits["max_buy_notional"], 1_000_000)
        self.assertEqual(limits["max_new_buys_per_cycle"], 4)

    def test_fast_cycle_cap_ignores_runtime_soft_one_but_keeps_gateway_caps(self) -> None:
        self.assertEqual(
            _effective_cycle_buy_cap(
                configured_cycle_cap=1,
                market_regime_cycle_cap=3,
                gateway_cycle_cap=4,
                capital_deployment_profile="seed_15m_fast",
                capital_profile_name="seed_30m",
                preclose_snapshot_active=False,
            ),
            3,
        )
        self.assertEqual(
            _effective_cycle_buy_cap(
                configured_cycle_cap=1,
                market_regime_cycle_cap=3,
                gateway_cycle_cap=2,
                capital_deployment_profile="seed_15m_fast",
                capital_profile_name="seed_30m",
                preclose_snapshot_active=False,
            ),
            2,
        )
        self.assertEqual(
            _effective_cycle_buy_cap(
                configured_cycle_cap=1,
                market_regime_cycle_cap=3,
                gateway_cycle_cap=4,
                capital_deployment_profile="current_safe",
                capital_profile_name="seed_30m",
                preclose_snapshot_active=False,
            ),
            1,
        )
        self.assertEqual(
            _effective_cycle_buy_cap(
                configured_cycle_cap=1,
                market_regime_cycle_cap=3,
                gateway_cycle_cap=4,
                capital_deployment_profile="seed_15m_fast",
                capital_profile_name="seed_30m",
                preclose_snapshot_active=True,
            ),
            2,
        )
        self.assertEqual(
            _effective_cycle_buy_cap(
                configured_cycle_cap=1,
                market_regime_cycle_cap=0,
                gateway_cycle_cap=4,
                capital_deployment_profile="seed_15m_fast",
                capital_profile_name="seed_30m",
                preclose_snapshot_active=False,
            ),
            0,
        )


if __name__ == "__main__":
    unittest.main()
