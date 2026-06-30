import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import run_pre_live_full_verification
from scripts import today_real_trade_check


class PreLiveFullVerificationTests(unittest.TestCase):
    def test_build_verification_bundle_combines_shortterm_and_tomorrow_reports(self) -> None:
        shortterm_report = today_real_trade_check.TradeReadinessReport(
            trade_available=False,
            endpoint_checks=[],
            blockers=["runtime mismatch"],
            warnings=["marker missing"],
            position_summary={"total": 1, "open": 1, "missing_risk": 0},
            order_summary={"real_total": 2, "filled": 2, "pending": 0, "rejected_or_failed": 0},
            candidate_summary={"total": 3},
            harness_summary={"startup_launcher_exists": True, "owner_loop_log_recent": True, "longterm_close_refresh_marker_exists": False},
        )
        tomorrow_report = {
            "automation_structure_ready": False,
            "needs_morning_recheck": True,
            "tomorrow_automation_ready": False,
            "dual_live_order_ready": False,
            "shortterm": {"automatic_recovery_paths": ["09:12 readiness retry"]},
            "longterm": {"automation_ready": True, "live_order_ready": False},
            "recommended_actions": ["Run the bundle again before market open."],
        }

        original_shortterm = run_pre_live_full_verification.today_real_trade_check.build_report
        original_tomorrow = run_pre_live_full_verification.tomorrow_automation_go_no_go.build_go_no_go_report
        run_pre_live_full_verification.today_real_trade_check.build_report = lambda **kwargs: shortterm_report
        run_pre_live_full_verification.tomorrow_automation_go_no_go.build_go_no_go_report = lambda **kwargs: tomorrow_report
        try:
            bundle = run_pre_live_full_verification.build_verification_bundle(
                cache_dir=ROOT / "cache",
                longterm_output=ROOT / "output" / "longterm_close_refresh_latest.json",
            )
        finally:
            run_pre_live_full_verification.today_real_trade_check.build_report = original_shortterm
            run_pre_live_full_verification.tomorrow_automation_go_no_go.build_go_no_go_report = original_tomorrow

        self.assertFalse(bundle["summary"]["shortterm_trade_available"])
        self.assertEqual(bundle["summary"]["shortterm_blocker_count"], 1)
        self.assertFalse(bundle["summary"]["automation_structure_ready"])
        self.assertTrue(bundle["summary"]["needs_morning_recheck"])
        self.assertFalse(bundle["summary"]["tomorrow_automation_ready"])
        self.assertTrue(bundle["summary"]["longterm_automation_ready"])
        self.assertFalse(bundle["summary"]["longterm_live_order_ready"])
        self.assertEqual(bundle["shortterm_readiness"]["automatic_recovery_paths"], ["09:12 readiness retry"])
        self.assertEqual(bundle["shortterm_readiness"]["blockers"], ["runtime mismatch"])

    def test_render_report_includes_bundle_summary_lines(self) -> None:
        rendered = run_pre_live_full_verification.render_report(
            {
                "summary": {
                    "shortterm_trade_available": False,
                    "shortterm_blocker_count": 3,
                    "shortterm_warning_count": 2,
                    "automation_structure_ready": False,
                    "needs_morning_recheck": True,
                    "tomorrow_automation_ready": False,
                    "dual_live_order_ready": False,
                    "longterm_automation_ready": True,
                    "longterm_live_order_ready": False,
                },
                "shortterm_readiness": {
                    "harness_summary": {
                        "startup_launcher_exists": True,
                        "owner_loop_log_recent": True,
                        "owner_loop_process_is_stale": False,
                        "longterm_close_refresh_marker_exists": False,
                        "morning_auto_arm_done_count": 2,
                        "morning_watchdog_engine_started_count": 3,
                        "morning_watchdog_safe_start_ok_count": 3,
                    },
                    "automatic_recovery_paths": ["09:12 readiness retry"],
                },
                "recommended_actions": ["Run the bundle again before market open."],
            }
        )

        self.assertIn("Pre-live verification bundle:", rendered)
        self.assertIn("shortterm_trade_available=False", rendered)
        self.assertIn("automation_structure_ready=False", rendered)
        self.assertIn("needs_morning_recheck=True", rendered)
        self.assertIn("tomorrow_automation_ready=False", rendered)
        self.assertIn("longterm_automation_ready=True", rendered)
        self.assertIn("longterm_marker=False", rendered)
        self.assertIn("recovery evidence auto_arm_done=2 watchdog_started=3 safe_start_ok=3", rendered)
        self.assertIn("Automatic morning recovery paths:", rendered)
        self.assertIn("09:12 readiness retry", rendered)
        self.assertIn("Recommended actions:", rendered)
        self.assertIn("Run the bundle again before market open.", rendered)

    def test_main_writes_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "bundle.json"
            original_build = run_pre_live_full_verification.build_verification_bundle
            run_pre_live_full_verification.build_verification_bundle = lambda **kwargs: {
                "summary": {
                    "shortterm_trade_available": False,
                    "shortterm_blocker_count": 1,
                    "shortterm_warning_count": 0,
                    "automation_structure_ready": False,
                    "needs_morning_recheck": True,
                    "tomorrow_automation_ready": False,
                    "dual_live_order_ready": False,
                    "longterm_automation_ready": True,
                    "longterm_live_order_ready": False,
                },
                "shortterm_readiness": {"harness_summary": {"startup_launcher_exists": True, "owner_loop_log_recent": True, "longterm_close_refresh_marker_exists": False}},
                "tomorrow_go_no_go": {"tomorrow_automation_ready": False},
                "recommended_actions": [],
            }
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    exit_code = run_pre_live_full_verification.main(["--output", str(output_path), "--json"])
            finally:
                run_pre_live_full_verification.build_verification_bundle = original_build
            self.assertEqual(exit_code, 2)
            self.assertTrue(output_path.exists())
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertIn("summary", payload)


if __name__ == "__main__":
    unittest.main()
