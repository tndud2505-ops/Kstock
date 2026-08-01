from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path
from typing import Any

from domains.anomaly.scoring_policy import normalize_anomaly_risk_weights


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
    normalized = {
        "rs": _finite_number(value.get("rs"), field="candidate_score_weights.rs"),
        "pattern": _finite_number(
            value.get("pattern", value.get("chart")),
            field="candidate_score_weights.pattern",
        ),
        "quality": _finite_number(
            value.get("quality"),
            field="candidate_score_weights.quality",
        ),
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


def load_premarket_parameter_config_from_payload(
    payload: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Premarket parameter config must be an object.")
    normalized = deepcopy(payload)
    if int(normalized.get("schema_version") or 0) != 2:
        raise ValueError("Premarket parameter config schema_version must be 2.")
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
    if not all(
        isinstance(value, dict)
        for value in (shortterm, longterm, anomaly, allocation, evaluation)
    ):
        raise ValueError("All shortterm, longterm, anomaly, allocation, and evaluation groups are required.")

    final_defaults = shortterm["scoring"]["final"]["defaults"]
    normalized["shortterm"]["scoring"]["final"]["defaults"] = (
        _normalize_score_weights(final_defaults)
    )
    _sum_to_100(
        shortterm["scoring"]["pattern"]["defaults"]["component_weights"],
        field="shortterm.scoring.pattern.defaults.component_weights",
    )
    _sum_to_100(
        shortterm["scoring"]["quality"]["defaults"]["component_weights"],
        field="shortterm.scoring.quality.defaults.component_weights",
    )
    _sum_to_100(
        anomaly["defaults"]["short_window_weights"],
        field="anomaly.defaults.short_window_weights",
    )
    _sum_to_100(
        anomaly["defaults"]["composite_weights"],
        field="anomaly.defaults.composite_weights",
    )
    if bool(anomaly["defaults"].get("net_short_balance_enabled")):
        raise ValueError("anomaly net short balance must remain disabled.")
    if not bool(anomaly["defaults"].get("loan_requires_short_confirmation")):
        raise ValueError("anomaly loan balance must require short confirmation.")
    if bool(anomaly["defaults"].get("direct_sell_enabled")):
        raise ValueError("anomaly direct sell must remain disabled.")
    normalized["anomaly"]["defaults"]["max_penalty"] = (
        normalize_anomaly_risk_weights(anomaly["defaults"])["max_penalty"]
    )

    normalized["allocation"]["curve"] = _validate_curve(allocation.get("curve"))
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
    shortterm_target_krw = target_krw * shortterm_share
    longterm_target_krw = target_krw - shortterm_target_krw
    legacy_name = _legacy_regime_name(market_strength)
    return {
        **allocation,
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
        "daily_new_buy_soft_ratio": round(target_ratio / ramp_sessions, 6),
        "daily_new_buy_hard_ratio": allocation["daily_hard_buy_ratio"],
        "rolling_5_session_buy_cap_ratio": allocation["rolling_5_buy_ratio"],
        "rolling_20_session_buy_cap_ratio": allocation["rolling_20_buy_ratio"],
        "target_exposure_krw": round(target_krw, 4),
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
        "daily_new_buy_soft_krw": round(
            equity_krw * target_ratio / ramp_sessions,
            4,
        ),
        "daily_new_buy_hard_krw": round(
            equity_krw * allocation["daily_hard_buy_ratio"],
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
        "estimated_sessions_from_cash_to_target": int(ramp_sessions),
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
    target = interpolate_allocation_parameters(
        smoothed,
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
        target = max(
            previous_target - maximum_change,
            min(previous_target + maximum_change, target),
        )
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
            and validated.get("status") == "auto_validated_applied"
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
    market_strength: float | None = None,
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
        config=resolved,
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
    effective_anomaly = requested_anomaly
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
    # Score/trade-profile validation and daily market allocation are separate
    # decisions. A checked-in lane profile must not freeze otherwise-ready
    # market allocation at the defensive reference strength. Explicit
    # readiness failures still fail closed below by zeroing every BUY cap.
    effective_strength = float(stability["market_strength"])
    effective_ramp = default_ramp if fallback_used else requested_ramp
    active = _allocation_with_amounts(
        market_strength=effective_strength,
        equity_krw=equity,
        ramp_sessions=effective_ramp,
        config=resolved,
        target_exposure_ratio_override=float(
            stability["target_exposure_ratio"]
        ),
    )
    active["regime"] = str(stability["effective_regime"])
    orders_ready = bool(
        readiness is not None
        and readiness_state
        and all(readiness_state.values())
    )
    display_reference_only = readiness is None
    active["orders_ready"] = orders_ready
    active["display_reference_only"] = display_reference_only
    if not display_reference_only and not orders_ready:
        for key in (
            "daily_new_buy_soft_ratio",
            "daily_new_buy_hard_ratio",
            "daily_hard_buy_ratio",
            "rolling_5_session_buy_cap_ratio",
            "rolling_20_session_buy_cap_ratio",
            "rolling_5_buy_ratio",
            "rolling_20_buy_ratio",
            "daily_new_buy_soft_krw",
            "daily_new_buy_hard_krw",
            "rolling_5_session_buy_cap_krw",
            "rolling_20_session_buy_cap_krw",
        ):
            active[key] = 0.0
    compatibility_regimes = {
        name: _allocation_with_amounts(
            market_strength=strength,
            equity_krw=equity,
            ramp_sessions=effective_ramp,
            config=resolved,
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
        "sell_policy": {
            "price_evidence_required": True,
            "regime_forced_sell_enabled": False,
            "anomaly_forced_sell_enabled": False,
        },
        "component_application": {
            "score_parameters": "automatic_runtime_profile",
            "trade_parameters": "automatic_runtime_profile",
            "continuous_allocation": "automatic_daily_market_profile",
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


def build_public_parameter_defaults(
    *,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    policy = build_premarket_parameter_policy(config=config)
    active = policy["active_allocation_parameters"]
    shortterm = policy["shortterm"]
    longterm = policy["longterm"]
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
                "quality": shortterm["scoring"]["quality"]["defaults"],
                "outer": shortterm["scoring"]["final"]["defaults"],
                "anomaly_max_penalty": policy["anomaly_risk_weights"]["max_penalty"],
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
            "risk_scoring_version": "short-loan-composite-risk-v2",
            "max_penalty": policy["anomaly_risk_weights"]["max_penalty"],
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
