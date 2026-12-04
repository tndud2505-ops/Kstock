"""Reconcile scoped AWS handoff failures; retain every BUY fence.

This is not a replacement for a historical handoff receipt. It establishes a
fresh recovery baseline and confirms the already restored runtime before a
normal sealed source handoff may resume. Stopped monitoring-restore or date-only
rollback failures require real matching pre/post/rollback receipts and do not
claim monitoring has resumed; only the subsequent fixed handoff can prove that.
Run explicitly.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path


SERVICES = ("public-api", "trading-api", "morning-pipeline", "trading-scheduler")
IDENTITY_FIELDS = (
    "account_fingerprint", "session_date", "holdings_count", "holdings",
    "working_orders", "local_pending", "journal_count", "journal_updated_at",
)
OFFLINE_STOP = """
import json
from datetime import datetime, timezone
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import BrokerClient
from domains.execution.execution_service_application import ExecutionService
from domains.position.position_service_application import PositionService
from domains.risk.risk_service_application import RiskService

store = AutoTradeStateStore()
before = store.load()
if before.get('engine_state') != 'ERROR' or before.get('new_buys_paused') is not True:
    raise SystemExit('offline recovery requires the fenced inactive ERROR baseline')
service = ExecutionService(
    position_service=PositionService(), risk_service=RiskService(),
    broker_client=BrokerClient(mode=before['mode']), state_store=store,
)
service.stop()
after = store.load()
if after.get('engine_state') != 'STOPPED' or after.get('new_buys_paused') is not True:
    raise SystemExit('canonical offline stop was not persisted behind the BUY fence')
if after.get('last_cycle_error') != before.get('last_cycle_error'):
    raise SystemExit('offline stop lost original error evidence')
