from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from copy import deepcopy
from itertools import product
from typing import Any, Iterable

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
    load_premarket_parameter_config_from_payload,
    normalize_allocation_parameters,
    normalize_daily_overlay_parameters,
)


_LONGTERM_FALLBACK_WEIGHT_GROUPS: dict[str, tuple[str, ...]] = {
    "industry": (
        "fallback_rs_weight",
        "fallback_breadth_weight",
        "fallback_long_ma_weight",
    ),
    "stock_recovery": (
        "fallback_rs_weight",
        "fallback_gap20_weight",
        "fallback_gap60_weight",
    ),
}

RECENT_SHORTTERM_OUTER_WEIGHTS_PATH = (
    "shortterm.scoring.final.outer_weights"
)
RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT = 82


def _values(spec: dict[str, Any]) -> list[float]:
    if isinstance(spec.get("values"), list):
        return [float(value) for value in spec["values"]]
    minimum = float(spec["min"])
    maximum = float(spec["max"])
    step = float(spec["step"])
    values: list[float] = []
    current = minimum
    while current <= maximum + step / 1000.0:
        values.append(round(current, 10))
        current += step
    return values


def _fingerprint(value: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()[:16]


def _normalized_component_mutation(
    weights: dict[str, float],
    *,
    key: str,
    value: float,
    total: float = 100.0,
) -> dict[str, float]:
    normalized_total = max(0.0, float(total))
    result = {name: max(0.0, float(weight)) for name, weight in weights.items()}
    result[key] = max(0.0, min(normalized_total, float(value)))
    other_keys = [name for name in result if name != key]
    remainder = max(0.0, normalized_total - result[key])
    other_total = sum(result[name] for name in other_keys)
    if not other_keys:
        return {key: round(normalized_total, 6)}
    if other_total <= 0.0:
        each = remainder / len(other_keys)
        for name in other_keys:
            result[name] = each
    else:
        for name in other_keys:
            result[name] = result[name] / other_total * remainder
    return {name: round(weight, 6) for name, weight in result.items()}


def _resolved_config(config: dict[str, Any] | None) -> dict[str, Any]:
    return (
        load_premarket_parameter_config()
        if config is None
        else load_premarket_parameter_config_from_payload(config)
    )


def _default_allocation_parameters(config: dict[str, Any]) -> dict[str, Any]:
    allocation = config["allocation"]
    return normalize_allocation_parameters(
        {
            "market_strength_weights": allocation["market_strength"][
                "defaults"
            ],
            "curve": allocation["curve"],
            "ramp_sessions": allocation["ramp"]["default_sessions"],
        }
    )


def _default_daily_overlay_parameters(config: dict[str, Any]) -> dict[str, Any]:
    return normalize_daily_overlay_parameters(
        {
            "schema_version": config["daily_overlay"]["schema_version"],
            **deepcopy(config["daily_overlay"]["defaults"]),
        }
    )


def build_default_shortterm_profile(
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved = _resolved_config(config)
    scoring = resolved["shortterm"]["scoring"]
    trade = resolved["shortterm"]["trade"]
    evaluation = resolved["evaluation"]
    rs = scoring["rs"]["defaults"]
    pattern = scoring["pattern"]["defaults"]
    quality = scoring["quality"]["defaults"]
    chart_type = scoring["chart_type"]["defaults"]
    trend = scoring["trend_structure"]["defaults"]
    pattern_components = pattern["component_weights"]
    pattern_ranges = pattern["ranges"]
    pattern_adjustments = dict(pattern["pattern_adjustments"])
    mixed_adjustment = float(pattern_adjustments.pop("MA_MIXED", -3.0))
    quality_components = quality["component_weights"]
    quality_ranges = quality["ranges"]
    trend_components = trend["component_weights"]
    trend_ranges = trend["ranges"]
    anomaly = resolved["anomaly"]["defaults"]
    return {
        "profile_id": f"{resolved['policy_key']}:short:default",
        "mutation_paths": [],
        "score_model_version": resolved["score_model_version"],
        "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
        "outer_weights": deepcopy(scoring["final"]["defaults"]),
        "rs_parameters": {
            "gap_weight": rs["gap_weight"],
            "similarity_weight": rs["similarity_weight"],
            "score_max": rs["score_max"],
        },
        "pattern_parameters": {
            "slope20_cap": pattern_ranges["slope20_cap"],
            "slope20_weight": pattern_components["slope20"],
            "slope60_cap": pattern_ranges["slope60_cap"],
            "slope60_weight": pattern_components["slope60"],
            "gap20_min": pattern_ranges["gap20_min"],
            "gap20_max": pattern_ranges["gap20_max"],
            "gap20_ideal": pattern_ranges["gap20_ideal"],
            "gap20_distance": pattern_ranges["gap20_distance"],
            "gap20_weight": pattern_components["gap20"],
            "gap60_min": pattern_ranges["gap60_min"],
            "gap60_weight": pattern_components["gap60"],
            "pullback_min": pattern_ranges["pullback_min"],
            "pullback_max": pattern_ranges["pullback_max"],
            "pullback_weight": pattern_components["pullback"],
            "rebound_min": pattern_ranges["rebound_min"],
            "rebound_cap": pattern_ranges["rebound_cap"],
            "rebound_weight": pattern_components["rebound"],
            "atr_min": pattern_ranges["atr_min"],
            "atr_max": pattern_ranges["atr_max"],
            "atr_weight": pattern_components["atr"],
            "volume_full_min": pattern_ranges["volume_full_min"],
            "volume_full_max": pattern_ranges["volume_full_max"],
            "volume_partial_low_min": pattern_ranges[
                "volume_partial_low_min"
            ],
            "volume_partial_high_max": pattern_ranges[
                "volume_partial_high_max"
            ],
            "volume_full_weight": pattern_components["volume"],
            "volume_partial_weight": round(
                float(pattern_components["volume"])
                * float(pattern_ranges["volume_partial_ratio"]),
                6,
            ),
            "pattern_adjustments": pattern_adjustments,
            "mixed_ma_adjustment": mixed_adjustment,
            "score_min": pattern_ranges["score_min"],
            "score_max": pattern_ranges["score_max"],
        },
        "chart_type_parameters": deepcopy(chart_type),
        "trend_structure_parameters": {
            "slope20_cap": trend_ranges["slope20_cap"],
            "slope20_weight": trend_components["slope20"],
            "slope60_cap": trend_ranges["slope60_cap"],
            "slope60_weight": trend_components["slope60"],
            "gap20_min": trend_ranges["gap20_min"],
            "gap20_max": trend_ranges["gap20_max"],
            "gap20_ideal": trend_ranges["gap20_ideal"],
            "gap20_distance": trend_ranges["gap20_distance"],
            "gap20_weight": trend_components["gap20"],
            "gap60_min": trend_ranges["gap60_min"],
            "gap60_weight": trend_components["gap60"],
            "pullback_min": trend_ranges["pullback_min"],
            "pullback_max": trend_ranges["pullback_max"],
            "pullback_weight": trend_components["pullback"],
            "rebound_min": trend_ranges["rebound_min"],
            "rebound_cap": trend_ranges["rebound_cap"],
            "rebound_weight": trend_components["rebound"],
            "score_min": trend_ranges["score_min"],
            "score_max": trend_ranges["score_max"],
        },
        "quality_parameters": {
            "atr_weight": quality_components["atr"],
            "atr_min": quality_ranges["atr_min"],
            "volume_weight": quality_components["volume"],
            "atr_max": quality_ranges["atr_max"],
            "volume_min": quality_ranges["volume_min"],
            "volume_max": quality_ranges["volume_max"],
            "volume_ideal": quality_ranges["volume_ideal"],
            "volume_distance": quality_ranges["volume_span"],
            "score_min": quality_ranges["score_min"],
            "score_max": quality_ranges["score_max"],
        },
        "anomaly_parameters": {
            key: deepcopy(value)
            for key, value in anomaly.items()
            if key
            not in {
                "max_penalty",
                "direct_sell_enabled",
            }
        },
        "max_penalty": anomaly["max_penalty"],
        "allocation_parameters": _default_allocation_parameters(resolved),
        "daily_overlay_parameters": _default_daily_overlay_parameters(
            resolved
        ),
        "minimum_total_score": trade["defaults"]["minimum_total_score"],
        "minimum_risk_reward": trade["defaults"]["minimum_risk_reward"],
        "wait_now_tolerance_pct": trade["defaults"]["wait_now_tolerance_pct"],
        "maximum_positions": trade["defaults"]["maximum_positions"],
        "maximum_new_buys_per_day": trade["defaults"][
            "maximum_new_buys_per_day"
        ],
        "maximum_new_buys_per_cycle": trade["defaults"][
            "maximum_new_buys_per_cycle"
        ],
        "top_k": trade["research_contract"]["top_k"],
        "enforce_execution": True,
        "round_trip_cost_bps": evaluation["shortterm"]["round_trip_cost_bps"],
        **deepcopy(evaluation["selection"]),
    }


def _with_mutation(
    base: dict[str, Any],
    *,
    mutation_path: str,
    apply: Any,
) -> dict[str, Any]:
    profile = deepcopy(base)
    apply(profile)
    profile["mutation_paths"] = [mutation_path]
    profile["profile_id"] = (
        f"{str(base['profile_id']).rsplit(':default', 1)[0]}:"
        f"{mutation_path}={_fingerprint(profile)}"
    )
    return profile


def _deduplicated(profiles: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    output: list[dict[str, Any]] = []
    for profile in profiles:
        comparison = {
            key: value
            for key, value in profile.items()
            if key
            not in {
                "profile_id",
                "mutation_paths",
                "search_kind",
                "interaction_dimension_count",
            }
        }
        token = _fingerprint(comparison)
        if token in seen:
            continue
        seen.add(token)
        output.append(profile)
    return output


def _profile_patch(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any]:
    ignored = {
        "profile_id",
        "mutation_paths",
        "search_kind",
        "interaction_dimension_count",
    }
    patch: dict[str, Any] = {}
    for key, value in candidate.items():
        if key in ignored:
            continue
        base_value = baseline.get(key)
        if isinstance(value, dict) and isinstance(base_value, dict):
            nested = _profile_patch(base_value, value)
            if nested:
                patch[key] = nested
        elif value != base_value:
            patch[key] = deepcopy(value)
    return patch


def _merge_profile_patch(
    target: dict[str, Any],
    patch: dict[str, Any],
) -> None:
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge_profile_patch(target[key], value)
        else:
            target[key] = deepcopy(value)


def _interaction_group(path: str) -> str:
    shared_groups = (
        "shortterm.scoring.pattern.component_weights.",
        "shortterm.scoring.quality.component_weights.",
    )
    for prefix in shared_groups:
        if path.startswith(prefix):
            return f"{prefix}*"
    return path


def _first_primes(count: int) -> list[int]:
    primes: list[int] = []
    candidate = 2
    while len(primes) < max(0, int(count)):
        if all(
            candidate % prime
            for prime in primes
            if prime <= math.isqrt(candidate)
        ):
            primes.append(candidate)
        candidate += 1
    return primes


def _van_der_corput(index: int, base: int) -> float:
    result = 0.0
    denominator = 1.0
    value = max(1, int(index))
    while value:
        value, remainder = divmod(value, base)
        denominator *= base
        result += remainder / denominator
    return result


def _profile_constraints_hold(
    profile: dict[str, Any],
    *,
    lane: str,
) -> bool:
    try:
        normalize_allocation_parameters(profile.get("allocation_parameters"))
        normalize_daily_overlay_parameters(
            profile.get("daily_overlay_parameters")
        )
    except (TypeError, ValueError, OverflowError):
        return False
    if lane == "allocation":
        return True
    if lane == "shortterm":
        positions = int(float(profile.get("maximum_positions") or 0))
        per_day = int(float(profile.get("maximum_new_buys_per_day") or 0))
        per_cycle = int(float(profile.get("maximum_new_buys_per_cycle") or 0))
        if not (1 <= per_cycle <= per_day <= positions):
            return False
        outer = profile.get("outer_weights")
        if not isinstance(outer, dict) or set(outer) != {
            "lead_lag", "chart_type", "trend_structure", "quality"
        }:
            return False
        bounds = {
            "lead_lag": (30.0, 55.0),
            "chart_type": (5.0, 25.0),
            "trend_structure": (20.0, 45.0),
            "quality": (10.0, 25.0),
        }
        try:
            outer_values = {key: float(outer[key]) for key in bounds}
        except (KeyError, TypeError, ValueError):
            return False
        if (
            not math.isclose(sum(outer_values.values()), 100.0, abs_tol=1e-6)
            or any(
                value < bounds[key][0]
                or value > bounds[key][1]
                or not math.isclose(value / 5.0, round(value / 5.0), abs_tol=1e-9)
                for key, value in outer_values.items()
            )
        ):
            return False
        if profile.get("score_model_version") != "candidate-four-factor-v1":
            return False
        pattern = profile.get("pattern_parameters")
        chart_type = profile.get("chart_type_parameters")
        trend = profile.get("trend_structure_parameters")
        quality = profile.get("quality_parameters")
        if not all(isinstance(value, dict) for value in (pattern, chart_type, trend, quality)):
            return False
        ordered_pairs = (
            (pattern.get("gap20_min"), pattern.get("gap20_max")),
            (pattern.get("pullback_min"), pattern.get("pullback_max")),
            (pattern.get("rebound_min"), pattern.get("rebound_cap")),
            (pattern.get("atr_min"), pattern.get("atr_max")),
            (pattern.get("volume_full_min"), pattern.get("volume_full_max")),
            (
                pattern.get("volume_partial_low_min"),
                pattern.get("volume_partial_high_max"),
            ),
            (pattern.get("score_min"), pattern.get("score_max")),
            (quality.get("atr_min"), quality.get("atr_max")),
            (quality.get("volume_min"), quality.get("volume_max")),
            (quality.get("score_min"), quality.get("score_max")),
            (trend.get("gap20_min"), trend.get("gap20_max")),
            (trend.get("pullback_min"), trend.get("pullback_max")),
            (trend.get("rebound_min"), trend.get("rebound_cap")),
            (trend.get("score_min"), trend.get("score_max")),
        )
        return all(
            float(lower) <= float(upper)
            for lower, upper in ordered_pairs
        )
    if lane == "longterm":
        scoring = profile.get("longterm_scoring_parameters")
        if not isinstance(scoring, dict):
            return False
        for section, fields in _LONGTERM_FALLBACK_WEIGHT_GROUPS.items():
            values = scoring.get(section)
            if not isinstance(values, dict):
                return False
            try:
                weights = [float(values[field]) for field in fields]
            except (KeyError, TypeError, ValueError):
                return False
            if (
                any(not math.isfinite(weight) or weight < 0.0 for weight in weights)
                or not math.isclose(sum(weights), 1.0, abs_tol=1e-6)
            ):
                return False
        ordered_scores = [
            float(profile.get(name) or 0.0)
            for name in (
                "core_score",
                "add_score",
                "watch_score",
                "hold_score",
                "trim_score",
                "exit_score",
            )
        ]
        if any(
            left < right
            for left, right in zip(ordered_scores, ordered_scores[1:])
        ):
            return False
        return float(profile.get("maximum_single_position_ratio") or 0.0) <= float(
            profile.get("maximum_sector_ratio") or 0.0
        )
    raise ValueError("lane must be shortterm or longterm")


def _allocation_coordinate_profiles(
    base: dict[str, Any],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    allocation = config["allocation"]
    search = allocation["search"]
    profiles: list[dict[str, Any]] = []
    default_parameters = _default_allocation_parameters(config)
    base_weights = default_parameters["market_strength_weights"]
    weight_search = allocation["market_strength"]["search"][
        "component_weight"
    ]
    for key in base_weights:
        for value in _values(weight_search):
            weights = _normalized_component_mutation(
                base_weights,
                key=key,
                value=value,
            )
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path="allocation.market_strength.weights",
                    apply=lambda profile, values=weights: profile[
                        "allocation_parameters"
                    ].update({"market_strength_weights": values}),
                )
            )

    for scale in _values(search["target_exposure_scale"]):
        def apply_target_scale(
            profile: dict[str, Any],
            value: float = scale,
        ) -> None:
            for point in profile["allocation_parameters"]["curve"]:
                point["target_exposure_ratio"] = round(
                    min(
                        float(point["ceiling_ratio"]),
                        float(point["target_exposure_ratio"]) * value,
                    ),
                    6,
                )

        profiles.append(
            _with_mutation(
                base,
                mutation_path="allocation.curve.target_exposure_anchors",
                apply=apply_target_scale,
            )
        )

    for scale in _values(search["buy_pace_scale"]):
        def apply_buy_pace_scale(
            profile: dict[str, Any],
            value: float = scale,
        ) -> None:
            for point in profile["allocation_parameters"]["curve"]:
                for field in (
                    "daily_hard_buy_ratio",
                    "rolling_5_buy_ratio",
                    "rolling_20_buy_ratio",
                ):
                    point[field] = round(
                        min(
                            float(point[field]),
                            float(point[field]) * value,
                        ),
                        6,
                    )

        profiles.append(
            _with_mutation(
                base,
                mutation_path="allocation.curve.buy_pace_anchors",
                apply=apply_buy_pace_scale,
            )
        )

    for shift in _values(search["shortterm_share_shift"]):
        def apply_share_shift(
            profile: dict[str, Any],
            value: float = shift,
        ) -> None:
            for point in profile["allocation_parameters"]["curve"]:
                point["shortterm_share_ratio"] = round(
                    max(
                        0.0,
                        min(
                            1.0,
                            float(point["shortterm_share_ratio"]) + value,
                        ),
                    ),
                    6,
                )

        profiles.append(
            _with_mutation(
                base,
                mutation_path="allocation.curve.shortterm_share_anchors",
                apply=apply_share_shift,
            )
        )

    for sessions in allocation["ramp"]["candidate_sessions"]:
        profiles.append(
            _with_mutation(
                base,
                mutation_path="allocation.ramp.sessions",
                apply=lambda profile, value=sessions: profile[
                    "allocation_parameters"
                ].update({"ramp_sessions": int(value)}),
            )
        )
    return _deduplicated(profiles)


def _daily_overlay_coordinate_profiles(
    base: dict[str, Any],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    search = config["daily_overlay"]["search"]
    fields = {
        "shortterm_score_anchor_deviation": (
            "allocation.daily_overlay.shortterm.score_anchor_deviation",
            ("shortterm", "minimum_total_score", "maximum_anchor_deviation"),
        ),
        "shortterm_score_daily_relaxation": (
            "allocation.daily_overlay.shortterm.score_daily_relaxation",
            ("shortterm", "minimum_total_score", "maximum_daily_relaxation"),
        ),
        "shortterm_new_buy_anchor_strength": (
            "allocation.daily_overlay.shortterm.new_buy_anchor_strength",
            ("shortterm", "new_buy_count", "anchor_market_strength"),
        ),
        "shortterm_new_buy_maximum_multiplier": (
            "allocation.daily_overlay.shortterm.new_buy_maximum_multiplier",
            ("shortterm", "new_buy_count", "maximum_multiplier"),
        ),
        "longterm_entry_anchor_deviation": (
            "allocation.daily_overlay.longterm.entry_anchor_deviation",
            ("longterm", "entry_score", "maximum_anchor_deviation"),
        ),
        "longterm_entry_daily_relaxation": (
            "allocation.daily_overlay.longterm.entry_daily_relaxation",
            ("longterm", "entry_score", "maximum_daily_relaxation"),
        ),
    }
    profiles: list[dict[str, Any]] = []
    for search_key, (mutation_path, path) in fields.items():
        for value in _values(search[search_key]):
            def apply_overlay(
                profile: dict[str, Any],
                keys: tuple[str, str, str] = path,
                item: float = value,
            ) -> None:
                target = profile["daily_overlay_parameters"]
                target[keys[0]][keys[1]][keys[2]] = item

            profiles.append(
                _with_mutation(
                    base,
                    mutation_path=mutation_path,
                    apply=apply_overlay,
                )
            )
    return _deduplicated(profiles)


def _build_interaction_profiles(
    coordinate_profiles: list[dict[str, Any]],
    *,
    lane: str,
    sample_count: int,
) -> list[dict[str, Any]]:
    baseline = next(
        (
            profile
            for profile in coordinate_profiles
            if not profile.get("mutation_paths")
        ),
        coordinate_profiles[0] if coordinate_profiles else None,
    )
    if baseline is None or sample_count <= 0:
        return []
    grouped: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for profile in coordinate_profiles:
        paths = [
            str(path)
            for path in list(profile.get("mutation_paths") or [])
            if str(path)
        ]
        if len(paths) != 1:
            continue
        patch = _profile_patch(baseline, profile)
        if patch:
            grouped[_interaction_group(paths[0])].append((paths[0], patch))
    dimensions: list[tuple[str, list[tuple[str, dict[str, Any]]]]] = []
    for group, variants in sorted(grouped.items()):
        unique: dict[str, tuple[str, dict[str, Any]]] = {}
        for path, patch in variants:
            unique[_fingerprint(patch)] = (path, patch)
        dimensions.append(
            (
                group,
                sorted(
                    unique.values(),
                    key=lambda item: (item[0], _fingerprint(item[1])),
                ),
            )
        )
    primes = _first_primes(len(dimensions))
    output: list[dict[str, Any]] = []
    for sample_index in range(1, int(sample_count) + 1):
        candidate = deepcopy(baseline)
        selected_paths: list[str] = []
        for dimension_index, (_group, variants) in enumerate(dimensions):
            options: list[tuple[str | None, dict[str, Any]]] = [
                (None, {}),
                *variants,
            ]
            position = _van_der_corput(
                sample_index,
                primes[dimension_index],
            )
            option_index = min(
                len(options) - 1,
                int(position * len(options)),
            )
            path, patch = options[option_index]
            if path is None:
                continue
            _merge_profile_patch(candidate, patch)
            selected_paths.append(path)
        if not selected_paths or not _profile_constraints_hold(
            candidate,
            lane=lane,
        ):
            continue
        candidate["mutation_paths"] = sorted(set(selected_paths))
        candidate["search_kind"] = "deterministic_interaction"
        candidate["interaction_dimension_count"] = len(
            candidate["mutation_paths"]
        )
        stem = str(baseline["profile_id"]).rsplit(":default", 1)[0]
        candidate["profile_id"] = (
            f"{stem}:interaction={_fingerprint(candidate)}"
        )
        output.append(candidate)
    return _deduplicated(output)


def build_shortterm_coordinate_profiles(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    resolved = _resolved_config(config)
    scoring = resolved["shortterm"]["scoring"]
    trade = resolved["shortterm"]["trade"]
    anomaly = resolved["anomaly"]
    base = build_default_shortterm_profile(resolved)
    profiles: list[dict[str, Any]] = [base]

    # The daily temporal model is fixed internally; train its outer weight.
    # Legacy gap/same-day-correlation coordinates have no temporal meaning.

    outer = scoring["final"]["search"]
    for lead_lag_weight in _values(outer["lead_lag"]):
        for chart_type_weight in _values(outer["chart_type"]):
            for trend_weight in _values(outer["trend_structure"]):
                quality_weight = 100.0 - lead_lag_weight - chart_type_weight - trend_weight
                if quality_weight not in _values(outer["quality"]):
                    continue
                profiles.append(
                    _with_mutation(
                        base,
                        mutation_path="shortterm.scoring.final.outer_weights",
                        apply=lambda profile, a=lead_lag_weight, b=chart_type_weight, c=trend_weight, d=quality_weight: profile.update(
                            {"outer_weights": {"lead_lag": a, "chart_type": b, "trend_structure": c, "quality": d}}
                        ),
                    )
                )

    pattern_search = scoring["pattern"]["search"]
    pattern_key_map = {
        "slope20": "slope20_weight",
        "slope60": "slope60_weight",
        "gap20": "gap20_weight",
        "gap60": "gap60_weight",
        "pullback": "pullback_weight",
        "rebound": "rebound_weight",
        "atr": "atr_weight",
        "volume": "volume_full_weight",
    }
    base_pattern_weights = {
        key: float(scoring["pattern"]["defaults"]["component_weights"][key])
        for key in pattern_key_map
    }
    for canonical_key, consumer_key in pattern_key_map.items():
        for value in _values(pattern_search["component_weight"]):
            mutated_weights = _normalized_component_mutation(
                base_pattern_weights,
                key=canonical_key,
                value=value,
            )

            def apply_pattern(
                profile: dict[str, Any],
                values: dict[str, float] = mutated_weights,
            ) -> None:
                for name, weight in values.items():
                    target = pattern_key_map[name]
                    profile["pattern_parameters"][target] = weight
                    if name == "volume":
                        profile["pattern_parameters"][
                            "volume_partial_weight"
                        ] = round(weight * 0.6, 6)

            profiles.append(
                _with_mutation(
                    base,
                    mutation_path=(
                        f"shortterm.scoring.pattern.component_weights.{canonical_key}"
                    ),
                    apply=apply_pattern,
                )
            )
    for name, default_value in scoring["pattern"]["defaults"][
        "pattern_adjustments"
    ].items():
        spec = (
            pattern_search["positive_adjustment"]
            if float(default_value) >= 0.0
            else pattern_search["negative_adjustment"]
        )
        for value in _values(spec):
            consumer_key = (
                "mixed_ma_adjustment"
                if name == "MA_MIXED"
                else "pattern_adjustments"
            )

            def apply_adjustment(
                profile: dict[str, Any],
                pattern_name: str = name,
                adjustment: float = value,
                target: str = consumer_key,
            ) -> None:
                if target == "mixed_ma_adjustment":
                    profile["pattern_parameters"][target] = adjustment
                else:
                    profile["pattern_parameters"][target][
                        pattern_name
                    ] = adjustment

            profiles.append(
                _with_mutation(
                    base,
                    mutation_path=(
                        f"shortterm.scoring.pattern.pattern_adjustments.{name}"
                    ),
                    apply=apply_adjustment,
                )
            )

    pattern_ranges = scoring["pattern"]["defaults"]["ranges"]
    for name, default_value in pattern_ranges.items():
        if name == "volume_partial_ratio":
            for scale in _values(pattern_search["range_scale"]):
                ratio = max(0.0, float(default_value) * scale)
                profiles.append(
                    _with_mutation(
                        base,
                        mutation_path=(
                            "shortterm.scoring.pattern.ranges."
                            "volume_partial_ratio"
                        ),
                        apply=lambda profile, item=ratio: profile[
                            "pattern_parameters"
                        ].update(
                            {
                                "volume_partial_weight": round(
                                    float(
                                        profile["pattern_parameters"][
                                            "volume_full_weight"
                                        ]
                                    )
                                    * item,
                                    6,
                                )
                            }
                        ),
                    )
                )
            continue
        for scale in _values(pattern_search["range_scale"]):
            delta_base = max(1.0, abs(float(default_value)))
            mutated = (
                float(default_value) * scale
                if float(default_value) != 0.0
                else (scale - 1.0) * delta_base
            )
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path=f"shortterm.scoring.pattern.ranges.{name}",
                    apply=lambda profile, key=name, item=mutated: profile[
                        "pattern_parameters"
                    ].update({key: round(item, 6)}),
                )
            )

    quality_search = scoring["quality"]["search"]
    quality_key_map = {
        "atr": "atr_weight",
        "volume": "volume_weight",
    }
    base_quality_weights = {
        key: float(scoring["quality"]["defaults"]["component_weights"][key])
        for key in quality_key_map
    }
    for canonical_key, _consumer_key in quality_key_map.items():
        for value in _values(quality_search["component_weight"]):
            mutated_weights = _normalized_component_mutation(
                base_quality_weights,
                key=canonical_key,
                value=value,
            )
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path=(
                        f"shortterm.scoring.quality.component_weights.{canonical_key}"
                    ),
                    apply=lambda profile, values=mutated_weights: profile[
                        "quality_parameters"
                    ].update(
                        {
                            quality_key_map[name]: weight
                            for name, weight in values.items()
                        }
                    ),
                )
            )
    quality_range_map = {
        "atr_min": "atr_min",
        "atr_max": "atr_max",
        "volume_min": "volume_min",
        "volume_max": "volume_max",
        "volume_ideal": "volume_ideal",
        "volume_span": "volume_distance",
        "score_min": "score_min",
        "score_max": "score_max",
    }
    quality_ranges = scoring["quality"]["defaults"]["ranges"]
    for canonical_key, consumer_key in quality_range_map.items():
        default_value = float(quality_ranges[canonical_key])
        for scale in _values(quality_search["range_scale"]):
            delta_base = max(1.0, abs(default_value))
            mutated = (
                default_value * scale
                if default_value != 0.0
                else (scale - 1.0) * delta_base
            )
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path=(
                        f"shortterm.scoring.quality.ranges.{canonical_key}"
                    ),
                    apply=lambda profile, key=consumer_key, item=mutated: profile[
                        "quality_parameters"
                    ].update({key: round(item, 6)}),
                )
            )

    trade_search = trade["search"]
    for name, spec in trade_search.items():
        values = _values(spec)
        if len(values) == 1 and values[0] == base.get(name):
            continue
        for value in values:
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path=f"shortterm.trade.{name}",
                    apply=lambda profile, key=name, item=value: profile.update(
                        {key: item}
                    ),
                )
            )
    for value in _values(anomaly["search"]["max_penalty"]):
        profiles.append(
            _with_mutation(
                base,
                mutation_path="anomaly.max_penalty",
                apply=lambda profile, item=value: profile.update(
                    {"max_penalty": item}
                ),
            )
        )
    for short_weight in _values(anomaly["search"]["short_flow_weight"]):
        profiles.append(
            _with_mutation(
                base,
                mutation_path="anomaly.composite_weights",
                apply=lambda profile, item=short_weight: profile[
                    "anomaly_parameters"
                ].update(
                    {
                        "composite_weights": {
                            "short_flow": item,
                            "loan_balance": 100.0 - item,
                        }
                    }
                ),
            )
        )
    window_search = anomaly["search"]["short_window_weights"]
    for today in _values(window_search["today"]):
        for five_day in _values(window_search["five_day"]):
            twenty_day = 100.0 - today - five_day
            if twenty_day not in _values(window_search["twenty_day"]):
                continue
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path="anomaly.short_window_weights",
                    apply=lambda profile, a=today, b=five_day, c=twenty_day: profile[
                        "anomaly_parameters"
                    ].update(
                        {
                            "short_window_weights": {
                                "today": a,
                                "five_day": b,
                                "twenty_day": c,
                            }
                        }
                    ),
                )
            )
    for scale in _values(anomaly["search"]["risk_range_scale"]):
        profiles.append(
            _with_mutation(
                base,
                mutation_path="anomaly.risk_range_scale",
                apply=lambda profile, value=scale: profile[
                    "anomaly_parameters"
                ].update(
                    {
                        "short_ratio_risk_full_pct": round(
                            10.0 + (40.0 - 10.0) * value,
                            6,
                        ),
                        "short_value_ratio_risk_full_pct": round(
                            10.0 + (40.0 - 10.0) * value,
                            6,
                        ),
                        "short_value_multiple_risk_full": round(
                            2.0 + (6.0 - 2.0) * value,
                            6,
                        ),
                        "loan_change_risk_full_pct": round(
                            10.0 + (50.0 - 10.0) * value,
                            6,
                        ),
                    }
                ),
            )
        )
    return _deduplicated(profiles)


