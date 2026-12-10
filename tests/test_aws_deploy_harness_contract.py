from __future__ import annotations

import os
import copy
import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.deploy_pause_provenance import (
    activation_receipt_matches,
    pause_is_owned,
    release_owned_pause,
    write_activation_receipt_atomic,
)
from scripts import kstock_memory_pool as memory_pool


ROOT = Path(__file__).resolve().parents[1]


class AwsDeployHarnessContractTests(unittest.TestCase):
    def test_guarded_scheduler_restart_waits_for_health_and_preserves_pause_on_failure(self) -> None:
        git = shutil.which("git")
        bash = str(Path(git).parents[1] / "bin/bash.exe") if os.name == "nt" and git else shutil.which("bash")
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is required for scheduler restart fault injection")
        content = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        function = "start_staged_guarded_position_monitoring() {" + content.split(
            "start_staged_guarded_position_monitoring() {", 1
        )[1].split("\n}\n\nstaged_runtime_has_live_work()", 1)[0] + "\n}\n"
        fixture = r'''
pause_owned_by_stage_only() { return 0; }
release_stage_owned_pause() { echo scheduler_pause=stage-only-released; }
ensure_guarded_position_monitoring() { return 0; }
claim_stage_only_pause() { printf '%s\n' "$1" > pause-restored; }
engage_file_brake() { touch pause-restored; }
docker() {
  case "$*" in
    "compose ps -q trading-scheduler")
      if [[ -f health-completed && "$REPLACE_CONTAINER" == 1 ]]; then echo wrong-id; else echo same-id; fi ;;
    "inspect --format {{.State.Running}} same-id") echo true ;;
    "stop --time 30 same-id") return 0 ;;
    "compose up "*)
      [[ "$*" == *"--no-recreate"* && "$*" == *"--wait --wait-timeout "* ]] || return 8
      [[ -f pause-restored ]] || return 9
      touch health-completed
      return "$HEALTH_EXIT" ;;
    "start same-id") return 0 ;;
    *) return 7 ;;
  esac
}
'''
        for health_exit, replaced, expected_exit in ((0, 0, 0), (1, 0, 1), (0, 1, 1)):
            with self.subTest(health_exit=health_exit, replaced=replaced), TemporaryDirectory() as directory:
                original_token = "kstock-stage-only-pause-v1:" + "a" * 40 + ":20261017T154823Z"
                (Path(directory) / "original-pause").write_text(original_token + "\n", encoding="ascii")
                result = subprocess.run(
                    [bash, "--noprofile", "--norc", "-s"],
                    input=fixture + function + "\nstart_staged_guarded_position_monitoring\n",
                    env=dict(os.environ, HEALTH_EXIT=str(health_exit), REPLACE_CONTAINER=str(replaced), pause_path="original-pause"),
                    cwd=directory, text=True, capture_output=True,
                )
                self.assertEqual(result.returncode, expected_exit, result.stdout + result.stderr)
                self.assertTrue((Path(directory) / "pause-restored").exists())
                self.assertEqual((Path(directory) / "pause-restored").read_text().strip(), original_token)
                self.assertTrue((Path(directory) / "health-completed").exists())

    def test_control_capture_allows_delayed_fresh_state_but_propagates_failure(self) -> None:
        from contextlib import redirect_stdout
        from scripts.recover_aws_failed_handoff import embedded_python
        source = embedded_python((ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8"),
                                 "capture_private_handoff_control_state")
        state = {"engine_state": "STOPPED", "new_buys_paused": True, "is_engine_active": False}

        def delayed_control(url, *, timeout):
            self.assertTrue(url.endswith("/api/autotrade/control-state"))
            if timeout < 35:
                raise TimeoutError("state response delayed during runtime transition")
            self.assertLessEqual(timeout, 90)
            return io.BytesIO(json.dumps({"ok": True, "data": state}).encode())

        output = io.StringIO()
        with patch("urllib.request.urlopen", side_effect=delayed_control), redirect_stdout(output):
            exec(compile(source, "control-capture", "exec"), {})
        self.assertEqual(json.loads(output.getvalue()), state)
        with patch("urllib.request.urlopen", side_effect=TimeoutError), \
                self.assertRaises(TimeoutError), redirect_stdout(io.StringIO()):
            exec(compile(source, "control-capture", "exec"), {})

    def test_rejected_account_capture_does_not_read_a_stale_success(self) -> None:
        git = shutil.which("git")
        bash = str(Path(git).parents[1] / "bin/bash.exe") if os.name == "nt" and git else shutil.which("bash")
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is required for stale-account receipt fault injection")
        content = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        function = "capture_private_handoff_account_prepare() {" + content.split(
            "capture_private_handoff_account_prepare() {", 1
        )[1].split("\n}\n\naccount_prepare_report_ready()", 1)[0] + "\n}\n"
        start = '  if ! capture_private_handoff_account_prepare "$activation_trading_container_id" "$prepare_log"'
        gate = start + content.split(start, 1)[1].split("\n  fi", 1)[0] + "\n  fi\n"
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            report = folder / "stale-success.json"
            report.write_text('{"endpoint_checks":[{"ok":true}]}')
            parsed = folder / "stale-parsed"
            script = function + '''
account_prepare_report_ready() { touch "$PARSED_ACCOUNT_REPORT"; return 0; }
retain_guarded_position_monitoring_after_gate_failure() { :; }
activation_trading_container_id=missing-container
prepare_log="$STALE_ACCOUNT_REPORT"
''' + gate
            result = subprocess.run([bash, "-c", script], env=dict(os.environ,
                PARSED_ACCOUNT_REPORT=parsed.as_posix(), STALE_ACCOUNT_REPORT=report.as_posix()),
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertFalse(parsed.exists(), "rejected capture must not authorize stale success")

    def test_transaction_account_capture_uses_broker_auth_without_recommendation_reads(self) -> None:
        from contextlib import redirect_stdout
        from scripts.recover_aws_failed_handoff import embedded_python
        source = embedded_python((ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8"),
                                 "capture_private_handoff_account_prepare")
        responses = [io.StringIO(json.dumps({"ok": True, "data": data}))
                     for data in ({"prepare_completed": True, "order_history": [], "open_orders": []},
                                  {"connected": True, "auth_status": "ready"})]
        output = io.StringIO()
        with patch.dict(os.environ, {"KIWOOM_REST_TRADING_TIMEOUT_SECONDS": "20"}), \
                patch("urllib.request.urlopen", side_effect=responses) as requests, redirect_stdout(output):
            exec(compile(source, "transaction-account-capture", "exec"), {})
        report = json.loads(output.getvalue())
        self.assertEqual([row["name"] for row in report["endpoint_checks"]], ["account_prepare", "account_auth_status"])
        self.assertEqual(report["endpoint_checks"][0]["data"]["order_history"], [])
        self.assertEqual([(call.args[0].method, call.args[0].full_url) for call in requests.call_args_list],
                         [("POST", "http://127.0.0.1:8200/api/account/prepare"),
                          ("GET", "http://127.0.0.1:8200/api/account/auth-status")])
        # A prepare contains several sequential REST reads. Auth status retains
        # its smaller deadline, and no automatic retry duplicates a timed-out POST.
        self.assertGreaterEqual(requests.call_args_list[0].kwargs["timeout"], 11 * 20)
        self.assertLessEqual(requests.call_args_list[0].kwargs["timeout"], 15 * 20)
        self.assertEqual(requests.call_args_list[1].kwargs["timeout"], 60)
        with patch("urllib.request.urlopen", side_effect=TimeoutError) as requests, \
                self.assertRaises(TimeoutError), redirect_stdout(io.StringIO()):
            exec(compile(source, "transaction-account-capture", "exec"), {})
        self.assertEqual(requests.call_count, 1)
        with patch("urllib.request.urlopen", return_value=io.StringIO(json.dumps({"ok": False, "data": {}}))), \
                self.assertRaises(SystemExit), redirect_stdout(io.StringIO()):
            exec(compile(source, "transaction-account-capture", "exec"), {})

    def test_full_publication_refreshes_account_once_before_strict_audit_and_fails_closed(self) -> None:
        git = shutil.which("git")
        bash = str(Path(git).parents[1] / "bin/bash.exe") if os.name == "nt" and git else shutil.which("bash")
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is required for fenced preaudit refresh fault injection")
        content = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        block = content[content.index("  # A release that repairs publication"):]
        block = block.split('\n  if [[ "$activate_staged" -eq 1 ]] \\\n    && ! private_container_ids_unchanged', 1)[0]
        self.assertEqual(block.count("capture_private_handoff_account_prepare"), 1)
        self.assertNotIn("reconcile_private_handoff_order_store", block)
        self.assertNotIn("release_", block)
        fixture = r'''
set -euo pipefail
MODE=full
SCOPE=all
activate_staged=0
runtime_audit_scope=all
audit_args=(audit --require-live-orders)
LOG_DIR=.
LOG_PATH=harness.log
STAMP=20261031T010000Z
pause_path=scheduler.pause
durable_buy_brake_path=buy.pause
activation_trading_container_id=aaaaaaaaaaaa
activation_scheduler_container_id=bbbbbbbbbbbb
identity_checks=0
docker() {
  printf 'publication\n' >>trace
  [[ "$CASE" != publication_failure ]]
}
private_container_ids_unchanged() {
  printf 'identity\n' >>trace
  identity_checks=$((identity_checks + 1))
  [[ "$1" == aaaaaaaaaaaa && "$2" == bbbbbbbbbbbb ]] || return 1
  [[ "$CASE" != identity_before_changed && ! ( "$CASE" == identity_after_changed && "$identity_checks" == 2 ) ]]
}
capture_private_handoff_account_prepare() {
  printf 'prepare\n' >>trace
  [[ "$1" == aaaaaaaaaaaa && "$2" == './kstock-account-preaudit.20261031T010000Z.json' ]] || return 2
  [[ "$CASE" != prepare_failure ]] || return 1
  if [[ "$CASE" == report_not_ready ]]; then
    printf '%s\n' '{"fresh":false}' >"$2"
  else
    printf '%s\n' '{"fresh":true}' >"$2"
  fi
  if [[ "$CASE" == lost_buy_fence_after ]]; then rm -- "$durable_buy_brake_path"; fi
  if [[ "$CASE" == lost_scheduler_fence_after ]]; then rm -- "$pause_path"; fi
}
account_prepare_report_ready() {
  printf 'report-ready\n' >>trace
  local report
  IFS= read -r report <"$1"
  [[ "$report" == '{"fresh":true}' ]]
}
'''
        cases = (
            ("ok", ["publication", "identity", "prepare", "report-ready", "identity", "audit"], 0),
            ("publication_failure", ["publication"], 1),
            ("missing_buy_fence", ["publication"], 1),
            ("missing_scheduler_fence", ["publication"], 1),
            ("identity_before_changed", ["publication", "identity"], 1),
            ("prepare_failure", ["publication", "identity", "prepare"], 1),
            ("report_not_ready", ["publication", "identity", "prepare", "report-ready"], 1),
            ("identity_after_changed", ["publication", "identity", "prepare", "report-ready", "identity"], 1),
            ("lost_buy_fence_after", ["publication", "identity", "prepare", "report-ready"], 1),
            ("lost_scheduler_fence_after", ["publication", "identity", "prepare", "report-ready"], 1),
            ("audit_failure", ["publication", "identity", "prepare", "report-ready", "identity", "audit"], 1),
        )
        for case, expected_trace, expected_exit in cases:
            with self.subTest(case=case), TemporaryDirectory() as directory:
                folder = Path(directory)
                (folder / "scripts").mkdir()
                audit = folder / "scripts/run_real_kstock_harness.sh"
                audit.write_text('#!/bin/sh\nprintf "audit\\n" >>trace\n[ "$CASE" != audit_failure ]\n', encoding="utf-8")
                audit.chmod(0o700)
                for name, missing_case in (("scheduler.pause", "missing_scheduler_fence"), ("buy.pause", "missing_buy_fence")):
                    if case != missing_case:
                        (folder / name).write_text("owned-fence\n", encoding="utf-8")
                # A failed fresh capture must not authorize this stale success.
                report = folder / "kstock-account-preaudit.20261031T010000Z.json"
                report.write_text('{"fresh":true}\n', encoding="utf-8")
                result = subprocess.run([bash, "--noprofile", "--norc", "-s"],
                    input=fixture + block, cwd=folder, text=True, capture_output=True,
                    env=dict(os.environ, CASE=case), check=False)
                self.assertEqual(result.returncode, expected_exit, result.stdout + result.stderr)
                self.assertEqual((folder / "trace").read_text().splitlines(), expected_trace)
                for name, missing_cases in (("scheduler.pause", {"missing_scheduler_fence", "lost_scheduler_fence_after"}),
                                            ("buy.pause", {"missing_buy_fence", "lost_buy_fence_after"})):
                    if case not in missing_cases:
                        self.assertEqual((folder / name).read_text(), "owned-fence\n")
                if case not in {"ok", "publication_failure", "audit_failure"}:
                    self.assertIn("phase=preaudit-account-prepare", result.stderr)
                if case == "audit_failure":
                    self.assertIn("phase=paused-live-audit", result.stderr)

    def test_memory_pool_parent_and_rollback_use_shared_budget_and_captured_limits(self) -> None:
        budget = memory_pool.host_budget("MemTotal: 8388608 kB\n")
        self.assertEqual(budget, (8 * 1024 - 1024) // 2 * memory_pool.MIB)
        budget = 4096 * memory_pool.MIB
        services = {name: {"cgroup_parent": "kstock.slice", "mem_limit": str(budget),
                    "memswap_limit": str(budget), "oom_score_adj": 500 if name == "morning-pipeline" else -500}
                    for name in memory_pool.SERVICES}
        self.assertTrue(memory_pool.verify_plan({"services": services}, budget))
        services["trading-scheduler"]["mem_limit"] = str(budget // 8)
        with self.assertRaisesRegex(RuntimeError, "shared host budget"):
            memory_pool.verify_plan({"services": services}, budget)
        services["trading-scheduler"]["cgroup_parent"] = "wrong.slice"
        with self.assertRaisesRegex(RuntimeError, "unreviewed cgroup parent"):
            memory_pool.verify_plan({"services": services}, budget)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "memory.max").write_text(str(budget))
            (root / "memory.swap.max").write_text("0")
            (root / "memory.current").write_text("100")
            (root / "memory.events").write_text("oom 4\noom_kill 3\n")
            self.assertEqual(memory_pool.read_parent(root, budget)["events"]["oom_kill"], 3)
            (root / "memory.max").write_text(str(budget - memory_pool.MIB))
            with self.assertRaisesRegex(RuntimeError, "parent memory.max"):
                memory_pool.read_parent(root, budget)
            config = {"services": {"trading-scheduler": {"image": "current", "environment": {
                      "sentinel": "target", "KIWOOM_REST_TRADING_COMMIT_HASH": "b" * 40}, "env_file": ["target.env"],
                      "cgroup_parent": "kstock.slice", "mem_limit": budget}}}
            (root / "rollback-base.compose.json").write_text(json.dumps(config))
            prior = {"Memory": 8 * 1024 * memory_pool.MIB, "MemorySwap": 16 * 1024 * memory_pool.MIB,
                     "CgroupParent": "", "OomScoreAdj": 0, "MemoryReservation": 0}
            captured_env = {"sentinel": "preserve", "KIWOOM_REST_TRADING_COMMIT_HASH": "a" * 40}
            (root / "trading-scheduler.inspect.json").write_text(json.dumps([{"HostConfig": prior,
                "Config": {"Env": [key + "=" + value for key, value in captured_env.items()]}}]))
            memory_pool.seal_rollback(root)
            restored = json.loads((root / "rollback-base.compose.json").read_text())["services"]["trading-scheduler"]
            self.assertEqual(restored["mem_limit"], prior["Memory"])
            self.assertEqual(restored["cgroup_parent"], "")
            self.assertEqual(restored["environment"], captured_env)
            self.assertNotIn("env_file", restored)
            (root / ".env").write_bytes(b'OTHER=preserve\r\nCOMPOSE_FILE=base:external\r\n')
            memory_pool.seal_rollback(root, root)
            previous = json.loads((root / "previous-compose-selection.json").read_text())
            memory_pool.write_compose_selection(root, "base:external:pool")
            self.assertIn(b'OTHER=preserve\r\n', (root / ".env").read_bytes())
            memory_pool.write_compose_selection(root, previous["dot_env"])
            self.assertEqual(memory_pool.compose_selection(root), "base:external")
            memory_pool.write_compose_selection(root, None)
            (root / "runtime.env").write_text("COMPOSE_FILE=base:runtime\n")
            memory_pool.seal_rollback(root, root)
            memory_pool.write_compose_selection(root, "base:runtime:pool")
            output = io.StringIO()
            from contextlib import redirect_stdout
            with patch.object(sys, "argv", ["memory", "--project-root", str(root), "--restore-selection", str(root)]), redirect_stdout(output):
                self.assertEqual(memory_pool.main(), 0)
            self.assertEqual(output.getvalue().strip(), "base:runtime")
            self.assertIsNone(memory_pool.compose_selection(root))

    def test_memory_pool_configured_size_preserves_os_reserve_and_child_consistency(self) -> None:
        budget = 4096 * memory_pool.MIB
        self.assertEqual(memory_pool.host_budget("MemTotal: 8388608 kB\n", budget), budget)
        config = {"services": {name: {"cgroup_parent": "kstock.slice", "mem_limit": budget,
                  "memswap_limit": budget, "oom_score_adj": 500 if name == "morning-pipeline" else -500}
                  for name in memory_pool.SERVICES}}
        self.assertTrue(memory_pool.verify_plan(config))
        for key, value in (("mem_limit", budget - memory_pool.MIB), ("mem_limit", None),
                           ("memswap_limit", budget + memory_pool.MIB), ("memswap_limit", None),
                           ("cgroup_parent", None)):
            with self.subTest(key=key, value=value):
                changed = json.loads(json.dumps(config))
                settings = changed["services"]["trading-scheduler"]
                if value is None:
                    settings.pop(key)
                else:
                    settings[key] = value
                with self.assertRaisesRegex(RuntimeError, "shared host budget"):
                    memory_pool.verify_plan(changed)
        for value in (0, -memory_pool.MIB):
            with self.subTest(budget=value), self.assertRaisesRegex(RuntimeError, "must be positive"):
                memory_pool.verify_plan(config, value)
        # A configured pool still must leave at least 1 GiB outside its parent.
        with patch.object(memory_pool, "command", return_value=json.dumps(config)), \
             patch.object(memory_pool.Path, "read_text", return_value="MemTotal: 5241856 kB\n"), \
             patch.object(memory_pool, "read_parent") as parent:
            with self.assertRaisesRegex(RuntimeError, "OS reserve"):
                memory_pool.check(ROOT)
            parent.assert_not_called()

    @patch.dict(os.environ, {"KSTOCK_DEPLOY_REQUIRE_MEMORY_POOL": "0"})
    def test_memory_pool_unselected_path_does_not_apply_pool_budget_policy(self) -> None:
        config = {"services": {"public-api": {"mem_limit": 8 * 1024 * memory_pool.MIB}}}
        with patch.object(memory_pool, "command", side_effect=[json.dumps(config), ""]), \
             patch.object(memory_pool.Path, "read_text", side_effect=AssertionError("No pool host-budget read")):
            self.assertEqual(memory_pool.check(ROOT), {"requested": False, "pool_runtime_verified": False})

    def test_memory_pool_rollback_inspection_uses_captured_project(self) -> None:
        git = shutil.which("git")
        bash = (str(Path(git).parents[1] / "bin" / "bash.exe")
                if os.name == "nt" and git else shutil.which("bash"))
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is required for rollback selector fault injection")
        content = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        block = '  if ! python3 scripts/kstock_memory_pool.py --restore-selection' + content.split(
            '  if ! python3 scripts/kstock_memory_pool.py --restore-selection', 1
        )[1].split('  # The previous source may predate', 1)[0]
        for restore_exit in (0, 1):
            with self.subTest(restore_exit=restore_exit):
                result = subprocess.run(
                    [bash, "--noprofile", "--norc", "-s"],
                    input='COMPOSE_FILE=another-project:incoming-pool\n'
                          'backup_path=/captured\nrollback_override_path=/captured/images.yaml\n'
                          'rollback_failures=()\n'
                          f'python3() {{ echo base:previous-runtime; return {restore_exit}; }}\n'
                          + block + '\nprintf "%s\\n" "$COMPOSE_FILE" "${#rollback_failures[@]}"\n',
                    text=True, capture_output=True, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), [
                    "/captured/rollback-base.compose.json:/captured/images.yaml", str(restore_exit)
                ])

    @patch.dict(os.environ, {"KSTOCK_DEPLOY_REQUIRE_MEMORY_POOL": "0"})
    def test_memory_pool_checks_new_oom_without_rejecting_historical_counts(self) -> None:
        budget = memory_pool.host_budget("MemTotal: 8388608 kB\n")
        config = {"services": {name: {"cgroup_parent": "kstock.slice", "mem_limit": budget,
                  "memswap_limit": budget, "oom_score_adj": 500 if name == "morning-pipeline" else -500}
                  for name in memory_pool.SERVICES}}
        before = {"requested": True, "parent": {"events": {"oom": 4, "oom_kill": 3}}}
        with patch.object(memory_pool, "command", side_effect=[json.dumps(config), json.dumps({"CgroupDriver":"systemd","CgroupVersion":"2"})]), \
             patch.object(memory_pool.Path, "read_text", return_value="MemTotal: 8388608 kB\n"), \
             patch.object(memory_pool, "read_parent", return_value={"events":{"oom":4,"oom_kill":3}}):
            self.assertEqual(memory_pool.check(ROOT, before=before)["event_delta"]["oom"], 0)
        with patch.object(memory_pool, "command", side_effect=[json.dumps(config), json.dumps({"CgroupDriver":"systemd","CgroupVersion":"2"})]), \
             patch.object(memory_pool.Path, "read_text", return_value="MemTotal: 8388608 kB\n"), \
             patch.object(memory_pool, "read_parent", return_value={"events":{"oom":5,"oom_kill":4}}):
            with self.assertRaisesRegex(RuntimeError, "new parent memory OOM"):
                memory_pool.check(ROOT, before=before)
        with patch.object(memory_pool, "command", return_value=json.dumps({"services":{}})), \
             patch.object(memory_pool.Path, "read_text", return_value="MemTotal: 8388608 kB\n"):
            with self.assertRaisesRegex(RuntimeError, "pool disappeared"):
                memory_pool.check(ROOT, before=before)
        with patch.dict(os.environ, {"KSTOCK_DEPLOY_REQUIRE_MEMORY_POOL": "1"}), \
             patch.object(memory_pool, "command", return_value=json.dumps({"services":{}})), \
             patch.object(memory_pool.Path, "read_text", return_value="MemTotal: 8388608 kB\n"):
            with self.assertRaisesRegex(RuntimeError, "requires the shared memory pool"):
                memory_pool.check(ROOT)
        with patch.object(memory_pool, "command", return_value=json.dumps({"services":{}})), \
             patch.object(memory_pool.Path, "read_text", return_value="MemTotal: 8388608 kB\n"):
            with self.assertRaisesRegex(RuntimeError, "requires the shared memory pool"):
                memory_pool.check(ROOT, require_pool=True)
        with patch.object(memory_pool, "command", side_effect=[json.dumps(config), json.dumps({"CgroupDriver":"systemd","CgroupVersion":"2"})]), \
             patch.object(memory_pool.Path, "read_text", return_value="MemTotal: 8388608 kB\n"), \
             patch.object(memory_pool, "read_parent", return_value={"events":{"oom":0,"oom_kill":0}}):
            with self.assertRaisesRegex(RuntimeError, "counters reset"):
                memory_pool.check(ROOT, before=before)

    def test_memory_pool_runtime_accepts_compose_omitted_zero_oom_score(self) -> None:
        budget = 4096 * memory_pool.MIB
        scores = {"public-api": 0, "trading-api": -500, "morning-pipeline": 500, "trading-scheduler": -250}
        services = {}
        for name in memory_pool.SERVICES:
            services[name] = {"cgroup_parent": "kstock.slice", "mem_limit": budget, "memswap_limit": budget}
            if scores[name]:
                services[name]["oom_score_adj"] = scores[name]  # docker compose config drops zero
        config = {"name": "kstock", "services": services}
        inspected = [{"Id": name, "RestartCount": 0,
                      "Config": {"Labels": {"com.docker.compose.service": name, "com.docker.compose.project": "kstock"}},
                      "State": {"Running": True, "Health": {"Status": "healthy"}, "Pid": index + 10},
                      "HostConfig": {"CgroupParent": "kstock.slice", "Memory": budget, "MemorySwap": budget,
                                     "OomScoreAdj": scores[name]}}
                     for index, name in enumerate(memory_pool.SERVICES)]
        def read_text(path, *args, **kwargs):
            return "0::/kstock.slice/docker.scope\n" if str(path).endswith("cgroup") else "MemTotal: 8388608 kB\n"
        with patch.object(memory_pool, "command", side_effect=[
                json.dumps(config), json.dumps({"CgroupDriver": "systemd", "CgroupVersion": "2"}),
                "\n".join(memory_pool.SERVICES), json.dumps(inspected)]), \
             patch.object(memory_pool.Path, "read_text", autospec=True, side_effect=read_text), \
             patch.object(memory_pool, "read_parent", return_value={"events": {"oom": 0}}) as parent:
            self.assertTrue(memory_pool.check(ROOT, runtime=True)["pool_runtime_verified"])
            parent.assert_called_once_with(Path("/sys/fs/cgroup/kstock.slice"), budget)

    def test_memory_pool_process_selection_and_boot_guard_rollback(self) -> None:
        git = shutil.which("git")
        bash = (str(Path(git).parents[1] / "bin" / "bash.exe")
                if os.name == "nt" and git else shutil.which("bash"))
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is required for pool activation fault injection")
        handoff = (ROOT / "scripts/run_aws_source_handoff.sh").read_text(encoding="utf-8")
        selection = 'invocation_compose_files=' + handoff.split('invocation_compose_files=', 1)[1].split('command -v flock', 1)[0]
        deploy = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        capture = '  if [[ -f "$pool_boot_guard_path"' + deploy.split('  if [[ -f "$pool_boot_guard_path"', 1)[1].split('  docker inspect "$trading_container"', 1)[0]
        restore = '  if [[ -f "$backup_path/memory-pool.conf"' + deploy.split('  if [[ -f "$backup_path/memory-pool.conf"', 1)[1].split('  for service in "${rollback_services[@]}"; do', 1)[0]
        for previous_guard in (False, True):
            with self.subTest(previous_guard=previous_guard), TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "backup").mkdir()
                (root / "unit").mkdir()
                guard = root / "unit/memory-pool.conf"
                if previous_guard:
                    guard.write_text("previous-guard\n")
                (root / "runtime.env").write_text("COMPOSE_FILE=base:existing\nKSTOCK_DEPLOY_REQUIRE_MEMORY_POOL=0\n")
                result = subprocess.run([bash, "--noprofile", "--norc", "-s"], cwd=root,
                    input='set -e\nCOMPOSE_FILE=base:existing:pool\nKSTOCK_DEPLOY_REQUIRE_MEMORY_POOL=1\nRUNTIME_ENV_FILE=runtime.env\n'
                          + selection + '\n[[ "$COMPOSE_FILE" == "base:existing:pool" && "$KSTOCK_DEPLOY_REQUIRE_MEMORY_POOL" == 1 ]]\n'
                          'backup_path=backup\npool_boot_guard_path=unit/memory-pool.conf\nrollback_failures=()\n'
                          'sudo() { "$@"; }\nsystemctl() { :; }\n' + capture
                          + '\nprintf "new-helper-only-guard\\n" > "$pool_boot_guard_path"\n'
                          + restore + '\n[[ "${#rollback_failures[@]}" == 0 ]]\n',
                    text=True, capture_output=True, check=False)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(guard.read_text() if guard.exists() else None, "previous-guard\n" if previous_guard else None)
        final_audit = deploy.index('if ! run_final_live_audit; then')
        final_readback = deploy.index('python3 scripts/kstock_memory_pool.py --runtime --before', final_audit)
        self.assertLess(final_readback, deploy.index('commit_completed_deployment', final_audit))
        guard = (ROOT / "deployment/systemd/kstock-public-pipeline.memory-pool.conf").read_text()
        self.assertIn("scripts/kstock_memory_pool.py --require-pool", guard)

    def test_memory_pool_persists_effective_boot_selector_before_checkout(self) -> None:
        from contextlib import redirect_stdout
        with TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = root / "runtime.env"
            runtime.write_text("COMPOSE_FILE=base:existing\n")
            (root / ".env").write_text("COMPOSE_FILE=base:existing\n")
            original_write = memory_pool.write_compose_selection
            def interrupted_write(target, value, path=None):
                if path is None:
                    raise OSError("interrupted before checkout selector persistence")
                original_write(target, value, path)
            with patch.object(memory_pool, "check", return_value={"requested":True,"pool_runtime_verified":True}), \
                 patch.object(memory_pool, "runtime_env_path", return_value=runtime), \
                 patch.object(memory_pool, "write_compose_selection", side_effect=interrupted_write), \
                 patch.dict(os.environ, {"COMPOSE_FILE":"base:existing:pool"}), \
                 patch.object(sys, "argv", ["memory", "--project-root", str(root), "--runtime", "--persist-selection"]), \
                 redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    memory_pool.main()
            self.assertEqual(memory_pool.compose_selection(root, runtime), "base:existing:pool")
            self.assertEqual(memory_pool.compose_selection(root), "base:existing")

    def test_final_live_audit_propagates_failure_and_accepts_recovery(self) -> None:
        git = shutil.which("git")
        bash = (str(Path(git).parents[1] / "bin" / "bash.exe")
                if os.name == "nt" and git else shutil.which("bash"))
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is required for deployment audit fault injection")
        content = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        function = "run_final_live_audit() {" + content.split(
            "run_final_live_audit() {", 1
        )[1].split("start_staged_guarded_position_monitoring() {", 1)[0]
        for failures, expected_exit, attempts in ((6, 7, 6), (2, 0, 3)):
            with self.subTest(failures=failures), TemporaryDirectory() as directory:
                root = Path(directory)
                stub = root / "scripts/run_real_kstock_harness.sh"
                stub.parent.mkdir()
                stub.write_text(
                    '#!/usr/bin/env bash\n'
                    'count=0; [[ ! -f attempts ]] || read -r count < attempts\n'
                    'count=$((count + 1)); printf "%s\\n" "$count" > attempts\n'
                    'echo "audit-attempt=$count"\n'
                    '[[ "$*" == "audit --require-live-orders" ]] || exit 8\n'
                    f'[[ "$count" -gt {failures} ]] || exit 7\n',
                    encoding="utf-8", newline="\n",
                )
                stub.chmod(0o755)
                result = subprocess.run(
                    [bash, "--noprofile", "--norc", "-s"],
                    input='LIVE_REQUIREMENT=--require-live-orders\nruntime_audit_scope=all\n'
                          'LOG_PATH=audit.log\n'
                          'sleep() { :; }\n' + function + '\nrun_final_live_audit\n',
                    cwd=root, text=True, capture_output=True, check=False,
                )
                self.assertEqual(result.returncode, expected_exit, result.stdout + result.stderr)
                self.assertEqual(int((root / "attempts").read_text()), attempts)
                self.assertEqual((root / "audit.log").read_text().count("audit-attempt="), attempts)

    def test_final_live_audit_retries_without_relaxing_the_audit(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        body = content.split("run_final_live_audit() {", 1)[1].split(
            "start_staged_guarded_position_monitoring() {", 1
        )[0]
        self.assertIn("./scripts/run_real_kstock_harness.sh", body)
        self.assertIn("--require-live-orders", body)
        self.assertIn("for attempt in 1 2 3 4 5 6", body)
        self.assertIn('return "$audit_status"', body)
        self.assertNotIn("|| true", body)
        self.assertIn("if ! run_final_live_audit; then", content)

    def test_manual_stage_never_installs_or_enables_activation_timer(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        body = content.split("install_staged_activation_timer() {", 1)[1].split(
            "cleanup_legacy_runtime_debug()", 1
        )[0]
        manual = body.split('if [[ "$manual_activation" -eq 1 ]]; then', 1)[1].split("fi", 1)[0]
        self.assertIn("disable_staged_activation_timer_for_restage || return 1", manual)
        self.assertIn("manual_required brakes=retained", manual)
        self.assertIn("return 0", manual)
        self.assertNotIn("enable --now", manual)
        self.assertLess(body.index("return 0"), body.index("sudo install"))
        handoff = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(encoding="utf-8")
        self.assertIn('stage_options+=(--no-auto-activate)', handoff)
        self.assertIn('stage-only "${stage_options[@]}"', handoff)

    def test_public_api_recreation_rebinds_shared_network_namespace_services(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("verify_shared_public_network_namespace()", content)
        self.assertIn("{{.HostConfig.NetworkMode}}", content)
        self.assertIn('"container:$public_container"', content)
        self.assertGreaterEqual(
            content.count("--force-recreate --wait morning-pipeline"),
            2,
        )

    def test_guarded_deploy_cycle_skips_candidate_work_until_buy_release(self) -> None:
        content = (ROOT / "platform" / "api" / "web_shell_service.py").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            "runtime_candidates = [] if guarded_deploy_monitoring_only else raw_candidates",
            content,
        )
        self.assertGreaterEqual(content.count("candidates=runtime_candidates"), 2)
        self.assertIn("for item in runtime_candidates", content)
        self.assertIn("and not guarded_deploy_monitoring_only", content)

    @unittest.skipIf(os.name == "nt", "run bash syntax validation on the Linux deployment host")
    def test_deploy_harness_has_valid_bash_syntax(self) -> None:
        result = subprocess.run(
            ["bash", "-n", "scripts/run_aws_deploy_harness.sh"],
            capture_output=True,
            text=True,
            check=False,
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_source_handoff_bootstrap_keeps_paused_recovery_fail_closed(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        start = content.index(
            "authenticated_source_handoff_trading_scheduler_is_safe() {"
        )
        end = content.index("\ndegraded_staged_trading_scheduler_is_safe() {", start)
        function_text = content[start:end]
        self.assertNotIn('time(8, 20)', function_text)
        self.assertIn('fetch("/api/strategy/health")', function_text)
        self.assertIn('fetch("/api/gateway/status")', function_text)
        self.assertIn('fetch("/api/autotrade/control-state")', function_text)
        self.assertIn('strategy.get("new_buys_paused") is True', function_text)
        self.assertIn('control.get("new_buys_paused") is True', function_text)
        self.assertIn('prepared.get("account_queries_complete") is True', function_text)
        self.assertIn('prepared.get("open_orders") == []', function_text)

    def test_source_and_deploy_recovery_execute_against_current_broker_evidence(self) -> None:
        fixtures = (
            ('scripts/run_aws_source_handoff.sh', 'authenticated_trading_scheduler_health_is_safe() {'),
            ('scripts/run_aws_deploy_harness.sh', 'authenticated_source_handoff_trading_scheduler_is_safe() {'),
        )
        for relative, function in fixtures:
            content = (ROOT / relative).read_text(encoding='utf-8')
            body = content.split(function, 1)[1].split("<<'PY'\n", 1)[1].split('\nPY', 1)[0]
            for problem in (None, 'unpaused', 'pending', 'prepare_failed', 'wrong_account',
                            'missing_holdings', 'broker_pending', 'reconciliation', 'stale',
                            'pause_released_during_prepare'):
                with self.subTest(script=relative, problem=problem):
                    observed = datetime.now(timezone.utc)
                    heartbeat = observed - timedelta(minutes=10 if problem == 'stale' else 0)
                    scheduler = {'status': 'running', 'ok': True, 'heartbeat_at': heartbeat.isoformat()}
                    prepared = {
                        'prepare_completed': True, 'account_queries_complete': True,
                        'connected': True, 'financial_snapshot_ready': True,
                        'auth_status': 'ready', 'server_mode': 'real',
                        'resolved_account_no': '12345678', 'holdings': [],
                        'open_orders': [], 'order_history': [],
                    }
                    if problem == 'prepare_failed':
                        prepared['prepare_completed'] = False
                    if problem == 'wrong_account':
                        prepared['resolved_account_no'] = '87654321'
                    if problem == 'missing_holdings':
                        prepared.pop('holdings')
                    if problem == 'broker_pending':
                        prepared['open_orders'] = [{'order_no': 'pending'}]
                    if problem == 'reconciliation':
                        prepared['reconciliation_required'] = True
                    calls = []

                    def fake_urlopen(request, **_kwargs):
                        route = request.full_url.rsplit('/api/', 1)[1]
                        calls.append((request.get_method(), route))
                        prepared_already = ('POST', 'account/prepare') in calls
                        paused = problem != 'unpaused' and not (
                            problem == 'pause_released_during_prepare' and prepared_already)
                        if route == 'account/prepare':
                            payload = prepared
                        elif route == 'gateway/status':
                            payload = {'connected': True, 'resolved_account_no': '12345678',
                                       'last_gateway_error': 'old timeout'}
                        else:
                            payload = {'new_buys_paused': paused, 'pending_orders_count':
                                       1 if problem == 'pending' else 0, 'working_live_orders_count': 0}
                        return io.BytesIO(json.dumps({'ok': True, 'data': payload}).encode())

                    with patch('pathlib.Path.read_text', return_value=json.dumps(scheduler)), \
                         patch('urllib.request.urlopen', side_effect=fake_urlopen):
                        with self.assertRaises(SystemExit) as stopped:
                            exec(compile(body, relative, 'exec'), {})
                    self.assertEqual(stopped.exception.code, 0 if problem is None else 1)
                    self.assertTrue(all(method == 'GET' or route == 'account/prepare'
                                        for method, route in calls))
                    if problem in {'unpaused', 'pending', 'stale'}:
                        self.assertNotIn(('POST', 'account/prepare'), calls)

    def test_sealed_build_context_excludes_runtime_state(self) -> None:
        harness = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")

        self.assertIn(
            'git archive --format=tar --output="$sealed_archive_path" "$deployed_commit"',
            harness,
        )
        self.assertIn('KSTOCK_DOCKER_BUILD_CONTEXT="$sealed_build_context"', harness)
        self.assertEqual(
            compose.count('context: "${KSTOCK_DOCKER_BUILD_CONTEXT:-.}"'),
            4,
        )
        prepare_body = harness.split("prepare_sealed_build_context() {", 1)[1].split(
            "\n}", 1
        )[0]
        self.assertIn('if [[ ! -d "$sealed_build_parent" ]]; then', prepare_body)
        self.assertIn('install -d -m 700 "$sealed_build_parent"', prepare_body)
        self.assertIn('if [[ -L "$sealed_build_parent" ]]; then', prepare_body)
        self.assertIn('if [[ ! -w "$sealed_build_parent" ]]; then', prepare_body)

    @unittest.skipIf(os.name == "nt", "POSIX permissions are required")
    def test_git_archive_does_not_visit_unreadable_runtime_cache(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "source.txt").write_text("sealed\n", encoding="utf-8")
            unreadable = root / "cache" / "anomaly_point_in_time" / "receipt"
            unreadable.mkdir(parents=True)
            (unreadable / "runtime.json").write_text("{}\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "source.txt"], cwd=root, check=True)
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Kstock Test",
                    "-c",
                    "user.email=kstock-test@example.invalid",
                    "commit",
                    "-qm",
                    "fixture",
                ],
                cwd=root,
                check=True,
            )
            archive_path = root / "source.tar"
            unreadable.chmod(0)
            try:
                with archive_path.open("wb") as archive:
                    result = subprocess.run(
                        ["git", "archive", "--format=tar", "HEAD"],
                        cwd=root,
                        stdout=archive,
                        stderr=subprocess.PIPE,
                        check=False,
                    )
            finally:
                unreadable.chmod(0o700)

            self.assertEqual(result.returncode, 0, result.stderr.decode())
            with tarfile.open(archive_path) as archive:
                members = archive.getnames()
            self.assertEqual(members, ["source.txt"])

    def test_build_completes_before_any_runtime_mutation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        build_call = content.index('docker compose build "${services[@]}"')
        safety_trap = content.index("trap cleanup EXIT")
        capture_call = content.index(
            'capture_previous_private_runtime >>"$LOG_PATH" 2>&1'
        )
        pause_call = content.index("aws_deploy_prebuild")
        authority_mutation = content.index(
            "python3 scripts/live_deploy_control.py freeze-execution-authority"
        )
        activation = content.index("initial_services=(trading-api)")

        self.assertLess(build_call, safety_trap)
        self.assertLess(build_call, capture_call)
        self.assertLess(build_call, pause_call)
        self.assertLess(build_call, authority_mutation)
        self.assertLess(build_call, activation)

    def test_previous_runtime_images_are_pinned_across_the_prebuild(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        pin_call = content.index("  pin_previous_runtime_images_for_build\n")
        build_call = content.index('docker compose build "${services[@]}"')
        capture_call = content.index(
            'capture_previous_private_runtime >>"$LOG_PATH" 2>&1'
        )
        cleanup_body = content.split("cleanup() {", 1)[1].split("\n}", 1)[0]

        self.assertLess(pin_call, build_call)
        self.assertLess(build_call, capture_call)
        self.assertIn('docker image tag "$image_id" "$image_tag"', content)
        self.assertIn("cleanup_prebuild_image_pins || true", cleanup_body)
        self.assertIn("compose_service_container_id()", content)
        self.assertIn("com.docker.compose.oneoff", content)
        self.assertIn("com.docker.compose.container-number", content)
        self.assertIn(
            'container_id="$(compose_service_container_id "$service" || true)"',
            content,
        )
        self.assertIn(
            'morning_container="$(compose_service_container_id morning-pipeline || true)"',
            content,
        )

    def test_automatic_deploy_backups_are_pruned_before_new_bundle_creation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        first_prune = content.index('prune_old_deploy_backups "$backup_root"')
        bundle = content.index('git bundle create "$backup_path/source.bundle" HEAD')
        second_prune = content.index(
            'prune_old_deploy_backups "$backup_root"', first_prune + 1
        )

        self.assertLess(first_prune, bundle)
        self.assertLess(bundle, second_prune)
        self.assertIn('KSTOCK_DEPLOY_BACKUP_KEEP:-1', content)
        self.assertIn('git -C "$rollback_source" fetch --quiet --no-tags --depth=1', content)
        self.assertIn('"file://$PROJECT_ROOT" "$old_commit"', content)
        self.assertNotIn(
            'git clone --quiet --no-hardlinks --no-checkout "$PROJECT_ROOT" "$rollback_source"',
            content,
        )
        self.assertIn('KSTOCK_DOCKER_ROLLBACK_KEEP:-1', content)
        self.assertNotIn('KSTOCK_DOCKER_BUILD_CACHE_KEEP_STORAGE', content)

    def test_failed_build_restores_mutable_compose_tags_and_refuses_mixed_runtime(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        verify_call = content.index("  verify_prebuild_runtime_coherence\n")
        pin_call = content.index("  pin_previous_runtime_images_for_build\n")
        build_call = content.index('docker compose build "${services[@]}"')
        cleanup = content.split("cleanup() {", 1)[1].split("\n}", 1)[0]
        early_cleanup = content.split("cleanup_prebuild_artifacts() {", 1)[1].split(
            "\n}", 1
        )[0]

        self.assertLess(verify_call, pin_call)
        self.assertLess(pin_call, build_call)
        self.assertIn("running services contain mixed source revisions", content)
        self.assertIn("source_handoff_runtime_revision_is_acceptable()", content)
        self.assertIn(
            'git merge-base --is-ancestor "$runtime_revision" "$deployed_commit"',
            content,
        )
        self.assertIn('runtime_revision" != "$expected_revision"', content)
        self.assertIn('source_handoff_marker_owned" -ne 1', content)
        self.assertIn(
            "runtime revision is not an ancestor of the source-handoff target",
            content,
        )
        self.assertIn("current $service image is unavailable for rollback", content)
        self.assertIn("mutable Compose tag for $service differs from the running image", content)
        self.assertIn("prebuild_runtime_health_is_acceptable()", content)
        self.assertIn(
            'prebuild_runtime_health_is_acceptable "$service" "$container_id" "$health"',
            content,
        )
        self.assertIn("compose_image_ref_for_service()", content)
        self.assertIn('image = f"{project}-{service}:latest"', content)
        self.assertIn('prebuild_compose_image_refs+=("$image_ref")', content)
        self.assertIn('prebuild_original_image_ids+=("$image_id")', content)
        self.assertIn('prebuild_container_ids+=("$container_id")', content)

        recovery = content.split(
            "stopped_private_prebuild_recovery_is_acceptable() {", 1
        )[1].split("\n}", 1)[0]
        self.assertIn('"$source_handoff_allows_stopped_private_recovery" -eq 1', recovery)
        self.assertIn('"$stage_only" -eq 1', content)
        self.assertIn('"$status" == "exited"', recovery)
        self.assertIn('"$service" == "trading-api"', recovery)
        self.assertIn('"$service" == "trading-scheduler"', recovery)
        self.assertIn('docker cp "$container_id:/opt/kstock/source-commit" -', content)
        self.assertIn('expected_revision" == "$source_handoff_previous_commit', content)
        self.assertIn("stopped private services contain mixed source revisions", content)
        self.assertGreaterEqual(
            content.count("stopped_private_prebuild_recovery_is_acceptable"),
            4,
        )
        self.assertLess(
            cleanup.index("restore_prebuild_service_image_refs"),
            cleanup.index("cleanup_prebuild_image_pins", cleanup.index("prebuild_refs_restored=0")),
        )
        self.assertLess(
            early_cleanup.index("restore_prebuild_service_image_refs"),
            early_cleanup.index("cleanup_prebuild_image_pins"),
        )
        self.assertIn('docker image tag "$image_tag" "$image_ref"', content)
        self.assertIn('actual_image_id" != "$expected_image_id"', content)
        self.assertIn("prebuild_image_tag_restore=failed pins=retained", content)
        self.assertIn("prebuild_image_tag_restore.required", content)
        self.assertIn("verify_prebuild_containers_unchanged", content)
        self.assertLess(
            build_call,
            content.index('if ! verify_prebuild_containers_unchanged >>"$LOG_PATH"'),
        )
        postbuild_identity = content.split(
            "verify_prebuild_containers_unchanged() {", 1
        )[1].split("\n}\n\npin_previous_runtime_images_for_build()", 1)[0]
        self.assertIn('current_image" == "$expected_image', postbuild_identity)
        self.assertNotIn("prebuild_runtime_health_is_acceptable", postbuild_identity)

    def test_source_handoff_can_recover_only_a_known_public_scheduler_degradation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            '"${KSTOCK_SOURCE_HANDOFF_ALLOW_DEGRADED_PUBLIC_SCHEDULER:-0}" == "1"',
            content,
        )
        self.assertIn('source_handoff_marker_owned" -eq 1', content)
        self.assertIn('service" == "morning-pipeline"', content)
        self.assertIn('health" == "unhealthy"', content)
        self.assertIn("scripts.run_linux_morning_pipeline", content)
        self.assertIn("0 <= age_seconds <= 180", content)
        self.assertIn(
            'last_account_refresh.get("action") in {"failed", "retry_wait"}',
            content,
        )
        self.assertGreaterEqual(
            content.count("prebuild_runtime_health_is_acceptable"),
            3,
        )

    def test_stage_build_accepts_only_fail_closed_trading_scheduler_degradation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        body = content.split(
            "degraded_staged_trading_scheduler_is_safe() {", 1
        )[1].split("\n}", 1)[0]

        self.assertIn('"$stage_only" -eq 1 || "$activate_staged" -eq 1', body)
        self.assertIn('"$service" == "trading-scheduler"', body)
        self.assertIn('"$health" == "unhealthy"', body)
        self.assertIn("pause_owned_by_stage_only", body)
        self.assertIn('! -L "$durable_buy_brake_path"', body)
        self.assertIn('"$trading_container")" == "healthy"', body)
        self.assertIn('state.get("engine_state")', body)
        self.assertIn('state.get("new_buys_paused") is True', body)
        self.assertIn(
            'degraded_staged_trading_scheduler_is_safe "$service" "$container" "$health"',
            content,
        )

    def test_source_handoff_rechecks_timeout_only_trading_scheduler_health(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        body = content.split(
            "authenticated_source_handoff_trading_scheduler_is_safe() {", 1
        )[1].split("\n}", 1)[0]

        self.assertIn('"$source_handoff_marker_owned" -eq 1', body)
        self.assertIn('service" == "trading-scheduler"', body)
        self.assertIn('health" == "unhealthy"', body)
        self.assertIn("for attempt in 1 2; do", body)
        self.assertIn("timeout --kill-after=5s 60s docker exec -i", body)
        self.assertIn("python scripts/check_linux_pipeline_health.py", body)
        self.assertIn("--trading-api-base http://trading-api:8200", body)
        self.assertIn(
            'authenticated_source_handoff_trading_scheduler_is_safe "$service" "$container" "$health"',
            content,
        )

    @unittest.skipIf(os.name == "nt", "fault injection requires Bash")
    def test_image_tag_restore_fault_injection_keeps_recovery_marker(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        start = content.index("restore_prebuild_service_image_refs() {")
        function_text = content[start : content.index(
            "\nverify_prebuild_runtime_coherence()", start
        )]
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "tmp").mkdir()
            fixture = root / "restore-fixture.sh"
            fixture.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                + function_text
                + "\n"
                + r'''
docker() {
  if [[ "$1" == "image" && "$2" == "tag" ]]; then
    [[ "${RESTORE_CASE:-success}" != "tag-failure" ]]
    return
  fi
  if [[ "$1" == "image" && "$2" == "inspect" ]]; then
    if [[ "${3:-}" == "--format" ]]; then
      if [[ "${RESTORE_CASE:-success}" == "wrong-image" ]]; then
        printf '%s\n' 'sha256:wrong'
      else
        printf '%s\n' 'sha256:old'
      fi
    fi
    return 0
  fi
  return 1
}
PROJECT_ROOT="$1"
STAMP=fixture
deployed_commit=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
prebuild_tag_restore_marker_path="$PROJECT_ROOT/tmp/prebuild_image_tag_restore.required"
prebuild_pinned_image_tags=(pin:fixture)
prebuild_compose_image_refs=(project-service:latest)
prebuild_pinned_services=(service)
prebuild_original_image_ids=(sha256:old)
if [[ "${RESTORE_CASE:-success}" == "success" ]]; then
  restore_prebuild_service_image_refs
  [[ ! -e "$prebuild_tag_restore_marker_path" ]]
else
  if restore_prebuild_service_image_refs; then
    exit 20
  fi
  [[ -f "$prebuild_tag_restore_marker_path" ]]
  grep -q '^expected_image_0=sha256:old$' "$prebuild_tag_restore_marker_path"
  grep -q '^pin_0=pin:fixture$' "$prebuild_tag_restore_marker_path"
fi
''',
                encoding="utf-8",
            )
            for restore_case in ("success", "tag-failure", "wrong-image"):
                completed = subprocess.run(
                    ["bash", str(fixture), str(root)],
                    cwd=ROOT,
                    env={**os.environ, "RESTORE_CASE": restore_case},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(
                    completed.returncode,
                    0,
                    f"{restore_case}: {completed.stderr or completed.stdout}",
                )

    @unittest.skipIf(os.name == "nt", "fault injection requires Bash")
    def test_child_rollback_retains_marker_until_parent_source_restore(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        start = content.index("retain_source_handoff_marker_for_parent() {")
        function_text = content[
            start : content.index("\ncleanup_prebuild_artifacts()", start)
        ]
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "tmp").mkdir()
            fixture = root / "source-marker-fixture.sh"
            fixture.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                + function_text
                + "\n"
                + r'''
PROJECT_ROOT="$1"
STAMP=fixture
source_handoff_marker_owned=1
KSTOCK_SOURCE_HANDOFF_TOKEN=owned-token
source_handoff_previous_commit=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
deployed_commit=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
prebuild_tag_restore_marker_path="$PROJECT_ROOT/tmp/prebuild_image_tag_restore.required"
retain_source_handoff_marker_for_parent
# Inject the child process death before the parent source restoration runs.
exit 137
''',
                encoding="utf-8",
            )
            completed = subprocess.run(
                ["bash", str(fixture), str(root)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 137)
            marker = root / "tmp" / "prebuild_image_tag_restore.required"
            self.assertTrue(marker.is_file())
            marker_text = marker.read_text(encoding="utf-8")
            self.assertIn("status=source_child_failed_runtime_restored", marker_text)
            self.assertIn("token=owned-token", marker_text)
            self.assertIn(
                "previous_commit=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                marker_text,
            )

    def test_failed_full_deploy_keeps_pause_owned_for_safe_handoff_recovery(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        cleanup = content.split("cleanup() {", 1)[1].split("\n}", 1)[0]

        self.assertIn('&& "$pause_was_present" -eq 0', cleanup)
        self.assertIn("claim_transient_deploy_pause", cleanup)
        self.assertIn('engage_file_brake "$pause_path"', cleanup)

    def test_unresolved_image_tag_restore_blocks_every_deploy_mode(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        marker_guard = content.index(
            'if [[ -e "$prebuild_tag_restore_marker_path" ]]'
        )
        build_gate = content.index('if [[ "$activate_staged" -eq 0 ]]; then')
        activation_gate = content.index('if [[ "$activate_staged" -eq 1 ]]; then')

        self.assertLess(marker_guard, build_gate)
        self.assertLess(marker_guard, activation_gate)
        self.assertIn(
            "Deploy refused: prior service image-tag restoration is unresolved.",
            content,
        )
        self.assertIn("KSTOCK_SOURCE_HANDOFF_TOKEN", content)
        self.assertIn("status=source_transition_in_progress", content)

    def test_successful_deploy_removes_only_retired_runtime_debug_logs(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("cleanup_legacy_runtime_debug()", content)
        self.assertIn("scripts/cleanup_legacy_runtime_logs.py", content)
        self.assertIn("cleanup_longterm_review_log()", content)
        self.assertIn("cleanup_order_attempt_log()", content)
        self.assertIn("compact_pre_submission_attempts", content)
        self.assertIn("cleanup_docker_artifacts_after_success()", content)
        self.assertIn("scripts/prune_kstock_docker_artifacts.py", content)
        self.assertEqual(content.count("cleanup_docker_artifacts_after_success >>"), 2)
        self.assertIn("--rollback-keep", content)
        self.assertNotIn("--build-cache-keep-storage", content)

    def test_docker_smoke_tracks_and_health_checks_private_scheduler(self) -> None:
        content = (ROOT / ".github" / "workflows" / "docker-smoke.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("scripts/run_linux_trading_scheduler.py", content)
        self.assertIn(": > kiwoom.rest.execution.allowlist.env", content)
        self.assertIn(
            "docker compose build --pull public-api trading-api morning-pipeline trading-scheduler",
            content,
        )
        self.assertIn("docker compose ps --format json trading-scheduler", content)
        self.assertNotIn("public-research-scheduler", content)

    def test_github_aws_release_handoff_workflow_is_fail_closed(self) -> None:
        content = (
            ROOT / ".github" / "workflows" / "aws-release-handoff.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("branches:\n      - main", content)
        self.assertIn("KSTOCK_AWS_AUTO_HANDOFF", content)
        self.assertIn("KSTOCK_AWS_AUTO_HANDOFF_CONFIRM=KSTOCK_AWS_HANDOFF", content)
        self.assertIn("KSTOCK_AWS_AUTO_HANDOFF_MODE=stage-only or full", content)
        self.assertIn("confirm_production_handoff=KSTOCK_AWS_HANDOFF", content)
        self.assertIn("AWS handoff skipped: KSTOCK_AWS_AUTO_HANDOFF is not enabled.", content)
        self.assertIn("preflight_only:", content)
        self.assertIn("--preflight-only", content)
        self.assertIn("KSTOCK_AWS_SSH_HOST", content)
        self.assertIn("KSTOCK_AWS_SSH_KEY", content)
        self.assertIn("git fetch --force origin \"+${TARGET_REF}:${TARGET_REF}\"", content)
        self.assertIn("python scripts/run_aws_release_handoff.py", content)
        self.assertIn("scripts/run_aws_release_handoff.py", content)

    def test_github_aws_handoff_configuration_script_defaults_disabled(self) -> None:
        content = (ROOT / "scripts" / "configure_github_aws_handoff.ps1").read_text(
            encoding="utf-8"
        )

        self.assertIn("SupportsShouldProcess", content)
        self.assertIn('ValidateSet("stage-only", "full")', content)
        self.assertIn("ConfirmProductionHandoff", content)
        self.assertIn("KSTOCK_AWS_HANDOFF", content)
        self.assertIn('"secret", "set", "KSTOCK_AWS_SSH_HOST"', content)
        self.assertIn('"secret", "set", "KSTOCK_AWS_SSH_KEY", "--body-file"', content)
        self.assertIn('"variable", "set", "KSTOCK_AWS_AUTO_HANDOFF", "--body", "0"', content)
        self.assertIn('"variable", "set", "KSTOCK_AWS_AUTO_HANDOFF_CONFIRM", "--body", "DISABLED"', content)
        self.assertIn("workflow\",", content)
        self.assertIn("preflight_only=true", content)

    def test_lightsail_discovery_helper_is_read_only_and_preflight_only(self) -> None:
        content = (
            ROOT / "scripts" / "discover_aws_lightsail_kstock_host.ps1"
        ).read_text(encoding="utf-8")

        self.assertIn('"lightsail",', content)
        self.assertIn('"get-instances"', content)
        self.assertIn("publicIpAddress", content)
        self.assertIn("--preflight-only", content)
        self.assertIn("scripts\\run_aws_release_handoff.py", content)
        self.assertIn('ValidateSet("stage-only", "full")', content)
        for forbidden in (
            "start-instance",
            "stop-instance",
            "reboot-instance",
            "open-instance-public-ports",
            "put-instance-public-ports",
            "delete-instance",
        ):
            self.assertNotIn(forbidden, content)

    def test_aws_boot_unit_starts_the_public_and_private_automation_stack(self) -> None:
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        unit = (ROOT / "deployment" / "kstock-public-pipeline.service").read_text(
            encoding="utf-8"
        )
        installer = (
            ROOT / "deployment" / "install_kstock_service.sh"
        ).read_text(encoding="utf-8")

        def service_block(name: str) -> str:
            match = re.search(
                rf"(?ms)^  {re.escape(name)}:\n(?P<body>.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)",
                compose,
            )
            self.assertIsNotNone(match, f"compose service is missing: {name}")
            return match.group("body")

        expected_services = (
            "public-api",
            "trading-api",
            "morning-pipeline",
            "trading-scheduler",
        )
        for service in expected_services:
            self.assertIn("restart: unless-stopped", service_block(service))

        self.assertIn(
            "exec /usr/bin/docker compose up -d --no-build --wait",
            unit,
        )
        self.assertIn(
            "exec $DOCKER_BIN compose up -d --no-build --wait",
            installer,
        )
        self.assertIn("sudo systemctl enable --now kstock-public-pipeline", installer)

        public_scheduler = service_block("morning-pipeline")
        self.assertIn("public-api:\n        condition: service_healthy", public_scheduler)
        self.assertIn("scripts.run_linux_autotrade_scheduler", public_scheduler)
        self.assertIn('KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED: "0"', public_scheduler)
        self.assertIn('KIWOM_LINUX_PIPELINE_RUN_ON_START: "0"', public_scheduler)
        self.assertIn('KIWOM_LINUX_AUTOTRADE_RUN_ON_START: "0"', public_scheduler)
        self.assertIn('KIWOM_LINUX_PIPELINE_RECOVER_ON_START: "0"', public_scheduler)
        self.assertNotIn("--skip-deploy", public_scheduler)

        private_scheduler = service_block("trading-scheduler")
        self.assertIn("trading-api:\n        condition: service_healthy", private_scheduler)
        self.assertIn("scripts.run_linux_trading_scheduler", private_scheduler)
        self.assertIn("linux_trading_orchestrator.last.json", private_scheduler)
        self.assertNotIn("scripts.run_linux_autotrade_scheduler", private_scheduler)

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
        stage_verify = content[content.index("verify_stage_only_runtime()") : content.index("ensure_guarded_position_monitoring()")]
        self.assertIn("urllib.request.urlopen(url, timeout=90)", stage_verify)
        self.assertIn(
            "degraded_staged_trading_scheduler_is_safe",
            stage_verify,
        )

    def test_runtime_cleanliness_excludes_tests_omitted_from_aws_images(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertGreaterEqual(content.count('":(exclude)tests",'), 2)

    def test_stage_only_rebuilds_recreates_and_verifies_each_staged_runtime(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")

        self.assertIn(
            "services=(public-api trading-api morning-pipeline trading-scheduler)",
            content,
        )
        morning_activation = content.index(
            'docker compose up -d --no-build --force-recreate --wait morning-pipeline'
        )
        stage_postcheck = content.index(
            'if ! verify_stage_only_runtime >>"$LOG_PATH" 2>&1',
            morning_activation,
        )
        self.assertLess(morning_activation, stage_postcheck)
        self.assertIn(
            'for service in trading-api trading-scheduler public-api morning-pipeline; do',
            content,
        )
        stage_verify = content[
            content.index("verify_stage_only_runtime()") : content.index(
                "ensure_guarded_position_monitoring()"
            )
        ]
        self.assertIn("container_source_commit", stage_verify)
        self.assertIn("embedded_source_commit", stage_verify)
        self.assertIn("source commit identity does not match", stage_verify)
        self.assertIn("org.opencontainers.image.revision", stage_verify)
        self.assertIn("/opt/kstock/source-commit", stage_verify)
        self.assertIn('["git", "diff", "--quiet", "--", *scope]', stage_verify)
        self.assertIn(
            '["git", "diff", "--cached", "--quiet", "HEAD", "--", *scope]',
            stage_verify,
        )
        self.assertIn(
            '["git", "ls-files", "--others", "--exclude-standard", "--", *scope]',
            stage_verify,
        )
        self.assertNotIn("expected_image_id", stage_verify)
        self.assertNotIn("container_image_id", stage_verify)
        self.assertIn(
            'elif [[ "$service" == "trading-scheduler" ]]; then',
            stage_verify,
        )
        self.assertIn(
            'docker image tag "$old_public_image_id" "$rollback_public_image"',
            content,
        )
        self.assertIn(
            'docker image tag "$old_morning_image_id" "$rollback_morning_image"',
            content,
        )
        self.assertIn('image: "$rollback_public_image"', content)
        self.assertIn('image: "$rollback_morning_image"', content)
        self.assertNotIn('public-research-scheduler', content)
        self.assertIn(
            "rollback_services=(public-api trading-api trading-scheduler morning-pipeline)",
            content,
        )
        self.assertIn('--force-recreate --no-deps --wait "$service"', content)
        self.assertIn("staged_runtime_source_identity_matches", content)
        self.assertIn('[[ "$SCOPE" == "private" ]] && runtime_audit_scope="private"', content)
        self.assertEqual(content.count('KSTOCK_AUDIT_SCOPE="$runtime_audit_scope"'), 2)
        self.assertIn(
            "activation_audit=compact phase=paused source=account-prepare+guarded-cycle+runtime-identity",
            content,
        )
        self.assertIn(
            "activation_audit=compact phase=post-cycle source=guarded-cycle+gateway+activation-receipt",
            content,
        )
        self.assertNotIn("staged_runtime_image_identity_matches", content)
        self.assertIn('export KSTOCK_SOURCE_COMMIT="$deployed_commit"', content)
        self.assertLess(
            content.index('export KSTOCK_SOURCE_COMMIT="$deployed_commit"'),
            content.index('docker compose build "${services[@]}"'),
        )
        self.assertIn("ARG KSTOCK_SOURCE_COMMIT=unknown", dockerfile)
        self.assertIn(
            'LABEL org.opencontainers.image.revision="${KSTOCK_SOURCE_COMMIT}"',
            dockerfile,
        )
        self.assertGreater(
            dockerfile.index("ARG KSTOCK_SOURCE_COMMIT=unknown"),
            dockerfile.index("RUN cd public-web && npm ci --no-audit --no-fund"),
        )
        self.assertGreater(
            dockerfile.index('LABEL org.opencontainers.image.revision="${KSTOCK_SOURCE_COMMIT}"'),
            dockerfile.index("COPY . ."),
        )
        self.assertIn('/opt/kstock/source-commit', dockerfile)
        self.assertNotIn('/app/.kstock-source-commit', dockerfile)
        self.assertNotIn('/app/.kstock-source-commit', content)
        self.assertNotIn(':(exclude).kstock-source-commit', content)
        self.assertNotIn('"git", "status", "--porcelain"', content)
        self.assertEqual(content.count('["git", "diff", "--quiet", "--", *scope]'), 2)
        self.assertEqual(
            compose.count('KSTOCK_SOURCE_COMMIT: "${KSTOCK_SOURCE_COMMIT:-unknown}"'),
            4,
        )
        self.assertIn(
            "stage_public_runtime=active collection_and_gated_public_deploy=enabled",
            content,
        )

        rollback = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]
        self.assertIn('rollback_services=(public-api trading-api trading-scheduler morning-pipeline)', rollback)
        self.assertIn('actual_image="$(docker inspect --format', rollback)
        self.assertIn('expected_image="$(tr -d', rollback)
        self.assertIn('|| return 1', rollback)
        self.assertLess(
            rollback.index('[[ -z "$expected_image" || "$actual_image" != "$expected_image" ]]'),
            rollback.index("rollback_succeeded=1"),
        )
        self.assertNotIn("org.opencontainers.image.revision", rollback)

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
        self.assertIn("OOMPolicy=stop", service)
        self.assertIn(
            "ExecStartPre=+/usr/bin/chown ubuntu:ubuntu /home/ubuntu/Kstock/cache/latest_scan.json",
            service,
        )
        self.assertIn("ExecStopPost=/bin/bash -c", service)
        self.assertIn("staged_activation.in-progress.json", service)
        self.assertIn("live_new_buys.paused", service)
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
        self.assertLess(
            stage_success,
            content.index("set_current_new_buys_pause false", stage_success),
        )

    def test_stage_recovery_restarts_old_api_only_behind_owned_file_brakes(self) -> None:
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
        self.assertIn("recover_stopped_trading_api_for_private_handoff", stage_body)
        recovery = content.split(
            "recover_stopped_trading_api_for_private_handoff() {", 1
        )[1].split("\n}\n\nquiesce_private_runtime_for_handoff()", 1)[0]
        self.assertIn('"$source_handoff_allows_stopped_private_recovery" -eq 1', recovery)
        self.assertIn("pause_owned_by_stage_only", recovery)
        self.assertIn('docker start "$trading_container_id"', recovery)
        self.assertIn('"$health" == "healthy"', recovery)
        self.assertIn("handoff_recovered_stopped_api=1", recovery)
        cleanup = content.split("cleanup() {", 1)[1].split(
            "\n}\ntrap cleanup EXIT", 1
        )[0]
        self.assertIn('docker compose stop trading-scheduler trading-api', cleanup)
        post_activate = content.index(
            "set_current_new_buys_pause true aws_deploy_postactivate"
        )
        self.assertLess(
            post_activate,
            content.index(
                "docker compose up -d --no-build --force-recreate --wait trading-scheduler"
            ),
        )

    def test_failed_staged_account_gate_keeps_existing_live_work_monitored(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        helper = content.split("staged_runtime_has_live_work() {", 1)[1].split(
            "\n}", 1
        )[0]
        activation = content.split(
            'prepare_log="$LOG_DIR/kstock-account-prepare.${STAMP}.log"', 1
        )[1].split("\nfi\n", 1)[0]

        self.assertIn('docker exec -i "$trading_container_id"', helper)
        self.assertIn('state.get("live_positions_count")', helper)
        self.assertIn('state.get("working_live_orders_count")', helper)
        self.assertIn("retain_guarded_position_monitoring_after_gate_failure", activation)
        self.assertIn(
            'account-reconcile "$activation_trading_container_id"', activation
        )
        self.assertLess(
            activation.index("retain_guarded_position_monitoring_after_gate_failure"),
            activation.index('echo "deploy=failed phase=account-reconcile'),
        )

        fallback = content.split(
            "retain_guarded_position_monitoring_after_gate_failure() {", 1
        )[1].split("\n}", 1)[0]
        self.assertIn('"$activate_staged" -eq 1', fallback)
        self.assertIn("staged_runtime_has_live_work", fallback)
        self.assertIn("start_staged_guarded_position_monitoring", fallback)
        self.assertIn("buy_brakes=retained failed_gate=$gate", fallback)
        for gate in ("execution-universe", "anomaly-v2", "automatic-premarket"):
            self.assertIn(
                "retain_guarded_position_monitoring_after_gate_failure \\\n"
                f'      {gate} "$activation_trading_container_id"',
                content,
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
        quick_release = content[content.index("# A Friday stage-only pause") :]
        scheduler_release = quick_release.index("release_stage_owned_pause >>")
        api_release = quick_release.index(
            "set_current_new_buys_pause false aws_deploy_verified",
            scheduler_release,
        )
        receipt = quick_release.index(
            "write_current_activation_receipt activated",
            api_release,
        )
        self.assertLess(scheduler_release, api_release)
        self.assertLess(api_release, receipt)
        self.assertIn(
            'if [[ "$activate_staged" -eq 0 && "$stage_owned_pause_at_start" -eq 0 ]]; then',
            content,
        )

    def test_activate_staged_revalidates_without_build_or_container_replacement(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('elif [[ "$MODE" == "activate-staged" ]]', content)
        self.assertIn('activate_staged=1', content)
        prebuild = content.index('if [[ "$activate_staged" -eq 0 ]]; then\n'
                                 '  trap cleanup_prebuild_artifacts EXIT\n'
                                 '  verify_prebuild_runtime_coherence')
        pins = content.index('  pin_previous_runtime_images_for_build\n', prebuild)
        mutation = content.index('  write_prebuild_mutation_marker\n', pins)
        context = content.index('  prepare_sealed_build_context\n', mutation)
        # Admission may run between coherence and pinning; activation still
        # bypasses this build block and the mutation ordering remains required.
        self.assertLess(prebuild, pins)
        self.assertLess(pins, mutation)
        self.assertLess(mutation, context)
        activate_body = content.split(
            'if [[ "$activate_staged" -eq 1 ]]; then\n'
            '  if ! read -r activation_trading_container_id',
            1,
        )[1].split('\nfi\n\nif [[ "$private_scope"', 1)[0]
        self.assertNotIn("docker compose build", activate_body)
        self.assertNotIn("docker compose up", activate_body)
        self.assertIn("verify_current_guarded_engine_for_release", content)
        stop_body = content.split("stop_current_autotrade_engine() {", 1)[1].split(
            "\n}", 1
        )[0]
        self.assertIn(
            'timeout = 20 if path == "/api/autotrade/stop" else 15',
            stop_body,
        )
        self.assertIn('request("/api/autotrade/control-state")', stop_body)
        self.assertIn('state.get("is_engine_active") is False', stop_body)
        self.assertLess(
            stop_body.index('state.get("is_engine_active") is False'),
            stop_body.index('state.get("is_engine_active") is True'),
        )
        self.assertIn("verify_stage_only_runtime 1", activate_body)
        self.assertIn("capture_private_handoff_account_prepare", activate_body)
        self.assertIn("account_prepare_report_ready", activate_body)
        account_ready = content.split("account_prepare_report_ready() {", 1)[1].split(
            "\n}\n\nstop_current_autotrade_engine()", 1
        )[0]
        self.assertIn("auth_queries_ready", account_ready)
        self.assertIn('cash.get("status") == "ok"', account_ready)
        self.assertIn('open_orders.get("status") in {"ok", "empty"}', account_ready)
        self.assertIn("auth_pipeline_fallback", account_ready)
        self.assertNotIn('grep -q -- "- OK account_prepare:"', activate_body)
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
            "activation_scheduler_container_id",
            activate_body,
        )
        self.assertIn(
            '"$activation_trading_container_id" "$activation_scheduler_container_id"',
            activate_body,
        )

        final_start = content.split(
            "start_current_real_engine_while_api_paused() {", 1
        )[1].split(
            "\n}\n\nstart_staged_current_real_engine_while_api_paused()", 1
        )[0]
        self.assertIn('timeout = 60 if path == "/api/autotrade/start" else 15', final_start)
        self.assertIn('request("/api/autotrade/control-state")', final_start)
        self.assertNotIn('request("/api/autotrade/state")', final_start)
        self.assertIn('Path("/app/cache/autotrade_state.json")', final_start)
        self.assertIn("except TimeoutError:", final_start)
        self.assertIn("wait_for_scheduler_active_observation()", content)
        self.assertIn("activation_scheduler_window_status()", content)
        self.assertIn(
            'activation_afterhours_engine=STOPPED source=completed-guarded-cycle',
            content,
        )
        guarded_start = content.split(
            "start_staged_guarded_position_monitoring() {", 1
        )[1].split("\n}\n\nstaged_runtime_has_live_work()", 1)[0]
        self.assertIn('stop_afterhours="${1:-0}"', guarded_start)
        self.assertIn("stop_current_autotrade_engine", guarded_start)
        self.assertIn(
            "activation_afterhours_engine=STOPPED source=immediate-guarded-cycle-completion",
            guarded_start,
        )
        self.assertIn(
            "start_staged_guarded_position_monitoring 1", content
        )
        release_gate = content.index("activation_release_gate=ready")
        afterhours_stop = content.index(
            'if [[ "$activation_window_status" == "closed" ]]', release_gate
        )
        self.assertLess(
            content.index("stop_current_autotrade_engine", afterhours_stop),
            content.index("arm_activation_guard", afterhours_stop),
        )
        released_verifier = content.split(
            "verify_activation_brakes_released() {", 1
        )[1].split("\n}\n\nactivation_can_resume_final_api_release()", 1)[0]
        self.assertIn('sys.argv[1] == "open"', released_verifier)
        self.assertIn('state.get("is_engine_active") is False', released_verifier)
        self.assertIn('state.get("cycle_stalled") is not True', released_verifier)
        self.assertIn(
            'scheduler_autotrade_observation=outside_start_window', content
        )
        self.assertIn(
            'scheduler_autotrade_observation=heartbeat_outside_start_window',
            content,
        )
        self.assertIn(
            'scheduler_autotrade_observation=fresh_heartbeat_after_pause_release',
            content,
        )
        self.assertIn(
            'scheduler heartbeat fallback requires an active engine',
            content,
        )
        self.assertIn(
            'scheduler heartbeat fallback requires the API BUY pause released',
            content,
        )
        self.assertIn(
            'scheduler_active_observation=scheduler_owned_data_pause',
            content,
        )
        self.assertIn('new_buys_paused_updated_by', content)
        self.assertIn('"linux_autotrade_scheduler"', content)
        self.assertIn('"public_trading_data_not_ready"', content)
        self.assertIn(
            "set_current_new_buys_pause true aws_activate_staged_observation_failed",
            content,
        )
        self.assertIn('time.monotonic() + 45', content)
        self.assertIn('payload.get("status") == "running"', content)
        heartbeat_branch = content.split(
            'payload.get("status") == "running"', 1
        )[1].split(
            'print("scheduler_autotrade_observation=heartbeat_outside_start_window")',
            1,
        )[0]
        self.assertNotIn("last_action in", heartbeat_branch)
        self.assertIn('KIWOM_LINUX_AUTOTRADE_START_AT', content)
        self.assertIn("0 <= heartbeat_age <= 30", content)
        scheduler_wait_body = content.split(
            "wait_for_scheduler_active_observation() {", 1
        )[1].split("\n}\n\naccount_prepare_report_ready()", 1)[0]
        self.assertNotIn("verify_activation_brakes_released", scheduler_wait_body)
        scheduler_observation = content.index(
            "if ! wait_for_scheduler_active_observation"
        )
        self.assertLess(
            scheduler_observation,
            content.index("KSTOCK activation audit=OK", scheduler_observation),
        )

    def test_activate_staged_requires_strict_live_order_audit(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        activate_parse = content.split(
            'elif [[ "$MODE" == "activate-staged" ]]', 1
        )[1].split("else", 1)[0]
        self.assertIn('"$SCOPE" != "--require-live-orders"', activate_parse)
        self.assertIn('LIVE_REQUIREMENT="$SCOPE"', activate_parse)
        self.assertIn("Usage: $0 activate-staged --require-live-orders", activate_parse)
        service = (
            ROOT / "deployment" / "systemd" / "kstock-staged-activation.service"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "run_aws_deploy_harness.sh activate-staged --require-live-orders",
            service,
        )

    def test_harness_reuses_source_handoff_deploy_lock(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('"${KSTOCK_DEPLOY_LOCK_FD:-}" =~ ^[0-9]+$', content)
        self.assertIn('inherited_lock_path="$(readlink -f --', content)
        self.assertIn("inherited deployment lock does not match", content)

    def test_full_release_resolves_data_gate_before_api_buy_pause(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        durable_release = content.index('sudo rm -- "$durable_buy_brake_path"')
        data_gate = content.index(
            'scheduler_data_gate="$(current_scheduler_trading_data_gate)"',
            durable_release,
        )
        normal_api_release = content.index(
            "set_current_new_buys_pause false aws_deploy_verified",
            data_gate,
        )
        final_audit = content.index(
            "if ! run_final_live_audit; then", normal_api_release
        )
        self.assertLess(durable_release, data_gate)
        self.assertLess(data_gate, normal_api_release)
        self.assertLess(normal_api_release, final_audit)

    def test_full_release_keeps_api_pause_when_current_data_is_stale(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        gate_body = content.split("current_scheduler_trading_data_gate() {", 1)[1].split(
            "\n}\n\nverify_stage_only_runtime()", 1
        )[0]
        self.assertIn('payload.get("status") == "running"', gate_body)
        self.assertIn("0 <= heartbeat_age <= 30", gate_body)
        self.assertIn('print("ready" if data_ready else "not_ready")', gate_body)

        release_body = content.split(
            'if [[ "$activate_staged" -eq 0 && "$stage_owned_pause_at_start" -eq 0 ]]',
            1,
        )[1].split("# A Friday stage-only pause", 1)[0]
        stale_branch = release_body.split(
            'if [[ "$scheduler_data_gate" == "not_ready" ]]', 1
        )[1].split("else", 1)[0]
        self.assertIn(
            "set_current_new_buys_pause true public_trading_data_not_ready",
            stale_branch,
        )
        self.assertIn("linux_autotrade_scheduler", stale_branch)
        self.assertNotIn("set_current_new_buys_pause false", stale_branch)

    def test_scheduler_gate_preserves_failed_predicates_without_private_payload(self) -> None:
        content = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        body = content.split("current_scheduler_trading_data_gate() {", 1)[1]
        code = body.split("<<'PY'\n", 1)[1].split("\nPY", 1)[0]
        now = datetime.now(timezone(timedelta(hours=9)))
        payload = {"status": "running", "heartbeat_at": now.isoformat(),
                   "last_autotrade": {"action": "paused", "at": now.isoformat()},
                   "private_payload": "must-not-be-logged"}
        stderr = io.StringIO()
        with patch("sys.argv", ["gate", "unused.json"]), \
             patch.dict(os.environ, {"KIWOM_LINUX_AUTOTRADE_START_AT": "00:00", "KIWOM_LINUX_AUTOTRADE_START_WINDOW_END": "23:59"}), \
             patch("pathlib.Path.read_text", return_value=json.dumps(payload)), \
             patch("time.monotonic", side_effect=[0, 0, 46]), \
             patch("time.sleep"), patch("sys.stderr", stderr):
            # Fix the test date to a weekday while retaining the real gate code.
            code = code.replace('datetime.now(ZoneInfo("Asia/Seoul"))',
                                'datetime.fromisoformat("2026-10-21T13:15:00+09:00")')
            with self.assertRaisesRegex(SystemExit, "fresh scheduler"):
                exec(compile(code, "scheduler-gate", "exec"), {})
        observed = json.loads(stderr.getvalue())["scheduler_readiness_failure"]
        self.assertEqual(observed["action"], "paused")
        self.assertIsNone(observed["trading_data_ready"])
        self.assertNotIn("must-not-be-logged", stderr.getvalue())

    def test_failed_scheduler_log_is_bounded_private_and_best_effort(self) -> None:
        content = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        body = content.split("capture_failed_scheduler_log() {", 1)[1]
        code = body.split("<<'PY'\n", 1)[1].split("\nPY", 1)[0]
        for timed_out in (False, True):
            with self.subTest(timed_out=timed_out), TemporaryDirectory() as temp_dir:
                output = b"private-log-entry\n" * 20000
                result = subprocess.CompletedProcess([], 0, stdout=output)
                failure = subprocess.TimeoutExpired("docker logs", 5, output=output)
                stdout = io.StringIO()
                with patch("sys.argv", ["capture", temp_dir, "failed-container"]), \
                     patch("sys.stdout", stdout), \
                     patch("subprocess.run", return_value=result,
                           side_effect=failure if timed_out else None) as reader:
                    exec(compile(code, "failed-scheduler-log", "exec"), {})
                self.assertEqual(reader.call_args.args[0], [
                    "docker", "logs", "--timestamps", "--since", "10m", "--tail", "80", "failed-container",
                ])
                self.assertEqual(reader.call_args.kwargs["timeout"], 5)
                saved = Path(temp_dir) / "failed-scheduler-tail.log"
                self.assertEqual(saved.read_bytes(), output[-262144:])
                self.assertNotIn("private-log-entry", stdout.getvalue())
                self.assertIn("reader_timeout" if timed_out else "captured", stdout.getvalue())
                # A missing reader is diagnostic-only and cannot stop rollback.
                with patch("sys.argv", ["capture", temp_dir, "failed-container"]), \
                     patch("sys.stdout", stdout), patch("subprocess.run", side_effect=OSError):
                    exec(compile(code, "failed-scheduler-log", "exec"), {})
                self.assertEqual(saved.read_bytes(), output[-262144:])

        failure_branch = content.split('if ! scheduler_data_gate="$(current_scheduler_trading_data_gate)"; then', 1)[1].split("fi", 1)[0]
        self.assertLess(failure_branch.index("capture_failed_scheduler_log"), failure_branch.index("exit 1"))

    def test_full_rollback_captures_and_restores_all_four_services(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        pin_body = content.split("pin_previous_runtime_images_for_build() {", 1)[1].split(
            "cleanup_prebuild_artifacts() {", 1
        )[0]
        capture_body = content.split("capture_previous_private_runtime() {", 1)[1].split(
            "write_rollback_retry_marker() {", 1
        )[0]
        rollback_body = content.split("rollback_private_runtime() {", 1)[1].split(
            "cleanup() {", 1
        )[0]
        full_scope_guard = '[[ "$stage_only" -eq 1 || "$SCOPE" == "all" ]]'
        self.assertIn(full_scope_guard, capture_body)
        self.assertIn(full_scope_guard, rollback_body)
        self.assertNotIn("public-research-scheduler", pin_body)
        for service in (
            "public-api",
            "trading-api",
            "trading-scheduler",
            "morning-pipeline",
        ):
            self.assertIn(service, rollback_body)

    def test_deploy_is_exclusive_and_activation_rechecks_captured_container_ids(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("aws_deploy_harness.lock", content)
        self.assertIn('flock -n "$deploy_lock_fd"', content)
        self.assertIn("aws_runtime_recreation.lock", content)
        self.assertIn(
            'export KSTOCK_RUNTIME_RECREATION_LOCK_FD="$runtime_recreation_lock_fd"',
            content,
        )
        self.assertIn("write_prebuild_mutation_marker", content)
        self.assertLess(
            content.index("write_prebuild_mutation_marker", content.index("trap cleanup_prebuild_artifacts")),
            content.index('docker compose build "${services[@]}"'),
        )
        self.assertIn(
            '"${runtime_recreation_lock_held:-0}" -eq 1',
            content,
        )

    def test_failed_deploy_keeps_marker_until_runtime_is_restored(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        cleanup = content.split("cleanup() {", 1)[1].split("\n}\nif [[", 1)[0]
        restore_refs = cleanup.index("restore_prebuild_service_image_refs 1")
        rollback_runtime = cleanup.index("rollback_private_runtime", restore_refs)
        clear_marker = cleanup.index(
            'rm -f -- "$prebuild_tag_restore_marker_path"', rollback_runtime
        )
        self.assertLess(restore_refs, rollback_runtime)
        self.assertLess(rollback_runtime, clear_marker)
        self.assertIn("rollback_prebuild_runtime_from_restored_refs", cleanup)
        self.assertIn("prebuild_runtime_restored", cleanup)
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
        release_ready_check = content.index(
            "activation_receipt_matches_current release_ready", durable_release
        )
        post_cycle_audit = content.index(
            "activation_audit=compact phase=post-cycle", release_ready_check
        )
        scheduler_release = content.index(
            "release_stage_owned_pause >>", post_cycle_audit
        )
        receipt_write = content.index(
            "write_current_activation_receipt activated", scheduler_release
        )
        guard_clear = content.index("clear_activation_guard", receipt_write)
        api_release = content.index(
            "set_current_new_buys_pause false aws_deploy_verified", guard_clear
        )

        self.assertLess(activation_release, durable_release)
        self.assertLess(durable_release, release_ready_check)
        self.assertLess(release_ready_check, post_cycle_audit)
        self.assertLess(post_cycle_audit, scheduler_release)
        self.assertLess(scheduler_release, receipt_write)
        self.assertLess(receipt_write, guard_clear)
        self.assertLess(guard_clear, api_release)
        self.assertIn('if pause_owned_by_stage_only; then', content)
        self.assertIn('if ! pause_owned_by_stage_only; then', content)
        final_guarded_start = content.split(
            "start_staged_current_real_engine_while_api_paused() {", 1
        )[1].split("\n}\n\nprivate_container_ids_unchanged()", 1)[0]
        self.assertIn('release_result="$(release_stage_owned_pause)"', final_guarded_start)
        self.assertIn("start_current_real_engine_while_api_paused", final_guarded_start)
        self.assertIn("claim_stage_only_pause", final_guarded_start)
        low_level_start = content.split(
            "start_current_real_engine_while_api_paused() {", 1
        )[1].split(
            "\n}\n\nstart_staged_current_real_engine_while_api_paused()", 1
        )[0]
        self.assertIn('&& ! -e "$pause_path"', low_level_start)
        self.assertIn('&& ! -e "$stage_only_pause_marker_path"', low_level_start)

    def test_guarded_activation_does_not_trigger_strategy_preclose_work(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("ensure_activation_preclose_snapshot_if_required", content)
        self.assertNotIn("activation-preclose-rerank", content)
        self.assertNotIn("/api/autotrade/preclose/rerank", content)

    def test_afterhours_provider_date_transition_does_not_block_source_activation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'reason.startswith("anomaly as_of_date does not match the latest completed KRX session:")',
            content,
        )
        self.assertIn(
            "anomaly_provider_date_transition=deferred_until_next_premarket buys=closed",
            content,
        )

    def test_sigkill_never_leaves_live_buy_release_behind_unfinished_guard(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        activation_release = content.index("arm_activation_guard >>")
        activation_tail = content[activation_release:]
        guard_clear = activation_tail.index("clear_activation_guard")
        api_release = activation_tail.index(
            "set_current_new_buys_pause false aws_deploy_verified", guard_clear
        )
        self.assertLess(guard_clear, api_release)
        self.assertNotIn(
            "set_current_new_buys_pause false aws_deploy_verified \\\n"
            '        "$activation_trading_container_id"',
            activation_tail[:guard_clear],
        )
        self.assertIn(
            'if [[ "$activate_staged" -eq 0 ]]; then\n'
            '    if [[ "$stage_owned_pause_at_start" -eq 1 ]]; then\n'
            '      start_staged_guarded_position_monitoring',
            content,
        )
        self.assertIn(
            'else\n'
            '      ensure_guarded_position_monitoring',
            content,
        )

    def test_failure_injection_at_every_activation_release_boundary_is_safe(self) -> None:
        """Model SIGKILL after every durable state change in the shell contract."""

        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        tail = content[content.index("arm_activation_guard >>") :]
        operations = (
            ("guard_on", "arm_activation_guard >>"),
            ("receipt_release_ready", "write_current_activation_receipt release_ready"),
            ("durable_off", 'sudo rm -- "$durable_buy_brake_path"'),
            ("post_cycle_audit", "activation_audit=compact phase=post-cycle"),
            ("scheduler_pause_off", "release_stage_owned_pause >>"),
            ("receipt_activated", "write_current_activation_receipt activated"),
            ("guard_off", "clear_activation_guard"),
            (
                "api_pause_off",
                "set_current_new_buys_pause false aws_deploy_verified \\\n"
                '        "$activation_trading_container_id"',
            ),
        )
        offsets = [tail.index(token) for _name, token in operations]
        self.assertEqual(offsets, sorted(offsets))

        state = {
            "guard": False,
            "durable_brake": True,
            "api_pause": True,
            "scheduler_pause": True,
            "engine_active": True,
            "receipt": None,
        }
        for name, _token in operations:
            if name == "guard_on":
                state["guard"] = True
            elif name == "receipt_release_ready":
                state["receipt"] = "release_ready"
            elif name == "durable_off":
                state["durable_brake"] = False
            elif name == "receipt_activated":
                state["receipt"] = "activated"
            elif name == "guard_off":
                state["guard"] = False
            elif name == "api_pause_off":
                state["api_pause"] = False
            elif name == "scheduler_pause_off":
                state["scheduler_pause"] = False

            live_buy_possible = bool(
                state["engine_active"]
                and not state["durable_brake"]
                and not state["api_pause"]
            )
            self.assertFalse(
                live_buy_possible and state["guard"],
                f"SIGKILL after {name} leaves live BUY authority with an unfinished guard",
            )
            complete = bool(
                live_buy_possible
                and not state["scheduler_pause"]
                and state["receipt"] == "activated"
            )
            if not complete and not state["guard"]:
                self.assertTrue(
                    state["durable_brake"]
                    or state["api_pause"]
                    or state["scheduler_pause"],
                    f"SIGKILL after {name} leaves an incomplete activation unfenced",
                )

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
        for signal in ("HUP", "INT", "TERM"):
            self.assertRegex(content, rf"trap '[^']*deploy_signal={signal}[^']*exit 130' {signal}")
        pause_body = content.split("set_current_new_buys_pause() {", 1)[1].split(
            "\n}\n\nverify_stage_only_runtime()", 1
        )[0]
        self.assertIn("urllib.request.urlopen(request,timeout=15)", pause_body)
        self.assertIn("if not enabled:", pause_body)
        self.assertIn('"source":"persisted-fail-closed"', pause_body)

    def test_final_api_release_interruption_resumes_without_manual_provenance(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        receipt_branch = content.split(
            'if [[ -f "$activation_receipt_path" ]]; then', 1
        )[1].split('if ! pause_owned_by_stage_only; then', 1)[0]

        self.assertIn("activation_can_resume_final_api_release", receipt_branch)
        self.assertIn("aws_activate_staged_resume", receipt_branch)
        self.assertIn("result=already-activated action=resumed-final-api-release", receipt_branch)
        self.assertIn('engage_file_brake "$durable_buy_brake_path"', receipt_branch)
        self.assertIn("claim_stage_only_pause", receipt_branch)
        self.assertIn("aws_activate_staged_resume_failed", receipt_branch)

    def test_stage_order_delta_counts_reserved_and_submitted_intents(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        counter = content.split("submitted_order_count() {", 1)[1].split("\n}", 1)[0]

        self.assertIn("SELECT COUNT(*) FROM rest_pilot_order_intents", counter)
        self.assertNotIn("WHERE status='SUBMITTED'", counter)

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

    def test_restage_disables_activation_timer_before_runtime_mutation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        disable_call = content.index(
            'disable_staged_activation_timer_for_restage >>"$LOG_PATH" 2>&1'
        )
        capture_call = content.index(
            'capture_previous_private_runtime >>"$LOG_PATH" 2>&1'
        )
        build_call = content.index('docker compose build "${services[@]}"')
        install_call = content.rindex(
            'install_staged_activation_timer >>"$LOG_PATH" 2>&1'
        )
        verify_call = content.rindex(
            'if ! verify_stage_only_runtime >>"$LOG_PATH" 2>&1'
        )

        self.assertLess(build_call, disable_call)
        self.assertLess(disable_call, capture_call)
        self.assertLess(verify_call, install_call)
        self.assertIn(
            "systemctl disable --now kstock-staged-activation.timer",
            content,
        )
        self.assertIn(
            "systemctl is-enabled --quiet kstock-staged-activation.timer",
            content,
        )
        self.assertIn("systemctl stop kstock-staged-activation.service", content)

    def test_activation_failure_retains_all_brakes_and_stage_rollback_reconciles_account(self) -> None:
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
        self.assertIn("capture_private_handoff_account_prepare", rollback_body)
        self.assertIn('if ! capture_private_handoff_account_prepare', rollback_body)
        self.assertIn('[[ "$rollback_account_prepare_valid" -ne 1 ]]', rollback_body)
        self.assertNotIn('rollback_failures+=("rollback_account_prepare")', rollback_body)
        self.assertIn("rollback_exact_reconcile", rollback_body)
        self.assertIn("local rollback_commit", rollback_body)
        self.assertIn('"$backup_path/trading-api.commit"', rollback_body)
        self.assertIn('[[ "$rollback_commit" =~ ^[0-9a-f]{40}$ ]]', rollback_body)
        self.assertIn('persist_rollback_retry_marker "in_progress"', rollback_body)
        self.assertIn('"retry_required" "$rollback_commit" "$failed_steps"', rollback_body)
        self.assertIn('if ! persist_rollback_retry_marker', rollback_body)
        self.assertNotIn("$old_commit", rollback_body)

    def test_private_mutation_arms_rollback_after_build_and_before_authority_env(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        capture_call = content.index(
            'capture_previous_private_runtime >>"$LOG_PATH" 2>&1'
        )
        rollback_arm = content.index("rollback_needed=1", capture_call)
        authority_mutation = content.index(
            "python3 scripts/live_deploy_control.py freeze-execution-authority",
            rollback_arm,
        )
        build_call = content.index('docker compose build "${services[@]}"')

        self.assertLess(build_call, capture_call)
        self.assertLess(capture_call, rollback_arm)
        self.assertLess(rollback_arm, authority_mutation)

    def test_retry_required_marker_has_durable_backup_and_is_not_ignored(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        persist_body = content.split("persist_rollback_retry_marker() {", 1)[
            1
        ].split("\n}\n\nrollback_private_runtime()", 1)[0]
        rollback_body = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]

        self.assertIn(
            'fallback_marker="$backup_path/private_runtime_rollback.required"',
            persist_body,
        )
        self.assertGreaterEqual(persist_body.count("write_rollback_retry_marker"), 2)
        retry_block = rollback_body.split(
            '"retry_required" "$rollback_commit" "$failed_steps"', 1
        )[0].rsplit("if ! persist_rollback_retry_marker", 1)[1]
        self.assertNotIn("|| true", retry_block)

    def test_rollback_reconstructs_old_commit_and_attempts_every_service(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        rollback_body = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]

        self.assertIn("rewrite-env-commit", rollback_body)
        self.assertIn("KIWOOM_REST_TRADING_COMMIT_HASH", rollback_body)
        self.assertIn("KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT", rollback_body)
        self.assertIn('--commit "$rollback_commit"', rollback_body)
        self.assertIn(
            "rollback_services=(public-api trading-api trading-scheduler morning-pipeline)",
            rollback_body,
        )
        restore_loop = rollback_body.split(
            'for service in "${rollback_services[@]}"; do', 1
        )[1].split("\n  done", 1)[0]
        self.assertIn('--wait "$service"', restore_loop)
        self.assertIn('rollback_failures+=("restore_service:$service")', restore_loop)
        self.assertNotIn('|| return 1', restore_loop)
        self.assertIn("failed_steps=", content)
        self.assertIn("service.$service.expected_image=", content)
        self.assertIn("service.$service.actual_image=", content)

    def test_execution_commit_is_read_without_awk_state_or_duplicate_expansion(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        private_preflight = content.split('if [[ "$private_scope" -eq 1 ]]; then', 1)[
            1
        ].split("echo \"deploy=", 1)[0]
        capture_body = content.split("capture_previous_private_runtime() {", 1)[
            1
        ].split("\n}", 1)[0]

        extraction = "sed -n 's/^KIWOOM_REST_TRADING_COMMIT_HASH=//p'"
        self.assertIn(extraction, private_preflight)
        self.assertIn("| head -n 1", private_preflight)
        self.assertIn(extraction, capture_body)
        self.assertIn("| head -n 1", capture_body)
        self.assertNotIn(
            "awk -F= '$1 == \"KIWOOM_REST_TRADING_COMMIT_HASH\"",
            content,
        )

    def test_private_runtime_mounts_authority_file_and_preserves_checkout_eol_policy(self) -> None:
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        harness = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            "./kiwoom.rest.execution.allowlist.env:/app/kiwoom.rest.execution.allowlist.env:ro",
            compose,
        )
        capture_body = harness.split("capture_previous_private_runtime() {", 1)[
            1
        ].split("\n}", 1)[0]
        self.assertIn('config --get core.autocrlf', capture_body)
        self.assertIn('config core.autocrlf "$source_autocrlf"', capture_body)

    def test_verified_stage_clears_only_the_stale_rollback_marker(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        stage_success = content.split('if [[ "$stage_only" -eq 1 ]]; then', 2)[2]
        verify_index = stage_success.index("verify_stage_only_runtime")
        clear_index = stage_success.index(
            'rm -f -- "$rollback_retry_marker_path"'
        )
        result_index = stage_success.index("result=staged")

        self.assertLess(verify_index, clear_index)
        self.assertLess(clear_index, result_index)

    def test_verified_full_deploy_clears_the_stale_rollback_marker(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        full_success = content.rsplit(
            'if ! KSTOCK_AUDIT_SCOPE="$runtime_audit_scope"', 1
        )[1]
        audit_index = full_success.index("run_real_kstock_harness.sh")
        clear_index = full_success.index(
            'rm -f -- "$rollback_retry_marker_path"'
        )
        result_index = full_success.index("result=ok")

        self.assertLess(audit_index, clear_index)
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

    def test_activation_receipt_state_prevents_release_ready_from_claiming_live(self) -> None:
        with TemporaryDirectory() as temporary:
            receipt_path = Path(temporary) / "staged_activation.receipt.json"
            write_activation_receipt_atomic(
                receipt_path=receipt_path,
                commit="abc123",
                trading_container_id="trading-1",
                scheduler_container_id="scheduler-1",
                state="release_ready",
            )

            self.assertTrue(
                activation_receipt_matches(
                    receipt_path=receipt_path,
                    commit="abc123",
                    trading_container_id="trading-1",
                    scheduler_container_id="scheduler-1",
                    required_state="release_ready",
                )
            )
            self.assertFalse(
                activation_receipt_matches(
                    receipt_path=receipt_path,
                    commit="abc123",
                    trading_container_id="trading-1",
                    scheduler_container_id="scheduler-1",
                    required_state="activated",
                )
            )

    def test_private_activation_is_paused_and_failure_keeps_pause(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        pause_install = content.index("sudo install -m 600")
        activation = content.index("initial_services=(trading-api)")

        self.assertLess(pause_install, activation)
        self.assertLess(
            content.index('docker compose build "${services[@]}"'),
            content.index("aws_deploy_prebuild"),
        )
        self.assertIn("safety=entry-brakes-retained", content)
        self.assertIn("live_deploy_control.py", content)
        self.assertIn("verify-automatic-premarket", content)
        self.assertIn("verify-anomaly-v2", content)
        anomaly_gate = content.split(
            "if ! docker compose exec -T trading-scheduler python - <<'PY'", 1
        )[1].split("\nPY\n  then", 1)[0]
        self.assertIn('time(15, 45)', anomaly_gate)
        self.assertIn(
            'reason == "premarket data receipt mismatch: expected_as_of_date"',
            anomaly_gate,
        )
        self.assertIn("raise SystemExit(reason)", anomaly_gate)
        self.assertIn(
            "docker compose exec -T trading-scheduler python - <<'PY'",
            content,
        )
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
        self.assertIn("capture_private_handoff_account_prepare", content)
        self.assertIn("run_real_kstock_harness.sh", content)

    def test_staged_activation_monitors_positions_before_atomic_release(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        gated_activation = content.index(
            'if [[ "$activate_staged" -eq 1 ]]; then\n'
            '    if ! start_staged_guarded_position_monitoring 1 >>"$LOG_PATH" 2>&1; then'
        )
        paused_audit = content.index(
            "activation_audit=compact phase=paused", gated_activation
        )
        guarded_release = content.index(
            "activation_release_gate=ready source=guarded-cycle-receipt+file-brakes",
            paused_audit,
        )
        durable_release = content.index(
            'sudo rm -- "$durable_buy_brake_path"',
            guarded_release,
        )

        self.assertLess(gated_activation, paused_audit)
        self.assertLess(paused_audit, guarded_release)
        self.assertLess(guarded_release, durable_release)

        guarded_start = content.split(
            "start_staged_guarded_position_monitoring() {", 1
        )[1].split("\n}\n\ncapture_previous_private_runtime()", 1)[0]
        self.assertIn("pause_owned_by_stage_only", guarded_start)
        self.assertIn('release_result="$(release_stage_owned_pause)"', guarded_start)
        self.assertIn("ensure_guarded_position_monitoring", guarded_start)
        self.assertIn("claim_stage_only_pause", guarded_start)
        self.assertIn("docker stop --time 30", guarded_start)
        self.assertIn('docker compose up -d --no-build --no-recreate --no-deps', guarded_start)
        self.assertIn("'{{.State.Running}}'", guarded_start)
        self.assertNotIn("deadline=$((SECONDS + 120))", guarded_start)
        self.assertNotIn("wait_for_restarted_scheduler_heartbeat", guarded_start)
        self.assertLess(
            guarded_start.index("docker stop --time 30"),
            guarded_start.index("release_stage_owned_pause"),
        )
        self.assertLess(
            guarded_start.index("release_stage_owned_pause"),
            guarded_start.index("ensure_guarded_position_monitoring"),
        )
        self.assertLess(
            guarded_start.index("ensure_guarded_position_monitoring"),
            guarded_start.index("claim_stage_only_pause"),
        )
        self.assertLess(
            guarded_start.index("claim_stage_only_pause"),
            guarded_start.index('docker compose up -d --no-build --no-recreate --no-deps'),
        )

        stop_engine = content.split("stop_current_autotrade_engine() {", 1)[1].split(
            "\n}\n\nverify_activation_release_ready()", 1
        )[0]
        self.assertIn('request("/api/autotrade/control-state")', stop_engine)
        self.assertNotIn('request("/api/autotrade/state")', stop_engine)
        self.assertIn("except (TimeoutError, urllib.error.URLError):", stop_engine)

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
        self.assertIn('rewrite-env-commit', content)
        self.assertIn('--source-env-path "$backup_path/kiwoom.rest.execution.env"', content)
        self.assertIn(
            '"$PROJECT_ROOT/tmp/private_runtime_rollback.required"',
            content,
        )
        self.assertIn(
            "live_deploy_control.py verify-execution-universe",
            content,
        )
        self.assertIn(
            'sudo chown "$(id -un):$(id -gn)" "$runtime_scan_path"',
            content,
        )
        self.assertIn(
            '--runtime-scan-path "$runtime_scan_path"',
            content,
        )
        self.assertIn("new_buy_brakes=retained", content)
        rollback_body = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]
        self.assertNotIn('rm -f -- "$pause_path"', rollback_body)
        self.assertIn("ensure_guarded_position_monitoring()", content)
        guarded_python = content.split(
            "ensure_guarded_position_monitoring() {\n"
            "  docker compose exec -T trading-api python - <<'PY'\n",
            1,
        )[1].split("\nPY\n}", 1)[0]
        compile(guarded_python, "ensure_guarded_position_monitoring", "exec")
        self.assertIn("from zoneinfo import ZoneInfo", guarded_python)
        self.assertIn("time as clock_time", guarded_python)
        self.assertIn(
            '"http://127.0.0.1:8200/api/autotrade/start"',
            content,
        )
        self.assertIn('"http://127.0.0.1:8200/api/gateway/status"', content)
        self.assertIn(
            'if gateway.get("durable_buy_brake_engaged") is not True:',
            content,
        )
        self.assertIn('str(state.get("last_cycle_status") or "").upper() == "OK"', content)
        self.assertIn('"action": "reused_fresh_guarded_cycle"', content)
        self.assertIn("fresh_limit_seconds = 300 if continuous_market else 1800", content)
        self.assertIn("0 <= last_cycle_age <= fresh_limit_seconds", content)
        self.assertIn('state.get("cycle_stalled") is True', guarded_python)
        self.assertIn(
            '"http://127.0.0.1:8200/api/autotrade/stop"', guarded_python
        )
        self.assertIn('action = "restarted_stale_guarded"', guarded_python)
        self.assertIn("stale guarded engine did not stop through the API", guarded_python)
        self.assertIn("cycle_is_current", content)
        self.assertIn("current position-monitoring cycle within 420 seconds", content)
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
            content.index("activation_audit=compact phase=paused"),
        )
        self.assertLess(
            content.index("paused-live-audit"),
            content.index("aws_deploy_verified"),
        )

    def test_private_deploy_quiesces_and_reconciles_before_runtime_recreation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        fences = content.index(
            "set_current_new_buys_pause true aws_deploy_prebuild"
        )
        scheduler_stop = content.index(
            "stop_private_scheduler_for_handoff", fences
        )
        quiesce = content.index("quiesce_private_runtime_for_handoff", fences)
        pre_receipt = content.index("capture_private_handoff_receipt pre", quiesce)
        recreate = content.index(
            "docker compose up -d --no-build --force-recreate --wait", pre_receipt
        )
        post_receipt = content.index("capture_private_handoff_receipt post", recreate)
        compare_receipts = content.index("compare_private_handoff_receipts", post_receipt)
        scheduler_recreate = content.index(
            "docker compose up -d --no-build --force-recreate --wait trading-scheduler",
            compare_receipts,
        )

        self.assertLess(fences, scheduler_stop)
        self.assertLess(scheduler_stop, quiesce)
        self.assertLess(quiesce, pre_receipt)
        self.assertLess(pre_receipt, recreate)
        self.assertLess(recreate, post_receipt)
        self.assertLess(post_receipt, compare_receipts)
        self.assertLess(compare_receipts, scheduler_recreate)

        quiesce_body = content.split(
            "quiesce_private_runtime_for_handoff() {", 1
        )[1].split("\n}\n\ncapture_private_handoff_receipt()", 1)[0]
        self.assertIn("stop_current_autotrade_engine", quiesce_body)
        self.assertIn('state.get("is_engine_active") is False', quiesce_body)
        self.assertIn('state.get("cycle_stalled") is not True', quiesce_body)
        self.assertIn("last_cycle_at > baseline_last_cycle_at", quiesce_body)
        self.assertIn("terminal cycle receipt", quiesce_body)

        scheduler_stop_body = content.split(
            "stop_private_scheduler_for_handoff() {", 1
        )[1].split("\n}\n\nrecover_stopped_trading_api_for_private_handoff()", 1)[0]
        self.assertIn('docker stop --time 30 "$scheduler_container_id"', scheduler_stop_body)
        self.assertIn('[[ "$status" == "exited" ]]', scheduler_stop_body)

        rollback_body = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]
        self.assertIn('[[ ! -f "$handoff_pre_receipt_path" ]]', rollback_body)
        self.assertIn("private_handoff_pre_receipt=missing recovery_reconciliation=required", rollback_body)
        self.assertNotIn("capture_private_handoff_receipt pre", rollback_body)
        self.assertIn('rollback_failures+=("rollback_exact_reconcile")', rollback_body)
        self.assertIn('[[ "$rollback_reconcile_ok" -ne 1 ]]', rollback_body)

    def test_stage_only_uses_exact_private_handoff_before_service_continuation(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        backup_index = content.index('backup_root="${KSTOCK_DEPLOY_BACKUP_ROOT')
        private_main = content.rfind(
            'if [[ "$private_scope" -eq 1 && "$activate_staged" -eq 0 ]]; then',
            0,
            backup_index,
        )
        stage_brakes = content.index(
            'if [[ "$stage_only" -eq 1 ]]; then', private_main
        )
        api_pause = content.index(
            "set_current_new_buys_pause true aws_deploy_stage_only", stage_brakes
        )
        quiesce = content.index("quiesce_private_runtime_for_handoff", api_pause)
        prepare_pre = content.index("private-handoff-pre-prepare.json", quiesce)
        pre_receipt = content.index("capture_private_handoff_receipt pre", prepare_pre)
        recreate = content.index(
            "docker compose up -d --no-build --force-recreate --wait", pre_receipt
        )
        post_receipt = content.index("capture_private_handoff_receipt post", recreate)
        compare = content.index("compare_private_handoff_receipts", post_receipt)
        scheduler = content.index(
            "docker compose up -d --no-build --force-recreate --wait trading-scheduler",
            compare,
        )
        staged_result = content.index("result=staged", scheduler)

        self.assertLess(stage_brakes, api_pause)
        self.assertLess(api_pause, quiesce)
        self.assertLess(quiesce, prepare_pre)
        self.assertLess(prepare_pre, pre_receipt)
        self.assertLess(pre_receipt, recreate)
        self.assertLess(recreate, post_receipt)
        self.assertLess(post_receipt, compare)
        self.assertLess(compare, scheduler)
        self.assertLess(scheduler, staged_result)
        stage_success = content[scheduler:staged_result]
        self.assertIn("verify_stage_only_runtime", stage_success)
        self.assertNotIn("release_transient_deploy_pause", stage_success)
        self.assertNotIn("release_stage_only_pause", stage_success)
        self.assertIn("brakes=retained", content[staged_result : staged_result + 250])

        engage = content.split("engage_file_brake() {", 1)[1].split(
            "\n}\n\npause_owned_by_stage_only()", 1
        )[0]
        self.assertIn('[[ -e "$target" ]] ||', engage)
        claim = content.split("claim_stage_only_pause() {", 1)[1].split(
            "\n}\n\nrelease_stage_owned_pause()", 1
        )[0]
        self.assertIn("if pause_owned_by_stage_only; then", claim)

        source = (ROOT / "scripts" / "run_aws_source_handoff.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('cmp -s "$durable_brake" "$durable_adoption_marker"', source)
        self.assertIn('cmp -s "$pause_path" "$stage_pause_marker"', source)

    def test_private_handoff_receipt_fails_closed_on_ambiguous_identity(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        helper = content.split("capture_private_handoff_receipt() {", 1)[1].split(
            "\n}\n\ncompare_private_handoff_receipts()", 1
        )[0]

        self.assertIn("status = 'RESERVED'", helper)
        self.assertIn("unresolved REST order reservation", helper)
        self.assertIn("working order is missing an exact broker order number", helper)
        self.assertIn("working order has malformed remaining quantity", helper)
        self.assertIn("working order is not from the current KST session", helper)
        self.assertIn("original_order_no", helper)
        self.assertIn("working-order count disagrees with broker-synced state", helper)
        self.assertIn("hashlib.sha256", helper)
        self.assertIn('broker_rows = prepare.get("open_orders")', helper)
        self.assertIn('order_history = prepare.get("order_history")', helper)
        self.assertNotIn('checks.get("autotrade_state")', helper)
        self.assertIn('"holdings": holdings', helper)
        self.assertIn('"order_type": order_type', helper)
        self.assertNotIn('state.get("live_open_orders_count")', helper)
        self.assertNotIn("08:30", helper)
        self.assertNotIn("15:45", helper)

        compare = content.split("compare_private_handoff_receipts() {", 1)[1].split(
            "\n}\n\n", 1
        )[0]
        self.assertIn("account_fingerprint", compare)
        self.assertIn("session_date", compare)
        self.assertIn("working_orders", compare)
        self.assertIn("local_pending", compare)
        self.assertIn('"holdings"', compare)

        today_check = (ROOT / "scripts" / "today_real_trade_check.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("data = _unwrap_data(payload)", today_check)
        self.assertIn('"endpoint_checks": [check.__dict__', today_check)

    def test_private_handoff_receipt_executes_for_empty_reconciled_state(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        helper = content.split("capture_private_handoff_receipt() {", 1)[1].split(
            "\n}\n\ncompare_private_handoff_receipts()", 1
        )[0]
        python_source = helper.split("<<'PY'\n", 1)[1].split("\nPY", 1)[0]
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            report = root / "report.json"
            control = root / "control.json"
            orders = root / "orders.json"
            journal = root / "orders.sqlite3"
            env = root / "execution.env"
            receipt = root / "receipt.json"
            report.write_text(
                json.dumps(
                    {
                        "endpoint_checks": [
                            {
                                "name": "account_prepare",
                                "ok": True,
                                "data": {
                                    "prepare_completed": True,
                                    "account_queries_complete": True,
                                    "financial_snapshot_ready": True,
                                    "connected": True,
                                    "server_mode": "real",
                                    "auth_status": "ready",
                                    "resolved_account_no": "1234567890",
                                    "open_orders": [],
                                    "order_history": [],
                                    "holdings": [],
                                },
                            },
                            {
                                "name": "account_auth_status",
                                "ok": True,
                                "data": {
                                    "connected": True,
                                    "financial_snapshot_ready": True,
                                    "server_mode": "real",
                                    "auth_status": "ready",
                                    "resolved_account_no": "1234567890",
                                    "open_orders": [],
                                },
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            control_payload = {
                "generated_at": "2026-08-26T13:00:00+09:00",
                "engine_state": "STOPPED",
                "is_engine_active": False,
                "mode": "real",
                "context_brake_enabled": False,
                "context_feed_status": None,
                "last_cycle_status": "STOPPED",
                "last_cycle_at": "2026-08-26T12:59:00+09:00",
                "cycle_stalled": False,
                "cycle_stalled_reason": None,
                "new_buys_paused": True,
                "sell_only": True,
                "new_buys_paused_reason": "aws_deploy",
                "live_positions_count": 0,
                "positions_open": 0,
                "pending_orders_count": 0,
                "working_live_orders_count": 0,
            }
            self.assertEqual(
                set(control_payload),
                {
                    "generated_at", "engine_state", "is_engine_active", "mode",
                    "context_brake_enabled", "context_feed_status", "last_cycle_status",
                    "last_cycle_at", "cycle_stalled", "cycle_stalled_reason",
                    "new_buys_paused", "sell_only", "new_buys_paused_reason",
                    "live_positions_count", "positions_open", "pending_orders_count",
                    "working_live_orders_count",
                },
            )
            control.write_text(json.dumps(control_payload), encoding="utf-8")
            orders.write_text(json.dumps({"orders": []}), encoding="utf-8")
            env.write_text("KIWOOM_REST_TRADING_ACCOUNT_NO=1234567890\n", encoding="utf-8")
            connection = sqlite3.connect(journal)
            try:
                connection.execute(
                    """
                    CREATE TABLE rest_pilot_order_intents (
                        idempotency_key TEXT, code TEXT, side TEXT, status TEXT,
                        broker_order_no TEXT, original_order_no TEXT,
                        created_at TEXT, updated_at TEXT
                    )
                    """
                )
                connection.commit()
            finally:
                connection.close()

            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    python_source,
                    "pre",
                    str(report),
                    str(control),
                    str(orders),
                    str(journal),
                    str(env),
                    str(receipt),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(payload["working_orders"], [])
            self.assertEqual(payload["local_pending"], [])

            # A current recovery baseline may truthfully observe inactive ERROR;
            # ordinary deploy/rollback and recovery-after remain STOPPED-only.
            recovery_control = dict(control_payload, engine_state="ERROR")
            control.write_text(json.dumps(recovery_control), encoding="utf-8")
            for phase, accepted in (("pre", False), ("post", False), ("rollback", False),
                                    ("recovery-before", True), ("recovery-after", False)):
                with self.subTest(recovery_phase=phase):
                    recovered = subprocess.run(
                        [sys.executable, "-c", python_source, phase, str(report), str(control),
                         str(orders), str(journal), str(env), str(receipt)],
                        capture_output=True, text=True, encoding="utf-8", check=False,
                    )
                    self.assertEqual(recovered.returncode == 0, accepted, recovered.stderr)
                    if accepted:
                        recovery_payload = json.loads(receipt.read_text(encoding="utf-8"))
                        self.assertEqual(recovery_payload["engine_state"], "ERROR")
                        self.assertEqual(recovery_payload["phase"], "recovery-before")
            control.write_text(json.dumps(control_payload), encoding="utf-8")

            # HTTP success and empty arrays must not turn an incomplete
            # broker snapshot into a valid empty-account handoff receipt.
            original_report = report.read_text(encoding="utf-8")
            original_receipt = receipt.read_bytes()
            for field, bad_value in (
                ("prepare_completed", False), ("account_queries_complete", False),
                ("financial_snapshot_ready", False), ("connected", False),
                ("server_mode", "mock"), ("auth_status", "error"),
                ("resolved_account_no", "9999999999"),
            ):
                with self.subTest(incomplete_prepare=field):
                    broken = json.loads(original_report)
                    broken["endpoint_checks"][0]["data"][field] = bad_value
                    report.write_text(json.dumps(broken), encoding="utf-8")
                    rejected = subprocess.run(
                        [sys.executable, "-c", python_source, "pre", str(report),
                         str(control), str(orders), str(journal), str(env), str(receipt)],
                        capture_output=True, text=True, encoding="utf-8", check=False,
                    )
                    self.assertNotEqual(rejected.returncode, 0)
                    self.assertIn("account", rejected.stderr)
                    self.assertEqual(receipt.read_bytes(), original_receipt)
            report.write_text(original_report, encoding="utf-8")

            session_date = payload["session_date"]
            receipt_source = python_source

            working_order = {
                "account_no": "1234567890",
                "order_no": "0330001",
                "original_order_no": "",
                "code": "035420",
                "action": "BUY",
                "qty": 2,
                "order_qty": 2,
                "remaining_qty": 1,
                "submitted_price": 200000,
                "status": "PARTIAL",
                "normalized_status": "PARTIAL",
                "broker_mode": "real",
                "fill_pending": True,
                "ts": f"{session_date}T11:00:00+09:00",
            }
            orders.write_text(json.dumps({"orders": [working_order]}), encoding="utf-8")
            report_payload = json.loads(report.read_text(encoding="utf-8"))
            prepare_data = report_payload["endpoint_checks"][0]["data"]
            prepare_data["order_history"] = []
            prepare_data["holdings"] = [
                {"code": "005930", "qty": 3, "sellable_qty": 2}
            ]
            prepare_data["open_orders"] = [dict(working_order)]
            report.write_text(json.dumps(report_payload), encoding="utf-8")
            control.write_text(
                json.dumps(
                    {
                        "engine_state": "STOPPED",
                        "is_engine_active": False,
                        "cycle_stalled": False,
                        "new_buys_paused": True,
                        "working_live_orders_count": 1,
                        "pending_orders_count": 1,
                        "live_positions_count": 1,
                    }
                ),
                encoding="utf-8",
            )
            connection = sqlite3.connect(journal)
            try:
                connection.execute(
                    "INSERT INTO rest_pilot_order_intents VALUES ('intent-working', '035420', 'buy', 'SUBMITTED', '0330001', 'rest-general-buy-request-identity', ?, ?)",
                    (session_date, session_date),
                )
                connection.commit()
            finally:
                connection.close()
            exact = subprocess.run(
                [
                    sys.executable, "-c", receipt_source, "pre", str(report),
                    str(control), str(orders), str(journal), str(env), str(receipt),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(exact.returncode, 0, exact.stderr)
            exact_payload = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(
                exact_payload["holdings"],
                [{"code": "005930", "qty": 3, "sellable_qty": 2}],
            )
            self.assertEqual(exact_payload["working_orders"][0]["order_type"], "LIMIT")
            report_payload["endpoint_checks"][0]["data"]["open_orders"][0][
                "submitted_price"
            ] = 199000
            report.write_text(json.dumps(report_payload), encoding="utf-8")
            conflict = subprocess.run(
                [
                    sys.executable, "-c", receipt_source, "pre", str(report),
                    str(control), str(orders), str(journal), str(env), str(receipt),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(conflict.returncode, 0)
            self.assertIn("exact local pending identities", conflict.stderr)
            self.assertEqual(payload["session_date"], payload["session_date"][:10])
            self.assertNotIn("1234567890", receipt.read_text(encoding="utf-8"))

    def test_private_handoff_reconciles_terminal_broker_history_before_receipt(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        reconcile_helper = content.split(
            "reconcile_private_handoff_order_store() {", 1
        )[1].split("\n}\n\ncapture_private_handoff_receipt()", 1)[0]
        reconcile_source = reconcile_helper.split("<<'PY'\n", 1)[1].split("\nPY", 1)[0]
        receipt_helper = content.split("capture_private_handoff_receipt() {", 1)[1].split(
            "\n}\n\ncompare_private_handoff_receipts()", 1
        )[0]
        receipt_source = receipt_helper.split("<<'PY'\n", 1)[1].split("\nPY", 1)[0]
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            session_date = datetime.now(timezone(timedelta(hours=9))).date().isoformat()
            report = root / "report.json"
            control = root / "control.json"
            orders = root / "orders.json"
            journal = root / "orders.sqlite3"
            env = root / "execution.env"
            receipt = root / "receipt.json"
            history = []
            local_orders = []
            for order_no, code in (("0229344", "005930"), ("0230006", "000660")):
                history.append(
                    {
                        "source": "ka10076",
                        "account_no": "1234567890",
                        "order_no": order_no,
                        "original_order_no": "",
                        "code": code,
                        "action": "buy",
                        "status": "FILLED",
                        "order_qty": 1,
                        "remaining_qty": 0,
                        "filled_qty_total": 1,
                        "submitted_price": 70000,
                        "order_date": session_date,
                    }
                )
                local_orders.append(
                    {
                        "account_no": "1234567890",
                        "order_id": order_no,
                        "code": code,
                        "action": "BUY",
                        "qty": 1,
                        "order_qty": 1,
                        "status": "SUBMITTED",
                        "normalized_status": "SUBMITTED",
                        "broker_mode": "real",
                        "fill_pending": True,
                        "ts": f"{session_date}T10:00:00+09:00",
                    }
                )
            report.write_text(
                json.dumps(
                    {
                        "endpoint_checks": [
                            {
                                "name": "account_prepare",
                                "ok": True,
                                "data": {
                                    "prepare_completed": True,
                                    "account_queries_complete": True,
                                    "financial_snapshot_ready": True,
                                    "connected": True,
                                    "server_mode": "real",
                                    "auth_status": "ready",
                                    "resolved_account_no": "1234567890",
                                    "open_orders": [],
                                    "order_history": history,
                                    "holdings": [],
                                },
                            },
                            {
                                "name": "account_auth_status",
                                "ok": True,
                                "data": {
                                    "connected": True,
                                    "financial_snapshot_ready": True,
                                    "server_mode": "real",
                                    "auth_status": "ready",
                                    "resolved_account_no": "1234567890",
                                },
                            },
                            {"name": "autotrade_state", "ok": False, "error": "timeout"},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            control.write_text(
                json.dumps(
                    {
                        "engine_state": "STOPPED",
                        "is_engine_active": False,
                        "cycle_stalled": False,
                        "new_buys_paused": True,
                        "working_live_orders_count": 0,
                        "pending_orders_count": 2,
                        "live_positions_count": 0,
                    }
                ),
                encoding="utf-8",
            )
            orders.write_text(json.dumps({"orders": local_orders}), encoding="utf-8")
            env.write_text("KIWOOM_REST_TRADING_ACCOUNT_NO=1234567890\n", encoding="utf-8")
            connection = sqlite3.connect(journal)
            try:
                connection.execute(
                    """
                    CREATE TABLE rest_pilot_order_intents (
                        idempotency_key TEXT, code TEXT, side TEXT, status TEXT,
                        broker_order_no TEXT, original_order_no TEXT,
                        created_at TEXT, updated_at TEXT
                    )
                    """
                )
                for order_no, code in (("0229344", "005930"), ("0230006", "000660")):
                    connection.execute(
                        "INSERT INTO rest_pilot_order_intents VALUES (?, ?, 'buy', 'SUBMITTED', ?, 'rest-general-buy-request-identity', ?, ?)",
                        (f"intent-{order_no}", code, order_no, session_date, session_date),
                    )
                connection.commit()
            finally:
                connection.close()

            reconcile = subprocess.run(
                [sys.executable, "-c", reconcile_source, str(report), str(orders)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(reconcile.returncode, 0, reconcile.stderr)
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    receipt_source,
                    "pre",
                    str(report),
                    str(control),
                    str(orders),
                    str(journal),
                    str(env),
                    str(receipt),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(payload["working_orders"], [])
            self.assertEqual(payload["local_pending"], [])

    def test_private_handoff_normalizes_root_owned_order_store_before_host_reconcile(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        access_helper = content.split(
            "prepare_private_handoff_order_store_access() {", 1
        )[1].split("\n}\n\nreconcile_private_handoff_order_store()", 1)[0]
        reconcile_helper = content.split(
            "reconcile_private_handoff_order_store() {", 1
        )[1].split("\n}\n\ncapture_private_handoff_receipt()", 1)[0]
        receipt_helper = content.split(
            "capture_private_handoff_receipt() {", 1
        )[1].split("\n}\n\ncompare_private_handoff_receipts()", 1)[0]

        self.assertIn("sudo -n python3", access_helper)
        self.assertIn("os.O_NOFOLLOW", access_helper)
        self.assertIn("os.fchown", access_helper)
        self.assertIn("os.fchmod(descriptor, 0o600)", access_helper)
        self.assertIn("prepare_private_handoff_order_store_access", reconcile_helper)
        self.assertIn("prepare_private_handoff_order_store_access", receipt_helper)

    def test_private_handoff_rollback_restores_guarded_monitoring_behind_fences(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )
        rollback = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]

        reconcile = rollback.index("rollback-account-prepare.log")
        guarded_restore = rollback.index(
            "restore_guarded_monitoring_after_handoff_failure", reconcile
        )
        self.assertGreater(guarded_restore, reconcile)
        self.assertIn("rollback_exact_reconcile", rollback)
        self.assertIn(
            'compare_private_handoff_receipts "$handoff_pre_receipt_path"',
            rollback,
        )
        self.assertIn('"${#rollback_failures[@]}" -eq 0', rollback)
        self.assertIn('engage_file_brake "$durable_buy_brake_path"', rollback)
        self.assertIn('engage_file_brake "$pause_path"', rollback)

    def test_entry_evidence_online_backup_follows_quiescence_and_never_rewinds_on_rollback(self) -> None:
        content = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        backup = content.index('scripts/review_entry_evidence.py --project-root /app')
        self.assertLess(content.index('docker stop --time 30 "$handoff_trading_container_id"'), backup)
        self.assertLess(backup, content.index('phase=activate"'))
        self.assertIn('--backup "/app/tmp/$evidence_backup_name"', content)
        rollback = content.split("rollback_private_runtime() {", 1)[1].split(
            "\n}\n\ncleanup()", 1
        )[0]
        self.assertNotIn("entry_evidence.forensic.sqlite3", rollback)

    def test_default_output_is_compact_and_detailed_output_goes_to_logs(self) -> None:
        content = (ROOT / "scripts" / "run_aws_deploy_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('>"$LOG_PATH" 2>&1', content)
        self.assertIn('>>"$LOG_PATH" 2>&1', content)
        self.assertIn("result=ok backup=", content)

    def test_apt_maintenance_window_avoids_korean_market_hours(self) -> None:
        daily = (
            ROOT / "deployment" / "systemd" / "kiwom-apt-daily.timer.conf"
        ).read_text(encoding="utf-8")
        upgrade = (
            ROOT
            / "deployment"
            / "systemd"
            / "kiwom-apt-daily-upgrade.timer.conf"
        ).read_text(encoding="utf-8")
        installer = (
            ROOT / "scripts" / "install_aws_apt_maintenance_window.sh"
        ).read_text(encoding="utf-8")

        self.assertIn("OnCalendar=*-*-* 17:30:00 UTC", daily)
        self.assertIn("OnCalendar=*-*-* 18:30:00 UTC", upgrade)
        self.assertIn("Persistent=false", daily)
        self.assertIn("Persistent=false", upgrade)
        self.assertIn(
            "refusing to reschedule while ${unit} is active",
            installer,
        )
        self.assertIn(
            "systemctl restart apt-daily.timer apt-daily-upgrade.timer",
            installer,
        )


from scripts.recover_aws_failed_handoff import IDENTITY_FIELDS, OFFLINE_STOP, compare_receipts, embedded_python, key_values


class FailedHandoffRecoveryTests(unittest.TestCase):
    def test_recovery_accepts_already_stopped_but_never_active_missing_pre_baseline(self) -> None:
        from scripts.recover_aws_failed_handoff import recovery_baseline
        for state in ("ERROR", "STOPPED"):
            self.assertEqual(recovery_baseline({"engine_state": state}, None), state)
        for state in ("RUNNING", "PAUSED", None):
            with self.assertRaises(RuntimeError):
                recovery_baseline({"engine_state": state}, None)
        with self.assertRaises(RuntimeError):
            recovery_baseline({"engine_state": "ERROR"}, {})

    def test_recovery_binds_each_service_to_saved_revision_and_private_api_to_rollback(self) -> None:
        from scripts.recover_aws_failed_handoff import verify_source_revision
        def image(revision):
            return {"Config": {"Labels": {"org.opencontainers.image.revision": revision}}}
        verify_source_revision("morning-pipeline", image("publisher"), image("publisher"), "private")
        verify_source_revision("trading-api", image("private"), image("private"), "private")
        for service, actual, saved, commit in (
            ("morning-pipeline", "other", "publisher", "private"),
            ("trading-api", "publisher", "publisher", "private"),
            ("morning-pipeline", None, None, "private"),
        ):
            with self.assertRaises(RuntimeError):
                verify_source_revision(service, image(actual), image(saved), commit)

    def test_fresh_collection_checks_live_guard_not_old_pipeline_success(self) -> None:
        from contextlib import redirect_stdout
        from copy import deepcopy
        harness = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        source = embedded_python(harness, "verify_fresh_collection_guard")
        now = datetime.now(timezone.utc)
        scheduler = {"status": "running", "heartbeat_at": now.isoformat(), "ok": False,
                     "last_pipeline": {"ok": False}}
        runtime = {
            "gateway_status": {"connected": True, "financial_snapshot_ready": True,
                               "account_resolved": True, "durable_buy_brake_engaged": True,
                               "live_open_orders_count": 0},
            "control_state": {"is_engine_active": True, "mode": "real", "engine_state": "PAUSED",
                              "last_cycle_status": "OK", "cycle_stalled": False,
                              "last_cycle_at": now.isoformat(), "new_buys_paused": True,
                              "live_positions_count": 15, "pending_orders_count": 0,
                              "working_live_orders_count": 0},
        }
        def evaluate(status, private):
            with patch("pathlib.Path.read_text", return_value=json.dumps(status)), \
                 patch("scripts.check_linux_pipeline_health.probe_private_runtime", return_value=private), \
                 redirect_stdout(io.StringIO()):
                exec(compile(source, "fresh-collection-guard", "exec"), {})
        evaluate(scheduler, runtime)
        for section, key, value in (
            ("gateway_status", "connected", False), ("gateway_status", "live_open_orders_count", 1),
            ("gateway_status", "durable_buy_brake_engaged", False),
            ("control_state", "pending_orders_count", 1), ("control_state", "new_buys_paused", False),
            ("control_state", "cycle_stalled", True), ("control_state", "is_engine_active", False),
            ("control_state", "last_cycle_at", (now - timedelta(hours=1)).isoformat()),
        ):
            bad = deepcopy(runtime)
            bad[section][key] = value
            with self.subTest(section=section, key=key), self.assertRaises(SystemExit):
                evaluate(scheduler, bad)
        with self.assertRaises(SystemExit):
            evaluate(dict(scheduler, heartbeat_at=(now - timedelta(minutes=4)).isoformat()), runtime)
    def test_recovery_extracts_real_redirected_control_and_nested_receipt_scripts(self) -> None:
        harness = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        for function in ("capture_private_handoff_control_state", "capture_private_handoff_receipt"):
            with self.subTest(function=function):
                source = embedded_python(harness, function)
                compile(source, function, "exec")
                self.assertIn("import json", source)
        receipt = embedded_python(harness, "capture_private_handoff_receipt")
        self.assertIn('"holdings": holdings', receipt)
        self.assertIn("os.replace(temporary, output)", receipt)

    def test_explicit_fresh_public_collection_keeps_normal_private_gates(self) -> None:
        harness = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        source = (ROOT / "scripts/run_aws_source_handoff.sh").read_text(encoding="utf-8")
        self.assertIn("--refresh-public-data requires full mode", source)
        self.assertIn('KSTOCK_DEPLOY_REFRESH_PUBLIC_DATA="$REFRESH_PUBLIC_DATA"', source)
        fresh = harness.index("python scripts/recover_linux_publication.py --project-root /app --fresh-collection")
        self.assertLess(harness.index("compare_private_handoff_receipts >>"), fresh)
        self.assertLess(fresh, harness.index("deploy=failed phase=verify-anomaly-v2"))
        self.assertLess(fresh, harness.index("deploy=failed phase=paused-live-audit"))
        self.assertIn("KIWOOM_REST_TRADING_LIVE_ORDERS=0", harness[fresh - 400:fresh])

    def test_current_recovery_preserves_every_private_identity(self) -> None:
        harness = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        before = self._financial_receipt("recovery-before")
        before.update(phase="recovery-before", engine_state="ERROR")
        after = dict(before, phase="recovery-after", engine_state="STOPPED")
        compare_receipts(before, after, harness=harness)
        for field in (*IDENTITY_FIELDS, "phase", "engine_state"):
            with self.subTest(field=field):
                with self.assertRaises(RuntimeError):
                    compare_receipts(before, dict(after, **{field: "changed"}), harness=harness)
        with self.assertRaises(RuntimeError):
            compare_receipts(dict(before, phase="pre"), after, harness=harness)
        stopped_before = dict(before, engine_state="STOPPED")
        compare_receipts(stopped_before, after, baseline_state="STOPPED", harness=harness)
        with self.assertRaises(RuntimeError):
            compare_receipts(stopped_before, dict(after, journal_count="different"), baseline_state="STOPPED", harness=harness)

    @staticmethod
    def _financial_receipt(phase, *, day="2026-10-30", clock="23:55:00"):
        return {"schema": "kstock.private-handoff.v1", "phase": phase, "engine_state": "STOPPED",
                "observed_at": f"{day}T{clock}+09:00", "session_date": day,
                "account_fingerprint": "a" * 64, "holdings_count": 1,
                "holdings": [{"code": "005930", "qty": 5, "sellable_qty": 5}],
                "working_orders": [], "local_pending": [], "journal_count": 17,
                "journal_updated_at": "2026-10-30T12:00:00+09:00"}

    def test_sealed_harness_comparison_executes_for_idle_kst_day_boundary(self) -> None:
        from contextlib import redirect_stdout
        harness = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        source = embedded_python(harness, "compare_private_handoff_receipts")
        before = self._financial_receipt("pre")
        after = self._financial_receipt("rollback", day="2026-10-31", clock="00:01:00")
        with TemporaryDirectory() as temp:
            paths = [Path(temp) / name for name in ("pre.json", "rollback.json")]
            for path, receipt in zip(paths, (before, after)):
                path.write_text(json.dumps(receipt), encoding="utf-8")
            with patch.object(sys, "argv", ["comparison", *map(str, paths)]), redirect_stdout(io.StringIO()) as output:
                exec(compile(source, "sealed-handoff-comparison", "exec"), {"__name__": "__main__"})
            self.assertIn("private_handoff_receipts=matched", output.getvalue())
            after["holdings"][0]["qty"] += 1
            paths[1].write_text(json.dumps(after), encoding="utf-8")
            with patch.object(sys, "argv", ["comparison", *map(str, paths)]), self.assertRaises(SystemExit):
                exec(compile(source, "sealed-handoff-comparison", "exec"), {"__name__": "__main__"})

    def test_shared_comparison_rejects_financial_differences_and_unbound_or_backward_observations(self) -> None:
        from scripts.recover_aws_failed_handoff import compare_handoff_identity
        harness = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        before = self._financial_receipt("pre")
        after = self._financial_receipt("rollback", day="2026-10-31", clock="00:01:00")
        compare_handoff_identity(before, after, harness)
        # An aware UTC timestamp is also bound by its actual KST calendar day.
        compare_handoff_identity(before, dict(after, observed_at="2026-10-30T15:01:00+00:00"), harness)
        for field in IDENTITY_FIELDS:
            bad = copy.deepcopy(after)
            bad[field] = "changed"
            with self.subTest(mismatch=field), self.assertRaises(RuntimeError):
                compare_handoff_identity(before, bad, harness)
            for value in (None, "missing"):
                pair = [copy.deepcopy(receipt) for receipt in (before, after)]
                for receipt in pair:
                    if value is None:
                        receipt[field] = None
                    else:
                        receipt.pop(field)
                with self.subTest(missing=field, value=value), self.assertRaises(RuntimeError):
                    compare_handoff_identity(*pair, harness)
        for field in ("qty", "sellable_qty"):
            bad = copy.deepcopy(after)
            bad["holdings"][0][field] += 1
            with self.subTest(holding=field), self.assertRaises(RuntimeError):
                compare_handoff_identity(before, bad, harness)
            pair = [copy.deepcopy(receipt) for receipt in (before, after)]
            for receipt in pair:
                receipt["holdings"][0].pop(field)
            with self.subTest(missing_holding=field), self.assertRaises(RuntimeError):
                compare_handoff_identity(*pair, harness)
        for field, value in (("account_fingerprint", ""), ("holdings", [{}]),
                             ("holdings_count", True), ("journal_updated_at", "")):
            pair = [dict(receipt, **{field: value}) for receipt in (before, after)]
            with self.subTest(malformed_identity=field), self.assertRaises(RuntimeError):
                compare_handoff_identity(*pair, harness)
        for overrides in (
            {"session_date": "20261031"}, {"session_date": "2026-02-30"},
            {"observed_at": "2026-10-30T23:59:00+09:00"}, {"observed_at": "2026-10-31T00:01:00"},
            {"observed_at": "invalid"}, {"observed_at": None},
        ):
            with self.subTest(observation=overrides), self.assertRaises(RuntimeError):
                compare_handoff_identity(before, dict(after, **overrides), harness)
        with self.assertRaises(RuntimeError):
            compare_handoff_identity(after, before, harness)
        with self.assertRaises(RuntimeError):
            compare_handoff_identity(before, dict(before, observed_at="2026-10-30T23:54:00+09:00"), harness)
        for field in ("working_orders", "local_pending"):
            pair = [copy.deepcopy(receipt) for receipt in (before, after)]
            for receipt in pair:
                receipt[field] = [{"code": "005930", "qty": 1}]
            with self.subTest(pending=field), self.assertRaises(RuntimeError):
                compare_handoff_identity(*pair, harness)
            # The original same-session exact comparison is still permitted;
            # capture remains responsible for full current-session matching.
            same_day = copy.deepcopy(pair[0])
            same_day["observed_at"] = "2026-10-30T23:56:00+09:00"
            compare_handoff_identity(pair[0], same_day, harness)

    def test_date_only_rollback_recovery_requires_real_pre_post_rollback_and_stopped_current_baseline(self) -> None:
        from scripts.recover_aws_failed_handoff import historical_recovery_receipt, recovery_baseline, compare_handoff_identity
        harness = (ROOT / "scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
        pre = self._financial_receipt("pre")
        post = self._financial_receipt("post", clock="23:56:00")
        rollback = self._financial_receipt("rollback", day="2026-10-31", clock="01:25:00")
        with TemporaryDirectory() as temp, patch("scripts.recover_aws_failed_handoff.owned_regular", side_effect=lambda path: path.read_bytes()):
            backup = Path(temp)
            def save(receipts):
                for phase, receipt in zip(("pre", "post", "rollback"), receipts):
                    (backup / f"private-handoff-{phase}.json").write_text(json.dumps(receipt), encoding="utf-8")
            save((pre, post, rollback))
            historical = historical_recovery_receipt(backup, "rollback_exact_reconcile", harness)
            self.assertEqual(historical, rollback)
            current = self._financial_receipt("recovery-before", day="2026-10-31", clock="02:00:00")
            self.assertEqual(recovery_baseline(current, historical), "STOPPED")
            compare_handoff_identity(historical, current, harness)
            compare_receipts(current, dict(current, phase="recovery-after", observed_at="2026-10-31T02:01:00+09:00"),
                             baseline_state="STOPPED", harness=harness)
            with self.assertRaises(RuntimeError):
                recovery_baseline(dict(current, engine_state="ERROR"), historical)
            bad_cases = []
            for index, field, value in ((1, "journal_count", 18), (2, "journal_updated_at", "changed"),
                                        (0, "engine_state", "RUNNING"), (1, "phase", "pre"),
                                        (2, "session_date", "2026-10-29")):
                receipts = copy.deepcopy([pre, post, rollback])
                receipts[index][field] = value
                bad_cases.append(receipts)
            for field in ("working_orders", "local_pending"):
                receipts = copy.deepcopy([pre, post, rollback])
                for receipt in receipts:
                    receipt[field] = [{"code": "005930", "qty": 1}]
                bad_cases.append(receipts)
            bad_cases.append([pre, post, self._financial_receipt("rollback", clock="23:57:00")])
            for index, receipts in enumerate(bad_cases):
                save(receipts)
                with self.subTest(case=index), self.assertRaises(RuntimeError):
                    historical_recovery_receipt(backup, "rollback_exact_reconcile", harness)
            save((pre, post, rollback))
            for phase in ("post", "rollback"):
                path = backup / f"private-handoff-{phase}.json"
                original = path.read_bytes()
                path.unlink()
                with self.subTest(missing=phase), self.assertRaises(FileNotFoundError):
                    historical_recovery_receipt(backup, "rollback_exact_reconcile", harness)
                path.write_bytes(original)
            # Existing monitoring-restore and original missing-pre lanes survive.
            save((pre, post, self._financial_receipt("rollback", clock="23:57:00")))
            self.assertIsNotNone(historical_recovery_receipt(backup, "restore_guarded_monitoring", harness))
            (backup / "private-handoff-pre.json").unlink()
            self.assertIsNone(historical_recovery_receipt(backup, "rollback_exact_reconcile", harness))

    def test_marker_identity_rejects_duplicate_fields(self) -> None:
        self.assertEqual(key_values(b"status=retry_required\n"), {"status": "retry_required"})
        with self.assertRaises(RuntimeError):
            key_values(b"status=retry_required\nstatus=ok\n")
        with self.assertRaises(RuntimeError):
            key_values(b"broken\n")

    def test_offline_stop_uses_canonical_transition_not_an_order_or_state_override(self) -> None:
        self.assertIn("service.stop()", OFFLINE_STOP)
        self.assertNotIn("place_buy", OFFLINE_STOP)
        self.assertNotIn("place_sell", OFFLINE_STOP)
        self.assertNotIn("cancel_order", OFFLINE_STOP)
        self.assertNotIn("'engine_state': 'STOPPED'", OFFLINE_STOP)
        self.assertIn("last_cycle_error", OFFLINE_STOP)



class GuardedSourceTransferTests(unittest.TestCase):
    """Run the real pre-grant/recovery flow with a fake broker, Docker and SSH."""

    def setUp(self):
        import contextlib
        from scripts import prepare_guarded_host_transfer as transfer
        self.tool = transfer
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        if os.name == "nt":
            for name, replacement in (("sync_dir", lambda p: None),
                                      ("dispatch_lock", lambda p: contextlib.nullcontext())):
                stub = patch.object(transfer, name, replacement)
                stub.start()
                self.addCleanup(stub.stop)

        class SourceFixture(transfer.Source):
            def __init__(self):
                self.tmp = root
                self.directory = root/"guarded"
                self.directory.mkdir()
                self.ticket = self.directory/"active.json"
                self.pause = root/"linux_autotrade.paused"
                self.marker = self.directory/"scheduler.owner"
                self.durable = root/"live_new_buys.paused"
                self.tx, self.machine, self.receiver, self.commit = "t","aws","wsl","source"
                self.prefix = "guarded:t:"
                self.harness = (ROOT/"scripts/run_aws_deploy_harness.sh").read_text(encoding="utf-8")
                self.now = datetime.now(timezone.utc)
                self.start_time = (self.now - timedelta(hours=1)).isoformat()
                self.financial = FailedHandoffRecoveryTests._financial_receipt("recovery-before")
                self.financial["engine_state"] = "STOPPED"
                self.financial["session_date"] = self.now.astimezone(timezone(timedelta(hours=9))).date().isoformat()
                self.financial["observed_at"] = self.now.isoformat()
                self.active = self.scheduled = True
                self.events = []
                self.fail_at = self.refuse_at = ""
                self.pipe_dead = False
                self.snapshot_ready = True

            def identity(self):
                return {"trading-api":dict(id="a",started=self.start_time,status="running"),
                        "trading-scheduler":dict(id="s",status="running" if self.scheduled else "exited")}

            def proof(self, phase):
                self.events.append(phase)
                challenge = dict(nonce="a" * 64,transaction=self.tx,phase=phase,receiver_machine_id=self.receiver)
                if self.pipe_dead or phase == self.fail_at:
                    raise BrokenPipeError("controller gone")
                reply = dict(challenge,event="fence_proof",held=True,local_v4=True,local_v6=True,
                             docker_v4=True,docker_v6=True,authority_offered=False,decision="hold_withheld")
                if phase == self.refuse_at:
                    reply["nonce"] = "replayed"
                transfer.verify_reply(challenge,reply)
                return reply

            def scheduler(self, ticket, running):
                if running:
                    assert self.pause.exists() and self.durable.exists()
                self.scheduled = running

            def api(self,ticket,op):
                self.events.append(op)
                if op == self.fail_at:
                    self.fail_at = ""
                    self.pipe_dead = True  # every subsequent controller challenge fails
                    self.snapshot_ready = False
                    raise BrokenPipeError("disconnected after STOP")
                if op == "control":
                    return dict(is_engine_active=self.active,engine_state="RUNNING" if self.active else "STOPPED",
                                mode="real",new_buys_paused=True,sell_only=True,new_buys_paused_reason="public_trading_data_not_ready",
                                new_buys_paused_updated_by="linux_autotrade_scheduler",cycle_stalled=False,last_cycle_status="OK",
                                last_cycle_at=datetime.now(timezone.utc).isoformat(),our_stop=not self.active,
                                live_positions_count=1,working_live_orders_count=0,pending_orders_count=0)
                if op == "gateway":
                    return dict(ready=self.snapshot_ready and self.durable.exists(),can_start=True,can_sell=True,
                                account_fingerprint=self.financial["account_fingerprint"])
                if op == "admit":
                    return dict(account_fingerprint=self.financial["account_fingerprint"])
                if op in {"recovery-before","recovery-after"}:
                    assert not self.active and not self.scheduled and self.pause.exists() and self.durable.exists()
                    self.snapshot_ready = True
                    return dict(self.financial,phase=op,observed_at=datetime.now(timezone.utc).isoformat())
                if op in {"stop","start"}:
                    assert not self.scheduled and self.durable.exists()
                    assert self.pause.exists() == (op == "stop")
                    with (self.directory/"dispatch").open("a",encoding="ascii") as sent:
                        sent.write(f"{self.tx} {op}\n")
                    self.active = op == "start"
                return {"ack":True}

        self.source = SourceFixture()

    def test_disconnect_after_stop_recovers_current_pair_without_controller_or_history(self):
        self.source.fail_at = "recovery-before"
        self.assertEqual(self.tool.prepare(self.source), "prepare_aborted_source_recovered")
        ticket = json.loads(self.source.ticket.read_text())
        self.assertEqual(ticket["stage"], "recovered")
        self.assertNotIn("quiesced_source", ticket)
        self.assertEqual(ticket["recovery_before"]["phase"], "recovery-before")
        self.assertEqual(ticket["recovery_after"]["phase"], "recovery-after")
        self.assertTrue(self.source.active and self.source.scheduled and self.source.durable.exists())
        self.assertFalse(self.source.pause.exists())
        self.assertEqual(self.source.events.count("start"), 1)
        self.assertNotIn("source_prepared", self.source.events)
        self.assertFalse(ticket["durable_buy_brake_original"])
        self.assertEqual(ticket["original"]["new_buys_paused_updated_by"], "linux_autotrade_scheduler")
        self.assertEqual(ticket["original"]["new_buys_paused_reason"], "public_trading_data_not_ready")
        self.assertGreater(ticket["verified_cycle_at"], ticket["recovery_after"]["observed_at"])

    def test_bad_receiver_challenge_never_stops_and_pending_handoff_never_restarts(self):
        self.source.refuse_at = "arm"
        with self.assertRaisesRegex(RuntimeError, "pre-grant proof refused"):
            self.tool.prepare(self.source)
        self.assertNotIn("stop",self.source.events)
        self.assertFalse(self.source.ticket.exists())
        self.source.refuse_at = ""
        self.assertEqual(self.tool.prepare(self.source),"source_prepared_grant_withheld")
        ticket = json.loads(self.source.ticket.read_text())
        self.assertEqual(ticket["quiesced_source"]["phase"], "recovery-before")
        self.assertTrue(self.source.pause.exists() and self.source.durable.exists())
        writer_pre = FailedHandoffRecoveryTests._financial_receipt("pre")
        writer_pre.update(session_date=self.source.financial["session_date"],
                          observed_at=datetime.now(timezone.utc).isoformat())
        # The later writer owns capture and shutdown. Only fake those external observations.
        with patch.object(self.tool, "read_writer_pre", return_value=writer_pre), \
                patch.object(self.source, "docker", return_value="exited"):
            self.assertEqual(self.tool.close_pregrant(self.source,ticket,Path("private-handoff-pre.json")),
                             "early_recovery_closed_no_grant")
        with self.assertRaisesRegex(RuntimeError, "grant"):
            self.tool.recover(self.source,json.loads(self.source.ticket.read_text()))
        self.assertNotIn("start", self.source.events)

    def test_interrupted_source_worker_resumes_from_disk_and_rejects_divergent_recovery_pair(self):
        real_api = self.source.api
        def crash(ticket, op):
            if op == "recovery-before":
                raise SystemExit("worker lost")
            return real_api(ticket,op)
        self.source.api = crash
        with self.assertRaises(SystemExit):
            self.tool.prepare(self.source)
        def changed(ticket, op):
            result = real_api(ticket,op)
            if op == "recovery-after":
                result["journal_count"] += 1
            return result
        self.source.api = changed
        with self.assertRaisesRegex(RuntimeError,"journal_count"):
            self.tool.recover(self.source,json.loads(self.source.ticket.read_text()))
        self.assertFalse(self.source.active)
        self.assertTrue(self.source.pause.exists() and self.source.durable.exists())
        self.source.api = real_api
        self.assertEqual(self.tool.recover(self.source,json.loads(self.source.ticket.read_text())),
                         "source_recovered_guarded")


if __name__ == "__main__":
    unittest.main()
