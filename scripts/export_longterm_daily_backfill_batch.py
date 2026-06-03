from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.longterm.taxonomy_audit import AUDIT_SCHEMA_VERSION, audit_longterm_universe, load_json_file
from scripts.rebuild_manual_universe_from_kind import KIND_CORP_LIST_URL, _fetch_kind_rows, _pick_group


MANUAL_UNIVERSE_PATH = ROOT / "data" / "manual_universe_kr.json"
DROPPED_UNIVERSE_PATH = ROOT / "data" / "manual_universe_kr_dropped_from_kind.json"
BACKFILL_EXPORT_SCHEMA_VERSION = 1


def _default_output_path(suffix: str, batch_number: int) -> Path:
    today = datetime.now().strftime("%Y-%m-%d")
    if batch_number <= 1:
        return ROOT / "output" / f"longterm_daily_backfill_batch_{today}.{suffix}"
    return ROOT / "output" / f"longterm_daily_backfill_batch_{today}_batch_{batch_number:02d}.{suffix}"


def _default_taxonomy_review_path(batch_number: int) -> Path:
    today = datetime.now().strftime("%Y-%m-%d")
    if batch_number <= 1:
        return ROOT / "output" / f"longterm_taxonomy_review_batch_{today}.csv"
    return ROOT / "output" / f"longterm_taxonomy_review_batch_{today}_batch_{batch_number:02d}.csv"


def _resolve_path(path_like: str | Path) -> Path:
    path = Path(path_like)
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def _ensure_within(path: Path, allowed_root: Path, *, purpose: str) -> None:
    allowed = allowed_root.resolve()
    if path == allowed or allowed in path.parents:
        return
    raise ValueError(f"{purpose} must stay under {allowed}")


def _items_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        items = payload.get("items")
        if isinstance(items, list):
            return [item for item in items if isinstance(item, dict)]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def _load_meta_by_code(paths: list[str | Path]) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for path_like in paths:
        path = Path(path_like)
        if not path.is_file():
            continue
        source = path.stem
        for item in _items_from_payload(load_json_file(path)):
            code = str(item.get("code") or "").strip()
            if not code:
                continue
            merged[code] = {
                "group_key": item.get("group_key"),
                "industry": item.get("industry"),
                "sub_industry": item.get("sub_industry"),
                "market": item.get("market"),
                "meta_source": source,
            }
    return merged


def _load_kind_meta_by_code() -> dict[str, dict[str, Any]]:
    rows = _fetch_kind_rows()
    results: dict[str, dict[str, Any]] = {}
    for code, row in rows.items():
        group_key = _pick_group(
            code=code,
            name=str(row.get("name") or ""),
            industry=str(row.get("industry") or ""),
            products=str(row.get("products") or ""),
        )
        results[code] = {
            "group_key": group_key,
            "industry": row.get("industry"),
            "sub_industry": None,
            "market": row.get("market"),
            "meta_source": "kind_corp_list",
            "meta_source_url": KIND_CORP_LIST_URL,
            "source_tier": "exchange",
        }
    return results


def _taxonomy_keys(taxonomy: dict[str, Any]) -> tuple[set[str], set[str]]:
    aliases = taxonomy.get("sector_aliases") if isinstance(taxonomy, dict) else {}
    overrides = taxonomy.get("code_overrides") if isinstance(taxonomy, dict) else {}
    alias_keys = {str(key) for key in aliases.keys()} if isinstance(aliases, dict) else set()
    override_keys = {str(key) for key in overrides.keys()} if isinstance(overrides, dict) else set()
    return alias_keys, override_keys


def _enrich_rows(
    rows: list[dict[str, Any]],
    meta_by_code: dict[str, dict[str, Any]],
    taxonomy: dict[str, Any],
) -> list[dict[str, Any]]:
    alias_keys, override_keys = _taxonomy_keys(taxonomy)
    enriched: list[dict[str, Any]] = []
    for row in rows:
        code = str(row.get("code") or "").strip()
        meta = meta_by_code.get(code, {})
        group_key = str(meta.get("group_key") or "").strip()
        industry = str(meta.get("industry") or "").strip()
        blockers = [str(row.get("reason") or "daily_cache_missing")]
        taxonomy_ready = bool(group_key and (group_key in alias_keys or code in override_keys))
        if not taxonomy_ready:
            blockers.append("taxonomy_missing")
        next_action = "prepare_daily_cache" if taxonomy_ready else "review_taxonomy_then_prepare_daily_cache"
        enriched.append(
            {
                "code": code,
                "name": row.get("name", ""),
                "bar_count": row.get("bar_count", 0),
                "reason": row.get("reason", ""),
                "group_key": group_key,
                "industry": industry,
                "sub_industry": meta.get("sub_industry"),
                "market": meta.get("market"),
                "meta_source": meta.get("meta_source") or "not_found",
                "meta_source_url": meta.get("meta_source_url") or "",
                "source_tier": meta.get("source_tier") or "",
                "taxonomy_ready": taxonomy_ready,
                "score_entry_blockers": blockers,
                "readiness_status": "taxonomy_mapped_pending_daily_cache" if taxonomy_ready else "taxonomy_review_required_before_daily_cache",
                "next_action": next_action,
            }
        )
    return enriched


