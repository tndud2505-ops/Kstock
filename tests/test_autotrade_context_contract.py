import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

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


class _DummyOrderStore:
    def list_pending(self, _limit: int) -> list[dict]:
        return []

    def realized_pnl_today(self) -> float:
        return 0.0


class _DummyExecutionConfig:
    max_new_buys_per_cycle = 2


class _DummyExecutionService:
    config = _DummyExecutionConfig()


class AutoTradeContextContractTests(unittest.TestCase):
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
            _WEB_SHELL_SERVICE_MODULE.get_snapshot_meta = lambda: {"scanned_at": scanned_at}
            _WEB_SHELL_SERVICE_MODULE.get_top_recommendations = lambda n, signal_filter: []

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


if __name__ == "__main__":
    unittest.main()
