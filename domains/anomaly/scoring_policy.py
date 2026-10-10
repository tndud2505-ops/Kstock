from __future__ import annotations

import json
import math
import hashlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from domains.anomaly.rest_snapshot_application import (
    validate_anomaly_scoring_snapshot,
    validate_anomaly_summary,
)


KST = timezone(timedelta(hours=9))
ANOMALY_RISK_SCORING_VERSION = "short-value-loan-composite-risk-v3"
DEFAULT_ANOMALY_SUMMARY_PATH = Path("cache/public_anomaly_summary.json")
DEFAULT_ANOMALY_SCORING_PATH = Path("cache/anomaly_scoring_latest.json")
MAX_ANOMALY_AGE_DAYS = 7
DEFAULT_ANOMALY_RISK_WEIGHTS = {
    "max_penalty": 10.0,
}
SHORT_FLOW_WINDOW_WEIGHTS = {
    "short_today": 50.0,
    "short_5d": 30.0,
    "short_20d": 20.0,
}
SHORT_FLOW_WEIGHT = 85.0
LOAN_BALANCE_WEIGHT = 15.0
SHORT_RATIO_FLOW_WEIGHT = 70.0
SHORT_VALUE_RATIO_WEIGHT = 15.0
SHORT_VALUE_SPIKE_WEIGHT = 15.0
ANOMALY_COMPOSITE_WEIGHT_TOTAL = 100.0
DEFAULT_ANOMALY_SCORE_PARAMETERS = {
    "short_window_weights": SHORT_FLOW_WINDOW_WEIGHTS,
    "composite_weights": {
        "short_flow": SHORT_FLOW_WEIGHT,
        "loan_balance": LOAN_BALANCE_WEIGHT,
    },
    "short_evidence_weights": {
        "volume_ratio_flow": SHORT_RATIO_FLOW_WEIGHT,
        "trade_value_ratio": SHORT_VALUE_RATIO_WEIGHT,
        "trade_value_spike": SHORT_VALUE_SPIKE_WEIGHT,
    },
    "short_ratio_risk_start_pct": 10.0,
    "short_ratio_risk_full_pct": 40.0,
    "short_value_ratio_risk_start_pct": 10.0,
    "short_value_ratio_risk_full_pct": 40.0,
    "short_value_multiple_risk_start": 2.0,
    "short_value_multiple_risk_full": 6.0,
    "loan_change_risk_start_pct": 10.0,
    "loan_change_risk_full_pct": 50.0,
    "loan_requires_short_confirmation": True,
    "net_short_balance_enabled": False,
}


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _normalize_code(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text.startswith("A") and len(text) >= 7:
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


def _parse_date(value: Any) -> date | None:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(value)))


def _linear_risk_score(
    value: Any,
    *,
    start: float,
    full: float,
) -> float:
    parsed = _number(value)
    if parsed is None:
        return 0.0
    if full <= start:
        raise ValueError("risk conversion full point must exceed start point.")
    return round(_clamp((parsed - start) / (full - start) * 100.0), 2)


def _short_risk_score(
    short_trade_ratio: Any,
    *,
    start: float = 10.0,
    full: float = 40.0,
) -> float:
    return _linear_risk_score(short_trade_ratio, start=start, full=full)


def _loan_risk_score(
    loan_change_5d_pct: Any,
    *,
    start: float = 10.0,
    full: float = 50.0,
) -> float:
    return _linear_risk_score(loan_change_5d_pct, start=start, full=full)


