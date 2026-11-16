from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager, nullcontext
from datetime import datetime
import json
import math
import os
import re
import shutil
import stat
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Iterable


ROLLBACK_REPOSITORY = re.compile(r"^kstock-rollback-[a-z0-9-]+$")
ROLLBACK_TAG = re.compile(r"^(?:deploy-)?(?P<stamp>\d{8}T\d{6}Z)$")
PREBUILD_REPOSITORY = re.compile(
    r"^kstock-prebuild-rollback-(?:public-api|trading-api|morning-pipeline|trading-scheduler)$"
)
PREBUILD_TAG = re.compile(r"^\d{8}T\d{6}Z$")
PUBLIC_SOURCE_REPOSITORY = "kstock-public-source"
PUBLIC_SOURCE_TRANSIENT_TAG = re.compile(r"^(?:build-)?[0-9a-f]{40}$")
PUBLIC_SOURCE_ROLLBACK_TAG = re.compile(r"^rollback-(?P<stamp>\d{8}T\d{6}Z)$")
RETIRED_ONE_OFF_REPOSITORIES = frozenset(
    {
        "kstock-leadlag-stage",
        "kstock-manual-public-recovery",
        "kstock-public-research-scheduler",
        "kstock-unavailable-symbol-test",
    }
)


def select_retired_rollback_refs(rows: Iterable[tuple[str, str]], *, keep: int) -> list[str]:
    if keep < 1:
        raise ValueError("rollback keep count must be at least 1")
    grouped: dict[str, dict[str, str]] = defaultdict(dict)
    for repository, tag in rows:
        tag_match = ROLLBACK_TAG.fullmatch(tag)
        if ROLLBACK_REPOSITORY.fullmatch(repository) and tag_match:
            grouped[repository][tag] = tag_match.group("stamp")
    retired: list[str] = []
    for repository in sorted(grouped):
        tags = sorted(
            grouped[repository],
            key=lambda tag: (grouped[repository][tag], tag),
            reverse=True,
        )
        retired.extend(f"{repository}:{tag}" for tag in tags[keep:])
    return retired


def select_retired_kstock_refs(
    rows: Iterable[tuple[str, str]],
    *,
    rollback_keep: int,
    public_source_rollback_keep: int,
) -> list[str]:
    if public_source_rollback_keep < 0:
        raise ValueError("public-source rollback keep count cannot be negative")
    rows = list(rows)
    retired = set(select_retired_rollback_refs(rows, keep=rollback_keep))
    public_source_rollbacks: dict[str, str] = {}
    for repository, tag in rows:
        if PREBUILD_REPOSITORY.fullmatch(repository) and PREBUILD_TAG.fullmatch(tag):
            retired.add(f"{repository}:{tag}")
            continue
        if repository in RETIRED_ONE_OFF_REPOSITORIES and tag != "<none>":
            retired.add(f"{repository}:{tag}")
            continue
        if repository != PUBLIC_SOURCE_REPOSITORY:
            continue
        rollback_match = PUBLIC_SOURCE_ROLLBACK_TAG.fullmatch(tag)
        if rollback_match:
            public_source_rollbacks[tag] = rollback_match.group("stamp")
        elif PUBLIC_SOURCE_TRANSIENT_TAG.fullmatch(tag):
            retired.add(f"{repository}:{tag}")
    ordered_public_rollbacks = sorted(
        public_source_rollbacks,
        key=lambda tag: (public_source_rollbacks[tag], tag),
        reverse=True,
    )
    retired.update(
        f"{PUBLIC_SOURCE_REPOSITORY}:{tag}"
        for tag in ordered_public_rollbacks[public_source_rollback_keep:]
    )
    return sorted(retired)


def _run(
    command: list[str], *, check: bool = True, timeout: float = 120
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=check, timeout=timeout)


def _docker_image_rows() -> list[tuple[str, str]]:
    result = _run(["docker", "image", "ls", "--format", "{{.Repository}}|{{.Tag}}"])
    rows: list[tuple[str, str]] = []
    for raw in result.stdout.splitlines():
        repository, separator, tag = raw.partition("|")
        if separator:
            rows.append((repository.strip(), tag.strip()))
    return rows


