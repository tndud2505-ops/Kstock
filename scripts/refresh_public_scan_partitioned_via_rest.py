#!/usr/bin/env python3
from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.universe.active_universe import MAXIMUM_LIVE_UNIVERSE_COUNT  # noqa: E402
from domains.universe.tradable_core import (  # noqa: E402
    load_tradable_core_reference_rows,
    resolve_tradable_core_reference_path,
    tradable_core_membership_identity,
)
from storage.snapshot_store import (  # noqa: E402
    load_snapshot_json,
    merge_snapshots,
    save_snapshot_json,
)
from scripts.build_partitioned_shortterm_feature_tape import (  # noqa: E402
    partition_symbol_metadata_by_group,
)
from scripts.refresh_public_scan_via_rest import validate_snapshot  # noqa: E402
from scripts.public_scan_snapshot_release import (  # noqa: E402
    activate_public_scan_snapshot_release,
    public_scan_snapshot_paths,
    seal_public_scan_snapshot_release,
)


DEFAULT_PARTITION_LIMIT = 1_000


def partition_live_universe_rows(
    rows: Sequence[Mapping[str, Any]], *, partition_limit: int
) -> list[list[dict[str, Any]]]:
    normalized = sorted(
        (dict(row) for row in rows),
        key=lambda row: str(row.get("code") or "").strip(),
    )
    if (
        not normalized
        or len(normalized) > MAXIMUM_LIVE_UNIVERSE_COUNT
        or any(not str(row.get("group_key") or "").strip() for row in normalized)
    ):
        raise ValueError("partitioned live scan universe metadata is invalid")
    codes = [str(row.get("code") or "").strip() for row in normalized]
    if len(set(codes)) != len(codes):
        raise ValueError("partitioned live scan universe membership is invalid")
    rows_by_code = dict(zip(codes, normalized, strict=True))
    # RS peers are defined by the official industry, not by the legacy
    # product-facing group_key.  The child scan computes one leader per
    # partition, so splitting an official industry across children produces
    # two different leaders for one public RS group.  Use a temporary grouping
    # key only for partition planning and preserve every original row passed to
    # the child scanner.
    partition_inputs: list[dict[str, Any]] = []
    for row in normalized:
        code = str(row["code"]).strip()
        industry = " ".join(str(row.get("industry") or "").split())
        rs_group_key = (
            f"industry:{industry}"
            if industry
            else f"unclassified_{code}"
        )
        partition_inputs.append({**row, "code": code, "rs_group_key": rs_group_key})
    planned_partitions = partition_symbol_metadata_by_group(
        partition_inputs,
        partition_limit=partition_limit,
    )
    partitions = [
        [dict(rows_by_code[str(row["code"]).strip()]) for row in partition]
        for partition in planned_partitions
    ]
    expected = sorted(codes)
    observed = sorted(
        str(row.get("code") or "") for partition in partitions for row in partition
    )
    if observed != expected:
        raise ValueError("partitioned live scan membership mismatch")
    return partitions


