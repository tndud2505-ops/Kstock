from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
    load_premarket_parameter_config_from_payload,
    normalize_allocation_parameters,
    normalize_daily_overlay_parameters,
)
from domains.strategy_parameters.profile_search import (
    RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT,
    build_allocation_search_profiles,
    build_default_longterm_profile,
    build_default_shortterm_profile,
    build_longterm_search_profiles,
    build_recent_shortterm_outer_weight_profiles,
    build_shortterm_buy_activity_profiles,
    build_shortterm_search_profiles,
    _profile_constraints_hold,
)
from domains.strategy_parameters.promotion_policy import (
    normalize_complete_anomaly_subprofile,
)


KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ACTIVE_PROFILE_PATH = ROOT / "cache" / "active_trading_parameter_profile.json"
RECENT_WINDOW_SELECTION_MODE = "latest_63_session_best"
RECENT_WINDOW_PROFILE_SOURCE = "automatic_recent_63_session_best"
RECENT_WINDOW_PROFILE_STATUS = "recent_window_best_applied"
RECENT_WINDOW_PROMOTION_BASELINE = "checked_in_shortterm_default"
RECENT_WINDOW_EXACT_CONTRACT_FIELDS = frozenset(
    {
        "exact_profile_set_required",
        "expected_profile_count",
        "evaluated_profile_count",
        "expected_profile_set_fingerprint",
        "evaluated_profile_set_fingerprint",
        "evaluation_ledger_fingerprint",
    }
)


def _recent_window_selection_contract_valid(
    value: Any,
    *,
    expected_baseline_profile_fingerprint: str,
    expected_profile_set_fingerprint: str,
) -> bool:
    if not isinstance(value, dict):
        return False
    try:
        window_sessions = int(value.get("window_sessions") or 0)
        minimum_improvement = float(value.get("minimum_objective_improvement"))
        expected_profile_count = int(
            value.get("expected_profile_count") or 0
        )
        evaluated_profile_count = int(
            value.get("evaluated_profile_count") or 0
        )
    except (TypeError, ValueError):
        return False
    return bool(
        value.get("mode") == RECENT_WINDOW_SELECTION_MODE
        and window_sessions == 63
        and value.get("post_selection_validation") is False
        and value.get("profile_scope")
        == "shortterm_outer_weights_only"
        and value.get("longterm_policy")
        == "checked_in_default_retained"
        and value.get("promotion_baseline") == RECENT_WINDOW_PROMOTION_BASELINE
        and value.get("promotion_baseline_profile_fingerprint")
        == expected_baseline_profile_fingerprint
        and value.get("strict_objective_improvement_required") is True
        and value.get("exact_profile_set_required") is True
        and expected_profile_count
        == RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        and evaluated_profile_count
        == RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        and value.get("expected_profile_set_fingerprint")
        == expected_profile_set_fingerprint
        and value.get("evaluated_profile_set_fingerprint")
        == expected_profile_set_fingerprint
        and len(str(value.get("evaluation_ledger_fingerprint") or "")) == 64
        and all(
            character in "0123456789abcdef"
            for character in str(
                value.get("evaluation_ledger_fingerprint") or ""
            )
        )
        and math.isfinite(minimum_improvement)
        and minimum_improvement == 0.0
    )