def _docker_usage() -> list[dict[str, object]]:
    result = _run(["docker", "system", "df", "--format", "{{json .}}"])
    rows: list[dict[str, object]] = []
    for raw in result.stdout.splitlines():
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
IMAGE_FORMAT = (
    '{"Id":{{json .Id}},"RepoTags":{{json .RepoTags}},'
    '"Created":{{json .Created}},"Size":{{json .Size}}}'
)
CONTAINER_FORMAT = '{"Id":{{json .Id}},"Name":{{json .Name}},"Image":{{json .Image}}}'
RECOVERY_MARKERS = ("prebuild_image_tag_restore.required", "private_runtime_rollback.required")


def require_storage_capacity(
    project_root: Path, minimum_free_bytes: int = 10 * 1024**3
) -> dict[str, object]:
    """Disk-only admission for heavy writes, including callers without Docker access."""
    if minimum_free_bytes < 0:
        raise ValueError("minimum_free_bytes cannot be negative")
    disk = shutil.disk_usage(project_root)
    if disk.free < minimum_free_bytes:
        raise RuntimeError(
            f"Insufficient storage at {project_root}: free={disk.free} bytes, "
            f"minimum={minimum_free_bytes} bytes, total={disk.total} bytes. "
            "Free space with the host storage-maintenance harness before heavy writes; "
            "do not remove runtime or recovery images."
        )
    return {"ok": True, "total_bytes": disk.total, "free_bytes": disk.free,
            "minimum_free_bytes": minimum_free_bytes}


@contextmanager
def _storage_locks(project_root: Path):
    """Reuse the existing lock order; never unlock an inherited open description."""
    try:
        import fcntl
    except ImportError:
        raise RuntimeError("Storage execution requires Linux flock ownership") from None
    temporary = project_root / "tmp"
    temporary.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        for name, variable in (
            ("aws_deploy_harness.lock", "KSTOCK_DEPLOY_LOCK_FD"),
            ("aws_runtime_recreation.lock", "KSTOCK_RUNTIME_RECREATION_LOCK_FD"),
        ):
            path = temporary / name
            inherited = os.environ.get(variable)
            try:
                if inherited is not None:
                    if not inherited.isdecimal():
                        raise RuntimeError(f"Invalid inherited storage lock: {variable}")
                    descriptor = os.dup(int(inherited))
                else:
                    descriptor = os.open(
                        path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600
                    )
                stack.callback(os.close, descriptor)
                observed = os.fstat(descriptor)
                if (not stat.S_ISREG(observed.st_mode)
                        or path.is_symlink() or not os.path.samestat(observed, path.stat())):
                    raise RuntimeError(f"Storage lock identity mismatch: {name}")
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RuntimeError(
                    f"Storage maintenance refused: {name} is busy or its descriptor is invalid"
                ) from None
        yield


def _require_storage_idle(project_root: Path) -> None:
    for name in RECOVERY_MARKERS:
        if os.path.lexists(project_root / "tmp" / name):
            raise RuntimeError(f"Storage maintenance refused: unresolved recovery marker {name}")
    # Read process arguments only to classify jobs; never put them in receipts.
    processes: dict[int, tuple[int, str]] = {}
    for raw in _run(["ps", "-eo", "pid=,ppid=,args="]).stdout.splitlines():
        parts = raw.strip().split(None, 2)
        if len(parts) == 3:
            processes[int(parts[0])] = (int(parts[1]), parts[2])
    ancestors: set[int] = set()
    pid = os.getpid()
    while pid in processes and pid not in ancestors:
        ancestors.add(pid)
        pid = processes[pid][0]
    build = re.compile(
        r"(?:^|[/\s])(?:docker\s+(?:build(?:\s|$)|buildx\s+.*?\bbuild(?:\s|$)|"
        r"compose\s+.*?\bbuild(?:\s|$))|buildctl\s+.*?\bbuild(?:\s|$))"
    )
    handoff = re.compile(
        r"(?:^|[/\s])run_aws_(?:(?:public_)?source_handoff\.(?:sh|py)|deploy_harness\.sh)(?:\s|$)"
    )
    for pid, (_, arguments) in processes.items():
        # The owning harness may call this core before its own build starts.
        if build.search(arguments) or (pid not in ancestors and handoff.search(arguments)):
            raise RuntimeError(f"Storage maintenance refused: active build/handoff (pid {pid})")


