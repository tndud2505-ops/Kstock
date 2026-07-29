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
        activation = content.index('initial_services=(trading-api)')

        self.assertLess(pause_install, activation)
        self.assertLess(content.index("aws_deploy_prebuild"), content.index('docker compose build "${services[@]}"'))
        self.assertIn("safety=entry-brakes-retained", content)
        self.assertIn("live_deploy_control.py", content)
        self.assertIn("apply-3m-weights", content)
        self.assertIn("pause-new-buys", (ROOT / "scripts" / "live_deploy_control.py").read_text(encoding="utf-8"))
        self.assertIn("git bundle create", content)
        self.assertIn('sudo install -m 600 -o "$(id -un)" -g "$(id -gn)"', content)
        self.assertIn('"$PROJECT_ROOT/cache/autotrade_state.json"', content)
        self.assertIn("execution commit does not match HEAD", content)
        self.assertIn("today_real_trade_check.py", content)
        self.assertIn("run_real_kstock_harness.sh", content)

    def test_private_activation_preserves_rollback_images_and_restarts_guarded_monitoring(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(encoding="utf-8")

        self.assertIn('docker image tag "$old_trading_image_id" "$rollback_trading_image"', content)
        self.assertIn('docker image tag "$old_scheduler_image_id" "$rollback_scheduler_image"', content)
        self.assertIn('image: "$rollback_trading_image"', content)
        self.assertIn('image: "$rollback_scheduler_image"', content)
        self.assertIn("ensure_guarded_position_monitoring()", content)
        self.assertIn('"http://127.0.0.1:8200/api/autotrade/start"', content)
        self.assertIn('"http://127.0.0.1:8200/api/gateway/status"', content)
        self.assertIn('if gateway.get("durable_buy_brake_engaged") is not True:', content)
        self.assertLess(
            content.index("ensure_guarded_position_monitoring >>"),
            content.index("apply-3m-weights"),
        )

    def test_default_output_is_compact_and_detailed_output_goes_to_logs(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(encoding="utf-8")

        self.assertIn('>"$LOG_PATH" 2>&1', content)
        self.assertIn('>>"$LOG_PATH" 2>&1', content)
        self.assertIn("result=ok backup=", content)


if __name__ == "__main__":
    unittest.main()