def recent_window_profile_set_contract(
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved = _resolved_config(config)
    fingerprints = sorted(
        profile_fingerprint(profile)
        for profile in build_recent_shortterm_outer_weight_profiles(resolved)
    )
    return {
        "exact_profile_set_required": True,
        "expected_profile_count": len(fingerprints),
        "expected_profile_set_fingerprint": _canonical_fingerprint(
            {"profile_fingerprints": fingerprints}
        ),
        "profile_fingerprints": fingerprints,
        "required_profile_count": (
            RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        ),
        "configured_count_valid": (
            len(fingerprints)
            == RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        ),
    }


def _recent_window_expected_profile_set_fingerprint(
    config: dict[str, Any],
) -> str:
    contract = recent_window_profile_set_contract(config)
    if contract["configured_count_valid"] is not True:
        return ""
    return str(contract["expected_profile_set_fingerprint"])


def recent_window_selection_contract_valid(
    value: Any,
    *,
    config: dict[str, Any] | None = None,
) -> bool:
    resolved = _resolved_config(config)
    return _recent_window_selection_contract_valid(
        value,
        expected_baseline_profile_fingerprint=profile_fingerprint(
            build_default_shortterm_profile(resolved)
        ),
        expected_profile_set_fingerprint=(
            _recent_window_expected_profile_set_fingerprint(resolved)
        ),
    )


def recent_window_report_evidence_valid(
    report: dict[str, Any],
    promotion: dict[str, Any],
    *,
    config: dict[str, Any],
) -> bool:
    contract = promotion.get("selection_contract")
    artifact = report.get("promotion_artifact")
    shortterm = report.get("shortterm")
    longterm = report.get("longterm")
    profile_counts = report.get("profile_counts")
    evidence_fingerprints = report.get("evidence_fingerprints")
    promotion_lanes = promotion.get("lanes")
    if not all(
        isinstance(value, dict)
        for value in (
            contract,
            artifact,
            shortterm,
            longterm,
            profile_counts,
            evidence_fingerprints,
            promotion_lanes,
        )
    ):
        return False
    if (
        report.get("selection_contract") != contract
        or artifact.get("selection_contract") != contract
        or report.get("config_fingerprint") != config_fingerprint(config)
        or artifact.get("config_fingerprint") != config_fingerprint(config)
    ):
        return False
    artifact_core = deepcopy(artifact)
    artifact_fingerprint = str(
        artifact_core.pop("artifact_fingerprint", "")
    )
    if artifact_fingerprint != _canonical_fingerprint(artifact_core):
        return False

    expected = recent_window_profile_set_contract(config)
    expected_fingerprints = list(expected["profile_fingerprints"])
    expected_set_fingerprint = str(
        expected["expected_profile_set_fingerprint"]
    )
    if (
        expected.get("configured_count_valid") is not True
        or int(profile_counts.get("shortterm") or 0)
        != RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        or int(shortterm.get("expected_profile_count") or 0)
        != RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        or int(shortterm.get("supplied_profile_count") or 0)
        != RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        or int(shortterm.get("evaluated_candidate_count") or 0)
        != RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        or list(shortterm.get("expected_profile_fingerprints") or [])
        != expected_fingerprints
        or list(shortterm.get("supplied_profile_fingerprints") or [])
        != expected_fingerprints
        or list(shortterm.get("evaluated_profile_fingerprints") or [])
        != expected_fingerprints
        or shortterm.get("expected_profile_set_fingerprint")
        != expected_set_fingerprint
        or shortterm.get("supplied_profile_set_fingerprint")
        != expected_set_fingerprint
        or shortterm.get("evaluated_profile_set_fingerprint")
        != expected_set_fingerprint
    ):
        return False

    evaluated_results = list(shortterm.get("evaluated_results") or [])
    if (
        len(evaluated_results)
        != RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        or any(not isinstance(row, dict) for row in evaluated_results)
        or [int(row.get("rank") or 0) for row in evaluated_results]
        != list(range(1, RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT + 1))
        or sorted(
            str(row.get("profile_fingerprint") or "")
            for row in evaluated_results
        )
        != expected_fingerprints
        or _canonical_fingerprint(
            {"evaluated_results": evaluated_results}
        )
        != str(contract.get("evaluation_ledger_fingerprint") or "")
        or shortterm.get("evaluation_ledger_fingerprint")
        != contract.get("evaluation_ledger_fingerprint")
        or list(shortterm.get("top_results") or [])
        != evaluated_results[:5]
    ):
        return False
    try:
        ranking_keys = [
            (
                float(row.get("objective")),
                float(row.get("cumulative_return_pct")),
                float(row.get("max_drawdown_pct")),
                int(row.get("evidence_count") or 0),
                str(row.get("profile_id") or ""),
            )
            for row in evaluated_results
        ]
    except (TypeError, ValueError):
        return False
    if (
        any(
            not all(math.isfinite(value) for value in key[:3])
            for key in ranking_keys
        )
        or ranking_keys != sorted(ranking_keys, reverse=True)
    ):
        return False

    window = shortterm.get("window")
    if not isinstance(window, dict):
        return False
    sessions = [str(value) for value in list(window.get("sessions") or [])]
    if (
        int(window.get("required_session_count") or 0) != 63
        or len(sessions) != 63
        or len(set(sessions)) != 63
        or str(window.get("start_session") or "") != sessions[0]
        or str(window.get("end_session") or "") != sessions[-1]
    ):
        return False

    selected_payload = shortterm.get("selected_profile_payload")
    selected_fingerprint = str(
        shortterm.get("selected_profile_fingerprint") or ""
    )
    automatic_shortterm = promotion_lanes.get("shortterm")
    artifact_lanes = artifact.get("lanes")
    artifact_shortterm = (
        artifact_lanes.get("shortterm")
        if isinstance(artifact_lanes, dict)
        else None
    )
    automatic_longterm = promotion_lanes.get("longterm")
    artifact_longterm = (
        artifact_lanes.get("longterm")
        if isinstance(artifact_lanes, dict)
        else None
    )
    expected_longterm = build_default_longterm_profile(config)
    expected_longterm_fingerprint = profile_fingerprint(expected_longterm)
    report_longterm_payload = longterm.get("selected_profile_payload")
    if (
        not isinstance(selected_payload, dict)
        or not isinstance(automatic_shortterm, dict)
        or not isinstance(artifact_shortterm, dict)
        or selected_fingerprint not in expected_fingerprints
        or profile_fingerprint(selected_payload) != selected_fingerprint
        or automatic_shortterm.get("selected_profile") != selected_payload
        or automatic_shortterm.get("selected_profile_fingerprint")
        != selected_fingerprint
        or artifact_shortterm.get("profile_payload") != selected_payload
        or artifact_shortterm.get("profile_fingerprint")
        != selected_fingerprint
        or report.get("selected_weights")
        != selected_payload.get("outer_weights")
        or not isinstance(automatic_longterm, dict)
        or not isinstance(artifact_longterm, dict)
        or report_longterm_payload != expected_longterm
        or automatic_longterm.get("selected_profile") != expected_longterm
        or automatic_longterm.get("selected_profile_fingerprint")
        != expected_longterm_fingerprint
        or artifact_longterm.get("profile_payload") != expected_longterm
        or artifact_longterm.get("profile_fingerprint")
        != expected_longterm_fingerprint
    ):
        return False

    try:
        baseline_objective = float(shortterm.get("baseline_objective"))
        selected_objective = float(shortterm.get("selected_objective"))
        objective_improvement = float(shortterm.get("objective_improvement"))
    except (TypeError, ValueError):
        return False
    evidence_fingerprint = str(promotion.get("evidence_fingerprint") or "")
    artifact_provenance = artifact_shortterm.get("provenance")
    artifact_longterm_provenance = artifact_longterm.get("provenance")
    selected_result = shortterm.get("selected_result")
    winner = evaluated_results[0]
    baseline_rows = [
        row
        for row in evaluated_results
        if row.get("profile_fingerprint")
        == shortterm.get("baseline_profile_fingerprint")
    ]
    if not isinstance(selected_result, dict) or len(baseline_rows) != 1:
        return False
    try:
        winner_objective = float(winner.get("objective"))
        winner_return = float(winner.get("cumulative_return_pct"))
        winner_drawdown = float(winner.get("max_drawdown_pct"))
        selected_result_objective = float(selected_result.get("objective"))
        selected_result_return = float(
            selected_result.get("cumulative_return_pct")
        )
        selected_result_drawdown = float(
            selected_result.get("max_drawdown_pct")
        )
        baseline_ledger_objective = float(
            baseline_rows[0].get("objective")
        )
    except (TypeError, ValueError):
        return False
    return bool(
        all(
            math.isfinite(value)
            for value in (
                baseline_objective,
                selected_objective,
                objective_improvement,
            )
        )
        and selected_objective > baseline_objective
        and objective_improvement > 0.0
        and math.isclose(
            selected_objective - baseline_objective,
            objective_improvement,
            abs_tol=1e-6,
        )
        and winner.get("profile_id") == shortterm.get("selected_profile_id")
        and winner.get("profile_fingerprint") == selected_fingerprint
        and math.isclose(
            winner_objective,
            selected_objective,
            abs_tol=1e-6,
        )
        and math.isclose(
            winner_objective,
            selected_result_objective,
            abs_tol=1e-6,
        )
        and math.isclose(
            winner_return,
            selected_result_return,
            abs_tol=1e-6,
        )
        and math.isclose(
            winner_drawdown,
            selected_result_drawdown,
            abs_tol=1e-6,
        )
        and int(winner.get("trade_count") or 0)
        == int(selected_result.get("trade_count") or 0)
        and math.isclose(
            baseline_ledger_objective,
            baseline_objective,
            abs_tol=1e-6,
        )
        and evidence_fingerprints.get("combined") == evidence_fingerprint
        and evidence_fingerprints.get("shortterm") == evidence_fingerprint
        and isinstance(artifact_provenance, dict)
        and artifact_provenance.get("evidence_fingerprint")
        == evidence_fingerprint
        and isinstance(artifact_longterm_provenance, dict)
        and artifact_longterm_provenance.get("evidence_fingerprint")
        == evidence_fingerprint
    )


def _canonical_fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _iso(value: str | datetime | None, *, fallback: datetime) -> str:
    if isinstance(value, datetime):
        resolved = value
    elif value:
        try:
            resolved = datetime.fromisoformat(str(value))
        except ValueError:
            resolved = fallback
    else:
        resolved = fallback
    if resolved.tzinfo is None or resolved.utcoffset() is None:
        resolved = resolved.replace(tzinfo=KST)
    return resolved.astimezone(KST).isoformat(timespec="seconds")


def _session_date(value: str | date | None, *, now: datetime) -> str:
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()
    if text:
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            pass
    return now.astimezone(KST).date().isoformat()


def _resolved_config(config: dict[str, Any] | None) -> dict[str, Any]:
    return (
        load_premarket_parameter_config()
        if config is None
        else load_premarket_parameter_config_from_payload(config)
    )


def profile_fingerprint(profile: dict[str, Any]) -> str:
    if not isinstance(profile, dict):
        raise ValueError("runtime parameter profile must be an object.")
    return _canonical_fingerprint(profile)


def config_fingerprint(config: dict[str, Any]) -> str:
    return _canonical_fingerprint(config)


def _anomaly_subprofile(profile: dict[str, Any]) -> dict[str, Any]:
    try:
        return normalize_complete_anomaly_subprofile(profile)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("runtime parameter anomaly profile is invalid.") from exc


def _canonical_runtime_anomaly_parameters(
    profile: dict[str, Any],
) -> tuple[dict[str, Any], float]:
    normalized = _anomaly_subprofile(profile)
    parameters = normalized["anomaly_parameters"]
    windows = parameters["short_window_weights"]
    return (
        {
            "short_window_weights": {
                "today": windows["short_today"],
                "five_day": windows["short_5d"],
                "twenty_day": windows["short_20d"],
            },
            "composite_weights": deepcopy(parameters["composite_weights"]),
            "short_evidence_weights": deepcopy(
                parameters["short_evidence_weights"]
            ),
            "short_ratio_risk_start_pct": parameters[
                "short_ratio_risk_start_pct"
            ],
            "short_ratio_risk_full_pct": parameters[
                "short_ratio_risk_full_pct"
            ],
            "short_value_ratio_risk_start_pct": parameters[
                "short_value_ratio_risk_start_pct"
            ],
            "short_value_ratio_risk_full_pct": parameters[
                "short_value_ratio_risk_full_pct"
            ],
            "short_value_multiple_risk_start": parameters[
                "short_value_multiple_risk_start"
            ],
            "short_value_multiple_risk_full": parameters[
                "short_value_multiple_risk_full"
            ],
            "loan_change_risk_start_pct": parameters[
                "loan_change_risk_start_pct"
            ],
            "loan_change_risk_full_pct": parameters[
                "loan_change_risk_full_pct"
            ],
            "loan_requires_short_confirmation": parameters[
                "loan_requires_short_confirmation"
            ],
            "net_short_balance_enabled": parameters[
                "net_short_balance_enabled"
            ],
        },
        float(normalized["max_penalty"]),
    )


def _shared_anomaly_profile_fingerprint(
    profiles: dict[str, dict[str, Any]],
) -> str:
    fingerprints = {
        lane: _canonical_fingerprint(_anomaly_subprofile(profile))
        for lane, profile in profiles.items()
    }
    if len(fingerprints) != 2 or len(set(fingerprints.values())) != 1:
        raise ValueError(
            "runtime parameter lanes must use one shared anomaly profile."
        )
    return fingerprints["shortterm"]


def _allocation_subprofile(profile: dict[str, Any]) -> dict[str, Any]:
    try:
        return normalize_allocation_parameters(
            profile.get("allocation_parameters")
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("runtime parameter allocation profile is invalid.") from exc


def _shared_allocation_profile_fingerprint(
    profiles: dict[str, dict[str, Any]],
) -> str:
    fingerprints = {
        lane: _canonical_fingerprint(_allocation_subprofile(profile))
        for lane, profile in profiles.items()
    }
    if len(fingerprints) != 2 or len(set(fingerprints.values())) != 1:
        raise ValueError(
            "runtime parameter lanes must use one shared allocation profile."
        )
    return fingerprints["shortterm"]


def _daily_overlay_subprofile(profile: dict[str, Any]) -> dict[str, Any]:
    try:
        return normalize_daily_overlay_parameters(
            profile.get("daily_overlay_parameters")
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            "runtime parameter daily overlay profile is invalid."
        ) from exc


def _shared_daily_overlay_profile_fingerprint(
    profiles: dict[str, dict[str, Any]],
) -> str:
    fingerprints = {
        lane: _canonical_fingerprint(_daily_overlay_subprofile(profile))
        for lane, profile in profiles.items()
    }
    if len(fingerprints) != 2 or len(set(fingerprints.values())) != 1:
        raise ValueError(
            "runtime parameter lanes must use one shared daily overlay profile."
        )
    return fingerprints["shortterm"]


def _shared_deployment_metadata(
    profiles: dict[str, dict[str, Any]],
    *,
    shared_profile_fingerprint: str | None = None,
) -> tuple[dict[str, str], str]:
    lane_fingerprints = {
        lane: profile_fingerprint(profile)
        for lane, profile in profiles.items()
    }
    if set(lane_fingerprints) != {"shortterm", "longterm"}:
        raise ValueError("runtime shared deployment requires both lanes.")
    shared_token = str(shared_profile_fingerprint or "")
    if len(shared_token) != 64:
        shared_token = _canonical_fingerprint(
            {
                "allocation_parameters": _allocation_subprofile(
                    profiles["shortterm"]
                ),
                "daily_overlay_parameters": _daily_overlay_subprofile(
                    profiles["shortterm"]
                ),
            }
        )
    components = {
        "shortterm_profile_fingerprint": lane_fingerprints["shortterm"],
        "longterm_profile_fingerprint": lane_fingerprints["longterm"],
        "shared_profile_fingerprint": shared_token,
    }
    return components, _canonical_fingerprint(components)


def build_shared_promotion_metadata(
    shortterm_profile: dict[str, Any],
    longterm_profile: dict[str, Any],
    *,
    shared_profile_fingerprint: str | None = None,
) -> dict[str, Any]:
    profiles = {
        "shortterm": shortterm_profile,
        "longterm": longterm_profile,
    }
    components, deployment_fingerprint = _shared_deployment_metadata(
        profiles,
        shared_profile_fingerprint=shared_profile_fingerprint,
    )
    return {
        "shared_anomaly_profile_required": True,
        "shared_anomaly_profile_fingerprint": (
            _shared_anomaly_profile_fingerprint(profiles)
        ),
        "shared_allocation_profile_required": True,
        "shared_allocation_profile_fingerprint": (
            _shared_allocation_profile_fingerprint(profiles)
        ),
        "shared_daily_overlay_profile_required": True,
        "shared_daily_overlay_profile_fingerprint": (
            _shared_daily_overlay_profile_fingerprint(profiles)
        ),
        "shared_deployment_profile_required": True,
        "shared_deployment_profile_fingerprint": deployment_fingerprint,
        "shared_deployment_components": components,
    }


def _default_lane(
    *,
    lane: str,
    config: dict[str, Any],
    reasons: list[str],
) -> dict[str, Any]:
    profile = (
        build_default_shortterm_profile(config)
        if lane == "shortterm"
        else build_default_longterm_profile(config)
    )
    return {
        "lane": lane,
        "source": "checked_in_default",
        "auto_validation_eligible": False,
        "profile_id": str(profile.get("profile_id") or ""),
        "profile_fingerprint": profile_fingerprint(profile),
        "profile": profile,
        "fallback_reasons": list(reasons),
    }


def build_checked_in_runtime_profile(
    *,
    config: dict[str, Any] | None = None,
    session_date: str | date | None = None,
    generated_at: str | datetime | None = None,
    fallback_reasons: list[str] | None = None,
    source_report: str | None = None,
) -> dict[str, Any]:
    resolved = _resolved_config(config)
    now = datetime.now(KST)
    reasons = [
        str(reason)
        for reason in list(fallback_reasons or ["automatic_validation_not_passed"])
        if str(reason)
    ]
    lanes = {
        lane: _default_lane(lane=lane, config=resolved, reasons=reasons)
        for lane in ("shortterm", "longterm")
    }
    identity = {
        "session_date": _session_date(session_date, now=now),
        "config_fingerprint": config_fingerprint(resolved),
        "evidence_fingerprint": None,
        "lanes": {
            lane: item["profile_fingerprint"]
            for lane, item in lanes.items()
        },
    }
    shared_anomaly_fingerprint = _shared_anomaly_profile_fingerprint(
        {lane: item["profile"] for lane, item in lanes.items()}
    )
    shared_allocation_fingerprint = _shared_allocation_profile_fingerprint(
        {lane: item["profile"] for lane, item in lanes.items()}
    )
    shared_daily_overlay_fingerprint = (
        _shared_daily_overlay_profile_fingerprint(
            {lane: item["profile"] for lane, item in lanes.items()}
        )
    )
    shared_deployment_components, shared_deployment_fingerprint = (
        _shared_deployment_metadata(
            {lane: item["profile"] for lane, item in lanes.items()}
        )
    )
    return {
        "schema_version": 1,
        "status": "fallback_applied",
        "session_date": identity["session_date"],
        "generated_at": _iso(generated_at, fallback=now),
        "config_policy_key": str(resolved.get("policy_key") or ""),
        "config_fingerprint": identity["config_fingerprint"],
        "evidence_fingerprint": None,
        "profile_fingerprint": _canonical_fingerprint(identity),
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
        "shared_deployment_profile_fingerprint": shared_deployment_fingerprint,
        "shared_deployment_components": shared_deployment_components,
        "source_report": source_report,
        "automatic_validation": {
            "status": "rejected",
            "live_apply_allowed": False,
            "blockers": list(reasons),
            "applied_lanes": [],
            "fallback_lanes": ["shortterm", "longterm"],
        },
        "fallback_used": True,
        "fallback_reasons": list(reasons),
        "applied_lanes": [],
        "fallback_lanes": ["shortterm", "longterm"],
        "lanes": lanes,
        "atomic_application": {
            "status": "fallback_applied",
            "partial_lane_profile_allowed": False,
            "all_runtime_parameters_present": True,
            "applied_lanes": [],
            "fallback_lanes": ["shortterm", "longterm"],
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
        },
        "safety": {
            "broker_live_authority_unchanged": True,
            "order_preflight_unchanged": True,
            "sell_requires_price_evidence": True,
            "target_forced_buy_enabled": False,
            "anomaly_forced_sell_enabled": False,
            "anomaly_execution_mode": resolved["anomaly"]["execution"]["mode"],
            "anomaly_live_max_penalty": resolved["anomaly"]["execution"][
                "live_max_penalty"
            ],
        },
    }


def _promotion_lane(
    promotion: dict[str, Any],
    lane: str,
) -> dict[str, Any]:
    lanes = promotion.get("lanes")
    if not isinstance(lanes, dict):
        return {}
    value = lanes.get(lane)
    return dict(value) if isinstance(value, dict) else {}


def _lane_from_promotion(
    *,
    lane: str,
    promotion: dict[str, Any],
    config: dict[str, Any],
    global_blockers: list[str],
    source: str = "auto_validated_walk_forward",
) -> dict[str, Any]:
    promoted = _promotion_lane(promotion, lane)
    eligible = bool(promoted.get("eligible"))
    candidate = promoted.get("selected_profile")
    expected_fingerprint = str(
        promoted.get("selected_profile_fingerprint") or ""
    ).strip().lower()
    lane_blockers = [
        str(item)
        for item in list(promoted.get("blockers") or [])
        if str(item)
    ]
    if not eligible:
        return _default_lane(
            lane=lane,
            config=config,
            reasons=lane_blockers or global_blockers or [f"{lane}_not_eligible"],
        )
    if not isinstance(candidate, dict):
        return _default_lane(
            lane=lane,
            config=config,
            reasons=[f"{lane}_selected_profile_missing"],
        )
    actual_fingerprint = profile_fingerprint(candidate)
    if (
        len(expected_fingerprint) != 64
        or expected_fingerprint != actual_fingerprint
    ):
        return _default_lane(
            lane=lane,
            config=config,
            reasons=[f"{lane}_selected_profile_fingerprint_mismatch"],
        )
    if not str(candidate.get("profile_id") or "").strip():
        return _default_lane(
            lane=lane,
            config=config,
            reasons=[f"{lane}_selected_profile_id_missing"],
        )
    return {
        "lane": lane,
        "source": source,
        "auto_validation_eligible": True,
        "profile_id": str(candidate["profile_id"]),
        "profile_fingerprint": actual_fingerprint,
        "profile": deepcopy(candidate),
        "fallback_reasons": [],
    }


def build_runtime_profile_from_harness(
    report: dict[str, Any],
    *,
    config: dict[str, Any] | None = None,
    session_date: str | date | None = None,
    generated_at: str | datetime | None = None,
    source_report: str | None = None,
) -> dict[str, Any]:
    resolved = _resolved_config(config)
    now = datetime.now(KST)
    if not isinstance(report, dict):
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=["parameter_harness_report_invalid"],
            source_report=source_report,
        )
    promotion = report.get("automatic_promotion")
    if not isinstance(promotion, dict):
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=["automatic_promotion_contract_missing"],
            source_report=source_report,
        )
    raw_selection_contract = promotion.get("selection_contract")
    selection_contract = (
        deepcopy(raw_selection_contract)
        if isinstance(raw_selection_contract, dict)
        else None
    )
    selection_mode = str((selection_contract or {}).get("mode") or "")
    recent_window_selection = selection_mode == RECENT_WINDOW_SELECTION_MODE
    if recent_window_selection:
        expected_baseline_fingerprint = profile_fingerprint(
            build_default_shortterm_profile(resolved)
        )
        expected_profile_set_fingerprint = (
            _recent_window_expected_profile_set_fingerprint(resolved)
        )
        if not _recent_window_selection_contract_valid(
            selection_contract,
            expected_baseline_profile_fingerprint=expected_baseline_fingerprint,
            expected_profile_set_fingerprint=expected_profile_set_fingerprint,
        ):
            return build_checked_in_runtime_profile(
                config=resolved,
                session_date=session_date,
                generated_at=generated_at,
                fallback_reasons=["recent_window_selection_contract_invalid"],
                source_report=source_report,
            )
        if not recent_window_report_evidence_valid(
            report,
            promotion,
            config=resolved,
        ):
            return build_checked_in_runtime_profile(
                config=resolved,
                session_date=session_date,
                generated_at=generated_at,
                fallback_reasons=["recent_window_report_evidence_invalid"],
                source_report=source_report,
            )
    lane_source = (
        RECENT_WINDOW_PROFILE_SOURCE
        if recent_window_selection
        else "auto_validated_walk_forward"
    )
    expected_config_fingerprint = config_fingerprint(resolved)
    report_config_fingerprint = str(
        promotion.get("config_fingerprint")
        or report.get("config_fingerprint")
        or ""
    ).strip().lower()
    if report_config_fingerprint != expected_config_fingerprint:
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=["parameter_config_fingerprint_mismatch"],
            source_report=source_report,
        )

    blockers = [
        str(item.get("code") if isinstance(item, dict) else item)
        for item in list(promotion.get("blockers") or [])
        if str(item)
    ]
    live_apply_allowed = promotion.get("live_apply_allowed") is True
    promotion_lanes = promotion.get("lanes")
    both_lanes_eligible = bool(
        isinstance(promotion_lanes, dict)
        and all(
            isinstance(promotion_lanes.get(lane), dict)
            and promotion_lanes[lane].get("eligible") is True
            for lane in ("shortterm", "longterm")
        )
    )
    if not live_apply_allowed or not both_lanes_eligible:
        lane_reasons = [
            str(item.get("code") if isinstance(item, dict) else item)
            for lane in ("shortterm", "longterm")
            for item in list(
                (
                    promotion_lanes.get(lane, {}).get("blockers")
                    if isinstance(promotion_lanes, dict)
                    and isinstance(promotion_lanes.get(lane), dict)
                    else []
                )
                or []
            )
            if str(item)
        ]
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=sorted(
                set(
                    blockers
                    + lane_reasons
                    + ["atomic_automatic_promotion_not_eligible"]
                )
            ),
            source_report=source_report,
        )

    evidence_fingerprint = str(
        promotion.get("evidence_fingerprint") or ""
    ).strip().lower()
    if (
        len(evidence_fingerprint) != 64
        or any(
            character not in "0123456789abcdef"
            for character in evidence_fingerprint
        )
    ):
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=["evidence_fingerprint_invalid"],
            source_report=source_report,
        )

    lanes = {
        lane: _lane_from_promotion(
            lane=lane,
            promotion=promotion,
            config=resolved,
            global_blockers=blockers,
            source=lane_source,
        )
        for lane in ("shortterm", "longterm")
    }
    fallback_reasons = sorted(
        {
            reason
            for item in lanes.values()
            for reason in item.get("fallback_reasons") or []
            if reason
        }
    )
    if fallback_reasons or any(
        item["source"] != lane_source
        for item in lanes.values()
    ):
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=(
                fallback_reasons
                or ["atomic_promoted_profile_validation_failed"]
            ),
            source_report=source_report,
        )
    promoted_profiles = {
        lane: item["profile"] for lane, item in lanes.items()
    }
    try:
        shared_anomaly_fingerprint = _shared_anomaly_profile_fingerprint(
            promoted_profiles
        )
    except (TypeError, ValueError, OverflowError):
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=["atomic_shared_anomaly_profile_mismatch"],
            source_report=source_report,
        )
    try:
        shared_allocation_fingerprint = (
            _shared_allocation_profile_fingerprint(promoted_profiles)
        )
    except (TypeError, ValueError, OverflowError):
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=["atomic_shared_allocation_profile_mismatch"],
            source_report=source_report,
        )
    try:
        shared_daily_overlay_fingerprint = (
            _shared_daily_overlay_profile_fingerprint(promoted_profiles)
        )
    except (TypeError, ValueError, OverflowError):
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=[
                "atomic_shared_daily_overlay_profile_mismatch"
            ],
            source_report=source_report,
        )
    declared_shared_components = promotion.get("shared_deployment_components")
    try:
        shared_deployment_components, shared_deployment_fingerprint = (
            _shared_deployment_metadata(
                promoted_profiles,
                shared_profile_fingerprint=(
                    str(declared_shared_components.get("shared_profile_fingerprint") or "")
                    if isinstance(declared_shared_components, dict)
                    else None
                ),
            )
        )
    except (TypeError, ValueError, OverflowError):
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=["atomic_shared_deployment_profile_mismatch"],
            source_report=source_report,
        )
    required_shared_metadata = {
        "shared_anomaly_profile_required": shared_anomaly_fingerprint,
        "shared_allocation_profile_required": shared_allocation_fingerprint,
        "shared_daily_overlay_profile_required": shared_daily_overlay_fingerprint,
        "shared_deployment_profile_required": shared_deployment_fingerprint,
    }
    metadata_valid = all(
        promotion.get(required_field) is True
        and str(
            promotion.get(
                required_field.replace("_required", "_fingerprint")
            )
            or ""
        )
        == expected_fingerprint
        for required_field, expected_fingerprint in required_shared_metadata.items()
    ) and declared_shared_components == shared_deployment_components
    if not metadata_valid:
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=session_date,
            generated_at=generated_at,
            fallback_reasons=["atomic_shared_profile_metadata_missing_or_mismatch"],
            source_report=source_report,
        )
    resolved_session = _session_date(session_date, now=now)
    identity = {
        "session_date": resolved_session,
        "config_fingerprint": expected_config_fingerprint,
        "evidence_fingerprint": evidence_fingerprint or None,
        "lanes": {
            lane: item["profile_fingerprint"]
            for lane, item in lanes.items()
        },
    }
    if selection_contract is not None:
        identity["selection_contract"] = selection_contract
    profile_status = (
        RECENT_WINDOW_PROFILE_STATUS
        if recent_window_selection
        else "auto_validated_applied"
    )
    payload = {
        "schema_version": 1,
        "status": profile_status,
        "session_date": resolved_session,
        "generated_at": _iso(generated_at, fallback=now),
        "config_policy_key": str(resolved.get("policy_key") or ""),
        "config_fingerprint": expected_config_fingerprint,
        "evidence_fingerprint": evidence_fingerprint or None,
        "profile_fingerprint": _canonical_fingerprint(identity),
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
        "shared_deployment_profile_fingerprint": shared_deployment_fingerprint,
        "shared_deployment_components": shared_deployment_components,
        "source_report": source_report,
        "automatic_validation": {
            "status": str(promotion.get("status") or "rejected"),
            "live_apply_allowed": True,
            "blockers": blockers,
            "applied_lanes": ["shortterm", "longterm"],
            "fallback_lanes": [],
        },
        "fallback_used": False,
        "fallback_reasons": [],
        "applied_lanes": ["shortterm", "longterm"],
        "fallback_lanes": [],
        "lanes": lanes,
        "atomic_application": {
            "status": "applied",
            "partial_lane_profile_allowed": False,
            "all_runtime_parameters_present": True,
            "applied_lanes": ["shortterm", "longterm"],
            "fallback_lanes": [],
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
        },
        "safety": {
            "broker_live_authority_unchanged": True,
            "order_preflight_unchanged": True,
            "sell_requires_price_evidence": True,
            "target_forced_buy_enabled": False,
            "anomaly_forced_sell_enabled": False,
            "anomaly_execution_mode": resolved["anomaly"]["execution"]["mode"],
            "anomaly_live_max_penalty": resolved["anomaly"]["execution"][
                "live_max_penalty"
            ],
        },
    }
    if selection_contract is not None:
        payload["selection_contract"] = selection_contract
    return payload


