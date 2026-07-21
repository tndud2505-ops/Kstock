from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from universe_kr_template import GROUP_LABELS

from scripts.build_manual_universe_2000_candidates import _classify_candidate_listing_type, _is_common_equity_candidate


DEFAULT_INPUT_PATH = ROOT / "data" / "manual_universe_kr_2000_working.json"
EXPECTED_TOTAL_COUNT = 2000
ALLOWED_GROUP_KEYS = {str(key).strip() for key in GROUP_LABELS.keys() if str(key).strip()}


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _as_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        items = payload.get("items")
        if isinstance(items, list):
            return [item for item in items if isinstance(item, dict)]
    return []


def _required_fields_missing(row: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    for field in ("code", "name", "group_key", "industry", "market", "is_etf"):
        value = row.get(field)
        if value is None:
            missing.append(field)
            continue
        if isinstance(value, str) and not value.strip():
            missing.append(field)
    return missing


def validate_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    codes = [str(row.get("code") or "").strip() for row in rows]
    known_names = {str(row.get("name") or "").strip() for row in rows if str(row.get("name") or "").strip()}
    duplicate_codes = sorted(code for code, count in Counter(code for code in codes if code).items() if count > 1)

    invalid_group_keys: list[dict[str, Any]] = []
    excluded_listing_type_rows: list[dict[str, Any]] = []
    missing_required_fields: list[dict[str, Any]] = []
    non_common_equity_rows: list[dict[str, Any]] = []
    true_etf_rows: list[dict[str, Any]] = []

    for row in rows:
        code = str(row.get("code") or "").strip()
        name = str(row.get("name") or "").strip()
        group_key = str(row.get("group_key") or "").strip()

        missing = _required_fields_missing(row)
        if missing:
            missing_required_fields.append({"code": code, "name": name, "missing_fields": missing})

        if group_key and group_key not in ALLOWED_GROUP_KEYS:
            invalid_group_keys.append({"code": code, "name": name, "group_key": group_key})

        listing_type = _classify_candidate_listing_type(code, name, known_names)
        is_common_equity_candidate = listing_type == "common_equity"
        if not is_common_equity_candidate:
            non_common_equity_rows.append(
                {
                    "code": code,
                    "name": name,
                    "listing_type": listing_type,
                }
            )
            if listing_type in {"exchange_traded_product", "preferred_stock", "reit", "spac"}:
                excluded_listing_type_rows.append(
                    {
                        "code": code,
                        "name": name,
                        "listing_type": listing_type,
                    }
                )

        if bool(row.get("is_etf")):
            true_etf_rows.append({"code": code, "name": name})

    ok = (
        len(rows) == EXPECTED_TOTAL_COUNT
        and not duplicate_codes
        and not invalid_group_keys
        and not excluded_listing_type_rows
        and not missing_required_fields
        and not non_common_equity_rows
        and not true_etf_rows
    )

    return {
        "schema_version": 1,
        "expected_total_count": EXPECTED_TOTAL_COUNT,
        "actual_total_count": len(rows),
        "duplicate_codes": duplicate_codes,
        "invalid_group_keys": invalid_group_keys,
        "excluded_listing_type_rows": excluded_listing_type_rows,
        "missing_required_fields": missing_required_fields,
        "non_common_equity_rows": non_common_equity_rows,
        "true_etf_rows": true_etf_rows,
        "ok": ok,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the 2000-row working manual universe contract.")
    parser.add_argument("--input", default=str(DEFAULT_INPUT_PATH))
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    input_path = Path(args.input)
    rows = _as_rows(_load_json(input_path))
    report = validate_rows(rows)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
