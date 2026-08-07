from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AwsSourceHandoffContractTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "run bash syntax validation on Linux")
    def test_source_handoff_has_valid_bash_syntax(self) -> None:
        result = subprocess.run(
            ["bash", "-n", "scripts/run_aws_source_handoff.sh"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_handoff_brakes_before_checkout_and_restores_on_failure(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        pause = content.index('install -m 600 "$handoff_dir/pause-token" "$pause_path"')
        durable = content.index('install -m 600 /dev/null "$durable_brake"')
        rewrite = content.index("rewrite-env-commit")
        checkout = content.index('git checkout --quiet --detach "$target_commit"')
        deploy = content.index("./scripts/run_aws_deploy_harness.sh full")
        self.assertLess(pause, durable)
        self.assertLess(durable, rewrite)
        self.assertLess(rewrite, checkout)
        self.assertLess(checkout, deploy)
        self.assertIn('git checkout --quiet --detach "$current_commit" || true', content)
        self.assertIn("brakes=retained", content)
        self.assertIn("trap restore_handoff EXIT", content)

    def test_handoff_refuses_partial_public_transition(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('"$MODE" != "full" && "$MODE" != "stage-only"', content)
        self.assertNotIn("quick public", content)
        self.assertIn(
            "Source handoff supports only full or stage-only five-service deployment.",
            content,
        )
        self.assertIn(
            "for service in public-api trading-api morning-pipeline "
            "public-research-scheduler trading-scheduler",
            content,
        )

    def test_handoff_verifies_current_and_target_identity(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn("git bundle verify", content)
        self.assertIn("git merge-base --is-ancestor", content)
        self.assertIn(
            'git diff --quiet "$current_commit" "$target_commit" -- '
            "public-web/public/data",
            content,
        )
        self.assertIn('revision" == "$current_commit"', content)
        self.assertIn('revision" == "$target_commit"', content)

    def test_stage_only_handoff_uses_stage_owned_pause_provenance(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('if [[ "$MODE" == "stage-only" ]]; then', content)
        self.assertIn(
            'pause_marker="$PROJECT_ROOT/tmp/linux_autotrade.paused.stage-only-owned"',
            content,
        )
        self.assertIn('pause_token_prefix="kstock-stage-only-pause-v1"', content)
        self.assertIn('token="$pause_token_prefix:$target_commit:$stamp"', content)
        self.assertIn('! -e "$deploy_pause_marker"', content)
        self.assertIn('! -e "$stage_pause_marker"', content)
        self.assertIn('cmp -s "$pause_path" "$stage_pause_marker"', content)
        self.assertIn("staged brake provenance is invalid", content)

    def test_handoff_holds_deploy_lock_through_child_harness(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        lock = content.index('exec {deploy_lock_fd}>"$deploy_lock_path"')
        inherited = content.index('export KSTOCK_DEPLOY_LOCK_FD="$deploy_lock_fd"')
        deploy = content.index("./scripts/run_aws_deploy_harness.sh full")
        self.assertLess(lock, inherited)
        self.assertLess(inherited, deploy)
        self.assertNotIn(
            'flock -n "$PROJECT_ROOT/tmp/aws_deploy_harness.lock" -c true',
            content,
        )

    def test_deploy_harness_releases_owned_transition_pause(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('if [[ -e "$pause_path" ]]; then', content)
        self.assertIn('if ! transient_pause_owned_by_deploy; then', content)
        transition_check = content.index("! transient_pause_owned_by_deploy")
        release = content.index("release_transient_deploy_pause >>")
        self.assertLess(transition_check, release)


if __name__ == "__main__":
    unittest.main()