def _storage_images() -> list[dict]:
    identifiers = list(dict.fromkeys(
        _run(["docker", "image", "ls", "--all", "--quiet", "--no-trunc"]).stdout.split()
    ))
    images = []
    for offset in range(0, len(identifiers), 40):
        result = _run(["docker", "image", "inspect", "--format", IMAGE_FORMAT,
                       *identifiers[offset:offset + 40]])
        images.extend(json.loads(line) for line in result.stdout.splitlines() if line.strip())
    for image in images:
        if not IMAGE_ID.fullmatch(image["Id"]):
            raise RuntimeError("Storage inventory did not return a full Docker image ID")
    return images


def _storage_containers() -> dict[str, tuple[str, str]]:
    identifiers = _run(["docker", "ps", "--all", "--quiet", "--no-trunc"]).stdout.split()
    containers = {}
    for offset in range(0, len(identifiers), 40):
        result = _run(["docker", "container", "inspect", "--format", CONTAINER_FORMAT,
                       *identifiers[offset:offset + 40]])
        for line in result.stdout.splitlines():
            if line.strip():
                item = json.loads(line)
                containers[item["Id"]] = (item["Name"], item["Image"])
    return containers


def _recovery_image_ids(project_root: Path) -> set[str]:
    configured_root = os.environ.get("KSTOCK_DEPLOY_BACKUP_ROOT")
    backup_root = Path(configured_root) if configured_root else Path.home() / "kstock-deploy-backups"
    paths = set(backup_root.glob("*/rollback.compose.yaml"))
    paths.update(backup_root.glob("*/*images*.json"))
    paths.update((project_root / "tmp").glob("*.required"))
    for path in (project_root / "tmp").glob("source-handoff.*"):
        if path.is_dir() and not path.is_symlink():
            paths.update(path.glob("*.json"))
        elif path.suffix == ".json":
            paths.add(path)
    protected = set()
    for path in sorted(paths):
        observed = path.lstat()
        if not stat.S_ISREG(observed.st_mode) or observed.st_size > 1024**2:
            raise RuntimeError(f"Storage maintenance refused: recovery reference is not a small regular file: {path.name}")
        # Read only bounded recovery metadata, never environment files or its contents in a receipt.
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            content = stream.read(1024**2 + 1)
        if len(content) > 1024**2:
            raise RuntimeError("Storage maintenance refused: recovery metadata grew during inventory")
        protected.update(IMAGE_ID.findall(content))
    return protected


def _storage_candidates(
    images: list[dict], protected: set[str], *, min_age_hours: float, now: float
) -> list[dict]:
    cutoff = now - min_age_hours * 3600
    candidates = []
    for image in images:
        created = datetime.fromisoformat(image["Created"].replace("Z", "+00:00"))
        if created.tzinfo is None:
            raise RuntimeError("Storage inventory has an image creation time without a timezone")
        if not image.get("RepoTags") and image["Id"] not in protected and created.timestamp() < cutoff:
            candidates.append(image)
    # Newer children first; Docker's non-forced removal remains the dependency/race guard.
    return sorted(candidates, key=lambda item: item["Created"], reverse=True)


