from __future__ import annotations

import argparse
import gzip
import io
import json
import sys
from copy import deepcopy
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.simulation_service import (
    prepare_shortterm_simulation_base,
    validate_shortterm_simulation_base_identity,
)
from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.evaluation_harness import (
    evaluate_shortterm_public_base_profile,
)
from domains.strategy_parameters.profile_search import (
    build_default_shortterm_profile,
    build_shortterm_search_profiles,
)
from domains.strategy_parameters.promotion_policy import (
    canonical_fingerprint,
    write_json_atomic,
)


SHADOW_SCHEMA_VERSION = 1
MAX_SHADOW_UNIVERSE_COUNT = 1_000
MAX_COMPRESSED_INPUT_BYTES = 40 * 1024 * 1024
MAX_DECOMPRESSED_INPUT_BYTES = 160 * 1024 * 1024
TOP_PROFILE_COUNT = 5
LEGACY_FINAL_CROSS_TOP_PER_STAGE = 3
PATTERN_FINAL_CROSS_TOP_PER_STAGE = 2
PATTERN_COMPONENT_MIN = 5.0
PATTERN_COMPONENT_MAX = 30.0
PATTERN_COMPONENT_STEP = 5.0
PATTERN_COMPONENT_KEYS = {
    "slope20": "slope20_weight",
    "slope60": "slope60_weight",
    "gap20": "gap20_weight",
    "gap60": "gap60_weight",
    "pullback": "pullback_weight",
    "rebound": "rebound_weight",
    "atr": "atr_weight",
    "volume": "volume_full_weight",
}


def _numeric_values(spec: dict[str, Any]) -> list[float]:
    explicit = spec.get("values")
    if isinstance(explicit, list):
        return [float(value) for value in explicit]
    minimum = float(spec["min"])
    maximum = float(spec["max"])
    step = float(spec["step"])
    values: list[float] = []
    current = minimum
    while current <= maximum + step / 1000.0:
        values.append(round(current, 6))
        current += step
    return values


class _CappedBinaryReader(io.RawIOBase):
    def __init__(self, source: Any, *, max_bytes: int) -> None:
        self._source = source
        self._max_bytes = max_bytes
        self._bytes_read = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: bytearray) -> int:
        remaining = self._max_bytes - self._bytes_read
        requested = min(len(buffer), max(1, remaining + 1))
        data = self._source.read(requested)
        if self._bytes_read + len(data) > self._max_bytes:
            raise ValueError("shortterm shadow base exceeds the decompressed byte cap")
        size = len(data)
        buffer[:size] = data
        self._bytes_read += size
        return size


