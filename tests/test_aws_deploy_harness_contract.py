from __future__ import annotations

import os
import unittest
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.deploy_pause_provenance import (
    activation_receipt_matches,
    pause_is_owned,
    release_owned_pause,
    write_activation_receipt_atomic,
)


ROOT = Path(__file__).resolve().parents[1]


class AwsDeployHarnessContractTests(unittest.TestCase):
    def test_deploy_harness_has_valid_bash_syntax(self) -> None:
        result = subprocess.run(
            ["bash", "-n", "scripts/run_aws_deploy_harness.sh"],
            capture_output=True,
            text=True,
            check=False,
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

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

    def test_stage_only_is_a_private_non_activation_mode(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('elif [[ "$MODE" == "stage-only" ]]', content)
        self.assertIn('stage_only=1', content)
        self.assertIn('SCOPE="private"', content)
        self.assertIn('if [[ "$stage_only" -eq 0 ]]; then', content)
        self.assertIn("verify_stage_only_runtime", content)

    def test_stage_only_installs_durable_premarket_activation_timer(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        stage_success = content.split('if [[ "$stage_only" -eq 1 ]]; then', 2)[2]
        verify_index = stage_success.index("verify_stage_only_runtime")
        timer_index = stage_success.index("install_staged_activation_timer")
        success_index = stage_success.index("result=staged")
        self.assertLess(verify_index, timer_index)
        self.assertLess(timer_index, success_index)
        self.assertIn("systemctl enable --now kstock-staged-activation.timer", content)

        service = (
            ROOT / "deployment" / "systemd" / "kstock-staged-activation.service"
        ).read_text(encoding="utf-8")
        timer = (
            ROOT / "deployment" / "systemd" / "kstock-staged-activation.timer"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "ConditionPathExists=|/home/ubuntu/Kstock/tmp/linux_autotrade.paused.stage-only-owned",
            service,
        )
        self.assertIn(
            "ConditionPathExists=|/home/ubuntu/Kstock/tmp/staged_activation.in-progress.json",
            service,
        )
        self.assertIn("TimeoutStartSec=1h", service)
        self.assertIn("User=ubuntu", service)
        self.assertIn("Persistent=false", timer)
        self.assertIn("08:30:00 Asia/Seoul", timer)
        self.assertIn("08:38:00 Asia/Seoul", timer)
        self.assertIn("08:50:00 Asia/Seoul", timer)
        self.assertIn('orders_submitted=0', content)
        self.assertIn('engine_active=false', content)
        self.assertIn('brakes=retained', content)

        stage_success = content.index('result=staged')
        self.assertLess(stage_success, content.index("ensure_guarded_position_monitoring >>"))
        self.assertLess(stage_success, content.index("verify-automatic-premarket"))
        self.assertLess(stage_success, content.index("set_current_new_buys_pause false"))

    def test_stage_recovery_defers_unavailable_old_api_only_behind_owned_file_brakes(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        stage_body = content.split('if [[ "$stage_only" -eq 1 ]]; then', 1)[1].split(
            '\n  fi\n  capture_previous_private_runtime', 1
        )[0]

        self.assertLess(
            stage_body.index('engage_file_brake "$durable_buy_brake_path"'),
            stage_body.index("claim_stage_only_pause"),
        )
        self.assertLess(
            stage_body.index("claim_stage_only_pause"),
            stage_body.index("if ! pause_owned_by_stage_only"),
        )
        self.assertLess(
            stage_body.index("if ! pause_owned_by_stage_only"),
            stage_body.index("if set_current_new_buys_pause true aws_deploy_stage_only"),
        )
        self.assertIn(
            "api_new_buy_pause=deferred_until_new_trading_api",
            stage_body,
        )
        post_activate = content.index(
            "set_current_new_buys_pause true aws_deploy_postactivate"
        )
        self.assertLess(
            post_activate,
            content.index("docker compose up -d --no-build --wait trading-scheduler"),
        )

    def test_stage_only_pause_provenance_never_claims_manual_pause(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("linux_autotrade.paused.stage-only-owned", content)
        self.assertIn("claim_stage_only_pause", content)
        self.assertIn("pause_owned_by_stage_only", content)
        self.assertIn("release_stage_owned_pause", content)
        self.assertIn("claim_transient_deploy_pause", content)
        self.assertIn("release_transient_deploy_pause", content)
        self.assertIn('if [[ -e "$pause_path" ]]; then', content)
        self.assertIn('stage_owned_pause_at_start=1', content)
        self.assertIn('scheduler_pause=manual-retained', content)

        claim_body = content.split("claim_stage_only_pause() {", 1)[1].split(
            "\n}", 1
        )[0]
        self.assertLess(
            claim_body.index('if [[ -e "$pause_path" ]]'),
            claim_body.index('stage-only-pause-v1:'),
        )

    def test_quick_private_releases_only_auto_owned_pause_after_all_gates(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        release = content.index("release_stage_owned_pause >>")
        self.assertGreater(release, content.index("paused-live-audit"))
        self.assertGreater(release, content.index("aws_deploy_verified"))
        self.assertGreater(release, content.index("durable BUY brake release"))
        self.assertIn('"$stage_owned_pause_at_start" -eq 1', content)
        self.assertIn('[[ "$MODE" == "quick" ]]', content)
        self.assertIn('[[ "$SCOPE" == "private" ]]', content)
        self.assertIn("Monday 08:30", content)

    def test_activate_staged_revalidates_without_build_or_container_replacement(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('elif [[ "$MODE" == "activate-staged" ]]', content)
        self.assertIn('activate_staged=1', content)
        self.assertIn(
            'if [[ "$activate_staged" -eq 0 ]]; then\n'
            '  # Live entry is fenced before any image build',
            content,
        )
        activate_body = content.split('if [[ "$activate_staged" -eq 1 ]]; then', 1)[
            1
        ].split('\nfi\n\nif [[ "$private_scope"', 1)[0]
        self.assertNotIn("docker compose build", activate_body)
        self.assertNotIn("docker compose up", activate_body)
        self.assertIn("verify_stage_only_runtime 0", activate_body)
        self.assertIn("today_real_trade_check.py", activate_body)
        self.assertIn("activate-staged-provenance-missing", activate_body)
        self.assertIn(
            "result=already-activated action=no-op brakes=verified-released",
            activate_body,
        )
        self.assertIn("verify_activation_brakes_released", activate_body)
        receipt_check = activate_body.index("activation_receipt_matches_current")
        self.assertLess(
            receipt_check,
            activate_body.index(
                'engage_file_brake "$durable_buy_brake_path"', receipt_check
            ),
        )
        provenance_check = activate_body.index("if ! pause_owned_by_stage_only")
        self.assertLess(
            provenance_check,
            activate_body.index(
                'engage_file_brake "$durable_buy_brake_path"', provenance_check
            ),
        )
        self.assertIn(
            "activation_trading_container_id activation_scheduler_container_id",
            activate_body,
        )
        self.assertIn(
            '"$activation_trading_container_id" "$activation_scheduler_container_id"',
            activate_body,
        )

    def test_deploy_is_exclusive_and_activation_rechecks_captured_container_ids(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("aws_deploy_harness.lock", content)
        self.assertIn('flock -n "$deploy_lock_fd"', content)
        self.assertLess(
            content.index('flock -n "$deploy_lock_fd"'),
            content.index("manage_kiwoom_credentials.py verify"),
        )
        self.assertIn("private_container_ids_unchanged()", content)
        self.assertGreaterEqual(
            content.count(
                'private_container_ids_unchanged \\\n'
                '      "$activation_trading_container_id" "$activation_scheduler_container_id"'
            ),
            2,
        )

    def test_activate_staged_release_order_is_timer_safe(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        activation_release = content.index("arm_activation_guard >>")
        durable_release = content.index(
            'sudo rm -- "$durable_buy_brake_path"', activation_release
        )
        scheduler_release = content.index(
            "release_stage_owned_pause >>", durable_release
        )
        receipt_write = content.index(
            "write_current_activation_receipt", scheduler_release
        )
        api_release = content.index(
            "set_current_new_buys_pause false aws_deploy_verified", receipt_write
        )
        guard_clear = content.index("clear_activation_guard", api_release)

        self.assertLess(activation_release, durable_release)
        self.assertLess(durable_release, scheduler_release)
        self.assertLess(scheduler_release, receipt_write)
        self.assertLess(receipt_write, api_release)
        self.assertLess(api_release, guard_clear)
        self.assertIn('if pause_owned_by_stage_only; then', content)
        self.assertIn('if ! pause_owned_by_stage_only; then', content)

    def test_activation_interruption_relocks_and_retries_full_validation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        cleanup_body = content.split("cleanup() {", 1)[1].split(
            "\n}\ntrap cleanup EXIT", 1
        )[0]

        self.assertIn("staged_activation.in-progress.json", content)
        self.assertIn("activation_guard=recovered action=full-revalidation", content)
        self.assertIn('rm -f -- "$activation_receipt_path"', cleanup_body)
        self.assertIn("claim_stage_only_pause", cleanup_body)
        self.assertIn("set_current_new_buys_pause true aws_deploy_failure", cleanup_body)
        self.assertIn("trap 'exit 130' HUP INT TERM", content)

    def test_normal_private_pause_release_rechecks_exact_ownership(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        release_body = content.split("release_transient_deploy_pause() {", 1)[
            1
        ].split("\n}", 1)[0]
        self.assertIn("deploy_pause_provenance.py release", release_body)
        self.assertIn("scheduler_pause=manual-retained", release_body)

    def test_manual_pause_replacement_is_retained_by_executable_release(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            pause_path = root / "linux_autotrade.paused"
            marker_path = root / "linux_autotrade.paused.deploy-owned"
            token = "kstock-deploy-pause-v1:abc:20260803T083000Z\n"
            pause_path.write_text(token, encoding="utf-8")
            marker_path.write_text(token, encoding="utf-8")
            self.assertTrue(
                pause_is_owned(
                    pause_path=pause_path,
                    marker_path=marker_path,
                    prefix="kstock-deploy-pause-v1:",
                )
            )

            pause_path.write_text("operator-manual-pause\n", encoding="utf-8")
            result = release_owned_pause(
                pause_path=pause_path,
                marker_path=marker_path,
                prefix="kstock-deploy-pause-v1:",
            )

            self.assertEqual(result, "manual-retained")
            self.assertTrue(pause_path.is_file())
            self.assertEqual(
                pause_path.read_text(encoding="utf-8"),
                "operator-manual-pause\n",
            )

    def test_exact_owned_pause_is_released_by_executable_release(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            pause_path = root / "linux_autotrade.paused"
            marker_path = root / "linux_autotrade.paused.stage-only-owned"
            token = "kstock-stage-only-pause-v1:abc:20260803T083000Z\n"
            pause_path.write_text(token, encoding="utf-8")
            marker_path.write_text(token, encoding="utf-8")

            result = release_owned_pause(
                pause_path=pause_path,
                marker_path=marker_path,
                prefix="kstock-stage-only-pause-v1:",
            )

            self.assertEqual(result, "released")
            self.assertFalse(pause_path.exists())
            self.assertFalse(marker_path.exists())

    def test_pause_replacement_during_atomic_claim_is_never_deleted(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            pause_path = root / "linux_autotrade.paused"
            marker_path = root / "linux_autotrade.paused.stage-only-owned"
            token = "kstock-stage-only-pause-v1:abc:20260803T083000Z\n"
            pause_path.write_text(token, encoding="utf-8")
            marker_path.write_text(token, encoding="utf-8")
            real_rename = os.rename
            replaced = False

            def replace_before_claim(source, destination):
                nonlocal replaced
                if Path(source) == pause_path and not replaced:
                    pause_path.write_text("operator-manual-pause\n", encoding="utf-8")
                    replaced = True
                return real_rename(source, destination)

            with patch(
                "scripts.deploy_pause_provenance.os.rename",
                side_effect=replace_before_claim,
            ):
                result = release_owned_pause(
                    pause_path=pause_path,
                    marker_path=marker_path,
                    prefix="kstock-stage-only-pause-v1:",
                )

            self.assertEqual(result, "manual-retained")
            self.assertEqual(
                pause_path.read_text(encoding="utf-8"),
                "operator-manual-pause\n",
            )
            self.assertTrue(marker_path.is_file())

    def test_timer_partial_install_has_explicit_rollback(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        rollback_body = content.split(
            "rollback_staged_activation_timer_install() {", 1
        )[1].split("\n}", 1)[0]
        install_body = content.split("install_staged_activation_timer() {", 1)[
            1
        ].split("\n}", 1)[0]

        self.assertIn(
            "systemctl disable --now kstock-staged-activation.timer",
            rollback_body,
        )
        self.assertIn("kstock-staged-activation.service", rollback_body)
        self.assertIn("kstock-staged-activation.timer", rollback_body)
        self.assertIn("systemctl daemon-reload", rollback_body)
        self.assertIn("rollback_staged_activation_timer_install", install_body)

    def test_activation_failure_retains_all_brakes_and_stage_rollback_skips_account(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        cleanup_body = content.split("cleanup() {", 1)[1].split(
            "\n}\ntrap cleanup EXIT", 1
        )[0]
        self.assertIn('engage_file_brake "$durable_buy_brake_path"', cleanup_body)
        self.assertIn('engage_file_brake "$pause_path"', cleanup_body)
        self.assertIn("set_current_new_buys_pause true aws_deploy_failure", cleanup_body)

        rollback_body = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]
        self.assertIn('if [[ "$stage_only" -eq 0 ]]; then', rollback_body)
        self.assertIn("today_real_trade_check.py", rollback_body)
        self.assertIn("local rollback_commit", rollback_body)
        self.assertIn('"$backup_path/trading-api.commit"', rollback_body)
        self.assertIn('[[ "$rollback_commit" =~ ^[0-9a-f]{40}$ ]]', rollback_body)
        self.assertIn('"rollback_commit=$rollback_commit"', rollback_body)
        self.assertNotIn("$old_commit", rollback_body)

    def test_verified_stage_clears_only_the_stale_rollback_marker(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        stage_success = content.split('if [[ "$stage_only" -eq 1 ]]; then', 2)[2]
        verify_index = stage_success.index("verify_stage_only_runtime")
        clear_index = stage_success.index(
            'rm -f -- "$PROJECT_ROOT/tmp/private_runtime_rollback.required"'
        )
        result_index = stage_success.index("result=staged")

        self.assertLess(verify_index, clear_index)
        self.assertLess(clear_index, result_index)

    def test_activation_receipt_is_atomic_and_bound_to_both_containers(self) -> None:
        with TemporaryDirectory() as temporary:
            receipt_path = Path(temporary) / "staged_activation.receipt.json"
            write_activation_receipt_atomic(
                receipt_path=receipt_path,
                commit="abc123",
                trading_container_id="trading-1",
                scheduler_container_id="scheduler-1",
            )

            self.assertTrue(
                activation_receipt_matches(
                    receipt_path=receipt_path,
                    commit="abc123",
                    trading_container_id="trading-1",
                    scheduler_container_id="scheduler-1",
                )
            )
            self.assertFalse(
                activation_receipt_matches(
                    receipt_path=receipt_path,
                    commit="abc123",
                    trading_container_id="trading-2",
                    scheduler_container_id="scheduler-1",
                )
            )
            self.assertFalse(
                activation_receipt_matches(
                    receipt_path=receipt_path,
                    commit="different",
                    trading_container_id="trading-1",
                    scheduler_container_id="scheduler-1",
                )
            )
            self.assertEqual(list(receipt_path.parent.glob(f".{receipt_path.name}.*")), [])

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
