import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.recommendation.recommendation_service_application import RecommendationService
from domains.risk.risk_service_application import RiskService
from shared.models.scan import MainRowData

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_context_contract", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService
_autotrade_candidate_to_dict = _WEB_SHELL_SERVICE_MODULE._autotrade_candidate_to_dict
_operator_runtime_warning = _WEB_SHELL_SERVICE_MODULE._operator_runtime_warning
_summarize_autotrade_candidate_blockers = _WEB_SHELL_SERVICE_MODULE._summarize_autotrade_candidate_blockers
_capital_deployment_trace = _WEB_SHELL_SERVICE_MODULE._capital_deployment_trace


class _DummyWatchlistStore:
    def get_watchlist(self, user_id: str) -> list[object]:
        return []


class _MemoryStateStore:
    def __init__(self, payload: dict):
        self.payload = dict(payload)

    def load(self) -> dict:
        return dict(self.payload)

    def save(self, data: dict) -> None:
        self.payload = dict(data)


class _DummyPositionService:
    def list_positions(self) -> list[dict]:
        return []

    def get_position(self, _code: str) -> dict | None:
        return None


class _DummyOrderStore:
    def __init__(self, *, recent_orders: list[dict] | None = None, pending_orders: list[dict] | None = None) -> None:
        self._recent_orders = list(recent_orders or [])
        self._pending_orders = list(pending_orders or [])

    def list_pending(self, _limit: int) -> list[dict]:
        return list(self._pending_orders)

    def list_recent(self, _limit: int) -> list[dict]:
        return list(self._recent_orders)

    def realized_pnl_today(self) -> float:
        return 0.0


class _DummyExecutionConfig:
    max_new_buys_per_cycle = 2
    max_buys_per_symbol_per_day = 1


class _DummyExecutionService:
    config = _DummyExecutionConfig()

    def _buy_count_today_total(self) -> int:
        return 0

    def _buy_count_today(self, *, code: str) -> int:
        return 0

    def _consecutive_stop_loss_count(self) -> int:
        return 0

    def _has_pending_order(self, *, code: str, action: str) -> bool:
        return False

    def _is_preclose_window(self, now) -> bool:
        return False


class _ConnectedClient:
    def is_connected(self) -> bool:
        return True


class _BlockingRiskService:
    def build_buy_preflight(self, **_kwargs) -> dict:
        return {"ok": False, "blockers": ["New buys stop at 15:20 KST."]}


