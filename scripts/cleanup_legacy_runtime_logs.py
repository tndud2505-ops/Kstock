"""Remove the retired high-volume per-module runtime JSONL files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence


LEGACY_RUNTIME_LOG_NAMES = (
    "autotrade_decision.jsonl",
    "autotrade_loop.jsonl",
    "account_service.jsonl",
    "collector.jsonl",
    "scan_service.jsonl",
    "rs_service.jsonl",
    "kiwoom_client.jsonl",
    "rs_laggard.jsonl",
)


def cleanup_legacy_runtime_logs(*, project_root: Path, execute: bool = False) -> dict[str, Any]:
    root = project_root.resolve()
    debug_dir = (root / "cache" / "debug").resolve()
    expected_parent = (root / "cache").resolve()
    if debug_dir.parent != expected_parent:
        raise ValueError("legacy debug directory escaped the project cache root")

    found: list[dict[str, Any]] = []
    removed: list[str] = []
    total_bytes = 0
    for name in LEGACY_RUNTIME_LOG_NAMES:
        path = (debug_dir / name).resolve()
        if path.parent != debug_dir or not path.is_file():
            continue
        size = path.stat().st_size
        total_bytes += size
        relative = path.relative_to(root).as_posix()
        found.append({"path": relative, "bytes": size})
        if execute:
            path.unlink()
            removed.append(relative)

    return {
        "project_root": str(root),
        "execute": bool(execute),
        "found_count": len(found),
        "total_bytes": total_bytes,
        "found": found,
        "removed": removed,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    result = cleanup_legacy_runtime_logs(project_root=args.project_root, execute=args.execute)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
