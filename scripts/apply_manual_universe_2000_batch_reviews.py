from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
WORKING_PATH = ROOT / "data" / "manual_universe_kr_2000_working.json"
BATCH_DIR = ROOT / "output" / "manual_universe_2000_batches"
DEFAULT_REPORT_PATH = ROOT / "output" / "manual_universe_2000_review_apply_report.json"
REVIEWED_STATUSES = {"reviewed", "confirmed"}


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _batch_paths(batch_dir: Path) -> list[Path]:
    return sorted(batch_dir.glob("manual_universe_2000_batch_*.json"))


def apply_reviews(*, working_path: Path = WORKING_PATH, batch_dir: Path = BATCH_DIR) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = _load_json(working_path)
    rows = [item for item in payload.get("items", []) if isinstance(item, dict)]
    row_by_code = {
        str(row.get("code") or "").strip(): row
        for row in rows
        if str(row.get("code") or "").strip()
    }

    updates: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for batch_path in _batch_paths(batch_dir):
        batch_payload = _load_json(batch_path)
        for item in batch_payload.get("items", []):
            if not isinstance(item, dict):
                continue
            status = str(item.get("classification_status") or "").strip().lower()
            if status not in REVIEWED_STATUSES:
                continue
            code = str(item.get("code") or "").strip()
            group_key = str(item.get("proposed_group_key") or "").strip()
            industry = str(item.get("proposed_industry") or "").strip()
            market = str(item.get("proposed_market") or "").strip()
            if not code or not group_key or not industry or not market:
                skipped.append(
                    {
                        "code": code,
                        "batch_file": str(batch_path),
                        "reason": "missing_proposed_fields",
                    }
                )
                continue
            target = row_by_code.get(code)
            if not isinstance(target, dict):
                skipped.append(
                    {
                        "code": code,
                        "batch_file": str(batch_path),
                        "reason": "working_row_missing",
                    }
                )
                continue

            before = {
                "group_key": target.get("group_key"),
                "industry": target.get("industry"),
                "market": target.get("market"),
            }
            target["group_key"] = group_key
            target["industry"] = industry
            target["market"] = market
            updates.append(
                {
                    "code": code,
                    "name": str(item.get("name") or "").strip(),
                    "batch_file": str(batch_path),
                    "before": before,
                    "after": {
                        "group_key": group_key,
                        "industry": industry,
                        "market": market,
                    },
                    "evidence_summary": str(item.get("evidence_summary") or "").strip(),
                }
            )

    report = {
        "schema_version": 1,
        "working_path": str(working_path),
        "batch_dir": str(batch_dir),
        "updated_count": len(updates),
        "skipped_count": len(skipped),
        "updated_codes": [item["code"] for item in updates],
        "skipped": skipped,
        "sample_updates": updates[:50],
    }
    return payload, report


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply reviewed 2000-universe batch proposals to the working universe file.")
    parser.add_argument("--working", default=str(WORKING_PATH))
    parser.add_argument("--batch-dir", default=str(BATCH_DIR))
    parser.add_argument("--report-output", default=str(DEFAULT_REPORT_PATH))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    payload, report = apply_reviews(
        working_path=Path(args.working),
        batch_dir=Path(args.batch_dir),
    )
    if not args.dry_run:
        _write_json(Path(args.working), payload)
    _write_json(Path(args.report_output), report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not report["skipped_count"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
