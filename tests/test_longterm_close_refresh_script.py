from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "run_longterm_close_refresh.py"


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"Unable to load module from: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LongTermCloseRefreshScriptTest(unittest.TestCase):
    def test_choose_refresh_request_auto_starts_inactive_engine(self) -> None:
        module = _load_module(SCRIPT_PATH, "run_longterm_close_refresh_test")

        request = module.choose_refresh_request(  # type: ignore[attr-defined]
            {
                "data": {
                    "engine_state": "STOPPED",
                    "is_active": False,
                }
            }
        )

        self.assertEqual(request["path"], "/api/longterm/start")
        self.assertEqual(request["body"], {"force_refresh": True})

    def test_choose_refresh_request_uses_close_cycle_when_engine_is_active(self) -> None:
        module = _load_module(SCRIPT_PATH, "run_longterm_close_refresh_test")

        request = module.choose_refresh_request(  # type: ignore[attr-defined]
            {
                "data": {
                    "engine_state": "READY_FOR_NEXT_SESSION",
                    "is_active": True,
                }
            }
        )

        self.assertEqual(request["path"], "/api/longterm/run-close-cycle")
        self.assertEqual(request["body"], {})

    def test_build_refresh_report_preserves_longterm_engine_guardrails(self) -> None:
        module = _load_module(SCRIPT_PATH, "run_longterm_close_refresh_test")

        report = module.build_refresh_report(  # type: ignore[attr-defined]
            {
                "data": {
                    "last_updated_at": "2026-06-30T18:00:00+09:00",
                    "last_close_cycle_at": "2026-06-30T18:00:00+09:00",
                    "strategy_scope": "longterm",
                    "engine_state": "READY_FOR_NEXT_SESSION",
                    "is_active": True,
                    "paper_only": False,
                    "order_enabled": True,
                    "autotrade_eligible": True,
                    "live_trading_approved": True,
                    "readiness": {
                        "freshness_status": "fresh",
                        "board_generated_at": "2026-06-30T18:00:00+09:00",
                        "blockers": [],
                    },
                    "rebalance_plan": {
                        "scenario_id": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "action_count": 12,
                        "actionable_count": 3,
                    },
                }
            },
            base_url="http://127.0.0.1:8000",
            source_path="/api/longterm/run-close-cycle",
        )

        self.assertFalse(report["paper_only"])
        self.assertTrue(report["order_enabled"])
        self.assertTrue(report["autotrade_eligible"])
        self.assertTrue(report["live_trading_approved"])
        self.assertEqual(report["engine_state"], "READY_FOR_NEXT_SESSION")
        self.assertEqual(report["primary_scenario_id"], "quality_core_monthly")
        self.assertEqual(report["actionable_count"], 3)
        self.assertEqual(report["warnings"], [])
