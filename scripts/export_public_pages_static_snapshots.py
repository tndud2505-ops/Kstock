"""Export a Linux-compatible, atomic Cloudflare Pages data bundle.

The public API is used only as a loopback build-time source.  The resulting
JSON is validated one stock at a time before replacing ``public-web/public/data``.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import errno
import json
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.verify_public_data_quality import QualityError, validate_public_data  # noqa: E402


def _json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(path)


def _unwrap(payload: Any, endpoint: str) -> Any:
    if isinstance(payload, dict) and payload.get("ok") is False:
        raise RuntimeError(f"public API returned failure for {endpoint}: {payload.get('message') or payload.get('error')}")
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def _fetch_json(base: str, path: str, timeout: int) -> Any:
    url = base.rstrip("/") + path
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "kiwom-static-export/1"})
    try:
        with urlopen(request, timeout=timeout) as response:
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(f"HTTP {response.status} for {path}")
            return _unwrap(json.loads(response.read().decode("utf-8")), path)
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} for {path}") from exc
    except URLError as exc:
        raise RuntimeError(f"request failed for {path}: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"invalid JSON for {path}") from exc


def _merge_research_metrics(project_root: Path, summary: Any) -> dict[str, Any]:
    if not isinstance(summary, dict):
        return {"applied": False, "reason": "summary_not_object", "enriched_candidates": 0}
    research_path = project_root / "cache" / "longterm_research.json"
    if not research_path.is_file():
        return {"applied": False, "reason": "research_cache_missing", "enriched_candidates": 0}
    try:
        research = json.loads(research_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"invalid longterm research cache: {research_path}") from exc
    if str(research.get("freshness_status") or "").lower() != "fresh":
        raise RuntimeError("longterm research cache must be fresh before public export")
    if str(summary.get("snapshot_scanned_at") or "") != str(research.get("snapshot_scanned_at") or ""):
        raise RuntimeError("longterm research and public summary timestamps differ")
    source_by_code = {
        str(item.get("code")): item
        for item in research.get("candidates") or []
        if isinstance(item, dict) and str(item.get("code") or "").strip()
    }
    changed = 0
    for candidate in summary.get("candidates") or []:
        if not isinstance(candidate, dict):
            continue
        source = source_by_code.get(str(candidate.get("code") or ""))
        if not source:
            continue
        before = tuple(candidate.get(field) for field in ("return_3m_pct", "return_6m_pct", "return_12m_pct", "recommendation_group", "data_quality"))
        for field in ("return_3m_pct", "return_6m_pct", "return_12m_pct", "recommendation_group", "data_quality", "risk_flags", "score_entry_blockers"):
            if field in source and source[field] is not None:
                candidate[field] = source[field]
        after = tuple(candidate.get(field) for field in ("return_3m_pct", "return_6m_pct", "return_12m_pct", "recommendation_group", "data_quality"))
        changed += int(before != after)
    return {"applied": True, "reason": "research_cache_merge", "enriched_candidates": changed, "source": str(research_path)}


def export_bundle(
    *,
    project_root: Path,
    api_base: str,
    deployment_mode: str,
    stock_detail_limit: int,
    chart_period: int,
    min_scan_rows: int,
    expected_stock_count: int,
    timeout: int,
    max_workers: int,
    progress_every: int,
    allow_in_place_fallback: bool,
) -> dict[str, Any]:
    data_root = project_root / "public-web" / "public" / "data"
    staging = data_root.parent / f".data-staging-{uuid.uuid4().hex}"
    backup = data_root.parent / f".data-backup-{uuid.uuid4().hex}"
    staging.mkdir(parents=True, exist_ok=False)
    swapped = False
    try:
        health = _fetch_json(api_base, "/health", timeout)
        if isinstance(health, dict) and health.get("ok") is False:
            raise RuntimeError("public API health returned ok=false")

        scan = _fetch_json(api_base, "/api/scan/snapshot", timeout)
        if not isinstance(scan, dict) or not isinstance(scan.get("rows"), list):
            raise RuntimeError("scan snapshot has no rows list")
        rows = scan["rows"]
        if len(rows) > expected_stock_count or len(rows) < min_scan_rows:
            raise RuntimeError(
                f"scan row count mismatch: actual={len(rows)} expected_max={expected_stock_count} min={min_scan_rows}"
            )
        _json_write(staging / "scan-snapshot.json", scan)

        endpoint_files = {
            "/api/anomaly/summary": "anomaly-summary.json",
            "/api/simulation/shortterm/summary": "shortterm-simulation-summary.json",
            "/api/longterm/summary": "longterm-summary.json",
            "/api/longterm/taxonomy": "longterm-taxonomy.json",
            "/api/longterm/theme-map": "longterm-theme-map.json",
            "/api/longterm/evidence": "longterm-evidence.json",
        }
        exported: list[dict[str, Any]] = []
        longterm_metrics: dict[str, Any] = {"applied": False, "reason": "not_longterm_summary"}
        for endpoint, filename in endpoint_files.items():
            payload = _fetch_json(api_base, endpoint, timeout)
            if endpoint == "/api/longterm/summary":
                longterm_metrics = _merge_research_metrics(project_root, payload)
            _json_write(staging / filename, payload)
            exported.append({"path": endpoint, "output": f"data/{filename}", "bytes": (staging / filename).stat().st_size})

        simulation_summary = json.loads((staging / "shortterm-simulation-summary.json").read_text(encoding="utf-8"))
        simulation_summary_meta = simulation_summary.get("meta") if isinstance(simulation_summary, dict) else None
        simulation_base = _fetch_json(api_base, "/api/simulation/shortterm/replay-base", timeout)
        if not isinstance(simulation_base, dict):
            raise RuntimeError("public simulation replay base must be an object")
        simulation_base_meta = simulation_base.get("meta") if isinstance(simulation_base.get("meta"), dict) else None
        if not isinstance(simulation_summary_meta, dict) or not isinstance(simulation_base_meta, dict):
            raise RuntimeError("public simulation summary/base metadata is missing")
        for field in ("snapshot_scanned_at", "simulation_filter_version", "included_bullish_count"):
            if simulation_summary_meta.get(field) != simulation_base_meta.get(field):
                raise RuntimeError(f"public simulation summary/base mismatch: {field}")
        snapshot_token = re.sub(r"[^0-9A-Za-z_-]+", "-", str(simulation_base_meta.get("snapshot_scanned_at") or "")).strip("-")
        if not snapshot_token:
            raise RuntimeError("public simulation replay base snapshot timestamp is missing")
        simulation_replay_relative_path = Path("simulation") / f"shortterm-replay-{snapshot_token}.json"
        simulation_replay_path = staging / simulation_replay_relative_path
        _json_write(simulation_replay_path, simulation_base)
        replay_rows = sum(
            len(item.get("rows") or [])
            for item in simulation_base.get("replays") or []
            if isinstance(item, dict)
        )
        simulation_replay = {
            "path": f"data/{simulation_replay_relative_path.as_posix()}",
            "bytes": simulation_replay_path.stat().st_size,
            "schema_version": simulation_base.get("schema_version"),
            "snapshot_scanned_at": simulation_base_meta.get("snapshot_scanned_at"),
            "simulation_filter_version": simulation_base_meta.get("simulation_filter_version"),
            "included_bullish_count": simulation_base_meta.get("included_bullish_count"),
            "symbol_count": len(simulation_base.get("symbol_meta") or []),
            "replay_count": len(simulation_base.get("replays") or []),
            "replay_row_count": replay_rows,
        }
        exported.append({"path": "/api/simulation/shortterm/replay-base", "output": simulation_replay["path"], "bytes": simulation_replay["bytes"]})

        def export_stock(index: int, row: Any) -> tuple[int, dict[str, Any]]:
            code = str(row.get("code") or "").strip() if isinstance(row, dict) else ""
            if not code.isdigit() or len(code) != 6:
                raise RuntimeError(f"invalid scanner code at row {index}: {code!r}")
            detail = _fetch_json(api_base, f"/api/stocks/{code}", timeout)
            chart = _fetch_json(api_base, f"/api/stocks/{code}/chart?period={chart_period}", timeout)
            _json_write(staging / "stocks" / f"{code}.json", detail)
            _json_write(staging / "stocks" / f"{code}-chart.json", chart)
            return index, {"code": code, "detail": f"data/stocks/{code}.json", "chart": f"data/stocks/{code}-chart.json"}

        stock_exports: list[dict[str, Any] | None] = [None] * len(rows)
        worker_count = max(1, min(int(max_workers), len(rows)))
        progress_interval = max(1, int(progress_every))
        completed_count = 0
        failed_count = 0
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="static-export") as executor:
            futures = [executor.submit(export_stock, index, row) for index, row in enumerate(rows, start=1)]
            for future in as_completed(futures):
                try:
                    index, export = future.result()
                except Exception:
                    failed_count += 1
                    raise
                stock_exports[index - 1] = export
                completed_count += 1
                if completed_count % progress_interval == 0 or completed_count == len(rows):
                    print(
                        json.dumps(
                            {
                                "progress": True,
                                "stage": "stock_static_export",
                                "processed": completed_count,
                                "total": len(rows),
                                "completed": completed_count,
                                "failed": failed_count,
                                "last_code": export["code"],
                            },
                            ensure_ascii=False,
                        ),
                        flush=True,
                    )
        if any(export is None for export in stock_exports):
            raise RuntimeError("static stock export completed with missing results")
        stock_exports = [export for export in stock_exports if export is not None]

        generated_at = datetime.now(timezone.utc).isoformat()
        scan_meta = scan.get("snapshot") if isinstance(scan.get("snapshot"), dict) else {}
        longterm = json.loads((staging / "longterm-summary.json").read_text(encoding="utf-8"))
        data_as_of = {
            "scanner": scan_meta.get("scanned_at"),
            "longterm": longterm.get("snapshot_scanned_at"),
            "anomaly": json.loads((staging / "anomaly-summary.json").read_text(encoding="utf-8"))["snapshot"].get("collected_at"),
        }
        manifest = {
            "schema_version": 2,
            "generated_at": generated_at,
            "data_as_of": data_as_of,
            "total_stock_count": len(stock_exports),
            "successful_detail_count": len(stock_exports),
            "chart_count": len(stock_exports),
            "warning_count": 0,
            "api_base": "local-public-api",
            "mode": "public-api-export",
            "deployment_mode": deployment_mode,
            "scan_rows": len(rows),
            "scan_excluded_missing_data_count": int(scan.get("excluded_missing_data_count") or 0),
            "scan_excluded_missing_data_codes": scan.get("excluded_missing_data_codes") or [],
            "min_scan_rows": min_scan_rows,
            "stock_detail_limit": stock_detail_limit,
            "chart_period": chart_period,
            "scan_snapshot_scanned_at": data_as_of["scanner"],
            "longterm_snapshot_scanned_at": data_as_of["longterm"],
            "scan_snapshot_is_stale": False,
            "exports": exported,
            "simulation_replay": simulation_replay,
            "longterm_summary_metrics": longterm_metrics,
            "stock_exports": stock_exports,
            "warnings": [],
            "preserved_files": [],
            "deployment_contract": {
                "version": 1,
                "expected_stock_count": expected_stock_count,
                "expected_stock_count_mode": "maximum",
                "min_scan_rows": min_scan_rows,
                "stock_detail_limit": stock_detail_limit,
                "allow_partial_stock_details": False,
                "scanner_max_age_hours": 72,
                "longterm_max_age_days": 7,
                "anomaly_max_age_hours": 96,
                "anomaly_max_as_of_age_days": 10,
                "total_stock_count": len(stock_exports),
                "successful_detail_count": len(stock_exports),
                "chart_count": len(stock_exports),
                "generated_at": generated_at,
                "data_as_of": data_as_of,
                "warning_count": 0,
            },
        }
        _json_write(staging / "manifest.json", manifest)
        expected_longterm_count = len(longterm.get("candidates") or [])
        if expected_longterm_count <= 0:
            raise RuntimeError("public long-term summary contains no candidates")
        quality = validate_public_data(
            staging,
            expected_count=expected_stock_count,
            min_scan_rows=min_scan_rows,
            strict_freshness=True,
            expected_longterm_count=expected_longterm_count,
            min_longterm_return_coverage=min(1990, expected_longterm_count),
        )

        swap_mode = "atomic_directory_rename"
        try:
            if data_root.exists():
                data_root.rename(backup)
            staging.rename(data_root)
            swapped = True
        except OSError as exc:
            if not allow_in_place_fallback or not data_root.exists() or exc.errno not in {
                errno.EACCES,
                errno.EBUSY,
                errno.EXDEV,
                errno.EPERM,
            }:
                raise
            # Windows desktop processes can keep a directory handle open while
            # still allowing individual file writes.  Keep this explicit and
            # opt-in; Linux/Docker and production continue to use the atomic
            # directory rename above.
            source_files = {path.relative_to(staging) for path in staging.rglob("*") if path.is_file()}
            for source in sorted(source_files):
                destination = data_root / source
                destination.parent.mkdir(parents=True, exist_ok=True)
                # Docker Desktop bind mounts can reject copy/metadata syscalls
                # with EINVAL even when a direct file write works. The
                # generated JSON only needs its contents promoted.
                temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
                try:
                    temporary.write_bytes((staging / source).read_bytes())
                    temporary.replace(destination)
                except OSError as exc:
                    raise OSError(
                        exc.errno,
                        f"in-place promotion copy failed: source={source} destination={destination}: {exc}",
                    ) from exc
                finally:
                    temporary.unlink(missing_ok=True)
            for destination in sorted(
                (path for path in data_root.rglob("*") if path.is_file()),
                key=lambda path: len(path.parts),
                reverse=True,
            ):
                if destination.relative_to(data_root) not in source_files:
                    try:
                        destination.unlink()
                    except OSError as exc:
                        raise OSError(
                            exc.errno,
                            f"in-place promotion delete failed: destination={destination}: {exc}",
                        ) from exc
            swap_mode = "in_place_windows_fallback"
            swapped = True
        if backup.exists():
            try:
                shutil.rmtree(backup)
            except OSError:
                # Keep the backup for manual recovery if cleanup is blocked.
                pass
        return {"ok": True, "quality": quality, "manifest": manifest, "swap_mode": swap_mode}
    except Exception:
        if swapped and backup.exists() and data_root.exists():
            failed_new = data_root.parent / f".data-failed-{uuid.uuid4().hex}"
            data_root.rename(failed_new)
            backup.rename(data_root)
            shutil.rmtree(failed_new, ignore_errors=True)
        elif not data_root.exists() and backup.exists():
            backup.rename(data_root)
        raise
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if backup.exists() and data_root.exists():
            shutil.rmtree(backup, ignore_errors=True)


def _is_transient_snapshot_consistency_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return any(
        marker in message
        for marker in (
            "stock detail mismatch",
            "stock detail score mismatch",
            "stock detail timestamp diverges",
            "public simulation summary/base mismatch",
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--api-base", default="http://127.0.0.1:8100")
    parser.add_argument("--deployment-mode", choices=("preview", "production"), default="production")
    parser.add_argument("--stock-detail-limit", type=int, default=2000)
    parser.add_argument("--chart-period", type=int, default=120)
    parser.add_argument("--min-scan-rows", type=int, default=900)
    parser.add_argument("--expected-stock-count", type=int, default=948)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--max-workers", type=int, default=8)
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument(
        "--snapshot-retries",
        type=int,
        default=1,
        help="Retry the static-only export when the live scan snapshot changes during the export.",
    )
    parser.add_argument(
        "--allow-in-place-fallback",
        action="store_true",
        help="Allow a Windows-only file-by-file promotion when directory rename is locked.",
    )
    args = parser.parse_args()
    snapshot_retries = max(0, int(args.snapshot_retries))
    retry_count = 0
    while True:
        try:
            result = export_bundle(
                project_root=args.project_root.resolve(),
                api_base=args.api_base,
                deployment_mode=args.deployment_mode,
                stock_detail_limit=args.stock_detail_limit,
                chart_period=args.chart_period,
                min_scan_rows=args.min_scan_rows,
                expected_stock_count=args.expected_stock_count,
                timeout=args.timeout,
                max_workers=args.max_workers,
                progress_every=args.progress_every,
                allow_in_place_fallback=args.allow_in_place_fallback,
            )
            break
        except (QualityError, RuntimeError, OSError) as exc:
            if retry_count < snapshot_retries and _is_transient_snapshot_consistency_error(exc):
                retry_count += 1
                print(
                    json.dumps(
                        {
                            "progress": True,
                            "stage": "public_static_export",
                            "reason": "scan_snapshot_changed_during_export",
                            "retry": retry_count,
                            "max_retries": snapshot_retries,
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                continue
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