def normalize_anomaly_score_parameters(value: Any | None) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    default = DEFAULT_ANOMALY_SCORE_PARAMETERS
    raw_windows = (
        raw.get("short_window_weights")
        if isinstance(raw.get("short_window_weights"), dict)
        else default["short_window_weights"]
    )
    window_aliases = {
        "short_today": ("short_today", "today"),
        "short_5d": ("short_5d", "five_day"),
        "short_20d": ("short_20d", "twenty_day"),
    }
    windows = {
        key: float(
            _number(
                next(
                    (
                        raw_windows[alias]
                        for alias in aliases
                        if alias in raw_windows
                    ),
                    None,
                )
            )
            or 0.0
        )
        for key, aliases in window_aliases.items()
    }
    if any(weight < 0.0 for weight in windows.values()) or not math.isclose(
        sum(windows.values()),
        100.0,
        abs_tol=0.001,
    ):
        raise ValueError(
            "anomaly short window weights must be non-negative and sum to 100."
        )
    raw_composite = (
        raw.get("composite_weights")
        if isinstance(raw.get("composite_weights"), dict)
        else default["composite_weights"]
    )
    composite = {
        key: float(_number(raw_composite.get(key)) or 0.0)
        for key in ("short_flow", "loan_balance")
    }
    if any(weight < 0.0 for weight in composite.values()) or not math.isclose(
        sum(composite.values()),
        100.0,
        abs_tol=0.001,
    ):
        raise ValueError(
            "anomaly composite weights must be non-negative and sum to 100."
        )
    raw_evidence = (
        raw.get("short_evidence_weights")
        if isinstance(raw.get("short_evidence_weights"), dict)
        else default["short_evidence_weights"]
    )
    evidence_aliases = {
        "volume_ratio_flow": ("volume_ratio_flow", "ratio_flow", "volume_flow"),
        "trade_value_ratio": ("trade_value_ratio", "value_ratio"),
        "trade_value_spike": ("trade_value_spike", "value_spike"),
    }
    evidence = {
        key: float(
            _number(
                next(
                    (
                        raw_evidence[alias]
                        for alias in aliases
                        if alias in raw_evidence
                    ),
                    None,
                )
            )
            or 0.0
        )
        for key, aliases in evidence_aliases.items()
    }
    if any(weight < 0.0 for weight in evidence.values()) or not math.isclose(
        sum(evidence.values()),
        100.0,
        abs_tol=0.001,
    ):
        raise ValueError(
            "anomaly short evidence weights must be non-negative and sum to 100."
        )
    result = {
        "short_window_weights": windows,
        "composite_weights": composite,
        "short_evidence_weights": evidence,
        "short_ratio_risk_start_pct": float(
            _number(
                raw.get(
                    "short_ratio_risk_start_pct",
                    default["short_ratio_risk_start_pct"],
                )
            )
            or 0.0
        ),
        "short_ratio_risk_full_pct": float(
            _number(
                raw.get(
                    "short_ratio_risk_full_pct",
                    default["short_ratio_risk_full_pct"],
                )
            )
            or 0.0
        ),
        "short_value_ratio_risk_start_pct": float(
            _number(
                raw.get(
                    "short_value_ratio_risk_start_pct",
                    default["short_value_ratio_risk_start_pct"],
                )
            )
            or 0.0
        ),
        "short_value_ratio_risk_full_pct": float(
            _number(
                raw.get(
                    "short_value_ratio_risk_full_pct",
                    default["short_value_ratio_risk_full_pct"],
                )
            )
            or 0.0
        ),
        "short_value_multiple_risk_start": float(
            _number(
                raw.get(
                    "short_value_multiple_risk_start",
                    default["short_value_multiple_risk_start"],
                )
            )
            or 0.0
        ),
        "short_value_multiple_risk_full": float(
            _number(
                raw.get(
                    "short_value_multiple_risk_full",
                    default["short_value_multiple_risk_full"],
                )
            )
            or 0.0
        ),
        "loan_change_risk_start_pct": float(
            _number(
                raw.get(
                    "loan_change_risk_start_pct",
                    default["loan_change_risk_start_pct"],
                )
            )
            or 0.0
        ),
        "loan_change_risk_full_pct": float(
            _number(
                raw.get(
                    "loan_change_risk_full_pct",
                    default["loan_change_risk_full_pct"],
                )
            )
            or 0.0
        ),
        "loan_requires_short_confirmation": bool(
            raw.get(
                "loan_requires_short_confirmation",
                default["loan_requires_short_confirmation"],
            )
        ),
        "net_short_balance_enabled": bool(
            raw.get(
                "net_short_balance_enabled",
                default["net_short_balance_enabled"],
            )
        ),
    }
    if result["net_short_balance_enabled"]:
        raise ValueError("net short balance scoring must remain disabled.")
    if not result["loan_requires_short_confirmation"]:
        raise ValueError("loan balance must require short-flow confirmation.")
    if (
        result["short_ratio_risk_full_pct"]
        <= result["short_ratio_risk_start_pct"]
        or result["short_value_ratio_risk_full_pct"]
        <= result["short_value_ratio_risk_start_pct"]
        or result["short_value_multiple_risk_full"]
        <= result["short_value_multiple_risk_start"]
        or result["loan_change_risk_full_pct"]
        <= result["loan_change_risk_start_pct"]
    ):
        raise ValueError("risk conversion full point must exceed start point.")
    return result