def _count_values(values: list[str]) -> dict[str, int]:
    return dict(sorted(Counter(value for value in values if value).items()))


def _build_batch_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    blocker_values = [
        str(blocker)
        for row in rows
        for blocker in (row.get("score_entry_blockers") or [])
        if blocker
    ]
    taxonomy_ready_rows = [row for row in rows if row.get("taxonomy_ready")]
    taxonomy_missing_rows = [row for row in rows if not row.get("taxonomy_ready")]
    return {
        "blocker_counts": _count_values(blocker_values),
        "next_action_counts": _count_values([str(row.get("next_action") or "") for row in rows]),
        "readiness_status_counts": _count_values([str(row.get("readiness_status") or "") for row in rows]),
        "taxonomy_ready_group_counts": _count_values([str(row.get("group_key") or "UNSET") for row in taxonomy_ready_rows]),
        "taxonomy_missing_group_counts": _count_values([str(row.get("group_key") or "UNSET") for row in taxonomy_missing_rows]),
    }


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "code",
                "name",
                "bar_count",
                "reason",
                "group_key",
                "industry",
                "sub_industry",
                "market",
                "meta_source",
                "meta_source_url",
                "source_tier",
                "taxonomy_ready",
                "score_entry_blockers",
                "readiness_status",
                "next_action",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "code": row.get("code", ""),
                    "name": row.get("name", ""),
                    "bar_count": row.get("bar_count", 0),
                    "reason": row.get("reason", ""),
                    "group_key": row.get("group_key", ""),
                    "industry": row.get("industry", ""),
                    "sub_industry": row.get("sub_industry", ""),
                    "market": row.get("market", ""),
                    "meta_source": row.get("meta_source", ""),
                    "meta_source_url": row.get("meta_source_url", ""),
                    "source_tier": row.get("source_tier", ""),
                    "taxonomy_ready": row.get("taxonomy_ready", False),
                    "score_entry_blockers": "|".join(row.get("score_entry_blockers") or []),
                    "readiness_status": row.get("readiness_status", ""),
                    "next_action": row.get("next_action", ""),
                }
            )


