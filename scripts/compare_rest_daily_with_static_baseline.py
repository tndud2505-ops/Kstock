from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("open", "high", "low", "close", "volume")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare REST daily caches with the existing public static chart baseline."
    )
    parser.add_argument(
        "--scan-snapshot",
        type=Path,
        default=ROOT / "public-web" / "public" / "data" / "scan-snapshot.json",
    )
    parser.add_argument(
        "--static-stock-root",
        type=Path,
        default=ROOT / "public-web" / "public" / "data" / "stocks",
    )
    parser.add_argument("--cache-root", type=Path, default=ROOT / "cache" / "daily")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "tmp" / "rest_vs_static_daily_comparison.json",
    )
    parser.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help="Optional exact-count override; by default the active scan snapshot determines the universe count.",
    )
    parser.add_argument("--minimum-overlap-candles", type=int, default=120)
    parser.add_argument("--absolute-tolerance", type=float, default=0.0)
    parser.add_argument("--max-examples", type=int, default=50)
    parser.add_argument("--require-exact", action="store_true")
    return parser.parse_args()


def _load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_codes(path: Path, expected_count: int | None = None) -> list[str]:
    payload = _load_json(path)
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("Scan snapshot rows are required")
    codes = [str(row.get("code") or "").strip() for row in rows if isinstance(row, dict)]
    if len(codes) != len(set(codes)) or any(
        len(code) != 6 or not code.isdigit() for code in codes
    ):
        raise RuntimeError(
            f"Expected unique six-digit scan codes, got {len(codes)} rows"
        )
    if expected_count is not None and len(codes) != expected_count:
        raise RuntimeError(
            f"Expected {expected_count} active scan codes, got {len(codes)}"
        )
    return codes


def _number(value: Any) -> float | None:
    text = str(value if value is not None else "").strip().replace(",", "")
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _static_rows(path: Path) -> dict[str, dict[str, float | None]]:
    payload = _load_json(path)
    candles = payload.get("candles") if isinstance(payload, dict) else None
    if not isinstance(candles, list):
        raise RuntimeError(f"Static chart candles are required: {path}")
    output: dict[str, dict[str, float | None]] = {}
    for candle in candles:
        if not isinstance(candle, dict):
            continue
        date = str(candle.get("date") or "").strip()
        if len(date) != 8 or not date.isdigit():
            continue
        output[date] = {field: _number(candle.get(field)) for field in FIELDS}
    return output


def _rest_rows(path: Path) -> dict[str, dict[str, float | None]]:
    frame = pd.read_pickle(path)
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise RuntimeError(f"REST daily cache is empty: {path}")
    required = {"date", *FIELDS}
    if not required.issubset(frame.columns):
        missing = sorted(required.difference(frame.columns))
        raise RuntimeError(f"REST daily cache columns are missing: {path} missing={missing}")
    output: dict[str, dict[str, float | None]] = {}
    for row in frame.to_dict(orient="records"):
        date = str(row.get("date") or "").strip()
        if len(date) != 8 or not date.isdigit():
            continue
        output[date] = {field: _number(row.get(field)) for field in FIELDS}
    return output


