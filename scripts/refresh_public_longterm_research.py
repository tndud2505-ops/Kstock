from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.universe.symbol_exclusion_policy import filter_public_rows
from domains.universe.tradable_core import (
    TRADABLE_CORE_REFERENCE_PATH,
    TRADABLE_CORE_SNAPSHOT_PATH,
    load_tradable_core_rows,
)

os.environ["KIWOM_RESEARCH_ONLY_API"] = "1"


def _load_api_server():
    target = ROOT / "platform" / "api" / "api_server.py"
    spec = importlib.util.spec_from_file_location("kiwom_public_longterm_api_server", target)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load platform API module: {target}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rebuild the public long-term research board from local market-data caches.")
    parser.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help="Exact universe count; defaults to --universe-path length.",
    )
    parser.add_argument(
        "--min-return-coverage",
        type=int,
        default=None,
        help="Minimum 3m/6m coverage; defaults to max(1, active count - 10).",
    )
    parser.add_argument("--universe-path", type=Path, default=TRADABLE_CORE_SNAPSHOT_PATH)
    return parser.parse_args()


def _load_tracked_source_items(path: Path, expected_count: int | None) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(payload, dict):
        reference_path = (
            Path(path)
            if payload.get("schema_version") == "active-tradable-core-universe-v2"
            else TRADABLE_CORE_REFERENCE_PATH
        )
        items = load_tradable_core_rows(
            snapshot_path=Path(path),
            reference_path=reference_path,
            minimum_count=1,
            maximum_count=max(expected_count, 1) if expected_count is not None else None,
        )
    elif isinstance(payload, list):
        if any(not isinstance(item, dict) for item in payload):
            raise RuntimeError("Tracked tradable-core universe contains a non-object row")
        items = [dict(item) for item in payload if isinstance(item, dict)]
    else:
        raise RuntimeError("Tracked tradable-core universe must contain rows")
    return items


def load_tracked_manual_universe(path: Path, expected_count: int) -> list[dict[str, Any]]:
    """Load the shared tradable core; name retained for compatibility."""
    items = _load_tracked_source_items(path, expected_count)
    codes = [str(item.get("code") or "").strip() for item in items]
    if (
        len(items) != expected_count
        or len(codes) != len(set(codes))
        or any(len(code) != 6 or not code.isdigit() for code in codes)
    ):
        raise RuntimeError(
            f"Tracked tradable-core universe mismatch. expected={expected_count} actual={len(items)} unique={len(set(codes))}"
        )
    filtered = filter_public_rows(items)
    if not filtered:
        raise RuntimeError("Public long-term universe is empty after applying symbol exclusions")
    return filtered


def materialize_temporary_universe(items: list[dict[str, Any]]) -> Path:
    temporary_root = ROOT / "tmp"
    temporary_root.mkdir(parents=True, exist_ok=True)
    target = temporary_root / f"public-longterm-universe-{uuid.uuid4().hex}.json"
    payload = {
        "base": len(items),
        "etl": 0,
        "etf": sum(1 for item in items if bool(item.get("is_etf"))),
        "auto_added": 0,
        "final": len(items),
        "codes": [str(item.get("code") or "").strip() for item in items],
        "items": items,
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return target


def _run_refresh() -> int:
    args = parse_args()
    source_items = _load_tracked_source_items(args.universe_path.resolve(), args.expected_count)
    if args.expected_count is None:
        args.expected_count = len(source_items)
    universe_items = load_tracked_manual_universe(args.universe_path.resolve(), args.expected_count)
    source_count = len(source_items)
    source_codes = {str(item.get("code") or "").strip() for item in source_items}
    expected_count = len(universe_items)
    if args.min_return_coverage is None:
        args.min_return_coverage = max(1, expected_count - 10)
    excluded_codes = sorted(source_codes.difference(str(item.get("code") or "").strip() for item in universe_items))
    api_server = _load_api_server()
    temporary_universe_path = materialize_temporary_universe(universe_items)
    previous_universe_path = api_server._UNIVERSE_CACHE_PATH
    try:
        api_server._UNIVERSE_CACHE_PATH = temporary_universe_path
        service = api_server._build_longterm_service()
        rows, scanned_at = api_server._longterm_rows_from_latest_snapshot(force_refresh=True)
        if len(rows) != expected_count:
            raise RuntimeError(f"Long-term universe mismatch. expected={expected_count} actual={len(rows)}")

        evidence_items = api_server._longterm_evidence_from_config_file() or api_server._default_longterm_evidence_items()
        board = service.refresh_board(rows=rows, evidence_items=evidence_items, snapshot_scanned_at=scanned_at)
    finally:
        api_server._UNIVERSE_CACHE_PATH = previous_universe_path
        temporary_universe_path.unlink(missing_ok=True)
    candidates = [item for item in board.get("candidates") or [] if isinstance(item, dict)]
    if len(candidates) != expected_count:
        raise RuntimeError(f"Long-term board mismatch. expected={expected_count} actual={len(candidates)}")

    return_coverage = {
        field: sum(1 for item in candidates if item.get(field) is not None)
        for field in ("return_3m_pct", "return_6m_pct", "return_12m_pct")
    }
    for field in ("return_3m_pct", "return_6m_pct"):
        if return_coverage[field] < args.min_return_coverage:
            raise RuntimeError(
                f"Long-term return coverage is incomplete. field={field} "
                f"actual={return_coverage[field]} required={args.min_return_coverage}"
            )

    if board.get("research_only") is not True:
        raise RuntimeError("Long-term board must remain research_only=true")
    if board.get("autotrade_eligible") is not False or board.get("order_enabled") is not False:
        raise RuntimeError("Long-term board must remain ineligible for execution")

    output_path = ROOT / "cache" / "longterm_research.json"
    if not output_path.is_file():
        raise RuntimeError(f"Long-term board was not persisted: {output_path}")

    print(
        json.dumps(
            {
                "ok": True,
                "source": "local_daily_cache_research_only",
                "candidate_count": len(candidates),
                "source_count": source_count,
                "excluded_count": source_count - expected_count,
                "excluded_codes": excluded_codes,
                "snapshot_scanned_at": board.get("snapshot_scanned_at"),
                "research_updated_at": board.get("research_updated_at"),
                "freshness_status": board.get("freshness_status"),
                "return_coverage": return_coverage,
                "research_only": board.get("research_only"),
                "autotrade_eligible": board.get("autotrade_eligible"),
                "output": str(output_path),
            },
            ensure_ascii=False,
        )
    )
    return 0



def main() -> int:
    output_path = ROOT / "cache" / "longterm_research.json"
    previous_output = output_path.read_bytes() if output_path.is_file() else None
    try:
        return _run_refresh()
    except Exception:
        if previous_output is None:
            output_path.unlink(missing_ok=True)
        else:
            rollback_path = output_path.with_name(
                f".{output_path.name}.rollback-{uuid.uuid4().hex}.tmp"
            )
            rollback_path.parent.mkdir(parents=True, exist_ok=True)
            rollback_path.write_bytes(previous_output)
            os.replace(rollback_path, output_path)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