def normalize_anomaly_risk_weights(value: Any | None) -> dict[str, float]:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValueError("anomaly_risk_weights must be an object.")
    internal_policy_keys = {
        "max_penalty",
        "short_window_weights",
        "composite_weights",
        "short_evidence_weights",
        "short_ratio_risk_start_pct",
        "short_ratio_risk_full_pct",
        "short_value_ratio_risk_start_pct",
        "short_value_ratio_risk_full_pct",
        "short_value_multiple_risk_start",
        "short_value_multiple_risk_full",
        "loan_change_risk_start_pct",
        "loan_change_risk_full_pct",
        "loan_requires_short_confirmation",
        "net_short_balance_enabled",
        "direct_sell_enabled",
    }
    unsupported = set(value) - internal_policy_keys
    if unsupported:
        raise ValueError(
            "anomaly_risk_weights supports only max_penalty; unsupported="
            + ",".join(sorted(str(key) for key in unsupported))
        )
    parsed = _number(value.get("max_penalty", DEFAULT_ANOMALY_RISK_WEIGHTS["max_penalty"]))
    if parsed is None:
        raise ValueError("anomaly_risk_weights.max_penalty must be a number.")
    if parsed < 0.0 or parsed > 10.0:
        raise ValueError("anomaly_risk_weights.max_penalty must be between 0 and 10.")
    return {"max_penalty": round(parsed, 4)}


