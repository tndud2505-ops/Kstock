import hashlib
import json
import math
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "platform"))

from api import web_shell_service


def _eligible_simulation_result(**overrides) -> dict:
    core_codes = web_shell_service.load_tradable_core_codes()
    payload = {
        "ok": True,
        "promotion_eligible": True,
        "membership_mode": "point_in_time_membership",
        "window": "3m",
        "base_id": "a" * 64,
        "universe_id": "public_scan_common_equity_v1",
        "universe_count": len(core_codes),
        "membership_fingerprint": hashlib.sha256("\n".join(sorted(core_codes)).encode("ascii")).hexdigest(),
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "fees_slippage_included": True,
        "price_basis": "next_session_open",
        "simulation_logic_version": "shortterm-pit-next-open-v1",
        "rs_scoring_version": "group-laggard-follow-pit-v1",
        "anomaly_history_mode": "point_in_time_scored",
    }
    payload.update(overrides)
    return payload


def _operator_approved_3m_result(**overrides) -> dict:
    selected_weights = {"rs": 30.0, "pattern": 60.0, "quality": 10.0}
    payload = _eligible_simulation_result(
        promotion_eligible=False,
        membership_mode="current_core_replayed",
        fees_slippage_included=False,
        anomaly_history_mode="unavailable_not_scored",
        snapshot_scanned_at=web_shell_service._now_iso(),
        selected_weights=selected_weights,
    )
    payload.update(overrides)
    payload.setdefault(
        "policy_id",
        web_shell_service._candidate_weight_policy_id(
            window=payload["window"],
            base_id=payload["base_id"],
            membership_fingerprint=payload["membership_fingerprint"],
            selected_weights=payload["selected_weights"],
        ),
    )
    return payload


def _candidate_weight_policy_for_result(result: dict, **overrides) -> dict:
    generated_at = web_shell_service._now_iso()
    selected_weights = dict(result["selected_weights"])
    policy_id = web_shell_service._candidate_weight_policy_id(
        window=result["window"],
        base_id=result["base_id"],
        membership_fingerprint=result["membership_fingerprint"],
        selected_weights=selected_weights,
    )
    payload = {
        "schema_version": 1,
        "policy_id": policy_id,
        "window": "3m",
        "generated_at": generated_at,
        "session_date": web_shell_service._now_kst().date().isoformat(),
        "automatic_daily_apply": True,
        "candidate_score_source": "operator_approved_auto_3m",
        "selected_weights": selected_weights,
        "promotion_eligible": False,
        "operator_override_required": True,
        "risk_acceptance": "operator_approved_current_core_no_costs_no_anomaly_history",
        "meta": {
            "universe_id": result["universe_id"],
            "universe_count": result["universe_count"],
            "membership_mode": result["membership_mode"],
            "selection_mode": result["selection_mode"],
            "signal_price_cutoff": result["signal_price_cutoff"],
            "simulation_logic_version": result["simulation_logic_version"],
            "rs_scoring_version": result["rs_scoring_version"],
            "anomaly_history_mode": result["anomaly_history_mode"],
            "price_basis": result["price_basis"],
            "fees_slippage_included": result["fees_slippage_included"],
            "base_id": result["base_id"],
            "membership_fingerprint": result["membership_fingerprint"],
            "snapshot_scanned_at": result["snapshot_scanned_at"],
        },
    }
    payload.update(overrides)
    return payload


def _write_candidate_weight_policy(path: Path, result: dict, **overrides) -> dict:
    payload = _candidate_weight_policy_for_result(result, **overrides)
    path.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    return payload