def _maintain_storage(
    project_root: Path, *, execute: bool, min_age_hours: float, minimum_free_bytes: int
) -> dict[str, object]:
    """Internal core; executing callers already own both verified project locks."""
    started = time.monotonic()
    if execute:
        _require_storage_idle(project_root)
    before_disk = shutil.disk_usage(project_root)
    before_usage = _docker_usage()
    images = _storage_images()
    containers = _storage_containers()
    tags = {tag: image["Id"] for image in images for tag in (image.get("RepoTags") or [])}
    recovery = _recovery_image_ids(project_root)
    protected = recovery | {image for _, image in containers.values()} | set(tags.values())
    candidates = _storage_candidates(images, protected, min_age_hours=min_age_hours, now=time.time())
    removed, already_removed, skipped, errors = [], [], [], []
    cache: dict[str, object] = {
        "executed": False, "filter": f"until={min_age_hours:g}h",
        "cold_rebuild_cost": "Removing unused aged shared cache can make subsequent builds slower.",
    }
    try:
        if execute:
            for image in candidates:
                identifier = image["Id"]
                current = _run(["docker", "image", "inspect", "--format", IMAGE_FORMAT, identifier], check=False)
                if current.returncode:
                    if "no such image" in (current.stderr + current.stdout).lower():
                        already_removed.append(identifier)
                        continue
                    raise RuntimeError("Docker could not re-inspect a storage candidate")
                observed = json.loads(current.stdout)
                if observed["Id"] != identifier:
                    raise RuntimeError("Storage candidate image identity changed")
                if observed.get("RepoTags"):
                    skipped.append({"id": identifier, "reason": "now tagged"})
                    continue
                result = _run(["docker", "image", "rm", "--no-prune", identifier], check=False)
                if result.returncode == 0:
                    removed.append(identifier)
                else:
                    skipped.append({"id": identifier, "reason": (result.stderr or result.stdout).strip()[:500]})
            _require_storage_idle(project_root)
            result = _run(["docker", "builder", "prune", "--all", "--force", "--filter", cache["filter"]],
                          check=False, timeout=300)
            cache.update(executed=True, returncode=result.returncode,
                         stdout=result.stdout[-16384:], stderr=result.stderr[-16384:])
            if result.returncode:
                errors.append("Docker builder cache maintenance failed")
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        # Do not echo subprocess exceptions: they can carry unrelated command output.
        errors.append(str(exc) if isinstance(exc, RuntimeError) else f"Storage operation failed ({type(exc).__name__})")
    preserved = None
    after_usage = before_usage
    if execute:
        try:
            after_tags = {tag: image["Id"] for image in _storage_images() for tag in (image.get("RepoTags") or [])}
            after_containers = _storage_containers()
            preserved = (all(after_tags.get(tag) == image for tag, image in tags.items())
                         and all(after_containers.get(cid) == identity for cid, identity in containers.items()))
            if not preserved:
                errors.append("Storage preservation failed: a tag or container identity changed; retain recovery evidence")
            after_usage = _docker_usage()
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
            errors.append("Storage preservation could not be verified; retain recovery evidence")
    after_disk = shutil.disk_usage(project_root)
    try:
        capacity = require_storage_capacity(project_root, minimum_free_bytes)
    except RuntimeError as exc:
        capacity = {"ok": False, "total_bytes": after_disk.total, "free_bytes": after_disk.free,
                    "minimum_free_bytes": minimum_free_bytes, "error": str(exc)}
        errors.append(str(exc))
    return {
        "ok": not errors, "execute": execute, "unused_min_age_hours": min_age_hours,
        "candidates": [{"id": image["Id"], "created": image["Created"], "size_bytes": image["Size"]}
                       for image in candidates],
        "removed_image_ids": removed, "already_removed_image_ids": already_removed,
        "skipped": skipped, "errors": errors, "builder_cache": cache,
        "protected_recovery_image_count": len(recovery), "preserved_tag_count": len(tags),
        "preserved_container_count": len(containers), "identities_preserved": preserved,
        "disk_total_bytes": after_disk.total, "disk_free_bytes_before": before_disk.free,
        "disk_free_bytes_after": after_disk.free,
        "disk_reclaimed_bytes": after_disk.free - before_disk.free if execute else None,
        "capacity": capacity, "docker_usage_before": before_usage, "docker_usage_after": after_usage,
        "duration_seconds": round(time.monotonic() - started, 3),
    }


def maintain_storage(
    project_root: Path, *, execute: bool = False, min_age_hours: float = 168,
    minimum_free_bytes: int = 10 * 1024**3,
) -> dict[str, object]:
    """Opt-in shared maintenance; dry runs never delete images or prune cache.

    Guard/inventory failures raise before mutation. Attempt receipts set ``ok``
    false for preservation, cache, or remaining capacity failures; no runtime is stopped.
    """
    if not math.isfinite(min_age_hours) or min_age_hours < 0:
        raise ValueError("min_age_hours must be finite and non-negative")
    if minimum_free_bytes < 0:
        raise ValueError("minimum_free_bytes cannot be negative")
    project_root = project_root.resolve()
    with _storage_locks(project_root) if execute else nullcontext():
        return _maintain_storage(project_root, execute=execute, min_age_hours=min_age_hours,
                                 minimum_free_bytes=minimum_free_bytes)