def _write_taxonomy_review_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    review_rows = [row for row in rows if not row.get("taxonomy_ready")]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "code",
                "name",
                "current_group_key",
                "current_industry",
                "review_group_key",
                "review_industry",
                "review_sub_industry",
                "official_source_url",
                "source_tier",
                "review_status",
                "notes",
            ],
        )
        writer.writeheader()
        for row in review_rows:
            writer.writerow(
                {
                    "code": row.get("code", ""),
                    "name": row.get("name", ""),
                    "current_group_key": row.get("group_key", ""),
                    "current_industry": row.get("industry", ""),
                    "review_group_key": "",
                    "review_industry": "",
                    "review_sub_industry": "",
                    "official_source_url": row.get("meta_source_url", ""),
                    "source_tier": row.get("source_tier", ""),
                    "review_status": "needs_official_source",
                    "notes": "",
                }
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export the next long-term daily-cache backfill batch.")
    parser.add_argument("--universe", default=str(ROOT / "cache" / "universe_today.json"))
    parser.add_argument("--all-stocks", default=str(ROOT / "cache" / "all_stocks.json"))
    parser.add_argument("--taxonomy", default=str(ROOT / "config" / "longterm_industry_taxonomy.json"))
    parser.add_argument("--daily-cache-dir", default=str(ROOT / "cache" / "daily"))
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--batch-number", type=int, default=1, help="1-based batch number inside the pending preparation queue.")
    parser.add_argument("--manual-universe", default=str(MANUAL_UNIVERSE_PATH))
    parser.add_argument("--dropped-universe", default=str(DROPPED_UNIVERSE_PATH))
    parser.add_argument("--include-kind", action="store_true", help="Enrich missing batch rows from the public KIND listed-company table.")
    parser.add_argument("--json-output", default="", help="Optional JSON output path. Defaults under output/ based on batch number.")
    parser.add_argument("--csv-output", default="", help="Optional CSV output path. Defaults under output/ based on batch number.")
    parser.add_argument("--taxonomy-review-output", default="", help="Optional taxonomy-review CSV output path. Defaults under output/ based on batch number.")
    parser.add_argument("--allow-outside-output", action="store_true", help="Allow export files outside the project output directory.")
    parser.add_argument("--allow-external-daily-cache", action="store_true", help="Allow reading daily-cache pickle files outside cache/daily.")
    args = parser.parse_args(argv)

    batch_size = max(1, int(args.batch_size or 200))
    batch_number = max(1, int(args.batch_number or 1))
    daily_cache_dir = _resolve_path(args.daily_cache_dir)
    json_output = _resolve_path(args.json_output or _default_output_path("json", batch_number))
    csv_output = _resolve_path(args.csv_output or _default_output_path("csv", batch_number))
    taxonomy_review_output = _resolve_path(args.taxonomy_review_output or _default_taxonomy_review_path(batch_number))
    try:
        if not args.allow_external_daily_cache:
            _ensure_within(daily_cache_dir, ROOT / "cache" / "daily", purpose="daily-cache directory")
        if not args.allow_outside_output:
            _ensure_within(json_output, ROOT / "output", purpose="JSON output")
            _ensure_within(csv_output, ROOT / "output", purpose="CSV output")
            _ensure_within(taxonomy_review_output, ROOT / "output", purpose="taxonomy review output")
    except ValueError as exc:
        parser.error(str(exc))

    taxonomy = load_json_file(args.taxonomy)
    report = audit_longterm_universe(
        current_universe=load_json_file(args.universe),
        all_stocks=load_json_file(args.all_stocks),
        taxonomy=taxonomy,
        daily_cache_dir=daily_cache_dir,
        sample_size=batch_size,
        backfill_batch_size=batch_size,
        backfill_batch_number=batch_number,
    )
    plan = report["expansion_review"]["daily_cache_backfill_plan"]
    raw_rows = list(plan.get("next_batch_sample") or [])[:batch_size]
    meta_by_code = _load_meta_by_code([args.manual_universe, args.dropped_universe])
    if args.include_kind:
        meta_by_code.update(_load_kind_meta_by_code())
    rows = _enrich_rows(raw_rows, meta_by_code, taxonomy)
    taxonomy_ready_count = sum(1 for row in rows if row.get("taxonomy_ready"))
    batch_summary = _build_batch_summary(rows)
    payload = {
        "schema_version": BACKFILL_EXPORT_SCHEMA_VERSION,
        "audit_schema_version": report.get("schema_version", AUDIT_SCHEMA_VERSION),
        "strategy_scope": report["strategy_scope"],
        "paper_only": True,
        "order_enabled": False,
        "autotrade_eligible": False,
        "purpose": "prepare_12m_daily_cache_before_longterm_scoring",
        "batch_size": batch_size,
        "batch_number": int(plan.get("batch_number") or batch_number),
        "pending_count": plan.get("pending_count", 0),
        "batch_count": plan.get("batch_count", 0),
        "start_index": int(plan.get("start_index") or 0),
        "end_index": int(plan.get("end_index") or 0),
        "has_previous_batch": bool(plan.get("has_previous_batch")),
        "has_next_batch": bool(plan.get("has_next_batch")),
        "exported_count": len(rows),
        "taxonomy_ready_count": taxonomy_ready_count,
        "taxonomy_missing_count": len(rows) - taxonomy_ready_count,
        "kind_enrichment_enabled": bool(args.include_kind),
        "score_blocked_until_ready": True,
        "operator_next_step": "prepare_daily_cache_for_taxonomy_ready_rows_and_review_blocked_taxonomy_rows",
        **batch_summary,
        "rows": rows,
    }

    json_output.parent.mkdir(parents=True, exist_ok=True)
    json_output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_csv(csv_output, rows)
    _write_taxonomy_review_csv(taxonomy_review_output, rows)
    print(
        json.dumps(
            {
                "json_output": str(json_output),
                "csv_output": str(csv_output),
                "taxonomy_review_output": str(taxonomy_review_output),
                "pending_count": payload["pending_count"],
                "batch_count": payload["batch_count"],
                "batch_number": payload["batch_number"],
                "exported_count": payload["exported_count"],
                "taxonomy_ready_count": payload["taxonomy_ready_count"],
                "taxonomy_missing_count": payload["taxonomy_missing_count"],
                "kind_enrichment_enabled": payload["kind_enrichment_enabled"],
                "order_enabled": False,
                "autotrade_eligible": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