_SEMANTIC_PROFILE_VALUE_CACHE: dict[
    tuple[str, str],
    dict[str, set[str]],
] = {}


def _flatten_profile_values(
    value: Any,
    *,
    prefix: str = "",
) -> dict[str, Any]:
    if isinstance(value, dict):
        flattened: dict[str, Any] = {}
        for key, item in value.items():
            if not prefix and key in {"profile_id", "mutation_paths", "search_kind", "interaction_dimension_count"}:
                continue
            path = f"{prefix}.{key}" if prefix else str(key)
            flattened.update(_flatten_profile_values(item, prefix=path))
        return flattened
    if isinstance(value, list):
        flattened: dict[str, Any] = {}
        for index, item in enumerate(value):
            path = f"{prefix}[{index}]"
            flattened.update(_flatten_profile_values(item, prefix=path))
        return flattened
    return {prefix: value}


def _semantic_value_key(value: Any) -> str:
    if isinstance(value, bool):
        return f"bool:{str(value).lower()}"
    if isinstance(value, (int, float)):
        try:
            parsed = float(value)
        except (TypeError, ValueError, OverflowError):
            return _canonical_fingerprint(value)
        if math.isfinite(parsed):
            return f"number:{format(parsed, '.15g')}"
    return _canonical_fingerprint(value)


