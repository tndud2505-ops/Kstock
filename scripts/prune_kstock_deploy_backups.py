from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
from pathlib import Path


DEPLOY_BACKUP_PATTERN = re.compile(r"deploy-[0-9]{8}T[0-9]{6}Z")


def prune_deploy_backups(
    backup_root: Path,
    *,
    keep: int,
    execute: bool,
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
    removed = candidates[keep:]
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
        "retained": [path.name for path in candidates[:keep]],
        "removed": [path.name for path in removed],
        "removed_bytes": removed_bytes,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup-root", type=Path, required=True)
    parser.add_argument("--keep", type=int, default=3)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    result = prune_deploy_backups(
        args.backup_root,
        keep=args.keep,
        execute=args.execute,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
