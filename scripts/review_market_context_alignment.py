from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.testing.market_context_review import (
    build_market_context_alignment_review,
    market_context_alignment_review_to_dict,
)
from shared.testing.market_context_sources import collect_market_context_snapshot
from storage.snapshot_store import load_snapshot_json


KST = timezone(timedelta(hours=9))
DEFAULT_OUTPUT_PATH = Path("output/market_context_review.json")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Review alignment between the current recommendation snapshot and external market context."
    )
    parser.add_argument("--snapshot", default="cache/latest_scan.json")
    parser.add_argument("--reference-date", default="")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def _reference_date_from_snapshot(scanned_at: str | None) -> str:
    text = str(scanned_at or "").strip()
    if len(text) >= 10:
        return text[:10].replace("-", "")
    return datetime.now(KST).strftime("%Y%m%d")


def _write_json(path: str | Path, payload: dict) -> Path:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


def _format_text(payload: dict) -> str:
    internal = payload.get("internal_summary") or {}
    external = payload.get("external_summary") or {}
    lines = [
        f"reference_date={payload.get('reference_date')}",
        f"alignment={payload.get('alignment_verdict')}",
        f"external_tone={payload.get('external_market_tone')}",
        f"internal_tone={payload.get('internal_context_tone')}",
        f"avg_context={internal.get('average_context_weakening_score', 0.0)}",
        f"high_context_count={internal.get('high_context_count', 0)}",
        f"breadth_weak_count={external.get('breadth_weak_count', 0)}",
        f"negative_index_count={external.get('negative_index_count', 0)}",
        f"provider_status={json.dumps(payload.get('provider_status') or {}, ensure_ascii=False)}",
    ]
    warnings = list(payload.get("warnings") or [])
    if warnings:
        lines.append(f"warnings={','.join(warnings)}")
    return "\n".join(lines)


def main() -> int:
    args = _parse_args()
    snapshot = load_snapshot_json(args.snapshot)
    if snapshot is None:
        print(f"snapshot load failed: {args.snapshot}", file=sys.stderr)
        return 1

    reference_date = str(args.reference_date or _reference_date_from_snapshot(snapshot.scanned_at))
    market_context = collect_market_context_snapshot(reference_date=reference_date)
    review = build_market_context_alignment_review(
        recommendation_snapshot=snapshot,
        market_context_snapshot=market_context,
        generated_at=datetime.now(KST).isoformat(timespec="seconds"),
    )
    payload = market_context_alignment_review_to_dict(review)
    _write_json(args.output, payload)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(_format_text(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