def _interaction_sample_count(
    config: dict[str, Any],
    *,
    lane: str,
) -> int:
    search = config.get("evaluation", {}).get("search", {})
    key = f"{lane}_interaction_profiles"
    try:
        value = int(search.get(key, 64))
    except (TypeError, ValueError):
        value = 64
    return max(0, min(256, value))


def build_shortterm_search_profiles(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    resolved = _resolved_config(config)
    coordinates = build_shortterm_coordinate_profiles(resolved)
    valid_coordinates = [
        profile
        for profile in coordinates
        if _profile_constraints_hold(profile, lane="shortterm")
    ]
    interactions = _build_interaction_profiles(
        coordinates,
        lane="shortterm",
        sample_count=_interaction_sample_count(resolved, lane="shortterm"),
    )
    return _deduplicated([*valid_coordinates, *interactions])


def build_recent_shortterm_outer_weight_profiles(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Return the exact configured profile set for recent-window selection."""

    resolved = _resolved_config(config)
    return [
        profile
        for profile in build_shortterm_search_profiles(resolved)
        if not profile.get("mutation_paths")
        or list(profile.get("mutation_paths") or [])
        == [RECENT_SHORTTERM_OUTER_WEIGHTS_PATH]
    ]


def build_shortterm_buy_activity_profiles(
    config: dict[str, Any] | None = None,
    *,
    base_profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build the small 3x3x3 BUY-activity grid on one fixed score profile."""

    resolved = _resolved_config(config)
    base = deepcopy(base_profile or build_default_shortterm_profile(resolved))
    trade = resolved["shortterm"]["trade"]
    overlay_search = resolved["daily_overlay"]["search"]
    profiles: list[dict[str, Any]] = []
    for strong_threshold, minimum_score, minimum_rr in product(
        _values(overlay_search["shortterm_new_buy_anchor_strength"]),
        _values(trade["search"]["minimum_total_score"]),
        _values(trade["search"]["minimum_risk_reward"]),
    ):
        candidate = deepcopy(base)
        candidate["minimum_total_score"] = minimum_score
        candidate["minimum_risk_reward"] = minimum_rr
        candidate["maximum_positions"] = int(
            trade["defaults"]["maximum_positions"]
        )
        candidate["maximum_new_buys_per_day"] = int(
            trade["defaults"]["maximum_new_buys_per_day"]
        )
        candidate["maximum_new_buys_per_cycle"] = int(
            trade["defaults"]["maximum_new_buys_per_cycle"]
        )
        overlay = candidate["daily_overlay_parameters"]
        overlay["shortterm"]["minimum_total_score"][
            "maximum_anchor_deviation"
        ] = 0.0
        counts = overlay["shortterm"]["new_buy_count"]
        counts["zero_count_market_strength"] = 50.0
        counts["anchor_market_strength"] = strong_threshold
        counts["maximum_multiplier"] = 2.0
        candidate["mutation_paths"] = [
            "allocation.daily_overlay.shortterm.new_buy_anchor_strength",
            "shortterm.trade.minimum_total_score",
            "shortterm.trade.minimum_risk_reward",
        ]
        candidate["profile_id"] = (
            f"{resolved['policy_key']}:short:buy-activity={_fingerprint(candidate)}"
        )
        profiles.append(candidate)
    return _deduplicated(profiles)


def build_default_longterm_profile(
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved = _resolved_config(config)
    scoring = resolved["longterm"]["scoring"]["defaults"]
    portfolio = resolved["longterm"]["portfolio"]["defaults"]
    anomaly = resolved["anomaly"]["defaults"]
    evaluation = resolved["evaluation"]
    return {
        "profile_id": f"{resolved['policy_key']}:long:default",
        "mutation_paths": [],
        "outer_weights": {
            "industry_turnaround": scoring["industry_turnaround_weight"],
            "stock_recovery": scoring["stock_recovery_weight"],
            "liquidity_stability": scoring["liquidity_stability_weight"],
        },
        "longterm_scoring_parameters": deepcopy(scoring),
        "anomaly_parameters": {
            key: deepcopy(value)
            for key, value in anomaly.items()
            if key
            not in {
                "max_penalty",
                "direct_sell_enabled",
            }
        },
        "max_penalty": anomaly["max_penalty"],
        "allocation_parameters": _default_allocation_parameters(resolved),
        "daily_overlay_parameters": _default_daily_overlay_parameters(
            resolved
        ),
        "minimum_score": portfolio["watch_score"],
        **deepcopy(portfolio),
        "round_trip_cost_bps": evaluation["longterm"]["round_trip_cost_bps"],
        "turnover_penalty": evaluation["longterm"]["turnover_penalty"],
        **deepcopy(evaluation["selection"]),
    }


def build_longterm_coordinate_profiles(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    resolved = _resolved_config(config)
    base = build_default_longterm_profile(resolved)
    scoring_search = resolved["longterm"]["scoring"]["search"]
    portfolio_search = resolved["longterm"]["portfolio"]["search"]
    anomaly = resolved["anomaly"]
    profiles: list[dict[str, Any]] = [base]
    outer_values = _values(scoring_search["outer_weight"])
    for industry in outer_values:
        for recovery in outer_values:
            liquidity = 100.0 - industry - recovery
            if liquidity not in outer_values:
                continue
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path="longterm.scoring.outer_weights",
                    apply=lambda profile, a=industry, b=recovery, c=liquidity: profile.update(
                        {
                            "outer_weights": {
                                "industry_turnaround": a,
                                "stock_recovery": b,
                                "liquidity_stability": c,
                            }
                        }
                    ),
                )
            )
    for section in ("industry", "stock_recovery", "liquidity_stability"):
        for name, default_value in base["longterm_scoring_parameters"][
            section
        ].items():
            if "multiplier" in name or "weight" in name:
                scale_spec = scoring_search["inner_multiplier_scale"]
            elif (
                "bonus" in name
                or "penalty" in name
                or name == "base_score"
            ):
                scale_spec = scoring_search["inner_adjustment_scale"]
            else:
                scale_spec = scoring_search["inner_range_scale"]
            for scale in _values(scale_spec):
                weight_group = _LONGTERM_FALLBACK_WEIGHT_GROUPS.get(section)
                if weight_group is not None and name in weight_group:
                    base_weights = {
                        field: float(
                            base["longterm_scoring_parameters"][section][field]
                        )
                        for field in weight_group
                    }
                    normalized_weights = _normalized_component_mutation(
                        base_weights,
                        key=name,
                        value=float(default_value) * scale,
                        total=1.0,
                    )
                    apply = (
                        lambda profile, key=section, values=normalized_weights: profile[
                            "longterm_scoring_parameters"
                        ][key].update(values)
                    )
                else:
                    apply = (
                        lambda profile, key=section, field=name, value=scale, default=default_value: profile[
                            "longterm_scoring_parameters"
                        ][key].update(
                            {field: round(float(default) * value, 6)}
                        )
                    )
                profiles.append(
                    _with_mutation(
                        base,
                        mutation_path=f"longterm.scoring.{section}.{name}",
                        apply=apply,
                    )
                )
    for name, spec in portfolio_search.items():
        for value in _values(spec):
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path=f"longterm.portfolio.{name}",
                    apply=lambda profile, key=name, item=value: profile.update(
                        {key: item}
                    ),
                )
            )
    for value in _values(anomaly["search"]["max_penalty"]):
        profiles.append(
            _with_mutation(
                base,
                mutation_path="anomaly.max_penalty",
                apply=lambda profile, item=value: profile.update(
                    {"max_penalty": item}
                ),
            )
        )
    for short_weight in _values(anomaly["search"]["short_flow_weight"]):
        profiles.append(
            _with_mutation(
                base,
                mutation_path="anomaly.composite_weights",
                apply=lambda profile, item=short_weight: profile[
                    "anomaly_parameters"
                ].update(
                    {
                        "composite_weights": {
                            "short_flow": item,
                            "loan_balance": 100.0 - item,
                        }
                    }
                ),
            )
        )
    window_search = anomaly["search"]["short_window_weights"]
    for today in _values(window_search["today"]):
        for five_day in _values(window_search["five_day"]):
            twenty_day = 100.0 - today - five_day
            if twenty_day not in _values(window_search["twenty_day"]):
                continue
            profiles.append(
                _with_mutation(
                    base,
                    mutation_path="anomaly.short_window_weights",
                    apply=lambda profile, a=today, b=five_day, c=twenty_day: profile[
                        "anomaly_parameters"
                    ].update(
                        {
                            "short_window_weights": {
                                "today": a,
                                "five_day": b,
                                "twenty_day": c,
                            }
                        }
                    ),
                )
            )
    for scale in _values(anomaly["search"]["risk_range_scale"]):
        profiles.append(
            _with_mutation(
                base,
                mutation_path="anomaly.risk_range_scale",
                apply=lambda profile, value=scale: profile[
                    "anomaly_parameters"
                ].update(
                    {
                        "short_ratio_risk_full_pct": round(
                            10.0 + (40.0 - 10.0) * value,
                            6,
                        ),
                        "short_value_ratio_risk_full_pct": round(
                            10.0 + (40.0 - 10.0) * value,
                            6,
                        ),
                        "short_value_multiple_risk_full": round(
                            2.0 + (6.0 - 2.0) * value,
                            6,
                        ),
                        "loan_change_risk_full_pct": round(
                            10.0 + (50.0 - 10.0) * value,
                            6,
                        ),
                    }
                ),
            )
        )
    return _deduplicated(profiles)