def compare(
    *,
    codes: list[str],
    static_stock_root: Path,
    cache_root: Path,
    absolute_tolerance: float,
    max_examples: int,
    minimum_overlap_candles: int,
) -> dict[str, Any]:
    missing_static: list[str] = []
    missing_cache: list[str] = []
    zero_overlap: list[str] = []
    static_dates_missing_from_rest: list[str] = []
    latest_date_mismatch: list[str] = []
    below_minimum_overlap: list[str] = []
    symbols_all_exact = 0
    symbols_with_mismatch: set[str] = set()
    overlap_candles = 0
    exact_candles = 0
    compared_values = 0
    matching_values = 0
    mismatch_by_field = {field: 0 for field in FIELDS}
    mismatch_by_date: dict[str, int] = {}
    examples: list[dict[str, Any]] = []
    baseline_latest_dates: list[str] = []
    rest_latest_dates: list[str] = []
    overlap_counts: list[int] = []

    for code in codes:
        static_path = static_stock_root / f"{code}-chart.json"
        cache_path = cache_root / f"{code}.pkl"
        if not static_path.is_file():
            missing_static.append(code)
            continue
        if not cache_path.is_file():
            missing_cache.append(code)
            continue

        static_rows = _static_rows(static_path)
        rest_rows = _rest_rows(cache_path)
        if static_rows:
            baseline_latest_dates.append(max(static_rows))
        if rest_rows:
            rest_latest_dates.append(max(rest_rows))
        overlap = sorted(set(static_rows).intersection(rest_rows))
        if not overlap:
            zero_overlap.append(code)
            continue

        overlap_counts.append(len(overlap))
        if len(overlap) < minimum_overlap_candles:
            below_minimum_overlap.append(code)
        if set(static_rows).difference(rest_rows):
            static_dates_missing_from_rest.append(code)
        if max(static_rows) != max(rest_rows):
            latest_date_mismatch.append(code)

        symbol_exact = True
        for date in overlap:
            overlap_candles += 1
            candle_exact = True
            for field in FIELDS:
                compared_values += 1
                baseline_value = static_rows[date][field]
                rest_value = rest_rows[date][field]
                equal = (
                    baseline_value is not None
                    and rest_value is not None
                    and math.isclose(
                        baseline_value,
                        rest_value,
                        rel_tol=0.0,
                        abs_tol=max(0.0, absolute_tolerance),
                    )
                )
                if equal:
                    matching_values += 1
                    continue
                candle_exact = False
                symbol_exact = False
                mismatch_by_field[field] += 1
                mismatch_by_date[date] = mismatch_by_date.get(date, 0) + 1
                symbols_with_mismatch.add(code)
                if len(examples) < max(0, max_examples):
                    examples.append(
                        {
                            "code": code,
                            "date": date,
                            "field": field,
                            "baseline": baseline_value,
                            "rest": rest_value,
                        }
                    )
            if candle_exact:
                exact_candles += 1
        if symbol_exact:
            symbols_all_exact += 1

    compared_symbols = len(codes) - len(missing_static) - len(missing_cache) - len(zero_overlap)
    return {
        "schema_version": 1,
        "baseline_source": "pre_refresh_public_static_chart",
        "candidate_count": len(codes),
        "compared_symbol_count": compared_symbols,
        "symbols_all_exact": symbols_all_exact,
        "symbols_with_mismatch_count": len(symbols_with_mismatch),
        "missing_static_codes": missing_static,
        "missing_rest_cache_codes": missing_cache,
        "zero_overlap_codes": zero_overlap,
        "static_dates_missing_from_rest_codes": static_dates_missing_from_rest,
        "latest_date_mismatch_codes": latest_date_mismatch,
        "below_minimum_overlap_codes": below_minimum_overlap,
        "required_minimum_overlap_candles": minimum_overlap_candles,
        "minimum_overlap_candle_count": min(overlap_counts) if overlap_counts else 0,
        "maximum_overlap_candle_count": max(overlap_counts) if overlap_counts else 0,
        "overlap_candle_count": overlap_candles,
        "exact_candle_count": exact_candles,
        "candle_exact_ratio": exact_candles / overlap_candles if overlap_candles else 0.0,
        "compared_value_count": compared_values,
        "matching_value_count": matching_values,
        "field_match_ratio": matching_values / compared_values if compared_values else 0.0,
        "mismatch_by_field": mismatch_by_field,
        "mismatch_by_date": dict(sorted(mismatch_by_date.items())),
        "baseline_latest_date_min": min(baseline_latest_dates) if baseline_latest_dates else None,
        "baseline_latest_date_max": max(baseline_latest_dates) if baseline_latest_dates else None,
        "rest_latest_date_min": min(rest_latest_dates) if rest_latest_dates else None,
        "rest_latest_date_max": max(rest_latest_dates) if rest_latest_dates else None,
        "mismatch_examples": examples,
    }


def write_report(path: Path, payload: dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    temporary = target.with_name(f".{target.name}.{hashlib.sha256(encoded).hexdigest()[:12]}.tmp")
    try:
        temporary.write_bytes(encoded)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    args = parse_args()
    codes = load_codes(args.scan_snapshot.resolve(), args.expected_count)
    minimum_overlap = max(1, args.minimum_overlap_candles)
    report = compare(
        codes=codes,
        static_stock_root=args.static_stock_root.resolve(),
        cache_root=args.cache_root.resolve(),
        absolute_tolerance=args.absolute_tolerance,
        max_examples=args.max_examples,
        minimum_overlap_candles=minimum_overlap,
    )
    active_universe_count = len(codes)
    report["active_universe_count"] = active_universe_count
    report["scan_snapshot"] = str(args.scan_snapshot.resolve())
    report["static_stock_root"] = str(args.static_stock_root.resolve())
    report["cache_root"] = str(args.cache_root.resolve())
    write_report(args.output.resolve(), report)
    print(json.dumps(report, ensure_ascii=False))
    if not args.require_exact:
        return 0
    exact = (
        report["compared_symbol_count"] == active_universe_count
        and report["symbols_all_exact"] == active_universe_count
        and report["field_match_ratio"] == 1.0
        and not report["static_dates_missing_from_rest_codes"]
        and not report["latest_date_mismatch_codes"]
        and not report["below_minimum_overlap_codes"]
    )
    return 0 if exact else 1


if __name__ == "__main__":
    sys.exit(main())