def _allowed_semantic_profile_values(
    config: dict[str, Any],
    *,
    lane: str,
) -> dict[str, set[str]]:
    cache_key = (config_fingerprint(config), lane)
    cached = _SEMANTIC_PROFILE_VALUE_CACHE.get(cache_key)
    if cached is not None:
        return cached
    profiles = (
        build_shortterm_search_profiles(config)
        if lane == "shortterm"
        else build_longterm_search_profiles(config)
    )
    if lane == "shortterm":
        profiles.extend(build_shortterm_buy_activity_profiles(config))
    lane_default = (
        build_default_shortterm_profile(config)
        if lane == "shortterm"
        else build_default_longterm_profile(config)
    )
    for shared in build_allocation_search_profiles(config):
        combined = deepcopy(lane_default)
        combined["allocation_parameters"] = deepcopy(
            shared["allocation_parameters"]
        )
        combined["daily_overlay_parameters"] = deepcopy(
            shared["daily_overlay_parameters"]
        )
        profiles.append(combined)
    allowed: dict[str, set[str]] = {}
    for profile in profiles:
        for path, value in _flatten_profile_values(profile).items():
            allowed.setdefault(path, set()).add(_semantic_value_key(value))
    if lane == "shortterm":
        from domains.strategy_parameters.operator_canary import CANARY_RISK_LIMITS

        # The approved smaller canary remains valid when funded capacity grows.
        # This never permits a limit above an operator's configured default.
        for field, value in CANARY_RISK_LIMITS.items():
            if value <= lane_default[field]:
                allowed.setdefault(field, set()).add(_semantic_value_key(value))
        trade_search = config.get("shortterm", {}).get("trade", {}).get("search", {})
        for field in (
            "maximum_positions",
            "maximum_new_buys_per_day",
            "maximum_new_buys_per_cycle",
        ):
            spec = trade_search.get(field)
            values = spec.get("values") if isinstance(spec, dict) else None
            if isinstance(values, list):
                allowed.setdefault(field, set()).update(
                    _semantic_value_key(value) for value in values
                )
    _SEMANTIC_PROFILE_VALUE_CACHE[cache_key] = allowed
    return allowed


