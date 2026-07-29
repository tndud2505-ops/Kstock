"""Run deterministic checks for the Docker daily-cache append policy.

The harness makes no REST, broker, Docker, or filesystem changes outside a
temporary directory.  It verifies the behavior that prevents a normal Docker
restart from becoming an unnecessary shared-core remote refresh.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.market_data_lifecycle import assess_daily_cache, prune_quarantine, quarantine_daily_cache


KST = ZoneInfo("Asia/Seoul")


def _fixture_frame(end_date: str) -> pd.DataFrame:
    dates = pd.bdate_range(end=pd.Timestamp(end_date), periods=20)
    return pd.DataFrame(
        {
            "date": dates.strftime("%Y%m%d"),
            "open": [100.0] * len(dates),
            "high": [102.0] * len(dates),
            "low": [99.0] * len(dates),
            "close": [101.0] * len(dates),
            "volume": [1_000.0] * len(dates),
        }
    )


def _compose_persistence(project_root: Path) -> dict[str, bool]:
    compose_path = project_root / "compose.yaml"
    text = compose_path.read_text(encoding="utf-8") if compose_path.is_file() else ""
    return {
        "compose_exists": compose_path.is_file(),
        "cache_mount": "./cache:/app/cache" in text,
        "tmp_mount": "./tmp:/app/tmp" in text,
        "public_data_mount": "./public-web/public/data:/app/public-web/public/data" in text,
    }


def _runtime_residue(project_root: Path) -> dict[str, object]:
    backups = sorted((project_root / "cache").glob(".latest_scan.json.*.bak.tmp"))
    return {
        "scan_backup_residue_count": len(backups),
        "scan_backup_residue_sample": [str(path) for path in backups[:5]],
        "meaning": "retention_managed_not_a_publication_input" if backups else "none",
    }


def build_harness_report(project_root: Path) -> dict[str, object]:
    """Return the append, repair, quarantine, and mount-contract results."""

    cases: dict[str, bool] = {}
    details: dict[str, str] = {}
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        healthy_path = root / "005930.pkl"
        _fixture_frame("20260717").to_pickle(healthy_path)
        healthy = assess_daily_cache(healthy_path, target_as_of="20260717", min_rows=20)
        cases["premarket_reuse"] = healthy.state == "reused"
        details["premarket_reuse"] = healthy.state

        stale_path = root / "000660.pkl"
        _fixture_frame("20260716").to_pickle(stale_path)
        stale = assess_daily_cache(stale_path, target_as_of="20260717", min_rows=20)
        cases["targeted_append"] = stale.state == "append_required" and stale.reason == "as_of_mismatch"
        details["targeted_append"] = f"{stale.state}:{stale.reason}"

        corrupt_path = root / "035420.pkl"
        corrupt = _fixture_frame("20260717")
        corrupt.loc[1, "date"] = corrupt.loc[0, "date"]
        corrupt.to_pickle(corrupt_path)
        corrupt_assessment = assess_daily_cache(corrupt_path, target_as_of="20260717", min_rows=20)
        quarantined_path = quarantine_daily_cache(
            corrupt_path,
            quarantine_root=root / "quarantine",
            now=datetime(2026, 7, 20, tzinfo=KST),
            reason=corrupt_assessment.reason,
        )
        cases["corrupt_quarantine"] = (
            corrupt_assessment.quarantine_required
            and not corrupt_path.exists()
            and quarantined_path.is_file()
        )
        details["corrupt_quarantine"] = corrupt_assessment.reason

        expired = root / "quarantine" / "expired.pkl"
        expired.write_bytes(b"old")
        import os

        old_timestamp = datetime(2026, 5, 1, tzinfo=KST).timestamp()
        os.utime(expired, (old_timestamp, old_timestamp))
        retention = prune_quarantine(
            root / "quarantine",
            now=datetime(2026, 7, 20, tzinfo=KST),
            retention_days=30,
            max_files=500,
            max_bytes=512 * 1024 * 1024,
        )
        cases["quarantine_retention"] = retention.deleted_count == 1 and not expired.exists()
        details["quarantine_retention"] = f"deleted={retention.deleted_count} retained={retention.retained_count}"

    persistence = _compose_persistence(project_root)
    cases["persistent_runtime_mounts"] = all(
        persistence[name] for name in ("compose_exists", "cache_mount", "tmp_mount", "public_data_mount")
    )
    details["persistent_runtime_mounts"] = "ok" if cases["persistent_runtime_mounts"] else "missing_required_bind_mount"
    return {
        "ok": all(cases.values()),
        "harness": "market_data_lifecycle",
        "cases": cases,
        "details": details,
        "compose_persistence": persistence,
        "runtime_residue": _runtime_residue(project_root),
        "scope": "fixture_only_no_rest_no_docker",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    args = parser.parse_args()
    report = build_harness_report(args.project_root.resolve())
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
