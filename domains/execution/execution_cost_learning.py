from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from statistics import median
from typing import Any, Iterable


SCHEMA_VERSION = "execution-cost-report-v1"
DEFAULT_ROUND_TRIP_COST_BPS = 40.0
DEFAULT_PRIOR_SAMPLE_WEIGHT = 20
DEFAULT_MINIMUM_READY_SAMPLES = 20
DEFAULT_MAXIMUM_ORDER_ROWS = 50_000
MAXIMUM_ROUND_TRIP_COST_BPS = 200.0
_OBSERVED_STATUSES = {"FILLED", "PARTIAL"}
_ACTIONS = {"BUY", "SELL"}
_REPORT_KEYS = {
    "schema_version",
    "generated_at",
    "status",
    "sample_count",
    "side_counts",
    "observed_round_trip_cost_bps",
    "effective_round_trip_cost_bps",
    "default_round_trip_cost_bps",
    "prior_sample_weight",
    "minimum_ready_samples",
    "sample_order_fingerprint",
    "evaluation_only",
    "orders_authorized",
    "report_fingerprint",
}


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _finite_positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0.0 else None


def _finite_nonnegative(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0.0 else None


def _sample_from_order(row: dict[str, Any]) -> dict[str, Any] | None:
    action = str(row.get("action") or "").strip().upper()
    status = str(row.get("status") or row.get("normalized_status") or "").strip().upper()
    if action not in _ACTIONS or status not in _OBSERVED_STATUSES:
        return None
    quantity = _finite_positive(row.get("filled_qty"))
    submitted_price = _finite_positive(row.get("submitted_price") or row.get("price"))
    fill_price = _finite_positive(row.get("fill_price") or row.get("average_fill_price"))
    if quantity is None or submitted_price is None or fill_price is None:
        return None
    fees = _finite_nonnegative(row.get("fees")) or 0.0
    adverse_bps = (
        (fill_price / submitted_price - 1.0) * 10_000.0
        if action == "BUY"
        else (submitted_price - fill_price) / submitted_price * 10_000.0
    )
    fee_bps = fees / (fill_price * quantity) * 10_000.0
    one_way_cost_bps = max(0.0, adverse_bps) + fee_bps
    return {
        "order_no": str(row.get("order_no") or row.get("broker_order_no") or "").strip(),
        "action": action,
        "filled_qty": quantity,
        "submitted_price": submitted_price,
        "fill_price": fill_price,
        "fees": fees,
        "filled_at": str(row.get("filled_at") or row.get("ts") or "").strip(),
        "one_way_cost_bps": round(one_way_cost_bps, 6),
    }


def build_execution_cost_report(
    orders: Iterable[dict[str, Any]],
    *,
    generated_at: str,
    default_round_trip_cost_bps: float = DEFAULT_ROUND_TRIP_COST_BPS,
    prior_sample_weight: int = DEFAULT_PRIOR_SAMPLE_WEIGHT,
    minimum_ready_samples: int = DEFAULT_MINIMUM_READY_SAMPLES,
    maximum_order_rows: int = DEFAULT_MAXIMUM_ORDER_ROWS,
) -> dict[str, Any]:
    rows = list(orders)
    if len(rows) > int(maximum_order_rows):
        raise ValueError("execution cost order row cap exceeded")
    try:
        datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("generated_at must be an ISO-8601 timestamp") from exc
    default_cost = _finite_positive(default_round_trip_cost_bps)
    if default_cost is None:
        raise ValueError("default round-trip cost must be positive and finite")
    if int(prior_sample_weight) < 1 or int(minimum_ready_samples) < 1:
        raise ValueError("sample weights must be positive")

    samples = [sample for row in rows if isinstance(row, dict) if (sample := _sample_from_order(row))]
    sample_count = len(samples)
    side_counts = {
        "BUY": sum(1 for row in samples if row["action"] == "BUY"),
        "SELL": sum(1 for row in samples if row["action"] == "SELL"),
    }
    observed = (
        round(2.0 * median(float(row["one_way_cost_bps"]) for row in samples), 6)
        if samples
        else None
    )
    blended = default_cost
    if observed is not None:
        blended = (
            default_cost * int(prior_sample_weight) + observed * sample_count
        ) / (int(prior_sample_weight) + sample_count)
    effective = round(min(MAXIMUM_ROUND_TRIP_COST_BPS, max(default_cost, blended)), 6)
    body: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": str(generated_at),
        "status": (
            "no_evidence"
            if sample_count == 0
            else "ready"
            if sample_count >= int(minimum_ready_samples)
            else "provisional"
        ),
        "sample_count": sample_count,
        "side_counts": side_counts,
        "observed_round_trip_cost_bps": observed,
        "effective_round_trip_cost_bps": effective,
        "default_round_trip_cost_bps": round(default_cost, 6),
        "prior_sample_weight": int(prior_sample_weight),
        "minimum_ready_samples": int(minimum_ready_samples),
        "sample_order_fingerprint": _sha256(samples),
        "evaluation_only": True,
        "orders_authorized": False,
    }
    body["report_fingerprint"] = _sha256(body)
    validate_execution_cost_report(body)
    return body


def validate_execution_cost_report(report: dict[str, Any]) -> None:
    if set(report) != _REPORT_KEYS:
        raise ValueError("execution cost report fields are not exact")
    if report.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("execution cost report schema mismatch")
    fingerprint = str(report.get("report_fingerprint") or "")
    body = dict(report)
    body.pop("report_fingerprint", None)
    if fingerprint != _sha256(body):
        raise ValueError("execution cost report fingerprint mismatch")
    if report.get("evaluation_only") is not True or report.get("orders_authorized") is not False:
        raise ValueError("execution cost report authority mismatch")
    sample_count = report.get("sample_count")
    if not isinstance(sample_count, int) or sample_count < 0:
        raise ValueError("execution cost report sample count is invalid")
    side_counts = report.get("side_counts")
    if not isinstance(side_counts, dict) or set(side_counts) != _ACTIONS:
        raise ValueError("execution cost report side counts are invalid")
    if any(not isinstance(value, int) or value < 0 for value in side_counts.values()):
        raise ValueError("execution cost report side counts are invalid")
    if sum(side_counts.values()) != sample_count:
        raise ValueError("execution cost report side count mismatch")
    minimum_ready = report.get("minimum_ready_samples")
    expected_status = "no_evidence" if sample_count == 0 else "ready" if sample_count >= minimum_ready else "provisional"
    if report.get("status") != expected_status:
        raise ValueError("execution cost report status mismatch")
    default_cost = _finite_positive(report.get("default_round_trip_cost_bps"))
    effective_cost = _finite_positive(report.get("effective_round_trip_cost_bps"))
    if default_cost is None or effective_cost is None or effective_cost < default_cost:
        raise ValueError("execution cost report cannot lower the configured cost floor")
