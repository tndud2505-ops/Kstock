from __future__ import annotations

import hashlib
import json
import math
import os
import uuid
from pathlib import Path
from statistics import mean, pstdev
from typing import Any

from domains.anomaly.scoring_policy import (
    normalize_anomaly_risk_weights,
    normalize_anomaly_score_parameters,
)
from domains.risk.premarket_parameter_policy import (
    normalize_allocation_parameters,
    normalize_daily_overlay_parameters,
)


LONGTERM_HORIZON_WEIGHTS = {"1m": 0.20, "3m": 0.50, "6m": 0.30}

AUTO_LIVE_MINIMUM_FOLDS = 5
SHADOW_MINIMUM_FOLDS = 3
DEFAULT_MAXIMUM_DRAWDOWN_PCT = 20.0
MINIMUM_CONSENSUS_RATIO = 0.60
REQUIRED_PROVENANCE_FLAGS = (
    "point_in_time_membership",
    "fees_slippage_included",
    "point_in_time_anomaly",
    "lookahead_free",
)

_LEGACY_ANOMALY_PARAMETER_FIELDS = {
    "short_window_weights",
    "composite_weights",
    "short_ratio_risk_start_pct",
    "short_ratio_risk_full_pct",
    "loan_change_risk_start_pct",
    "loan_change_risk_full_pct",
    "loan_requires_short_confirmation",
    "net_short_balance_enabled",
}
_ANOMALY_PARAMETER_FIELDS = _LEGACY_ANOMALY_PARAMETER_FIELDS | {
    "short_evidence_weights",
    "short_value_ratio_risk_start_pct",
    "short_value_ratio_risk_full_pct",
    "short_value_multiple_risk_start",
    "short_value_multiple_risk_full",
}
_ANOMALY_WINDOW_ALIASES = (
    ("short_today", "today"),
    ("short_5d", "five_day"),
    ("short_20d", "twenty_day"),
)


