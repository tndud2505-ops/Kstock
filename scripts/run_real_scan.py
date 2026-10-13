from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.recommendation_service_application import RecommendationService
from domains.anomaly.scoring_policy import (
    load_anomaly_risk_by_code,
    normalize_anomaly_risk_weights,
)
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.market_data.provider_factory import create_market_data_client
from domains.rs.rs_service_application import RSService
from domains.scan.market_data_collector_infra import MarketDataCollector
from domains.scan.scan_service_application import ScanService
from storage.snapshot_store import DEFAULT_SNAPSHOT_PATH


_KST = timezone(timedelta(hours=9))
_PUBLIC_WEB_REFRESH_COOLDOWN_SEC = 300.0


def _now_kst() -> datetime:
    return datetime.now(_KST)


def _purge_stale_daily_cache(cache_dir: Path = ROOT / "cache" / "daily", *, now: datetime | None = None) -> int:
    now = now or datetime.now(_KST)
    today = now.astimezone(_KST).date()
    deleted = 0
    if not cache_dir.exists():
        return 0
    for cache_path in cache_dir.glob("*.pkl"):
        try:
            cached_date = datetime.fromtimestamp(cache_path.stat().st_mtime, tz=_KST).date()
            if cached_date < today:
                cache_path.unlink(missing_ok=True)
                deleted += 1
        except Exception:
            continue
    return deleted


def _resolve_snapshot_path(
    *,
    default_path: Path = DEFAULT_SNAPSHOT_PATH,
    universe_size: int,
    full_universe_size: int,
    publish_partial: bool,
    explicit_output_path: str | Path | None,
) -> tuple[Path, str]:
    partial = 0 < universe_size < full_universe_size
    if explicit_output_path:
        if partial and Path(explicit_output_path).resolve() == Path(default_path).resolve():
            raise ValueError("Partial scans cannot replace the canonical full snapshot.")
        return Path(explicit_output_path), "explicit output path"
    if not partial:
        return Path(default_path), "full scan publish"
    return Path(default_path).with_name("latest_scan_partial.json"), "partial runtime overlay"


def _scan_interval_ms(*, universe_size: int, full_universe_size: int, provider: str = "openapi_inprocess") -> int:
    is_full_scan = bool(full_universe_size > 0 and universe_size >= full_universe_size)
    if provider == "rest":
        try:
            return max(50, int(str(os.environ.get("KIWOOM_REST_SCAN_INTERVAL_MS", "50")).strip() or "50"))
        except (TypeError, ValueError):
            return 50
    default_value = "1200" if is_full_scan else "350"
    env_name = "KIWOM_FULL_SCAN_INTERVAL_MS" if is_full_scan else "KIWOM_APPEND_SCAN_INTERVAL_MS"
    try:
        return max(50, int(str(os.environ.get(env_name, default_value)).strip() or default_value))
    except (TypeError, ValueError):
        return int(default_value)


def _is_insufficient_history_error(value: object) -> bool:
    return "ka10081 returned insufficient daily rows" in str(value or "").lower()


def _parse_iso_datetime(value) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_KST)
    return parsed.astimezone(_KST)


def _public_web_refresh_status_path(project_root: Path) -> Path:
    return Path(project_root) / "tmp" / "public_web_refresh.last.json"


def _public_web_refresh_cooldown_state(project_root: Path, *, now: datetime | None = None) -> dict[str, object]:
    status_path = _public_web_refresh_status_path(project_root)
    try:
        cooldown_sec = max(
            0.0,
            float(str(os.environ.get("KIWOM_PUBLIC_WEB_REFRESH_COOLDOWN_SEC", str(_PUBLIC_WEB_REFRESH_COOLDOWN_SEC))).strip()),
        )
    except (TypeError, ValueError):
        cooldown_sec = float(_PUBLIC_WEB_REFRESH_COOLDOWN_SEC)
    result: dict[str, object] = {
        "status_path": str(status_path),
        "cooldown_sec": cooldown_sec,
        "active": False,
        "remaining_sec": 0.0,
    }
    if cooldown_sec <= 0 or not status_path.is_file():
        return result
    try:
        payload = json.loads(status_path.read_text(encoding="utf-8"))
    except Exception:
        return result
    finished_at = _parse_iso_datetime(payload.get("finished_at"))
    started_at = _parse_iso_datetime(payload.get("started_at"))
    anchor = finished_at or started_at
    if anchor is None:
        return result
    current = now or _now_kst()
    elapsed_sec = max(0.0, (current - anchor).total_seconds())
    remaining_sec = max(0.0, cooldown_sec - elapsed_sec)
    result["active"] = remaining_sec > 0.0
    result["remaining_sec"] = round(remaining_sec, 3)
    return result


