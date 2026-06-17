from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.recommendation_service_application import RecommendationService
from domains.rs.rs_service_application import RSService
from domains.scan.market_data_collector_infra import MarketDataCollector
from domains.scan.scan_service_application import ScanService
from kiwoom_client import KiwoomClient
from storage.snapshot_store import DEFAULT_SNAPSHOT_PATH


_KST = timezone(timedelta(hours=9))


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
    if explicit_output_path:
        return Path(explicit_output_path), "explicit output path"
    if full_universe_size <= 0 or universe_size >= full_universe_size:
        return Path(default_path), "full scan publish"
    if publish_partial:
        return Path(default_path), "partial scan publish requested"
    path = Path(default_path)
    partial_path = path.with_name(f"{path.stem}_partial{path.suffix}")
    return partial_path, "partial scan saved separately; latest_scan.json kept intact"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a real Kiwoom scan and refresh cache/latest_scan.json")
    parser.add_argument("--limit", type=int, default=0, help="Scan only the first N symbols from the default universe")
    parser.add_argument("--codes", nargs="*", default=None, help="Optional explicit symbol list to scan")
    parser.add_argument("--publish-partial", action="store_true", help="Allow limited/code scans to overwrite cache/latest_scan.json")
    parser.add_argument("--output-path", default=None, help="Optional snapshot output path")
    parser.add_argument("--keep-stale-cache", action="store_true", help="Keep stale cache/daily/*.pkl files instead of deleting them first")
    args = parser.parse_args()

    client = KiwoomClient()
    collector = MarketDataCollector(client)
    scan_service = ScanService(client, collector=collector)
    scan_service._timer = None
    rs_service = RSService()
    recommendation_service = RecommendationService()

    print("[1] Login")
    client.ensure_login()
    print(json.dumps(client.backend_status(), ensure_ascii=False, indent=2))

    if not args.keep_stale_cache:
        deleted = _purge_stale_daily_cache()
        print(f"\n[1.5] Stale daily cache purged: {deleted}")

    default_universe = collector.build_default_universe()
    full_universe_size = len(default_universe)
    if args.codes:
      universe = [meta for meta in default_universe if meta.code in set(args.codes)]
      missing = [code for code in args.codes if code not in {meta.code for meta in universe}]
      for code in missing:
          universe.append(collector._build_meta(code))  # type: ignore[attr-defined]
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

    scan_items_by_code = {}

    def on_item_done(item) -> None:
        scan_items_by_code[item.code] = item
        status = "PASS" if item.ok else "SKIP"
        print(f"[{len(scan_items_by_code):>4}/{len(universe)}] {status} {item.code} {item.name} {item.pattern_name} {item.ma_status}")

    scan_service.on_item_done = on_item_done

    print(f"\n[2] Scan start: {len(universe)} symbols")
    started = time.time()
    scan_service.start(universe)
    elapsed = time.time() - started

    collected_by_code = dict(scan_service.collected_cache_all)
    print(f"\n[3] Scan finished in {elapsed:.1f}s")
    print(f"    collected={len(collected_by_code)} pass={len(scan_service.collected_cache_pass)}")

    print("\n[4] RS compute")
    rs_results = rs_service.compute_from_collected(collected_by_code)
    all_main_rows = scan_service.build_all_main_rows(scan_items_by_code, rs_results)
    recs = recommendation_service.build_recommendations(all_main_rows)
    snapshot = recommendation_service.build_snapshot(recs)
    path = recommendation_service.save_snapshot_json(snapshot, snapshot_path)

    print("\n[5] Snapshot saved")
    print(json.dumps(
        {
            "path": str(path),
            "publish_reason": publish_reason,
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
