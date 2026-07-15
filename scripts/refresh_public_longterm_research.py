from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    api_server = _load_api_server()
    service = api_server._build_longterm_service()
    rows, scanned_at = api_server._longterm_rows_from_latest_snapshot(force_refresh=True)
    if len(rows) != args.expected_count:
        raise RuntimeError(f"Long-term universe mismatch. expected={args.expected_count} actual={len(rows)}")

    evidence_items = api_server._longterm_evidence_from_config_file() or api_server._default_longterm_evidence_items()
    board = service.refresh_board(rows=rows, evidence_items=evidence_items, snapshot_scanned_at=scanned_at)
    candidates = [item for item in board.get("candidates") or [] if isinstance(item, dict)]
    if len(candidates) != args.expected_count:
        raise RuntimeError(f"Long-term board mismatch. expected={args.expected_count} actual={len(candidates)}")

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
