from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import run_real_scan
from domains.universe.tradable_core import (
    resolve_tradable_core_reference_path,
    tradable_core_reference_count,
)
from domains.universe.symbol_exclusion_policy import filter_public_codes, public_data_exclusion_codes
from scripts.market_data_lifecycle import prune_scan_backup_residue


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh the public scanner through read-only Kiwoom REST market data.")
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--expected-count", type=int, default=tradable_core_reference_count())
    parser.add_argument("--min-success-ratio", type=float, default=1.0)
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument(
        "--max-missing-data-exclusions",
        type=int,
        default=0,
        help="Maximum runtime membership shrink; production keeps this at zero.",
    )
    parser.add_argument(
        "--source-snapshot",
        type=Path,
        default=resolve_tradable_core_reference_path(),
    )
    parser.add_argument("--output-snapshot", type=Path, default=ROOT / "cache" / "latest_scan.json")
    parser.add_argument(
        "--daily-refresh-report",
        type=Path,
        default=ROOT / "tmp" / "public_longterm_daily_rest_refresh.last.json",
    )
    parser.add_argument("--backup-retention-days", type=int, default=7)
    parser.add_argument("--backup-max-files", type=int, default=20)
    args = parser.parse_args()
    if args.expected_count <= 0:
        parser.error("--expected-count must be positive")
    if not 0 < args.min_success_ratio <= 1:
        parser.error("--min-success-ratio must be in (0, 1]")
    if args.progress_every <= 0:
        parser.error("--progress-every must be positive")
    if args.max_missing_data_exclusions < 0:
        parser.error("--max-missing-data-exclusions must be zero or positive")
    if args.backup_retention_days < 0 or args.backup_max_files < 0:
        parser.error("backup retention limits must be zero or positive")
    return args


def load_public_codes(path: Path, expected_count: int) -> list[str]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    rows = payload.get("rows") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise RuntimeError("Public scan projection must contain a rows list")
    codes = [str(row.get("code") or "").strip() for row in rows if isinstance(row, dict)]
    if (
        len(codes) != expected_count
        or len(set(codes)) != expected_count
        or any(len(code) != 6 or not code.isdigit() for code in codes)
    ):
        raise RuntimeError(f"Expected {expected_count} unique six-digit public stock codes, got {len(codes)}")
    return codes


def load_runtime_unavailable_codes(path: Path) -> set[str]:
    source = Path(path)
    if not source.is_file():
        return set()
    payload = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or not payload.get("ok"):
        return set()
    rows = payload.get("insufficient_history") or []
    return {
        str(row.get("code") or "").strip()
        for row in rows
        if isinstance(row, dict)
        and not bool(row.get("public_chart_fallback"))
        and not bool(row.get("cache_available"))
        and len(str(row.get("code") or "").strip()) == 6
    }


def validate_snapshot(
    path: Path,
    expected_codes: list[str],
    *,
    cache_root: Path,
    runtime_unavailable_codes: set[str] | None = None,
    max_missing_data_exclusions: int = 0,
) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise RuntimeError("REST scan snapshot must be an object")
    items = payload.get("items")
    if not isinstance(items, list):
        raise RuntimeError("REST scan snapshot must contain an items list")
    item_codes = [str(item.get("code") or "").strip() for item in items if isinstance(item, dict)]
    unavailable = set(runtime_unavailable_codes or ())
    missing_caches = sorted(
        code
        for code in expected_codes
        if code in unavailable or not (Path(cache_root) / f"{code}.pkl").is_file()
    )
    allowed_codes = set(expected_codes) - set(missing_caches)
    if (
        len(item_codes) != len(set(item_codes))
        or not (set(item_codes) == set(expected_codes) or set(item_codes) == allowed_codes)
    ):
        raise RuntimeError(
            "REST scan snapshot code mismatch. "
            f"expected={len(expected_codes)} actual={len(item_codes)} unique={len(set(item_codes))}"
        )
    if len(missing_caches) > max_missing_data_exclusions:
        raise RuntimeError(
            "REST scan would shrink the active common universe. "
            f"missing={len(missing_caches)} allowed={max_missing_data_exclusions}"
        )
    if not str(payload.get("scanned_at") or "").strip():
        raise RuntimeError("REST scan snapshot is missing scanned_at")
    if missing_caches:
        # A symbol with no usable daily history is not a valid public
        # candidate. Remove it from the published scanner universe instead
        # of aborting the whole run. Transport/auth/provider failures still
        # fail in run_real_scan before this validation step.
        missing_set = set(missing_caches)
        retained_items = [
            item
            for item in items
            if isinstance(item, dict) and str(item.get("code") or "").strip() not in missing_set
        ]
        payload["items"] = retained_items
        snapshot = payload.get("snapshot")
        if not isinstance(snapshot, dict):
            snapshot = {}
            payload["snapshot"] = snapshot
        snapshot["total_scanned"] = len(retained_items)
        payload["excluded_missing_data_codes"] = sorted(missing_caches)
        payload["excluded_missing_data_count"] = len(missing_caches)
    else:
        payload["excluded_missing_data_codes"] = []
        payload["excluded_missing_data_count"] = 0
    return payload