def compute_anomaly_risk_score(
    *,
    short_trade_ratio: Any,
    short_trade_ratio_5d: Any = None,
    short_trade_ratio_20d: Any = None,
    short_trade_value_ratio: Any = None,
    short_trade_value_40d_multiple: Any = None,
    loan_change_5d_pct: Any = None,
    risk_policy_version: Any = ANOMALY_RISK_SCORING_VERSION,
    parameters: Any | None = None,
) -> dict[str, Any]:
    profile = normalize_anomaly_score_parameters(parameters)
    source_policy_version = str(risk_policy_version or "").strip()
    if source_policy_version != ANOMALY_RISK_SCORING_VERSION:
        profile = {
            **profile,
            "short_evidence_weights": {
                "volume_ratio_flow": 100.0,
                "trade_value_ratio": 0.0,
                "trade_value_spike": 0.0,
            },
        }
    short_start = profile["short_ratio_risk_start_pct"]
    short_full = profile["short_ratio_risk_full_pct"]
    value_ratio_start = profile["short_value_ratio_risk_start_pct"]
    value_ratio_full = profile["short_value_ratio_risk_full_pct"]
    value_start = profile["short_value_multiple_risk_start"]
    value_full = profile["short_value_multiple_risk_full"]
    loan_start = profile["loan_change_risk_start_pct"]
    loan_full = profile["loan_change_risk_full_pct"]
    short_window_weights = profile["short_window_weights"]
    short_evidence_weights = profile["short_evidence_weights"]
    composite_weights = profile["composite_weights"]
    short_today = (
        _short_risk_score(
            short_trade_ratio,
            start=short_start,
            full=short_full,
        )
        if _number(short_trade_ratio) is not None
        else None
    )
    short_5d = (
        _short_risk_score(
            short_trade_ratio_5d,
            start=short_start,
            full=short_full,
        )
        if _number(short_trade_ratio_5d) is not None
        else None
    )
    short_20d = (
        _short_risk_score(
            short_trade_ratio_20d,
            start=short_start,
            full=short_full,
        )
        if _number(short_trade_ratio_20d) is not None
        else None
    )
    short_value_spike = (
        _linear_risk_score(
            short_trade_value_40d_multiple,
            start=value_start,
            full=value_full,
        )
        if _number(short_trade_value_40d_multiple) is not None
        else None
    )
    short_value_ratio = (
        _linear_risk_score(
            short_trade_value_ratio,
            start=value_ratio_start,
            full=value_ratio_full,
        )
        if _number(short_trade_value_ratio) is not None
        else None
    )
    loan_balance = (
        _loan_risk_score(
            loan_change_5d_pct,
            start=loan_start,
            full=loan_full,
        )
        if _number(loan_change_5d_pct) is not None
        else None
    )

    short_window_scores = {
        "short_today": short_today,
        "short_5d": short_5d,
        "short_20d": short_20d,
    }
    observed_short_weight = sum(
        short_window_weights[key]
        for key, score in short_window_scores.items()
        if score is not None
    )
    short_flow = (
        round(
            _clamp(
                sum(
                    float(score) * short_window_weights[key]
                    for key, score in short_window_scores.items()
                    if score is not None
                )
                / 100.0
            ),
            2,
        )
        if short_today is not None and observed_short_weight > 0.0
        else None
    )
    short_evidence_scores = {
        "volume_ratio_flow": short_flow,
        "trade_value_ratio": short_value_ratio,
        "trade_value_spike": short_value_spike,
    }
    observed_short_evidence_weight = sum(
        short_evidence_weights[key]
        for key, score in short_evidence_scores.items()
        if score is not None
    )
    short_activity = (
        round(
            _clamp(
                sum(
                    float(score) * short_evidence_weights[key]
                    for key, score in short_evidence_scores.items()
                    if score is not None
                )
                / 100.0
            ),
            2,
        )
        if short_flow is not None and observed_short_evidence_weight > 0.0
        else None
    )
    short_confirmation = float(short_activity or 0.0)
    if loan_balance is not None:
        loan_balance = round(loan_balance * (short_confirmation / 100.0), 2)
    component_scores: dict[str, float | None] = {
        "short_flow": short_activity,
        "loan_balance": loan_balance,
    }
    component_weight_by_name = {
        "short_flow": round(composite_weights["short_flow"], 4),
        "loan_balance": round(composite_weights["loan_balance"], 4),
    }
    observed_components = [
        key for key, score in component_scores.items() if score is not None
    ]
    missing_components = [
        key for key, score in component_scores.items() if score is None
    ]
    short_evidence_coverage = (
        (
            observed_short_weight
            / 100.0
            * short_evidence_weights["volume_ratio_flow"]
        )
        + (
            short_evidence_weights["trade_value_ratio"]
            if short_value_ratio is not None
            else 0.0
        )
        + (
            short_evidence_weights["trade_value_spike"]
            if short_value_spike is not None
            else 0.0
        )
    ) / 100.0
    raw_observed_weight = (
        short_evidence_coverage
        * component_weight_by_name["short_flow"]
    ) + (
        component_weight_by_name["loan_balance"]
        if loan_balance is not None
        else 0.0
    )
    coverage_ratio = round(
        raw_observed_weight / ANOMALY_COMPOSITE_WEIGHT_TOTAL,
        4,
    )

    if short_activity is None:
        risk_score: float | None = None
    else:
        weighted_score = sum(
            float(component_scores[key] or 0.0) * component_weight_by_name[key]
            for key in component_scores
        )
        risk_score = round(_clamp(weighted_score / 100.0), 2)

    if risk_score is None:
        confidence = "insufficient"
    elif coverage_ratio >= 0.85:
        confidence = "high"
    elif coverage_ratio >= 0.60:
        confidence = "partial"
    else:
        confidence = "low"
    return {
        "anomaly_risk_score": risk_score,
        "anomaly_risk_penalty_base": round(float(risk_score or 0.0) / 10.0, 2),
        "anomaly_risk_coverage_ratio": coverage_ratio,
        "anomaly_risk_confidence": confidence,
        "anomaly_component_scores": component_scores,
        "anomaly_component_weights": component_weight_by_name,
        "anomaly_short_window_weights": {
            key: round(weight, 4)
            for key, weight in short_window_weights.items()
        },
        "anomaly_short_evidence_scores": short_evidence_scores,
        "anomaly_short_evidence_weights": {
            key: round(weight, 4)
            for key, weight in short_evidence_weights.items()
        },
        "anomaly_observed_short_evidence": [
            key for key, score in short_evidence_scores.items() if score is not None
        ],
        "anomaly_missing_short_evidence": [
            key for key, score in short_evidence_scores.items() if score is None
        ],
        "anomaly_observed_short_windows": [
            key for key, score in short_window_scores.items() if score is not None
        ],
        "anomaly_missing_short_windows": [
            key for key, score in short_window_scores.items() if score is None
        ],
        "anomaly_observed_components": observed_components,
        "anomaly_missing_components": missing_components,
    }


