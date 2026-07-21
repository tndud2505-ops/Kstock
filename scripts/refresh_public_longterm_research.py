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
    parser.add_argument("--expected-count", type=int, default=2000)
    parser.add_argument("--min-return-coverage", type=int, default=1990)
    parser.add_argument("--universe-path", type=Path, default=ROOT / "data" / "manual_universe_kr.json")
    return parser.parse_args()


def load_tracked_manual_universe(path: Path, expected_count: int) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, list):
        raise RuntimeError("Tracked manual universe must be a list")
    items = [dict(item) for item in payload if isinstance(item, dict)]
    codes = [str(item.get("code") or "").strip() for item in items]
    if (
        len(items) != expected_count
        or len(codes) != len(set(codes))
        or any(len(code) != 6 or not code.isdigit() for code in codes)
    ):
        raise RuntimeError(
            f"Tracked manual universe mismatch. expected={expected_count} actual={len(items)} unique={len(set(codes))}"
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


def main() -> int:
    args = parse_args()
    source_items = json.loads(args.universe_path.resolve().read_text(encoding="utf-8-sig"))
    source_count = len(source_items) if isinstance(source_items, list) else 0
    source_codes = {
        str(item.get("code") or "").strip()
        for item in source_items
        if isinstance(item, dict)
    }
    universe_items = load_tracked_manual_universe(args.universe_path.resolve(), args.expected_count)
    expected_count = len(universe_items)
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


if __name__ == "__main__":
    raise SystemExit(main())