def _validate_lane_profile_semantics(
    profile: dict[str, Any],
    *,
    config: dict[str, Any],
    lane: str,
) -> None:
    semantic_profile = deepcopy(profile)
    anomaly_parameters, max_penalty = _canonical_runtime_anomaly_parameters(
        semantic_profile
    )
    semantic_profile["anomaly_parameters"] = anomaly_parameters
    semantic_profile["max_penalty"] = max_penalty
    if not _profile_constraints_hold(semantic_profile, lane=lane):
        raise ValueError(
            f"runtime parameter {lane} profile violates cross-field constraints."
        )
    allowed = _allowed_semantic_profile_values(config, lane=lane)
    actual = _flatten_profile_values(semantic_profile)
    missing = sorted(set(allowed) - set(actual))
    unknown = sorted(set(actual) - set(allowed))
    if missing or unknown:
        raise ValueError(
            f"runtime parameter {lane} profile fields are invalid: "
            f"missing={missing}, unknown={unknown}"
        )
    invalid = [
        path
        for path, value in actual.items()
        if _semantic_value_key(value) not in allowed[path]
    ]
    if invalid:
        raise ValueError(
            f"runtime parameter {lane} profile values are outside "
            f"the configured search domain: {sorted(invalid)}"
        )


def validate_runtime_profile(
    payload: dict[str, Any],
    *,
    config: dict[str, Any] | None = None,
    expected_session_date: str | date | None = None,
) -> dict[str, Any]:
    resolved = _resolved_config(config)
    if not isinstance(payload, dict) or int(payload.get("schema_version") or 0) != 1:
        raise ValueError("runtime parameter profile schema is invalid.")
    if str(payload.get("config_fingerprint") or "") != config_fingerprint(resolved):
        raise ValueError("runtime parameter config fingerprint does not match.")
    safety = payload.get("safety")
    anomaly_execution = resolved["anomaly"]["execution"]
    if (
        not isinstance(safety, dict)
        or safety.get("anomaly_execution_mode") != anomaly_execution["mode"]
        or safety.get("anomaly_live_max_penalty")
        != anomaly_execution["live_max_penalty"]
        or safety.get("anomaly_forced_sell_enabled") is not False
    ):
        raise ValueError("runtime parameter anomaly execution safety is invalid.")
    now = datetime.now(KST)
    expected_session = _session_date(expected_session_date, now=now)
    if str(payload.get("session_date") or "") != expected_session:
        raise ValueError("runtime parameter profile is not from the current session.")
    generated_at = datetime.fromisoformat(str(payload.get("generated_at") or ""))
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("runtime parameter profile generated_at must be timezone-aware.")
    lanes = payload.get("lanes")
    if not isinstance(lanes, dict):
        raise ValueError("runtime parameter profile lanes are missing.")
    lane_fingerprints: dict[str, str] = {}
    lane_sources: dict[str, str] = {}
    lane_profiles: dict[str, dict[str, Any]] = {}
    for lane in ("shortterm", "longterm"):
        item = lanes.get(lane)
        if not isinstance(item, dict) or not isinstance(item.get("profile"), dict):
            raise ValueError(f"runtime parameter {lane} profile is missing.")
        actual = profile_fingerprint(item["profile"])
        if lane == "shortterm" and item["profile"].get("rs_scoring_version") != "industry-lead-lag-daily-role-max-v1":
            raise ValueError("shortterm lead-lag scoring model mismatch; rebuild learned profile")
        if str(item.get("profile_fingerprint") or "") != actual:
            raise ValueError(f"runtime parameter {lane} profile fingerprint does not match.")
        _validate_lane_profile_semantics(
            item["profile"],
            config=resolved,
            lane=lane,
        )
        lane_fingerprints[lane] = actual
        lane_sources[lane] = str(item.get("source") or "")
        lane_profiles[lane] = item["profile"]

    shared_anomaly_fingerprint = _shared_anomaly_profile_fingerprint(
        lane_profiles
    )
    declared_shared_anomaly_fingerprint = payload.get(
        "shared_anomaly_profile_fingerprint"
    )
    if (
        payload.get("shared_anomaly_profile_required") is not True
        or str(declared_shared_anomaly_fingerprint or "")
        != shared_anomaly_fingerprint
    ):
        raise ValueError(
            "runtime parameter shared anomaly profile fingerprint does not match."
        )
    shared_allocation_fingerprint = _shared_allocation_profile_fingerprint(
        lane_profiles
    )
    declared_shared_allocation_fingerprint = payload.get(
        "shared_allocation_profile_fingerprint"
    )
    if (
        payload.get("shared_allocation_profile_required") is not True
        or str(declared_shared_allocation_fingerprint or "")
        != shared_allocation_fingerprint
    ):
        raise ValueError(
            "runtime parameter shared allocation profile fingerprint does not match."
        )
    shared_daily_overlay_fingerprint = (
        _shared_daily_overlay_profile_fingerprint(lane_profiles)
    )
    declared_shared_daily_overlay_fingerprint = payload.get(
        "shared_daily_overlay_profile_fingerprint"
    )
    if (
        payload.get("shared_daily_overlay_profile_required") is not True
        or str(declared_shared_daily_overlay_fingerprint or "")
        != shared_daily_overlay_fingerprint
    ):
        raise ValueError(
            "runtime parameter shared daily overlay profile fingerprint does not match."
        )
    declared_deployment_components = payload.get("shared_deployment_components")
    shared_profile_token = (
        str(declared_deployment_components.get("shared_profile_fingerprint") or "")
        if isinstance(declared_deployment_components, dict)
        else None
    )
    shared_deployment_components, shared_deployment_fingerprint = (
        _shared_deployment_metadata(
            lane_profiles,
            shared_profile_fingerprint=shared_profile_token,
        )
    )
    if (
        payload.get("shared_deployment_profile_required") is not True
        or str(payload.get("shared_deployment_profile_fingerprint") or "")
        != shared_deployment_fingerprint
        or declared_deployment_components != shared_deployment_components
    ):
        raise ValueError(
            "runtime parameter shared deployment profile metadata does not match."
        )

    lane_order = ["shortterm", "longterm"]
    auto_sources = {
        lane
        for lane, source in lane_sources.items()
        if source == "auto_validated_walk_forward"
    }
    recent_window_sources = {
        lane
        for lane, source in lane_sources.items()
        if source == RECENT_WINDOW_PROFILE_SOURCE
    }
    fallback_sources = {
        lane
        for lane, source in lane_sources.items()
        if source == "checked_in_default"
    }
    deployment_sources = {
        lane
        for lane, source in lane_sources.items()
        if source == "deployment_gpt_profile"
    }
    if auto_sources == set(lane_order):
        expected_status = "auto_validated_applied"
        expected_fallback_used = False
        expected_applied_lanes = lane_order
        expected_fallback_lanes: list[str] = []
        expected_atomic_status = "applied"
        expected_selection_contract = None
    elif recent_window_sources == set(lane_order):
        recent_contract = payload.get("selection_contract")
        if not recent_window_selection_contract_valid(
            recent_contract,
            config=resolved,
        ):
            raise ValueError(
                "runtime parameter recent-window selection contract is invalid."
            )
        expected_status = RECENT_WINDOW_PROFILE_STATUS
        expected_fallback_used = False
        expected_applied_lanes = lane_order
        expected_fallback_lanes = []
        expected_atomic_status = "applied"
        expected_selection_contract = recent_contract
    elif fallback_sources == set(lane_order):
        expected_status = "fallback_applied"
        expected_fallback_used = True
        expected_applied_lanes = []
        expected_fallback_lanes = lane_order
        expected_atomic_status = "fallback_applied"
        expected_selection_contract = None
    elif deployment_sources == set(lane_order):
        from domains.strategy_parameters.deployment_profile import (
            DEPLOYMENT_PROFILE_STATUS,
            current_source_commit,
            validate_deployment_score_profile,
        )

        sealed = validate_deployment_score_profile(
            payload.get("deployment_score_profile"),
            expected_source_commit=current_source_commit(),
        )
        if payload.get("evidence_fingerprint") != sealed.get("profile_fingerprint"):
            raise ValueError("runtime deployment score evidence fingerprint does not match.")
        if lane_profiles["shortterm"].get("outer_weights") != sealed.get("weights"):
            raise ValueError("runtime deployment score weights do not match.")
        expected_status = DEPLOYMENT_PROFILE_STATUS
        expected_fallback_used = False
        expected_applied_lanes = lane_order
        expected_fallback_lanes = []
        expected_atomic_status = "applied"
        expected_selection_contract = None
    else:
        raise ValueError(
            "runtime parameter profile violates the all-lane promotion gate."
        )

    automatic_validation = payload.get("automatic_validation")
    atomic_application = payload.get("atomic_application")
    if not isinstance(automatic_validation, dict) or not isinstance(
        atomic_application,
        dict,
    ):
        raise ValueError("runtime parameter application metadata is missing.")
    expected_lane_metadata = (
        expected_applied_lanes,
        expected_fallback_lanes,
    )
    if (
        str(payload.get("status") or "") != expected_status
        or payload.get("fallback_used") is not expected_fallback_used
        or payload.get("applied_lanes") != expected_lane_metadata[0]
        or payload.get("fallback_lanes") != expected_lane_metadata[1]
        or automatic_validation.get("live_apply_allowed")
        is not (not expected_fallback_used)
        or automatic_validation.get("applied_lanes")
        != expected_lane_metadata[0]
        or automatic_validation.get("fallback_lanes")
        != expected_lane_metadata[1]
        or str(atomic_application.get("status") or "")
        != expected_atomic_status
        or atomic_application.get("partial_lane_profile_allowed") is not False
        or atomic_application.get("all_runtime_parameters_present") is not True
        or atomic_application.get("applied_lanes")
        != expected_lane_metadata[0]
        or atomic_application.get("fallback_lanes")
        != expected_lane_metadata[1]
        or atomic_application.get("shared_anomaly_profile_required") is not True
        or atomic_application.get("shared_anomaly_profile_fingerprint")
        != shared_anomaly_fingerprint
        or atomic_application.get("shared_allocation_profile_required") is not True
        or atomic_application.get("shared_allocation_profile_fingerprint")
        != shared_allocation_fingerprint
        or atomic_application.get("shared_daily_overlay_profile_required") is not True
        or atomic_application.get("shared_daily_overlay_profile_fingerprint")
        != shared_daily_overlay_fingerprint
        or atomic_application.get("shared_deployment_profile_required") is not True
        or atomic_application.get("shared_deployment_profile_fingerprint")
        != shared_deployment_fingerprint
    ):
        raise ValueError(
            "runtime parameter lane application metadata is inconsistent."
        )
    identity = {
        "session_date": expected_session,
        "config_fingerprint": str(payload["config_fingerprint"]),
        "evidence_fingerprint": payload.get("evidence_fingerprint"),
        "lanes": lane_fingerprints,
    }
    if expected_selection_contract is not None:
        identity["selection_contract"] = expected_selection_contract
    if str(payload.get("profile_fingerprint") or "") != _canonical_fingerprint(identity):
        raise ValueError("runtime parameter profile identity fingerprint does not match.")
    return deepcopy(payload)


