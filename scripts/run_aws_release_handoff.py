"""Run one local-first KSTOCK AWS source handoff.

The optional public feature-tape calculation uses a network-isolated Linux
Docker image with no credentials. Failure of that optimization is recorded and
the existing server calculation remains the fallback; source handoff itself is
still executed by ``run_aws_source_handoff.sh`` on AWS.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.public_feature_tape_handoff import (
    INPUT_ARCHIVE_NAME,
    INPUT_RECEIPT_NAME,
    TRANSFER_ARCHIVE_NAME,
    TRANSFER_RECEIPT_NAME,
    verify_input_package,
    verify_transfer_package,
)


_COMMIT = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_TARGET_REF = re.compile(r"refs/heads/[A-Za-z0-9][A-Za-z0-9._/-]*")
_SSH_HOST = re.compile(r"(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9.-]+")
_REMOTE_ROOT = re.compile(r"/[A-Za-z0-9._/-]+")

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
try:
    os.link(partial, final, follow_symlinks=False)
except FileExistsError:
    existing = os.lstat(final)
    if not stat.S_ISREG(existing.st_mode) or existing.st_uid != os.getuid() or digest(final) != expected:
        raise SystemExit("refused: existing upload identity conflicts")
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
    timeout: int = 3600,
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
    timeout: int = 3600,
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


def docker_precompute_command(
    *,
    image: str,
    project_root: Path,
    input_root: Path,
    output_root: Path,
    target_commit: str,
) -> list[str]:
    del project_root
    return [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "-e",
        "KIWOM_REST_LIVE_ORDERS=0",
        "-e",
        "KIWOM_GATEWAY_ENABLE_LIVE_ORDERS=0",
        "-e",
        "KIWOM_REST_TRADING_LIVE_ORDERS=0",
        "-e",
        "KIWOM_LINUX_AUTOTRADE_ENABLED=0",
        "-e",
        "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0",
        "--mount",
        f"type=bind,src={Path(input_root).resolve()},dst=/handoff/input,readonly",
        "--mount",
        f"type=bind,src={Path(output_root).resolve()},dst=/handoff/output",
        image,
        "python",
        "-m",
        "scripts.public_feature_tape_handoff",
        "precompute-transfer",
        "--input-receipt",
        f"/handoff/input/{INPUT_RECEIPT_NAME}",
        "--input-archive",
        f"/handoff/input/{INPUT_ARCHIVE_NAME}",
        "--output-dir",
        "/handoff/output/package",
        "--source-commit",
        target_commit,
    ]


def remote_publish_commands(
    *,
    remote_project_root: str,
    target_commit: str,
    package_id: str,
    archive_sha256: str,
    receipt_sha256: str,
) -> list[list[str]]:
    base = f"{remote_project_root}/tmp/public-feature-tape-inbox/{target_commit}/{package_id}"
    return [
        [
            "python3",
            "-c",
            _REMOTE_MKDIR_SCRIPT,
            f"{remote_project_root}/tmp",
            base,
        ],
        [
            "python3",
            "-c",
            _REMOTE_PUBLISH_SCRIPT,
            f"{base}/{TRANSFER_ARCHIVE_NAME}.partial",
            f"{base}/{TRANSFER_ARCHIVE_NAME}",
            archive_sha256,
        ],
        [
            "python3",
            "-c",
            _REMOTE_PUBLISH_SCRIPT,
            f"{base}/{TRANSFER_RECEIPT_NAME}.partial",
            f"{base}/{TRANSFER_RECEIPT_NAME}",
            receipt_sha256,
        ],
    ]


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


def materialize_target_build_context(
    *,
    project_root: Path,
    target_commit: str,
    output_root: Path,
) -> Path:
    """Materialize only ``target_commit`` as the Docker build context."""

    if _COMMIT.fullmatch(target_commit) is None:
        raise ValueError("target commit is invalid")
    context = Path(output_root) / "target-source"
    archive = Path(output_root) / "target-source.tar"
    context.mkdir(mode=0o700)
    _run(
        [
            "git",
            "archive",
            "--format=tar",
            "--output",
            str(archive),
            target_commit,
        ],
        cwd=Path(project_root).resolve(),
        timeout=600,
    )
    seen: set[str] = set()
    with tarfile.open(archive, mode="r:") as handle:
        for member in handle:
            normalized = PurePosixPath(member.name)
            canonical_name = normalized.as_posix()
            if (
                normalized.is_absolute()
                or not normalized.parts
                or "\\" in member.name
                or "\x00" in member.name
                or any(part in {"", ".", ".."} for part in normalized.parts)
                or canonical_name in seen
            ):
                raise RuntimeError("target source archive contains an unsafe path")
            seen.add(canonical_name)
            destination = context.joinpath(*normalized.parts)
            if member.isdir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isreg():
                raise RuntimeError("target source archive contains a non-regular member")
            destination.parent.mkdir(parents=True, exist_ok=True)
            source = handle.extractfile(member)
            if source is None:
                raise RuntimeError("target source archive member cannot be read")
            with source, destination.open("xb") as output:
                shutil.copyfileobj(source, output)
            destination.chmod(member.mode & 0o777)
    archive.unlink()
    if not (context / "Dockerfile").is_file():
        raise RuntimeError("target commit Dockerfile is missing")
    return context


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
    remote_final = f"/tmp/kstock-{target_commit[:12]}.bundle"
    remote_partial = f"{remote_final}.partial-{uuid.uuid4().hex[:8]}"
    _publish_one_remote_file(
        local_path=bundle_path,
        remote_partial=remote_partial,
        remote_final=remote_final,
        expected_sha256=_sha256_file(bundle_path),
        ssh_host=ssh_host,
        ssh_key=ssh_key,
    )
    return remote_final


def remote_input_seal_command(
    *,
    remote_project_root: str,
    remote_output_name: str,
) -> list[str]:
    if not re.fullmatch(r"kstock-feature-input-[0-9a-f]{12}", remote_output_name):
        raise ValueError("remote feature input output name is invalid")
    host_output = f"{remote_project_root}/tmp/{remote_output_name}"
    container_output = f"/app/tmp/{remote_output_name}"
    script = "\n".join(
        [
            "set -eu",
            "container=$(docker ps --filter label=com.docker.compose.service=morning-pipeline "
            "--filter status=running --format '{{.ID}}' | sed -n '1p')",
            'test -n "$container"',
            "scan_snapshot=$(docker exec -i \"$container\" python -c '"
            "from pathlib import Path; "
            "from scripts.public_scan_snapshot_release import "
            "public_scan_snapshot_paths,verify_public_scan_snapshot_release; "
            "r,p=public_scan_snapshot_paths(Path(\"/app\")); "
            "print(verify_public_scan_snapshot_release(release_root=r,pointer_path=p)"
            "[\"snapshot_path\"])')",
            'test -n "$scan_snapshot"',
            "docker exec -i \"$container\" python "
            "/app/scripts/public_feature_tape_handoff.py seal-input "
            "--active-universe /app/cache/active-universe/current.json "
            "--daily-cache-root /app/cache/daily "
            '--scan-snapshot "$scan_snapshot" '
            f"--output-dir {shlex.quote(container_output)}",
            f"test -f {shlex.quote(host_output + '/' + INPUT_ARCHIVE_NAME)}",
            f"test -f {shlex.quote(host_output + '/' + INPUT_RECEIPT_NAME)}",
        ]
    )
    return ["sh", "-lc", script]


def _seal_and_download_input(
    *,
    local_input_root: Path,
    ssh_host: str,
    ssh_key: Path,
    remote_project_root: str,
) -> dict[str, Any]:
    remote_output_name = f"kstock-feature-input-{uuid.uuid4().hex[:12]}"
    remote_output = f"{remote_project_root}/tmp/{remote_output_name}"
    _remote(
        remote_input_seal_command(
            remote_project_root=remote_project_root,
            remote_output_name=remote_output_name,
        ),
        ssh_host=ssh_host,
        ssh_key=ssh_key,
        timeout=900,
    )
    local_input_root.mkdir(parents=True, exist_ok=False)
    for name in (INPUT_ARCHIVE_NAME, INPUT_RECEIPT_NAME):
        _run(
            [
                *_scp_prefix(ssh_key),
                f"{ssh_host}:{remote_output}/{name}",
                str(local_input_root / name),
            ],
            timeout=1800,
        )
    return verify_input_package(
        local_input_root / INPUT_RECEIPT_NAME,
        local_input_root / INPUT_ARCHIVE_NAME,
    )


def _upload_transfer_package(
    *,
    package_root: Path,
    target_commit: str,
    ssh_host: str,
    ssh_key: Path,
    remote_project_root: str,
) -> dict[str, Any]:
    receipt_path = package_root / TRANSFER_RECEIPT_NAME
    archive_path = package_root / TRANSFER_ARCHIVE_NAME
    receipt = verify_transfer_package(
        receipt_path,
        archive_path,
        expected_source_commit=target_commit,
    )
    base = (
        f"{remote_project_root}/tmp/public-feature-tape-inbox/"
        f"{target_commit}/{receipt['package_id']}"
    )
    _remote(
        [
            "python3",
            "-c",
            _REMOTE_MKDIR_SCRIPT,
            f"{remote_project_root}/tmp",
            base,
        ],
        ssh_host=ssh_host,
        ssh_key=ssh_key,
        timeout=120,
    )
    archive_partial = f"{base}/{TRANSFER_ARCHIVE_NAME}.partial-{uuid.uuid4().hex[:8]}"
    receipt_partial = f"{base}/{TRANSFER_RECEIPT_NAME}.partial-{uuid.uuid4().hex[:8]}"
    _publish_one_remote_file(
        local_path=archive_path,
        remote_partial=archive_partial,
        remote_final=f"{base}/{TRANSFER_ARCHIVE_NAME}",
        expected_sha256=str(receipt["archive_sha256"]),
        ssh_host=ssh_host,
        ssh_key=ssh_key,
    )
    _publish_one_remote_file(
        local_path=receipt_path,
        remote_partial=receipt_partial,
        remote_final=f"{base}/{TRANSFER_RECEIPT_NAME}",
        expected_sha256=_sha256_file(receipt_path),
        ssh_host=ssh_host,
        ssh_key=ssh_key,
    )
    return receipt


def prepare_precomputed_transfer(
    *,
    project_root: Path,
    target_commit: str,
    ssh_host: str,
    ssh_key: Path,
    remote_project_root: str,
    workspace: Path,
) -> dict[str, Any]:
    input_root = workspace / "input"
    output_root = workspace / "output"
    output_root.mkdir()
    input_receipt = _seal_and_download_input(
        local_input_root=input_root,
        ssh_host=ssh_host,
        ssh_key=ssh_key,
        remote_project_root=remote_project_root,
    )
    docker_os = _run(
        ["docker", "info", "--format", "{{.OSType}}"],
        timeout=60,
    ).stdout.strip().lower()
    if docker_os != "linux":
        raise RuntimeError("public feature-tape precompute requires Docker Linux")
    build_context = materialize_target_build_context(
        project_root=project_root,
        target_commit=target_commit,
        output_root=workspace,
    )
    image = f"kstock-precompute:{target_commit[:12]}"
    _run(
        [
            "docker",
            "build",
            "--build-arg",
            f"KSTOCK_SOURCE_COMMIT={target_commit}",
            "-t",
            image,
            str(build_context),
        ],
        cwd=workspace,
        timeout=1800,
    )
    _run(
        docker_precompute_command(
            image=image,
            project_root=project_root,
            input_root=input_root,
            output_root=output_root,
            target_commit=target_commit,
        ),
        cwd=project_root,
        timeout=4 * 60 * 60,
    )
    transfer = _upload_transfer_package(
        package_root=output_root / "package",
        target_commit=target_commit,
        ssh_host=ssh_host,
        ssh_key=ssh_key,
        remote_project_root=remote_project_root,
    )
    return {
        "status": "uploaded",
        "input_id": input_receipt["input_id"],
        "package_id": transfer["package_id"],
        "set_id": transfer["set_id"],
    }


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
) -> None:
    command = remote_source_handoff_command(
        remote_project_root=remote_project_root,
        bundle_path=bundle_path,
        target_ref=target_ref,
        mode=mode,
        target_commit=target_commit,
        extra_options=extra_options,
    )
    _remote(command, ssh_host=ssh_host, ssh_key=ssh_key, timeout=4 * 60 * 60)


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
    with tempfile.TemporaryDirectory(prefix="kstock-release-handoff-") as temporary:
        workspace = Path(temporary)
        precompute: dict[str, Any]
        try:
            precompute = prepare_precomputed_transfer(
                project_root=root,
                target_commit=target_commit,
                ssh_host=ssh_host,
                ssh_key=key,
                remote_project_root=remote_project_root,
                workspace=workspace,
            )
            precompute_status = "uploaded"
        except Exception as exc:
            precompute = {"status": "server_compute_fallback", "reason": str(exc)[:1000]}
            precompute_status = "server_compute_fallback"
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
        invoke_remote_source_handoff(
            ssh_host=ssh_host,
            ssh_key=key,
            remote_project_root=remote_project_root,
            bundle_path=remote_bundle,
            target_ref=target_ref,
            mode=mode,
            target_commit=target_commit,
            extra_options=extra_options,
        )
    return {
        "ok": True,
        "target_commit": target_commit,
        "precompute_status": precompute_status,
        "precompute": precompute,
        "source_handoff_invoked": True,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--ssh-host", required=True)
    parser.add_argument("--ssh-key", type=Path, required=True)
    parser.add_argument("--remote-project-root", default="/home/ubuntu/Kstock")
    parser.add_argument("--target-ref", required=True)
    parser.add_argument("--mode", choices=("full", "stage-only"), required=True)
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
    args = _parser().parse_args(argv)
    try:
        if args.preflight_only:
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
            )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": str(exc)[:4000],
                    "preflight_only": bool(args.preflight_only),
                    "source_handoff_invoked": False,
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