def apply_anomaly_risk_penalty_cap(
    base_penalty: Any,
    *,
    weights: Any | None = None,
) -> float:
    normalized = normalize_anomaly_risk_weights(weights)
    penalty = max(0.0, float(_number(base_penalty) or 0.0))
    return round(_clamp(penalty, high=normalized["max_penalty"]), 2)


def compute_anomaly_risk_penalty(
    short_risk_score: Any = None,
    loan_risk_score: Any = None,
    *,
    anomaly_risk_score: Any = None,
    weights: Any | None = None,
    horizon: str = "shortterm",
) -> float:
    normalized = normalize_anomaly_risk_weights(weights)
    composite_score = _number(anomaly_risk_score)
    if composite_score is not None:
        return round(
            _clamp(
                _clamp(composite_score) / 100.0 * normalized["max_penalty"],
                high=normalized["max_penalty"],
            ),
            2,
        )
    short_score = _clamp(float(_number(short_risk_score) or 0.0))
    loan_score = _clamp(float(_number(loan_risk_score) or 0.0))
    legacy_risk_score = (
        max(short_score, loan_score) * 0.8
        + min(short_score, loan_score) * 0.2
    )
    return round(
        _clamp(
            legacy_risk_score / 100.0 * normalized["max_penalty"],
            high=normalized["max_penalty"],
        ),
        2,
    )


def _validated_snapshot(
    payload: dict[str, Any],
    *,
    expected_codes: set[str],
    today: date,
) -> dict[str, Any] | None:
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict):
        return None
    if str(snapshot.get("freshness_status") or "").strip().lower() != "fresh":
        return None
    if int(snapshot.get("universe_count") or 0) != len(expected_codes):
        return None
    scoring_rows = payload.get("rows")
    if isinstance(scoring_rows, list):
        try:
            validate_anomaly_scoring_snapshot(payload, expected_codes=expected_codes)
        except ValueError:
            return None
        row_codes = [
            _normalize_code(row.get("code"))
            for row in scoring_rows
            if isinstance(row, dict)
        ]
        if len(row_codes) != len(scoring_rows) or set(row_codes) != expected_codes:
            return None
        expected_fingerprint = hashlib.sha256(
            "\n".join(sorted(expected_codes)).encode("ascii")
        ).hexdigest()
        if str(snapshot.get("universe_fingerprint") or "") != expected_fingerprint:
            return None
    else:
        calculation_version = str(snapshot.get("calculation_version") or "").strip()
        if calculation_version:
            try:
                validate_anomaly_summary(
                    payload,
                    expected_universe_count=len(expected_codes),
                )
            except ValueError:
                return None
    # Partial short-sale observations do not invalidate the other verified rows.
    # Missing components stay null; provenance, membership and freshness above
    # remain admission checks rather than a percentage-coverage gate.
    as_of_date = _parse_date(snapshot.get("as_of_date"))
    if as_of_date is None:
        return None
    age_days = (today - as_of_date).days
    if age_days < 0 or age_days > MAX_ANOMALY_AGE_DAYS:
        return None
    validated_snapshot = dict(snapshot)
    validated_snapshot["_risk_policy_metadata_trusted"] = bool(
        str(snapshot.get("calculation_version") or "").strip()
    )
    return validated_snapshot


