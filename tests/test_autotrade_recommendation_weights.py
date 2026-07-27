import sys
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "platform"))

from api import web_shell_service


class _MemoryStateStore:
    def __init__(self, payload: dict) -> None:
        self.payload = dict(payload)

    def load(self) -> dict:
        return dict(self.payload)

    def save(self, payload: dict) -> None:
        self.payload = dict(payload)


class AutotradeRecommendationWeightTests(unittest.TestCase):
    def _service(self, state: dict | None = None):
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED", **(state or {})})
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service.get_autotrade_state = lambda: service.state_store.load()
        return service

    def test_apply_candidate_score_weights_rejects_when_engine_is_active(self) -> None:
        service = self._service({"engine_state": "RUNNING"})

        result = web_shell_service.WebShellService.refresh_candidate_scan(
            service,
            score_weights={"rs": 50, "pattern": 35, "quality": 15},
            source="test",
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["scan_refresh"]["reason"], "scan_refresh_blocked_engine_active")
        self.assertEqual(result["state"]["engine_state"], "RUNNING")

    def test_apply_candidate_score_weights_rejects_invalid_sum(self) -> None:
        service = self._service()

        with self.assertRaisesRegex(ValueError, "sum to 100"):
            web_shell_service.WebShellService.refresh_candidate_scan(
                service,
                score_weights={"rs": 80, "pattern": 35, "quality": 15},
                source="test",
            )

    def test_apply_candidate_score_weights_persists_candidate_basis(self) -> None:
        service = self._service()
        refresh_result = {
            "ok": True,
            "refreshed": False,
            "reason": "scan_already_fresh",
            "snapshot_scanned_at": "2026-07-09T09:10:00+09:00",
        }
        service._refresh_scan_before_real_start_if_needed = lambda ignore_cooldown=True: dict(refresh_result)
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": "2026-07-09T09:11:00+09:00",
            "scanned_at": "2026-07-09T09:10:00+09:00",
            "candidate_count": 2,
            "candidates": [{"code": "005930"}, {"code": "000660"}],
        }
        service.get_account_auth_status = lambda: {}
        service.position_service = type("Positions", (), {"list_positions": lambda self: []})()
        service.order_store = type("Orders", (), {"list_pending": lambda self, limit: [], "realized_pnl_today": lambda self: 0.0})()
        service.execution_service = type("Execution", (), {"config": type("Config", (), {"max_new_buys_per_cycle": 2})()})()
        service.risk_service = type("Risk", (), {"config": type("Config", (), {"snapshot_refresh_minutes": 15})(), "buy_window_status": lambda self, now=None: (True, "")})()
        service._build_autotrade_readiness = lambda **kwargs: {"live_ready": True, "live_blockers": [], "can_start": True}
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda self: False})()

        result = web_shell_service.WebShellService.refresh_candidate_scan(
            service,
            score_weights={"rs": 60, "pattern": 25, "quality": 15},
            source="test",
        )

        self.assertTrue(result["ok"])
        state = service.state_store.load()
        self.assertEqual(state["candidate_score_weights"], {"rs": 60.0, "pattern": 25.0, "quality": 15.0})
        self.assertEqual(state["candidate_score_source"], "test")
        self.assertEqual(state["candidate_snapshot_scanned_at"], "2026-07-09T09:10:00+09:00")
        self.assertEqual(result["candidate_score_weights"], {"rs": 60.0, "pattern": 25.0, "quality": 15.0})
        self.assertEqual(result["candidate_snapshot_scanned_at"], "2026-07-09T09:10:00+09:00")

    def test_auto_optimize_weights_selects_max_simulated_return_before_start(self) -> None:
        service = self._service()
        refreshed: list[dict] = []

        def fake_simulation(weights: dict[str, float]) -> dict:
            cumulative = 4.0
            if weights == {"rs": 30.0, "pattern": 60.0, "quality": 10.0}:
                cumulative = 12.5
            elif weights == {"rs": 50.0, "pattern": 35.0, "quality": 15.0}:
                cumulative = 8.0
            return {
                "filters": {"score_weights": {"rs": weights["rs"], "chart": weights["pattern"], "quality": weights["quality"]}},
                "models": {
                    "recommendation_plan_guard": {
                        "cumulative_return_pct": cumulative,
                        "max_drawdown_pct": -6.0,
                        "win_rate_pct": 55.0,
                        "average_trade_return_pct": 0.8,
                        "trade_count": 10,
                    }
                },
            }

        def fake_refresh(*, score_weights, source: str) -> dict:
            refreshed.append({"score_weights": score_weights, "source": source})
            service._save_state_patch(
                candidate_score_weights=score_weights,
                candidate_score_source=source,
                candidate_snapshot_scanned_at="2026-07-10T09:10:00+09:00",
                candidate_snapshot_count=3,
            )
            return {
                "ok": True,
                "candidate_snapshot_scanned_at": "2026-07-10T09:10:00+09:00",
                "candidate_snapshot_count": 3,
                "scan_refresh": {"reason": "scan_already_fresh"},
            }

        service._run_shortterm_simulation_for_candidate_weights = fake_simulation
        service.refresh_candidate_scan = fake_refresh

        result = web_shell_service.WebShellService._auto_optimize_candidate_weights_before_start(service)

        self.assertTrue(result["ok"])
        self.assertEqual(result["selected_weights"], {"rs": 30.0, "pattern": 60.0, "quality": 10.0})
        self.assertEqual(refreshed[0]["score_weights"], {"rs": 30.0, "pattern": 60.0, "quality": 10.0})
        self.assertEqual(refreshed[0]["source"], "auto_simulation_best")
        state = service.state_store.load()
        self.assertEqual(state["last_candidate_weight_optimization_status"], "ok")
        self.assertEqual(state["candidate_score_source"], "auto_simulation_best")

    def test_candidate_weight_simulation_uses_public_api_http_in_docker(self) -> None:
        service = self._service()
        response_payload = {
            "ok": True,
            "data": {
                "filters": {"score_weights": {"rs": 30.0, "chart": 60.0, "quality": 10.0}},
                "models": {"recommendation_plan_guard": {"cumulative_return_pct": 1.5}},
            },
        }

        class _Response:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def read(self):
                import json

                return json.dumps(response_payload).encode("utf-8")

        with patch.dict("os.environ", {"KIWOM_PUBLIC_SIMULATION_API_BASE": "http://public-api:8100"}, clear=False):
            with patch.object(web_shell_service.urllib.request, "urlopen", return_value=_Response()) as open_mock:
                result = web_shell_service.WebShellService._run_shortterm_simulation_for_candidate_weights(
                    service,
                    {"rs": 30.0, "pattern": 60.0, "quality": 10.0},
                )

        self.assertEqual(result["models"]["recommendation_plan_guard"]["cumulative_return_pct"], 1.5)
        self.assertIn("/api/simulation/shortterm/summary?", open_mock.call_args.args[0].full_url)

    def test_premarket_weight_optimization_applies_to_reference_snapshot_without_full_scan(self) -> None:
        service = self._service()
        service._select_candidate_score_weights_from_simulation = lambda: {
            "ok": True,
            "selected_weights": {"rs": 30.0, "pattern": 60.0, "quality": 10.0},
            "selected_metrics": {"cumulative_return_pct": 12.5},
        }
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": "2026-07-22T15:30:00+09:00",
            "candidate_count": 12,
        }
        service.refresh_candidate_scan = lambda **kwargs: self.fail("premarket weight event must not run a full scan")

        result = web_shell_service.WebShellService.optimize_candidate_weights_before_market(service)

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["scan_refresh"]["reason"], "weights_applied_to_existing_reference_snapshot")
        state = service.state_store.load()
        self.assertEqual(state["candidate_score_weights"], {"rs": 30.0, "pattern": 60.0, "quality": 10.0})
        self.assertEqual(state["candidate_score_source"], "auto_simulation_best")

    def test_premarket_weight_optimization_stages_when_engine_is_paused(self) -> None:
        service = self._service({"engine_state": "PAUSED"})
        service._select_candidate_score_weights_from_simulation = lambda: {
            "ok": True,
            "selected_weights": {"rs": 30.0, "pattern": 60.0, "quality": 10.0},
            "selected_metrics": {"cumulative_return_pct": 12.5},
        }

        result = web_shell_service.WebShellService.optimize_candidate_weights_before_market(service)

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "staged")
        self.assertEqual(result["apply_status"], "pending_cycle_boundary")
        state = service.state_store.load()
        self.assertNotIn("candidate_score_weights", state)
        self.assertEqual(
            state["pending_candidate_score_weights"]["weights"],
            {"rs": 30.0, "pattern": 60.0, "quality": 10.0},
        )
        self.assertEqual(state["last_candidate_weight_optimization_status"], "staged")

    def test_pending_premarket_weights_apply_at_cycle_boundary(self) -> None:
        service = self._service(
            {
                "engine_state": "PAUSED",
                "pending_candidate_score_weights": {
                    "weights": {"rs": 30.0, "pattern": 60.0, "quality": 10.0},
                    "source": "auto_simulation_best",
                    "target_session_date": web_shell_service._now_kst().date().isoformat(),
                    "selected_at": web_shell_service._now_iso(),
                    "optimization_result": {"ok": True, "objective": "test"},
                },
            }
        )

        state, result = web_shell_service.WebShellService._apply_pending_candidate_weights_at_cycle_boundary(
            service
        )

        self.assertTrue(result["applied"])
        self.assertEqual(state["candidate_score_weights"], {"rs": 30.0, "pattern": 60.0, "quality": 10.0})
        self.assertIsNone(state["pending_candidate_score_weights"])
        self.assertEqual(state["last_candidate_weight_optimization_status"], "ok")
        self.assertEqual(state["candidate_score_source"], "auto_simulation_best")

    def test_auto_optimize_weights_blocks_start_when_all_simulations_fail(self) -> None:
        service = self._service()
        service._run_shortterm_simulation_for_candidate_weights = lambda weights: (_ for _ in ()).throw(RuntimeError("sim unavailable"))

        with self.assertRaisesRegex(RuntimeError, "Unable to auto-optimize candidate weights before real start"):
            web_shell_service.WebShellService._auto_optimize_candidate_weights_before_start(service)

        state = service.state_store.load()
        self.assertEqual(state["last_candidate_weight_optimization_status"], "failed")
        self.assertIn("sim unavailable", state["last_candidate_weight_optimization_error"])


if __name__ == "__main__":
    unittest.main()