def _save_snapshot_with_publish_mode(
    recommendation_service: RecommendationService,
    snapshot,
    *,
    path: Path,
    universe_size: int,
    full_universe_size: int,
) -> tuple[Path, str]:
    publish_mode = "replace" if full_universe_size <= 0 or universe_size >= full_universe_size else "append"
    if publish_mode == "append" and Path(path).resolve() == DEFAULT_SNAPSHOT_PATH.resolve():
        raise ValueError("Partial scans cannot replace the canonical full snapshot.")
    # A partial file contains only this refresh; the runtime overlays current full data.
    saved_path = recommendation_service.save_snapshot_json(snapshot, path)
    return saved_path, publish_mode


def _trigger_public_web_refresh(*, project_root: Path, snapshot_path: Path, force: bool = False) -> dict[str, object]:
    normalized_snapshot = Path(snapshot_path)
    if normalized_snapshot.name != DEFAULT_SNAPSHOT_PATH.name:
        return {"status": "skipped", "reason": "non_default_snapshot"}
    if "unittest" in sys.modules and os.environ.get("KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB") is None:
        return {"status": "skipped", "reason": "unittest_default"}
    if str(os.environ.get("KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB", "1")).strip().lower() in {"0", "false", "off", "no"}:
        return {"status": "disabled", "reason": "env_disabled"}
    script_path = project_root / "scripts" / "refresh_public_web_static_data.ps1"
    canonical_exporter_path = project_root / "scripts" / "export_public_pages_static_snapshots.py"
    if not script_path.is_file():
        return {"status": "skipped", "reason": "refresh_script_missing", "script_path": str(script_path)}
    if not canonical_exporter_path.is_file():
        return {
            "status": "skipped",
            "reason": "canonical_exporter_missing",
            "script_path": str(script_path),
            "writer_path": str(canonical_exporter_path),
        }
    if not force:
        cooldown_state = _public_web_refresh_cooldown_state(project_root)
        if bool(cooldown_state.get("active")):
            return {
                "status": "deferred",
                "reason": "cooldown_active",
                "status_path": str(cooldown_state.get("status_path") or ""),
                "cooldown_sec": cooldown_state.get("cooldown_sec"),
                "retry_after_sec": cooldown_state.get("remaining_sec"),
            }
    api_base = str(os.environ.get("KIWOM_PUBLIC_SCAN_REFRESH_API_BASE", "http://127.0.0.1:8100")).strip() or "http://127.0.0.1:8100"
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-ProjectRoot",
        str(project_root),
        "-PublicApiBase",
        api_base,
    ]
    completed = subprocess.run(command, cwd=str(project_root), capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or "").strip() or f"exit_code={completed.returncode}"
        return {
            "status": "failed",
            "reason": message,
            "script_path": str(script_path),
            "writer_path": str(canonical_exporter_path),
        }
    return {
        "status": "ok",
        "script_path": str(script_path),
        "writer_path": str(canonical_exporter_path),
        "api_base": api_base,
        "forced": bool(force),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a market-data scan and refresh cache/latest_scan.json")
    parser.add_argument("--limit", type=int, default=0, help="Scan only the first N symbols from the default universe")
    parser.add_argument("--codes", nargs="*", default=None, help="Optional explicit symbol list to scan")
    parser.add_argument("--publish-partial", action="store_true", help="Compatibility flag; limited/code scans use the private partial snapshot")
    parser.add_argument("--output-path", default=None, help="Optional snapshot output path")
    parser.add_argument("--keep-stale-cache", action="store_true", help="Keep stale cache/daily/*.pkl files instead of deleting them first")
    parser.add_argument(
        "--progress-every",
        type=int,
        default=1,
        help="Print scan progress every N symbols (default: 1 for interactive scans).",
    )
    parser.add_argument(
        "--provider",
        choices=("rest", "openapi_gateway", "openapi_inprocess"),
        default=os.environ.get("KIWOOM_MARKET_DATA_PROVIDER", "rest"),
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--min-success-ratio", type=float, default=0.99)
    parser.add_argument(
        "--allow-insufficient-history",
        action="store_true",
        help="Allow explicit Kiwoom insufficient-history rows when the symbol still has a validated cache.",
    )
    parser.add_argument(
        "--include-foreign-metrics",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="REST defaults off until ka10008 parity is separately verified.",
    )
    args = parser.parse_args()

    if not 0 < float(args.min_success_ratio) <= 1:
        parser.error("--min-success-ratio must be in (0, 1]")
    if args.progress_every <= 0:
        parser.error("--progress-every must be positive")
    client = create_market_data_client(args.provider, env_file=args.env_file.resolve())
    collector = MarketDataCollector(client)
    rs_service = RSService()
    recommendation_service = RecommendationService()

    print("[1] Market-data authentication")
    client.ensure_login()
    print(json.dumps(client.backend_status(), ensure_ascii=False, indent=2))

    if not args.keep_stale_cache and args.provider != "rest":
        deleted = _purge_stale_daily_cache()
        print(f"\n[1.5] Stale daily cache purged: {deleted}")
    elif args.provider == "rest":
        print("\n[1.5] Existing daily caches retained until each REST refresh is atomically validated")

    default_universe = collector.build_default_universe()
    full_universe_size = len(default_universe)
    anomaly_risk_weights = normalize_anomaly_risk_weights(
        AutoTradeStateStore(ROOT / "cache" / "autotrade_state.json")
        .load()
        .get("anomaly_risk_weights")
    )
    anomaly_risk_by_code = load_anomaly_risk_by_code(
        expected_codes=[str(getattr(meta, "code", "") or "") for meta in default_universe],
        path=ROOT / "cache" / "anomaly_scoring_latest.json",
        weights=anomaly_risk_weights,
        horizon="shortterm",
    )
    skipped_non_universe_codes: list[str] = []
    if args.codes:
      requested_codes: list[str] = []
      for code in args.codes:
          normalized = str(code or "").strip().upper()
          if normalized and normalized not in requested_codes:
              requested_codes.append(normalized)
      default_meta_by_code = {str(meta.code or "").strip().upper(): meta for meta in default_universe}
      universe = []
      for code in requested_codes:
          meta = default_meta_by_code.get(code)
          if meta is None:
              skipped_non_universe_codes.append(code)
              continue
          universe.append(meta)
    else:
      universe = list(default_universe)

    if args.limit and args.limit > 0:
        universe = universe[: args.limit]

    if not universe:
        print("[FAIL] No symbols resolved for scan.")
        return 2

    snapshot_path, publish_reason = _resolve_snapshot_path(
        universe_size=len(universe),
        full_universe_size=full_universe_size,
        publish_partial=bool(args.publish_partial),
        explicit_output_path=args.output_path,
    )
    interval_ms = _scan_interval_ms(
        universe_size=len(universe),
        full_universe_size=full_universe_size,
        provider=args.provider,
    )
    include_foreign_metrics = (
        bool(args.include_foreign_metrics)
        if args.include_foreign_metrics is not None
        else args.provider != "rest"
    )
    scan_service = ScanService(
        client,
        collector=collector,
        interval_ms=interval_ms,
        include_foreign_metrics=include_foreign_metrics,
        abort_on_provider_overload=True,
    )
    scan_service._timer = None

    scan_items_by_code = {}
    scan_success_count = 0
    scan_failure_count = 0

    def on_item_done(item) -> None:
        nonlocal scan_success_count, scan_failure_count
        scan_items_by_code[item.code] = item
        if item.ok:
            scan_success_count += 1
        else:
            scan_failure_count += 1
        processed = len(scan_items_by_code)
        if processed % args.progress_every != 0 and processed != len(universe):
            return
        print(
            json.dumps(
                {
                    "progress": True,
                    "stage": "scan",
                    "processed": processed,
                    "total": len(universe),
                    "completed": scan_success_count,
                    "passed": scan_success_count,
                    "failed": scan_failure_count,
                    "filtered": scan_failure_count,
                    "last_code": str(item.code),
                    "last_name": str(item.name or item.code),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )

    scan_service.on_item_done = on_item_done

    print(f"\n[2] Scan start: {len(universe)} symbols")
    started = time.time()
    scan_service.start(universe)
    elapsed = time.time() - started

    collected_by_code = dict(scan_service.collected_cache_all)
    successful_collection_count = sum(1 for collected in collected_by_code.values() if bool(getattr(collected, "ok", False)))
    tolerated_insufficient_history = sum(
        1
        for collected in collected_by_code.values()
        if not bool(getattr(collected, "ok", False))
        and args.allow_insufficient_history
        and _is_insufficient_history_error(getattr(collected, "error", None))
    )
    hard_failure_count = max(
        0,
        len(universe) - successful_collection_count - tolerated_insufficient_history,
    )
    success_ratio = (successful_collection_count + tolerated_insufficient_history) / len(universe)
    print(f"\n[3] Scan finished in {elapsed:.1f}s")
    print(
        f"    collected={len(collected_by_code)} success={successful_collection_count} "
        f"ratio={success_ratio:.4f} pass={len(scan_service.collected_cache_pass)}"
    )
    if scan_service.abort_reason or hard_failure_count or success_ratio < float(args.min_success_ratio):
        print(
            json.dumps(
                {
                    "ok": False,
                    "provider": args.provider,
                    "abort_reason": scan_service.abort_reason,
                    "success_ratio": round(success_ratio, 6),
                    "required_success_ratio": float(args.min_success_ratio),
                    "tolerated_insufficient_history": tolerated_insufficient_history,
                    "hard_failure_count": hard_failure_count,
                    "snapshot_published": False,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 3

    print("\n[4] RS compute")
    rs_results = rs_service.compute_from_collected(collected_by_code)
    all_main_rows = scan_service.build_all_main_rows(scan_items_by_code, rs_results)
    recs = recommendation_service.build_recommendations(
        all_main_rows,
        anomaly_risk_by_code=anomaly_risk_by_code,
    )
    snapshot = recommendation_service.build_snapshot(recs)
    path, publish_mode = _save_snapshot_with_publish_mode(
        recommendation_service,
        snapshot,
        path=snapshot_path,
        universe_size=len(universe),
        full_universe_size=full_universe_size,
    )
    public_web_refresh = _trigger_public_web_refresh(
        project_root=ROOT,
        snapshot_path=path,
        force=publish_mode == "replace",
    )

    print("\n[5] Snapshot saved")
    print(json.dumps(
        {
            "path": str(path),
            "publish_reason": publish_reason,
            "publish_mode": publish_mode,
            "scan_interval_ms": interval_ms,
            "market_data_provider": args.provider,
            "include_foreign_metrics": include_foreign_metrics,
            "success_ratio": round(success_ratio, 6),
            "public_web_refresh": public_web_refresh,
            "skipped_non_universe_codes": skipped_non_universe_codes,
            "scanned_at": snapshot.scanned_at,
            "items": len(snapshot.items),
            "top5": [
                {
                    "rank": row.rank,
                    "code": row.code,
                    "name": row.name,
                    "signal_state": row.signal_state,
                    "total_score": row.total_score,
                    "rs_score": row.rs_score,
                }
                for row in snapshot.items[:5]
            ],
        },
        ensure_ascii=False,
        indent=2,
        default=str,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
