from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from domains.rs.rs_logic_domain import LaggardConfig, compute_rs_groups
from shared.models import SymbolMeta


RS_WINDOW = 20
CORRELATION_LOOKBACK = 60
ALIGNMENT_LOOKBACK = max(CORRELATION_LOOKBACK, RS_WINDOW + 1) + 5
MIN_GROUP_SIZE = 2
MIN_ALIGNED_ROWS = RS_WINDOW + 2
LEADER_FIELDS = ("leader_code", "leader_name", "leader_rs_value")


@dataclass(frozen=True)
class EnrichmentReport:
    total_rows: int
    total_groups: int
    applicable_rows: int
    populated_rows: int
    populated_groups: int
    inapplicable_groups: int
    missing_chart_count: int
    changed_rows: int
    filled_rs_value_count: int
    filled_rs_gap_count: int
    existing_rs_value_mismatch_count: int
    existing_rs_gap_mismatch_count: int
    repair_derived_rs: bool
    repaired_derived_rows: int
    repaired_dependent_rows: int
    detail_changed_count: int
    uncomputed_derived_rows: int
    configured_score_max: float
    repair_field_mismatch_counts: dict[str, int]
    scan_changed: bool
    manifest_changed: bool


def _json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_bytes(content)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _parse_date(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = f"{raw[:-1]}+00:00"
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        pass
    for pattern in ("%Y%m%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(raw, pattern)
        except ValueError:
            continue
    return None


def _normalise_close_series(chart: dict[str, Any]) -> dict[datetime, float]:
    candles = chart.get("candles")
    if not isinstance(candles, list):
        return {}
    series: dict[datetime, float] = {}
    for candle in candles:
        if not isinstance(candle, dict):
            continue
        date = _parse_date(candle.get("date"))
        try:
            close = abs(float(candle.get("close")))
        except (TypeError, ValueError):
            continue
        if date is None or not math.isfinite(close) or close <= 0:
            continue
        series[date] = close
    return dict(sorted(series.items()))


def _group_leader(
    rows: list[dict[str, Any]],
    load_chart: Callable[[str], dict[str, Any] | None],
) -> tuple[str | None, str | None, float | None, int, dict[str, float]]:
    if len(rows) < MIN_GROUP_SIZE:
        return None, None, None, 0, {}

    merged_dates: set[datetime] | None = None
    series_by_code: dict[str, dict[datetime, float]] = {}
    missing_chart_count = 0
    for row in rows:
        code = str(row.get("code") or "").strip()
        chart = load_chart(code) if code else None
        if not isinstance(chart, dict):
            missing_chart_count += 1
            continue
        series = _normalise_close_series(chart)
        if not series:
            missing_chart_count += 1
            continue
        if merged_dates is None:
            merged_dates = set(series)
            series_by_code[code] = series
            continue
        candidate_dates = merged_dates.intersection(series)
        if candidate_dates:
            merged_dates = candidate_dates
            series_by_code[code] = series

    if not merged_dates:
        return None, None, None, missing_chart_count, {}
    aligned_dates = sorted(merged_dates)[-ALIGNMENT_LOOKBACK:]
    if len(aligned_dates) < MIN_ALIGNED_ROWS:
        return None, None, None, missing_chart_count, {}

    returns: dict[str, float] = {}
    base_date = aligned_dates[-(RS_WINDOW + 1)]
    latest_date = aligned_dates[-1]
    for code, series in series_by_code.items():
        base = series.get(base_date)
        latest = series.get(latest_date)
        if base is None or latest is None or base <= 0:
            continue
        value = (latest / base) - 1.0
        if math.isfinite(value):
            returns[code] = value
    if not returns:
        return None, None, None, missing_chart_count, {}

    leader_code = max(returns, key=lambda code: (returns[code], code))
    leader_row = next(row for row in rows if str(row.get("code") or "").strip() == leader_code)
    leader_name = str(leader_row.get("name") or leader_code).strip() or leader_code
    return leader_code, leader_name, returns[leader_code] * 100.0, missing_chart_count, returns


def _is_close(existing: Any, computed: float) -> bool:
    try:
        value = float(existing)
    except (TypeError, ValueError):
        return False
    # Existing public snapshots round RS gaps to four decimal places. Treat that
    # serialization-only difference as equal while still reporting real drift.
    return math.isfinite(value) and math.isclose(value, computed, rel_tol=1e-9, abs_tol=5.1e-5)


def _canonical_rs_group_key(row: dict[str, Any]) -> str:
    return (
        str(row.get("rs_group_key") or row.get("group_key") or "UNGROUPED").strip()
        or "UNGROUPED"
    )


def enrich_snapshot_payload(
    snapshot: dict[str, Any],
    load_chart: Callable[[str], dict[str, Any] | None],
) -> tuple[dict[str, Any], EnrichmentReport]:
    rows = snapshot.get("rows")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("scan snapshot rows must be a list of objects")
    if any(row.get("rs_scoring_version") for row in rows):
        raise ValueError("legacy RS enrichment cannot modify versioned scores; rebuild with the owning producer")

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[_canonical_rs_group_key(row)].append(row)

    changed_rows = 0
    applicable_rows = 0
    populated_rows = 0
    populated_groups = 0
    missing_chart_count = 0
    filled_rs_value_count = 0
    filled_rs_gap_count = 0
    existing_rs_value_mismatch_count = 0
    existing_rs_gap_mismatch_count = 0
    for group_rows in groups.values():
        leader_code, leader_name, leader_rs_value, missing_count, returns = _group_leader(
            group_rows, load_chart
        )
        missing_chart_count += missing_count
        if leader_code is not None:
            populated_groups += 1
            applicable_rows += len(group_rows)
        for row in group_rows:
            expected = {
                "leader_code": leader_code,
                "leader_name": leader_name,
                "leader_rs_value": leader_rs_value,
            }
            row_changed = any(
                field not in row or row.get(field) != expected[field]
                for field in LEADER_FIELDS
            )
            row.update(expected)
            if leader_code is not None:
                populated_rows += 1
            code = str(row.get("code") or "").strip()
            if leader_rs_value is not None and code in returns:
                computed_rs_value = returns[code] * 100.0
                computed_rs_gap = leader_rs_value - computed_rs_value
                if row.get("rs_value") is None:
                    row["rs_value"] = computed_rs_value
                    filled_rs_value_count += 1
                    row_changed = True
                elif not _is_close(row.get("rs_value"), computed_rs_value):
                    existing_rs_value_mismatch_count += 1
                if row.get("rs_gap") is None:
                    row["rs_gap"] = computed_rs_gap
                    filled_rs_gap_count += 1
                    row_changed = True
                elif not _is_close(row.get("rs_gap"), computed_rs_gap):
                    existing_rs_gap_mismatch_count += 1
            if row_changed:
                changed_rows += 1

    report = EnrichmentReport(
        total_rows=len(rows),
        total_groups=len(groups),
        applicable_rows=applicable_rows,
        populated_rows=populated_rows,
        populated_groups=populated_groups,
        inapplicable_groups=len(groups) - populated_groups,
        missing_chart_count=missing_chart_count,
        changed_rows=changed_rows,
        filled_rs_value_count=filled_rs_value_count,
        filled_rs_gap_count=filled_rs_gap_count,
        existing_rs_value_mismatch_count=existing_rs_value_mismatch_count,
        existing_rs_gap_mismatch_count=existing_rs_gap_mismatch_count,
        repair_derived_rs=False,
        repaired_derived_rows=0,
        repaired_dependent_rows=0,
        detail_changed_count=0,
        uncomputed_derived_rows=0,
        configured_score_max=100.0,
        repair_field_mismatch_counts={},
        scan_changed=changed_rows > 0,
        manifest_changed=False,
    )
    return snapshot, report


def _rs_config(parameter_defaults: dict[str, Any]) -> LaggardConfig:
    rs = parameter_defaults.get("shortterm", {}).get("score", {}).get("rs", {})
    if not isinstance(rs, dict):
        rs = {}

    def number(key: str, fallback: float) -> float:
        try:
            value = float(rs.get(key, fallback))
        except (TypeError, ValueError):
            return fallback
        return value if math.isfinite(value) and value >= 0 else fallback

    return LaggardConfig(
        w_gap=number("gap_weight", 70.0),
        w_sim=number("similarity_weight", 30.0),
        score_max=number("score_max", 100.0),
    )


def _repair_derived_rs(
    snapshot: dict[str, Any],
    load_chart: Callable[[str], dict[str, Any] | None],
    config: LaggardConfig,
) -> tuple[int, int, dict[str, int]]:
    rows = snapshot["rows"]
    price_map: dict[str, pd.DataFrame] = {}
    meta_map: dict[str, SymbolMeta] = {}
    for row in rows:
        code = str(row.get("code") or "").strip()
        if not code:
            continue
        chart = load_chart(code)
        candles = chart.get("candles") if isinstance(chart, dict) else None
        price_map[code] = pd.DataFrame(candles if isinstance(candles, list) else [], columns=None)
        if "date" not in price_map[code].columns:
            price_map[code]["date"] = pd.Series(dtype="object")
        if "close" not in price_map[code].columns:
            price_map[code]["close"] = pd.Series(dtype="float64")
        meta_map[code] = SymbolMeta(
            code=code,
            name=str(row.get("name") or code),
            industry=str(row.get("industry") or "").strip() or None,
            group_key=_canonical_rs_group_key(row),
        )

    computed = {
        item.code: item
        for group in compute_rs_groups(price_map, meta_map, config=config)
        for item in group.items
    }
    repaired_rows = 0
    uncomputed_rows = 0
    mismatch_counts = {
        "leader_code": 0,
        "leader_name": 0,
        "leader_rs_value": 0,
        "rs_value": 0,
        "rs_gap": 0,
        "similarity": 0,
        "rs_score": 0,
    }
    for row in rows:
        code = str(row.get("code") or "").strip()
        item = computed.get(code)
        if item is None:
            uncomputed_rows += 1
            continue
        expected = {
            "leader_code": item.leader_code,
            "leader_name": item.leader_name,
            "leader_rs_value": item.leader_rs_value,
            "rs_value": item.rs_value,
            "rs_gap": item.rs_gap,
            "similarity": item.similarity,
            "rs_score": item.total_score,
        }
        mismatched_fields = [
            field for field, value in expected.items() if row.get(field) != value
        ]
        for field in mismatched_fields:
            mismatch_counts[field] += 1
        if mismatched_fields:
            repaired_rows += 1
            row.update(expected)
    return repaired_rows, uncomputed_rows, mismatch_counts


def _expected_reason(row: dict[str, Any]) -> str:
    parts = [str(row.get("signal_state") or ""), str(row.get("pattern_name") or "")]
    if float(row.get("rs_score") or 0.0):
        parts.append(f"RS 점수 {float(row.get('rs_score') or 0.0):.0f}")
    if row.get("gap20") is not None:
        parts.append(f"gap20 {float(row['gap20']):.1f}")
    if row.get("atr") is not None:
        parts.append(f"ATR {float(row['atr']):.1f}")
    if float(row.get("bullish_score") or 0.0) > 0:
        parts.append(f"B{float(row.get('bullish_score') or 0.0):.0f}")
    if float(row.get("bearish_score") or 0.0) > 0:
        parts.append(f"Be{float(row.get('bearish_score') or 0.0):.0f}")
    if float(row.get("breakdown_score") or 0.0) > 0:
        parts.append(f"Bd{float(row.get('breakdown_score') or 0.0):.0f}")
    if float(row.get("anomaly_risk_penalty") or 0.0) > 0:
        parts.append(f"short/loan risk -{float(row.get('anomaly_risk_penalty') or 0.0):.1f}")
    return " / ".join(parts)


def _repair_dependent_fields(snapshot: dict[str, Any]) -> int:
    metadata = snapshot.get("snapshot")
    weights = metadata.get("weights") if isinstance(metadata, dict) else None
    if not isinstance(weights, dict):
        return 0
    try:
        applied = {field: float(weights[field]) for field in ("rs", "pattern", "quality")}
    except (KeyError, TypeError, ValueError):
        return 0
    weight_total = sum(applied.values())
    if not math.isfinite(weight_total) or weight_total <= 0:
        return 0

    repaired_codes: set[str] = set()
    rows = snapshot["rows"]
    for row in rows:
        anomaly_penalty = max(0.0, min(10.0, float(row.get("anomaly_risk_penalty") or 0.0)))
        expected_total = round(
            max(
                0.0,
                min(
                    100.0,
                    applied["rs"] / weight_total * float(row.get("rs_score") or 0.0)
                    + applied["pattern"] / weight_total * float(row.get("pattern_score") or 0.0)
                    + applied["quality"] / weight_total * float(row.get("quality_score") or 0.0)
                    - anomaly_penalty,
                ),
            ),
            2,
        )
        expected_reason = _expected_reason(row)
        expected_reasons = expected_reason.split(" / ")
        if (
            row.get("total_score") != expected_total
            or row.get("reason") != expected_reason
            or row.get("signal_reasons") != expected_reasons
        ):
            repaired_codes.add(str(row.get("code") or ""))
            row["total_score"] = expected_total
            row["reason"] = expected_reason
            row["signal_reasons"] = expected_reasons

    rows.sort(key=lambda row: float(row.get("total_score") or 0.0), reverse=True)
    for rank, row in enumerate(rows, start=1):
        if row.get("rank") != rank:
            repaired_codes.add(str(row.get("code") or ""))
            row["rank"] = rank
    return len(repaired_codes)


DETAIL_SYNC_FIELDS = (
    "leader_code",
    "leader_name",
    "leader_rs_value",
    "rs_value",
    "rs_gap",
    "similarity",
    "rs_score",
    "total_score",
    "reason",
    "signal_reasons",
    "rank",
)


def _synchronise_detail_payloads(
    data_root: Path,
    rows: list[dict[str, Any]],
) -> tuple[dict[str, bytes], int]:
    changed: dict[str, bytes] = {}
    for row in rows:
        code = str(row.get("code") or "").strip()
        detail_path = data_root / "stocks" / f"{code}.json"
        try:
            detail = json.loads(detail_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(detail, dict):
            continue
        for field in DETAIL_SYNC_FIELDS:
            detail[field] = row.get(field)
        content = _json_bytes(detail)
        if detail_path.read_bytes() != content:
            changed[code] = content
    return changed, len(changed)


def _artifact_descriptor(content: bytes, public_path: str) -> dict[str, Any]:
    return {
        "path": public_path,
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def enrich_public_rs_leader_metadata(
    data_root: Path,
    *,
    write: bool = True,
    repair_derived_rs: bool = False,
) -> EnrichmentReport:
    data_root = data_root.resolve()
    scan_path = data_root / "scan-snapshot.json"
    manifest_path = data_root / "manifest.json"
    snapshot = json.loads(scan_path.read_text(encoding="utf-8"))

    def load_chart(code: str) -> dict[str, Any] | None:
        chart_path = data_root / "stocks" / f"{code}-chart.json"
        try:
            payload = json.loads(chart_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    enriched, report = enrich_snapshot_payload(snapshot, load_chart)
    configured_score_max = 100.0
    repaired_derived_rows = 0
    repaired_dependent_rows = 0
    detail_changed_count = 0
    uncomputed_derived_rows = 0
    repair_field_mismatch_counts: dict[str, int] = {}
    if repair_derived_rs:
        parameter_defaults_path = data_root / "parameter-defaults.json"
        parameter_defaults = json.loads(parameter_defaults_path.read_text(encoding="utf-8"))
        config = _rs_config(parameter_defaults)
        configured_score_max = config.score_max
        (
            repaired_derived_rows,
            uncomputed_derived_rows,
            repair_field_mismatch_counts,
        ) = _repair_derived_rs(enriched, load_chart, config)
        repaired_dependent_rows = _repair_dependent_fields(enriched)
    scan_content = _json_bytes(enriched)
    scan_changed = scan_path.read_bytes() != scan_content
    detail_contents: dict[str, bytes] = {}
    if repair_derived_rs:
        detail_contents, detail_changed_count = _synchronise_detail_payloads(
            data_root, enriched["rows"]
        )

    manifest_changed = False
    manifest: dict[str, Any] | None = None
    manifest_content: bytes | None = None
    try:
        loaded_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        loaded_manifest = None
    if isinstance(loaded_manifest, dict) and isinstance(loaded_manifest.get("artifact_hashes"), dict):
        manifest = loaded_manifest
        expected_descriptor = _artifact_descriptor(scan_content, "data/scan-snapshot.json")
        if manifest["artifact_hashes"].get("data/scan-snapshot.json") != expected_descriptor:
            manifest["artifact_hashes"]["data/scan-snapshot.json"] = expected_descriptor
        if detail_contents and isinstance(manifest.get("stock_exports"), list):
            for export in manifest["stock_exports"]:
                if not isinstance(export, dict):
                    continue
                code = str(export.get("code") or "")
                content = detail_contents.get(code)
                if content is None:
                    continue
                descriptor = _artifact_descriptor(content, f"data/stocks/{code}.json")
                export["detail"] = descriptor["path"]
                export["detail_bytes"] = descriptor["bytes"]
                export["detail_sha256"] = descriptor["sha256"]
        manifest_content = _json_bytes(manifest)
        manifest_changed = manifest_path.read_bytes() != manifest_content

    if write:
        if scan_changed:
            _atomic_write(scan_path, scan_content)
        for code, content in detail_contents.items():
            _atomic_write(data_root / "stocks" / f"{code}.json", content)
        if manifest_changed and manifest_content is not None:
            _atomic_write(manifest_path, manifest_content)

    return EnrichmentReport(
        **{
            **asdict(report),
            "repair_derived_rs": repair_derived_rs,
            "repaired_derived_rows": repaired_derived_rows,
            "repaired_dependent_rows": repaired_dependent_rows,
            "detail_changed_count": detail_changed_count,
            "uncomputed_derived_rows": uncomputed_derived_rows,
            "configured_score_max": configured_score_max,
            "repair_field_mismatch_counts": repair_field_mismatch_counts,
            "scan_changed": scan_changed,
            "manifest_changed": manifest_changed,
        }
    )


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Populate explicit public RS leader metadata from checked-in chart candles."
    )
    parser.add_argument(
        "--data-root",
        type=Path,
        default=Path("public-web/public/data"),
        help="Directory containing scan-snapshot.json, manifest.json, and stocks/*.json.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Do not write; return non-zero if the snapshot or manifest needs enrichment.",
    )
    parser.add_argument(
        "--repair-derived-rs",
        action="store_true",
        help=(
            "Explicitly replace public leader, return, gap, correlation, and RS score fields "
            "with the current backend calculation."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv or sys.argv[1:])
    report = enrich_public_rs_leader_metadata(
        args.data_root,
        write=not args.check,
        repair_derived_rs=args.repair_derived_rs,
    )
    print(json.dumps(asdict(report), ensure_ascii=False, sort_keys=True))
    if args.check and (report.scan_changed or report.manifest_changed):
        return 1
    if report.populated_rows != report.applicable_rows:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
