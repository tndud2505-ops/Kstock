from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Iterable


DEPLOY_BACKUP_PATTERN = re.compile(r"deploy-[0-9]{8}T[0-9]{6}Z")


def prune_deploy_backups(
    backup_root: Path,
    *,
    keep: int,
    execute: bool,
    protected_paths: Iterable[Path] = (),
) -> dict[str, object]:
    if keep < 1:
        raise ValueError("keep must be at least 1")
    root_stat = os.lstat(backup_root)
    current_uid = os.getuid() if hasattr(os, "getuid") else root_stat.st_uid
    if not stat.S_ISDIR(root_stat.st_mode) or root_stat.st_uid != current_uid:
        raise ValueError("backup root must be an owned directory")
    resolved_root = backup_root.resolve(strict=True)
    if backup_root.is_symlink():
        raise ValueError("backup root must not be a symlink")

    protected = set(protected_paths)
    candidates: list[Path] = []
    for entry in resolved_root.iterdir():
        if DEPLOY_BACKUP_PATTERN.fullmatch(entry.name) is None:
            continue
        entry_stat = os.lstat(entry)
        if not stat.S_ISDIR(entry_stat.st_mode) or entry_stat.st_uid != current_uid:
            raise ValueError(f"deploy backup is not an owned directory: {entry}")
        if entry.is_symlink() or entry.parent != resolved_root:
            raise ValueError(f"deploy backup path is unsafe: {entry}")
        candidates.append(entry)

    candidates.sort(key=lambda path: path.name, reverse=True)
    retained = set(candidates[:keep]) | protected
    removed = [path for path in candidates if path not in retained]
    removed_bytes = 0
    for path in removed:
        removed_bytes += sum(
            item.lstat().st_size
            for item in path.rglob("*")
            if not item.is_symlink() and item.is_file()
        )
        if execute:
            shutil.rmtree(path)

    return {
        "ok": True,
        "execute": execute,
        "keep": keep,
        "retained": [path.name for path in candidates if path in retained],
        "removed": [path.name for path in removed],
        "removed_bytes": removed_bytes,
    }


def mounted_deploy_backups(backup_root: Path) -> set[Path]:
    """Protect actual bind dependencies, including stopped rollback containers."""
    root = backup_root.resolve(strict=True)
    containers = subprocess.check_output(["docker", "ps", "-aq"], text=True).split()
    if not containers:
        return set()
    mounts = subprocess.check_output(
        ["docker", "inspect", "--format", "{{json .Mounts}}", *containers], text=True,
    )
    protected: set[Path] = set()
    for line in mounts.splitlines():
        for mount in json.loads(line):
            if mount.get("Type") != "bind":
                continue
            source = Path(mount["Source"])
            try:
                relative = source.relative_to(root)
            except ValueError:
                continue
            if relative.parts and DEPLOY_BACKUP_PATTERN.fullmatch(relative.parts[0]):
                protected.add(root / relative.parts[0])
    return protected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup-root", type=Path, required=True)
    parser.add_argument("--keep", type=int, default=1)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--protect-live-mounts", action="store_true")
    args = parser.parse_args()
    result = prune_deploy_backups(
        args.backup_root,
        keep=args.keep,
        execute=args.execute,
        protected_paths=mounted_deploy_backups(args.backup_root) if args.protect_live_mounts else (),
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