def build_anomaly_risk_by_code(
    payload: dict[str, Any],
    *,
    expected_codes: Iterable[str],
    today: date | None = None,
    weights: Any | None = None,
    score_parameters: Any | None = None,
    horizon: str = "shortterm",
) -> dict[str, dict[str, Any]]:
    code_set = {
        code
        for raw_code in expected_codes
        if (code := _normalize_code(raw_code))
    }
    if not code_set:
        return {}
    observed_date = today or datetime.now(KST).date()
    snapshot = _validated_snapshot(payload, expected_codes=code_set, today=observed_date)
    if snapshot is None:
        return {}

    combined: dict[str, dict[str, Any]] = {}
    scoring_rows = payload.get("rows")
    if isinstance(scoring_rows, list):
        for item in scoring_rows:
            if not isinstance(item, dict):
                continue
            code = _normalize_code(item.get("code"))
            if code not in code_set:
                continue
            combined[code] = {
                "risk_policy_version": item.get("risk_policy_version"),
                "short_trade_ratio": _number(item.get("short_trade_ratio")),
                "short_trade_ratio_5d": _number(item.get("short_trade_ratio_5d")),
                "short_trade_ratio_20d": _number(item.get("short_trade_ratio_20d")),
                "short_trade_qty": _number(item.get("short_trade_qty")),
                "short_trade_qty_5d": _number(item.get("short_trade_qty_5d")),
                "short_trade_qty_20d": _number(item.get("short_trade_qty_20d")),
                "short_trade_value_krw": _number(item.get("short_trade_value_krw")),
                "short_trade_value_ratio": _number(item.get("short_trade_value_ratio")),
                "short_trade_value_40d_avg_krw": _number(item.get("short_trade_value_40d_avg_krw")),
                "short_trade_value_40d_multiple": _number(item.get("short_trade_value_40d_multiple")),
                "short_avg_price_krw": _number(item.get("short_avg_price_krw")),
                "net_short_balance_ratio": _number(item.get("net_short_balance_ratio")),
                "net_short_balance_change_5d_pct": _number(item.get("net_short_balance_change_5d_pct")),
                "net_short_as_of_date": item.get("net_short_as_of_date"),
                "loan_balance": _number(item.get("loan_balance")),
                "loan_change_5d_pct": _number(item.get("loan_change_5d_pct")),
                "short_component_status": item.get("short_component_status"),
                "net_short_component_status": item.get("net_short_component_status"),
                "loan_component_status": item.get("loan_component_status"),
            }
    else:
        for item in payload.get("short_pressure") or []:
            if not isinstance(item, dict):
                continue
            code = _normalize_code(item.get("code"))
            if code not in code_set:
                continue
            combined.setdefault(code, {}).update(
                {
                    "risk_policy_version": item.get("risk_policy_version"),
                    "short_trade_ratio": _number(item.get("short_trade_ratio")),
                    "short_trade_ratio_5d": _number(item.get("short_trade_ratio_5d")),
                    "short_trade_ratio_20d": _number(item.get("short_trade_ratio_20d")),
                    "short_trade_qty": _number(item.get("short_trade_qty")),
                    "short_trade_qty_5d": _number(item.get("short_trade_qty_5d")),
                    "short_trade_qty_20d": _number(item.get("short_trade_qty_20d")),
                    "short_trade_value_krw": _number(item.get("short_trade_value_krw")),
                    "short_trade_value_ratio": _number(item.get("short_trade_value_ratio")),
                    "short_trade_value_40d_avg_krw": _number(item.get("short_trade_value_40d_avg_krw")),
                    "short_trade_value_40d_multiple": _number(item.get("short_trade_value_40d_multiple")),
                    "short_avg_price_krw": _number(item.get("short_avg_price_krw")),
                    "net_short_balance_ratio": _number(item.get("net_short_balance_ratio")),
                    "net_short_balance_change_5d_pct": _number(item.get("net_short_balance_change_5d_pct")),
                    "net_short_as_of_date": item.get("net_short_as_of_date"),
                }
            )
        for item in payload.get("loan_pressure") or []:
            if not isinstance(item, dict):
                continue
            code = _normalize_code(item.get("code"))
            if code not in code_set:
                continue
            combined.setdefault(code, {}).update(
                {
                    "loan_balance": _number(item.get("loan_balance")),
                    "loan_change_5d_pct": _number(item.get("loan_change_5d_pct")),
                }
            )

    result: dict[str, dict[str, Any]] = {}
    for code, metrics in combined.items():
        raw_source_policy_version = str(metrics.get("risk_policy_version") or "").strip()
        metadata_trusted = bool(snapshot.get("_risk_policy_metadata_trusted"))
        source_policy_version = (
            raw_source_policy_version
            if metadata_trusted
            else ""
        )
        if not metadata_trusted:
            for untrusted_field in (
                "short_trade_value_krw",
                "short_trade_value_ratio",
                "short_trade_value_40d_avg_krw",
                "short_trade_value_40d_multiple",
                "short_avg_price_krw",
                "net_short_balance_ratio",
                "net_short_balance_change_5d_pct",
                "net_short_as_of_date",
            ):
                metrics[untrusted_field] = None
            metrics["net_short_component_status"] = "not_collected"
        short_score = _short_risk_score(metrics.get("short_trade_ratio"))
        loan_score = _loan_risk_score(metrics.get("loan_change_5d_pct"))
        integrated = compute_anomaly_risk_score(
            short_trade_ratio=metrics.get("short_trade_ratio"),
            short_trade_ratio_5d=metrics.get("short_trade_ratio_5d"),
            short_trade_ratio_20d=metrics.get("short_trade_ratio_20d"),
            short_trade_value_ratio=metrics.get("short_trade_value_ratio"),
            short_trade_value_40d_multiple=metrics.get("short_trade_value_40d_multiple"),
            loan_change_5d_pct=metrics.get("loan_change_5d_pct"),
            risk_policy_version=source_policy_version,
            parameters=score_parameters,
        )
        is_integrated = source_policy_version in {
            ANOMALY_RISK_SCORING_VERSION,
            "short-loan-composite-risk-v2",
            "short-flow-risk-score-v3",
        } or not metadata_trusted
        integrated_components = (
            integrated.get("anomaly_component_scores")
            if isinstance(integrated.get("anomaly_component_scores"), dict)
            else {}
        )
        confirmed_loan_score = float(
            _number(integrated_components.get("loan_balance")) or 0.0
        )
        flags: list[str] = []
        if float(_number(integrated_components.get("short_flow")) or 0.0) > 0.0:
            flags.append("short_sale_pressure")
        if (
            float(_short_risk_score(metrics.get("short_trade_ratio_5d")) or 0.0) > 0.0
            or float(_short_risk_score(metrics.get("short_trade_ratio_20d")) or 0.0) > 0.0
        ):
            flags.append("persistent_short_sale_pressure")
        value_score = integrated.get("anomaly_short_evidence_scores")
        if (
            isinstance(value_score, dict)
            and float(_number(value_score.get("trade_value_ratio")) or 0.0) > 0.0
        ):
            flags.append("short_trade_value_ratio_pressure")
        if (
            isinstance(value_score, dict)
            and float(_number(value_score.get("trade_value_spike")) or 0.0) > 0.0
        ):
            flags.append("short_trade_value_spike")
        if confirmed_loan_score > 0.0:
            flags.append("loan_balance_pressure")
        if is_integrated:
            penalty = compute_anomaly_risk_penalty(
                anomaly_risk_score=integrated.get("anomaly_risk_score"),
                weights=weights,
                horizon=horizon,
            )
        else:
            legacy_risk_score = round(
                max(short_score, loan_score) * 0.8
                + min(short_score, loan_score) * 0.2,
                2,
            )
            integrated["anomaly_risk_score"] = legacy_risk_score
            integrated["anomaly_risk_penalty_base"] = round(legacy_risk_score / 10.0, 2)
            integrated["anomaly_risk_confidence"] = "legacy"
            penalty = compute_anomaly_risk_penalty(
                anomaly_risk_score=legacy_risk_score,
                weights=weights,
            )
        if penalty <= 0 and (
            not is_integrated or integrated.get("anomaly_risk_score") is None
        ):
            continue
        result[code] = {
            "short_sale_risk_score": short_score,
            "loan_risk_score": confirmed_loan_score,
            **integrated,
            "anomaly_risk_penalty": penalty,
            "anomaly_risk_flags": flags,
            "short_trade_ratio": metrics.get("short_trade_ratio"),
            "short_trade_ratio_5d": metrics.get("short_trade_ratio_5d"),
            "short_trade_ratio_20d": metrics.get("short_trade_ratio_20d"),
            "short_trade_qty": metrics.get("short_trade_qty"),
            "short_trade_qty_5d": metrics.get("short_trade_qty_5d"),
            "short_trade_qty_20d": metrics.get("short_trade_qty_20d"),
            "short_trade_value_krw": metrics.get("short_trade_value_krw"),
            "short_trade_value_ratio": metrics.get("short_trade_value_ratio"),
            "short_trade_value_40d_avg_krw": metrics.get("short_trade_value_40d_avg_krw"),
            "short_trade_value_40d_multiple": metrics.get("short_trade_value_40d_multiple"),
            "short_avg_price_krw": metrics.get("short_avg_price_krw"),
            "net_short_balance_ratio": metrics.get("net_short_balance_ratio"),
            "net_short_balance_change_5d_pct": metrics.get("net_short_balance_change_5d_pct"),
            "net_short_as_of_date": metrics.get("net_short_as_of_date"),
            "loan_balance": metrics.get("loan_balance"),
            "loan_change_5d_pct": metrics.get("loan_change_5d_pct"),
            "anomaly_as_of_date": snapshot.get("as_of_date"),
            "anomaly_risk_scoring_version": (
                source_policy_version or "short-loan-risk-overlay-v2"
            ),
            "anomaly_source_risk_policy_version": raw_source_policy_version or None,
            "risk_policy_version": (
                source_policy_version or "short-loan-risk-overlay-v2"
            ),
            "short_component_status": metrics.get("short_component_status"),
            "net_short_component_status": metrics.get("net_short_component_status"),
            "loan_component_status": metrics.get("loan_component_status"),
        }
    return result


def load_anomaly_risk_by_code(
    *,
    expected_codes: Iterable[str],
    path: str | Path = DEFAULT_ANOMALY_SCORING_PATH,
    today: date | None = None,
    weights: Any | None = None,
    score_parameters: Any | None = None,
    horizon: str = "shortterm",
) -> dict[str, dict[str, Any]]:
    target = Path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return build_anomaly_risk_by_code(
        payload,
        expected_codes=expected_codes,
        today=today,
        weights=weights,
        score_parameters=score_parameters,
        horizon=horizon,
    )
