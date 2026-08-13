from __future__ import annotations

import argparse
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

from domains.strategy_parameters.promotion_policy import write_json_atomic
from domains.universe.tradable_core import load_tradable_core_reference_rows
from scripts.refresh_public_scan_partitioned_via_rest import (
    partition_live_universe_rows,
)


SCHEMA_VERSION = "partitioned-public-daily-refresh-v1"
DEFAULT_REPORT = ROOT / "tmp" / "public_longterm_daily_rest_refresh.last.json"


def _write_rows(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.write_text(
        json.dumps([dict(row) for row in rows], ensure_ascii=False, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )


def _load_report(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("partitioned daily child report is unreadable") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("partitioned daily child report must be an object")
    return payload


def combine_partition_reports(
    reports: Sequence[Mapping[str, Any]],
    *,
    expected_count: int,
    partition_limit: int,
    max_failures: int = 0,
    max_insufficient_history: int = 10,
) -> dict[str, Any]:
    if not reports:
        raise RuntimeError("partitioned daily refresh produced no reports")
    end_dates = {str(report.get("end_date") or "") for report in reports}
    if len(end_dates) != 1 or "" in end_dates:
        raise RuntimeError("partitioned daily children resolved different sessions")
    if any(report.get("ok") is not True for report in reports):
        raise RuntimeError("partitioned daily child failed its local contract")
    child_counts = [int(report.get("expected_count") or 0) for report in reports]
    if (
        any(count < 1 or count > partition_limit for count in child_counts)
        or sum(child_counts) != expected_count
        or sum(int(report.get("accounted_count") or 0) for report in reports)
        != expected_count
    ):
        raise RuntimeError("partitioned daily membership accounting mismatch")
    failures = [dict(row) for report in reports for row in report.get("failures") or []]
    insufficient = [
        dict(row)
        for report in reports
        for row in report.get("insufficient_history") or []
    ]
    if len(failures) > max_failures or len(insufficient) > max_insufficient_history:
        raise RuntimeError("partitioned daily global failure allowance exceeded")
    return {
        "schema_version": SCHEMA_VERSION,
        "ok": True,
        "source": "kiwoom_rest_daily_bars_partitioned_read_only",
        "end_date": next(iter(end_dates)),
        "source_count": expected_count,
        "expected_count": expected_count,
        "candidate_count": expected_count,
        "accounted_count": expected_count,
        "partition_count": len(reports),
        "partition_limit": partition_limit,
        "partition_counts": child_counts,
        "partitions_processed_sequentially": True,
        "child_process_memory_released": True,
        "partition_results_combined": False,
        "shared_per_symbol_cache": True,
        "refreshed_count": sum(int(report.get("refreshed_count") or 0) for report in reports),
        "reused_count": sum(int(report.get("reused_count") or 0) for report in reports),
        "failure_count": len(failures),
        "failures": failures,
        "insufficient_history_count": len(insufficient),
        "insufficient_history": insufficient,
        "quarantined_count": sum(int(report.get("quarantined_count") or 0) for report in reports),
        "public_chart_fallback_count": sum(
            int(report.get("public_chart_fallback_count") or 0) for report in reports
        ),
        "children": [
            {
                "index": index,
                "expected_count": child_counts[index],
                "refreshed_count": int(report.get("refreshed_count") or 0),
                "reused_count": int(report.get("reused_count") or 0),
                "failure_count": int(report.get("failure_count") or 0),
                "insufficient_history_count": int(
                    report.get("insufficient_history_count") or 0
                ),
            }
            for index, report in enumerate(reports)
        ],
    }


def run_partitioned_daily_refresh(
    *,
    universe_path: Path,
    env_file: Path,
    cache_root: Path,
    report_path: Path,
    expected_count: int,
    partition_limit: int,
    end_date: str = "",
    max_failures: int = 0,
    max_insufficient_history: int = 10,
    progress_every: int = 100,
) -> dict[str, Any]:
    rows = load_tradable_core_reference_rows(universe_path)
    if len(rows) != expected_count:
        raise RuntimeError(
            f"partitioned daily expected {expected_count} rows, got {len(rows)}"
        )
    partitions = partition_live_universe_rows(rows, partition_limit=partition_limit)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    cache_root.mkdir(parents=True, exist_ok=True)
    child_reports: list[dict[str, Any]] = []
    resolved_end_date = str(end_date or "")
    safe_env = dict(os.environ)
    for key in (
        "KIWOOM_REST_LIVE_ORDERS",
        "KIWOOM_GATEWAY_ENABLE_LIVE_ORDERS",
        "KIWOOM_REST_TRADING_LIVE_ORDERS",
    ):
        safe_env[key] = "0"
    with tempfile.TemporaryDirectory(
        prefix="partitioned-daily-", dir=report_path.parent
    ) as temporary_dir:
        temporary = Path(temporary_dir)
        for index, partition in enumerate(partitions):
            child_universe = temporary / f"universe-{index:02d}.json"
            child_report = temporary / f"report-{index:02d}.json"
            child_log = temporary / f"child-{index:02d}.log"
            _write_rows(child_universe, partition)
            command = [
                sys.executable,
                str(ROOT / "scripts" / "refresh_public_longterm_daily_via_rest.py"),
                "--env-file",
                str(env_file),
                "--universe-path",
                str(child_universe),
                "--expected-count",
                str(len(partition)),
                "--cache-root",
                str(cache_root),
                "--max-failures",
                str(max(0, max_failures - sum(int(item.get("failure_count") or 0) for item in child_reports))),
                "--max-insufficient-history",
                str(max(0, max_insufficient_history - sum(int(item.get("insufficient_history_count") or 0) for item in child_reports))),
                "--progress-every",
                str(progress_every),
                "--report",
                str(child_report),
            ]
            if resolved_end_date:
                command.extend(["--end-date", resolved_end_date])
            with child_log.open("wb") as log_handle:
                completed = subprocess.run(
                    command,
                    cwd=ROOT,
                    env=safe_env,
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
            if completed.returncode != 0:
                tail = child_log.read_text(encoding="utf-8", errors="replace")[-2000:]
                raise RuntimeError(
                    f"partitioned daily child {index} failed: {tail}"
                )
            observed = _load_report(child_report)
            resolved_end_date = str(observed.get("end_date") or "")
            child_reports.append(observed)
    combined = combine_partition_reports(
        child_reports,
        expected_count=expected_count,
        partition_limit=partition_limit,
        max_failures=max_failures,
        max_insufficient_history=max_insufficient_history,
    )
    write_json_atomic(report_path, combined)
    return combined


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh the live daily universe in sequential group-aligned child processes."
    )
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--universe-path", type=Path, required=True)
    parser.add_argument("--expected-count", type=int, required=True)
    parser.add_argument("--partition-limit", type=int, default=1000)
    parser.add_argument("--cache-root", type=Path, default=ROOT / "cache" / "daily")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--max-failures", type=int, default=0)
    parser.add_argument("--max-insufficient-history", type=int, default=10)
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    if not 1 <= args.partition_limit <= 1000:
        parser.error("--partition-limit must be between 1 and 1000")
    if args.expected_count < 1 or args.expected_count > 2000:
        parser.error("--expected-count must be between 1 and 2000")
    return args


def main() -> int:
    args = parse_args()
    result = run_partitioned_daily_refresh(
        universe_path=args.universe_path.resolve(),
        env_file=args.env_file.resolve(),
        cache_root=args.cache_root.resolve(),
        report_path=args.report.resolve(),
        expected_count=args.expected_count,
        partition_limit=args.partition_limit,
        end_date=args.end_date,
        max_failures=args.max_failures,
        max_insufficient_history=args.max_insufficient_history,
        progress_every=args.progress_every,
    )
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
