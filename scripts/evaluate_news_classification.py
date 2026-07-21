from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.events.event_store_infra import EventStore
from domains.events.event_summary_domain import event_sort_key
from domains.events.watchlist_event_service_application import (
    StockEventRequest,
    build_stock_event_payload_from_provider,
)
from domains.watchlist.watchlist_store_infra import WatchlistStore

WATCHLIST_PATH = ROOT / "cache" / "watchlist.json"
EVENT_CACHE_PATH = ROOT / "cache" / "event_cache.json"
API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"


def _load_api_server_module():
    spec = spec_from_file_location("kiwom_news_eval_api_server", API_SERVER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"unable to load api_server from {API_SERVER_PATH}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _top_event(payload: dict[str, Any]) -> dict[str, Any]:
    items = [
        item
        for key in ("direct_events", "sector_events", "macro_events")
        for item in payload.get(key) or []
        if isinstance(item, dict)
    ]
    items.sort(key=event_sort_key, reverse=True)
    return items[0] if items else {}


def _pct(part: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((part / total) * 100.0, 1)


def evaluate_watchlist(
    *,
    user_id: str,
    max_age_minutes: int,
    sample_limit: int,
    use_sample_data: bool,
    cache_only: bool,
) -> dict[str, Any]:
    watchlist_store = WatchlistStore(WATCHLIST_PATH)
    event_store = EventStore(EVENT_CACHE_PATH)
    provider = _load_api_server_module()._resolve_event_provider(use_sample_data=use_sample_data)
    watchlist = watchlist_store.get_watchlist(user_id)

    rows: list[dict[str, Any]] = []
    for item in watchlist:
        payload = build_stock_event_payload_from_provider(
            StockEventRequest(code=item.code.upper(), name=item.name, group_key=None),
            provider=provider,
            cache_store=event_store,
            max_age_minutes=max_age_minutes,
            fetch_remote_if_missing=not cache_only,
        )
        top_event = _top_event(payload)
        rows.append(
            {
                "code": item.code,
                "name": item.name,
                "event_signal_level": payload.get("event_signal_level") or "none",
                "event_direction": payload.get("event_direction") or "none",
                "event_severity": payload.get("event_severity") or 0,
                "last_event_summary": payload.get("last_event_summary") or "",
                "event_updated_at": payload.get("last_updated_at"),
                "top_event_type": top_event.get("event_type") or "none",
                "top_event_scope": top_event.get("scope") or "none",
                "top_event_source": top_event.get("source") or "none",
                "top_event_title": top_event.get("title") or "",
                "top_risks": payload.get("top_risks") or [],
                "top_catalysts": payload.get("top_catalysts") or [],
                "total_events": payload.get("total_events") or 0,
            }
        )

    rows_with_events = [row for row in rows if int(row["total_events"]) > 0]
    level_counts = Counter(row["event_signal_level"] for row in rows_with_events)
    type_counts = Counter(row["top_event_type"] for row in rows if row["top_event_type"] != "none")
    direction_counts = Counter(row["event_direction"] for row in rows_with_events)

    def sample_rows(level: str) -> list[dict[str, Any]]:
        candidates = [row for row in rows_with_events if row["event_signal_level"] == level]
        candidates.sort(
            key=lambda row: (
                int(row.get("event_severity") or 0),
                str(row.get("event_updated_at") or ""),
            ),
            reverse=True,
        )
        return candidates[:sample_limit]

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "user_id": user_id,
        "watchlist_total": len(watchlist),
        "rows_with_events": len(rows_with_events),
        "rows_without_events": len(rows) - len(rows_with_events),
        "signal_level_counts": dict(level_counts),
        "signal_level_share_pct": {
            "actionable": _pct(level_counts.get("actionable", 0), len(rows_with_events)),
            "context": _pct(level_counts.get("context", 0), len(rows_with_events)),
            "noise": _pct(level_counts.get("noise", 0), len(rows_with_events)),
        },
        "non_noise_share_pct": _pct(level_counts.get("actionable", 0) + level_counts.get("context", 0), len(rows_with_events)),
        "direction_counts": dict(direction_counts),
        "top_event_type_counts": dict(type_counts.most_common(12)),
        "samples": {
            "actionable": sample_rows("actionable"),
            "context": sample_rows("context"),
            "noise": sample_rows("noise"),
        },
    }


def render_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("News classification evaluation")
    lines.append(f"user_id: {report['user_id']}")
    lines.append(f"watchlist_total: {report['watchlist_total']}")
    lines.append(f"rows_with_events: {report['rows_with_events']}")
    lines.append(f"rows_without_events: {report['rows_without_events']}")
    lines.append(f"non_noise_share_pct: {report['non_noise_share_pct']}")
    lines.append("")
    lines.append("signal_levels:")
    for level in ("actionable", "context", "noise"):
        count = int((report.get("signal_level_counts") or {}).get(level, 0))
        pct = float((report.get("signal_level_share_pct") or {}).get(level, 0.0))
        lines.append(f"  - {level}: {count} ({pct}%)")
    lines.append("")
    lines.append("directions:")
    for key, value in sorted((report.get("direction_counts") or {}).items()):
        lines.append(f"  - {key}: {value}")
    lines.append("")
    lines.append("top_event_types:")
    for key, value in (report.get("top_event_type_counts") or {}).items():
        lines.append(f"  - {key}: {value}")
    for level in ("actionable", "context", "noise"):
        lines.append("")
        lines.append(f"{level}_samples:")
        samples = (report.get("samples") or {}).get(level) or []
        if not samples:
            lines.append("  - none")
            continue
        for row in samples:
            lines.append(
                "  - "
                f"{row['code']} {row['name']} | "
                f"{row['top_event_type']} | {row['event_direction']} | "
                f"sev={row['event_severity']} | {row['last_event_summary']}"
            )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate real news/disclosure classification quality on the current watchlist.")
    parser.add_argument("--user-id", default="default")
    parser.add_argument("--max-age-minutes", type=int, default=30)
    parser.add_argument("--sample-limit", type=int, default=3)
    parser.add_argument("--use-sample-data", action="store_true")
    parser.add_argument("--cache-only", action="store_true")
    parser.add_argument("--json-out")
    args = parser.parse_args()

    report = evaluate_watchlist(
        user_id=args.user_id,
        max_age_minutes=max(1, int(args.max_age_minutes)),
        sample_limit=max(1, int(args.sample_limit)),
        use_sample_data=bool(args.use_sample_data),
        cache_only=bool(args.cache_only),
    )
    print(render_report(report))

    if args.json_out:
        output_path = Path(args.json_out)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\njson_out: {output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