class AutoTradeContextContractTests(unittest.TestCase):
    def test_fast_overlay_trace_marks_seed_30m_applied(self) -> None:
        trace = _capital_deployment_trace(
            capital_profile=SimpleNamespace(
                name="seed_30m",
                capital_base=20_648_910.0,
            ),
            capital_deployment_profile="seed_15m_fast",
            actionable_count=3,
            actionable_top_score=65.0,
            market_regime=SimpleNamespace(
                name="neutral",
                target_investment_ratio=0.5,
                target_position_count=9,
                max_new_buys_per_cycle=2,
                allow_new_buys=True,
                reason="test",
            ),
            cycle_buy_cap=2,
            current_investment_ratio=0.1,
        )

        self.assertTrue(trace["fast_overlay_requested"])
        self.assertTrue(trace["fast_overlay_applied"])
        self.assertIsNone(trace["fast_overlay_blocked_reason"])

    def test_web_shell_candidate_snapshot_preserves_context_scores(self) -> None:
        row = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="UP_CHANNEL",
            pattern_score=67.0,
            bullish_score=70.0,
            bearish_score=22.0,
            breakdown_score=8.0,
            rs_score=72.0,
            ma20=100.0,
            gap20=1.0,
            atr=2.0,
            pullback20=5.0,
            rebound20=5.5,
            vol_ratio=1.2,
            box_upper=103.0,
            box_lower=96.0,
            breakout_proximity_pct=1.8,
            context_weakening_score=72.0,
            group_leader_weakness_score=86.0,
            group_breadth_weakness_score=64.0,
            market_risk_off_score=51.0,
        )
        rec = RecommendationService(watchlist_store=_DummyWatchlistStore()).build_recommendations([row])[0]

        payload = _autotrade_candidate_to_dict(rec)

        self.assertEqual(payload["context_weakening_score"], 72.0)
        self.assertEqual(payload["group_leader_weakness_score"], 86.0)
        self.assertEqual(payload["group_breadth_weakness_score"], 64.0)
        self.assertEqual(payload["market_risk_off_score"], 51.0)
        self.assertLess(payload["preclose_entry_score"], payload["total_score"])

    def test_context_weakening_wait_is_not_promoted_to_runtime_now(self) -> None:
        service = object.__new__(WebShellService)
        payload = {
            "execution_status": "wait",
            "trade_setup": "pullback",
            "effective_current_price": 100.0,
            "entry_min": 99.0,
            "entry_max": 101.0,
            "context_weakening_score": 72.0,
            "market_risk_off_score": 51.0,
        }

        runtime_status = WebShellService._runtime_execution_status(service, payload)
        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                **payload,
                "runtime_execution_status": runtime_status,
                "preflight_ready": True,
                "block_reason": None,
                "preflight_blockers": [],
            },
        )

        self.assertEqual(runtime_status, "wait")
        self.assertEqual(watch_level, "WATCH_EXIT")
        self.assertIn("weakness", watch_reason.lower())

    def test_mid_context_weakening_can_promote_runtime_now(self) -> None:
        service = object.__new__(WebShellService)
        payload = {
            "execution_status": "wait",
            "trade_setup": "breakout",
            "effective_current_price": 100.0,
            "entry_min": 99.0,
            "entry_max": 101.0,
            "context_weakening_score": 55.0,
            "market_risk_off_score": 51.0,
        }

        runtime_status = WebShellService._runtime_execution_status(service, payload)
        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                **payload,
                "runtime_execution_status": runtime_status,
                "preflight_ready": True,
                "block_reason": None,
                "preflight_blockers": [],
            },
        )

        self.assertEqual(runtime_status, "now")
        self.assertEqual(watch_level, "FAST")
        self.assertIn("Entry conditions", watch_reason)

    def test_disabled_context_brake_does_not_force_runtime_wait(self) -> None:
        service = object.__new__(WebShellService)
        payload = {
            "execution_status": "wait",
            "trade_setup": "pullback",
            "effective_current_price": 100.0,
            "entry_min": 99.0,
            "entry_max": 101.0,
            "context_weakening_score": 72.0,
            "context_brake_enabled": False,
        }

        runtime_status = WebShellService._runtime_execution_status(service, payload)
        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                **payload,
                "runtime_execution_status": runtime_status,
                "preflight_ready": True,
                "block_reason": None,
                "preflight_blockers": [],
            },
        )

        self.assertEqual(runtime_status, "now")
        self.assertEqual(watch_level, "FAST")
        self.assertIn("Entry conditions", watch_reason)

    def test_watch_reason_does_not_use_preopen_message_during_live_buy_window(self) -> None:
        service = object.__new__(WebShellService)

        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                "runtime_execution_status": "wait",
                "preflight_ready": True,
                "buy_window_open": True,
                "block_reason": None,
                "preflight_blockers": [],
            },
        )

        self.assertEqual(watch_level, "MEDIUM")
        self.assertNotIn("live entry window yet", watch_reason.lower())

    def test_watch_reason_prioritizes_blockers_over_stale_preflight_ready_flag(self) -> None:
        service = object.__new__(WebShellService)

        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                "runtime_execution_status": "now",
                "preflight_ready": True,
                "effective_current_price": 100.0,
                "block_reason": None,
                "preflight_blockers": ["Live quote is required for real trading."],
            },
        )

        self.assertEqual(watch_level, "SLOW")
        self.assertEqual(watch_reason, "Live quote is required for real trading.")

    def test_context_brake_disable_requires_confirmation_and_stopped_engine(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED", "mode": "real"})
        service.get_autotrade_state = lambda: service.state_store.load()

        with self.assertRaises(PermissionError):
            WebShellService.set_context_brake_enabled(service, enabled=False)

        result = WebShellService.set_context_brake_enabled(
            service,
            enabled=False,
            confirm_disable=True,
            source="test",
        )
        self.assertFalse(result["context_brake_enabled"])
        self.assertEqual(result["context_brake_updated_by"], "test")

        service.state_store = _MemoryStateStore({"engine_state": "RUNNING", "mode": "real"})
        with self.assertRaises(RuntimeError):
            WebShellService.set_context_brake_enabled(
                service,
                enabled=False,
                confirm_disable=True,
                source="test",
            )

    def test_cached_candidate_snapshot_without_context_scores_is_rebuilt(self) -> None:
        scanned_at = "2026-05-19T09:00:00+09:00"
        cached = {
            "built_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
            "scanned_at": scanned_at,
            "candidate_count": 1,
            "candidates": [{"code": "042700", "name": "Hanmi Semiconductor"}],
        }
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore({"candidate_snapshot": cached})
        service.risk_service = RiskService()

        original_get_snapshot_meta = _WEB_SHELL_SERVICE_MODULE.get_snapshot_meta
        original_get_top_recommendations = _WEB_SHELL_SERVICE_MODULE.get_top_recommendations
        try:
            _WEB_SHELL_SERVICE_MODULE.get_snapshot_meta = lambda path=_WEB_SHELL_SERVICE_MODULE.DEFAULT_SNAPSHOT_PATH: {"scanned_at": scanned_at}
            _WEB_SHELL_SERVICE_MODULE.get_top_recommendations = (
                lambda n, signal_filter, path=_WEB_SHELL_SERVICE_MODULE.DEFAULT_SNAPSHOT_PATH: []
            )

            rebuilt = WebShellService._load_candidate_snapshot(service, limit=10, force=False)
        finally:
            _WEB_SHELL_SERVICE_MODULE.get_snapshot_meta = original_get_snapshot_meta
            _WEB_SHELL_SERVICE_MODULE.get_top_recommendations = original_get_top_recommendations

        self.assertEqual(rebuilt["candidate_count"], 0)
        self.assertEqual(rebuilt["candidates"], [])

    def test_autotrade_state_uses_refreshed_candidate_snapshot_when_state_cache_is_stale(self) -> None:
        stale_scan = "2026-05-19T09:00:00+09:00"
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "candidate_snapshot": {
                    "built_at": "2026-05-19T09:01:00+09:00",
                    "scanned_at": stale_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
                "last_live_sync_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
            "scanned_at": fresh_scan,
            "candidate_count": 3,
            "candidates": [{"code": "037760"}, {"code": "015360"}, {"code": "020000"}],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = WebShellService.get_autotrade_state(service)

        self.assertEqual(state["snapshot_scanned_at"], fresh_scan)
        self.assertTrue(state["real_scan_fresh"])
        self.assertEqual(state["candidate_count"], 3)
        self.assertEqual(state["real_readiness"]["live_blockers"], [])

    def test_autotrade_state_exposes_real_only_operator_mode_contract(self) -> None:
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "candidate_snapshot": {
                    "built_at": fresh_scan,
                    "scanned_at": fresh_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
                "last_live_sync_at": fresh_scan,
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda _self: False})()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": fresh_scan,
            "scanned_at": fresh_scan,
            "candidate_count": 1,
            "candidates": [{"code": "042700"}],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = WebShellService.get_autotrade_state(service)

        self.assertEqual(state["mode"], "real")
        self.assertEqual(state["available_modes"], ["real"])
        self.assertEqual(state["mode_options"], ["real"])
        self.assertFalse(state["paper_mode_available"])
        self.assertIsNone(state["paper_mode_reason"])
        self.assertNotIn("paper", state["controls"]["modes"])

    def test_autotrade_state_keeps_start_available_when_live_sync_can_be_refreshed(self) -> None:
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "candidate_snapshot": {
                    "built_at": fresh_scan,
                    "scanned_at": fresh_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda _self: False})()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": fresh_scan,
            "scanned_at": fresh_scan,
            "candidate_count": 1,
            "candidates": [{"code": "042700"}],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = WebShellService.get_autotrade_state(service)

        self.assertFalse(state["readiness"]["live_ready"])
        self.assertEqual(
            state["readiness"]["live_blockers"],
            ["A successful live account sync is required before real trading."],
        )
        self.assertTrue(state["start_available"])
        self.assertEqual(state["start_reason"], "Start will refresh stale scan/live sync before trading.")
        self.assertTrue(state["controls"]["start"]["enabled"])

    def test_autotrade_state_exposes_deployment_defaults_and_runtime_warning(self) -> None:
        stale_scan = "2026-05-19T09:01:00+09:00"
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "candidate_snapshot": {
                    "built_at": stale_scan,
                    "scanned_at": stale_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda _self: False})()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": stale_scan,
            "scanned_at": stale_scan,
            "candidate_count": 1,
            "candidates": [{"code": "042700"}],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = WebShellService.get_autotrade_state(service)

        self.assertEqual(state["capital_deployment_profile"], "seed_15m_fast")
        self.assertEqual(state["minimum_order_notional_krw"], 300_000.0)
        self.assertEqual(state["capital_deployment"]["rollback_profile"], "current_safe")
        self.assertEqual(
            state["regime_deployment_policy_preview"]["policy_id"],
            "weekly-validated-daily-selected-parameters-v3",
        )
        self.assertFalse(state["regime_deployment_policy_preview"]["shadow_only"])
        self.assertFalse(state["regime_deployment_policy_preview"]["live_applied"])
        self.assertNotIn(
            "separate approval",
            state["regime_deployment_policy_preview"]["reason"],
        )
        self.assertEqual(
            state["regime_deployment_policy_preview"]["parameters"]["exposure_ceiling_ratio"],
            0.20,
        )
        self.assertEqual(
            state["premarket_parameter_policy"]["active_regime_parameters"][
                "target_exposure_krw"
            ],
            3_000_000.0,
        )
        self.assertEqual(
            state["premarket_parameter_policy"]["regimes"]["good"][
                "exposure_floor_krw"
            ],
            14_000_000.0,
        )
        self.assertEqual(
            state["premarket_parameter_policy_status"],
            "fallback_preview",
        )
        self.assertEqual(
            state["operator_runtime_warning"]["codes"],
            ["engine_stopped", "scan_stale", "live_sync_stale"],
        )

    def test_autotrade_state_recomputes_pending_order_counts_from_order_store(self) -> None:
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "RUNNING",
                "pending_orders_count": 1,
                "candidate_snapshot": {
                    "built_at": fresh_scan,
                    "scanned_at": fresh_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
                "last_live_sync_at": fresh_scan,
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda _self: False})()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": fresh_scan,
            "scanned_at": fresh_scan,
            "candidate_count": 1,
            "candidates": [{"code": "042700"}],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = WebShellService.get_autotrade_state(service)

        self.assertEqual(state["pending_orders_count"], 0)
        self.assertEqual(state["working_live_orders_count"], 0)

    def test_set_autotrade_mode_rejects_paper_mode_contract(self) -> None:
        service = object.__new__(WebShellService)

        with self.assertRaisesRegex(ValueError, "Paper autotrade mode is disabled"):
            WebShellService.set_autotrade_mode(service, mode="paper")

    def test_autotrade_summary_exposes_premarket_count_contract(self) -> None:
        service = object.__new__(WebShellService)
        service.get_autotrade_state = lambda: {
            "mode": "paper",
            "candidate_count": 100,
            "pending_orders_count": 2,
        }
        service.list_autotrade_candidates = lambda limit, allow_live_prices: [
            {"code": "111111", "runtime_execution_status": "now", "preflight_ready": True},
            {"code": "222222", "runtime_execution_status": "wait", "preflight_ready": False},
        ]
        service.list_positions = lambda refresh_live=False: [{"code": "111111"}, {"code": "333333"}]
        service.list_orders = lambda limit=10: [{"code": "111111"}, {"code": "222222"}, {"code": "333333"}]

        summary = WebShellService.get_autotrade_summary(service, limit=10)

        self.assertEqual(summary["total_candidates"], 100)
        self.assertEqual(summary["actionable_count"], 1)
        self.assertEqual(summary["position_count"], 2)
        self.assertEqual(summary["pending_orders_count"], 2)

    def test_autotrade_summary_exposes_preclose_ready_counts(self) -> None:
        service = object.__new__(WebShellService)
        service.get_autotrade_state = lambda: {
            "mode": "real",
            "candidate_count": 4,
            "pending_orders_count": 0,
        }
        service.list_autotrade_candidates = lambda limit, allow_live_prices: [
            {
                "code": "111111",
                "runtime_execution_status": "now",
                "preflight_ready": True,
                "trade_setup": "pullback",
                "preclose_entry_ready": True,
            },
            {
                "code": "222222",
                "runtime_execution_status": "wait",
                "preflight_ready": True,
                "trade_setup": "pullback",
                "preclose_entry_ready": True,
            },
            {
                "code": "333333",
                "runtime_execution_status": "now",
                "preflight_ready": True,
                "trade_setup": "breakout",
                "preclose_entry_ready": False,
            },
            {
                "code": "444444",
                "runtime_execution_status": "wait",
                "preflight_ready": False,
                "trade_setup": "pullback",
                "preclose_entry_ready": False,
            },
        ]
        service.list_positions = lambda refresh_live=False: []
        service.list_orders = lambda limit=10: []

        summary = WebShellService.get_autotrade_summary(service, limit=10)

        self.assertEqual(summary["preclose_ready_count"], 2)
        self.assertEqual(summary["preclose_ready_pullback_count"], 2)
        self.assertEqual(summary["preclose_ready_actionable_count"], 1)

    def test_list_candidates_ignores_preview_blocked_orders_for_buy_limit_preflight(self) -> None:
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore({"mode": "real"})
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore(
            recent_orders=[
                {
                    "ts": fresh_scan,
                    "code": "111111",
                    "action": "BUY",
                    "status": "PREVIEW_BLOCKED",
                    "metadata": {"accepted": False, "submitted": False},
                }
            ]
        )
        service.execution_service = _DummyExecutionService()
        service.risk_service = RiskService()
        service.client = _ConnectedClient()
        service._context_live_price_history = {}
        service._last_account_overview = None
        service._load_candidate_snapshot = lambda **kwargs: {
            "built_at": fresh_scan,
            "scanned_at": fresh_scan,
            "candidates": [
                {
                    "code": "111111",
                    "name": "Preview Blocked Retry",
                    "group_key": "semiconductor",
                    "trade_setup": "pullback",
                    "execution_status": "wait",
                    "entry_min": 99.0,
                    "entry_max": 101.0,
                    "current_price": 100.0,
                    "stop_loss": 95.0,
                    "target_1": 110.0,
                    "risk_reward_1": 1.8,
                    "suggested_position_pct": 10.0,
                    "total_score": 72.0,
                    "rs_score": 70.0,
                    "quality_score": 68.0,
                }
            ],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "orderable_cash": 2_000_000.0,
            "total_eval_amount": 2_000_000.0,
        }
        service._available_cash_from_account = lambda _payload: 2_000_000.0
        service._account_equity = lambda _payload, cash_balance=0.0: max(2_000_000.0, float(cash_balance or 0.0))
        service._buy_window_status = lambda: (True, None)
        service._build_context_live_watch_set = lambda **kwargs: {
            "codes": ["111111"],
            "categories": {"111111": "candidate"},
        }
        service._collect_current_prices = lambda **kwargs: ({"111111": 100.0}, {"111111": "live"}, [])
        service._record_context_live_prices = lambda **kwargs: None
        service._context_feed_status = lambda **kwargs: {"status": "OFF", "reason": ""}
        service._build_live_group_context = lambda **kwargs: {}

        candidates = WebShellService.list_autotrade_candidates(service, limit=10, allow_live_prices=False)

        self.assertEqual(len(candidates), 1)
        self.assertNotIn("Daily new-buy limit reached.", candidates[0]["preflight_blockers"])
        self.assertNotIn("Per-symbol daily buy limit reached.", candidates[0]["preflight_blockers"])

    def test_autotrade_summary_exposes_candidate_blocker_summary(self) -> None:
        service = object.__new__(WebShellService)
        service.get_autotrade_state = lambda: {
            "mode": "real",
            "candidate_count": 3,
            "pending_orders_count": 0,
        }
        service.list_autotrade_candidates = lambda limit, allow_live_prices: [
            {
                "code": "111111",
                "runtime_execution_status": "now",
                "preflight_ready": False,
                "preflight_blockers": ["Live quote is required for real trading."],
            },
            {
                "code": "222222",
                "runtime_execution_status": "now",
                "preflight_ready": False,
                "preflight_blockers": ["Position already exists for this symbol."],
            },
            {
                "code": "333333",
                "runtime_execution_status": "wait",
                "preflight_ready": False,
                "block_reason": "No live price.",
                "preflight_blockers": ["Live quote is required for real trading."],
            },
        ]
        service.list_positions = lambda refresh_live=False: []
        service.list_orders = lambda limit=10: []

        summary = WebShellService.get_autotrade_summary(service, limit=10)

        self.assertEqual(summary["candidate_blocker_summary"]["total_blocked"], 3)
        self.assertEqual(summary["candidate_blocker_summary"]["preflight_blockers"]["Live quote is required for real trading."], 2)
        self.assertEqual(summary["candidate_blocker_summary"]["preflight_blockers"]["Position already exists for this symbol."], 1)
        self.assertEqual(summary["candidate_blocker_summary"]["block_reasons"]["No live price."], 1)

    def test_operator_runtime_warning_marks_stopped_engine_and_stale_scan(self) -> None:
        warning = _operator_runtime_warning(
            engine_state="STOPPED",
            mode="real",
            real_scan_fresh=False,
            live_sync_stale=True,
        )

        self.assertTrue(warning["active"])
        self.assertEqual(warning["codes"], ["engine_stopped", "scan_stale", "live_sync_stale"])
        self.assertIn("engine_stopped", warning["messages_by_code"])

    def test_candidate_blocker_summary_helper_counts_top_reasons(self) -> None:
        summary = _summarize_autotrade_candidate_blockers(
            [
                {"preflight_ready": False, "preflight_blockers": ["A", "B"]},
                {"preflight_ready": False, "preflight_blockers": ["A"], "block_reason": "C"},
                {"preflight_ready": True, "runtime_execution_status": "now"},
            ]
        )

        self.assertEqual(summary["total_blocked"], 2)
        self.assertEqual(summary["preflight_blockers"]["A"], 2)
        self.assertEqual(summary["preflight_blockers"]["B"], 1)
        self.assertEqual(summary["block_reasons"]["C"], 1)

    def test_runtime_now_candidate_with_preflight_blocker_is_not_marked_actionable(self) -> None:
        service = object.__new__(WebShellService)
        service.risk_service = _BlockingRiskService()
        service.order_store = _DummyOrderStore()
        service.position_service = _DummyPositionService()
        service.execution_service = _DummyExecutionService()

        decorated = WebShellService._decorate_candidate_for_runtime(
            service,
            {
                "code": "111111",
                "name": "Priority Watch",
                "group_key": "semiconductor",
                "trade_setup": "pullback",
                "execution_status": "wait",
                "entry_min": 99.0,
                "entry_max": 101.0,
                "stop_loss": 95.0,
                "target_1": 110.0,
                "target_2": 116.0,
                "risk_reward_1": 1.8,
                "suggested_position_pct": 10.0,
            },
            mode="paper",
            available_cash=2_000_000.0,
            account_equity=2_000_000.0,
            price_map={"111111": 100.0},
            source_by_code={"111111": "snapshot"},
            buy_window_open=True,
            buy_gate_reason=None,
            snapshot_built_at=_WEB_SHELL_SERVICE_MODULE._now_iso(),
            snapshot_scanned_at=_WEB_SHELL_SERVICE_MODULE._now_iso(),
            context_watch_set={"categories": {}},
            context_feed={"status": "OFF", "reason": ""},
            live_group_context={},
            context_brake_enabled=True,
        )

        self.assertEqual(decorated["runtime_execution_status"], "now")
        self.assertFalse(decorated["preflight_ready"])
        self.assertFalse(decorated.get("actionable", True))
        self.assertEqual(decorated["candidate_tier"], "priority")

    def test_list_candidates_rebuilds_live_watch_set_from_current_snapshot(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "live_watch_set": {
                    "codes": ["111111"],
                    "count": 1,
                    "categories": {"111111": "candidate"},
                },
            }
        )
        service.client = _ConnectedClient()
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service.risk_service = RiskService()
        service._context_live_price_history = {}
        service._last_account_overview = None
        service._load_candidate_snapshot = lambda **kwargs: {
            "built_at": "2026-05-28T09:20:00+09:00",
            "scanned_at": "2026-05-28T09:19:30+09:00",
            "candidates": [
                {
                    "code": "222222",
                    "name": "Fresh Leader",
                    "group_key": "semiconductor",
                    "total_score": 91.0,
                    "rs_score": 89.0,
                    "quality_score": 84.0,
                    "trade_setup": "pullback",
                    "execution_status": "wait",
                    "entry_min": 99.0,
                    "entry_max": 101.0,
                    "current_price": 100.0,
                    "trade_plan": {
                        "trade_setup": "pullback",
                        "execution_status": "wait",
                        "entry_min": 99.0,
                        "entry_max": 101.0,
                    },
                }
            ],
        }
        service.get_account_auth_status = lambda: {"auth_status": "ready"}
        service._available_cash_from_account = lambda _payload: 1_000_000.0
        service._buy_window_status = lambda: (True, None)
        service._context_brake_enabled_from_state = lambda state: True

        captured: dict[str, list[str]] = {}

        def _collect_current_prices(*, mode, candidates, allow_live_prices=True, live_price_codes=None):
            captured["codes"] = list(live_price_codes or [])
            price_map: dict[str, float] = {}
            price_sources: dict[str, str] = {}
            tracked = set(live_price_codes or [])
            for item in candidates:
                code = str(item.get("code") or "").upper()
                price_map[code] = 100.0
                price_sources[code] = "live" if code in tracked else "snapshot"
            return price_map, price_sources, []

        service._collect_current_prices = _collect_current_prices

        rows = WebShellService.list_autotrade_candidates(service, limit=1, allow_live_prices=True)

        self.assertIn("222222", captured["codes"])
        self.assertNotIn("111111", captured["codes"])
        self.assertEqual(rows[0]["code"], "222222")
        self.assertEqual(rows[0]["price_source"], "live")


if __name__ == "__main__":
    unittest.main()