def build_longterm_search_profiles(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    resolved = _resolved_config(config)
    coordinates = build_longterm_coordinate_profiles(resolved)
    valid_coordinates = [
        profile
        for profile in coordinates
        if _profile_constraints_hold(profile, lane="longterm")
    ]
    interactions = _build_interaction_profiles(
        coordinates,
        lane="longterm",
        sample_count=_interaction_sample_count(resolved, lane="longterm"),
    )
    return _deduplicated([*valid_coordinates, *interactions])


def build_default_allocation_profile(
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved = _resolved_config(config)
    return {
        "profile_id": f"{resolved['policy_key']}:allocation:default",
        "mutation_paths": [],
        "allocation_parameters": _default_allocation_parameters(resolved),
        "daily_overlay_parameters": _default_daily_overlay_parameters(
            resolved
        ),
        **deepcopy(resolved["evaluation"]["selection"]),
    }


def build_allocation_coordinate_profiles(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    resolved = _resolved_config(config)
    base = build_default_allocation_profile(resolved)
    return _deduplicated(
        [
            base,
            *_allocation_coordinate_profiles(base, resolved),
            *_daily_overlay_coordinate_profiles(base, resolved),
        ]
    )


def build_allocation_search_profiles(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    resolved = _resolved_config(config)
    coordinates = build_allocation_coordinate_profiles(resolved)
    valid_coordinates = [
        profile
        for profile in coordinates
        if _profile_constraints_hold(profile, lane="allocation")
    ]
    interactions = _build_interaction_profiles(
        coordinates,
        lane="allocation",
        sample_count=_interaction_sample_count(
            resolved,
            lane="shared_allocation",
        ),
    )
    return _deduplicated([*valid_coordinates, *interactions])


def searched_parameter_paths(
    config: dict[str, Any] | None = None,
) -> dict[str, list[str]]:
    short_profiles = build_shortterm_coordinate_profiles(config)
    long_profiles = build_longterm_coordinate_profiles(config)
    allocation_profiles = build_allocation_coordinate_profiles(config)
    return {
        "shortterm": sorted(
            {
                path
                for profile in short_profiles
                for path in profile.get("mutation_paths", [])
            }
        ),
        "longterm": sorted(
            {
                path
                for profile in long_profiles
                for path in profile.get("mutation_paths", [])
            }
        ),
        "shared_allocation": sorted(
            {
                path
                for profile in allocation_profiles
                for path in profile.get("mutation_paths", [])
            }
        ),
    }