store.update({
    'stop_requested_at': datetime.now(timezone.utc).isoformat(),
    'stop_requested_source': 'aws_failed_handoff_recovery',
    'stop_requested_reason': 'explicit_stop_of_inactive_error_runtime',
})
print(json.dumps({'ok': True, 'action': 'canonical_offline_stop', 'orders_submitted': 0}))
"""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def owned_regular(path: Path) -> bytes:
    observed = path.lstat()
    require(stat.S_ISREG(observed.st_mode) and observed.st_uid == os.getuid(),
            f"not an owned regular recovery file: {path.name}")
    return path.read_bytes()


def key_values(data: bytes) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in data.decode("utf-8").splitlines():
        key, separator, value = line.partition("=")
        require(bool(separator) and key not in result, "malformed or duplicate marker field")
        result[key] = value
    return result


def environment_values(data: bytes) -> dict[str, str]:
    lines = [line for line in data.decode("utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return key_values(("\n".join(lines) + "\n").encode())


def embedded_python(harness: str, function: str) -> str:
    body = harness.split(f"{function}() {{", 1)[1]
    marker = body.index("<<'PY'")
    start = body.index("\n", marker) + 1
    return body[start:body.index("\nPY\n", start)]


def compare_handoff_identity(before: dict, after: dict, harness: str) -> None:
    # Recovery is staged independently of the restored checkout. Its caller
    # supplies the SHA-verified harness; never import an unsealed new helper.
    namespace = {"__name__": "sealed_handoff_comparison"}
    source = embedded_python(harness, "compare_private_handoff_receipts")
    exec(compile(source, "sealed-handoff-comparison", "exec"), namespace)
    try:
        namespace["compare_handoff_identity"](before, after)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc


def compare_receipts(before: dict, after: dict, *, baseline_state: str = "ERROR", harness: str) -> None:
    require(before.get("phase") == "recovery-before" and after.get("phase") == "recovery-after",
            "not a current recovery receipt pair")
    require(baseline_state in {"ERROR", "STOPPED"}
            and before.get("engine_state") == baseline_state and after.get("engine_state") == "STOPPED",
            "recovery must observe the real fenced baseline and STOPPED result")
    compare_handoff_identity(before, after, harness)


def historical_recovery_receipt(backup: Path, failure: str, harness: str) -> dict | None:
    require(failure in {"rollback_exact_reconcile", "restore_guarded_monitoring"},
            "unsupported recovery failure")
    pre = backup / "private-handoff-pre.json"
    if failure == "rollback_exact_reconcile" and not pre.exists():
        return None  # Preserve the original missing-pre lane; never fabricate it.
    historical = json.loads(owned_regular(pre))
    require(historical.get("phase") == "pre", "missing original pre receipt")
    previous = historical
    for name, phase in (("private-handoff-post.json", "post"), ("private-handoff-rollback.json", "rollback")):
        saved = json.loads(owned_regular(backup / name))
        require(saved.get("phase") == phase and saved.get("engine_state") == "STOPPED",
                "recovery requires a real stopped handoff/rollback receipt")
        compare_handoff_identity(previous, saved, harness)
        previous = saved
    if failure == "rollback_exact_reconcile":
        require(historical.get("engine_state") == "STOPPED"
                and historical["session_date"] != previous["session_date"],
                "existing-pre exact-reconcile recovery requires a stopped date-only rollover")
        # The shared comparison guarantees every financial field is identical
        # across all three receipts and rejects cross-session pending orders.
        require(not previous["working_orders"] and not previous["local_pending"],
                "date-only rollback recovery requires zero working/local pending orders")
    return previous


def recovery_baseline(before: dict, historical: dict | None) -> str:
    state = before.get("engine_state")
    require(state in ({"ERROR", "STOPPED"} if historical is None else {"STOPPED"}),
            "not the documented fenced recovery baseline")
    return state


def verify_source_revision(service: str, runtime: dict, saved: dict, commit: str) -> None:
    expected = saved["Config"]["Labels"].get("org.opencontainers.image.revision")
    require(bool(expected) and runtime["Config"]["Labels"].get("org.opencontainers.image.revision") == expected,
            f"runtime source revision differs from saved service: {service}")
    if service == "trading-api":
        require(expected == commit, "private runtime source differs from rollback identity")


def run(command: list[str], *, root: Path, source: str | None = None,
        check: bool = True, timeout: float = 120) -> subprocess.CompletedProcess:
    environment = dict(os.environ, PYTHONPATH=str(root))
    result = subprocess.run(command, cwd=root, env=environment, input=source,
                            text=True, capture_output=True, timeout=timeout)
    if check and result.returncode:
        # Commands may contain private account/environment output. Keep it in
        # owner-only evidence, never forward their raw stdout to the operator.
        raise RuntimeError(f"recovery command failed: {command[0]} (exit {result.returncode})")
    return result


def save_private(path: Path, data: str) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def inspect(container: str, root: Path) -> dict:
    return json.loads(run(["docker", "inspect", container], root=root).stdout)[0]


def primary_containers(root: Path) -> dict[str, str]:
    result = {}
    for service in SERVICES:
        candidates = run(["docker", "ps", "-aq", "--filter", "label=com.docker.compose.project=kstock",
                          "--filter", f"label=com.docker.compose.service={service}"], root=root).stdout.split()
        matches = []
        for candidate in candidates:
            labels = inspect(candidate, root)["Config"]["Labels"]
            if labels.get("com.docker.compose.oneoff", "").lower() == "false" and labels.get("com.docker.compose.container-number") == "1":
                require(labels.get("com.docker.compose.project") == "kstock", "wrong Compose target")
                matches.append(candidate)
        require(len(matches) == 1, f"ambiguous primary runtime: {service}")
        result[service] = matches[0]
    return result


def verify_runtime(root: Path, backup: Path, rollback: dict, tags: dict,
                   containers: dict[str, str], *, stopped: set[str] = frozenset()) -> None:
    commit = rollback["rollback_commit"]
    require(run(["git", "rev-parse", "HEAD"], root=root).stdout.strip() == commit,
            "restored host source differs from the rollback identity")
    require(run(["git", "diff", "--quiet", "HEAD", "--", ".", ":!public-web/public/data"],
                root=root, check=False).returncode == 0, "restored tracked source content differs")
    for index, service in enumerate(SERVICES):
        runtime = inspect(containers[service], root)
        expected = owned_regular(backup / f"{service}.image-id").decode().strip()
        saved_inspect = json.loads(owned_regular(backup / f"{service}.inspect.json"))[0]
        # Public collection's transient Git SSH command is not broker authority;
        # publication separately verifies real remote-main authentication.
        excluded_keys = {"GIT_SSH_COMMAND"} if service == "morning-pipeline" else set()
        current_env = [row for row in runtime["Config"].get("Env") or [] if row.partition("=")[0] not in excluded_keys]
        saved_env = [row for row in saved_inspect["Config"].get("Env") or [] if row.partition("=")[0] not in excluded_keys]
        require(sorted(current_env) == sorted(saved_env),
                f"restored container configuration differs: {service}")
        require(expected == rollback[f"service.{service}.expected_image"] == runtime["Image"],
                f"restored runtime image mismatch: {service}")
        require(tags.get(f"service_{index}") == service and tags.get(f"expected_image_{index}") == expected,
                f"image-tag recovery identity mismatch: {service}")
        image = json.loads(run(["docker", "image", "inspect", tags[f"image_ref_{index}"]], root=root).stdout)[0]
        require(image["Id"] == expected, f"mutable service tag differs: {service}")
        verify_source_revision(service, runtime, saved_inspect, commit)
        if service in stopped:
            require(runtime["State"]["Status"] == "exited", f"runtime was not stopped: {service}")
        else:
            require(runtime["State"]["Status"] == "running" and runtime["State"].get("Health", {}).get("Status") == "healthy",
                    f"restored service is not healthy: {service}")
    for name in ("kiwoom.rest.execution.env", "kiwoom.rest.execution.allowlist.env", "linux_autotrade.env"):
        expected_env = environment_values(owned_regular(backup / name))
        commit_key = {"kiwoom.rest.execution.env": "KIWOOM_REST_TRADING_COMMIT_HASH",
                      "kiwoom.rest.execution.allowlist.env": "KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT"}.get(name)
        # Source handoff pins the host to its target before the child saves its
        # backup. Ordinary rollback explicitly rewrites these pins to old code.
        if commit_key:
            expected_env[commit_key] = commit
        require(environment_values(owned_regular(root / name)) == expected_env, f"restored configuration differs: {name}")
    require(owned_regular(root / "cache/candidate_score_deployment_profile.json") == owned_regular(backup / "candidate_score_deployment_profile.json"),
            "restored candidate profile differs")


def capture_control(root: Path, container: str, output: Path, harness: str) -> dict:
    source = embedded_python(harness, "capture_private_handoff_control_state")
    payload = run(["docker", "exec", "-i", container, "python", "-"], root=root, source=source).stdout
    save_private(output, payload)
    return json.loads(payload)


def capture_receipt(root: Path, container: str, evidence: Path, phase: str, harness: str) -> dict:
    report = evidence / f"{phase}.prepare.json"
    result = run(["docker", "exec", container, "python", "scripts/today_real_trade_check.py",
                  "--base-url", "http://127.0.0.1:8200", "--timeout", "60", "--json"], root=root, check=False, timeout=180)
    save_private(report, result.stdout)
    save_private(evidence / f"{phase}.prepare.stderr", result.stderr)
    control = evidence / f"{phase}.control.json"
    state = capture_control(root, container, control, harness)
    require(state.get("new_buys_paused") is True and state.get("is_engine_active") is False
            and state.get("cycle_stalled") is not True, "current recovery runtime is not fenced and inactive")
    require(all(type(state.get(field)) is int and state[field] == 0 for field in ("pending_orders_count", "working_live_orders_count")),
            "early failure recovery requires zero pending/working orders")
    output = evidence / f"{phase}.receipt.json"
    source = embedded_python(harness, "capture_private_handoff_receipt")
    # Validate private stores inside their exact image, without changing their
    # ownership or adding a host-side writer. Temporary inputs stay private and
    # are removed; only the protected recovery evidence receives the result.
    prefix = (
        "import json, sys, tempfile\nfrom pathlib import Path\n"
        "recovery_temp = tempfile.TemporaryDirectory(prefix='kstock-current-recovery-')\n"
        "recovery_dir = Path(recovery_temp.name)\n"
        f"(recovery_dir / 'prepare.json').write_text({result.stdout!r}, encoding='utf-8')\n"
        f"(recovery_dir / 'control.json').write_text({json.dumps(state)!r}, encoding='utf-8')\n"
        f"sys.argv = ['recovery-receipt', {phase!r}, str(recovery_dir / 'prepare.json'), str(recovery_dir / 'control.json'), "
        "'/app/cache/orders.json', '/app/cache/rest_live_orders.sqlite3', '/app/kiwoom.rest.execution.env', str(recovery_dir / 'receipt.json')]\n"
    )
    validation = run(["docker", "exec", "-i", container, "python", "-"], root=root,
                     source=prefix + source + "\nprint(Path(output_name).read_text())\nrecovery_temp.cleanup()\n", check=False)
    save_private(evidence / f"{phase}.validation.stderr", validation.stderr)
    require(validation.returncode == 0, "fresh recovery receipt validation failed; inspect protected validation evidence")
    save_private(output, validation.stdout)
    return json.loads(output.read_text())


def wait_healthy(root: Path, container: str) -> None:
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        state = inspect(container, root)["State"]
        require(state["Status"] == "running", "recovered runtime is not running")
        if state.get("Health", {}).get("Status") == "healthy":
            return
        time.sleep(2)
    raise RuntimeError("recovered runtime did not become healthy")


def recovery_failure(rollback: dict, backup: Path, root: Path) -> str:
    failure = rollback.get("failed_steps")
    if failure in {"rollback_exact_reconcile", "restore_guarded_monitoring"}:
        return failure
    failures = str(failure or "").split(",")
    require(len(failures) == 3 and set(failures) == {
        "restore_pool_boot_guard_absence",
        "reload_restored_pool_boot_guard",
        "rollback_exact_reconcile",
    }, "unsupported recovery failure")
    # The boot guard was absent before deployment. Only use the missing-pre
    # route once systemd confirms that this restoration is in effect.
    require(owned_regular(backup / "memory-pool.conf.absent") == b""
            and not os.path.lexists(backup / "memory-pool.conf")
            and not os.path.lexists(backup / "private-handoff-pre.json"),
            "expected original boot guard absence and missing historical pre receipt")
    result = run(["systemctl", "show", "kstock-public-pipeline.service",
                  "-p", "LoadState,DropInPaths,NeedDaemonReload"], root=root)
    service = key_values(result.stdout.encode())
    require(service.get("LoadState") == "loaded"
            and service.get("NeedDaemonReload") == "no"
            and "DropInPaths" in service
            and not any(Path(path).name == "memory-pool.conf" for path in service["DropInPaths"].split()),
            "restored boot guard absence is not effective in systemd")
    return "rollback_exact_reconcile"


def recover(args: argparse.Namespace) -> dict:
    import fcntl

    root = args.project_root.resolve(strict=True)
    require(root == args.project_root.absolute(), "recovery target contains symlink components")
    harness_bytes = owned_regular(args.validator_harness)
    require(hashlib.sha256(harness_bytes).hexdigest() == args.validator_sha256, "sealed recovery validator differs")
    harness = harness_bytes.decode("utf-8")
    with ExitStack() as stack:
        for name in ("aws_deploy_harness.lock", "aws_runtime_recreation.lock"):
            descriptor = os.open(root / "tmp" / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            lock = stack.enter_context(os.fdopen(descriptor, "a+"))
            require(os.fstat(descriptor).st_uid == os.getuid(), "foreign recovery lock")
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker_paths = [root / "tmp/private_runtime_rollback.required", root / "tmp/prebuild_image_tag_restore.required"]
        marker_bytes = [owned_regular(path) for path in marker_paths]
        rollback, tags = map(key_values, marker_bytes)
        require(rollback.get("rollback_status") == "retry_required",
                "no terminal rollback failure to reconcile")
        require(rollback.get("staged_activation_timer") == "disabled", "failed handoff did not retain a disabled activation timer")
        require(tags.get("status") == "mutation_in_progress", "not the expected early build mutation marker")
        backup = Path(rollback["rollback_backup"])
        expected_backup_root = root.parent / "kstock-deploy-backups"
        require(backup.parent == expected_backup_root and backup.resolve(strict=True) == backup,
                "rollback backup is outside the canonical recovery root")
        require(owned_regular(backup / "trading-api.commit").decode().strip() == rollback["rollback_commit"], "rollback source identity differs")
        failure = recovery_failure(rollback, backup, root)
        historical = historical_recovery_receipt(backup, failure, harness)
        pause_paths = [root / "tmp/linux_autotrade.paused", root / "tmp/linux_autotrade.paused.deploy-owned"]
        pause_bytes = owned_regular(pause_paths[0])
        require(pause_bytes == owned_regular(pause_paths[1]), "full scheduler fence ownership differs")
        match = re.fullmatch(rb"kstock-deploy-pause-v1:([0-9a-f]{40}):[0-9]{8}T[0-9]{6}Z\n?", pause_bytes)
        require(match is not None and match[1].decode() == tags.get("deployed_commit"), "failed handoff and scheduler fence identities differ")
        handoff_evidence = root / "tmp" / f"source-handoff.{pause_bytes.decode().strip().rsplit(':', 1)[1]}"
        require(owned_regular(handoff_evidence / "pause-token") == pause_bytes
                and owned_regular(handoff_evidence / "target-commit").decode().strip() == tags.get("deployed_commit"),
                "owned full fence has no matching sealed handoff evidence")
        durable_bytes = owned_regular(root / "tmp/live_new_buys.paused")
        if durable_bytes:
            require(re.fullmatch(rb"kstock-source-handoff-durable-v1:[0-9a-f]{40}:[0-9]{8}T[0-9]{6}Z\n?", durable_bytes)
                    and owned_regular(root / "tmp/live_new_buys.paused.source-handoff-owned") == durable_bytes,
                    "unexpected durable fence ownership")
        containers = primary_containers(root)
        scheduler_stopped = inspect(containers["trading-scheduler"], root)["State"]["Status"] == "exited"
        # A prior interrupted current recovery may already have stopped this
        # exact scheduler. It cannot order behind the verified owned fences;
        # restart it only after the API is freshly reconciled and STOPPED.
        verify_runtime(root, backup, rollback, tags, containers,
                       stopped={"trading-scheduler"} if scheduler_stopped else set())
        for unit in ("kstock-staged-activation.timer", "kstock-staged-activation.service"):
            require(run(["systemctl", "is-active", "--quiet", unit], root=root, check=False).returncode != 0, "activation unit is unexpectedly active")
        require(run(["systemctl", "is-enabled", "--quiet", "kstock-staged-activation.timer"], root=root, check=False).returncode != 0,
                "activation timer is unexpectedly enabled")
        if not args.execute:
            return {"ok": True, "action": "recovery_preflight", "brakes": "retained", "source": rollback["rollback_commit"]}
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        evidence = backup / f"current-recovery.{stamp}"
        evidence.mkdir(mode=0o700)
        recovery_succeeded = False
        try:
            run(["docker", "stop", "--time", "30", containers["trading-scheduler"]], root=root)
            verify_runtime(root, backup, rollback, tags, containers, stopped={"trading-scheduler"})
            before = capture_receipt(root, containers["trading-api"], evidence, "recovery-before", harness)
            baseline_state = recovery_baseline(before, historical)
            if historical is not None:
                compare_handoff_identity(historical, before, harness)
            elif baseline_state == "ERROR":
                run(["docker", "stop", "--time", "30", containers["trading-api"]], root=root)
                verify_runtime(root, backup, rollback, tags, containers, stopped={"trading-api", "trading-scheduler"})
                image = rollback["service.trading-api.expected_image"]
                result = run(["docker", "run", "--rm", "-i", "--network", "none", "--read-only", "--cpus", "0.5", "--memory", "512m", "--volumes-from",
                              containers["trading-api"], "--workdir", "/app", "--entrypoint", "python", image, "-"],
                             root=root, source=OFFLINE_STOP)
                save_private(evidence / "canonical-offline-stop.json", result.stdout)
                run(["docker", "start", containers["trading-api"]], root=root)
                wait_healthy(root, containers["trading-api"])
            after = capture_receipt(root, containers["trading-api"], evidence, "recovery-after", harness)
            compare_receipts(before, after, baseline_state=baseline_state, harness=harness)
            run(["docker", "start", containers["trading-scheduler"]], root=root)
            wait_healthy(root, containers["trading-scheduler"])
            verify_runtime(root, backup, rollback, tags, containers)
            require(owned_regular(pause_paths[0]) == pause_bytes == owned_regular(pause_paths[1])
                    and owned_regular(root / "tmp/live_new_buys.paused") == durable_bytes, "recovery fence changed")
            for path, original in zip(marker_paths, marker_bytes):
                require(owned_regular(path) == original, "recovery marker changed during reconciliation")
            receipt = {"ok": True, "action": "current_recovery_reconciled", "source": rollback["rollback_commit"],
                       "historical_pre_receipt": "verified" if historical is not None else "missing_not_reconstructed",
                       "guarded_monitoring": "requires_fixed_handoff" if historical is not None else "not_started",
                       "holdings_count": after["holdings_count"],
                       "working_orders_count": len(after["working_orders"]), "orders_submitted": 0, "brakes": "retained",
                       "evidence": str(evidence)}
            save_private(evidence / "receipt.json", json.dumps(receipt, sort_keys=True) + "\n")
            # Archive, never erase or relabel the original failure evidence.
            for path in marker_paths:
                require(not (evidence / path.name).exists(), "marker evidence destination exists")
                os.rename(path, evidence / path.name)
            recovery_succeeded = True
            return receipt
        finally:
            if not recovery_succeeded:
                failures = []
                api_restored = False
                for service in ("trading-api", "trading-scheduler"):
                    try:
                        require(service != "trading-scheduler" or api_restored,
                                "scheduler restore requires a verified stopped API")
                        require(owned_regular(pause_paths[0]) == pause_bytes == owned_regular(pause_paths[1])
                                and owned_regular(root / "tmp/live_new_buys.paused") == durable_bytes, "failed recovery fence changed")
                        runtime = inspect(containers[service], root)
                        require(runtime["Image"] == rollback[f"service.{service}.expected_image"],
                                "failed recovery container identity changed")
                        if runtime["State"]["Status"] == "exited":
                            run(["docker", "start", containers[service]], root=root)
                        wait_healthy(root, containers[service])
                        if service == "trading-api":
                            control = capture_control(root, containers[service], evidence / "failure-control.json", harness)
                            require(control.get("engine_state") == "STOPPED" and control.get("is_engine_active") is False
                                    and control.get("new_buys_paused") is True and control.get("cycle_stalled") is not True,
                                    "failed recovery API is not verified stopped and fenced")
                            api_restored = True
                    except Exception:
                        failures.append(service)
                for path, original in zip(marker_paths, marker_bytes):
                    archived = evidence / path.name
                    if not path.exists() and archived.exists() and owned_regular(archived) == original:
                        os.rename(archived, path)
                save_private(evidence / "failure.json", json.dumps({
                    "ok": False, "action": "current_recovery_incomplete",
                    "brakes": "retained", "markers": "retained",
                    "container_restore_failures": failures,
                }, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--validator-harness", type=Path, required=True)
    parser.add_argument("--validator-sha256", required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(recover(args), sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc), "brakes": "retained"}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
