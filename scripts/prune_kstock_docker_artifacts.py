from __future__ import annotations

import argparse
import json
import os
import re
import shutil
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
        description="Prune only bounded, explicitly named KSTOCK Docker image references."
    )
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--rollback-keep", type=int, default=1)
    parser.add_argument("--public-source-rollback-keep", type=int, default=0)
    parser.add_argument("--execute", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.rollback_keep < 1:
        raise SystemExit("--rollback-keep must be at least 1")
    if args.public_source_rollback_keep < 0:
        raise SystemExit("--public-source-rollback-keep cannot be negative")
    result = prune_docker_artifacts(
        project_root=args.project_root.resolve(),
        rollback_keep=args.rollback_keep,
        public_source_rollback_keep=args.public_source_rollback_keep,
        execute=bool(args.execute),
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
