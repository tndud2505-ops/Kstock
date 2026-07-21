from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class MorningOpeningChainContractTests(unittest.TestCase):
    def test_repo_local_opening_chain_uses_named_argument_map(self) -> None:
        content = (ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1").read_text(encoding="utf-8")

        self.assertIn("scheduled_pre_market_prepare.ps1", content)
        self.assertIn("pre_market_readiness_check.ps1", content)
        self.assertIn("run_real_autotrade_watchdog.ps1", content)
        self.assertIn("morning_autostart_diagnose.ps1", content)
        self.assertIn("run_pre_live_full_verification.ps1", content)
        self.assertIn("run_autotrade_live_sync_keepalive.ps1", content)
        self.assertIn("run_longterm_next_session_orders.ps1", content)
        self.assertIn("run_longterm_close_refresh.ps1", content)
        self.assertIn("run_longterm_issue_weekly_sync.ps1", content)
        self.assertIn("opening_schedule_state", content)
        self.assertIn("08:40", content)
        self.assertIn("09:01", content)
        self.assertIn("09:05", content)
        self.assertIn("09:12", content)
        self.assertIn("09:15", content)
        self.assertIn("09:18", content)
        self.assertIn("09:19", content)
        self.assertIn("18:05", content)
        self.assertIn("18:10", content)
        self.assertIn("AddMinutes(35)", content)
        self.assertIn("$Now.Date.AddHours(18).AddMinutes(15)", content)
        self.assertIn("[int[]]$AcceptedExitCodes = @(0)", content)
        self.assertIn("-AcceptedExitCodes @(0, 2)", content)

        self.assertIn("[hashtable]$ArgumentMap = @{}", content)
        self.assertIn("& $ScriptPath @ArgumentMap", content)
        self.assertIn("-ArgumentMap @{ ScanLimit = -1 }", content)
        self.assertIn("-ArgumentMap @{ ScanLimit = 0 }", content)
        self.assertIn("-ArgumentMap @{ RootUrl = $RootUrl; LoopDelaySec = 60 }", content)
        self.assertNotIn('-ArgumentList @("-ScanLimit", "-1")', content)
        self.assertNotIn('-ArgumentList @("-ScanLimit", "0")', content)

    def test_real_autostart_watchdog_includes_stalled_cycle_recovery_contract(self) -> None:
        content = (ROOT / "scripts" / "run_real_autotrade_watchdog.ps1").read_text(encoding="utf-8")

        self.assertIn("cycle_stalled", content)
        self.assertIn("watchdog_force_stop_for_stalled_cycle", content)
        self.assertIn("watchdog_stalled_cycle_recovery", content)
        self.assertIn("watchdog_stop_for_recovery_requested", content)


if __name__ == "__main__":
    unittest.main()