def merge_partition_snapshots(
    partition_paths: Sequence[Path],
    *,
    expected_codes: Sequence[str],
    output_path: Path,
    cache_root: Path,
) -> dict[str, Any]:
    expected = list(expected_codes)
    identity = tradable_core_membership_identity(expected)
    if list(identity["codes"]) != sorted(expected):
        raise ValueError("partitioned live scan expected membership is invalid")
    merged = None
    child_weights: list[tuple[float, float, float]] = []
    for path in partition_paths:
        snapshot = load_snapshot_json(path)
        if snapshot is None:
            raise ValueError("partitioned live scan child snapshot is unreadable")
        child_weights.append(
            (
                float(snapshot.weights.rs),
                float(snapshot.weights.pattern),
                float(snapshot.weights.quality),
            )
        )
        merged = snapshot if merged is None else merge_snapshots(merged, snapshot)
    if merged is None or any(value != child_weights[0] for value in child_weights[1:]):
        raise ValueError("partitioned live scan child scoring contract mismatch")
    merged_codes = [str(row.code or "").strip() for row in merged.items]
    if set(merged_codes) != set(expected) or len(merged_codes) != len(expected):
        raise ValueError("partitioned live scan merged membership mismatch")
    # Child scans finish at different times.  The merged snapshot is one global
    # ranking, so every row must carry the same timestamp as that snapshot.
    # Keeping child timestamps makes the public export correctly fail its
    # snapshot-integrity gate even though the scores and ranks are valid.
    for row in merged.items:
        row.scanned_at = merged.scanned_at
    output = Path(output_path)
    canonical_output = ROOT / "cache" / "latest_scan.json"
    publishes_public_release = (
        os.path.normcase(os.path.abspath(os.fspath(output)))
        == os.path.normcase(os.path.abspath(os.fspath(canonical_output)))
        and not output.is_symlink()
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.parent / f".{output.name}.partitioned.tmp"
    backup = temporary.with_name(f"{temporary.stem}.bak{temporary.suffix}")
    scan_release: dict[str, Any] | None = None
    try:
        save_snapshot_json(merged, temporary)
        payload = validate_snapshot(
            temporary,
            expected,
            cache_root=cache_root,
            max_missing_data_exclusions=0,
        )
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        if publishes_public_release:
            release_root, pointer_path = public_scan_snapshot_paths(ROOT)
            scan_release = seal_public_scan_snapshot_release(
                source_path=temporary,
                release_root=release_root,
                pointer_path=pointer_path,
                expected_codes=expected,
                activate_pointer=False,
            )
        os.replace(temporary, output)
        if scan_release is not None:
            scan_release = activate_public_scan_snapshot_release(
                release_root=release_root,
                pointer_path=pointer_path,
                release_id=str(scan_release["release_id"]),
                expected_codes=expected,
            )
    finally:
        temporary.unlink(missing_ok=True)
        backup.unlink(missing_ok=True)
    return {
        "ok": True,
        "source": "kiwoom_rest_partitioned_global_scan",
        "universe_count": len(expected),
        "membership_fingerprint": identity["fingerprint"],
        "partition_count": len(partition_paths),
        "partition_summaries_combined": False,
        "global_ranking_recomputed": True,
        "public_scan_release_id": scan_release["release_id"] if scan_release else None,
        "public_scan_snapshot_sha256": scan_release["snapshot_sha256"] if scan_release else None,
        "public_scan_snapshot_scanned_at": scan_release["snapshot_scanned_at"] if scan_release else None,
        "output": str(output),
    }


def run_partitioned_scan(
    *,
    env_file: Path,
    universe_path: Path,
    expected_count: int,
    partition_limit: int,
    output_path: Path,
    daily_refresh_report: Path,
    progress_every: int,
) -> dict[str, Any]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    daily_refresh_report.parent.mkdir(parents=True, exist_ok=True)
    rows = load_tradable_core_reference_rows(universe_path)
    if len(rows) != expected_count:
        raise ValueError("partitioned live scan expected count mismatch")
    partitions = partition_live_universe_rows(rows, partition_limit=partition_limit)
    with tempfile.TemporaryDirectory(
        prefix="partitioned-live-scan-", dir=str(output_path.parent)
    ) as temporary_name:
        temporary_root = Path(temporary_name)
        child_outputs: list[Path] = []
        for index, partition in enumerate(partitions):
            source_path = temporary_root / f"part-{index:04d}-universe.json"
            child_path = temporary_root / f"part-{index:04d}-scan.json"
            source_path.write_text(
                json.dumps(partition, ensure_ascii=False, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            command = [
                sys.executable,
                str(ROOT / "scripts" / "refresh_public_scan_via_rest.py"),
                "--env-file",
                str(env_file),
                "--source-snapshot",
                str(source_path),
                "--expected-count",
                str(len(partition)),
                "--output-snapshot",
                str(child_path),
                "--daily-refresh-report",
                str(daily_refresh_report),
                "--min-success-ratio",
                "1.0",
                "--max-missing-data-exclusions",
                "0",
                "--progress-every",
                str(progress_every),
            ]
            completed = subprocess.run(
                command,
                cwd=str(ROOT),
                env=os.environ.copy(),
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            if completed.returncode != 0:
                raise RuntimeError(
                    "partitioned live scan child failed "
                    f"index={index} exit={completed.returncode} "
                    f"error={(completed.stderr or completed.stdout)[-1000:]}"
                )
            child_outputs.append(child_path)
            gc.collect()
        return merge_partition_snapshots(
            child_outputs,
            expected_codes=[str(row["code"]) for row in rows],
            output_path=output_path,
            cache_root=ROOT / "cache" / "daily",
        )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Refresh one live universe in group-aligned bounded subprocesses."
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--universe-path", type=Path, default=None)
    parser.add_argument("--expected-count", type=int, required=True)
    parser.add_argument("--partition-limit", type=int, default=DEFAULT_PARTITION_LIMIT)
    parser.add_argument("--output-snapshot", type=Path, default=ROOT / "cache" / "latest_scan.json")
    parser.add_argument(
        "--daily-refresh-report",
        type=Path,
        default=ROOT / "tmp" / "public_longterm_daily_rest_refresh.last.json",
    )
    parser.add_argument("--progress-every", type=int, default=100)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    universe_path = resolve_tradable_core_reference_path(args.universe_path)
    result = run_partitioned_scan(
        env_file=args.env_file.resolve(),
        universe_path=universe_path.resolve(),
        expected_count=int(args.expected_count),
        partition_limit=int(args.partition_limit),
        output_path=args.output_snapshot.resolve(),
        daily_refresh_report=args.daily_refresh_report.resolve(),
        progress_every=int(args.progress_every),
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "merge_partition_snapshots",
    "partition_live_universe_rows",
    "run_partitioned_scan",
]
