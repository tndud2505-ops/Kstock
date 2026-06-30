import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import tomorrow_automation_go_no_go
from scripts import today_real_trade_check


class TomorrowAutomationGoNoGoTests(unittest.TestCase):
    def test_longterm_assessment_marks_inactive_lane_not_live_ready(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "longterm.json"
            output_path.write_text(
                json.dumps(
                    {
                        "strategy_scope": "longterm",
                        "engine_state": "STOPPED",
                        "is_active": False,
                        "paper_only": False,
                        "order_enabled": True,
                        "autotrade_eligible": True,
                        "live_trading_approved": True,
                        "freshness_status": "fresh",
                        "primary_scenario_id": "quality_core_monthly",
                    }
                ),
                encoding="utf-8",
            )

            report = tomorrow_automation_go_no_go._assess_longterm_lane(output_path)

        self.assertFalse(report["automation_ready"])
        self.assertFalse(report["live_order_ready"])
        self.assertIn("not active", " ".join(report["blockers"]))
        self.assertIn("not live-order ready", " ".join(report["blockers"]))

    def test_build_go_no_go_report_combines_shortterm_and_longterm_status(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cache_dir = root / "cache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            longterm_output = root / "longterm.json"
            longterm_output.write_text(
                json.dumps(
                    {
                        "strategy_scope": "longterm",
                        "engine_state": "READY_FOR_NEXT_SESSION",
                        "is_active": True,
                        "paper_only": False,
                        "order_enabled": True,
                        "autotrade_eligible": True,
                        "live_trading_approved": True,
                        "freshness_status": "fresh",
                    }
                ),
                encoding="utf-8",
            )

            shortterm_report = today_real_trade_check.TradeReadinessReport(
                trade_available=False,
                endpoint_checks=[],
                blockers=[
                    "Running API signature version does not match local source: expected=2026-06-29.runtime-v4 current=2026-06-01.runtime-v3",
                    "Account overview/authentication is not ready yet.",
                ],
                warnings=["owner loop retrying"],
                position_summary={"total": 0, "open": 0, "missing_risk": 0},
                order_summary={"real_total": 0, "filled": 0, "pending": 0, "rejected_or_failed": 0},
                candidate_summary={"total": 0, "runtime_now": 0, "preflight_ready": 0, "actionable": 0, "watch_exit": 0, "watch_tight": 0},
                harness_summary={
                    "startup_launcher_exists": True,
                    "startup_launcher_bootstrap_ok": True,
                    "owner_loop_log_exists": True,
                    "owner_loop_log_recent": True,
                    "owner_loop_process_is_stale": False,
                    "longterm_scripts_ready": True,
                },
            )

            original_build_report = tomorrow_automation_go_no_go.today_real_trade_check.build_report
            tomorrow_automation_go_no_go.today_real_trade_check.build_report = lambda **kwargs: shortterm_report
            try:
                report = tomorrow_automation_go_no_go.build_go_no_go_report(
                    cache_dir=cache_dir,
                    longterm_output=longterm_output,
                )
            finally:
                tomorrow_automation_go_no_go.today_real_trade_check.build_report = original_build_report

        self.assertFalse(report["automation_structure_ready"])
        self.assertTrue(report["needs_morning_recheck"])
        self.assertFalse(report["tomorrow_automation_ready"])
        self.assertFalse(report["dual_live_order_ready"])
        self.assertFalse(report["shortterm"]["live_trade_ready"])
        self.assertTrue(report["shortterm"]["automation_harness_ready"])
        self.assertEqual(len(report["shortterm"]["structural_blockers"]), 1)
        self.assertEqual(len(report["shortterm"]["morning_recheck_blockers"]), 1)
        self.assertEqual(report["shortterm"]["automatic_recovery_paths"], ["Owner loop account prepare plus the 09:12 readiness check will retry account/auth readiness before the opening start chain."])
        self.assertTrue(report["longterm"]["automation_ready"])
        self.assertTrue(report["longterm"]["live_order_ready"])
        self.assertTrue(any("signature version does not match" in item for item in report["blockers"]))
        self.assertFalse(any(item.startswith("longterm: longterm lane is not live-order ready") for item in report["blockers"]))

    def test_render_report_includes_both_lane_sections(self) -> None:
        report = {
            "automation_structure_ready": False,
            "needs_morning_recheck": True,
            "tomorrow_automation_ready": False,
            "dual_live_order_ready": False,
            "shortterm": {
                "live_trade_ready": False,
                "automation_harness_ready": True,
                "blocker_count": 2,
                "warning_count": 1,
                "structural_blockers": ["runtime mismatch"],
                "morning_recheck_blockers": [
                    "Account overview/authentication is not ready yet.",
                    "Candidate scan is older than 180 minutes.",
                    "External Kiwoom Gateway live order submission is not enabled.",
                ],
                "other_blockers": [],
                "automatic_recovery_paths": [
                    "Owner loop account prepare plus the 09:12 readiness check will retry account/auth readiness before the opening start chain.",
                    "The 08:40 premarket prepare and 09:05 opening full scan steps refresh the candidate snapshot before buy-window automation.",
                    "The 09:15 watchdog calls conditional_real_autotrade_start, which can auto-arm Gateway live orders when the account and gateway are ready.",
                ],
                "harness_summary": {
                    "startup_launcher_exists": True,
                    "owner_loop_log_recent": True,
                    "owner_loop_process_is_stale": True,
                    "longterm_scripts_ready": True,
                },
                "blockers": ["runtime mismatch"],
                "warnings": ["owner loop retrying"],
            },
            "longterm": {
                "automation_ready": True,
                "live_order_ready": True,
                "mode": "longterm",
                "engine_state": "READY_FOR_NEXT_SESSION",
                "is_active": True,
                "paper_only": False,
                "order_enabled": True,
                "autotrade_eligible": True,
                "live_trading_approved": True,
            },
            "blockers": ["shortterm: runtime mismatch"],
            "warnings": [],
            "recommended_actions": ["Run scripts\\restart_auto_prepare_loop.ps1 before the next session so the latest harness fixes are loaded."],
        }

        rendered = tomorrow_automation_go_no_go.render_report(report)

        self.assertIn("Automation structure ready: no", rendered)
        self.assertIn("Needs morning recheck: yes", rendered)
        self.assertIn("Tomorrow automation ready: no", rendered)
        self.assertIn("Dual live-order ready: no", rendered)
        self.assertIn("Short-term lane:", rendered)
        self.assertIn("Long-term lane:", rendered)
        self.assertIn("structural_blockers=1 morning_recheck_blockers=3 other_blockers=0", rendered)
        self.assertIn("live_order_ready=True mode=longterm", rendered)
        self.assertIn("Automatic morning recovery paths:", rendered)
        self.assertIn("08:40 premarket prepare and 09:05 opening full scan", rendered)
        self.assertIn("Recommended actions:", rendered)
        self.assertIn("restart_auto_prepare_loop.ps1", rendered)


if __name__ == "__main__":
    unittest.main()
