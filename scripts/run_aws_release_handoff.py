"""Run one local-first KSTOCK AWS source handoff.

Public simulation artifacts are no longer prepared or transferred. Source
handoff is executed by ``run_aws_source_handoff.sh`` on AWS.
"""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from datetime import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))



_COMMIT = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_TARGET_REF = re.compile(r"refs/heads/[A-Za-z0-9][A-Za-z0-9._/-]*")
_SSH_HOST = re.compile(r"(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9.-]+")
_REMOTE_ROOT = re.compile(r"/[A-Za-z0-9._/-]+")
_REMOTE_BUNDLE = re.compile(
    r"/tmp/kstock-[0-9a-f]{12}-[0-9a-f]{64}\.bundle"
)

_REMOTE_PUBLISH_SCRIPT = r"""
import hashlib, os, stat, sys
partial, final, expected = sys.argv[1:]
def digest(path):
    value = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()
observed = os.lstat(partial)
if not stat.S_ISREG(observed.st_mode) or observed.st_uid != os.getuid():
    raise SystemExit("refused: partial upload is not an owned regular file")
if digest(partial) != expected:
    raise SystemExit("refused: partial upload sha256 mismatch")
os.chmod(partial, 0o600, follow_symlinks=False)
try:
    os.link(partial, final, follow_symlinks=False)
except FileExistsError:
    existing = os.lstat(final)
    if not stat.S_ISREG(existing.st_mode) or existing.st_uid != os.getuid() or digest(final) != expected:
        raise SystemExit("refused: existing upload identity conflicts")
    os.chmod(final, 0o600, follow_symlinks=False)
os.unlink(partial)
""".strip()

_REMOTE_MKDIR_SCRIPT = r"""
import os, stat, sys
root, target = map(os.path.abspath, sys.argv[1:])
if os.path.commonpath([root, target]) != root or target == root:
    raise SystemExit("refused: upload directory escaped its root")
try:
    root_observed = os.lstat(root)
except FileNotFoundError:
    os.mkdir(root, 0o700)
    root_observed = os.lstat(root)
if not stat.S_ISDIR(root_observed.st_mode) or stat.S_ISLNK(root_observed.st_mode) or root_observed.st_uid not in {0, os.getuid()}:
    raise SystemExit("refused: upload root is unsafe")
current = root
for part in os.path.relpath(target, root).split(os.sep):
    current = os.path.join(current, part)
    try:
        observed = os.lstat(current)
    except FileNotFoundError:
        os.mkdir(current, 0o700)
        observed = os.lstat(current)
    if not stat.S_ISDIR(observed.st_mode) or stat.S_ISLNK(observed.st_mode) or observed.st_uid not in {0, os.getuid()}:
        raise SystemExit("refused: upload directory chain is unsafe")
""".strip()

_REMOTE_PRUNE_BUNDLES_SCRIPT = r"""
import json, os, re, stat, time
pattern = re.compile(r"kstock-[0-9a-f]{12}-[0-9a-f]{64}\.bundle(?:\.partial-[0-9a-f]{8})?")
cutoff = time.time() - 86400
removed = []
for entry in os.scandir("/tmp"):
    if not pattern.fullmatch(entry.name):
        continue
    observed = os.lstat(entry.path)
    if not stat.S_ISREG(observed.st_mode) or observed.st_uid != os.getuid():
        continue
    if observed.st_mtime >= cutoff:
        continue
    os.unlink(entry.path)
    removed.append(entry.name)
print(json.dumps({"removed": sorted(removed)}))
""".strip()

_REMOTE_REMOVE_BUNDLE_SCRIPT = r"""
import os, re, stat, sys
path = os.path.abspath(sys.argv[1])
pattern = re.compile(r"/tmp/kstock-[0-9a-f]{12}-[0-9a-f]{64}\.bundle")
if not pattern.fullmatch(path):
    raise SystemExit("refused: remote bundle path is outside the owned pattern")
observed = os.lstat(path)
if not stat.S_ISREG(observed.st_mode) or observed.st_uid != os.getuid():
    raise SystemExit("refused: remote bundle is not an owned regular file")
os.unlink(path)
""".strip()


def _openssh_tool(name: str) -> str:
    resolved = shutil.which(name)
    if resolved:
        return resolved
    if os.name == "nt":
        system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        executable = f"{name}.exe"
        for system_dir in ("Sysnative", "System32"):
            candidate = system_root / system_dir / "OpenSSH" / executable
            if candidate.is_file():
                return str(candidate)
    return name