def write_runtime_profile_atomic(
    payload: dict[str, Any],
    *,
    path: str | Path = DEFAULT_ACTIVE_PROFILE_PATH,
    config: dict[str, Any] | None = None,
) -> Path:
    validated = validate_runtime_profile(
        payload,
        config=config,
        expected_session_date=str(payload.get("session_date") or ""),
    )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(f"{target.suffix}.tmp")
    temporary.write_text(
        json.dumps(validated, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)
    return target


def load_runtime_profile(
    *,
    path: str | Path = DEFAULT_ACTIVE_PROFILE_PATH,
    config: dict[str, Any] | None = None,
    expected_session_date: str | date | None = None,
) -> dict[str, Any]:
    resolved = _resolved_config(config)
    target = Path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8-sig"))
        return validate_runtime_profile(
            payload,
            config=resolved,
            expected_session_date=expected_session_date,
        )
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        TypeError,
        ValueError,
        OverflowError,
    ) as exc:
        return build_checked_in_runtime_profile(
            config=resolved,
            session_date=expected_session_date,
            fallback_reasons=[
                f"active_runtime_profile_unavailable:{type(exc).__name__}"
            ],
            source_report=str(target),
        )


def lane_profile(
    runtime_profile: dict[str, Any],
    lane: str,
) -> dict[str, Any]:
    lanes = runtime_profile.get("lanes")
    if not isinstance(lanes, dict):
        raise ValueError("runtime parameter profile lanes are missing.")
    item = lanes.get(lane)
    if not isinstance(item, dict) or not isinstance(item.get("profile"), dict):
        raise ValueError(f"runtime parameter {lane} profile is missing.")
    return deepcopy(item["profile"])


def finite_number(value: Any, *, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(default)
    return parsed if math.isfinite(parsed) else float(default)