def _valid_weight_grid_payload() -> dict:
    eligible = _eligible_simulation_result()
    results = []
    for index, weights in enumerate(web_shell_service._candidate_weight_optimization_grid()):
        results.append(
            {
                "weights": dict(weights),
                "metrics": {
                    "cumulative_return_pct": float(index),
                    "max_drawdown_pct": -5.0,
                    "average_trade_return_pct": 0.5,
                    "win_rate_pct": 55.0,
                    "trade_count": 10.0,
                },
                "filters": {"window": "3m"},
            }
        )
    return {
        "grid_version": "test-grid",
        "window": "3m",
        "promotion_eligible": True,
        "meta": {
            key: value
            for key, value in eligible.items()
            if key not in {"ok", "promotion_eligible", "window"}
        },
        "results": results,
    }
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

    def test_current_core_fingerprint_is_independent_of_scan_rank_order(self) -> None:
        codes = web_shell_service.load_tradable_core_codes()
        result = _operator_approved_3m_result()

        with patch.object(web_shell_service, "load_tradable_core_codes", return_value=list(reversed(codes))):
            self.assertTrue(web_shell_service._candidate_weight_result_matches_current_core(result))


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
        self.assertEqual(state["candidate_score_source"], "operator_manual_override")
        self.assertEqual(state["candidate_score_manual_approved_at"], state["candidate_score_weights_applied_at"])
        self.assertTrue(web_shell_service._candidate_weight_state_is_ready_for_current_session(state))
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

        service._run_shortterm_simulation_weight_grid = lambda: {
            "grid_version": "test-grid",
            "window": "3m",
            "promotion_eligible": True,
            "meta": {
                key: value
                for key, value in _eligible_simulation_result().items()
                if key not in {"ok", "promotion_eligible", "window"}
            },
            "results": [
                {
                    "weights": weights,
                    "metrics": fake_simulation(weights)["models"]["recommendation_plan_guard"],
                    "filters": {"window": "3m"},
                }
                for weights in web_shell_service._candidate_weight_optimization_grid()
            ],
        }
        service.refresh_candidate_scan = fake_refresh

        result = web_shell_service.WebShellService._auto_optimize_candidate_weights_before_start(service)

        self.assertTrue(result["ok"])
        self.assertEqual(result["selected_weights"], {"rs": 30.0, "pattern": 60.0, "quality": 10.0})
        self.assertTrue(all(math.isfinite(value) for value in result["selected_metrics"].values()))
        self.assertTrue(
            all(
                math.isfinite(value)
                for item in result["top_results"] for value in item["metrics"].values()
            )
        )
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
        self.assertIn("window=3m", open_mock.call_args.args[0].full_url)

    def test_candidate_weight_grid_uses_one_public_api_request(self) -> None:
        service = self._service()
        response_payload = {
            "ok": True,
            "data": {
                "grid_version": "candidate-main-v1",
                "window": "3m",
                "results": [],
                "meta": {"base_id": "base-1"},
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
                result = web_shell_service.WebShellService._run_shortterm_simulation_weight_grid(service)

        self.assertEqual(result["grid_version"], "candidate-main-v1")
        self.assertEqual(open_mock.call_count, 1)
        self.assertIn("/api/simulation/shortterm/weight-grid?window=3m", open_mock.call_args.args[0].full_url)

    def test_untrusted_grid_keeps_current_live_weights_fixed(self) -> None:
        service = self._service(
            {
                "candidate_score_weights": {"rs": 50.0, "pattern": 35.0, "quality": 15.0},
                "candidate_score_source": "fixed_safety_value",
            }
        )
        service._select_candidate_score_weights_from_simulation = lambda: {
            "ok": True,
            "selected_weights": {"rs": 30.0, "pattern": 60.0, "quality": 10.0},
            "selected_metrics": {"cumulative_return_pct": 12.5},
            "promotion_eligible": False,
            "membership_mode": "current_core_replayed",
        }
        service.refresh_candidate_scan = lambda **kwargs: self.fail("untrusted weights must not refresh the live scan")

        result = web_shell_service.WebShellService._auto_optimize_candidate_weights_before_start(service)

        self.assertEqual(result["status"], "held_fixed")
        self.assertEqual(result["proposed_weights"], {"rs": 30.0, "pattern": 60.0, "quality": 10.0})
        self.assertEqual(result["selected_weights"], {"rs": 50.0, "pattern": 35.0, "quality": 15.0})
        state = service.state_store.load()
        self.assertEqual(state["last_candidate_weight_optimization_status"], "held_fixed")
        self.assertIsNone(state["pending_candidate_score_weights"])

    def test_operator_approved_3m_policy_applies_with_distinct_recurring_source(self) -> None:
        service = self._service()
        selection_result = {
            **_operator_approved_3m_result(),
            "selected_metrics": {"cumulative_return_pct": 12.5},
        }
        service._select_candidate_score_weights_from_simulation = lambda: dict(selection_result)
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": "2026-07-28T15:30:00+09:00",
            "candidate_count": 12,
        }

        with tempfile.TemporaryDirectory() as directory:
            policy_path = Path(directory) / "candidate-weight-policy.json"
            policy = _write_candidate_weight_policy(policy_path, selection_result)
            with patch.dict(
                "os.environ",
                {
                    "KIWOM_OPERATOR_APPROVED_3M_WEIGHT_OVERRIDE": "1",
                    "KIWOM_CANDIDATE_WEIGHT_POLICY_PATH": str(policy_path),
                },
                clear=False,
            ):
                result = web_shell_service.WebShellService._auto_optimize_candidate_weights_before_start(
                    service,
                    refresh_scan=False,
                )
                state = service.state_store.load()
                self.assertTrue(web_shell_service._candidate_weight_state_is_live_eligible(state))

        self.assertTrue(result["ok"])
        self.assertTrue(result["operator_override"])
        self.assertEqual(result["policy_id"], policy["policy_id"])
        self.assertEqual(result["candidate_weight_policy_path"], str(policy_path))
        self.assertEqual(result["candidate_score_source"], "operator_approved_auto_3m")
        self.assertEqual(state["candidate_score_source"], "operator_approved_auto_3m")
        self.assertIsNone(state["candidate_score_manual_approved_at"])
        self.assertEqual(state["candidate_score_weights"], {"rs": 30.0, "pattern": 60.0, "quality": 10.0})
        self.assertTrue(
            web_shell_service._same_kst_trading_date(
                state["candidate_score_weights_applied_at"], now=web_shell_service._now_kst()
            )
        )
    def test_premarket_weight_optimization_applies_to_reference_snapshot_without_full_scan(self) -> None:
        service = self._service()
        service._select_candidate_score_weights_from_simulation = lambda: {
            **_eligible_simulation_result(),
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
            **_eligible_simulation_result(),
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
                    "optimization_result": _eligible_simulation_result(
                        selected_weights={"rs": 30.0, "pattern": 60.0, "quality": 10.0},
                        objective="test",
                    ),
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


    def test_operator_approved_staged_weights_converge_to_ready_without_reoptimization(self) -> None:
        service = self._service({"engine_state": "PAUSED"})
        selections: list[str] = []
        selection_result = {
            **_operator_approved_3m_result(),
            "selected_metrics": {"cumulative_return_pct": 12.5},
        }

        def fake_selection() -> dict:
            selections.append("selected")
            return dict(selection_result)

        service._select_candidate_score_weights_from_simulation = fake_selection

        with tempfile.TemporaryDirectory() as directory:
            policy_path = Path(directory) / "candidate-weight-policy.json"
            _write_candidate_weight_policy(policy_path, selection_result)
            with patch.dict(
                "os.environ",
                {
                    "KIWOM_OPERATOR_APPROVED_3M_WEIGHT_OVERRIDE": "1",
                    "KIWOM_CANDIDATE_WEIGHT_POLICY_PATH": str(policy_path),
                },
                clear=False,
            ):
                staged = web_shell_service.WebShellService.optimize_candidate_weights_before_market(service)
                staged_again = web_shell_service.WebShellService.optimize_candidate_weights_before_market(service)
                state, applied = web_shell_service.WebShellService._apply_pending_candidate_weights_at_cycle_boundary(service)
                ready = web_shell_service.WebShellService.optimize_candidate_weights_before_market(service)

        self.assertEqual(staged["status"], "staged")
        self.assertEqual(staged_again["status"], "staged")
        self.assertEqual(selections, ["selected"])
        self.assertTrue(applied["applied"])
        self.assertEqual(state["candidate_score_source"], "operator_approved_auto_3m")
        self.assertEqual(ready["status"], "ready")
        self.assertEqual(ready["apply_status"], "already_applied")
        self.assertEqual(selections, ["selected"])

    def test_operator_approved_policy_must_match_fresh_site_artifact(self) -> None:
        cases = (
            ("missing", "candidate_weight_policy_unreadable"),
            ("file_stale", "candidate_weight_policy_file_not_from_current_session"),
            ("generated_stale", "candidate_weight_policy_not_generated_for_current_session"),
            ("session_date", "candidate_weight_policy_session_date_mismatch"),
            ("snapshot_stale", "candidate_weight_policy_snapshot_not_from_current_session"),
            ("snapshot", "candidate_weight_policy_snapshot_mismatch"),
            ("window", "candidate_weight_policy_window_mismatch"),
            ("site_policy_id", "candidate_weight_policy_id_contents_mismatch"),
            ("engine_policy_id", "candidate_weight_policy_id_engine_mismatch"),
            ("base_id", "candidate_weight_policy_base_id_mismatch"),
            ("fingerprint", "candidate_weight_policy_fingerprint_mismatch"),
            ("universe_count", "candidate_weight_policy_universe_count_mismatch"),
            ("selected_weights", "candidate_weight_policy_selected_weights_mismatch"),
        )

        for case, expected_error in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                if case == "snapshot_stale":
                    stale_snapshot = (web_shell_service._now_kst() - timedelta(days=1)).isoformat()
                    selection_result = _operator_approved_3m_result(snapshot_scanned_at=stale_snapshot)
                else:
                    selection_result = _operator_approved_3m_result()
                policy = _candidate_weight_policy_for_result(selection_result)
                policy_path = Path(directory) / "candidate-weight-policy.json"

                if case == "generated_stale":
                    policy["generated_at"] = (web_shell_service._now_kst() - timedelta(days=1)).isoformat()
                elif case == "session_date":
                    policy["session_date"] = (
                        web_shell_service._now_kst().date() - timedelta(days=1)
                    ).isoformat()
                elif case == "snapshot":
                    policy["meta"]["snapshot_scanned_at"] = (
                        web_shell_service._now_kst() - timedelta(seconds=1)
                    ).isoformat()
                elif case == "window":
                    policy["window"] = "1m"
                elif case == "site_policy_id":
                    policy["policy_id"] = "b" * 64
                elif case == "engine_policy_id":
                    selection_result["policy_id"] = "c" * 64
                elif case == "base_id":
                    policy["meta"]["base_id"] = "b" * 64
                elif case == "fingerprint":
                    policy["meta"]["membership_fingerprint"] = "b" * 64
                elif case == "universe_count":
                    policy["meta"]["universe_count"] = selection_result["universe_count"] - 1
                elif case == "selected_weights":
                    policy["selected_weights"] = {"rs": 40.0, "pattern": 50.0, "quality": 10.0}

                if case != "missing":
                    policy_path.write_text(
                        json.dumps(policy, separators=(",", ":")) + "\n",
                        encoding="utf-8",
                    )
                if case == "file_stale":
                    stale_mtime = (web_shell_service._now_kst() - timedelta(days=1)).timestamp()
                    os.utime(policy_path, (stale_mtime, stale_mtime))

                service = self._service()
                service._select_candidate_score_weights_from_simulation = lambda: dict(selection_result)
                service.refresh_candidate_scan = lambda **kwargs: self.fail(
                    "mismatched site policy must never refresh the live candidate scan"
                )
                with patch.dict(
                    "os.environ",
                    {
                        "KIWOM_OPERATOR_APPROVED_3M_WEIGHT_OVERRIDE": "1",
                        "KIWOM_CANDIDATE_WEIGHT_POLICY_PATH": str(policy_path),
                    },
                    clear=False,
                ):
                    result = web_shell_service.WebShellService._auto_optimize_candidate_weights_before_start(
                        service,
                        refresh_scan=False,
                    )

                state = service.state_store.load()
                self.assertEqual(result["status"], "held_fixed")
                self.assertEqual(result["policy_validation_error"], expected_error)
                self.assertEqual(result["selected_weights"], {"rs": 50.0, "pattern": 35.0, "quality": 15.0})
                self.assertEqual(state["candidate_score_source"], "fixed_safety_default")
                self.assertEqual(state["candidate_score_weights"], {"rs": 50.0, "pattern": 35.0, "quality": 15.0})
                self.assertTrue(web_shell_service._candidate_weight_state_is_ready_for_current_session(state))

    def test_invalid_weight_grid_contracts_fail_closed_to_fixed_weights(self) -> None:
        cases = (
            "partial",
            "duplicate",
            "missing_metric",
            "nan_metric",
            "positive_infinity_metric",
            "negative_infinity_metric",
        )

        for case in cases:
            with self.subTest(case=case):
                payload = _valid_weight_grid_payload()
                if case == "partial":
                    payload["results"].pop()
                elif case == "duplicate":
                    first = payload["results"][0]
                    payload["results"][-1] = {
                        **first,
                        "weights": dict(first["weights"]),
                        "metrics": dict(first["metrics"]),
                    }
                elif case == "missing_metric":
                    payload["results"][0]["metrics"].pop("trade_count")
                elif case == "nan_metric":
                    payload["results"][0]["metrics"]["cumulative_return_pct"] = float("nan")
                elif case == "positive_infinity_metric":
                    payload["results"][0]["metrics"]["max_drawdown_pct"] = float("inf")
                else:
                    payload["results"][0]["metrics"]["average_trade_return_pct"] = float("-inf")

                service = self._service()
                service._run_shortterm_simulation_weight_grid = lambda payload=payload: payload

                result = web_shell_service.WebShellService.optimize_candidate_weights_before_market(service)
                state = service.state_store.load()

                self.assertEqual(result["status"], "ready")
                self.assertFalse(result["calculation_ok"])
                self.assertIn("weight grid contract failed", result["error"])
                self.assertEqual(result["selected_weights"], {"rs": 50.0, "pattern": 35.0, "quality": 15.0})
                self.assertEqual(state["candidate_score_source"], "fixed_safety_default")
                self.assertEqual(state["last_candidate_weight_optimization_status"], "held_fixed")
                self.assertTrue(web_shell_service._candidate_weight_state_is_ready_for_current_session(state))
    def test_failed_weight_grid_falls_back_and_stays_ready_without_recalculation(self) -> None:
        service = self._service()
        attempts: list[str] = []

        def fail_grid() -> dict:
            attempts.append("failed")
            raise RuntimeError("sim unavailable")

        service._run_shortterm_simulation_weight_grid = fail_grid

        first = web_shell_service.WebShellService.optimize_candidate_weights_before_market(service)
        second = web_shell_service.WebShellService.optimize_candidate_weights_before_market(service)

        self.assertEqual(first["status"], "ready")
        self.assertFalse(first["calculation_ok"])
        self.assertEqual(second["status"], "ready")
        self.assertEqual(second["apply_status"], "already_applied")
        self.assertEqual(attempts, ["failed"])
        state = service.state_store.load()
        self.assertEqual(state["candidate_score_weights"], {"rs": 50.0, "pattern": 35.0, "quality": 15.0})
        self.assertEqual(state["last_candidate_weight_optimization_status"], "held_fixed")
        self.assertIn("sim unavailable", state["last_candidate_weight_optimization_error"])
        self.assertTrue(web_shell_service._candidate_weight_state_is_ready_for_current_session(state))


if __name__ == "__main__":
    unittest.main()