def _run(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout: int | None = 3600,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        list(command),
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        tail = (result.stderr or result.stdout)[-4000:].strip()
        raise RuntimeError(f"command failed ({result.returncode}): {command[0]}: {tail}")
    return result


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_connection_values(
    *,
    ssh_host: str,
    remote_project_root: str,
    target_ref: str,
) -> None:
    if _SSH_HOST.fullmatch(ssh_host) is None:
        raise ValueError("SSH host is invalid")
    if (
        _REMOTE_ROOT.fullmatch(remote_project_root) is None
        or ".." in Path(remote_project_root).parts
    ):
        raise ValueError("remote project root is invalid")
    if _TARGET_REF.fullmatch(target_ref) is None or ".." in target_ref:
        raise ValueError("target ref is invalid")


def _ssh_prefix(
    ssh_host: str,
    ssh_key: Path,
    *,
    connect_timeout_seconds: int | None = None,
) -> list[str]:
    command = [
        _openssh_tool("ssh"),
        "-i",
        str(Path(ssh_key).resolve()),
        "-o",
        "BatchMode=yes",
        "-o",
        "ServerAliveInterval=60",
        "-o",
        "StrictHostKeyChecking=accept-new",
    ]
    if connect_timeout_seconds is not None:
        if connect_timeout_seconds <= 0:
            raise ValueError("SSH connect timeout must be positive")
        command.extend(["-o", f"ConnectTimeout={connect_timeout_seconds}"])
    command.append(ssh_host)
    return command


def _scp_prefix(ssh_key: Path) -> list[str]:
    return [
        _openssh_tool("scp"),
        "-i",
        str(Path(ssh_key).resolve()),
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
    ]


def _remote(
    tokens: Sequence[str],
    *,
    ssh_host: str,
    ssh_key: Path,
    timeout: int | None = 3600,
    connect_timeout_seconds: int | None = None,
) -> subprocess.CompletedProcess[str]:
    return _run(
        [
            *_ssh_prefix(
                ssh_host,
                ssh_key,
                connect_timeout_seconds=connect_timeout_seconds,
            ),
            shlex.join(list(tokens)),
        ],
        timeout=timeout,
    )






def remote_source_handoff_command(
    *,
    remote_project_root: str,
    bundle_path: str,
    target_ref: str,
    mode: str,
    target_commit: str,
    extra_options: Sequence[str],
) -> list[str]:
    return [
        f"{remote_project_root}/scripts/run_aws_source_handoff.sh",
        bundle_path,
        target_ref,
        mode,
        f"--expected-target-commit={target_commit}",
        *extra_options,
    ]


def _resolve_target_commit(project_root: Path, target_ref: str) -> str:
    result = _run(
        ["git", "rev-parse", f"{target_ref}^{{commit}}"],
        cwd=project_root,
        timeout=60,
    )
    commit = result.stdout.strip()
    if _COMMIT.fullmatch(commit) is None:
        raise RuntimeError("target ref did not resolve to a full commit")
    return commit


def prepare_git_bundle(
    *,
    project_root: Path,
    target_ref: str,
    target_commit: str,
    output_root: Path,
) -> Path:
    bundle = output_root / f"kstock-{target_commit[:12]}.bundle"
    _run(
        ["git", "bundle", "create", str(bundle), target_ref],
        cwd=project_root,
        timeout=600,
    )
    _run(["git", "bundle", "verify", str(bundle)], cwd=project_root, timeout=120)
    observed = _run(
        ["git", "rev-parse", f"{target_ref}^{{commit}}"],
        cwd=project_root,
        timeout=60,
    ).stdout.strip()
    if observed != target_commit:
        raise RuntimeError("Git bundle target commit changed during packaging")
    return bundle




def _publish_one_remote_file(
    *,
    local_path: Path,
    remote_partial: str,
    remote_final: str,
    expected_sha256: str,
    ssh_host: str,
    ssh_key: Path,
) -> None:
    _run(
        [*_scp_prefix(ssh_key), str(local_path), f"{ssh_host}:{remote_partial}"],
        timeout=1800,
    )
    _remote(
        [
            "python3",
            "-c",
            _REMOTE_PUBLISH_SCRIPT,
            remote_partial,
            remote_final,
            expected_sha256,
        ],
        ssh_host=ssh_host,
        ssh_key=ssh_key,
        timeout=600,
    )


def upload_and_verify_git_bundle(
    *,
    bundle_path: Path,
    target_commit: str,
    ssh_host: str,
    ssh_key: Path,
) -> str:
    prune_remote_stale_git_bundles(ssh_host=ssh_host, ssh_key=ssh_key)
    digest = _sha256_file(bundle_path)
    # Git pack bytes can differ across retries of the same commit. Address the
    # immutable upload by both source identity and actual transport content.
    remote_final = f"/tmp/kstock-{target_commit[:12]}-{digest}.bundle"
    remote_partial = f"{remote_final}.partial-{uuid.uuid4().hex[:8]}"
    _publish_one_remote_file(
        local_path=bundle_path,
        remote_partial=remote_partial,
        remote_final=remote_final,
        expected_sha256=digest,
        ssh_host=ssh_host,
        ssh_key=ssh_key,
    )
    return remote_final


def prune_remote_stale_git_bundles(*, ssh_host: str, ssh_key: Path) -> None:
    _remote(
        ["python3", "-c", _REMOTE_PRUNE_BUNDLES_SCRIPT],
        ssh_host=ssh_host,
        ssh_key=ssh_key,
        timeout=30,
    )


def remove_remote_git_bundle(
    bundle_path: str,
    *,
    ssh_host: str,
    ssh_key: Path,
) -> None:
    if _REMOTE_BUNDLE.fullmatch(bundle_path) is None:
        raise ValueError("remote Git bundle path is invalid")
    _remote(
        ["python3", "-c", _REMOTE_REMOVE_BUNDLE_SCRIPT, bundle_path],
        ssh_host=ssh_host,
        ssh_key=ssh_key,
        timeout=30,
    )










def invoke_remote_source_handoff(
    *,
    ssh_host: str,
    ssh_key: Path,
    remote_project_root: str,
    bundle_path: str,
    target_ref: str,
    mode: str,
    target_commit: str,
    extra_options: Sequence[str],
    deployment_profile_path: str | None = None,
    handoff_script: dict[str, str] | None = None,
) -> None:
    command = remote_source_handoff_command(
        remote_project_root=remote_project_root,
        bundle_path=bundle_path,
        target_ref=target_ref,
        mode=mode,
        target_commit=target_commit,
        extra_options=extra_options,
    )
    if deployment_profile_path:
        command = ["env", f"KSTOCK_DEPLOYMENT_SCORE_PROFILE={deployment_profile_path}", *command]
    if handoff_script:
        # Run the target revision of the parent too. An old running Bash parent
        # otherwise retains its five-service postchecks after checkout changes.
        script_args = remote_source_handoff_command(
            remote_project_root=remote_project_root, bundle_path=bundle_path,
            target_ref=target_ref, mode=mode, target_commit=target_commit,
            extra_options=extra_options)[1:]
        command = ["python3", "-c", _REMOTE_EXEC_HANDOFF_SCRIPT,
                   handoff_script["remote_path"], handoff_script["sha256"],
                   remote_project_root, deployment_profile_path or "", *script_args]
    # Fresh collection has per-stage deadlines and may take the full four
    # hours before the deployment audit and rollback can report their result.
    fresh_collection = mode == "full" and "--refresh-public-data" in extra_options
    _remote(command, ssh_host=ssh_host, ssh_key=ssh_key,
            timeout=None if fresh_collection else 4 * 60 * 60)


_REMOTE_EXEC_HANDOFF_SCRIPT = r"""
import hashlib, os, stat, sys
path, expected, root, profile, *args = sys.argv[1:]
fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
info = os.fstat(fd)
if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
    raise SystemExit('handoff script is not an owned immutable upload')
with os.fdopen(os.dup(fd), 'rb') as handle:
    observed = hashlib.sha256(handle.read()).hexdigest()
if observed != expected:
    raise SystemExit('handoff script sha256 mismatch')
os.lseek(fd, 0, os.SEEK_SET)
os.set_inheritable(fd, True)
environment = dict(os.environ, KSTOCK_SOURCE_HANDOFF_PROJECT_ROOT=root)
if profile: environment['KSTOCK_DEPLOYMENT_SCORE_PROFILE'] = profile
os.execvpe('bash', ['bash', f'/proc/self/fd/{fd}', *args], environment)
""".strip()


def prepare_source_handoff_script(*, project_root: Path, workspace: Path, target_commit: str,
                                  ssh_host: str, ssh_key: Path, remote_project_root: str) -> dict[str, str]:
    content = _run(["git", "show", f"{target_commit}:scripts/run_aws_source_handoff.sh"],
                   cwd=project_root, timeout=30).stdout.encode("utf-8")
    digest = hashlib.sha256(content).hexdigest()
    local_path = workspace / "run_aws_source_handoff.sh"
    local_path.write_bytes(content)
    inbox = f"{remote_project_root}/tmp/source-handoff-scripts/{target_commit}"
    _remote(["python3", "-c", _REMOTE_MKDIR_SCRIPT, f"{remote_project_root}/tmp", inbox],
            ssh_host=ssh_host, ssh_key=ssh_key, timeout=30)
    destination = f"{inbox}/{digest}.sh"
    _publish_one_remote_file(local_path=local_path,
        remote_partial=f"{destination}.partial-{uuid.uuid4().hex[:8]}", remote_final=destination,
        expected_sha256=digest, ssh_host=ssh_host, ssh_key=ssh_key)
    return {"remote_path": destination, "sha256": digest}


def deployment_input_reader_command(container: str, image: str, source: str) -> list[str]:
    if not re.fullmatch(r"[0-9a-f]{12,64}", container) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("deployment input reader requires an exact container and immutable image")
    # Do not compete with the resident API inside its bounded memory cgroup.
    # Reuse its exact image/inputs, never its environment or broker authority.
    return ["sudo", "-n", "docker", "run", "--rm", "--network", "none", "--read-only",
            "--cpus", "0.5", "--memory", "700m", "--memory-swap", "700m", "--pids-limit", "128",
            "--volumes-from", f"{container}:ro", "--workdir", "/app", "--entrypoint", "python",
            image, "-c", source, "/app"]


def _require_exact_clean_target(project_root: Path, target_commit: str) -> None:
    head = _run(["git", "rev-parse", "HEAD"], cwd=project_root, timeout=30).stdout.strip()
    if head != target_commit:
        raise RuntimeError("local GPT generation requires the exact checked-out target commit")
    source_paths = ["domains", "shared", "platform", "scripts", "config", "ui-shared",
                    "public-web/src", "public-web/vite.config.ts"]
    _run(["git", "diff", "--exit-code", target_commit, "--", *source_paths],
         cwd=project_root, timeout=30)
    if _run(["git", "ls-files", "--others", "--exclude-standard", "--", *source_paths],
            cwd=project_root, timeout=30).stdout.strip():
        raise RuntimeError("source deployment cannot use untracked implementation files")


def _calculation_identity_at(project_root: Path, commit: str) -> str:
    """Hash the target revision's scoring files exactly as scoring_identity()."""
    from shared.analysis.chart_factors import SOURCE_PATHS
    digest = hashlib.sha256()
    for name in SOURCE_PATHS:
        result = subprocess.run(["git", "show", f"{commit}:{name}"], cwd=project_root,
                                capture_output=True, timeout=30, check=False)
        if result.returncode:
            raise RuntimeError("target calculation source is unavailable")
        digest.update(name.encode())
        digest.update(result.stdout.replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def _public_api_reader(ssh_host: str, ssh_key: Path) -> tuple[str, str]:
    # The public reader shares the market cache but has no broker credentials.
    containers = _remote(["sudo", "-n", "docker", "ps", "--filter", "label=com.docker.compose.project=kstock",
                          "--filter", "label=com.docker.compose.service=public-api", "--format", "{{.ID}}"],
                         ssh_host=ssh_host, ssh_key=ssh_key, timeout=30).stdout.split()
    if len(containers) != 1 or not re.fullmatch(r"[0-9a-f]{12,64}", containers[0]):
        raise RuntimeError("deployment inputs require one running public-api service")
    image = _remote(["sudo", "-n", "docker", "inspect", "--format", "{{.Image}}", containers[0]],
                    ssh_host=ssh_host, ssh_key=ssh_key, timeout=30).stdout.strip()
    return containers[0], image


def _publish_deployment_profile(sealed: dict[str, Any], *, workspace: Path, ssh_host: str,
                                ssh_key: Path, remote_project_root: str) -> str:
    from domains.strategy_parameters.deployment_profile import write_sealed_deployment_score_profile
    local_path = workspace / "candidate-score-profile.json"
    write_sealed_deployment_score_profile(sealed, local_path)
    inbox = f"{remote_project_root}/tmp/candidate-score-profiles/{sealed['profile_fingerprint']}"
    _remote(["python3", "-c", _REMOTE_MKDIR_SCRIPT, f"{remote_project_root}/tmp", inbox],
            ssh_host=ssh_host, ssh_key=ssh_key, timeout=30)
    destination = f"{inbox}/profile.json"
    _publish_one_remote_file(local_path=local_path,
        remote_partial=f"{destination}.partial-{uuid.uuid4().hex[:8]}", remote_final=destination,
        expected_sha256=_sha256_file(local_path), ssh_host=ssh_host, ssh_key=ssh_key)
    return destination


_READ_INSTALLED_PROFILE = """import json,sys
from pathlib import Path
path=Path(sys.argv[1])/'cache/candidate_score_deployment_profile.json'
if not path.is_file() or path.stat().st_size>1048576: raise SystemExit('missing or oversized installed profile')
print(json.dumps(json.loads(path.read_text(encoding='utf-8'))))
"""


def prepare_reused_deployment_profile(
    *, project_root: Path, workspace: Path, target_commit: str,
    ssh_host: str, ssh_key: Path, remote_project_root: str,
) -> dict[str, Any]:
    """Carry the installed sealed profile to a release with unchanged scoring.

    No GPT review and no completed-session snapshot are needed: the weights
    were already reviewed for this exact scoring calculation. A release that
    changes any scoring file, config or model version is refused here and must
    use the normal preparation.
    """
    from domains.strategy_parameters.deployment_profile import _validate_deployment_score_profile
    _require_exact_clean_target(project_root, target_commit)
    container, image = _public_api_reader(ssh_host, ssh_key)
    result = _remote(deployment_input_reader_command(container, image, _READ_INSTALLED_PROFILE),
                     ssh_host=ssh_host, ssh_key=ssh_key, timeout=120)
    installed = json.loads(result.stdout)
    calculation_id = _calculation_identity_at(project_root, target_commit)
    try:
        sealed = _validate_deployment_score_profile(
            installed, expected_source_commit=target_commit, require_decision_context=True,
            expected_calculation_id=calculation_id)
    except ValueError as exc:
        raise RuntimeError("installed profile cannot be reused for this target; prepare normally") from exc
    destination = _publish_deployment_profile(sealed, workspace=workspace, ssh_host=ssh_host,
                                              ssh_key=ssh_key, remote_project_root=remote_project_root)
    return {"remote_path": destination, "profile_fingerprint": sealed["profile_fingerprint"],
            "reference_trading_date": sealed["reference_trading_date"],
            "reused_installed_profile": True, "reviewed_source_commit": sealed["source_commit"],
            "calculation_id": calculation_id,
            "weights": sealed["weights"], "selection_status": sealed.get("selection_status")}


def prepare_local_deployment_profile(
    *, project_root: Path, workspace: Path, target_commit: str,
    ssh_host: str, ssh_key: Path, remote_project_root: str,
    retain_candidate_weights: bool = False,
) -> dict[str, Any]:
    from scripts.generate_candidate_score_deployment_profile import generate_deployment_profile, rebuild_decision_snapshot

    _require_exact_clean_target(project_root, target_commit)
    read_inputs = """import json,sys,math,re
from pathlib import Path
import pandas as pd
from datetime import datetime
from scripts.market_data_lifecycle import latest_completed_session_date,KST
root=Path(sys.argv[1])
path=root/'cache/latest_scan.json'
if not path.is_file() or path.stat().st_size>33554432: raise SystemExit('missing or oversized decision scan')
snapshot_text=path.read_text(encoding='utf-8')
snapshot=json.loads(snapshot_text)
rows=snapshot.get('rows',snapshot.get('items',[]))
asof=latest_completed_session_date(datetime.now(KST))
bars={}
for row in rows:
    code=str(row.get('code') or '')
    if not re.fullmatch(r'[0-9]{6}',code) or code in bars: raise SystemExit('invalid scan membership')
    bars[code]=[]
    try:
        frame=pd.read_pickle(root/'cache/daily'/f'{code}.pkl')
        frame=frame.copy()
        frame['date']=frame['date'].astype(str).str.replace('-','',regex=False).str[:8]
        frame=frame[frame['date']<=asof].sort_values('date').tail(120)
        fields=['date','open','high','low','close','volume']
        records=frame[fields].to_dict('records')
        bars[code]=[{key: (str(value) if key=='date' else float(value) if pd.notna(value) and math.isfinite(float(value)) else None)
                     for key,value in item.items()} for item in records]
    except (OSError,ValueError,TypeError,KeyError,EOFError): pass
previous=root/'cache/candidate_score_deployment_profile.json'
try: previous_data=json.loads(previous.read_text(encoding='utf-8')) if previous.is_file() else None
except (ValueError,OSError): previous_data=None
print(json.dumps({'snapshot_text':snapshot_text, 'daily_bars':bars, 'previous_profile':previous_data},allow_nan=False))
"""
    # Resolve its running Compose identity before deserializing trusted daily caches.
    container, image = _public_api_reader(ssh_host, ssh_key)
    result = _remote(deployment_input_reader_command(container, image, read_inputs),
                     ssh_host=ssh_host, ssh_key=ssh_key, timeout=180)
    inputs = json.loads(result.stdout)
    decision_bytes = rebuild_decision_snapshot(inputs["snapshot_text"].encode("utf-8"), inputs["daily_bars"])
    (workspace / "decision-snapshot.json").write_bytes(decision_bytes)
    sealed = generate_deployment_profile(decision_bytes,
        source_commit=target_commit, previous=inputs.get("previous_profile"),
        retain_previous_weights=retain_candidate_weights)
    destination = _publish_deployment_profile(sealed, workspace=workspace, ssh_host=ssh_host,
                                              ssh_key=ssh_key, remote_project_root=remote_project_root)
    return {"remote_path": destination, "profile_fingerprint": sealed["profile_fingerprint"],
            "reference_trading_date": sealed["reference_trading_date"],
            "preparation_session": (sealed["deployment_review"]["reference_trading_date"]
                if sealed.get("selection_status") == "operator_retained_after_gpt_review"
                else sealed["reference_trading_date"]),
            "weights": sealed["weights"], "selection_status": sealed.get("selection_status")}


def prepare_deployment_holdings_goal_receipt(
    *,
    project_root: Path,
    workspace: Path,
    target_commit: str,
    ssh_host: str,
    ssh_key: Path,
    remote_project_root: str,
) -> dict[str, Any]:
    from scripts.check_deployment_holdings_goal import (
        build_deployment_holdings_goal_check,
    )
    from domains.strategy_parameters.promotion_policy import write_json_atomic

    head = _run(
        ["git", "rev-parse", "HEAD"], cwd=project_root, timeout=30
    ).stdout.strip()
    if head != target_commit:
        raise RuntimeError(
            "holdings-goal deployment check requires the exact checked-out target commit"
        )
    receipt = build_deployment_holdings_goal_check(
        source_commit=target_commit,
    )
    if receipt["deployment_admission"] != "pass":
        raise RuntimeError(
            "deployment holdings-goal integrity check failed: "
            + ",".join(receipt["integrity_failures"])
        )
    local_path = workspace / "deployment-holdings-goal-check.json"
    write_json_atomic(local_path, receipt)
    inbox = (
        f"{remote_project_root}/tmp/deployment-holdings-goal-checks/"
        f"{target_commit}"
    )
    _remote(
        ["python3", "-c", _REMOTE_MKDIR_SCRIPT, f"{remote_project_root}/tmp", inbox],
        ssh_host=ssh_host,
        ssh_key=ssh_key,
        timeout=30,
    )
    destination = f"{inbox}/{receipt['receipt_fingerprint']}.json"
    _publish_one_remote_file(
        local_path=local_path,
        remote_partial=f"{destination}.partial-{uuid.uuid4().hex[:8]}",
        remote_final=destination,
        expected_sha256=_sha256_file(local_path),
        ssh_host=ssh_host,
        ssh_key=ssh_key,
    )
    strong = receipt["structural_replay"]["scenarios"]["strong_cash_start"]
    return {
        "status": receipt["status"],
        "deployment_admission": receipt["deployment_admission"],
        "goal_outcome_blocks_deployment": False,
        "receipt_fingerprint": receipt["receipt_fingerprint"],
        "remote_path": destination,
        "strong_combined_checkpoint_holdings_krw": strong[
            "checkpoint_holdings_krw"
        ],
        "strong_combined_goal_status": strong["status"],
    }


def remote_preflight_command(remote_project_root: str) -> list[str]:
    quoted_root = shlex.quote(remote_project_root)
    script = f"""
set -euo pipefail
root={quoted_root}
cd "$root"
test -d .git
test -f compose.yaml
test -f scripts/run_aws_source_handoff.sh
test -f scripts/run_aws_deploy_harness.sh
test -f deployment/install_kstock_service.sh
test -f deployment/kstock-public-pipeline.service
test -f kiwoom.rest.execution.allowlist.env
config_home="${{KSTOCK_CONFIG_HOME:-${{XDG_CONFIG_HOME:-$HOME/.config}}/kstock}}"
runtime_env="${{KSTOCK_RUNTIME_ENV_FILE:-$config_home/runtime.env}}"
test -f "$runtime_env"
command -v flock >/dev/null
command -v docker >/dev/null
docker compose version >/dev/null
remote_head="$(git rev-parse --verify HEAD)"
printf 'remote_head=%s\\n' "$remote_head"
printf 'runtime_env=present\\n'
printf 'source_handoff=present\\n'
printf 'docker_compose=present\\n'
""".strip()
    return ["bash", "-lc", script]


def run_release_handoff_preflight(
    *,
    project_root: Path,
    ssh_host: str,
    ssh_key: Path,
    remote_project_root: str,
    target_ref: str,
    mode: str,
    ssh_connect_timeout_seconds: int,
) -> dict[str, Any]:
    root = Path(project_root).resolve()
    key = Path(ssh_key).resolve()
    _validate_connection_values(
        ssh_host=ssh_host,
        remote_project_root=remote_project_root,
        target_ref=target_ref,
    )
    if mode not in {"full", "stage-only"}:
        raise ValueError("release handoff mode is invalid")
    if not key.is_file():
        raise ValueError("SSH key is missing")
    target_commit = _resolve_target_commit(root, target_ref)
    remote_result = _remote(
        remote_preflight_command(remote_project_root),
        ssh_host=ssh_host,
        ssh_key=key,
        timeout=max(30, ssh_connect_timeout_seconds + 10),
        connect_timeout_seconds=ssh_connect_timeout_seconds,
    )
    return {
        "ok": True,
        "target_commit": target_commit,
        "remote_preflight": "ok",
        "remote_stdout_tail": (remote_result.stdout or "")[-4000:],
        "source_handoff_invoked": False,
    }


def run_release_handoff(
    *,
    project_root: Path,
    ssh_host: str,
    ssh_key: Path,
    remote_project_root: str,
    target_ref: str,
    mode: str,
    extra_options: Sequence[str],
    retain_candidate_weights: bool = False,
    reuse_installed_profile: bool = False,
    prepared_dir: Path | None = None,
) -> dict[str, Any]:
    root = Path(project_root).resolve()
    key = Path(ssh_key).resolve()
    _validate_connection_values(
        ssh_host=ssh_host,
        remote_project_root=remote_project_root,
        target_ref=target_ref,
    )
    if mode not in {"full", "stage-only"}:
        raise ValueError("release handoff mode is invalid")
    if retain_candidate_weights and reuse_installed_profile:
        raise ValueError("reuse-installed-profile and retain-candidate-weights are exclusive")
    if not key.is_file():
        raise ValueError("SSH key is missing")
    target_commit = _resolve_target_commit(root, target_ref)
    remote_bundle_cleanup: dict[str, str] = {"status": "not_uploaded"}
    if prepared_dir is not None:
        prepared_dir = Path(prepared_dir).resolve()
        prepared_dir.mkdir(parents=True, exist_ok=False)
    context = nullcontext(str(prepared_dir)) if prepared_dir is not None else tempfile.TemporaryDirectory(prefix="kstock-release-handoff-")
    with context as temporary:
        workspace = Path(temporary)
        holdings_goal_check = prepare_deployment_holdings_goal_receipt(
            project_root=root,
            workspace=workspace,
            target_commit=target_commit,
            ssh_host=ssh_host,
            ssh_key=key,
            remote_project_root=remote_project_root,
        )
        if reuse_installed_profile:
            deployment_profile = prepare_reused_deployment_profile(
                project_root=root, workspace=workspace, target_commit=target_commit,
                ssh_host=ssh_host, ssh_key=key, remote_project_root=remote_project_root,
            )
        else:
            deployment_profile = prepare_local_deployment_profile(
                project_root=root, workspace=workspace, target_commit=target_commit,
                ssh_host=ssh_host, ssh_key=key, remote_project_root=remote_project_root,
                retain_candidate_weights=retain_candidate_weights,
            )
        bundle = prepare_git_bundle(
            project_root=root,
            target_ref=target_ref,
            target_commit=target_commit,
            output_root=workspace,
        )
        remote_bundle = upload_and_verify_git_bundle(
            bundle_path=bundle,
            target_commit=target_commit,
            ssh_host=ssh_host,
            ssh_key=key,
        )
        handoff_script = prepare_source_handoff_script(
            project_root=root, workspace=workspace, target_commit=target_commit,
            ssh_host=ssh_host, ssh_key=key, remote_project_root=remote_project_root,
        )
        if prepared_dir is not None:
            manifest = {
                "schema_version": 1, "source_handoff_invoked": False,
                "project_root": str(root), "ssh_host": ssh_host, "ssh_key": str(key),
                "remote_project_root": remote_project_root, "target_ref": target_ref,
                "target_commit": target_commit, "mode": mode, "extra_options": list(extra_options),
                "remote_bundle": remote_bundle, "handoff_script": handoff_script,
                "deployment_profile": deployment_profile, "holdings_goal_check": holdings_goal_check,
                "files": {str(path.relative_to(workspace)): _sha256_file(path)
                          for path in workspace.iterdir() if path.is_file()},
            }
            receipt = workspace / "prepared-handoff.json"
            receipt.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return {"ok": True, "target_commit": target_commit, "source_handoff_invoked": False,
                    "prepared_receipt": str(receipt), "prepared_sha256": _sha256_file(receipt),
                    "deployment_profile": deployment_profile, "remote_bundle_cleanup": {"status": "retained"}}
        invoke_remote_source_handoff(
            ssh_host=ssh_host,
            ssh_key=key,
            remote_project_root=remote_project_root,
            bundle_path=remote_bundle,
            target_ref=target_ref,
            mode=mode,
            target_commit=target_commit,
            extra_options=extra_options,
            deployment_profile_path=deployment_profile["remote_path"],
            handoff_script=handoff_script,
        )
        try:
            remove_remote_git_bundle(
                remote_bundle,
                ssh_host=ssh_host,
                ssh_key=key,
            )
        except Exception as exc:  # Cleanup must not relabel a completed deployment as failed.
            remote_bundle_cleanup = {
                "status": "warning",
                "error": str(exc)[:500],
            }
        else:
            remote_bundle_cleanup = {"status": "removed"}
    return {
        "ok": True,
        "target_commit": target_commit,
        "precompute_status": "public_simulation_removed",
        "precompute": None,
        "source_handoff_invoked": True,
        "remote_bundle_cleanup": remote_bundle_cleanup,
        "deployment_profile": deployment_profile,
        "holdings_goal_check": holdings_goal_check,
    }


def validate_prepared_handoff(receipt: Path, expected_sha256: str) -> dict[str, Any]:
    """Read-only validation shared by preparation review and operator execution."""
    from scripts.market_data_lifecycle import KST, latest_completed_session_date
    receipt = Path(receipt).resolve()
    if not _SHA256.fullmatch(expected_sha256 or "") or _sha256_file(receipt) != expected_sha256:
        raise ValueError("prepared receipt sha256 mismatch")
    prepared = json.loads(receipt.read_text(encoding="utf-8"))
    if prepared.get("schema_version") != 1 or prepared.get("source_handoff_invoked") is not False:
        raise ValueError("invalid prepared handoff receipt")
    for name, digest in prepared["files"].items():
        path = receipt.parent / name
        if path.resolve().parent != receipt.parent or _sha256_file(path) != digest:
            raise ValueError("prepared artifact sha256 mismatch")
    profile = prepared["deployment_profile"]
    # A reused profile is bound to its scoring calculation, not to a session.
    if profile.get("reused_installed_profile") is not True and str(
            profile.get("preparation_session", profile["reference_trading_date"])
    ).replace("-", "") != latest_completed_session_date(datetime.now(KST)):
        raise ValueError("prepared market session expired; prepare again before deployment")
    _validate_connection_values(ssh_host=prepared["ssh_host"],
        remote_project_root=prepared["remote_project_root"], target_ref=prepared["target_ref"])
    if prepared["mode"] not in {"full", "stage-only"} or not _COMMIT.fullmatch(prepared["target_commit"]):
        raise ValueError("invalid prepared target")
    root = Path(prepared["project_root"])
    if _resolve_target_commit(root, prepared["target_ref"]) != prepared["target_commit"]:
        raise ValueError("prepared source ref changed; prepare again")
    return prepared


def execute_prepared_handoff(receipt: Path, expected_sha256: str) -> dict[str, Any]:
    """Explicit operator action; never called by preparation or a scheduler."""
    receipt = Path(receipt).resolve()
    prepared = validate_prepared_handoff(receipt, expected_sha256)
    profile = prepared["deployment_profile"]
    claim = receipt.with_name("handoff-execution.json")
    # One durable attempt per receipt. Lost SSH/process output requires runtime
    # reconciliation, not an automatic second deployment of the same command.
    with claim.open("x", encoding="utf-8") as handle:
        json.dump({"status": "invocation_started", "target_commit": prepared["target_commit"],
                   "prepared_sha256": expected_sha256}, handle)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        invoke_remote_source_handoff(ssh_host=prepared["ssh_host"], ssh_key=Path(prepared["ssh_key"]),
            remote_project_root=prepared["remote_project_root"], bundle_path=prepared["remote_bundle"],
            target_ref=prepared["target_ref"], mode=prepared["mode"], target_commit=prepared["target_commit"],
            extra_options=prepared["extra_options"], deployment_profile_path=profile["remote_path"],
            handoff_script=prepared["handoff_script"])
    except Exception as exc:
        # An SSH error cannot prove remote failure or completed rollback. Keep
        # the one-attempt claim and require inspection of the remote receipt.
        claim.write_text(json.dumps({"ok": False, "status": "invocation_failed",
            "target_commit": prepared["target_commit"], "prepared_sha256": expected_sha256,
            "remote_outcome": "requires_reconciliation", "error_type": type(exc).__name__},
            indent=2) + "\n", encoding="utf-8")
        raise
    cleanup = {"status": "removed"}
    try:
        remove_remote_git_bundle(prepared["remote_bundle"], ssh_host=prepared["ssh_host"], ssh_key=Path(prepared["ssh_key"]))
    except Exception as exc:
        cleanup = {"status": "warning", "error": str(exc)[:500]}
    result = {"ok": True, "target_commit": prepared["target_commit"], "source_handoff_invoked": True,
              "remote_bundle_cleanup": cleanup}
    claim.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--ssh-host")
    parser.add_argument("--ssh-key", type=Path)
    parser.add_argument("--remote-project-root", default="/home/ubuntu/Kstock")
    parser.add_argument("--target-ref")
    parser.add_argument("--mode", choices=("full", "stage-only"))
    parser.add_argument("--prepare-only", action="store_true", help="seal and upload inputs without invoking handoff")
    parser.add_argument("--prepared-dir", type=Path, help="new persistent directory for prepared inputs")
    parser.add_argument("--execute-prepared", type=Path, help="operator-only final execution of a prepared receipt")
    parser.add_argument("--prepared-sha256", help="expected SHA-256 of the prepared receipt")
    parser.add_argument("--retain-candidate-weights", action="store_true",
                        help="attempt local GPT review but retain the validated current numeric weights for an explicitly weight-preserving release")
    parser.add_argument("--reuse-installed-profile", action="store_true",
                        help="reuse the installed sealed profile without GPT review when the target's scoring files, config and model version are unchanged")
    parser.add_argument(
        "--preflight-only",
        action="store_true",
        help="validate local inputs and read-only AWS SSH prerequisites without uploading or invoking handoff",
    )
    parser.add_argument(
        "--ssh-connect-timeout-seconds",
        type=int,
        default=15,
        help="bounded SSH connect timeout used by --preflight-only",
    )
    parser.add_argument("handoff_options", nargs="*")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(argv) if argv is not None else sys.argv[1:]
    args = _parser().parse_args(argv)
    try:
        if args.execute_prepared:
            if args.handoff_options or any(token.split("=", 1)[0] not in {"--execute-prepared", "--prepared-sha256"}
                                           for token in argv if token.startswith("--")):
                raise ValueError("execute-prepared cannot be combined with other options")
            result = execute_prepared_handoff(args.execute_prepared, args.prepared_sha256)
        elif not all((args.ssh_host, args.ssh_key, args.target_ref, args.mode)):
            raise ValueError("ssh-host, ssh-key, target-ref and mode are required for preparation/handoff")
        elif args.prepare_only != bool(args.prepared_dir) or (args.prepare_only and args.preflight_only):
            raise ValueError("prepare-only requires prepared-dir and cannot use preflight-only")
        elif args.preflight_only:
            result = run_release_handoff_preflight(
                project_root=args.project_root,
                ssh_host=args.ssh_host,
                ssh_key=args.ssh_key,
                remote_project_root=args.remote_project_root,
                target_ref=args.target_ref,
                mode=args.mode,
                ssh_connect_timeout_seconds=args.ssh_connect_timeout_seconds,
            )
        else:
            result = run_release_handoff(
                project_root=args.project_root,
                ssh_host=args.ssh_host,
                ssh_key=args.ssh_key,
                remote_project_root=args.remote_project_root,
                target_ref=args.target_ref,
                mode=args.mode,
                extra_options=args.handoff_options,
                retain_candidate_weights=args.retain_candidate_weights,
                reuse_installed_profile=args.reuse_installed_profile,
                prepared_dir=args.prepared_dir,
            )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": str(exc)[:4000],
                    "preflight_only": bool(args.preflight_only),
                    "source_handoff_invoked": False if args.preflight_only or args.prepare_only else None,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