def canonical_fingerprint(value: Any) -> str:
    digest = hashlib.sha256()
    encoder = json.JSONEncoder(
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    for chunk in encoder.iterencode(value):
        digest.update(chunk.encode("utf-8"))
    return digest.hexdigest()


def write_json_atomic(path: str | Path, payload: dict[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(
        f".{target.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    )
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    return target


def _number(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(default)
    return parsed if math.isfinite(parsed) else float(default)


def _scope_net_return(scope: str, result: dict[str, Any]) -> float:
    if scope == "shortterm":
        return _number(result.get("cumulative_return_pct"))
    raw = result.get("average_net_return_pct")
    if not isinstance(raw, dict):
        return 0.0
    return sum(
        _number(raw.get(horizon)) * weight
        for horizon, weight in LONGTERM_HORIZON_WEIGHTS.items()
    )


def _scope_benchmark_excess(scope: str, result: dict[str, Any]) -> float | None:
    if scope != "longterm":
        return None
    raw = result.get("average_benchmark_excess_return_pct")
    if not isinstance(raw, dict):
        return 0.0
    return sum(
        _number(raw.get(horizon)) * weight
        for horizon, weight in LONGTERM_HORIZON_WEIGHTS.items()
    )


def _missing_longterm_horizons(result: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    for field, label in (
        ("candidate_count_by_horizon", "return"),
        ("benchmark_count_by_horizon", "benchmark"),
    ):
        counts = result.get(field)
        if not isinstance(counts, dict):
            missing.extend(
                f"{horizon}:{label}" for horizon in LONGTERM_HORIZON_WEIGHTS
            )
            continue
        missing.extend(
            f"{horizon}:{label}"
            for horizon in LONGTERM_HORIZON_WEIGHTS
            if int(counts.get(horizon) or 0) <= 0
        )
    return missing


def _conservative_lower_bound(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    average = mean(values)
    standard_error = pstdev(values) / math.sqrt(len(values))
    return round(average - 1.96 * standard_error, 6)


def normalize_complete_anomaly_subprofile(
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Normalize only complete anomaly profiles, including legacy aliases."""

    if not isinstance(profile, dict):
        raise ValueError("anomaly profile must be an object.")
    parameters = profile.get("anomaly_parameters")
    if not isinstance(parameters, dict) or profile.get("max_penalty") is None:
        raise ValueError("anomaly profile is missing.")
    if frozenset(parameters) not in {
        frozenset(_LEGACY_ANOMALY_PARAMETER_FIELDS),
        frozenset(_ANOMALY_PARAMETER_FIELDS),
    }:
        raise ValueError("anomaly parameter fields are incomplete or unknown.")
    windows = parameters.get("short_window_weights")
    if not isinstance(windows, dict) or len(windows) != 3:
        raise ValueError("anomaly short window fields are incomplete.")
    if any(
        sum(alias in windows for alias in aliases) != 1
        for aliases in _ANOMALY_WINDOW_ALIASES
    ):
        raise ValueError(
            "anomaly short window aliases are incomplete or ambiguous."
        )
    composite = parameters.get("composite_weights")
    if not isinstance(composite, dict) or set(composite) != {
        "short_flow",
        "loan_balance",
    }:
        raise ValueError("anomaly composite fields are incomplete or unknown.")
    try:
        return {
            "anomaly_parameters": normalize_anomaly_score_parameters(
                parameters
            ),
            "max_penalty": normalize_anomaly_risk_weights(
                {"max_penalty": profile["max_penalty"]}
            )["max_penalty"],
        }
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("anomaly profile normalization failed.") from exc


def _anomaly_subprofile(lane: dict[str, Any]) -> dict[str, Any] | None:
    profile = lane.get("profile_payload")
    if not isinstance(profile, dict):
        return None
    try:
        return normalize_complete_anomaly_subprofile(profile)
    except ValueError:
        return None


def _allocation_subprofile(lane: dict[str, Any]) -> dict[str, Any] | None:
    profile = lane.get("profile_payload")
    if not isinstance(profile, dict):
        return None
    try:
        return normalize_allocation_parameters(
            profile.get("allocation_parameters")
        )
    except (TypeError, ValueError, OverflowError):
        return None


def _daily_overlay_subprofile(lane: dict[str, Any]) -> dict[str, Any] | None:
    profile = lane.get("profile_payload")
    if not isinstance(profile, dict):
        return None
    try:
        return normalize_daily_overlay_parameters(
            profile.get("daily_overlay_parameters")
        )
    except (TypeError, ValueError, OverflowError):
        return None


def _coverage_blockers(
    *,
    scope: str,
    observation_count: int,
    input_coverage: dict[str, Any],
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    if observation_count <= 0:
        return [{"code": f"{scope}_no_observations"}]
    if scope == "longterm":
        if int(input_coverage.get("observations") or 0) < observation_count:
            blockers.append(
                {
                    "code": "longterm_incomplete_input_coverage",
                    "complete_observations": int(
                        input_coverage.get("observations") or 0
                    ),
                    "required_observations": observation_count,
                }
            )
        return blockers
    for name, raw in input_coverage.items():
        row = raw if isinstance(raw, dict) else {}
        complete = int(row.get("complete_observations") or 0)
        if complete < observation_count:
            blockers.append(
                {
                    "code": "shortterm_incomplete_raw_input_coverage",
                    "group": str(name),
                    "complete_observations": complete,
                    "required_observations": observation_count,
                }
            )
    return blockers


def _provenance_blockers(
    *,
    scope: str,
    provenance: dict[str, Any],
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    for flag in REQUIRED_PROVENANCE_FLAGS:
        if provenance.get(flag) is not True:
            blockers.append(
                {
                    "code": f"{scope}_provenance_not_ready",
                    "field": flag,
                }
            )
    for field in ("config_fingerprint", "evidence_fingerprint"):
        token = str(provenance.get(field) or "")
        if len(token) != 64:
            blockers.append(
                {
                    "code": f"{scope}_provenance_fingerprint_missing",
                    "field": field,
                }
            )
    return blockers


def evaluate_lane_promotion(
    *,
    scope: str,
    walk_forward: dict[str, Any],
    effectiveness: dict[str, Any],
    observation_count: int,
    input_coverage: dict[str, Any],
    provenance: dict[str, Any],
    maximum_drawdown_pct: float = DEFAULT_MAXIMUM_DRAWDOWN_PCT,
) -> dict[str, Any]:
    if scope not in {"shortterm", "longterm"}:
        raise ValueError("scope must be shortterm or longterm")
    blockers: list[dict[str, Any]] = []
    auto_live_blockers: list[dict[str, Any]] = []
    evaluated = [
        row
        for row in list(walk_forward.get("folds") or [])
        if isinstance(row, dict) and row.get("status") == "evaluated"
    ]
    evaluated_count = len(evaluated)
    if evaluated_count < SHADOW_MINIMUM_FOLDS:
        blockers.append(
            {
                "code": f"{scope}_insufficient_shadow_folds",
                "evaluated_folds": evaluated_count,
                "minimum_folds": SHADOW_MINIMUM_FOLDS,
            }
        )
    if evaluated_count < AUTO_LIVE_MINIMUM_FOLDS:
        auto_live_blockers.append(
            {
                "code": f"{scope}_insufficient_auto_live_folds",
                "evaluated_folds": evaluated_count,
                "minimum_folds": AUTO_LIVE_MINIMUM_FOLDS,
            }
        )

    consensus_payload = walk_forward.get("consensus_profile_payload")
    consensus_fingerprint = str(
        walk_forward.get("consensus_profile_fingerprint") or ""
    )
    if not isinstance(consensus_payload, dict):
        blockers.append({"code": f"{scope}_consensus_profile_missing"})
    elif canonical_fingerprint(consensus_payload) != consensus_fingerprint:
        blockers.append(
            {"code": f"{scope}_consensus_profile_fingerprint_mismatch"}
        )
    consensus_ratio = _number(walk_forward.get("consensus_ratio"))
    if consensus_ratio < MINIMUM_CONSENSUS_RATIO:
        blockers.append(
            {
                "code": f"{scope}_consensus_unstable",
                "consensus_ratio": round(consensus_ratio, 6),
                "minimum_ratio": MINIMUM_CONSENSUS_RATIO,
            }
        )

    if (
        effectiveness.get("status") != "effective"
        or effectiveness.get("dead_parameter_paths")
        or effectiveness.get("non_material_parameter_paths")
        or effectiveness.get("untested_parameter_paths")
    ):
        blockers.append(
            {
                "code": f"{scope}_parameter_effectiveness_incomplete",
                "status": effectiveness.get("status"),
                "dead_parameter_count": len(
                    effectiveness.get("dead_parameter_paths") or []
                ),
                "non_material_parameter_count": len(
                    effectiveness.get("non_material_parameter_paths") or []
                ),
                "untested_parameter_count": len(
                    effectiveness.get("untested_parameter_paths") or []
                ),
            }
        )
    blockers.extend(
        _coverage_blockers(
            scope=scope,
            observation_count=observation_count,
            input_coverage=input_coverage,
        )
    )
    blockers.extend(
        _provenance_blockers(scope=scope, provenance=provenance)
    )

    selected_net_returns: list[float] = []
    baseline_net_returns: list[float] = []
    paired_deltas: list[float] = []
    fold_selection_paired_deltas: list[float] = []
    drawdowns: list[float] = []
    benchmark_excess: list[float] = []
    final_holdout = (
        walk_forward.get("final_holdout")
        if isinstance(walk_forward.get("final_holdout"), dict)
        else {}
    )
    selected_test = (
        final_holdout.get("test")
        if isinstance(final_holdout.get("test"), dict)
        else {}
    )
    baseline_test = (
        final_holdout.get("baseline_test")
        if isinstance(final_holdout.get("baseline_test"), dict)
        else {}
    )
    if not final_holdout:
        blockers.append({"code": f"{scope}_final_holdout_missing"})
    elif not selected_test:
        blockers.append({"code": f"{scope}_final_holdout_test_missing"})
    elif final_holdout.get("eligible") is not True:
        blockers.append(
            {
                "code": f"{scope}_final_holdout_evidence_insufficient",
                "evidence_count": final_holdout.get("evidence_count"),
            }
        )
    holdout_fingerprint = str(final_holdout.get("profile_fingerprint") or "")
    if final_holdout and holdout_fingerprint != consensus_fingerprint:
        blockers.append(
            {"code": f"{scope}_final_holdout_profile_fingerprint_mismatch"}
        )
    if scope == "longterm" and selected_test:
        missing_horizons = _missing_longterm_horizons(selected_test)
        if missing_horizons:
            blockers.append(
                {
                    "code": "longterm_horizon_evidence_missing",
                    "missing_horizons": missing_horizons,
                }
            )
    if selected_test:
        selected_net = _scope_net_return(scope, selected_test)
        baseline_net = _scope_net_return(scope, baseline_test)
        selected_net_returns.append(selected_net)
        baseline_net_returns.append(baseline_net)
        paired_deltas.append(selected_net - baseline_net)
        drawdowns.append(_number(selected_test.get("max_drawdown_pct")))
        excess = _scope_benchmark_excess(scope, selected_test)
        if excess is not None:
            benchmark_excess.append(excess)
    for fold in evaluated:
        fold_selected_test = (
            fold.get("test") if isinstance(fold.get("test"), dict) else {}
        )
        fold_baseline_test = (
            fold.get("baseline_test")
            if isinstance(fold.get("baseline_test"), dict)
            else {}
        )
        if fold_selected_test and fold_baseline_test:
            fold_selection_paired_deltas.append(
                _scope_net_return(scope, fold_selected_test)
                - _scope_net_return(scope, fold_baseline_test)
            )

    average_net = (
        round(mean(selected_net_returns), 6)
        if selected_net_returns
        else None
    )
    average_baseline = (
        round(mean(baseline_net_returns), 6)
        if baseline_net_returns
        else None
    )
    average_delta = (
        round(mean(paired_deltas), 6)
        if paired_deltas
        else None
    )
    lower_bound = _conservative_lower_bound(fold_selection_paired_deltas)
    latest_net = selected_net_returns[-1] if selected_net_returns else None
    worst_drawdown = min(drawdowns) if drawdowns else None
    all_paired_positive = (
        bool(paired_deltas)
        and all(value > 0.0 for value in paired_deltas)
        and bool(fold_selection_paired_deltas)
        and all(value > 0.0 for value in fold_selection_paired_deltas)
    )

    if average_net is None or average_net <= 0.0:
        blockers.append(
            {
                "code": f"{scope}_oos_net_return_not_positive",
                "average_net_return_pct": average_net,
            }
        )
    if not all_paired_positive:
        blockers.append(
            {
                "code": f"{scope}_baseline_pair_not_positive",
                "final_holdout_paired_deltas": [
                    round(value, 6) for value in paired_deltas
                ],
                "fold_selection_paired_deltas": [
                    round(value, 6) for value in fold_selection_paired_deltas
                ],
            }
        )
    if lower_bound is None or lower_bound <= 0.0:
        blockers.append(
            {
                "code": f"{scope}_baseline_delta_lower_bound_not_positive",
                "lower_bound_pct": lower_bound,
            }
        )
    if latest_net is None or latest_net < 0.0:
        blockers.append(
            {
                "code": f"{scope}_final_holdout_negative",
                "final_holdout_net_return_pct": latest_net,
            }
        )
    drawdown_cap = abs(float(maximum_drawdown_pct))
    if worst_drawdown is None or worst_drawdown < -drawdown_cap:
        blockers.append(
            {
                "code": f"{scope}_maximum_drawdown_exceeded",
                "worst_drawdown_pct": worst_drawdown,
                "maximum_drawdown_pct": drawdown_cap,
            }
        )
    if scope == "longterm":
        average_excess = (
            round(mean(benchmark_excess), 6)
            if benchmark_excess
            else None
        )
        if average_excess is None or average_excess <= 0.0:
            blockers.append(
                {
                    "code": "longterm_benchmark_excess_not_positive",
                    "average_benchmark_excess_return_pct": average_excess,
                }
            )
    else:
        average_excess = None

    shadow_eligible = not blockers and evaluated_count >= SHADOW_MINIMUM_FOLDS
    auto_live_allowed = (
        shadow_eligible
        and evaluated_count >= AUTO_LIVE_MINIMUM_FOLDS
        and not auto_live_blockers
    )
    status = (
        "auto_live_eligible"
        if auto_live_allowed
        else "shadow_eligible"
        if shadow_eligible
        else "rejected"
    )
    return {
        "scope": scope,
        "status": status,
        "shadow_eligible": shadow_eligible,
        "auto_live_allowed": auto_live_allowed,
        "blockers": blockers,
        "auto_live_blockers": auto_live_blockers,
        "profile_id": walk_forward.get("consensus_profile_id"),
        "profile_payload": consensus_payload,
        "profile_fingerprint": consensus_fingerprint or None,
        "baseline_profile_id": walk_forward.get("baseline_profile_id"),
        "baseline_profile_fingerprint": walk_forward.get(
            "baseline_profile_fingerprint"
        ),
        "metrics": {
            "evaluated_folds": evaluated_count,
            "minimum_shadow_folds": SHADOW_MINIMUM_FOLDS,
            "minimum_auto_live_folds": AUTO_LIVE_MINIMUM_FOLDS,
            "consensus_ratio": round(consensus_ratio, 6),
            "average_oos_net_return_pct": average_net,
            "average_baseline_net_return_pct": average_baseline,
            "average_paired_delta_pct": average_delta,
            "final_holdout_paired_delta_pct": (
                round(paired_deltas[0], 6) if paired_deltas else None
            ),
            "paired_delta_lower_bound_pct": lower_bound,
            "all_paired_deltas_positive": all_paired_positive,
            "final_holdout_net_return_pct": latest_net,
            "worst_max_drawdown_pct": worst_drawdown,
            "average_benchmark_excess_return_pct": average_excess,
        },
        "provenance": dict(provenance),
    }


def build_atomic_promotion_decision(
    *,
    policy_key: str,
    generated_at: str,
    config_fingerprint: str,
    shortterm: dict[str, Any],
    longterm: dict[str, Any],
    selection_contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    lanes = {
        "shortterm": shortterm,
        "longterm": longterm,
    }
    anomaly_subprofiles = {
        scope: _anomaly_subprofile(lane)
        for scope, lane in lanes.items()
    }
    anomaly_fingerprints = {
        scope: (
            canonical_fingerprint(profile)
            if profile is not None
            else None
        )
        for scope, profile in anomaly_subprofiles.items()
    }
    shared_anomaly_ready = bool(
        all(anomaly_subprofiles.values())
        and len(set(anomaly_fingerprints.values())) == 1
    )
    shared_anomaly_fingerprint = (
        anomaly_fingerprints["shortterm"]
        if shared_anomaly_ready
        else None
    )
    allocation_subprofiles = {
        scope: _allocation_subprofile(lane)
        for scope, lane in lanes.items()
    }
    allocation_fingerprints = {
        scope: (
            canonical_fingerprint(profile)
            if profile is not None
            else None
        )
        for scope, profile in allocation_subprofiles.items()
    }
    shared_allocation_ready = bool(
        all(allocation_subprofiles.values())
        and len(set(allocation_fingerprints.values())) == 1
    )
    shared_allocation_fingerprint = (
        allocation_fingerprints["shortterm"]
        if shared_allocation_ready
        else None
    )
    daily_overlay_subprofiles = {
        scope: _daily_overlay_subprofile(lane)
        for scope, lane in lanes.items()
    }
    daily_overlay_fingerprints = {
        scope: (
            canonical_fingerprint(profile)
            if profile is not None
            else None
        )
        for scope, profile in daily_overlay_subprofiles.items()
    }
    shared_daily_overlay_ready = bool(
        all(daily_overlay_subprofiles.values())
        and len(set(daily_overlay_fingerprints.values())) == 1
    )
    shared_daily_overlay_fingerprint = (
        daily_overlay_fingerprints["shortterm"]
        if shared_daily_overlay_ready
        else None
    )
    deployment_fingerprints = {
        scope: str(lane.get("shared_deployment_profile_fingerprint") or "")
        for scope, lane in lanes.items()
    }
    deployment_components = {
        scope: lane.get("shared_deployment_components")
        for scope, lane in lanes.items()
    }
    shared_deployment_ready = bool(
        all(len(value) == 64 for value in deployment_fingerprints.values())
        and len(set(deployment_fingerprints.values())) == 1
        and all(isinstance(value, dict) for value in deployment_components.values())
        and deployment_components["shortterm"] == deployment_components["longterm"]
        and deployment_components["shortterm"].get(
            "shortterm_profile_fingerprint"
        )
        == shortterm.get("profile_fingerprint")
        and deployment_components["shortterm"].get(
            "longterm_profile_fingerprint"
        )
        == longterm.get("profile_fingerprint")
        and canonical_fingerprint(deployment_components["shortterm"])
        == deployment_fingerprints["shortterm"]
    )
    shared_deployment_fingerprint = (
        deployment_fingerprints["shortterm"]
        if shared_deployment_ready
        else None
    )
    shared_deployment_components = (
        deployment_components["shortterm"]
        if shared_deployment_ready
        else None
    )
    auto_live_allowed = all(
        bool(lane.get("auto_live_allowed"))
        for lane in lanes.values()
    ) and shared_anomaly_ready and shared_allocation_ready and shared_daily_overlay_ready and shared_deployment_ready
    shadow_ready = all(
        bool(lane.get("shadow_eligible"))
        for lane in lanes.values()
    ) and shared_anomaly_ready and shared_allocation_ready and shared_daily_overlay_ready and shared_deployment_ready
    blockers = [
        {
            "scope": scope,
            **blocker,
        }
        for scope, lane in lanes.items()
        for blocker in list(lane.get("blockers") or [])
    ]
    if not shared_anomaly_ready:
        blockers.append(
            {
                "scope": "atomic",
                "code": (
                    "atomic_shared_anomaly_profile_mismatch"
                    if all(anomaly_subprofiles.values())
                    else "atomic_shared_anomaly_profile_missing"
                ),
                "lane_fingerprints": anomaly_fingerprints,
            }
        )
    if not shared_allocation_ready:
        blockers.append(
            {
                "scope": "atomic",
                "code": (
                    "atomic_shared_allocation_profile_mismatch"
                    if all(allocation_subprofiles.values())
                    else "atomic_shared_allocation_profile_missing"
                ),
                "lane_fingerprints": allocation_fingerprints,
            }
        )
    if not shared_daily_overlay_ready:
        blockers.append(
            {
                "scope": "atomic",
                "code": (
                    "atomic_shared_daily_overlay_profile_mismatch"
                    if all(daily_overlay_subprofiles.values())
                    else "atomic_shared_daily_overlay_profile_missing"
                ),
                "lane_fingerprints": daily_overlay_fingerprints,
            }
        )
    if not shared_deployment_ready:
        blockers.append(
            {
                "scope": "atomic",
                "code": "atomic_shared_deployment_profile_metadata_missing_or_mismatch",
                "lane_fingerprints": deployment_fingerprints,
            }
        )
    auto_live_blockers = [
        {
            "scope": scope,
            **blocker,
        }
        for scope, lane in lanes.items()
        for blocker in list(lane.get("auto_live_blockers") or [])
    ]
    if not auto_live_allowed:
        auto_live_blockers.append(
            {
                "scope": "atomic",
                "code": "atomic_all_lanes_must_be_auto_live_eligible",
            }
        )
    status = (
        "auto_live_ready"
        if auto_live_allowed
        else "shadow_ready"
        if shadow_ready
        else "rejected"
    )
    artifact_core = {
        "schema_version": 1,
        "policy_key": str(policy_key),
        "generated_at": str(generated_at),
        "config_fingerprint": str(config_fingerprint),
        "status": status,
        "shared_anomaly_profile_required": True,
        "shared_anomaly_profile_fingerprint": shared_anomaly_fingerprint,
        "shared_allocation_profile_required": True,
        "shared_allocation_profile_fingerprint": (
            shared_allocation_fingerprint
        ),
        "shared_daily_overlay_profile_fingerprint": (
            shared_daily_overlay_fingerprint
        ),
        "shared_daily_overlay_profile_required": True,
        "shared_deployment_profile_required": True,
        "shared_deployment_profile_fingerprint": (
            shared_deployment_fingerprint
        ),
        "shared_deployment_components": shared_deployment_components,
        "atomic_application": {
            "partial_apply_allowed": False,
            "all_lanes_required": True,
            "shared_anomaly_profile_required": True,
            "shared_anomaly_profile_fingerprint": shared_anomaly_fingerprint,
            "shared_allocation_profile_required": True,
            "shared_allocation_profile_fingerprint": (
                shared_allocation_fingerprint
            ),
            "shared_daily_overlay_profile_required": True,
            "shared_daily_overlay_profile_fingerprint": (
                shared_daily_overlay_fingerprint
            ),
            "shared_deployment_profile_required": True,
            "shared_deployment_profile_fingerprint": (
                shared_deployment_fingerprint
            ),
            "status": (
                "ready"
                if auto_live_allowed
                else "blocked_no_partial_apply"
            ),
        },
        "lanes": lanes,
        "blockers": blockers,
        "auto_live_blockers": auto_live_blockers,
        "promotion_allowed": auto_live_allowed,
        "live_apply_allowed": auto_live_allowed,
        "safety": {
            "orders_authorized": False,
            "broker_gates_bypassed": False,
            "forced_buy_enabled": False,
            "anomaly_forced_sell_enabled": False,
        },
    }
    if selection_contract is not None:
        artifact_core["selection_contract"] = dict(selection_contract)
    return {
        **artifact_core,
        "artifact_fingerprint": canonical_fingerprint(artifact_core),
    }
