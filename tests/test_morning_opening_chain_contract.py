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
        self.assertIn("run_autotrade_live_sync_keepalive.ps1", content)
        self.assertIn("opening_schedule_state", content)
        self.assertIn("08:40", content)
        self.assertIn("09:05", content)
        self.assertIn("09:12", content)
        self.assertIn("09:15", content)

        self.assertIn("[hashtable]$ArgumentMap = @{}", content)
        self.assertIn("& $ScriptPath @ArgumentMap", content)
        self.assertIn("-ArgumentMap @{ ScanLimit = -1 }", content)
        self.assertIn("-ArgumentMap @{ ScanLimit = 0 }", content)
        self.assertIn("-ArgumentMap @{ LoopDelaySec = 60 }", content)
        self.assertNotIn('-ArgumentList @("-ScanLimit", "-1")', content)
        self.assertNotIn('-ArgumentList @("-ScanLimit", "0")', content)


if __name__ == "__main__":
    unittest.main()
