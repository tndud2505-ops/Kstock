from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AwsDeployHarnessContractTests(unittest.TestCase):
    def test_docker_smoke_tracks_and_health_checks_private_scheduler(self) -> None:
        content = (ROOT / ".github" / "workflows" / "docker-smoke.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("scripts/run_linux_trading_scheduler.py", content)
        self.assertIn(
            "docker compose build --pull public-api trading-api morning-pipeline trading-scheduler",
            content,
        )
        self.assertIn("docker compose ps --format json trading-scheduler", content)

    def test_full_and_quick_modes_have_distinct_scopes(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('if [[ "$MODE" == "full" ]]', content)
        self.assertIn('elif [[ "$MODE" == "quick" ]]', content)
        self.assertIn(
            "services=(public-api trading-api morning-pipeline trading-scheduler)",
            content,
        )
        self.assertIn("services=(public-api morning-pipeline)", content)
        self.assertIn("services=(trading-api trading-scheduler)", content)
        self.assertIn("python3 -m unittest", content)

    def test_private_activation_is_paused_and_failure_keeps_pause(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        pause_install = content.index("sudo install -m 600")
        activation = content.index("initial_services=(trading-api)")

        self.assertLess(pause_install, activation)
        self.assertLess(
            content.index("aws_deploy_prebuild"),
            content.index('docker compose build "${services[@]}"'),
        )
        self.assertIn("safety=entry-brakes-retained", content)
        self.assertIn("live_deploy_control.py", content)
        self.assertIn("verify-automatic-premarket", content)
        self.assertIn("verify-anomaly-v2", content)
        self.assertNotIn("apply-" + "3m-weights", content)
        self.assertNotIn("/api/autotrade/premarket/" + "weights", content)
        self.assertIn(
            "pause-new-buys",
            (ROOT / "scripts" / "live_deploy_control.py").read_text(
                encoding="utf-8"
            ),
        )
        self.assertIn("git bundle create", content)
        self.assertIn(
            'sudo install -m 600 -o "$(id -un)" -g "$(id -gn)"',
            content,
        )
        self.assertIn('"$PROJECT_ROOT/cache/autotrade_state.json"', content)
        self.assertIn("execution commit does not match HEAD", content)
        self.assertIn("today_real_trade_check.py", content)
        self.assertIn("run_real_kstock_harness.sh", content)

    def test_execution_authority_is_independent_of_public_research_policy(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        control = (ROOT / "scripts" / "live_deploy_control.py").read_text(
            encoding="utf-8"
        )

        self.assertIn("freeze-execution-authority", content)
        self.assertIn("--snapshot-path", content)
        self.assertIn("--output-env-path", content)
        self.assertIn("--commit", content)
        self.assertNotIn("--policy-path", content)
        self.assertNotIn("candidate-weight-policy.json", content)
        self.assertNotIn("CANDIDATE_WEIGHT", control)

    def test_private_activation_preserves_order_and_rollback_safety(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            'docker image tag "$old_trading_image_id" "$rollback_trading_image"',
            content,
        )
        self.assertIn(
            'docker image tag "$old_scheduler_image_id" "$rollback_scheduler_image"',
            content,
        )
        self.assertIn('image: "$rollback_trading_image"', content)
        self.assertIn('image: "$rollback_scheduler_image"', content)
        self.assertIn(
            'install -m 600 "$backup_path/kiwoom.rest.execution.env"',
            content,
        )
        self.assertIn(
            '"$PROJECT_ROOT/tmp/private_runtime_rollback.required"',
            content,
        )
        self.assertIn(
            "live_deploy_control.py verify-execution-universe",
            content,
        )
        self.assertIn(
            '--runtime-scan-path "$PROJECT_ROOT/cache/latest_scan.json"',
            content,
        )
        self.assertIn("new_buy_brakes=retained", content)
        rollback_body = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]
        self.assertNotIn('rm -f -- "$pause_path"', rollback_body)
        self.assertIn("ensure_guarded_position_monitoring()", content)
        self.assertIn(
            '"http://127.0.0.1:8200/api/autotrade/start"',
            content,
        )
        self.assertIn('"http://127.0.0.1:8200/api/gateway/status"', content)
        self.assertIn(
            'if gateway.get("durable_buy_brake_engaged") is not True:',
            content,
        )
        self.assertLess(
            content.index("ensure_guarded_position_monitoring >>"),
            content.index("verify-anomaly-v2"),
        )
        self.assertLess(
            content.index("verify-anomaly-v2"),
            content.index("verify-automatic-premarket"),
        )
        self.assertLess(
            content.index("verify-automatic-premarket"),
            content.index("paused-live-audit"),
        )
        self.assertLess(
            content.index("paused-live-audit"),
            content.index("aws_deploy_verified"),
        )

    def test_default_output_is_compact_and_detailed_output_goes_to_logs(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('>"$LOG_PATH" 2>&1', content)
        self.assertIn('>>"$LOG_PATH" 2>&1', content)
        self.assertIn("result=ok backup=", content)


if __name__ == "__main__":
    unittest.main()