def prune_docker_artifacts(
    *,
    project_root: Path,
    rollback_keep: int,
    public_source_rollback_keep: int,
    execute: bool,
) -> dict[str, object]:
    started = time.monotonic()
    before_disk = shutil.disk_usage(project_root)
    before_usage = _docker_usage()
    retired = select_retired_kstock_refs(
        _docker_image_rows(),
        rollback_keep=rollback_keep,
        public_source_rollback_keep=public_source_rollback_keep,
    )
    removed: list[str] = []
    skipped: list[dict[str, str]] = []
    transition_marker = project_root / "tmp" / "prebuild_image_tag_restore.required"
    if execute and os.path.lexists(transition_marker):
        skipped.append(
            {
                "reference": str(transition_marker),
                "error": "KSTOCK runtime image/source transition is unresolved",
            }
        )
    if execute:
        for reference in retired if not skipped else []:
            result = _run(["docker", "image", "rm", reference], check=False)
            if result.returncode == 0:
                removed.append(reference)
            else:
                skipped.append(
                    {
                        "reference": reference,
                        "error": (result.stderr or result.stdout).strip()[:500],
                    }
                )
    after_disk = shutil.disk_usage(project_root)
    after_usage = _docker_usage()
    return {
        "ok": not skipped,
        "execute": execute,
        "rollback_keep_per_repository": rollback_keep,
        "public_source_rollback_keep": public_source_rollback_keep,
        "kstock_retired_count": len(retired),
        "kstock_removed_count": len(removed),
        "kstock_retired_refs": retired,
        "kstock_skipped": skipped,
        "shared_docker_prune": False,
        "disk_free_bytes_before": before_disk.free,
        "disk_free_bytes_after": after_disk.free,
        "disk_reclaimed_bytes": max(0, after_disk.free - before_disk.free),
        "docker_usage_before": before_usage,
        "docker_usage_after": after_usage,
        "duration_seconds": round(time.monotonic() - started, 3),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bounded KSTOCK tag retention and opt-in aged unused shared Docker maintenance."
    )
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--rollback-keep", type=int, default=1)
    parser.add_argument("--public-source-rollback-keep", type=int, default=0)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--mode", choices=("tagged", "storage", "all"), default="tagged")
    parser.add_argument("--minimum-free-gib", type=float, default=10)
    parser.add_argument("--unused-min-age-hours", type=float, default=168)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.rollback_keep < 1:
        raise SystemExit("--rollback-keep must be at least 1")
    if args.public_source_rollback_keep < 0:
        raise SystemExit("--public-source-rollback-keep cannot be negative")
    if not math.isfinite(args.minimum_free_gib) or args.minimum_free_gib < 0:
        raise SystemExit("--minimum-free-gib must be finite and non-negative")
    if not math.isfinite(args.unused_min_age_hours) or args.unused_min_age_hours < 0:
        raise SystemExit("--unused-min-age-hours must be finite and non-negative")
    root = args.project_root.resolve()
    storage_arguments = {"execute": bool(args.execute), "min_age_hours": args.unused_min_age_hours,
                         "minimum_free_bytes": int(args.minimum_free_gib * 1024**3)}
    try:
        if args.mode == "tagged":
            result = prune_docker_artifacts(
                project_root=root, rollback_keep=args.rollback_keep,
                public_source_rollback_keep=args.public_source_rollback_keep, execute=bool(args.execute),
            )
        elif args.mode == "storage":
            result = maintain_storage(root, **storage_arguments)
        else:
            with _storage_locks(root) if args.execute else nullcontext():
                if args.execute:
                    _require_storage_idle(root)
                tagged = prune_docker_artifacts(
                    project_root=root, rollback_keep=args.rollback_keep,
                    public_source_rollback_keep=args.public_source_rollback_keep, execute=bool(args.execute),
                )
                storage = _maintain_storage(root, **storage_arguments)
                result = {"ok": bool(tagged["ok"] and storage["ok"]), "tagged": tagged, "storage": storage}
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        result = {"ok": False, "execute": bool(args.execute), "mode": args.mode,
                  "error": str(exc) if isinstance(exc, RuntimeError)
                  else f"Docker maintenance failed ({type(exc).__name__})"}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
