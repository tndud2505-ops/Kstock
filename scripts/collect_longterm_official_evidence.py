from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.longterm.research_collection_application import (
    build_candidate_context_map,
    build_official_evidence_collection_payload,
    collect_open_dart_official_evidence,
)
from domains.longterm.research_store_infra import LongTermResearchStore


KST = timezone(timedelta(hours=9))
DEFAULT_BOARD_PATH = ROOT / "cache" / "longterm_research.json"
DEFAULT_OUTPUT_PATH = ROOT / "output" / "longterm_official_evidence_candidates.json"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Collect read-only long-term official evidence candidates and write them to output/."
    )
    parser.add_argument("--board", default=str(DEFAULT_BOARD_PATH))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument("--days-back", type=int, default=14)
    parser.add_argument("--page-count", type=int, default=100)
    parser.add_argument("--api-key-env", default="OPENDART_API_KEY")
    args = parser.parse_args()

    board = LongTermResearchStore(Path(args.board)).load() or {"candidates": []}
    api_key = str(os.getenv(args.api_key_env) or "").strip()
    run = collect_open_dart_official_evidence(
        candidate_context_by_code=build_candidate_context_map(board),
        api_key=api_key,
        days_back=max(1, int(args.days_back)),
        page_count=max(1, int(args.page_count)),
    )
    payload = build_official_evidence_collection_payload(
        [run],
        generated_at=datetime.now(KST).isoformat(timespec="seconds"),
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(str(output_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
