from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.rs.rs_lead_lag_service import (  # noqa: E402
    DEFAULT_DAILY_CACHE_DIR,
    DEFAULT_OUTPUT_PATH,
    DEFAULT_RS_INDUSTRY_REFERENCE_PATH,
    build_and_write_rs_lead_lag_analysis,
)
from domains.universe.tradable_core import (  # noqa: E402
    TRADABLE_CORE_SNAPSHOT_PATH,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the PIT RS lead-lag analysis artifact.")
    parser.add_argument("--snapshot", type=Path, default=TRADABLE_CORE_SNAPSHOT_PATH)
    parser.add_argument("--reference", type=Path, default=DEFAULT_RS_INDUSTRY_REFERENCE_PATH)
    parser.add_argument("--daily-cache", type=Path, default=DEFAULT_DAILY_CACHE_DIR)
    parser.add_argument(
        "--chart-data-root",
        type=Path,
        help="Optional public data root containing stocks/*-chart.json overlays.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--evidence-dir", type=Path)
    args = parser.parse_args()

    payload = build_and_write_rs_lead_lag_analysis(
        output_path=args.output,
        snapshot_path=args.snapshot,
        reference_path=args.reference,
        daily_cache_dir=args.daily_cache,
        chart_data_root=args.chart_data_root,
    )
    evidence_path = None
    if args.evidence_dir is not None:
        args.evidence_dir.mkdir(parents=True, exist_ok=True)
        evidence_path = args.evidence_dir / "rs-lead-lag-analysis.json"
        shutil.copy2(args.output, evidence_path)

    summary = {
        "output": str(args.output.resolve()),
        "evidence": str(evidence_path.resolve()) if evidence_path else None,
        "status": payload["status"],
        "as_of_date": payload["as_of_date"],
        "universe_count": payload["universe_count"],
        "analysis_universe_count": payload["analysis_universe_count"],
        "classification_coverage_ratio": payload["classification_coverage_ratio"],
        "excluded_count": len(payload["excluded_symbols"]),
        "industry_count": len(payload["industries"]),
        "leader_count": sum(len(item["leaders"]) for item in payload["industries"]),
        "scored_pair_count": len(payload["score_inputs"]["pairs"]),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