def _load_base(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"shortterm shadow base is missing: {path}")
    compressed = path.suffix.lower() == ".gz"
    input_cap = (
        MAX_COMPRESSED_INPUT_BYTES if compressed else MAX_DECOMPRESSED_INPUT_BYTES
    )
    if path.stat().st_size > input_cap:
        raise ValueError("shortterm shadow base exceeds the input byte cap")
    try:
        if compressed:
            with gzip.open(path, "rb") as compressed_source:
                capped_source = _CappedBinaryReader(
                    compressed_source,
                    max_bytes=MAX_DECOMPRESSED_INPUT_BYTES,
                )
                with io.BufferedReader(capped_source) as buffered_source:
                    with io.TextIOWrapper(
                        buffered_source,
                        encoding="utf-8-sig",
                    ) as text_source:
                        payload = json.load(text_source)
        else:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("shortterm shadow base is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError("shortterm shadow base must be an object")
    return payload


def _profile_body(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        key: deepcopy(value)
        for key, value in profile.items()
        if key not in {"profile_id", "mutation_paths", "search_kind"}
    }


def _seal_profile(
    profile: dict[str, Any],
    *,
    stage: str,
    mutation_paths: Iterable[str],
) -> dict[str, Any]:
    sealed = deepcopy(profile)
    sealed["mutation_paths"] = sorted(set(mutation_paths))
    sealed["search_kind"] = "exact_internal_shadow"
    fingerprint = canonical_fingerprint(_profile_body(sealed))
    sealed["profile_id"] = f"shortterm-shadow:{stage}:{fingerprint[:16]}"
    return sealed


def _outer_profiles(
    config: dict[str, Any],
    default_profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    target = "shortterm.scoring.final.outer_weights"
    profiles = [
        deepcopy(profile)
        for profile in build_shortterm_search_profiles(config)
        if not profile.get("mutation_paths")
        or list(profile.get("mutation_paths") or []) == [target]
    ]
    if default_profile is not None:
        evaluated_cost_bps = float(default_profile.get("round_trip_cost_bps") or 40.0)
        for profile in profiles:
            profile["round_trip_cost_bps"] = evaluated_cost_bps
    if len(profiles) != 37:
        raise ValueError(f"outer shadow grid must contain 37 profiles, got {len(profiles)}")
    return profiles


def _rs_profiles(
    config: dict[str, Any],
    outer_winner: dict[str, Any],
) -> list[dict[str, Any]]:
    spec = config["shortterm"]["scoring"]["rs"]["search"]["gap_weight"]
    profiles: list[dict[str, Any]] = []
    for gap_weight in _numeric_values(spec):
        profile = deepcopy(outer_winner)
        profile["rs_parameters"].update(
            {
                "gap_weight": gap_weight,
                "similarity_weight": round(100.0 - gap_weight, 6),
            }
        )
        profiles.append(
            _seal_profile(
                profile,
                stage="rs",
                mutation_paths=(
                    "shortterm.scoring.final.outer_weights",
                    "shortterm.scoring.rs.gap_weight",
                ),
            )
        )
    return _deduplicated(profiles)


def _quality_profiles(
    config: dict[str, Any],
    rs_winner: dict[str, Any],
) -> list[dict[str, Any]]:
    spec = config["shortterm"]["scoring"]["quality"]["search"][
        "component_weight"
    ]
    values = _numeric_values(spec)
    profiles: list[dict[str, Any]] = []
    for atr, gap20, gap60, volume in product(values, repeat=4):
        if abs(atr + gap20 + gap60 + volume - 100.0) > 1e-9:
            continue
        profile = deepcopy(rs_winner)
        profile["quality_parameters"].update(
            {
                "atr_weight": atr,
                "gap20_weight": gap20,
                "gap60_weight": gap60,
                "volume_weight": volume,
            }
        )
        profiles.append(
            _seal_profile(
                profile,
                stage="quality",
                mutation_paths=(
                    "shortterm.scoring.final.outer_weights",
                    "shortterm.scoring.rs.gap_weight",
                    "shortterm.scoring.quality.component_weights.atr",
                    "shortterm.scoring.quality.component_weights.gap20",
                    "shortterm.scoring.quality.component_weights.gap60",
                    "shortterm.scoring.quality.component_weights.volume",
                ),
            )
        )
    profiles = _deduplicated(profiles)
    if len(profiles) != 231:
        raise ValueError(
            f"quality shadow grid must contain 231 profiles, got {len(profiles)}"
        )
    return profiles


def _pattern_component_weights(profile: dict[str, Any]) -> dict[str, float]:
    parameters = profile.get("pattern_parameters")
    if not isinstance(parameters, dict):
        raise ValueError("pattern parameters are missing")
    return {
        key: float(parameters[consumer_key])
        for key, consumer_key in PATTERN_COMPONENT_KEYS.items()
    }


def _apply_pattern_component_weights(
    profile: dict[str, Any],
    weights: dict[str, float],
) -> None:
    parameters = profile["pattern_parameters"]
    full = float(parameters["volume_full_weight"])
    partial = float(parameters["volume_partial_weight"])
    partial_ratio = partial / full if full > 0 else 0.6
    for key, value in weights.items():
        parameters[PATTERN_COMPONENT_KEYS[key]] = round(float(value), 6)
    parameters["volume_partial_weight"] = round(
        float(weights["volume"]) * partial_ratio,
        6,
    )


def _proportionally_rebalanced_pattern(
    weights: dict[str, float],
    *,
    target: str,
    target_value: float,
) -> dict[str, float] | None:
    if not PATTERN_COMPONENT_MIN <= target_value <= PATTERN_COMPONENT_MAX:
        return None
    result = dict(weights)
    delta = target_value - result[target]
    if abs(delta) <= 1e-9:
        return result
    result[target] = target_value
    others = [key for key in result if key != target]
    if delta > 0:
        slack = {key: result[key] - PATTERN_COMPONENT_MIN for key in others}
        direction = -1.0
    else:
        slack = {key: PATTERN_COMPONENT_MAX - result[key] for key in others}
        direction = 1.0
    available = sum(max(0.0, value) for value in slack.values())
    required = abs(delta)
    if available + 1e-9 < required:
        return None
    for key in others:
        share = required * max(0.0, slack[key]) / available
        result[key] += direction * share
    result = {key: round(value, 6) for key, value in result.items()}
    correction = round(100.0 - sum(result.values()), 6)
    for key in others:
        corrected = round(result[key] + correction, 6)
        if PATTERN_COMPONENT_MIN <= corrected <= PATTERN_COMPONENT_MAX:
            result[key] = corrected
            break
    if (
        abs(sum(result.values()) - 100.0) > 1e-6
        or any(
            value < PATTERN_COMPONENT_MIN - 1e-9
            or value > PATTERN_COMPONENT_MAX + 1e-9
            for value in result.values()
        )
    ):
        return None
    return result


def _pattern_coarse_profiles(
    config: dict[str, Any],
    quality_winner: dict[str, Any],
) -> list[dict[str, Any]]:
    del config
    baseline = _pattern_component_weights(quality_winner)
    profiles = [deepcopy(quality_winner)]
    for key in PATTERN_COMPONENT_KEYS:
        for direction in (-1.0, 1.0):
            weights = _proportionally_rebalanced_pattern(
                baseline,
                target=key,
                target_value=baseline[key] + direction * PATTERN_COMPONENT_STEP,
            )
            if weights is None:
                continue
            profile = deepcopy(quality_winner)
            _apply_pattern_component_weights(profile, weights)
            profiles.append(
                _seal_profile(
                    profile,
                    stage="pattern-coarse",
                    mutation_paths=(
                        *list(quality_winner.get("mutation_paths") or []),
                        f"shortterm.scoring.pattern.component_weights.{key}",
                    ),
                )
            )
    return _deduplicated(profiles)


def _pattern_pairwise_profiles(
    config: dict[str, Any],
    coarse_winner: dict[str, Any],
) -> list[dict[str, Any]]:
    del config
    baseline = _pattern_component_weights(coarse_winner)
    profiles = [deepcopy(coarse_winner)]
    for donor in PATTERN_COMPONENT_KEYS:
        for receiver in PATTERN_COMPONENT_KEYS:
            if donor == receiver:
                continue
            delta = min(
                PATTERN_COMPONENT_STEP,
                baseline[donor] - PATTERN_COMPONENT_MIN,
                PATTERN_COMPONENT_MAX - baseline[receiver],
            )
            if delta <= 1e-9:
                continue
            weights = dict(baseline)
            weights[donor] = round(weights[donor] - delta, 6)
            weights[receiver] = round(weights[receiver] + delta, 6)
            profile = deepcopy(coarse_winner)
            _apply_pattern_component_weights(profile, weights)
            profiles.append(
                _seal_profile(
                    profile,
                    stage="pattern-pairwise",
                    mutation_paths=(
                        *list(coarse_winner.get("mutation_paths") or []),
                        f"shortterm.scoring.pattern.component_weights.{donor}",
                        f"shortterm.scoring.pattern.component_weights.{receiver}",
                    ),
                )
            )
    return _deduplicated(profiles)


def _deduplicated(profiles: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for profile in profiles:
        fingerprint = canonical_fingerprint(_profile_body(profile))
        unique.setdefault(fingerprint, profile)
    return list(unique.values())


def _compact_result(result: dict[str, Any]) -> dict[str, Any]:
    return {
        key: deepcopy(result.get(key))
        for key in (
            "objective",
            "cumulative_return_pct",
            "max_drawdown_pct",
            "trade_count",
            "total_sessions",
            "traded_sessions",
            "no_trade_sessions",
            "win_rate_pct",
            "average_trade_return_pct",
            "cost_bps",
            "portfolio_contract",
        )
    }


def _selection_key(row: dict[str, Any]) -> tuple[float, float, float, int, str]:
    result = row["result"]

    def metric(name: str, fallback: float) -> float:
        value = result.get(name)
        try:
            return float(value) if value is not None else fallback
        except (TypeError, ValueError):
            return fallback

    return (
        metric("objective", -1e12),
        metric("cumulative_return_pct", -1e12),
        metric("max_drawdown_pct", -1e12),
        int(result.get("trade_count") or 0),
        str(row["profile_id"]),
    )


def _run_exact_stage(
    *,
    name: str,
    profiles: list[dict[str, Any]],
    prepared_base: dict[str, Any],
    window_sessions: int,
    session_dates: Iterable[str] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    evaluated: list[dict[str, Any]] = []
    for profile in profiles:
        result = evaluate_shortterm_public_base_profile(
            None,
            profile,
            window_sessions=window_sessions,
            prepared_base=prepared_base,
            session_dates=session_dates,
        )
        evaluated.append(
            {
                "profile_id": str(profile.get("profile_id") or "unnamed"),
                "profile_fingerprint": canonical_fingerprint(_profile_body(profile)),
                "profile": profile,
                "result": _compact_result(result),
            }
        )
    evaluated.sort(key=_selection_key, reverse=True)
    winner = evaluated[0]
    top = evaluated[:TOP_PROFILE_COUNT]
    baseline = next(
        (
            row
            for row in evaluated
            if not list(row["profile"].get("mutation_paths") or [])
        ),
        None,
    )
    report = {
        "stage": name,
        "status": "shadow_selected",
        "candidate_count": len(evaluated),
        "winner_profile_id": winner["profile_id"],
        "winner_profile_fingerprint": winner["profile_fingerprint"],
        "winner_result": deepcopy(winner["result"]),
        "baseline_result": (
            deepcopy(baseline["result"]) if baseline is not None else None
        ),
        "beats_checked_in_baseline": (
            float(winner["result"]["objective"])
            > float(baseline["result"]["objective"]) + 1e-12
            if baseline is not None
            else None
        ),
        "top_results": [
            {
                "rank": rank,
                "profile_id": row["profile_id"],
                "profile_fingerprint": row["profile_fingerprint"],
                **deepcopy(row["result"]),
            }
            for rank, row in enumerate(top, 1)
        ],
    }
    return deepcopy(winner["profile"]), [deepcopy(row["profile"]) for row in top], report


def run_staged_exact_search(
    *,
    config: dict[str, Any],
    default_profile: dict[str, Any],
    prepared_base: dict[str, Any],
    window_sessions: int,
    session_dates: Iterable[str] | None = None,
    learn_pattern_components: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    dates = list(session_dates) if session_dates is not None else None
    outer_winner, outer_top, outer_report = _run_exact_stage(
        name="outer_weights",
        profiles=_outer_profiles(config, default_profile),
        prepared_base=prepared_base,
        window_sessions=window_sessions,
        session_dates=dates,
    )
    rs_winner, rs_top, rs_report = _run_exact_stage(
        name="rs_gap_similarity",
        profiles=_rs_profiles(config, outer_winner),
        prepared_base=prepared_base,
        window_sessions=window_sessions,
        session_dates=dates,
    )
    quality_winner, quality_top, quality_report = _run_exact_stage(
        name="quality_components",
        profiles=_quality_profiles(config, rs_winner),
        prepared_base=prepared_base,
        window_sessions=window_sessions,
        session_dates=dates,
    )
    if not learn_pattern_components:
        final_winner, _final_top, final_report = _run_exact_stage(
            name="exact_cross_replay",
            profiles=_legacy_final_cross_profiles(
                default_profile=default_profile,
                outer_top=outer_top,
                rs_top=rs_top,
                quality_top=quality_top,
            ),
            prepared_base=prepared_base,
            window_sessions=window_sessions,
            session_dates=dates,
        )
        return final_winner, [
            outer_report,
            rs_report,
            quality_report,
            final_report,
        ]
    pattern_coarse_winner, _pattern_coarse_top, pattern_coarse_report = (
        _run_exact_stage(
            name="pattern_components_coarse",
            profiles=_pattern_coarse_profiles(config, quality_winner),
            prepared_base=prepared_base,
            window_sessions=window_sessions,
            session_dates=dates,
        )
    )
    _pattern_winner, pattern_top, pattern_pairwise_report = _run_exact_stage(
        name="pattern_components_pairwise",
        profiles=_pattern_pairwise_profiles(config, pattern_coarse_winner),
        prepared_base=prepared_base,
        window_sessions=window_sessions,
        session_dates=dates,
    )
    final_winner, _final_top, final_report = _run_exact_stage(
        name="exact_cross_replay",
        profiles=_final_cross_profiles(
            default_profile=default_profile,
            outer_top=outer_top,
            rs_top=rs_top,
            quality_top=quality_top,
            pattern_top=pattern_top,
        ),
        prepared_base=prepared_base,
        window_sessions=window_sessions,
        session_dates=dates,
    )
    return final_winner, [
        outer_report,
        rs_report,
        quality_report,
        pattern_coarse_report,
        pattern_pairwise_report,
        final_report,
    ]


def _legacy_final_cross_profiles(
    *,
    default_profile: dict[str, Any],
    outer_top: list[dict[str, Any]],
    rs_top: list[dict[str, Any]],
    quality_top: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = [deepcopy(default_profile)]
    for outer, rs, quality in product(
        outer_top[:LEGACY_FINAL_CROSS_TOP_PER_STAGE],
        rs_top[:LEGACY_FINAL_CROSS_TOP_PER_STAGE],
        quality_top[:LEGACY_FINAL_CROSS_TOP_PER_STAGE],
    ):
        profile = deepcopy(default_profile)
        profile["outer_weights"] = deepcopy(outer["outer_weights"])
        profile["rs_parameters"] = deepcopy(rs["rs_parameters"])
        profile["quality_parameters"] = deepcopy(quality["quality_parameters"])
        profiles.append(
            _seal_profile(
                profile,
                stage="final",
                mutation_paths=(
                    "shortterm.scoring.final.outer_weights",
                    "shortterm.scoring.rs.gap_weight",
                    "shortterm.scoring.quality.component_weights",
                ),
            )
        )
    return _deduplicated(profiles)


def _final_cross_profiles(
    *,
    default_profile: dict[str, Any],
    outer_top: list[dict[str, Any]],
    rs_top: list[dict[str, Any]],
    quality_top: list[dict[str, Any]],
    pattern_top: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = [deepcopy(default_profile)]
    for outer, rs, quality, pattern in product(
        outer_top[:PATTERN_FINAL_CROSS_TOP_PER_STAGE],
        rs_top[:PATTERN_FINAL_CROSS_TOP_PER_STAGE],
        quality_top[:PATTERN_FINAL_CROSS_TOP_PER_STAGE],
        pattern_top[:PATTERN_FINAL_CROSS_TOP_PER_STAGE],
    ):
        profile = deepcopy(default_profile)
        profile["outer_weights"] = deepcopy(outer["outer_weights"])
        profile["rs_parameters"] = deepcopy(rs["rs_parameters"])
        profile["quality_parameters"] = deepcopy(quality["quality_parameters"])
        profile["pattern_parameters"] = deepcopy(pattern["pattern_parameters"])
        profiles.append(
            _seal_profile(
                profile,
                stage="final",
                mutation_paths=(
                    "shortterm.scoring.final.outer_weights",
                    "shortterm.scoring.rs.gap_weight",
                    "shortterm.scoring.quality.component_weights",
                    "shortterm.scoring.pattern.component_weights",
                ),
            )
        )
    return _deduplicated(profiles)


def run_internal_shadow(
    base_payload: dict[str, Any],
    *,
    window_sessions: int = 63,
    learn_pattern_components: bool = False,
) -> dict[str, Any]:
    if window_sessions not in {21, 63, 126, 252}:
        raise ValueError("shadow window_sessions must be 21, 63, 126, or 252")
    base_identity = validate_shortterm_simulation_base_identity(base_payload)
    if int(base_identity["universe_count"]) > MAX_SHADOW_UNIVERSE_COUNT:
        raise ValueError("internal shadow learner is not approved above 1,000 symbols")
    prepared = prepare_shortterm_simulation_base(
        base_payload,
        window={21: "1m", 63: "3m", 126: "6m", 252: "1y"}[window_sessions],
    )
    config = load_premarket_parameter_config()
    default_profile = build_default_shortterm_profile(config)

    final_winner, stage_reports = run_staged_exact_search(
        config=config,
        default_profile=default_profile,
        prepared_base=prepared,
        window_sessions=window_sessions,
        learn_pattern_components=learn_pattern_components,
    )
    final_report = stage_reports[-1]
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    selected_net_positive = (
        float(final_report["winner_result"]["cumulative_return_pct"]) > 0.0
    )
    blockers = [
        "shadow_only_no_runtime_consumer",
        "walk_forward_out_of_sample_validation_required",
        "account_cash_pending_order_replay_required",
        "point_in_time_anomaly_evidence_required",
        "two_thousand_symbol_capacity_not_approved",
    ]
    if not selected_net_positive:
        blockers.append("selected_net_return_not_positive")
    report = {
        "schema_version": SHADOW_SCHEMA_VERSION,
        "generated_at": generated_at,
        "status": "shadow_selected",
        "mode": "shortterm_internal_parameters_shadow_only",
        "live_apply_allowed": False,
        "promotion_allowed": False,
        "window_sessions": window_sessions,
        "evaluation_contract": "public_recommendation_lifecycle_equal_weight_v1",
        "search_contract": {
            "all_metrics_from_exact_replay": True,
            "return_interpolation_used": False,
            "outer_grid": "all_36_plus_checked_in_fallback",
            "rs_grid": "gap_similarity_10",
            "quality_grid": "four_component_joint_231",
            "pattern_component_coarse": (
                "default_plus_or_minus_5_proportional"
                if learn_pattern_components
                else "disabled"
            ),
            "pattern_component_pairwise": (
                "ordered_donor_receiver_up_to_5"
                if learn_pattern_components
                else "disabled"
            ),
            "final_cross": (
                "top2_each_plus_checked_in_baseline"
                if learn_pattern_components
                else "top3_outer_rs_quality_plus_checked_in_baseline"
            ),
            "pattern_component_weights_learned": learn_pattern_components,
            "pattern_component_axes": (
                list(PATTERN_COMPONENT_KEYS) if learn_pattern_components else []
            ),
            "pattern_adjustments_learned": False,
            "pattern_ranges_learned": False,
            "anomaly_parameters_learned": False,
        },
        "base_identity": base_identity,
        "config_fingerprint": canonical_fingerprint(config),
        "stages": stage_reports,
        "selected_profile": final_winner,
        "selected_profile_fingerprint": canonical_fingerprint(
            _profile_body(final_winner)
        ),
        "selected_net_positive": selected_net_positive,
        "blockers": blockers,
    }
    report["artifact_fingerprint"] = canonical_fingerprint(report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run exact outer/RS/quality/bounded-pattern shortterm parameter "
            "learning in shadow mode."
        )
    )
    parser.add_argument("--shortterm-base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--window-sessions",
        type=int,
        choices=(21, 63, 126, 252),
        default=63,
    )
    parser.add_argument(
        "--learn-pattern-components",
        action="store_true",
        help="Enable the research-only bounded eight-component pattern search.",
    )
    args = parser.parse_args()
    report = run_internal_shadow(
        _load_base(args.shortterm_base),
        window_sessions=args.window_sessions,
        learn_pattern_components=args.learn_pattern_components,
    )
    write_json_atomic(args.output, report)
    print(
        json.dumps(
            {
                "status": report["status"],
                "output": str(args.output),
                "candidate_counts": [
                    stage["candidate_count"] for stage in report["stages"]
                ],
                "live_apply_allowed": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
