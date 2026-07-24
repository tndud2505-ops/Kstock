from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AwsDeployHarnessContractTests(unittest.TestCase):
    def test_full_and_quick_modes_have_distinct_scopes(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(encoding="utf-8")

        self.assertIn('if [[ "$MODE" == "full" ]]', content)
        self.assertIn('elif [[ "$MODE" == "quick" ]]', content)
        self.assertIn('services=(public-api trading-api morning-pipeline trading-scheduler)', content)
        self.assertIn('services=(public-api morning-pipeline)', content)
        self.assertIn('services=(trading-api trading-scheduler)', content)
        self.assertIn("python3 -m unittest", content)

    def test_private_activation_is_paused_and_failure_keeps_pause(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        pause_install = content.index('sudo install -m 600')
        activation = content.index('docker compose up -d --no-build --wait')

        self.assertLess(pause_install, activation)
        self.assertIn("safety=pause-retained", content)
        self.assertIn("execution commit does not match HEAD", content)
        self.assertIn("today_real_trade_check.py", content)
        self.assertIn("run_real_kstock_harness.sh", content)

    def test_default_output_is_compact_and_detailed_output_goes_to_logs(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(encoding="utf-8")

        self.assertIn('>"$LOG_PATH" 2>&1', content)
        self.assertIn('>>"$LOG_PATH" 2>&1', content)
        self.assertIn("result=ok log=", content)


if __name__ == "__main__":
    unittest.main()
