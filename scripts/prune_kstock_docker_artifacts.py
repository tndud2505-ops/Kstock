from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Iterable


ROLLBACK_REPOSITORY = re.compile(r"^kstock-rollback-[a-z0-9-]+$")
ROLLBACK_TAG = re.compile(r"^\d{8}T\d{6}Z$")


def select_retired_rollback_refs(rows: Iterable[tuple[str, str]], *, keep: int) -> list[str]:
    if keep < 1:
        raise ValueError("rollback keep count must be at least 1")
    grouped: dict[str, set[str]] = defaultdict(set)
    for repository, tag in rows:
        if ROLLBACK_REPOSITORY.fullmatch(repository) and ROLLBACK_TAG.fullmatch(tag):
            grouped[repository].add(tag)
    retired: list[str] = []
    for repository in sorted(grouped):
        tags = sorted(grouped[repository], reverse=True)
        retired.extend(f"{repository}:{tag}" for tag in tags[keep:])
    return retired


def _run(command: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=check)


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


def prune_docker_artifacts(
    *,
    project_root: Path,
    rollback_keep: int,
    build_cache_keep_storage: str,
    execute: bool,
) -> dict[str, object]:
    started = time.monotonic()
    before_disk = shutil.disk_usage(project_root)
    before_usage = _docker_usage()
    retired = select_retired_rollback_refs(_docker_image_rows(), keep=rollback_keep)
    removed: list[str] = []
    skipped: list[dict[str, str]] = []
    if execute:
        for reference in retired:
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
        dangling = _run(["docker", "image", "prune", "-f"], check=False)
        builder = _run(
            [
                "docker",
                "builder",
                "prune",
                "-af",
                "--keep-storage",
                build_cache_keep_storage,
            ],
            check=False,
        )
    else:
        dangling = None
        builder = None
    after_disk = shutil.disk_usage(project_root)
    after_usage = _docker_usage()
    return {
        "ok": not skipped
        and (dangling is None or dangling.returncode == 0)
        and (builder is None or builder.returncode == 0),
        "execute": execute,
        "rollback_keep_per_repository": rollback_keep,
        "build_cache_keep_storage": build_cache_keep_storage,
        "rollback_retired_count": len(retired),
        "rollback_removed_count": len(removed),
        "rollback_retired_refs": retired,
        "rollback_skipped": skipped,
        "image_prune_exit_code": dangling.returncode if dangling is not None else None,
        "builder_prune_exit_code": builder.returncode if builder is not None else None,
        "disk_free_bytes_before": before_disk.free,
        "disk_free_bytes_after": after_disk.free,
        "disk_reclaimed_bytes": max(0, after_disk.free - before_disk.free),
        "docker_usage_before": before_usage,
        "docker_usage_after": after_usage,
        "duration_seconds": round(time.monotonic() - started, 3),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prune bounded KSTOCK Docker rollback images and unused build cache."
    )
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--rollback-keep", type=int, default=3)
    parser.add_argument("--build-cache-keep-storage", default="4GB")
    parser.add_argument("--execute", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.rollback_keep < 1:
        raise SystemExit("--rollback-keep must be at least 1")
    if not re.fullmatch(r"\d+(?:\.\d+)?(?:[KMGTP]B|B)", args.build_cache_keep_storage, re.I):
        raise SystemExit("--build-cache-keep-storage must be a Docker size such as 4GB")
    result = prune_docker_artifacts(
        project_root=args.project_root.resolve(),
        rollback_keep=args.rollback_keep,
        build_cache_keep_storage=args.build_cache_keep_storage.upper(),
        execute=bool(args.execute),
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
