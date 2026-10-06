from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping
from shared.analysis.chart_factors import SCORE_MODEL_VERSION

from domains.anomaly.scoring_policy import (
    normalize_anomaly_risk_weights,
    normalize_anomaly_score_parameters,
)


DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[2]
    / "config"
    / "premarket_parameter_policy.json"
)
LEGACY_REGIME_STRENGTH = {
    "risk_off": 0.0,
    "defensive": 25.0,
    "neutral": 50.0,
    "good": 100.0,
}


def _finite_number(value: Any, *, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a number.") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be finite.")
    return parsed


def _ratio(value: Any, *, field: str) -> float:
    parsed = _finite_number(value, field=field)
    if parsed < 0.0 or parsed > 1.0:
        raise ValueError(f"{field} must be between 0 and 1.")
    return round(parsed, 6)


def _normalize_score_weights(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        raise ValueError("candidate_score_weights must be an object.")
    required = ("lead_lag", "chart_type", "trend_structure", "quality")
    if set(value) != set(required):
        raise ValueError(
            "candidate_score_weights must use lead_lag, chart_type, "
            "trend_structure, and quality only."
        )
    normalized = {
        key: _finite_number(value.get(key), field=f"candidate_score_weights.{key}")
        for key in required
    }
    if any(number < 0.0 or number > 100.0 for number in normalized.values()):
        raise ValueError("candidate_score_weights values must be between 0 and 100.")
    if not math.isclose(sum(normalized.values()), 100.0, abs_tol=0.001):
        raise ValueError("candidate_score_weights must sum to 100.")
    return {key: round(number, 4) for key, number in normalized.items()}


def _sum_to_100(value: Any, *, field: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object.")
    numeric = [
        _finite_number(number, field=f"{field}.{key}")
        for key, number in value.items()
        if key not in {"sum", "constraint"}
    ]
    if not numeric or not math.isclose(sum(numeric), 100.0, abs_tol=0.001):
        raise ValueError(f"{field} must sum to 100.")


def _validate_curve(value: Any) -> list[dict[str, float]]:
    if not isinstance(value, list) or len(value) < 2:
        raise ValueError("allocation.curve must contain at least two points.")
    normalized: list[dict[str, float]] = []
    last_strength = -1.0
    last_target = -1.0
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"allocation.curve[{index}] must be an object.")
        strength = _finite_number(
            item.get("strength"),
            field=f"allocation.curve[{index}].strength",
        )
        if strength < 0.0 or strength > 100.0 or strength <= last_strength:
            raise ValueError("allocation curve strengths must increase from 0 to 100.")
        target = _ratio(
            item.get("target_exposure_ratio"),
            field=f"allocation.curve[{index}].target_exposure_ratio",
        )
        ceiling = _ratio(
            item.get("ceiling_ratio"),
            field=f"allocation.curve[{index}].ceiling_ratio",
        )
        if target < last_target:
            raise ValueError("allocation curve target exposure must be monotonic.")
        if target > ceiling:
            raise ValueError("allocation curve target cannot exceed ceiling.")
        normalized.append(
            {
                "strength": round(strength, 4),
                "target_exposure_ratio": target,
                "ceiling_ratio": ceiling,
                "shortterm_share_ratio": _ratio(
                    item.get("shortterm_share_ratio"),
                    field=f"allocation.curve[{index}].shortterm_share_ratio",
                ),
                "daily_hard_buy_ratio": _ratio(
                    item.get("daily_hard_buy_ratio"),
                    field=f"allocation.curve[{index}].daily_hard_buy_ratio",
                ),
                "rolling_5_buy_ratio": _ratio(
                    item.get("rolling_5_buy_ratio"),
                    field=f"allocation.curve[{index}].rolling_5_buy_ratio",
                ),
                "rolling_20_buy_ratio": _ratio(
                    item.get("rolling_20_buy_ratio"),
                    field=f"allocation.curve[{index}].rolling_20_buy_ratio",
                ),
            }
        )
        last_strength = strength
        last_target = target
    if normalized[0]["strength"] != 0.0 or normalized[-1]["strength"] != 100.0:
        raise ValueError("allocation curve strengths must increase from 0 to 100.")
    return normalized


def _normalize_market_strength_weights(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        raise ValueError("allocation market-strength weights must be an object.")
    fields = (
        "market_risk_weight",
        "breadth_weakness_weight",
        "context_weakness_weight",
    )
    normalized = {
        field: _finite_number(
            value.get(field),
            field=f"allocation.market_strength.weights.{field}",
        )
        for field in fields
    }
    if any(weight < 20.0 or weight > 60.0 for weight in normalized.values()):
        raise ValueError(
            "allocation market-strength weights must stay inside 20..60."
        )
    if not math.isclose(sum(normalized.values()), 100.0, abs_tol=0.001):
        raise ValueError("allocation market-strength weights must sum to 100.")
    return {field: round(weight, 6) for field, weight in normalized.items()}


def normalize_allocation_parameters(value: Any) -> dict[str, Any]:
    """Normalize the shared, weekly-searchable allocation subprofile."""

    if not isinstance(value, dict):
        raise ValueError("allocation_parameters must be an object.")
    ramp_sessions = int(
        _finite_number(
            value.get("ramp_sessions"),
            field="allocation_parameters.ramp_sessions",
        )
    )
    if ramp_sessions not in {20, 40, 60, 80}:
        raise ValueError(
            "allocation_parameters.ramp_sessions must be 20, 40, 60, or 80."
        )
    return {
        "market_strength_weights": _normalize_market_strength_weights(
            value.get("market_strength_weights")
        ),
        "curve": _validate_curve(value.get("curve")),
        "ramp_sessions": ramp_sessions,
    }


def _payload_fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _normalize_daily_overlay_parameters(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or int(value.get("schema_version") or 0) != 1:
        raise ValueError("daily overlay parameters schema_version must be 1.")
    shortterm = value.get("shortterm")
    longterm = value.get("longterm")
    if not isinstance(shortterm, dict) or not isinstance(longterm, dict):
        raise ValueError("daily overlay shortterm and longterm groups are required.")

    score = shortterm.get("minimum_total_score")
    counts = shortterm.get("new_buy_count")
    entry = longterm.get("entry_score")
    if not all(isinstance(item, dict) for item in (score, counts, entry)):
        raise ValueError("daily overlay score and count groups are required.")

    neutral = _finite_number(
        score.get("neutral_market_strength"),
        field="daily_overlay.shortterm.minimum_total_score.neutral_market_strength",
    )
    absolute_min = _finite_number(
        score.get("absolute_min"),
        field="daily_overlay.shortterm.minimum_total_score.absolute_min",
    )
    absolute_max = _finite_number(
        score.get("absolute_max"),
        field="daily_overlay.shortterm.minimum_total_score.absolute_max",
    )
    score_deviation = _finite_number(
        score.get("maximum_anchor_deviation"),
        field="daily_overlay.shortterm.minimum_total_score.maximum_anchor_deviation",
    )
    score_relaxation = _finite_number(
        score.get("maximum_daily_relaxation"),
        field="daily_overlay.shortterm.minimum_total_score.maximum_daily_relaxation",
    )
    if not 0.0 < neutral < 100.0:
        raise ValueError("daily overlay neutral market strength must be between 0 and 100.")
    if not 50.0 <= absolute_min <= absolute_max <= 70.0:
        raise ValueError("daily overlay short-term score bounds must stay inside 50..70.")
    if not 0.0 <= score_deviation <= 2.0:
        raise ValueError("daily overlay short-term anchor deviation cannot exceed 2.")
    if not 0.0 < score_relaxation <= 1.0:
        raise ValueError("daily overlay short-term daily relaxation cannot exceed 1.")

    zero_strength = _finite_number(
        counts.get("zero_count_market_strength"),
        field="daily_overlay.shortterm.new_buy_count.zero_count_market_strength",
    )
    anchor_strength = _finite_number(
        counts.get("anchor_market_strength"),
        field="daily_overlay.shortterm.new_buy_count.anchor_market_strength",
    )
    maximum_multiplier = _finite_number(
        counts.get("maximum_multiplier"),
        field="daily_overlay.shortterm.new_buy_count.maximum_multiplier",
    )
    maximum_daily_increase = int(
        _finite_number(
            counts.get("maximum_daily_increase"),
            field="daily_overlay.shortterm.new_buy_count.maximum_daily_increase",
        )
    )
    if not 0.0 <= zero_strength < anchor_strength <= 100.0:
        raise ValueError("daily overlay new-buy strength anchors are invalid.")
    if not 1.0 <= maximum_multiplier <= 2.0:
        raise ValueError("daily overlay new-buy multiplier must stay inside 1..2.")
    if not 0 <= maximum_daily_increase <= 1:
        raise ValueError("daily overlay new-buy daily increase cannot exceed 1.")

    long_neutral = _finite_number(
        entry.get("neutral_market_strength"),
        field="daily_overlay.longterm.entry_score.neutral_market_strength",
    )
    long_deviation = _finite_number(
        entry.get("maximum_anchor_deviation"),
        field="daily_overlay.longterm.entry_score.maximum_anchor_deviation",
    )
    long_relaxation = _finite_number(
        entry.get("maximum_daily_relaxation"),
        field="daily_overlay.longterm.entry_score.maximum_daily_relaxation",
    )
    entry_fields = [str(item) for item in list(entry.get("fields") or [])]
    protected_fields = [
        str(item) for item in list(longterm.get("protected_fields") or [])
    ]
    if not 0.0 < long_neutral < 100.0:
        raise ValueError("daily overlay long-term neutral strength is invalid.")
    if not 0.0 <= long_deviation <= 1.0:
        raise ValueError("daily overlay long-term anchor deviation cannot exceed 1.")
    if not 0.0 < long_relaxation <= 0.5:
        raise ValueError("daily overlay long-term daily relaxation cannot exceed 0.5.")
    if entry_fields != ["minimum_score", "watch_score", "core_score", "add_score"]:
        raise ValueError("daily overlay may change only long-term entry/add thresholds.")
    if protected_fields != ["hold_score", "trim_score", "exit_score"]:
        raise ValueError("daily overlay must protect long-term hold/trim/exit thresholds.")

    return {
        "schema_version": 1,
        "shortterm": {
            "minimum_total_score": {
                "neutral_market_strength": round(neutral, 4),
                "absolute_min": round(absolute_min, 4),
                "absolute_max": round(absolute_max, 4),
                "maximum_anchor_deviation": round(score_deviation, 4),
                "maximum_daily_relaxation": round(score_relaxation, 4),
            },
            "new_buy_count": {
                "zero_count_market_strength": round(zero_strength, 4),
                "anchor_market_strength": round(anchor_strength, 4),
                "maximum_multiplier": round(maximum_multiplier, 4),
                "maximum_daily_increase": maximum_daily_increase,
            },
        },
        "longterm": {
            "entry_score": {
                "neutral_market_strength": round(long_neutral, 4),
                "maximum_anchor_deviation": round(long_deviation, 4),
                "maximum_daily_relaxation": round(long_relaxation, 4),
                "fields": entry_fields,
            },
            "protected_fields": protected_fields,
        },
    }


def normalize_daily_overlay_parameters(value: Any) -> dict[str, Any]:
    return _normalize_daily_overlay_parameters(value)


def shortterm_buy_count_limits(
    *,
    market_strength: float,
    neutral_market_strength: float,
    strong_market_strength: float,
    maximum_multiplier: float,
    maximum_positions: int,
    base_daily_limit: int,
    base_cycle_limit: int,
    daily_buy_limits: Mapping[str, int] | None = None,
) -> tuple[int, int]:
    """Resolve daily BUY capacity separately from concurrent position capacity."""

    strength = max(0.0, min(100.0, float(market_strength)))
    neutral = max(0.0, min(100.0, float(neutral_market_strength)))
    strong = max(neutral, min(100.0, float(strong_market_strength)))
    positions = max(0, int(maximum_positions))
    daily_anchor = max(0, int(base_daily_limit))
    cycle_anchor = max(0, int(base_cycle_limit))
    if daily_buy_limits is not None:
        # Operator capacity is not learned sizing or a concurrent-position cap.
        daily = (
            0 if strength < neutral
            else int(daily_buy_limits["neutral"]) if strength < strong
            else int(daily_buy_limits["strong"])
        )
        return daily, min(daily, cycle_anchor)
    if strength < neutral:
        daily = 0
    elif strength < strong:
        daily = daily_anchor
    else:
        daily = int(
            math.floor(daily_anchor * float(maximum_multiplier) + 1e-9)
        )
    daily = min(positions, daily)
    return daily, min(daily, cycle_anchor)


def load_premarket_parameter_config_from_payload(
    payload: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Premarket parameter config must be an object.")
    normalized = deepcopy(payload)
    if int(normalized.get("schema_version") or 0) != 3:
        raise ValueError("Premarket parameter config schema_version must be 3.")
    if normalized.get("score_model_version") != SCORE_MODEL_VERSION:
        raise ValueError("Premarket score model version is invalid.")
    if str(normalized.get("mode") or "") != "automatic":
        raise ValueError("Premarket parameter config mode must remain automatic.")
    reference_equity = _finite_number(
        normalized.get("reference_equity_krw"),
        field="reference_equity_krw",
    )
    if reference_equity <= 0.0:
        raise ValueError("reference_equity_krw must be positive.")
    normalized["reference_equity_krw"] = round(reference_equity, 4)

    shortterm = normalized.get("shortterm")
    longterm = normalized.get("longterm")
    anomaly = normalized.get("anomaly")
    allocation = normalized.get("allocation")
    evaluation = normalized.get("evaluation")
    daily_overlay = normalized.get("daily_overlay")
    if not all(
        isinstance(value, dict)
        for value in (
            shortterm,
            longterm,
            anomaly,
            allocation,
            evaluation,
            daily_overlay,
        )
    ):
        raise ValueError(
            "All shortterm, longterm, anomaly, allocation, daily_overlay, "
            "and evaluation groups are required."
        )

    if int(daily_overlay.get("schema_version") or 0) != 1:
        raise ValueError("daily_overlay.schema_version must be 1.")
    daily_buy_limits = daily_overlay.get("daily_buy_limits", {"neutral": 1, "strong": 2})
    if not isinstance(daily_buy_limits, dict):
        raise ValueError("daily_overlay.daily_buy_limits must be an object.")
    daily_counts = {}
    for band in ("neutral", "strong"):
        value = _finite_number(daily_buy_limits.get(band), field=f"daily_buy_limits.{band}")
        if isinstance(daily_buy_limits.get(band), bool) or value != int(value):
            raise ValueError("Daily BUY limits must be integer counts.")
        daily_counts[band] = int(value)
    if not 0 <= daily_counts["neutral"] <= daily_counts["strong"] <= 8:
        raise ValueError("Daily BUY limits must satisfy 0 <= neutral <= strong <= 8.")
    normalized["daily_overlay"]["daily_buy_limits"] = daily_counts
    if not isinstance(daily_overlay.get("weekly_search_enabled"), bool):
        raise ValueError("daily overlay weekly_search_enabled must be boolean.")
    weekly_contract = daily_overlay.get("weekly_profile_contract")
    if not isinstance(weekly_contract, dict) or weekly_contract != {
        "lane_field": "daily_overlay_parameters",
        "requires_matching_lane_payloads": True,
        "requires_validated_lane_profile_fingerprints": True,
    }:
        raise ValueError("daily overlay weekly profile contract is invalid.")
    normalized["daily_overlay"]["defaults"] = (
        _normalize_daily_overlay_parameters(
            {
                "schema_version": daily_overlay["schema_version"],
                **deepcopy(daily_overlay.get("defaults") or {}),
            }
        )
    )
    overlay_search = daily_overlay.get("search")
    if not isinstance(overlay_search, dict):
        raise ValueError("daily_overlay.search must be an object.")
    overlay_search_bounds = {
        "shortterm_score_anchor_deviation": (0.0, 2.0, 0.0),
        "shortterm_score_daily_relaxation": (0.01, 1.0, 1.0),
        "shortterm_new_buy_anchor_strength": (50.0, 100.0, 80.0),
        "shortterm_new_buy_maximum_multiplier": (1.0, 2.0, 2.0),
        "longterm_entry_anchor_deviation": (0.0, 1.0, 1.0),
        "longterm_entry_daily_relaxation": (0.01, 0.5, 0.5),
    }
    for name, (minimum, maximum, default) in overlay_search_bounds.items():
        spec = overlay_search.get(name)
        values = list(spec.get("values") or []) if isinstance(spec, dict) else []
        parsed = [
            _finite_number(item, field=f"daily_overlay.search.{name}.values")
            for item in values
        ]
        if (
            not parsed
            or default not in parsed
            or any(item < minimum or item > maximum for item in parsed)
        ):
            raise ValueError(f"daily_overlay.search.{name} values are invalid.")
        normalized["daily_overlay"]["search"][name]["values"] = sorted(
            {round(item, 6) for item in parsed}
        )

    final_defaults = shortterm["scoring"]["final"]["defaults"]
    normalized["shortterm"]["scoring"]["final"]["defaults"] = (
        _normalize_score_weights(final_defaults)
    )
    final_search = shortterm["scoring"]["final"].get("search")
    expected_search = {
        "lead_lag": (30.0, 55.0),
        "chart_type": (5.0, 25.0),
        "trend_structure": (20.0, 45.0),
        "quality": (10.0, 25.0),
    }
    if not isinstance(final_search, dict) or int(final_search.get("sum") or 0) != 100:
        raise ValueError("shortterm.scoring.final.search is invalid.")
    for key, (minimum, maximum) in expected_search.items():
        spec = final_search.get(key)
        if not isinstance(spec, dict):
            raise ValueError(f"shortterm.scoring.final.search.{key} is missing.")
        if (
            _finite_number(spec.get("min"), field=f"final.search.{key}.min") != minimum
            or _finite_number(spec.get("max"), field=f"final.search.{key}.max") != maximum
            or _finite_number(spec.get("step"), field=f"final.search.{key}.step") != 5.0
        ):
            raise ValueError(f"shortterm.scoring.final.search.{key} bounds are invalid.")
    _sum_to_100(
        shortterm["scoring"]["pattern"]["defaults"]["component_weights"],
        field="shortterm.scoring.pattern.defaults.component_weights",
    )
    _sum_to_100(
        shortterm["scoring"]["quality"]["defaults"]["component_weights"],
        field="shortterm.scoring.quality.defaults.component_weights",
    )
    chart_type = shortterm["scoring"].get("chart_type")
    trend_structure = shortterm["scoring"].get("trend_structure")
    if not isinstance(chart_type, dict) or not isinstance(trend_structure, dict):
        raise ValueError("chart_type and trend_structure scoring groups are required.")
    chart_defaults = chart_type.get("defaults")
    trend_defaults = trend_structure.get("defaults")
    if not isinstance(chart_defaults, dict) or not isinstance(trend_defaults, dict):
        raise ValueError("chart_type and trend_structure defaults are required.")
    type_scores = chart_defaults.get("type_scores")
    if not isinstance(type_scores, dict) or set(type_scores) != {
        "TIGHT_BASE", "BREAKOUT_READY", "EARLY_TURN", "UP_CHANNEL",
        "WEAK_MIXED", "EXTENDED", "NONE",
    }:
        raise ValueError("chart_type type_scores are incomplete.")
    if any(
        not 0.0 <= _finite_number(value, field=f"chart_type.{key}") <= 100.0
        for key, value in type_scores.items()
    ):
        raise ValueError("chart_type scores must stay inside 0..100.")
    trend_components = trend_defaults.get("component_weights")
    if not isinstance(trend_components, dict) or set(trend_components) != {
        "slope20", "slope60", "gap20", "gap60", "pullback", "rebound",
    }:
        raise ValueError("trend_structure component weights are incomplete.")
    if any(
        _finite_number(value, field=f"trend_structure.{key}") < 0.0
        for key, value in trend_components.items()
    ):
        raise ValueError("trend_structure component weights must be non-negative.")
    normalized_anomaly_parameters = normalize_anomaly_score_parameters(
        anomaly["defaults"]
    )
    anomaly_defaults = normalized["anomaly"]["defaults"]
    _sum_to_100(
        normalized_anomaly_parameters["short_window_weights"],
        field="anomaly.defaults.short_window_weights",
    )
    _sum_to_100(
        normalized_anomaly_parameters["composite_weights"],
        field="anomaly.defaults.composite_weights",
    )
    _sum_to_100(
        normalized_anomaly_parameters["short_evidence_weights"],
        field="anomaly.defaults.short_evidence_weights",
    )
    if bool(normalized_anomaly_parameters.get("net_short_balance_enabled")):
        raise ValueError("anomaly net short balance must remain disabled.")
    if not bool(
        normalized_anomaly_parameters.get("loan_requires_short_confirmation")
    ):
        raise ValueError("anomaly loan balance must require short confirmation.")
    if bool(anomaly_defaults.get("direct_sell_enabled")):
        raise ValueError("anomaly direct sell must remain disabled.")
    normalized["anomaly"]["defaults"]["max_penalty"] = (
        normalize_anomaly_risk_weights(anomaly_defaults)["max_penalty"]
    )
    anomaly_execution = anomaly.get("execution")
    if not isinstance(anomaly_execution, dict):
        raise ValueError("anomaly.execution must be an object.")
    execution_mode = str(anomaly_execution.get("mode") or "").strip().lower()
    if execution_mode not in {"shadow", "active"}:
        raise ValueError("anomaly.execution.mode must be shadow or active.")
    live_max_penalty = normalize_anomaly_risk_weights(
        {"max_penalty": anomaly_execution.get("live_max_penalty")}
    )["max_penalty"]
    if execution_mode == "shadow" and live_max_penalty != 0.0:
        raise ValueError("anomaly shadow mode requires live_max_penalty=0.")
    if anomaly_execution.get("activation_requires_separate_change") is not True:
        raise ValueError("anomaly live activation must require a separate change.")
    normalized["anomaly"]["execution"] = {
        "mode": execution_mode,
        "live_max_penalty": live_max_penalty,
        "activation_requires_separate_change": True,
    }

    market_strength_config = allocation.get("market_strength")
    if not isinstance(market_strength_config, dict):
        raise ValueError("allocation.market_strength must be an object.")
    normalized["allocation"]["market_strength"]["defaults"] = (
        _normalize_market_strength_weights(
            market_strength_config.get("defaults")
        )
    )
    normalized["allocation"]["curve"] = _validate_curve(allocation.get("curve"))
    allocation_search = allocation.get("search")
    if not isinstance(allocation_search, dict):
        raise ValueError("allocation.search must be an object.")
    allocation_search_bounds = {
        "target_exposure_scale": (0.75, 1.25, 1.0),
        "buy_pace_scale": (0.5, 1.5, 1.0),
        "shortterm_share_shift": (-0.1, 0.1, 0.0),
    }
    for name, (minimum, maximum, neutral) in allocation_search_bounds.items():
        spec = allocation_search.get(name)
        values = list(spec.get("values") or []) if isinstance(spec, dict) else []
        parsed = [
            _finite_number(item, field=f"allocation.search.{name}.values")
            for item in values
        ]
        if (
            not parsed
            or neutral not in parsed
            or any(item < minimum or item > maximum for item in parsed)
        ):
            raise ValueError(f"allocation.search.{name} values are invalid.")
        normalized["allocation"]["search"][name]["values"] = sorted(
            {round(item, 6) for item in parsed}
        )
    ramp = allocation.get("ramp")
    if not isinstance(ramp, dict):
        raise ValueError("allocation.ramp must be an object.")
    candidates = sorted(
        {
            int(_finite_number(item, field="allocation.ramp.candidate_sessions"))
            for item in list(ramp.get("candidate_sessions") or [])
        }
    )
    if candidates != [20, 40, 60, 80]:
        raise ValueError("allocation ramp candidates must be 20, 40, 60, and 80.")
    default_sessions = int(
        _finite_number(
            ramp.get("default_sessions"),
            field="allocation.ramp.default_sessions",
        )
    )
    if default_sessions not in candidates:
        raise ValueError("allocation ramp default must be a candidate session value.")
    normalized["allocation"]["ramp"]["default_sessions"] = default_sessions
    normalized["allocation"]["ramp"]["candidate_sessions"] = candidates
    if bool(ramp.get("target_is_mandatory")):
        raise ValueError("allocation target must not be mandatory.")
    if bool(ramp.get("forced_sell_to_target")):
        raise ValueError("allocation target must not force sells.")

    safety = normalized.get("safety")
    if not isinstance(safety, dict):
        raise ValueError("safety group is required.")
    premarket = normalized.get("premarket")
    if not isinstance(premarket, dict):
        raise ValueError("premarket group is required.")
    for field in (
        "automatic_validation",
        "automatic_runtime_profile_apply",
        "atomic_runtime_apply",
    ):
        if premarket.get(field) is not True:
            raise ValueError(f"premarket.{field} must remain true.")
    if premarket.get("weekly_profile_refresh") is not False:
        raise ValueError("premarket.weekly_profile_refresh must remain disabled.")
    if premarket.get("deployment_profile_required") is not True:
        raise ValueError("premarket.deployment_profile_required must remain true.")
    if normalized["daily_overlay"].get("weekly_search_enabled") is not False:
        raise ValueError("daily_overlay weekly search must remain disabled.")
    for field in (
        "anomaly_forced_sell_enabled",
        "market_target_forced_sell_enabled",
        "target_forced_buy_enabled",
        "parameter_application_authorizes_orders",
    ):
        if bool(safety.get(field)):
            raise ValueError(f"safety.{field} must remain false.")
    if safety.get("price_evidence_required_for_sell") is not True:
        raise ValueError(
            "safety.price_evidence_required_for_sell must remain true."
        )
    if safety.get("broker_order_authority_unchanged") is not True:
        raise ValueError(
            "safety.broker_order_authority_unchanged must remain true."
        )
    return normalized


def load_premarket_parameter_config(
    path: str | Path = DEFAULT_CONFIG_PATH,
) -> dict[str, Any]:
    config_path = Path(path)
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ValueError(f"Premarket parameter config is unreadable: {config_path}") from exc
    return load_premarket_parameter_config_from_payload(payload)


def derive_market_strength(
    *,
    market_risk_off_score: Any,
    breadth_weakness_score: Any,
    context_weakness_score: Any,
    config: dict[str, Any] | None = None,
) -> float:
    resolved = (
        load_premarket_parameter_config()
        if config is None
        else load_premarket_parameter_config_from_payload(config)
    )
    weights = resolved["allocation"]["market_strength"]["defaults"]
    components = {
        "market_risk_weight": _finite_number(
            market_risk_off_score,
            field="market_risk_off_score",
        ),
        "breadth_weakness_weight": _finite_number(
            breadth_weakness_score,
            field="breadth_weakness_score",
        ),
        "context_weakness_weight": _finite_number(
            context_weakness_score,
            field="context_weakness_score",
        ),
    }
    weighted_risk = sum(
        max(0.0, min(100.0, components[key])) * float(weights[key])
        for key in components
    ) / sum(float(weights[key]) for key in components)
    return round(max(0.0, min(100.0, 100.0 - weighted_risk)), 4)


def interpolate_allocation_parameters(
    market_strength: Any,
    *,
    config: dict[str, Any] | None = None,
) -> dict[str, float]:
    resolved = (
        load_premarket_parameter_config()
        if config is None
        else load_premarket_parameter_config_from_payload(config)
    )
    strength = max(
        0.0,
        min(
            100.0,
            _finite_number(market_strength, field="market_strength"),
        ),
    )
    curve = resolved["allocation"]["curve"]
    lower = curve[0]
    upper = curve[-1]
    for index in range(1, len(curve)):
        if strength <= float(curve[index]["strength"]):
            lower = curve[index - 1]
            upper = curve[index]
            break
    span = float(upper["strength"]) - float(lower["strength"])
    progress = 0.0 if span <= 0.0 else (strength - float(lower["strength"])) / span
    result = {"market_strength": round(strength, 4)}
    for field in (
        "target_exposure_ratio",
        "ceiling_ratio",
        "shortterm_share_ratio",
        "daily_hard_buy_ratio",
        "rolling_5_buy_ratio",
        "rolling_20_buy_ratio",
    ):
        start = float(lower[field])
        end = float(upper[field])
        result[field] = round(start + (end - start) * progress, 6)
    result["longterm_share_ratio"] = round(
        1.0 - result["shortterm_share_ratio"],
        6,
    )
    return result


def _legacy_regime_name(strength: float) -> str:
    if strength <= 10.0:
        return "risk_off"
    if strength < 40.0:
        return "defensive"
    if strength < 70.0:
        return "neutral"
    return "good"


def _allocation_with_amounts(
    *,
    market_strength: float,
    equity_krw: float,
    ramp_sessions: int,
    config: dict[str, Any],
    target_exposure_ratio_override: float | None = None,
    current_invested_notional_krw: float = 0.0,
    pending_buy_notional_krw: float = 0.0,
) -> dict[str, Any]:
    allocation = interpolate_allocation_parameters(
        market_strength,
        config=config,
    )
    target_ratio = (
        allocation["target_exposure_ratio"]
        if target_exposure_ratio_override is None
        else max(
            0.0,
            min(
                allocation["ceiling_ratio"],
                float(target_exposure_ratio_override),
            ),
        )
    )
    allocation["target_exposure_ratio"] = round(target_ratio, 6)
    ceiling_ratio = allocation["ceiling_ratio"]
    shortterm_share = allocation["shortterm_share_ratio"]
    target_krw = equity_krw * target_ratio
    ceiling_krw = equity_krw * ceiling_ratio
    invested_krw = max(0.0, float(current_invested_notional_krw))
    pending_buy_krw = max(0.0, float(pending_buy_notional_krw))
    committed_exposure_krw = invested_krw + pending_buy_krw
    target_gap_krw = max(0.0, target_krw - committed_exposure_krw)
    ceiling_remaining_krw = max(
        0.0,
        ceiling_krw - committed_exposure_krw,
    )
    buy_room_krw = min(target_gap_krw, ceiling_remaining_krw)
    # The ramp is a soft net-exposure pace, not the hard daily turnover cap.
    # Conflating them prevents exited capital from rotating on later sessions.
    effective_ramp_daily_buy_cap_krw = target_krw / ramp_sessions
    uncapped_policy_daily_hard_buy_krw = (
        equity_krw * allocation["daily_hard_buy_ratio"]
    )
    daily_soft_krw = min(effective_ramp_daily_buy_cap_krw, buy_room_krw)
    daily_hard_krw = min(
        uncapped_policy_daily_hard_buy_krw,
        buy_room_krw,
    )
    shortterm_target_krw = target_krw * shortterm_share
    longterm_target_krw = target_krw - shortterm_target_krw
    # Size the existing position limits to the funded lane, not to a canary's
    # fixed 6/9/12 slots. The strongest checked-in allocation defines a slot;
    # price, cash, per-order and loss limits still decide each actual order.
    peak = config["allocation"]["curve"][-1]
    position_capacity = {}
    for lane, share, funded in (
        ("shortterm", float(peak["shortterm_share_ratio"]), shortterm_target_krw),
        ("longterm", 1.0 - float(peak["shortterm_share_ratio"]), longterm_target_krw),
    ):
        group = "trade" if lane == "shortterm" else "portfolio"
        maximum = int(config[lane][group]["defaults"]["maximum_positions"])
        peak_slot = equity_krw * float(peak["target_exposure_ratio"]) * share / max(1, maximum)
        current_share = shortterm_share if lane == "shortterm" else 1.0 - shortterm_share
        slot = min(peak_slot, uncapped_policy_daily_hard_buy_krw * current_share)
        position_capacity[f"{lane}_position_notional_krw"] = round(slot, 4)
        position_capacity[f"{lane}_target_position_count"] = min(
            maximum, max(0, int(math.ceil(funded / slot - 1e-9))) if slot > 0 else 0,
        )
    legacy_name = _legacy_regime_name(market_strength)
    return {
        **allocation,
        **position_capacity,
        "regime": legacy_name,
        "ramp_sessions": int(ramp_sessions),
        "recommendation_min_score": float(
            config["shortterm"]["trade"]["defaults"]["minimum_total_score"]
        ),
        "exposure_floor_ratio": target_ratio,
        "target_exposure_ratio": target_ratio,
        "exposure_ceiling_ratio": ceiling_ratio,
        "shortterm_exposure_ceiling_ratio": round(
            ceiling_ratio * shortterm_share,
            6,
        ),
        "longterm_exposure_ceiling_ratio": round(
            ceiling_ratio * (1.0 - shortterm_share),
            6,
        ),
        "daily_new_buy_soft_ratio": round(daily_soft_krw / equity_krw, 6),
        "daily_new_buy_hard_ratio": round(daily_hard_krw / equity_krw, 6),
        "daily_hard_buy_ratio": round(daily_hard_krw / equity_krw, 6),
        "daily_turnover_buy_cap_ratio": round(daily_hard_krw / equity_krw, 6),
        "uncapped_policy_daily_hard_buy_ratio": round(
            allocation["daily_hard_buy_ratio"],
            6,
        ),
        "effective_ramp_daily_buy_cap_ratio": round(
            effective_ramp_daily_buy_cap_krw / equity_krw,
            6,
        ),
        "rolling_5_session_buy_cap_ratio": allocation["rolling_5_buy_ratio"],
        "rolling_20_session_buy_cap_ratio": allocation["rolling_20_buy_ratio"],
        "target_exposure_krw": round(target_krw, 4),
        "current_invested_notional_krw": round(invested_krw, 4),
        "pending_buy_notional_krw": round(pending_buy_krw, 4),
        "committed_exposure_krw": round(committed_exposure_krw, 4),
        "committed_exposure_ratio": round(
            committed_exposure_krw / equity_krw,
            6,
        ),
        "target_gap_krw": round(target_gap_krw, 4),
        "target_gap_ratio": round(target_gap_krw / equity_krw, 6),
        "ceiling_remaining_krw": round(ceiling_remaining_krw, 4),
        "ceiling_remaining_ratio": round(
            ceiling_remaining_krw / equity_krw,
            6,
        ),
        "exposure_floor_krw": round(target_krw, 4),
        "exposure_ceiling_krw": round(ceiling_krw, 4),
        "shortterm_target_krw": round(shortterm_target_krw, 4),
        "longterm_target_krw": round(longterm_target_krw, 4),
        "shortterm_exposure_ceiling_krw": round(
            equity_krw * ceiling_ratio * shortterm_share,
            4,
        ),
        "longterm_exposure_ceiling_krw": round(
            equity_krw * ceiling_ratio * (1.0 - shortterm_share),
            4,
        ),
        "daily_new_buy_soft_krw": round(daily_soft_krw, 4),
        "daily_new_buy_hard_krw": round(daily_hard_krw, 4),
        "daily_turnover_buy_cap_krw": round(daily_hard_krw, 4),
        "uncapped_policy_daily_hard_buy_krw": round(
            uncapped_policy_daily_hard_buy_krw,
            4,
        ),
        "effective_ramp_daily_buy_cap_krw": round(
            effective_ramp_daily_buy_cap_krw,
            4,
        ),
        "rolling_5_session_buy_cap_krw": round(
            equity_krw * allocation["rolling_5_buy_ratio"],
            4,
        ),
        "rolling_20_session_buy_cap_krw": round(
            equity_krw * allocation["rolling_20_buy_ratio"],
            4,
        ),
        "estimated_sessions_from_cash_to_target": int(
            math.ceil(target_krw / uncapped_policy_daily_hard_buy_krw)
            if uncapped_policy_daily_hard_buy_krw > 0.0
            else 0
        ),
        "target_is_mandatory": False,
        "forced_sell_to_target": False,
    }


def stabilize_market_strength(
    raw_market_strength: Any,
    *,
    previous_market_strength: Any | None = None,
    previous_target_exposure_ratio: Any | None = None,
    previous_regime: str | None = None,
    sessions_in_regime: int = 0,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved = (
        load_premarket_parameter_config()
        if config is None
        else load_premarket_parameter_config_from_payload(config)
    )
    stability = resolved["allocation"]["stability"]
    raw = max(
        0.0,
        min(
            100.0,
            _finite_number(
                raw_market_strength,
                field="raw_market_strength",
            ),
        ),
    )
    previous_strength = (
        None
        if previous_market_strength is None
        else max(
            0.0,
            min(
                100.0,
                _finite_number(
                    previous_market_strength,
                    field="previous_market_strength",
                ),
            ),
        )
    )
    ema_sessions = max(
        1,
        int(stability["market_strength_ema_sessions"]),
    )
    alpha = 2.0 / (ema_sessions + 1.0)
    smoothed = (
        raw
        if previous_strength is None
        else previous_strength + alpha * (raw - previous_strength)
    )
    # A worsening market must reduce new-BUY room immediately. Improving
    # markets still use the smoothed strength and the upward daily step cap.
    # This never forces a sell; it only lowers the target gap used for BUYs.
    target_market_strength = min(raw, smoothed)
    target = interpolate_allocation_parameters(
        target_market_strength,
        config=resolved,
    )["target_exposure_ratio"]
    previous_target = (
        None
        if previous_target_exposure_ratio is None
        else max(
            0.0,
            min(
                1.0,
                _finite_number(
                    previous_target_exposure_ratio,
                    field="previous_target_exposure_ratio",
                ),
            ),
        )
    )
    maximum_change = max(
        0.0,
        float(stability["maximum_daily_target_ratio_change"]),
    )
    if previous_target is not None:
        target = min(previous_target + maximum_change, target)
    requested_regime = _legacy_regime_name(smoothed)
    minimum_hold = max(
        0,
        int(stability["minimum_profile_hold_sessions"]),
    )
    held_regime = (
        str(previous_regime)
        if previous_regime
        and requested_regime != str(previous_regime)
        and int(sessions_in_regime) < minimum_hold
        else requested_regime
    )
    return {
        "raw_market_strength": round(raw, 4),
        "market_strength": round(smoothed, 4),
        "target_market_strength": round(target_market_strength, 4),
        "ema_sessions": ema_sessions,
        "target_exposure_ratio": round(target, 6),
        "maximum_daily_target_ratio_change": round(maximum_change, 6),
        "requested_regime": requested_regime,
        "effective_regime": held_regime,
        "minimum_profile_hold_sessions": minimum_hold,
        "sessions_in_regime": max(0, int(sessions_in_regime)),
    }


def _readiness_status(
    readiness: dict[str, Any] | None,
    *,
    required: list[str],
) -> tuple[dict[str, bool], list[str]]:
    if readiness is None:
        normalized = {key: True for key in required}
    else:
        normalized = {key: bool(readiness.get(key)) for key in required}
    missing = [key for key in required if not normalized[key]]
    return normalized, missing


def _runtime_lane(
    runtime_profile: dict[str, Any],
    lane: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    lanes = runtime_profile.get("lanes")
    item = lanes.get(lane) if isinstance(lanes, dict) else None
    if not isinstance(item, dict) or not isinstance(item.get("profile"), dict):
        raise ValueError(f"runtime parameter {lane} profile is missing.")
    return item, deepcopy(item["profile"])


def _resolve_runtime_profile(
    runtime_profile: dict[str, Any] | None,
    *,
    config: dict[str, Any],
    session_date: str | date | None,
    generated_at: str | datetime | None,
    readiness_fallback_reasons: list[str],
) -> dict[str, Any]:
    from domains.strategy_parameters.runtime_profile import (
        build_checked_in_runtime_profile,
        validate_runtime_profile,
    )

    fallback_reasons = list(readiness_fallback_reasons)
    validated: dict[str, Any] | None = None
    if runtime_profile is None:
        fallback_reasons.append("runtime_profile_not_provided")
    else:
        try:
            validated = validate_runtime_profile(
                runtime_profile,
                config=config,
                expected_session_date=session_date,
            )
        except (TypeError, ValueError) as exc:
            fallback_reasons.append(
                f"runtime_profile_invalid:{type(exc).__name__}"
            )

    if validated is not None:
        validation = (
            validated.get("automatic_validation")
            if isinstance(validated.get("automatic_validation"), dict)
            else {}
        )
        atomic = (
            validated.get("atomic_application")
            if isinstance(validated.get("atomic_application"), dict)
            else {}
        )
        validated_fallback = bool(validated.get("fallback_used"))
        automatic_ready = bool(
            not validated_fallback
            and validated.get("status") in {
                "auto_validated_applied",
                "recent_window_best_applied",
                "deployment_gpt_profile_applied",
            }
            and validation.get("live_apply_allowed") is True
            and atomic.get("status") == "applied"
            and atomic.get("all_runtime_parameters_present") is True
        )
        if automatic_ready and not fallback_reasons:
            return validated
        if validated_fallback and not readiness_fallback_reasons:
            return validated
        fallback_reasons.extend(
            str(reason)
            for reason in list(validated.get("fallback_reasons") or [])
            if str(reason)
        )
        if not validated_fallback and not automatic_ready:
            fallback_reasons.append(
                "runtime_profile_automatic_validation_not_ready"
            )

    return build_checked_in_runtime_profile(
        config=config,
        session_date=session_date,
        generated_at=generated_at,
        fallback_reasons=sorted(set(fallback_reasons)),
    )


def _daily_overlay_parameter_source(
    *,
    runtime_profile: dict[str, Any],
    shortterm_profile: dict[str, Any],
    longterm_profile: dict[str, Any],
    config: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    overlay_config = config["daily_overlay"]
    defaults = deepcopy(overlay_config["defaults"])
    lane_field = str(
        overlay_config["weekly_profile_contract"]["lane_field"]
    )
    candidates = {
        "shortterm": shortterm_profile.get(lane_field),
        "longterm": longterm_profile.get(lane_field),
    }
    candidate_present = any(
        isinstance(item, dict) for item in candidates.values()
    )
    provenance = {
        "source": "checked_in_conservative_domain",
        "weekly_search_enabled": bool(
            overlay_config.get("weekly_search_enabled")
        ),
        "weekly_profile_lane_field": lane_field,
        "weekly_profile_candidate_present": candidate_present,
        "validated_lane_profile_fingerprints_required": True,
        "fallback_reasons": [],
    }
    if not provenance["weekly_search_enabled"]:
        if candidate_present:
            provenance["fallback_reasons"].append(
                "weekly_overlay_search_not_enabled"
            )
        else:
            provenance["fallback_reasons"].append(
                "weekly_overlay_not_searched"
            )
        return defaults, provenance
    if not all(isinstance(item, dict) for item in candidates.values()):
        provenance["fallback_reasons"].append(
            "weekly_overlay_missing_from_one_or_more_lanes"
        )
        return defaults, provenance
    try:
        normalized = {
            lane: _normalize_daily_overlay_parameters(item)
            for lane, item in candidates.items()
        }
    except (TypeError, ValueError, OverflowError):
        provenance["fallback_reasons"].append(
            "weekly_overlay_parameters_invalid"
        )
        return defaults, provenance
    if normalized["shortterm"] != normalized["longterm"]:
        provenance["fallback_reasons"].append(
            "weekly_overlay_lane_payload_mismatch"
        )
        return defaults, provenance
    if str(runtime_profile.get("status") or "") not in {
        "auto_validated_applied",
        "recent_window_best_applied",
    }:
        provenance["fallback_reasons"].append(
            "weekly_overlay_runtime_profile_not_validated"
        )
        return defaults, provenance
    provenance["source"] = "weekly_fingerprinted_lane_profiles"
    provenance["fallback_reasons"] = []
    return normalized["shortterm"], provenance


def _daily_score_target(
    *,
    anchor: float,
    market_strength: float,
    neutral_strength: float,
    maximum_deviation: float,
) -> float:
    if market_strength < neutral_strength:
        offset = maximum_deviation * (
            (neutral_strength - market_strength) / neutral_strength
        )
    else:
        offset = -maximum_deviation * (
            (market_strength - neutral_strength)
            / (100.0 - neutral_strength)
        )
    return anchor + max(-maximum_deviation, min(maximum_deviation, offset))


def _stabilized_relaxation(
    *,
    target: float,
    previous: float | None,
    anchor: float,
    maximum_daily_relaxation: float,
) -> float:
    # Raising a threshold is defensive and applies immediately. Lowering it
    # creates entry capacity, so it is limited relative to yesterday.
    if target >= anchor:
        return target
    prior = anchor if previous is None else previous
    return max(target, prior - maximum_daily_relaxation)


def _previous_overlay_state(
    previous_policy: dict[str, Any] | None,
    *,
    anchor_fingerprint: str,
    parameters_fingerprint: str,
    current_session_date: str,
) -> tuple[dict[str, Any], bool, bool, str]:
    if not isinstance(previous_policy, dict):
        return {}, False, False, "previous_policy_missing"
    previous = previous_policy.get("daily_overlay")
    if not isinstance(previous, dict):
        return {}, False, False, "previous_overlay_missing"
    declared = str(previous.get("overlay_fingerprint") or "")
    fingerprint_payload = {
        key: deepcopy(value)
        for key, value in previous.items()
        if key != "overlay_fingerprint"
    }
    if declared != _payload_fingerprint(fingerprint_payload):
        return {}, False, False, "previous_overlay_fingerprint_invalid"
    if str(previous.get("anchor_fingerprint") or "") != anchor_fingerprint:
        return {}, False, False, "previous_overlay_anchor_changed"
    if (
        str(previous.get("parameters_fingerprint") or "")
        != parameters_fingerprint
    ):
        return {}, False, False, "previous_overlay_parameters_changed"
    previous_session_date = str(previous.get("session_date") or "")
    if not previous_session_date or not current_session_date:
        return {}, False, False, "previous_overlay_session_missing"
    if previous_session_date > current_session_date:
        return {}, False, False, "previous_overlay_from_future_session"
    same_session = previous_session_date == current_session_date
    return (
        previous,
        True,
        same_session,
        (
            "same_session_overlay_compatible"
            if same_session
            else "previous_session_overlay_compatible"
        ),
    )


def _apply_daily_market_overlay(
    *,
    shortterm_profile: dict[str, Any],
    longterm_profile: dict[str, Any],
    runtime_profile: dict[str, Any],
    raw_market_strength: float,
    smoothed_market_strength: float,
    orders_ready: bool,
    display_reference_only: bool,
    previous_policy: dict[str, Any] | None,
    config: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    parameters, provenance = _daily_overlay_parameter_source(
        runtime_profile=runtime_profile,
        shortterm_profile=shortterm_profile,
        longterm_profile=longterm_profile,
        config=config,
    )
    daily_buy_limits = config["daily_overlay"]["daily_buy_limits"]
    parameters_fingerprint = _payload_fingerprint({
        "parameters": parameters,
        "daily_buy_limits": daily_buy_limits,
    })
    short_anchor = {
        "minimum_total_score": _finite_number(
            shortterm_profile.get("minimum_total_score"),
            field="shortterm_profile.minimum_total_score",
        ),
        "maximum_positions": max(
            0,
            int(shortterm_profile.get("maximum_positions") or 0),
        ),
        "maximum_new_buys_per_day": max(
            0,
            int(shortterm_profile.get("maximum_new_buys_per_day") or 0),
        ),
        "maximum_new_buys_per_cycle": max(
            0,
            int(shortterm_profile.get("maximum_new_buys_per_cycle") or 0),
        ),
    }
    long_entry_fields = parameters["longterm"]["entry_score"]["fields"]
    long_protected_fields = parameters["longterm"]["protected_fields"]
    long_anchor = {
        field: _finite_number(
            longterm_profile.get(field),
            field=f"longterm_profile.{field}",
        )
        for field in [*long_entry_fields, *long_protected_fields]
    }
    anchors = {
        "shortterm": short_anchor,
        "longterm": long_anchor,
    }
    anchor_fingerprint = _payload_fingerprint(anchors)
    current_session_date = str(runtime_profile.get("session_date") or "")
    (
        previous,
        prior_compatible,
        same_session,
        prior_reason,
    ) = _previous_overlay_state(
        previous_policy,
        anchor_fingerprint=anchor_fingerprint,
        parameters_fingerprint=parameters_fingerprint,
        current_session_date=current_session_date,
    )
    previous_short = (
        previous.get("shortterm", {}).get("effective", {})
        if prior_compatible
        else {}
    )
    previous_long = (
        previous.get("longterm", {}).get("effective", {})
        if prior_compatible
        else {}
    )

    raw_strength = max(0.0, min(100.0, float(raw_market_strength)))
    smoothed_strength = max(
        0.0,
        min(100.0, float(smoothed_market_strength)),
    )
    # BUY relaxation follows the stabilized market signal, while a sudden
    # deterioration is applied immediately.  Exposure targets can remain
    # smooth, but an optimistic EMA must never delay a defensive BUY gate.
    strength = min(raw_strength, smoothed_strength)
    score_parameters = parameters["shortterm"]["minimum_total_score"]
    score_anchor = short_anchor["minimum_total_score"]
    score_lower = max(
        float(score_parameters["absolute_min"]),
        score_anchor - float(score_parameters["maximum_anchor_deviation"]),
    )
    score_upper = min(
        float(score_parameters["absolute_max"]),
        score_anchor + float(score_parameters["maximum_anchor_deviation"]),
    )
    score_target = max(
        score_lower,
        min(
            score_upper,
            _daily_score_target(
                anchor=score_anchor,
                market_strength=strength,
                neutral_strength=float(
                    score_parameters["neutral_market_strength"]
                ),
                maximum_deviation=float(
                    score_parameters["maximum_anchor_deviation"]
                ),
            ),
        ),
    )
    previous_score = (
        _finite_number(
            previous_short.get("minimum_total_score"),
            field="previous_overlay.shortterm.minimum_total_score",
        )
        if "minimum_total_score" in previous_short
        else None
    )
    effective_score = max(
        score_lower,
        min(
            score_upper,
            _stabilized_relaxation(
                target=score_target,
                previous=previous_score,
                anchor=score_anchor,
                maximum_daily_relaxation=(
                    0.0
                    if same_session
                    else float(score_parameters["maximum_daily_relaxation"])
                ),
            ),
        ),
    )

    count_parameters = parameters["shortterm"]["new_buy_count"]
    zero_strength = float(count_parameters["zero_count_market_strength"])
    anchor_strength = float(count_parameters["anchor_market_strength"])
    maximum_multiplier = float(count_parameters["maximum_multiplier"])
    target_day_count, target_cycle_count = shortterm_buy_count_limits(
        market_strength=strength,
        neutral_market_strength=zero_strength,
        strong_market_strength=anchor_strength,
        maximum_multiplier=maximum_multiplier,
        maximum_positions=short_anchor["maximum_positions"],
        base_daily_limit=short_anchor["maximum_new_buys_per_day"],
        base_cycle_limit=short_anchor["maximum_new_buys_per_cycle"],
        daily_buy_limits=daily_buy_limits,
    )
    base_day_count = max(0, int(short_anchor["maximum_new_buys_per_day"]))
    count_multiplier = (
        float(target_day_count) / float(base_day_count)
        if base_day_count > 0
        else 0.0
    )
    previous_stabilized_short = (
        previous.get("shortterm", {}).get("stabilized", {})
        if prior_compatible
        else {}
    )
    previous_day_count = (
        max(
            0,
            int(
                previous_stabilized_short.get("maximum_new_buys_per_day")
                or 0
            ),
        )
        if prior_compatible
        else daily_buy_limits["neutral"]
    )
    previous_cycle_count = (
        max(
            0,
            int(
                previous_stabilized_short.get("maximum_new_buys_per_cycle")
                or 0
            ),
        )
        if prior_compatible
        else short_anchor["maximum_new_buys_per_cycle"]
    )
    daily_increase = (
        0
        if same_session
        else int(count_parameters["maximum_daily_increase"])
    )
    effective_day_count = (
        min(target_day_count, previous_day_count + daily_increase)
        if target_day_count > previous_day_count
        else target_day_count
    )
    effective_cycle_count = (
        min(target_cycle_count, previous_cycle_count + daily_increase)
        if target_cycle_count > previous_cycle_count
        else target_cycle_count
    )
    effective_cycle_count = min(effective_day_count, effective_cycle_count)
    if not display_reference_only and not orders_ready:
        effective_day_count = 0
        effective_cycle_count = 0

    effective_shortterm = deepcopy(shortterm_profile)
    effective_shortterm["minimum_total_score"] = round(effective_score, 4)
    effective_shortterm["maximum_new_buys_per_day"] = effective_day_count
    effective_shortterm["maximum_new_buys_per_cycle"] = effective_cycle_count

    entry_parameters = parameters["longterm"]["entry_score"]
    long_target: dict[str, float] = {}
    long_effective: dict[str, float] = {}
    for field in long_entry_fields:
        anchor = long_anchor[field]
        target = _daily_score_target(
            anchor=anchor,
            market_strength=strength,
            neutral_strength=float(
                entry_parameters["neutral_market_strength"]
            ),
            maximum_deviation=float(
                entry_parameters["maximum_anchor_deviation"]
            ),
        )
        previous_value = (
            _finite_number(
                previous_long.get(field),
                field=f"previous_overlay.longterm.{field}",
            )
            if field in previous_long
            else None
        )
        effective_value = _stabilized_relaxation(
            target=target,
            previous=previous_value,
            anchor=anchor,
            maximum_daily_relaxation=(
                0.0
                if same_session
                else float(entry_parameters["maximum_daily_relaxation"])
            ),
        )
        long_target[field] = round(target, 4)
        long_effective[field] = round(effective_value, 4)
    long_effective["add_score"] = max(
        long_effective["add_score"],
        long_anchor["hold_score"],
    )
    effective_longterm = deepcopy(longterm_profile)
    effective_longterm.update(long_effective)
    for field in long_protected_fields:
        effective_longterm[field] = long_anchor[field]

    overlay = {
        "schema_version": 1,
        "status": (
            "display_reference"
            if display_reference_only
            else "active"
            if orders_ready
            else "fail_closed"
        ),
        "session_date": current_session_date,
        "market_strength_source": (
            "raw_if_weaker_otherwise_smoothed_daily_market_strength"
        ),
        "market_strength": round(strength, 4),
        "raw_market_strength": round(raw_strength, 4),
        "smoothed_market_strength": round(smoothed_strength, 4),
        "anchor_runtime_profile_fingerprint": runtime_profile.get(
            "profile_fingerprint"
        ),
        "anchor_fingerprint": anchor_fingerprint,
        "parameters_fingerprint": parameters_fingerprint,
        "daily_buy_limits": deepcopy(daily_buy_limits),
        "parameter_source": deepcopy(provenance),
        "provenance": provenance,
        "prior_day": {
            "compatible": prior_compatible,
            "same_session": same_session,
            "reason": prior_reason,
        },
        "readiness": {
            "orders_ready": orders_ready,
            "display_reference_only": display_reference_only,
            "buy_count_fail_closed": (
                not display_reference_only and not orders_ready
            ),
        },
        "shortterm": {
            "anchor": short_anchor,
            "target": {
                "minimum_total_score": round(score_target, 4),
                "maximum_new_buys_per_day": target_day_count,
                "maximum_new_buys_per_cycle": target_cycle_count,
                "count_multiplier": round(count_multiplier, 6),
            },
            "stabilized": {
                "minimum_total_score": round(effective_score, 4),
                "maximum_new_buys_per_day": (
                    min(target_day_count, previous_day_count + daily_increase)
                    if target_day_count > previous_day_count
                    else target_day_count
                ),
                "maximum_new_buys_per_cycle": (
                    min(target_cycle_count, previous_cycle_count + daily_increase)
                    if target_cycle_count > previous_cycle_count
                    else target_cycle_count
                ),
            },
            "effective": {
                "minimum_total_score": round(effective_score, 4),
                "maximum_new_buys_per_day": effective_day_count,
                "maximum_new_buys_per_cycle": effective_cycle_count,
            },
        },
        "longterm": {
            "anchor": long_anchor,
            "target": long_target,
            "effective": {
                **long_effective,
                **{
                    field: long_anchor[field]
                    for field in long_protected_fields
                },
            },
            "protected_fields_unchanged": True,
        },
        "safety": {
            "forced_buy_enabled": False,
            "forced_sell_enabled": False,
            "longterm_hold_trim_exit_changed": False,
        },
    }
    overlay["overlay_fingerprint"] = _payload_fingerprint(overlay)
    return effective_shortterm, effective_longterm, overlay


def _shortterm_trade_parameters(profile: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "minimum_total_score",
        "minimum_risk_reward",
        "wait_now_tolerance_pct",
        "maximum_positions",
        "maximum_new_buys_per_day",
        "maximum_new_buys_per_cycle",
        "top_k",
        "enforce_execution",
    )
    return {
        key: deepcopy(profile[key])
        for key in keys
        if key in profile
    }


def _longterm_trade_parameters(profile: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "minimum_score",
        "watch_score",
        "core_score",
        "add_score",
        "hold_score",
        "trim_score",
        "exit_score",
        "maximum_positions",
        "maximum_single_position_ratio",
        "maximum_sector_ratio",
        "rebalance_sessions",
        "minimum_holding_sessions",
    )
    return {
        key: deepcopy(profile[key])
        for key in keys
        if key in profile
    }


def build_premarket_parameter_policy(
    *,
    runtime_profile: dict[str, Any] | None = None,
    candidate_score_weights: dict[str, Any] | None = None,
    anomaly_risk_weights: dict[str, Any] | None = None,
    account_equity_krw: float | None = None,
    current_invested_notional_krw: float = 0.0,
    pending_buy_notional_krw: float = 0.0,
    market_strength: float | None = None,
    market_risk_off_score: float | None = None,
    breadth_weakness_score: float | None = None,
    context_weakness_score: float | None = None,
    selected_regime: str | None = None,
    ramp_sessions: int | None = None,
    readiness: dict[str, Any] | None = None,
    previous_policy: dict[str, Any] | None = None,
    sessions_in_regime: int = 0,
    candidate_score_source: str = "checked_in_public_default",
    session_date: str | date | None = None,
    generated_at: str | datetime | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved = (
        load_premarket_parameter_config()
        if config is None
        else load_premarket_parameter_config_from_payload(config)
    )
    default_weights = resolved["shortterm"]["scoring"]["final"]["defaults"]
    equity = _finite_number(
        account_equity_krw
        if account_equity_krw is not None
        else resolved["reference_equity_krw"],
        field="account_equity_krw",
    )
    if equity <= 0.0:
        raise ValueError("account_equity_krw must be positive.")
    invested_notional = _finite_number(
        current_invested_notional_krw,
        field="current_invested_notional_krw",
    )
    pending_buy_notional = _finite_number(
        pending_buy_notional_krw,
        field="pending_buy_notional_krw",
    )
    if invested_notional < 0.0 or pending_buy_notional < 0.0:
        raise ValueError("allocation exposure notionals must not be negative.")

    default_ramp = int(resolved["allocation"]["ramp"]["default_sessions"])
    candidates = resolved["allocation"]["ramp"]["candidate_sessions"]
    requested_ramp = int(ramp_sessions if ramp_sessions is not None else default_ramp)
    if requested_ramp not in candidates:
        raise ValueError("ramp_sessions must be one of 20, 40, 60, or 80.")
    if market_strength is None:
        requested_strength = LEGACY_REGIME_STRENGTH.get(
            str(selected_regime or "defensive").strip().lower(),
            25.0,
        )
    else:
        requested_strength = max(
            0.0,
            min(100.0, _finite_number(market_strength, field="market_strength")),
        )
    required = list(resolved["premarket"]["required_readiness"])
    readiness_state, fallback_reasons = _readiness_status(
        readiness,
        required=required,
    )
    effective_runtime_profile = _resolve_runtime_profile(
        runtime_profile,
        config=resolved,
        session_date=session_date,
        generated_at=generated_at,
        readiness_fallback_reasons=fallback_reasons,
    )
    shortterm_lane, shortterm_profile = _runtime_lane(
        effective_runtime_profile,
        "shortterm",
    )
    longterm_lane, longterm_profile = _runtime_lane(
        effective_runtime_profile,
        "longterm",
    )
    fallback_used = bool(effective_runtime_profile.get("fallback_used"))
    fallback_reasons = [
        str(reason)
        for reason in list(
            effective_runtime_profile.get("fallback_reasons") or []
        )
        if str(reason)
    ]
    effective_allocation_config = deepcopy(resolved)
    if not fallback_used:
        short_allocation = normalize_allocation_parameters(
            shortterm_profile.get("allocation_parameters")
        )
        long_allocation = normalize_allocation_parameters(
            longterm_profile.get("allocation_parameters")
        )
        if _payload_fingerprint(short_allocation) != _payload_fingerprint(
            long_allocation
        ):
            raise ValueError(
                "runtime parameter lanes must share allocation parameters."
            )
        effective_allocation_config["allocation"]["market_strength"][
            "defaults"
        ] = deepcopy(short_allocation["market_strength_weights"])
        effective_allocation_config["allocation"]["curve"] = deepcopy(
            short_allocation["curve"]
        )
        effective_allocation_config["allocation"]["ramp"][
            "default_sessions"
        ] = int(short_allocation["ramp_sessions"])
        requested_ramp = int(short_allocation["ramp_sessions"])
    raw_market_components = (
        market_risk_off_score,
        breadth_weakness_score,
        context_weakness_score,
    )
    if all(value is not None for value in raw_market_components):
        requested_strength = derive_market_strength(
            market_risk_off_score=market_risk_off_score,
            breadth_weakness_score=breadth_weakness_score,
            context_weakness_score=context_weakness_score,
            config=effective_allocation_config,
        )
    previous_allocation = (
        previous_policy.get("active_allocation_parameters")
        if isinstance(previous_policy, dict)
        and isinstance(
            previous_policy.get("active_allocation_parameters"),
            dict,
        )
        else {}
    )
    stability = stabilize_market_strength(
        requested_strength,
        previous_market_strength=(
            previous_policy.get("market_strength")
            if isinstance(previous_policy, dict)
            else None
        ),
        previous_target_exposure_ratio=previous_allocation.get(
            "target_exposure_ratio"
        ),
        previous_regime=previous_allocation.get("regime"),
        sessions_in_regime=sessions_in_regime,
        config=effective_allocation_config,
    )
    effective_weights = _normalize_score_weights(
        shortterm_profile.get("outer_weights") or default_weights
    )
    profile_anomaly_parameters = deepcopy(
        shortterm_profile.get("anomaly_parameters") or {}
    )
    profile_anomaly = {
        "max_penalty": shortterm_profile.get(
            "max_penalty",
            profile_anomaly_parameters.get(
                "max_penalty",
                resolved["anomaly"]["defaults"]["max_penalty"],
            ),
        )
    }
    user_max_penalty = (
        anomaly_risk_weights.get("max_penalty")
        if isinstance(anomaly_risk_weights, dict)
        and "max_penalty" in anomaly_risk_weights
        else profile_anomaly["max_penalty"]
    )
    requested_anomaly = normalize_anomaly_risk_weights(
        {"max_penalty": user_max_penalty}
    )
    anomaly_execution = resolved["anomaly"]["execution"]
    effective_anomaly = {
        "max_penalty": min(
            requested_anomaly["max_penalty"],
            anomaly_execution["live_max_penalty"],
        )
    }
    effective_shortterm_profile = deepcopy(shortterm_profile)
    effective_shortterm_profile["outer_weights"] = deepcopy(
        effective_weights
    )
    effective_shortterm_profile["max_penalty"] = effective_anomaly[
        "max_penalty"
    ]
    profile_anomaly_parameters["max_penalty"] = effective_anomaly[
        "max_penalty"
    ]
    effective_shortterm_profile["anomaly_parameters"] = deepcopy(
        profile_anomaly_parameters
    )
    orders_ready = bool(
        readiness is not None
        and readiness_state
        and all(readiness_state.values())
    )
    display_reference_only = readiness is None
    effective_strength = float(stability["market_strength"])
    (
        effective_shortterm_profile,
        longterm_profile,
        daily_overlay,
    ) = _apply_daily_market_overlay(
        shortterm_profile=effective_shortterm_profile,
        longterm_profile=longterm_profile,
        runtime_profile=effective_runtime_profile,
        raw_market_strength=requested_strength,
        smoothed_market_strength=effective_strength,
        orders_ready=orders_ready,
        display_reference_only=display_reference_only,
        previous_policy=previous_policy,
        config=resolved,
    )
    # Score/trade-profile validation and daily market allocation are separate
    # decisions. A checked-in lane profile must not freeze otherwise-ready
    # market allocation at the defensive reference strength. Explicit
    # readiness failures still fail closed below by zeroing every BUY cap.
    effective_ramp = default_ramp if fallback_used else requested_ramp
    active = _allocation_with_amounts(
        market_strength=effective_strength,
        equity_krw=equity,
        ramp_sessions=effective_ramp,
        config=effective_allocation_config,
        target_exposure_ratio_override=float(
            stability["target_exposure_ratio"]
        ),
        current_invested_notional_krw=invested_notional,
        pending_buy_notional_krw=pending_buy_notional,
    )
    active["regime"] = str(stability["effective_regime"])
    active["recommendation_min_score"] = float(
        effective_shortterm_profile["minimum_total_score"]
    )
    active["maximum_new_buys_per_day"] = int(
        effective_shortterm_profile["maximum_new_buys_per_day"]
    )
    active["maximum_new_buys_per_cycle"] = int(
        effective_shortterm_profile["maximum_new_buys_per_cycle"]
    )
    active["orders_ready"] = orders_ready
    active["display_reference_only"] = display_reference_only
    if not display_reference_only and not orders_ready:
        for key in (
            "daily_new_buy_soft_ratio",
            "daily_new_buy_hard_ratio",
            "daily_hard_buy_ratio",
            "daily_turnover_buy_cap_ratio",
            "rolling_5_session_buy_cap_ratio",
            "rolling_20_session_buy_cap_ratio",
            "rolling_5_buy_ratio",
            "rolling_20_buy_ratio",
            "daily_new_buy_soft_krw",
            "daily_new_buy_hard_krw",
            "daily_turnover_buy_cap_krw",
            "rolling_5_session_buy_cap_krw",
            "rolling_20_session_buy_cap_krw",
        ):
            active[key] = 0.0
    compatibility_regimes = {
        name: _allocation_with_amounts(
            market_strength=strength,
            equity_krw=equity,
            ramp_sessions=effective_ramp,
            config=effective_allocation_config,
        )
        for name, strength in LEGACY_REGIME_STRENGTH.items()
    }
    checked_in_runtime_profile = _resolve_runtime_profile(
        None,
        config=resolved,
        session_date=session_date,
        generated_at=generated_at,
        readiness_fallback_reasons=[],
    )
    _, checked_in_shortterm_profile = _runtime_lane(
        checked_in_runtime_profile,
        "shortterm",
    )
    _, checked_in_longterm_profile = _runtime_lane(
        checked_in_runtime_profile,
        "longterm",
    )
    checked_in_shortterm_profile["max_penalty"] = effective_anomaly[
        "max_penalty"
    ]
    checked_in_shortterm_profile["anomaly_parameters"] = deepcopy(
        checked_in_shortterm_profile.get("anomaly_parameters") or {}
    )
    checked_in_shortterm_profile["anomaly_parameters"]["max_penalty"] = (
        effective_anomaly["max_penalty"]
    )

    session_token = (
        session_date.isoformat()
        if isinstance(session_date, date)
        else str(session_date or "")
    )
    generated_token = (
        generated_at.isoformat(timespec="seconds")
        if isinstance(generated_at, datetime)
        else str(generated_at or "")
    )
    config_fingerprint = hashlib.sha256(
        json.dumps(
            resolved,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    requested = {
        "market_strength": round(requested_strength, 4),
        "ramp_sessions": requested_ramp,
        "runtime_profile_fingerprint": effective_runtime_profile.get(
            "profile_fingerprint"
        ),
        "anomaly_max_penalty": requested_anomaly["max_penalty"],
    }
    effective_anomaly_parameters = deepcopy(
        effective_shortterm_profile["anomaly_parameters"]
    )
    effective = {
        "market_strength": round(effective_strength, 4),
        "market_strength_stability": stability,
        "ramp_sessions": effective_ramp,
        "candidate_score_weights": effective_weights,
        "anomaly_max_penalty": effective_anomaly["max_penalty"],
        "runtime_profile_status": effective_runtime_profile.get("status"),
        "runtime_profile_fingerprint": effective_runtime_profile.get(
            "profile_fingerprint"
        ),
        "shortterm_profile": effective_shortterm_profile,
        "longterm_profile": deepcopy(longterm_profile),
        "daily_overlay": deepcopy(daily_overlay),
        "outer_weights": {
            "shortterm": deepcopy(effective_weights),
            "longterm": deepcopy(longterm_profile.get("outer_weights") or {}),
        },
        "anomaly_parameters": effective_anomaly_parameters,
        "trade_parameters": {
            "shortterm": _shortterm_trade_parameters(
                effective_shortterm_profile
            ),
            "longterm": _longterm_trade_parameters(longterm_profile),
        },
        "allocation": active,
    }
    identity = {
        "config_fingerprint": config_fingerprint,
        "session_date": session_token,
        "account_equity_krw": round(equity, 4),
        "effective": effective,
    }
    policy_id = hashlib.sha256(
        json.dumps(
            identity,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    longterm = deepcopy(resolved["longterm"])
    longterm_defaults = longterm["portfolio"]["defaults"]
    longterm.update(
        {
            "effective_profile": deepcopy(longterm_profile),
            "minimum_score": longterm_profile.get(
                "minimum_score",
                longterm_defaults["watch_score"],
            ),
            "core_review_score": longterm_profile.get(
                "core_score",
                longterm_defaults["core_score"],
            ),
            "target_budget_ratio": round(
                active["target_exposure_ratio"] * active["longterm_share_ratio"],
                6,
            ),
            "target_budget_krw": active["longterm_target_krw"],
            "max_single_position_ratio": longterm_profile.get(
                "maximum_single_position_ratio",
                longterm_defaults["maximum_single_position_ratio"],
            ),
            "max_sector_ratio": longterm_profile.get(
                "maximum_sector_ratio",
                longterm_defaults["maximum_sector_ratio"],
            ),
        }
    )
    recommendation = {
        "optimization_window": "weekly_walk_forward",
        "fallback_score_weights": deepcopy(default_weights),
        "score_floor_bounds": deepcopy(
            resolved["shortterm"]["trade"]["search"]["minimum_total_score"]
        ),
        "minimum_risk_reward_1": effective_shortterm_profile.get(
            "minimum_risk_reward",
            resolved["shortterm"]["trade"]["defaults"][
                "minimum_risk_reward"
            ],
        ),
        "minimum_total_score": effective_shortterm_profile.get(
            "minimum_total_score",
            resolved["shortterm"]["trade"]["defaults"][
                "minimum_total_score"
            ],
        ),
        "research_contract": deepcopy(
            resolved["shortterm"]["trade"]["research_contract"]
        ),
    }
    return {
        "schema_version": 2,
        "policy_id": policy_id,
        "profile_id": resolved["policy_key"],
        "policy_key": resolved["policy_key"],
        "config_path": "config/premarket_parameter_policy.json",
        "config_fingerprint": config_fingerprint,
        "session_date": session_token or None,
        "generated_at": generated_token or None,
        "mode": "automatic",
        "shadow_only": False,
        "live_applied": True,
        "orders_ready": orders_ready,
        "promotion_eligible": not fallback_used,
        "public_default": bool(resolved.get("public_default")),
        "account_equity_krw": round(equity, 4),
        "reference_equity_krw": resolved["reference_equity_krw"],
        "candidate_score_source": str(
            shortterm_lane.get("source")
            or candidate_score_source
            or ""
        ),
        "candidate_score_weights": effective_weights,
        "anomaly_risk_weights": effective_anomaly,
        "anomaly_execution": deepcopy(anomaly_execution),
        "selected_regime": active["regime"],
        "market_strength": round(effective_strength, 4),
        "requested": requested,
        "effective": effective,
        "fallback": {
            "profile_id": resolved["policy_key"],
            "market_strength": 25.0,
            "ramp_sessions": default_ramp,
            "candidate_score_weights": deepcopy(
                checked_in_shortterm_profile["outer_weights"]
            ),
            "anomaly_max_penalty": checked_in_shortterm_profile[
                "max_penalty"
            ],
            "shortterm_profile": checked_in_shortterm_profile,
            "longterm_profile": checked_in_longterm_profile,
        },
        "fallback_used": fallback_used,
        "fallback_reasons": fallback_reasons,
        "automatic_validation": deepcopy(
            effective_runtime_profile.get("automatic_validation") or {}
        ),
        "parameter_application": {
            "status": (
                "checked_in_fallback_applied"
                if fallback_used
                else "validated_runtime_profile_applied"
            ),
            "automatic": True,
            "parameter_profile_applied": True,
            "broker_order_authority_changed": False,
            "orders_authorized": False,
        },
        "atomic_application": {
            "status": "fallback_applied" if fallback_used else "applied",
            "all_required_parameters_present": True,
            "all_runtime_parameters_present": True,
            "readiness": readiness_state,
            "required_readiness": required,
            "partial_apply_allowed": False,
            "partial_lane_profile_allowed": False,
        },
        "shortterm": {
            **deepcopy(resolved["shortterm"]),
            "effective_profile": deepcopy(effective_shortterm_profile),
        },
        "longterm": longterm,
        "anomaly": deepcopy(resolved["anomaly"]),
        "allocation": deepcopy(resolved["allocation"]),
        "evaluation": deepcopy(resolved["evaluation"]),
        "safety": deepcopy(resolved["safety"]),
        "recommendation": recommendation,
        "regimes": compatibility_regimes,
        "active_allocation_parameters": active,
        "active_regime_parameters": active,
        "daily_overlay": daily_overlay,
        "sell_policy": {
            "price_evidence_required": True,
            "regime_forced_sell_enabled": False,
            "anomaly_forced_sell_enabled": False,
        },
        "component_application": {
            "score_parameters": "automatic_runtime_profile",
            "trade_parameters": "automatic_runtime_profile",
            "continuous_allocation": "automatic_daily_market_profile",
            "daily_entry_overlay": "checked_in_or_weekly_fingerprinted_profile",
            "anomaly_max_penalty": "runtime_profile_with_user_maximum_override",
            "live_orders": "not_authorized_by_parameter_application",
        },
        "calibration_status": {
            "checked_in_defaults": (
                "automatic_fallback_applied"
                if fallback_used
                else "fallback_available"
            ),
            "weekly_walk_forward": "required",
            "parameter_effectiveness": "required",
            "account_ledger_replay": "required",
            "verdict": (
                "needs_evidence"
                if fallback_used
                else "auto_validated"
            ),
        },
        "limitations": [
            "checked_in_defaults_are_not_proven_optimal",
            "parameter_application_does_not_authorize_broker_orders",
            "account_and_order_fields_are_not_public",
        ],
    }


def build_public_anomaly_score_parameters(
    parameters: dict[str, Any] | None,
) -> dict[str, float]:
    """Project a validated runtime anomaly profile into the public flat contract."""
    normalized = normalize_anomaly_score_parameters(parameters)
    windows = normalized["short_window_weights"]
    composite = normalized["composite_weights"]
    evidence = normalized["short_evidence_weights"]
    short_start = float(normalized["short_ratio_risk_start_pct"])
    value_ratio_start = float(normalized["short_value_ratio_risk_start_pct"])
    value_start = float(normalized["short_value_multiple_risk_start"])
    loan_start = float(normalized["loan_change_risk_start_pct"])
    if not math.isclose(short_start, 10.0, abs_tol=0.001) or not math.isclose(
        loan_start,
        10.0,
        abs_tol=0.001,
    ):
        raise ValueError("public anomaly risk range scale requires fixed 10% starts.")
    short_scale = (
        float(normalized["short_ratio_risk_full_pct"]) - short_start
    ) / 30.0
    loan_scale = (
        float(normalized["loan_change_risk_full_pct"]) - loan_start
    ) / 40.0
    value_scale = (
        float(normalized["short_value_multiple_risk_full"]) - value_start
    ) / 4.0
    value_ratio_scale = (
        float(normalized["short_value_ratio_risk_full_pct"]) - value_ratio_start
    ) / 30.0
    if not math.isclose(value_ratio_start, 10.0, abs_tol=0.001):
        raise ValueError("public short-value ratio range requires a fixed 10 percent start.")
    if not math.isclose(value_start, 2.0, abs_tol=0.001):
        raise ValueError("public short-value multiple range requires a fixed 2x start.")
    if not (
        math.isclose(short_scale, loan_scale, abs_tol=0.001)
        and math.isclose(short_scale, value_ratio_scale, abs_tol=0.001)
        and math.isclose(short_scale, value_scale, abs_tol=0.001)
    ):
        raise ValueError("public anomaly risk ranges must use one shared scale.")
    allowed_scales = (0.8, 1.0, 1.2)
    scale = next(
        (
            candidate
            for candidate in allowed_scales
            if math.isclose(short_scale, candidate, abs_tol=0.001)
        ),
        None,
    )
    if scale is None:
        raise ValueError("public anomaly risk range scale is unsupported.")
    return {
        "short_today_weight": round(float(windows["short_today"]), 4),
        "short_5d_weight": round(float(windows["short_5d"]), 4),
        "short_flow_weight": round(float(composite["short_flow"]), 4),
        "short_value_ratio_weight": round(float(evidence["trade_value_ratio"]), 4),
        "short_value_spike_weight": round(float(evidence["trade_value_spike"]), 4),
        "risk_range_scale": scale,
    }


def build_public_parameter_defaults(
    *,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    policy = build_premarket_parameter_policy(config=config)
    active = policy["active_allocation_parameters"]
    shortterm = policy["shortterm"]
    longterm = policy["longterm"]
    research_max_penalty = normalize_anomaly_risk_weights(
        {"max_penalty": policy["anomaly"]["defaults"]["max_penalty"]}
    )["max_penalty"]
    # Public comparison starts from the deployed execution cap; browser users
    # may still explicitly explore a different deduction without live authority.
    comparison_max_penalty = min(
        research_max_penalty, float(policy["anomaly"]["execution"]["live_max_penalty"])
    )
    return {
        "schema_version": policy["schema_version"],
        "profile_id": policy["profile_id"],
        "config_fingerprint": policy["config_fingerprint"],
        "mode": "research_default",
        "selection": {
            "requested_profile_id": policy["profile_id"],
            "effective_profile_id": policy["profile_id"],
            "status": "checked_in_fallback_automatically_applied",
            "fallback_profile_id": policy["profile_id"],
            "source": "config/premarket_parameter_policy.json",
        },
        "shortterm": {
            "score": {
                "rs": shortterm["scoring"]["rs"]["defaults"],
                "pattern": shortterm["scoring"]["pattern"]["defaults"],
                "chart_type": shortterm["scoring"]["chart_type"]["defaults"],
                "trend_structure": shortterm["scoring"]["trend_structure"]["defaults"],
                "quality": shortterm["scoring"]["quality"]["defaults"],
                "outer": shortterm["scoring"]["final"]["defaults"],
                "anomaly_max_penalty": comparison_max_penalty,
            },
            "trade": shortterm["trade"]["defaults"],
            "deployment": {
                "target_exposure_ratio": active["target_exposure_ratio"],
                "share_ratio": active["shortterm_share_ratio"],
                "ramp_sessions": active["ramp_sessions"],
                "daily_hard_buy_ratio": active["daily_hard_buy_ratio"],
                "rolling_20_buy_ratio": active["rolling_20_buy_ratio"],
            },
        },
        "longterm": {
            "score": longterm["scoring"]["defaults"],
            "trade": longterm["portfolio"]["defaults"],
            "deployment": {
                "target_exposure_ratio": active["target_exposure_ratio"],
                "share_ratio": active["longterm_share_ratio"],
                "ramp_sessions": active["ramp_sessions"],
            },
        },
        "anomaly": {
            "risk_scoring_version": "short-value-loan-composite-risk-v3",
            "max_penalty": comparison_max_penalty,
            "score_parameters": build_public_anomaly_score_parameters(
                policy["anomaly"]["defaults"]
            ),
            "public_fields": policy["anomaly"]["public_fields"],
        },
        "allocation": {
            "account_base": "net_equity",
            "curve": policy["allocation"]["curve"],
            "ramp_candidates": policy["allocation"]["ramp"]["candidate_sessions"],
            "target_is_mandatory": False,
            "forced_sell_to_target": False,
        },
        "public_scope": {
            "account_values_included": False,
            "live_order_controls_included": False,
        },
    }
