from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rebuild_manual_universe_from_kind import GROUP_LABELS, _pick_group


MANUAL_UNIVERSE_PATH = ROOT / "data" / "manual_universe_kr.json"
CANDIDATE_PATH = ROOT / "data" / "manual_universe_kr_2000_candidates.json"
KIND_CORP_LIST_PATH = ROOT / "cache" / "kind_corp_list.json"
DEFAULT_OUTPUT_PATH = ROOT / "data" / "manual_universe_kr_2000_working.json"
DEFAULT_REPORT_PATH = ROOT / "output" / "manual_universe_2000_working_report.json"
TARGET_TOTAL_COUNT = 2000


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("items", "rows", "stocks", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []


def _kind_index(path: Path) -> dict[str, dict[str, Any]]:
    rows = _rows(_load_json(path))
    return {
        str(row.get("code") or "").strip(): row
        for row in rows
        if str(row.get("code") or "").strip()
    }


def _build_candidate_row(
    candidate: dict[str, Any],
    kind_row: dict[str, Any],
) -> dict[str, Any]:
    code = str(candidate.get("code") or kind_row.get("code") or "").strip()
    name = str(kind_row.get("name") or candidate.get("name") or "").strip()
    industry = str(kind_row.get("industry") or "").strip()
    market = str(kind_row.get("market") or "").strip()
    products = str(kind_row.get("products") or "").strip()
    group_key = _pick_group(code=code, name=name, industry=industry, products=products)
    return {
        "code": code,
        "name": name,
        "group_key": group_key,
        "industry": industry or GROUP_LABELS.get(group_key, group_key),
        "sub_industry": None,
        "market": market,
        "is_etf": False,
    }


def build_working_universe(
    *,
    manual_path: Path = MANUAL_UNIVERSE_PATH,
    candidate_path: Path = CANDIDATE_PATH,
    kind_path: Path = KIND_CORP_LIST_PATH,
) -> tuple[dict[str, Any], dict[str, Any]]:
    manual_rows = _rows(_load_json(manual_path))
    candidate_payload = _load_json(candidate_path)
    selected_candidates = [item for item in candidate_payload.get("items", []) if isinstance(item, dict)]
    reserve_candidates = [item for item in candidate_payload.get("reserve_items", []) if isinstance(item, dict)]
    kind_by_code = _kind_index(kind_path)

    working_rows = [dict(row) for row in manual_rows]
    seen_codes = {str(row.get("code") or "").strip() for row in working_rows if str(row.get("code") or "").strip()}

    missing_kind_codes: list[dict[str, Any]] = []
    selected_added_codes: list[str] = []
    reserve_added_codes: list[str] = []

    def try_add(candidate: dict[str, Any], *, source_bucket: str) -> None:
        code = str(candidate.get("code") or "").strip()
        if not code or code in seen_codes or len(working_rows) >= TARGET_TOTAL_COUNT:
            return
        kind_row = kind_by_code.get(code)
        if not isinstance(kind_row, dict):
            missing_kind_codes.append({"code": code, "name": str(candidate.get("name") or "").strip(), "source_bucket": source_bucket})
            return
        working_rows.append(_build_candidate_row(candidate, kind_row))
        seen_codes.add(code)
        if source_bucket == "selected":
            selected_added_codes.append(code)
        else:
            reserve_added_codes.append(code)

    for candidate in selected_candidates:
        try_add(candidate, source_bucket="selected")

    for candidate in reserve_candidates:
        if len(working_rows) >= TARGET_TOTAL_COUNT:
            break
        try_add(candidate, source_bucket="reserve")

    working_rows.sort(key=lambda item: str(item.get("code") or ""))

    payload = {
        "schema_version": 1,
        "selection_policy": candidate_payload.get("selection_policy"),
        "target_total_count": TARGET_TOTAL_COUNT,
        "manual_core_count": len(manual_rows),
        "selected_candidate_count": len(selected_candidates),
        "reserve_candidate_count": len(reserve_candidates),
        "items": working_rows,
    }
    report = {
        "schema_version": 1,
        "target_total_count": TARGET_TOTAL_COUNT,
        "actual_total_count": len(working_rows),
        "manual_core_count": len(manual_rows),
        "selected_added_count": len(selected_added_codes),
        "reserve_added_count": len(reserve_added_codes),
        "missing_kind_count": len(missing_kind_codes),
        "missing_kind_codes": missing_kind_codes[:100],
        "ok": len(working_rows) == TARGET_TOTAL_COUNT,
    }
    return payload, report


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a 2000-row working manual universe by merging the 1142 core with frozen additional candidates.")
    parser.add_argument("--manual", default=str(MANUAL_UNIVERSE_PATH))
    parser.add_argument("--candidates", default=str(CANDIDATE_PATH))
    parser.add_argument("--kind", default=str(KIND_CORP_LIST_PATH))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument("--report-output", default=str(DEFAULT_REPORT_PATH))
    args = parser.parse_args()

    payload, report = build_working_universe(
        manual_path=Path(args.manual),
        candidate_path=Path(args.candidates),
        kind_path=Path(args.kind),
    )
    _write_json(Path(args.output), payload)
    _write_json(Path(args.report_output), report)
    print(json.dumps({"output": args.output, "report_output": args.report_output, **report}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
