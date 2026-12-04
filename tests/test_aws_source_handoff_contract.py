from __future__ import annotations

import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

from scripts import verify_host_handoff as handoff


ROOT = Path(__file__).resolve().parents[1]


class AwsSourceHandoffContractTests(unittest.TestCase):
    def test_projection_admission_checks_both_authorities_and_source_trees(self) -> None:
        from scripts import aws_public_source_snapshot as snapshot

        bash = 'C:/Program Files/Git/bin/bash.exe' if os.name == 'nt' else shutil.which('bash')
        with TemporaryDirectory() as directory:
            root = Path(directory)
            git = lambda *args: snapshot.run(['git', '-C', str(root), *args])
            git('init', '-q', '-b', 'main')
            git('config', 'user.name', 'Fixture')
            git('config', 'user.email', 'fixture@example.invalid')
            git('config', 'core.autocrlf', 'false')
            (root / 'public-web').mkdir()
            (root / 'public-web/page.txt').write_text('old public')
            (root / 'private.py').write_text('old private')
            (root / 'scripts').mkdir()
            (root / 'scripts/aws_public_source_snapshot.py').write_bytes(
                (ROOT / 'scripts/aws_public_source_snapshot.py').read_bytes())
            git('add', '.')
            git('commit', '-qm', 'baseline')
            baseline = git('rev-parse', 'HEAD')
            (root / 'public-web/page.txt').write_text('approved public')
            (root / 'private.py').write_text('new private')
            git('commit', '-qam', 'approved main')
            approved = git('rev-parse', 'HEAD')
            bundle = root / 'main.bundle'
            git('bundle', 'create', str(bundle), 'main')
            prepared = root / 'tmp/public-ui-source-fixture/apply'
            prepared.mkdir(parents=True)
            proof = snapshot.prepare_source(root, bundle, 'refs/heads/main', approved,
                baseline, prepared, public_projection=True)
            revision = proof['effective_commit']
            self.assertNotEqual(revision, approved)
            self.assertNotEqual(subprocess.run(['git', '-C', str(root), 'cat-file', '-e', revision],
                                               capture_output=True).returncode, 0)
            snapshot.verify_runtime_projection(root, revision, approved)

            store = ['git', f'--git-dir={proof["git_dir"]}', '-c', 'user.name=Fixture',
                     '-c', 'user.email=fixture@example.invalid']
            tree = snapshot.run(store + ['show', '-s', '--format=%T', revision])
            def commit(tree, message, parent=baseline):
                return snapshot.run(store + ['commit-tree', tree, '-p', parent], data=message + '\n')
            unrelated = commit(tree, 'unrelated authority')
            invalid = [
                ('unknown', commit(tree, 'ordinary unrelated commit')),
                ('unparseable', commit(tree, f'Public projection of {approved[:9]}; private runtime retained at {baseline}')),
                ('missing authority', commit(tree, f'Public projection of {"f" * 40}; private runtime retained at {baseline}')),
                ('approved not ancestor', commit(tree, f'Public projection of {unrelated}; private runtime retained at {baseline}')),
                ('private not ancestor', commit(tree, f'Public projection of {approved}; private runtime retained at {unrelated}', unrelated)),
                ('wrong parent', commit(tree, f'Public projection of {approved}; private runtime retained at {baseline}', approved)),
                ('public mismatch', commit(git('rev-parse', f'{baseline}^{{tree}}'),
                    f'Public projection of {approved}; private runtime retained at {baseline}')),
                ('private mismatch', commit(git('rev-parse', f'{approved}^{{tree}}'),
                    f'Public projection of {approved}; private runtime retained at {baseline}')),
                ('missing projection', 'e' * 40),
            ]
            for name, candidate in invalid:
                with self.subTest(name=name), self.assertRaises(RuntimeError):
                    snapshot.verify_runtime_projection(root, candidate, approved)

            # Exercise both actual shell callers against the isolated object store.
            if bash:
                source = (ROOT / 'scripts/run_aws_source_handoff.sh').read_text()
                start = source.index('for service in "${!current_runtime_revisions[@]}"; do')
                admission = source[start:source.index('\ncheckout_source_preserving_public_data() {', start)]
                deploy = (ROOT / 'scripts/run_aws_deploy_harness.sh').read_text()
                start = deploy.index('source_handoff_runtime_revision_is_acceptable() {')
                predicate = deploy[start:deploy.index('\n}\n', start) + 3]
                script = '''set -euo pipefail
python3() { "$PYTHON_FIXTURE" "$@"; }
declare -A current_runtime_revisions=([morning-pipeline]="$1")
target_commit="$2"
source_handoff_marker_owned=1
deployed_commit="$2"
''' + admission + '\n' + predicate + '''
source_handoff_runtime_revision_is_acceptable "$1" morning-pipeline
if source_handoff_runtime_revision_is_acceptable "$1" trading-api; then exit 98; fi
'''
                result = subprocess.run([bash, '-c', script, 'fixture', revision, approved], cwd=root,
                    env={**os.environ, 'PYTHON_FIXTURE': sys.executable.replace('\\', '/')},
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_closed_caller_pipe_cannot_interrupt_transaction_logging(self) -> None:
        bash = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else shutil.which("bash")
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is unavailable")
        content = (ROOT / "scripts/run_aws_source_handoff.sh").read_text(encoding="utf-8")
        start = content.index('(umask 077; set -o noclobber; : >"$handoff_dir/source-handoff.log")')
        redirect = content[start:content.index('\ninstall -m 600', start)]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            script = 'set -euo pipefail\nhandoff_dir=.\n' + redirect + '\necho optional-warning >&2\necho completed > result.log\n'
            process = subprocess.Popen([bash, '--noprofile', '--norc', '-c', script], cwd=root,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            process.stdout.close()
            self.assertEqual(process.wait(timeout=15), 0)
            self.assertEqual((root / 'result.log').read_text().strip(), 'completed')
            self.assertIn('optional-warning', (root / 'source-handoff.log').read_text())

    def test_committed_runtime_survives_postcommit_failure_with_exact_marker(self) -> None:
        bash = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else shutil.which("bash")
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is unavailable")
        deploy = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        source = (ROOT / "scripts/run_aws_source_handoff.sh").read_text(encoding="utf-8")
        commit = deploy.split('commit_completed_deployment() {', 1)[1].split('\nretain_source_handoff_marker_for_parent()', 1)[0]
        predicate = source.split('source_runtime_commit_is_recorded() {', 1)[1].split('\nrestore_handoff()', 1)[0]
        cleanup = deploy.split('cleanup() {', 1)[1].split('  prebuild_refs_restored=0', 1)[0]
        with TemporaryDirectory() as directory:
            root = Path(directory); (root / 'tmp').mkdir()
            script = '''set -euo pipefail
PROJECT_ROOT=.
STAMP=fixture
source_handoff_marker_owned=1
source_handoff_previous_commit=previous
deployed_commit=target
KSTOCK_SOURCE_HANDOFF_TOKEN=owned-token
prebuild_tag_restore_marker_path=tmp/marker
LOG_PATH=tmp/deploy.log
deploy_succeeded=0
cleanup_sealed_build_context() { :; }
cleanup_prebuild_image_pins() { :; }
'''+ 'commit_completed_deployment() {' + commit + '\n' + 'source_runtime_commit_is_recorded() {' + predicate + '\n' + 'cleanup() {' + cleanup + '\nexit 99\n}\n' + '''
trap cleanup EXIT
commit_completed_deployment
prebuild_tag_restore_marker=tmp/marker
token=owned-token
current_commit=previous
target_commit=target
source_runtime_commit_is_recorded
token=foreign-token
if source_runtime_commit_is_recorded; then exit 98; fi
exit 7
'''
            result = subprocess.run([bash, '--noprofile', '--norc', '-c', script], cwd=root, capture_output=True, text=True)
            self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
            self.assertIn('status=source_runtime_committed', (root / 'tmp/marker').read_text())
            self.assertIn('deploy_exit=7 source=target succeeded=1', (root / 'tmp/deploy.log').read_text())

    def test_source_transition_and_rollback_preserve_runtime_data(self) -> None:
        bash = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else shutil.which("bash")
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is unavailable")
        content = (ROOT / "scripts/run_aws_source_handoff.sh").read_text(encoding="utf-8")
        start = content.index("checkout_source_preserving_public_data() {")
        function = content[start:content.index("\n}", start) + 2]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args: str) -> str:
                return subprocess.check_output(["git", *args], cwd=root, text=True).strip()
            git("init", "-q", "-b", "main")
            git("config", "user.name", "Fixture")
            git("config", "user.email", "fixture@example.invalid")
            data = root / "public-web/public/data"
            data.mkdir(parents=True)
            (data / "removed.json").write_text("old tracked data", encoding="utf-8")
            (data / "shared.json").write_text("old shared data", encoding="utf-8")
            (root / "removed.py").write_text("old source", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "old")
            old = git("rev-parse", "HEAD")
            (data / "removed.json").unlink()
            (data / "shared.json").write_text("new tracked data", encoding="utf-8")
            (data / "added.json").write_text("new added data", encoding="utf-8")
            (root / "removed.py").unlink()
            (root / "added.py").write_text("new source", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "new")
            new = git("rev-parse", "HEAD")
            git("checkout", "-q", "--detach", old)
            (data / "shared.json").write_text("latest runtime data", encoding="utf-8")
            (data / "added.json").write_text("runtime version of newly tracked path", encoding="utf-8")
            (data / "untracked.json").write_text("runtime only", encoding="utf-8")
            before = {p.name: (p.read_bytes(), p.stat().st_ino) for p in data.iterdir()}
            directory_inode = data.stat().st_ino
            for target, present, absent in ((new, "added.py", "removed.py"), (old, "removed.py", "added.py")):
                result = subprocess.run([bash, "-c", function + '\ncheckout_source_preserving_public_data "$1"', "fixture", target],
                                        cwd=root, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(git("rev-parse", "HEAD"), target)
                self.assertTrue((root / present).is_file())
                self.assertFalse((root / absent).exists())
                self.assertEqual(git("diff", "--name-only", "HEAD", "--", ".", ":(exclude)public-web/public/data"), "")
                self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_ino) for p in data.iterdir()})
                self.assertEqual(directory_inode, data.stat().st_ino)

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

    def test_unhealthy_scheduler_bootstrap_requires_paused_fresh_account_evidence(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        function_start = content.index(
            "authenticated_trading_scheduler_health_is_safe() {"
        )
        function_end = content.index(
            "\ncurrent_runtime_health_is_acceptable() {",
            function_start,
        )
        function_text = content[function_start:function_end]
        self.assertNotIn('time(8, 20)', function_text)
        self.assertIn('fetch("/api/strategy/health")', function_text)
        self.assertIn('fetch("/api/gateway/status")', function_text)
        self.assertIn('fetch("/api/autotrade/control-state")', function_text)
        self.assertIn('strategy.get("new_buys_paused") is True', function_text)
        self.assertIn('control.get("new_buys_paused") is True', function_text)
        self.assertIn('prepared.get("account_queries_complete") is True', function_text)
        self.assertIn('prepared.get("open_orders") == []', function_text)
        self.assertIn('not 0 <= age <= 180', function_text)

    def test_handoff_brakes_before_checkout_and_restores_on_failure(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        pause = content.index('install -m 600 "$handoff_dir/pause-token" "$pause_path"')
        durable = content.index('install -m 600 /dev/null "$durable_brake"')
        source_marker = content.index('"status=source_transition_in_progress"')
        rewrite = content.index("rewrite-env-commit")
        checkout = content.index('git checkout --quiet "$production_branch"', rewrite)
        deploy = content.index("./scripts/run_aws_deploy_harness.sh full")
        privilege_check = content.index("sudo -n -l -- systemctl daemon-reload")
        self.assertLess(privilege_check, source_marker)
        self.assertLess(source_marker, pause)
        self.assertLess(pause, durable)
        self.assertLess(durable, rewrite)
        self.assertLess(rewrite, checkout)
        self.assertLess(checkout, deploy)
        self.assertIn('git checkout --quiet --detach "$current_commit"', content)
        self.assertIn(
            'git update-ref "refs/heads/$production_branch" "$previous_main_commit" "$target_commit"',
            content,
        )
        self.assertIn(
            'git update-ref "refs/heads/$production_branch" "$target_commit" "$previous_main_commit"',
            content,
        )
        self.assertIn("brakes=retained", content)
        self.assertIn("trap restore_handoff EXIT", content)
        self.assertIn("KSTOCK_SOURCE_HANDOFF_TOKEN", content)
        self.assertIn("source_postcheck_failed_target_retained", content)
        self.assertIn("pause_current_new_buys", content)
        self.assertIn("child_deploy_completed=1", content)
        self.assertNotIn("release_scheduler_pause_after_verified_full_failure", content)

    def test_handoff_moves_execution_and_allowlist_commit_pins_transactionally(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'authority_env_path="$PROJECT_ROOT/kiwoom.rest.execution.allowlist.env"',
            content,
        )
        self.assertIn(
            'install -m 600 "$authority_env_path" '
            '"$handoff_dir/kiwoom.rest.execution.allowlist.env"',
            content,
        )
        self.assertIn("--key KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT", content)
        restore = content.index(
            'install -m 600 "$handoff_dir/kiwoom.rest.execution.allowlist.env"'
        )
        checkout = content.index('git checkout --quiet --detach "$current_commit"')
        self.assertLess(restore, checkout)

    def test_handoff_refuses_partial_public_transition(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('"$MODE" != "full" && "$MODE" != "stage-only"', content)
        self.assertNotIn("quick public", content)
        self.assertIn(
            "Source handoff supports only full or stage-only four-service deployment.",
            content,
        )
        self.assertIn(
            "for service in public-api trading-api morning-pipeline trading-scheduler",
            content,
        )

    def test_handoff_verifies_current_and_target_identity(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn("git bundle verify", content)
        self.assertIn("git merge-base --is-ancestor", content)
        self.assertIn(
            'checkout_source_preserving_public_data "$target_commit"',
            content,
        )
        self.assertIn('checkout_source_preserving_public_data "$current_commit"', content)
        self.assertIn('embedded_revision" == "$revision"', content)
        self.assertIn('current_runtime_revisions["$service"]="$revision"', content)
        self.assertIn(
            'git merge-base --is-ancestor "$revision" "$target_commit"',
            content,
        )
        self.assertIn(
            "$service revision is not an ancestor of the target.",
            content,
        )
        self.assertIn('revision" == "$target_commit"', content)
        self.assertIn('embedded_revision" == "$target_commit"', content)
        self.assertIn('health" == "healthy"', content)
        self.assertIn('docker image inspect "$image_id"', content)
        self.assertIn('EXPECTED_TARGET_COMMIT="${option#*=}"', content)
        expected_check = content.index(
            'target_commit" != "$EXPECTED_TARGET_COMMIT"'
        )
        source_transition = content.index('"status=source_transition_in_progress"')
        self.assertLess(expected_check, source_transition)

    def test_stopped_private_recovery_is_narrow_and_keeps_brakes(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("--recover-stopped-private", content)
        self.assertIn(
            '"$MODE" != "stage-only" || "$RESTAGE_OWNED_STAGE_BRAKES" -ne 1',
            content,
        )
        self.assertIn('status" == "exited"', content)
        self.assertIn('revision" == "$configured_private_commit"', content)
        self.assertIn("stopped private services contain mixed revisions", content)
        self.assertIn('docker cp "$container:/opt/kstock/source-commit" -', content)
        self.assertIn(
            "source_handoff=api_buy_pause_deferred reason=trading_api_stopped",
            content,
        )
        self.assertIn("KSTOCK_SOURCE_HANDOFF_ALLOW_STOPPED_PRIVATE_RECOVERY=1", content)

    def test_handoff_adopts_only_owned_durable_brake_without_a_gap(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('ADOPT_DURABLE_BUY_BRAKE=1', content)
        self.assertIn(
            'durable_adoption_marker="$PROJECT_ROOT/tmp/'
            'live_new_buys.paused.source-handoff-owned"',
            content,
        )
        self.assertIn('cmp -s "$durable_brake" "$durable_adoption_marker"', content)
        self.assertIn(
            "grep -q '^kstock-source-handoff-durable-v1:' \"$durable_brake\"",
            content,
        )
        self.assertIn(
            'install -m 600 "$durable_brake" '
            '"$handoff_dir/adopted-durable-buy-brake"',
            content,
        )
        self.assertIn(
            'install -m 600 "$handoff_dir/adopted-durable-buy-brake" '
            '"$durable_brake"',
            content,
        )
        self.assertIn("claim_current_api_buy_pause", content)
        self.assertIn(
            'payload.get("new_buys_paused_reason") != reason', content
        )
        self.assertIn(
            'payload.get("new_buys_paused_updated_by") != source', content
        )
        adoption_gate = content.index(
            'Source handoff refused: durable BUY-brake adoption provenance is invalid.'
        )
        api_claim = content.index(
            "    claim_current_api_buy_pause", adoption_gate
        )
        rewrite = content.index("rewrite-env-commit")
        self.assertLess(adoption_gate, api_claim)
        self.assertLess(api_claim, rewrite)
        self.assertLess(adoption_gate, rewrite)

    def test_degraded_public_scheduler_recovery_is_narrow_and_braked(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            "Degraded public-scheduler recovery requires owned durable "
            "BUY-brake adoption.",
            content,
        )
        self.assertIn('service" == "morning-pipeline"', content)
        self.assertIn('health" == "unhealthy"', content)
        self.assertIn("scripts.run_linux_morning_pipeline", content)
        self.assertIn("0 <= age_seconds <= 180", content)
        self.assertIn(
            'last_pipeline.get("event") in {"startup", "morning", "post_close"}',
            content,
        )
        self.assertIn(
            'last_account_refresh.get("action") in {"failed", "retry_wait"}',
            content,
        )
        self.assertIn(
            "KSTOCK_SOURCE_HANDOFF_ALLOW_DEGRADED_PUBLIC_SCHEDULER=1",
            content,
        )

    def test_trading_scheduler_timeout_false_negative_requires_authenticated_health(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('service" == "trading-scheduler"', content)
        self.assertIn('health" == "unhealthy"', content)
        self.assertIn("for attempt in 1 2; do", content)
        self.assertIn("timeout --kill-after=5s 60s docker exec -i", content)
        self.assertIn("python scripts/check_linux_pipeline_health.py", content)
        self.assertIn("--trading-api-base http://trading-api:8200", content)
        self.assertIn("--durable-buy-brake-path /app/tmp/live_new_buys.paused", content)
        self.assertIn(
            'authenticated_trading_scheduler_health_is_safe "$service" "$container" "$health"',
            content,
        )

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
        self.assertNotIn(
            "Durable BUY-brake adoption is supported only for a full deployment.",
            content,
        )
        staged_postcheck = content.index("staged brake provenance is invalid")
        durable_postcheck = content.index(
            "Source handoff postcheck failed: staged durable BUY brake changed."
        )
        retire_adoption = content.index(
            "retire_owned_adoption_marker \\\n"
            '    "$durable_adoption_marker"'
        )
        self.assertIn('! -L "$durable_adoption_marker"', content)
        self.assertIn('! -L "$durable_brake"', content)
        self.assertIn('cmp -s "$durable_brake" "$durable_adoption_marker"', content)
        self.assertIn("RENAME_NOREPLACE = 1", content)
        self.assertIn("os.path.lexists(retired_path)", content)
        self.assertNotIn('rm -f -- "$durable_adoption_marker"', content)
        self.assertLess(staged_postcheck, retire_adoption)
        self.assertLess(durable_postcheck, retire_adoption)

    def test_stage_only_handoff_can_restage_exact_owned_brakes_without_releasing_them(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("--restage-owned-stage-brakes", content)
        self.assertIn('RESTAGE_OWNED_STAGE_BRAKES=1', content)
        self.assertIn(
            "Owned stage-brake restaging is stage-only and mutually exclusive "
            "with direct adoption.",
            content,
        )
        self.assertIn(
            "Source handoff refused: existing stage-only brake provenance is invalid.",
            content,
        )
        self.assertIn('cmp -s "$pause_path" "$stage_pause_marker"', content)
        self.assertIn(
            "^kstock-stage-only-pause-v1:[0-9a-f]{40}:[0-9]{8}T[0-9]{6}Z$",
            content,
        )
        self.assertIn("restore_retired_durable_adoption_marker", content)
        self.assertIn("upgrade_empty_owned_stage_brake_for_restage", content)
        self.assertIn("exact empty stage-brake handoff evidence is missing", content)
        self.assertIn('current_brake_stat.st_ino != brake_stat.st_ino', content)
        self.assertIn('marker_bytes.split(b":", 2)[1].decode("ascii") != target_commit', content)
        self.assertIn("os.replace(temporary_path, brake_path)", content)
        self.assertIn("source_handoff=empty_stage_brake_upgraded", content)
        restage_block = content.split(
            'if [[ "$RESTAGE_OWNED_STAGE_BRAKES" -eq 1 ]]; then', 2
        )[-1]
        upgrade = restage_block.index("upgrade_empty_owned_stage_brake_for_restage")
        self.assertIn("source_handoff=active_adoption_reused", content)
        self.assertIn(
            'regular_owned(marker_path) and open(marker_path, "rb").read() == brake_bytes',
            content,
        )
        self.assertIn("exact retired durable adoption evidence is missing", content)
        self.assertIn("matching_evidence.sort()", content)
        self.assertIn("root_stat.st_uid not in {0, os.getuid()}", content)
        self.assertIn("os.O_WRONLY | os.O_CREAT | os.O_EXCL", content)
        self.assertIn("os.O_NOFOLLOW", content)
        restore = restage_block.index("restore_retired_durable_adoption_marker")
        rewrite = content.index("rewrite-env-commit")
        self.assertLess(upgrade, restore)
        self.assertLess(restore, rewrite)
        self.assertNotIn("rm -f -- \"$durable_brake\"", content[:rewrite])

    def test_full_handoff_can_resume_only_exact_owned_failure_brakes(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("--resume-owned-full-brakes", content)
        self.assertIn("RESUME_OWNED_FULL_BRAKES=1", content)
        self.assertIn(
            "Owned full-brake resume requires full mode and is mutually exclusive",
            content,
        )
        self.assertIn("upgrade_empty_owned_full_brake_for_resume", content)
        self.assertIn("kstock-deploy-pause-v1:", content)
        self.assertIn("existing full deploy-brake provenance is invalid", content)
        self.assertIn('cmp -s "$pause_path" "$deploy_pause_marker"', content)
        self.assertIn(
            "^kstock-deploy-pause-v1:[0-9a-f]{40}:[0-9]{8}T[0-9]{6}Z$",
            content,
        )
        self.assertIn("full deploy-brake provenance changed during resume", content)
        self.assertIn("exact empty full-brake handoff evidence is missing", content)
        self.assertIn("empty full brake changed during provenance upgrade", content)
        self.assertIn("source_handoff=empty_full_brake_upgraded", content)
        resume_block = content.split(
            'if [[ "$RESUME_OWNED_FULL_BRAKES" -eq 1 ]]; then', 2
        )[-1]
        upgrade = resume_block.index("upgrade_empty_owned_full_brake_for_resume")
        restore = resume_block.index("restore_retired_durable_adoption_marker")
        adoption = resume_block.index("ADOPT_DURABLE_BUY_BRAKE=1")
        rewrite = content.index("rewrite-env-commit")
        self.assertLess(upgrade, restore)
        self.assertLess(restore, adoption)
        self.assertLess(adoption, rewrite)
        self.assertNotIn("rm -f -- \"$durable_brake\"", content[:rewrite])

    def test_handoff_can_execute_from_pinned_descriptors(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("KSTOCK_SOURCE_HANDOFF_PROJECT_ROOT", content)
        self.assertIn("KSTOCK_SOURCE_HANDOFF_BUNDLE_FD", content)
        self.assertIn('resolved_bundle="/proc/$$/fd/', content)
        self.assertIn(
            "Source handoff inherited bundle descriptor is not a regular file.",
            content,
        )

    def test_handoff_holds_deploy_lock_through_child_harness(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        lock = content.index('exec {deploy_lock_fd}>"$deploy_lock_path"')
        inherited = content.index('export KSTOCK_DEPLOY_LOCK_FD="$deploy_lock_fd"')
        deploy = content.index("./scripts/run_aws_deploy_harness.sh full")
        self.assertLess(lock, inherited)
        self.assertLess(inherited, deploy)
        self.assertIn('KSTOCK_DEPLOY_LOCK_FD:-', content)
        self.assertIn(
            "Source handoff refused: inherited deployment lock does not match.",
            content,
        )
        self.assertIn(
            "Source handoff refused: inherited deployment lock is not held.",
            content,
        )
        self.assertNotIn(
            'flock -n "$PROJECT_ROOT/tmp/aws_deploy_harness.lock" -c true',
            content,
        )

    def test_handoff_refuses_unresolved_image_tag_restore_marker(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )

        marker_guard = content.index('[[ ! -e "$prebuild_tag_restore_marker" ]]')
        compose_read = content.index('container="$(docker compose ps -q "$service")"')
        checkout = content.index(
            'git checkout --quiet "$production_branch"',
            content.index("rewrite-env-commit"),
        )
        self.assertLess(marker_guard, compose_read)
        self.assertLess(marker_guard, checkout)

    def test_handoff_holds_runtime_recreation_lock_across_source_transition(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        runtime_lock = content.index("aws_runtime_recreation.lock")
        runtime_export = content.index("KSTOCK_RUNTIME_RECREATION_LOCK_FD")
        env_rewrite = content.index("rewrite-env-commit")
        checkout = content.index(
            'git checkout --quiet "$production_branch"', env_rewrite
        )
        deploy = content.index("./scripts/run_aws_deploy_harness.sh full")
        self.assertLess(runtime_lock, runtime_export)
        self.assertLess(runtime_export, env_rewrite)
        self.assertLess(runtime_export, checkout)
        self.assertLess(runtime_export, deploy)

    def test_handoff_keeps_production_checkout_on_main(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('production_branch="main"', content)
        self.assertIn(
            '[[ "$previous_main_commit" == "$current_commit" ]]',
            content,
        )
        self.assertIn(
            '[[ "$(git symbolic-ref --quiet --short HEAD)" == "$production_branch" ]]',
            content,
        )
        detach = content.index('git checkout --quiet --detach "$current_commit"', content.index("rewrite-env-commit"))
        advance = content.index(
            'git update-ref "refs/heads/$production_branch" "$target_commit" "$previous_main_commit"',
            detach,
        )
        checkout = content.index('git checkout --quiet "$production_branch"', advance)
        self.assertLess(detach, advance)
        self.assertLess(advance, checkout)
        self.assertIn(
            "Source handoff refused: prior service image-tag restoration is unresolved.",
            content,
        )

    @unittest.skipIf(os.name == "nt", "marker fault injection requires Bash")
    def test_parent_clears_only_runtime_restored_child_marker(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        start = content.index("source_marker_runtime_is_safe_to_clear() {")
        function_text = content[start : content.index("\nrestore_handoff()", start)]
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            fixture = root / "source-parent-marker-fixture.sh"
            fixture.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                + function_text
                + "\n"
                + r'''
prebuild_tag_restore_marker="$1"
status="$2"
expected_clear="$3"
token=owned-token
current_commit=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
target_commit=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
printf '%s\n' \
  "status=$status" \
  "token=$token" \
  "previous_commit=$current_commit" \
  "target_commit=$target_commit" >"$prebuild_tag_restore_marker"
if source_marker_runtime_is_safe_to_clear; then
  rm -f -- "$prebuild_tag_restore_marker"
fi
if [[ "$expected_clear" == "1" ]]; then
  [[ ! -e "$prebuild_tag_restore_marker" ]]
else
  [[ -e "$prebuild_tag_restore_marker" ]]
fi
''',
                encoding="utf-8",
            )
            cases = {
                "source_transition_in_progress": "1",
                "source_child_failed_runtime_restored": "1",
                "restore_required": "0",
                "mutation_in_progress": "0",
            }
            for status, expected_clear in cases.items():
                marker = root / f"{status}.marker"
                completed = subprocess.run(
                    ["bash", str(fixture), str(marker), status, expected_clear],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(
                    completed.returncode,
                    0,
                    f"{status}: {completed.stderr or completed.stdout}",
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

    def test_successful_handoff_bounds_git_pack_accumulation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        finalize = content.index("retire_public_research_service.py finalize")
        compact = content.index("-c gc.autoPackLimit=1", finalize)
        success = content.index("handoff_succeeded=1", compact)

        self.assertLess(finalize, compact)
        self.assertLess(compact, success)
        self.assertIn("-c gc.autoDetach=false", content[compact:success])
        self.assertIn("gc --auto", content[compact:success])
        self.assertIn("deployment remains complete", content[compact:success])

    def test_public_source_handoff_prunes_only_exact_kstock_artifacts(self) -> None:
        content = (ROOT / "scripts" / "run_aws_public_source_handoff.py").read_text(
            encoding="utf-8"
        )

        promoted = content.index("status='source_promoted'")
        marker_removed = content.index("marker.unlink();marker_owned=False", promoted)
        cleanup = content.index("prune_kstock_docker_artifacts.py", marker_removed)
        receipt = content.index("write_report(receipt,report)", cleanup)

        self.assertLess(marker_removed, cleanup)
        self.assertLess(cleanup, receipt)
        self.assertIn("'--rollback-keep','1'", content[cleanup:receipt])
        self.assertIn("'--public-source-rollback-keep','1'", content[cleanup:receipt])
        self.assertIn("'status':'ok' if cleanup.returncode==0 else 'warning'", content[cleanup:receipt])


class HostHandoffTests(unittest.TestCase):
    def test_host_probe_separates_browser_from_publisher_and_scopes_shared_docker(self):
        # Exercise the actual host probe without opening a socket or reading host settings.
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "cache").mkdir()
            db = sqlite3.connect(root / "cache/rest_live_orders.sqlite3")
            db.execute("CREATE TABLE rest_pilot_order_intents(status, updated_at)")
            db.close()
            before = root / "pre.json"
            original = root / "original.json"
            before.write_text(json.dumps(dict(
                schema="kstock.private-handoff.v1", phase="pre", engine_state="STOPPED",
                observed_at="2026-12-01T22:55:00+09:00", session_date="2026-12-01",
                account_fingerprint="a" * 64, holdings_count=0, holdings=[], working_orders=[],
                local_pending=[], journal_count=0, journal_updated_at="")))
            original.write_text(json.dumps(dict(sell_only=True, new_buys_paused=True,
                                                new_buys_paused_reason="risk", new_buys_paused_updated_by="operator")))
            observed_ids = []
            statuses = {"pub": "exited", "browser": "running"}
            unit_override = {}

            def run(cmd, **kwargs):
                if cmd[0] == "docker":
                    self.assertEqual(cmd[1:3], ["--host", "unix:///var/run/docker.sock"])
                    if cmd[3] == "ps":
                        eligible = {"label=com.docker.compose.project=kstock": "pub browser",
                                    "label=kstock.public-browser=1": "browser",
                                    "name=^/kstock-public-browser$": "browser"}
                        out = eligible[cmd[-1]]
                    else:
                        self.assertEqual(cmd[3], "inspect")
                        cid = cmd[-1]
                        observed_ids.append(cid)
                        browser = cid == "browser"
                        labels = {"com.docker.compose.project": "kstock",
                                  "com.docker.compose.service": "morning-pipeline"}
                        if browser:
                            labels["kstock.public-browser"] = "1"
                        fields = ["/kstock-public-browser" if browser else "/kstock-morning-pipeline-1",
                                  statuses[cid], "no", labels]
                        out = " ".join(json.dumps(field) for field in fields)
                elif cmd[0] == "systemctl":
                    self.assertEqual(cmd[1], "show")
                    out = f"Id={cmd[2]}\nLoadState=masked\nUnitFileState={unit_override.get(cmd[2], 'masked')}\nActiveState=inactive\nNeedDaemonReload=no"
                else:
                    self.assertEqual(cmd[0], "crontab")
                    return subprocess.CompletedProcess(cmd, 1, "", f"no crontab for {cmd[2]}\n")
                return subprocess.CompletedProcess(cmd, 0, out, "")

            with mock.patch.dict(sys.modules, {"pwd": SimpleNamespace(getpwuid=lambda uid: SimpleNamespace(pw_name="ubuntu"))}), \
                    mock.patch.object(Path, "read_text", return_value="machine"), \
                    mock.patch.object(os, "O_NOFOLLOW", getattr(os, "O_NOFOLLOW", 0), create=True), \
                    mock.patch.object(os, "O_NONBLOCK", getattr(os, "O_NONBLOCK", 0), create=True), \
                    mock.patch.object(os, "fstat", return_value=SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_uid=0)), \
                    mock.patch.object(subprocess, "run", side_effect=run):
                def check():
                    state = handoff.observe("fenced", "machine", str(root), "", str(before), str(original))
                    handoff.verify_fences(state, {"journal_count": 0, "journal_updated_at": ""})
                with self.assertRaisesRegex(ValueError, "public-browser can still"):
                    check()
                statuses["browser"] = "exited"
                unit_override["kstock-staged-activation.timer"] = "disabled"
                with self.assertRaisesRegex(ValueError, "staged-activation.timer"):
                    check()
                unit_override.clear()
                check()
                self.assertEqual(set(observed_ids), {"pub", "browser"})

    def test_reserved_sell_on_last_writer_blocks_reversal_even_if_aws_receipts_match(self):
        receipt = {"journal_count": 0, "journal_updated_at": ""}
        units = {unit: dict(Id=unit, ActiveState="inactive", LoadState="masked",
                            UnitFileState="masked", NeedDaemonReload="no") for unit in handoff.UNITS}
        with self.assertRaisesRegex(ValueError, "reservation"):
            handoff.verify_fences(dict(units=units, containers=[], journal=[1, "later", 1]), receipt)

    def test_guarded_rollback_requires_original_operator_and_post_reconcile_cycle(self):
        now = datetime.now(timezone.utc)
        policy = dict(new_buys_paused=True, sell_only=True, new_buys_paused_reason="risk exit",
                      new_buys_paused_updated_by="operator")
        receipt = dict(observed_at=(now - timedelta(seconds=20)).isoformat(), account_fingerprint="acct")
        control = dict(policy, mode="real", is_engine_active=True, cycle_stalled=False,
                       last_cycle_status="OK", last_cycle_at=(now - timedelta(seconds=5)).isoformat())
        report = dict(control=control, revision="rev", started=(now - timedelta(minutes=1)).isoformat(),
                      gateway=dict(ready=True, account_fingerprint="acct"))
        handoff.verify_protection(report, policy, receipt, "rev")
        with self.assertRaisesRegex(ValueError, "operator pause identity"):
            handoff.verify_protection(dict(report, control=dict(control, new_buys_paused_updated_by="deploy")),
                                      policy, receipt, "rev")
        with self.assertRaisesRegex(ValueError, "after the restored-account"):
            handoff.verify_protection(dict(report, control=dict(control, last_cycle_at=receipt["observed_at"])),
                                      policy, receipt, "rev")


if __name__ == "__main__":
    unittest.main()
