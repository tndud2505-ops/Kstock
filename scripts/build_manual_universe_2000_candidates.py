from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.longterm.taxonomy_audit import PRODUCT_NAME_PATTERNS
from universe_kr_template import ETF_NAME_KEYWORDS


MANUAL_UNIVERSE_PATH = ROOT / "data" / "manual_universe_kr.json"
ALL_STOCKS_PATH = ROOT / "cache" / "all_stocks.json"
PUBLIC_SCAN_PATH = ROOT / "cache" / "public_scan_snapshot.json"
DAILY_CACHE_DIR = ROOT / "cache" / "daily"
DEFAULT_OUTPUT_PATH = ROOT / "data" / "manual_universe_kr_2000_candidates.json"

TARGET_TOTAL_COUNT = 2000
RESERVE_COUNT = 200
AVG_TRADING_VALUE_LOOKBACK = 20
EXTRA_PRODUCT_PREFIXES = (
    "파워 ",
    "마이티 ",
    "HK ",
)
EXTRA_SPAC_KEYWORDS = ("스팩", "SPAC")
EXTRA_REIT_KEYWORDS = ("리츠", "REIT")
EXTRA_PRODUCT_TOKENS = tuple(str(token).upper() for token in PRODUCT_NAME_PATTERNS if str(token).strip())
NON_AMBIGUOUS_PREFERRED_SUFFIX_PATTERN = re.compile(r"(?:우B|1우|2우B|3우B|전환우|우선주)$")


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _as_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("items", "rows", "stocks", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []


def _manual_rows(path: Path) -> list[dict[str, Any]]:
    return _as_rows(_load_json(path))


def _scan_rows(path: Path) -> tuple[list[dict[str, Any]], str]:
    payload = _load_json(path)
    rows = _as_rows(payload)
    scanned_at = str(payload.get("scanned_at") or "").strip() if isinstance(payload, dict) else ""
    return rows, scanned_at


def _normalized_code(value: Any) -> str:
    return str(value or "").strip().upper()


def _normalized_name(value: Any) -> str:
    return str(value or "").strip()


def _is_exchange_traded_product_name(name: str) -> bool:
    text = str(name or "").strip()
    upper = str(name or "").strip().upper()
    return (
        any(token in upper for token in ETF_NAME_KEYWORDS)
        or any(token in upper for token in EXTRA_PRODUCT_TOKENS)
        or any(text.startswith(prefix) for prefix in EXTRA_PRODUCT_PREFIXES)
    )


def _classify_candidate_listing_type(code: str, name: str, known_names: set[str] | None = None) -> str:
    text = str(name or "").strip()
    upper = text.upper()
    if len(code) != 6 or not code.isdigit():
        return "exchange_traded_product"
    if NON_AMBIGUOUS_PREFERRED_SUFFIX_PATTERN.search(text):
        return "preferred_stock"
    if known_names and text.endswith("우") and text[:-1].strip() in known_names:
        return "preferred_stock"
    if _is_exchange_traded_product_name(text):
        return "exchange_traded_product"
    if any(token in text for token in EXTRA_SPAC_KEYWORDS if not token.isascii()):
        return "spac"
    if any(token in upper for token in EXTRA_SPAC_KEYWORDS if token.isascii()):
        return "spac"
    if any(token in text for token in EXTRA_REIT_KEYWORDS if not token.isascii()):
        return "reit"
    if any(token in upper for token in EXTRA_REIT_KEYWORDS if token.isascii()):
        return "reit"
    return "common_equity"


def _is_common_equity_candidate(code: str, name: str) -> bool:
    return _classify_candidate_listing_type(code, name) == "common_equity"


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _daily_value_column(frame: pd.DataFrame) -> str | None:
    for column in frame.columns:
        if "거래대금" in str(column):
            return str(column)
    return None


def _daily_date_column(frame: pd.DataFrame) -> str | None:
    for column in frame.columns:
        if "일자" in str(column):
            return str(column)
    return None


def _avg_recent_trading_value(cache_dir: Path, code: str, lookback: int = AVG_TRADING_VALUE_LOOKBACK) -> float:
    path = cache_dir / f"{code}.pkl"
    if not path.is_file():
        return 0.0
    try:
        frame = pd.read_pickle(path)
    except Exception:
        return 0.0
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return 0.0

    value_col = _daily_value_column(frame)
    if value_col is None:
        return 0.0

    working = frame.copy()
    date_col = _daily_date_column(working)
    if date_col is not None:
        working[date_col] = working[date_col].astype(str)
        working = working.sort_values(by=date_col, ascending=False)

    series = working[value_col].astype(str).str.replace(",", "", regex=False).head(max(1, int(lookback)))
    values: list[float] = []
    for raw in series:
        try:
            values.append(float(raw))
        except (TypeError, ValueError):
            continue
    return round(sum(values) / len(values), 4) if values else 0.0


def _scan_index(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        _normalized_code(row.get("code")): row
        for row in rows
        if _normalized_code(row.get("code"))
    }


def _build_ranked_candidates(
    *,
    manual_rows: list[dict[str, Any]],
    all_rows: list[dict[str, Any]],
    scan_rows: list[dict[str, Any]],
    daily_cache_dir: Path,
) -> list[dict[str, Any]]:
    manual_codes = {_normalized_code(row.get("code")) for row in manual_rows if _normalized_code(row.get("code"))}
    scan_by_code = _scan_index(scan_rows)
    known_names = {_normalized_name(row.get("name")) for row in all_rows if _normalized_name(row.get("name"))}

    ranked_items: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for row in all_rows:
        code = _normalized_code(row.get("code"))
        name = _normalized_name(row.get("name"))
        if not code or not name or code in seen_codes or code in manual_codes:
            continue
        seen_codes.add(code)
        if _classify_candidate_listing_type(code, name, known_names) != "common_equity":
            continue

        scan_row = scan_by_code.get(code, {})
        avg_trading_value = _avg_recent_trading_value(daily_cache_dir, code)
        ranked_items.append(
            {
                "code": code,
                "name": name,
                "listing_type": "common_equity",
                "candidate_source": "public_scan" if scan_row else "all_stocks_only",
                "recent_scan_included": bool(scan_row),
                "recent_scan_group": str(scan_row.get("group") or "").strip() if scan_row else "",
                "recent_scan_signal_state": str(scan_row.get("signal_state") or "").strip() if scan_row else "",
                "recent_scan_total_score": round(_safe_float(scan_row.get("total_score")), 4) if scan_row else 0.0,
                "recent_scan_rs_score": round(_safe_float(scan_row.get("rs_score")), 4) if scan_row else 0.0,
                "recent_scan_quality_score": round(_safe_float(scan_row.get("quality_score")), 4) if scan_row else 0.0,
                "avg_trading_value_20d": avg_trading_value,
            }
        )

    ranked_items.sort(
        key=lambda item: (
            0 if item["recent_scan_included"] else 1,
            -_safe_float(item.get("recent_scan_total_score")),
            -_safe_float(item.get("recent_scan_rs_score")),
            -_safe_float(item.get("avg_trading_value_20d")),
            str(item.get("code") or ""),
        )
    )
    for index, item in enumerate(ranked_items, start=1):
        item["selection_rank"] = index
    return ranked_items


def build_candidates(
    *,
    manual_path: Path = MANUAL_UNIVERSE_PATH,
    all_stocks_path: Path = ALL_STOCKS_PATH,
    public_scan_path: Path = PUBLIC_SCAN_PATH,
    daily_cache_dir: Path = DAILY_CACHE_DIR,
    reserve_count: int = RESERVE_COUNT,
) -> dict[str, Any]:
    manual_rows = _manual_rows(manual_path)
    all_rows = _as_rows(_load_json(all_stocks_path))
    scan_rows, scanned_at = _scan_rows(public_scan_path)
    ranked_items = _build_ranked_candidates(
        manual_rows=manual_rows,
        all_rows=all_rows,
        scan_rows=scan_rows,
        daily_cache_dir=daily_cache_dir,
    )

    manual_core_count = len(manual_rows)
    target_additional_count = max(0, TARGET_TOTAL_COUNT - manual_core_count)
    selected_items = ranked_items[:target_additional_count]
    reserve_items = ranked_items[target_additional_count : target_additional_count + max(0, int(reserve_count))]

    if len(selected_items) != target_additional_count:
        raise RuntimeError(
            f"Unable to build enough common-equity candidates. "
            f"needed={target_additional_count} built={len(selected_items)}"
        )

    return {
        "schema_version": 1,
        "selection_policy": "manual_1142_plus_858_common_equity_only",
        "selection_priority": [
            "recent_scan_inclusion",
            "recent_scan_total_score",
            "recent_scan_rs_score",
            "avg_trading_value_20d",
        ],
        "excluded_listing_types": [
            "exchange_traded_product",
            "preferred_stock",
            "reit",
            "spac",
        ],
        "manual_core_count": manual_core_count,
        "target_additional_count": target_additional_count,
        "target_total_count": TARGET_TOTAL_COUNT,
        "public_scan_scanned_at": scanned_at or None,
        "all_stock_pool_count": len(all_rows),
        "public_scan_pool_count": len(scan_rows),
        "eligible_ranked_count": len(ranked_items),
        "items": selected_items,
        "reserve_items": reserve_items,
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze additional common-equity candidates for the 2000-row manual universe expansion.")
    parser.add_argument("--manual", default=str(MANUAL_UNIVERSE_PATH))
    parser.add_argument("--all-stocks", default=str(ALL_STOCKS_PATH))
    parser.add_argument("--public-scan", default=str(PUBLIC_SCAN_PATH))
    parser.add_argument("--daily-cache-dir", default=str(DAILY_CACHE_DIR))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument("--reserve-count", type=int, default=RESERVE_COUNT)
    args = parser.parse_args()

    payload = build_candidates(
        manual_path=Path(args.manual),
        all_stocks_path=Path(args.all_stocks),
        public_scan_path=Path(args.public_scan),
        daily_cache_dir=Path(args.daily_cache_dir),
        reserve_count=max(0, int(args.reserve_count)),
    )
    output_path = Path(args.output)
    _write_json(output_path, payload)

    print(
        json.dumps(
            {
                "output": str(output_path),
                "manual_core_count": payload["manual_core_count"],
                "target_additional_count": payload["target_additional_count"],
                "selected_count": len(payload["items"]),
                "reserve_count": len(payload["reserve_items"]),
                "eligible_ranked_count": payload["eligible_ranked_count"],
                "public_scan_scanned_at": payload["public_scan_scanned_at"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