def apply_actionability_quality_gate(payload: dict[str, Any], *, cache_root: Path) -> list[str]:
    """Downgrade bullish rows whose current cache cannot support a trade.

    A score is still useful for research, but a zero-volume/zero-ATR row must
    not be exposed as an actionable public candidate.  Keep the row in the
    active common universe and record a deterministic data-quality reason.
    """
    downgraded: list[str] = []
    for item in payload.get("items") or []:
        if not isinstance(item, dict) or "BULLISH" not in str(item.get("signal_state") or "").upper():
            continue
        code = str(item.get("code") or "").strip()
        try:
            frame = pd.read_pickle(cache_root / f"{code}.pkl")
            volumes = pd.to_numeric(frame.get("volume"), errors="coerce").fillna(0.0)
            traded = frame.loc[volumes > 0]
            latest_volume = float(traded.iloc[-1].get("volume") or 0.0) if len(traded) else 0.0
            zero_volume_days_5 = int((volumes.tail(5) <= 0).sum())
        except Exception:
            latest_volume = 0.0
            zero_volume_days_5 = 5
        try:
            atr = float(item.get("atr") or 0.0)
        except (TypeError, ValueError):
            atr = 0.0
        try:
            volume_ratio = float(item.get("vol_ratio"))
        except (TypeError, ValueError):
            volume_ratio = 0.0
        if latest_volume > 0 and zero_volume_days_5 < 5 and atr > 0 and volume_ratio > 0:
            continue
        item["signal_state"] = "NEUTRAL"
        reason = str(item.get("reason") or "").strip()
        blocker = "data_quality_blocker:no_recent_trade"
        item["reason"] = f"{reason}; {blocker}" if reason else blocker
        item["trade_plan"] = None
        downgraded.append(code)
    return downgraded


def main() -> int:
    args = parse_args()
    env_file = args.env_file.resolve()
    if not env_file.is_file():
        raise FileNotFoundError(f"Kiwoom REST env file was not found: {env_file}")
    source_codes = load_public_codes(args.source_snapshot.resolve(), args.expected_count)
    codes = filter_public_codes(source_codes)
    excluded_codes = sorted(set(source_codes).intersection(public_data_exclusion_codes()))
    if not codes:
        raise RuntimeError("Public scan universe is empty after applying symbol exclusions")
    output_path = args.output_snapshot.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Keep the temporary snapshot beside the destination so os.replace remains
    # atomic when /app/tmp and /app/cache are separate Docker mounts.
    temporary_snapshot = output_path.parent / f".{output_path.name}.{uuid.uuid4().hex}.tmp"
    # ``save_snapshot_json`` keeps a sibling backup for its own recovery. This
    # wrapper promotes the validated temporary file atomically, so the
    # temporary backup must not accumulate across scheduled append runs.
    temporary_backup = temporary_snapshot.with_name(f"{temporary_snapshot.stem}.bak{temporary_snapshot.suffix}")
    original_argv = list(sys.argv)
    previous_auto_refresh = os.environ.get("KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB")
    runtime_unavailable_codes = load_runtime_unavailable_codes(args.daily_refresh_report.resolve())
    try:
        os.environ["KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"] = "0"
        sys.argv = [
            "run_real_scan.py",
            "--provider",
            "rest",
            "--env-file",
            str(env_file),
            "--codes",
            *codes,
            "--output-path",
            str(temporary_snapshot),
            "--min-success-ratio",
            str(args.min_success_ratio),
            "--progress-every",
            str(args.progress_every),
            "--allow-insufficient-history",
            "--include-foreign-metrics",
            "--keep-stale-cache",
        ]
        exit_code = int(run_real_scan.main())
        if exit_code != 0:
            return exit_code
        payload = validate_snapshot(
            temporary_snapshot,
            codes,
            cache_root=ROOT / "cache" / "daily",
            runtime_unavailable_codes=runtime_unavailable_codes,
            max_missing_data_exclusions=args.max_missing_data_exclusions,
        )
        downgraded = apply_actionability_quality_gate(payload, cache_root=ROOT / "cache" / "daily")
        temporary_snapshot.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        payload = validate_snapshot(
            temporary_snapshot,
            codes,
            cache_root=ROOT / "cache" / "daily",
            runtime_unavailable_codes=runtime_unavailable_codes,
            max_missing_data_exclusions=args.max_missing_data_exclusions,
        )
        os.replace(temporary_snapshot, output_path)
        residue_prune = prune_scan_backup_residue(
            output_path.parent,
            retention_days=args.backup_retention_days,
            max_files=args.backup_max_files,
        )
        print(
            json.dumps(
                {
                    "ok": True,
                    "source": "kiwoom_rest_scan_read_only",
                    "scanned_at": payload.get("scanned_at"),
                    "stock_count": len(payload.get("items") or []),
                    "source_stock_count": len(source_codes),
                    "excluded_count": len(excluded_codes),
                    "excluded_missing_data_count": int(payload.get("excluded_missing_data_count") or 0),
                    "excluded_missing_data_codes": payload.get("excluded_missing_data_codes") or [],
                    "excluded_codes": excluded_codes,
                    "required_success_ratio": args.min_success_ratio,
                    "actionability_downgraded_count": len(downgraded),
                    "actionability_downgraded_codes": downgraded,
                    "backup_residue_deleted_count": residue_prune.deleted_count,
                    "backup_residue_retained_count": residue_prune.retained_count,
                    "output": str(output_path),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 0
    finally:
        sys.argv = original_argv
        if previous_auto_refresh is None:
            os.environ.pop("KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB", None)
        else:
            os.environ["KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"] = previous_auto_refresh
        temporary_snapshot.unlink(missing_ok=True)
        temporary_backup.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
