from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.longterm.research_service_application import LongTermResearchService
from domains.longterm.research_store_infra import LongTermResearchStore, LongTermReviewJournal


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _bucket_counts(board: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for candidate in board.get("candidates") or []:
        if not isinstance(candidate, dict):
            continue
        bucket = str(candidate.get("review_bucket") or "unknown")
        counts[bucket] = counts.get(bucket, 0) + 1
    return counts


def _build_findings(
    *,
    board: dict[str, Any] | None,
    evidence_payload: dict[str, Any],
    review_log: dict[str, Any],
    validation_gate: dict[str, Any],
) -> list[str]:
    findings: list[str] = []
    evidence_count = len([item for item in evidence_payload.get("evidence_items") or [] if isinstance(item, dict)])
    review_count = len([item for item in review_log.get("reviews") or [] if isinstance(item, dict)])

    if board is None:
        findings.append("cached long-term board is missing")
        return findings

    capture = board.get("capture_readiness") if isinstance(board.get("capture_readiness"), dict) else {}
    source_quality = (board.get("portfolio_review") or {}).get("source_quality") if isinstance((board.get("portfolio_review") or {}).get("source_quality"), dict) else {}

    if evidence_count == 0:
        findings.append("manual evidence file has 0 items")
    if int(source_quality.get("score_input_ready") or 0) == 0:
        findings.append("official score-input-ready evidence is 0")
    if review_count == 0:
        findings.append("monthly baseline review log has 0 entries")
    if validation_gate.get("promotion_status") == "collect_monthly_baselines":
        findings.append("paper validation gate is still collecting monthly baselines")
    if capture:
        findings.append(
            f"capture readiness is {capture.get('status') or 'unknown'}"
            f" ({capture.get('label') or 'no label'})"
        )
    return findings


def build_report(
    *,
    board_path: Path,
    review_log_path: Path,
    evidence_path: Path,
    daily_cache_dir: Path,
    taxonomy_path: Path,
) -> dict[str, Any]:
    service = LongTermResearchService(
        daily_cache_dir=daily_cache_dir,
        taxonomy_path=taxonomy_path,
        store=LongTermResearchStore(board_path),
    )
    board = service.load_cached_board()
    journal = LongTermReviewJournal(review_log_path)
    review_log = journal.load()
    normalized_reviews = []
    for item in review_log.get("reviews") or []:
        if not isinstance(item, dict):
            continue
        copied = service.normalize_review_entry(item)
        copied["outcome"] = service.evaluate_review_outcomes(copied)
        normalized_reviews.append(copied)
    validation_gate = service.build_paper_validation_gate({"reviews": normalized_reviews})
    evidence_payload = _load_json(evidence_path)

    report = {
        "strategy_scope": "longterm_research_only",
        "paths": {
            "board": str(board_path),
            "review_log": str(review_log_path),
            "evidence_config": str(evidence_path),
            "daily_cache_dir": str(daily_cache_dir),
            "taxonomy": str(taxonomy_path),
        },
        "board_available": board is not None,
        "board": None,
        "review_log": {
            "schema_version": int(review_log.get("schema_version") or 1),
            "review_count": len(normalized_reviews),
            "latest_review_month": normalized_reviews[0].get("review_month") if normalized_reviews else None,
        },
        "evidence_config": {
            "schema_version": int(evidence_payload.get("schema_version") or 1) if evidence_payload else 1,
            "purpose": str(evidence_payload.get("purpose") or ""),
            "item_count": len([item for item in evidence_payload.get("evidence_items") or [] if isinstance(item, dict)]),
        },
        "validation_gate": validation_gate,
    }
    if board is not None:
        report["board"] = {
            "generated_at": board.get("generated_at"),
            "snapshot_scanned_at": board.get("snapshot_scanned_at"),
            "research_updated_at": board.get("research_updated_at"),
            "candidate_count": len(board.get("candidates") or []),
            "review_bucket_counts": _bucket_counts(board),
            "portfolio_review": board.get("portfolio_review"),
            "benchmark_readiness": board.get("benchmark_readiness"),
            "capture_readiness": board.get("capture_readiness"),
            "latest_review_delta": board.get("latest_review_delta"),
        }
    report["high_signal_findings"] = _build_findings(
        board=board,
        evidence_payload=evidence_payload,
        review_log=review_log,
        validation_gate=validation_gate,
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Review current long-term strategy implementation and evidence status.")
    parser.add_argument("--board", default=str(ROOT / "cache" / "longterm_research.json"))
    parser.add_argument("--review-log", default=str(ROOT / "cache" / "longterm_review_log.json"))
    parser.add_argument("--evidence", default=str(ROOT / "config" / "longterm_research_evidence.json"))
    parser.add_argument("--daily-cache-dir", default=str(ROOT / "cache" / "daily"))
    parser.add_argument("--taxonomy", default=str(ROOT / "config" / "longterm_industry_taxonomy.json"))
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    report = build_report(
        board_path=Path(args.board),
        review_log_path=Path(args.review_log),
        evidence_path=Path(args.evidence),
        daily_cache_dir=Path(args.daily_cache_dir),
        taxonomy_path=Path(args.taxonomy),
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
