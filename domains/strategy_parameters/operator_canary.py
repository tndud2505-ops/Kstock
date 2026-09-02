from __future__ import annotations

import json
import math
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.risk.operational_limits import (
    INTERNAL_CANARY_MAX_DAILY_NEW_BUYS,
    INTERNAL_CANARY_MAX_NEW_BUYS_PER_CYCLE,
    INTERNAL_CANARY_MAX_OPEN_POSITIONS,
)
from domains.execution.execution_cost_learning import validate_execution_cost_report
from domains.strategy_parameters.profile_search import (
    build_default_longterm_profile,
)
from domains.strategy_parameters.promotion_policy import canonical_fingerprint
from domains.strategy_parameters.runtime_profile import (
    build_shared_promotion_metadata,
    config_fingerprint,
    profile_fingerprint,
)


POLICY_SCHEMA_VERSION = "internal-parameter-canary-policy-v2"
CANARY_CONTRACT_VERSION = "relative-winner-internal-weights-canary-v2"
_POLICY_KEYS = {
    "schema_version",
    "enabled",
    "approval_id",
    "approved_at",
    "approved_scope",
    "allow_non_positive_research_result",
    "require_strict_baseline_improvement",
    "maximum_positions",
    "maximum_new_buys_per_day",
    "maximum_new_buys_per_cycle",
    "maximum_absolute_drawdown_pct",
}


def load_internal_canary_policy(path: str | Path) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("internal canary policy is unreadable") from exc
    return _validate_policy_payload(payload)


def _validate_policy_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or set(payload) != _POLICY_KEYS:
        raise ValueError("internal canary policy fields are not exact")
    if payload.get("schema_version") != POLICY_SCHEMA_VERSION:
        raise ValueError("internal canary policy schema mismatch")
    if payload.get("enabled") is not True:
        raise ValueError("internal canary policy is not enabled")
    if payload.get("allow_non_positive_research_result") is not True:
        raise ValueError("internal canary loss-result approval is missing")
    if payload.get("require_strict_baseline_improvement") is not True:
        raise ValueError("internal canary baseline-improvement requirement is missing")
    if not str(payload.get("approval_id") or "").startswith("user-approved-"):
        raise ValueError("internal canary approval id is invalid")
    if (
        payload.get("approved_scope")
        != "weekly_internal_weights_strict_relative_winner_canary"
    ):
        raise ValueError("internal canary approval scope mismatch")
    expected_limits = {
        "maximum_positions": 4,
        "maximum_new_buys_per_day": 1,
        "maximum_new_buys_per_cycle": 1,
    }
    if any(payload.get(key) != value for key, value in expected_limits.items()):
        raise ValueError("internal canary risk limits are invalid")
    drawdown = _finite(payload.get("maximum_absolute_drawdown_pct"))
    if drawdown is None or not 0.0 < drawdown <= 20.0:
        raise ValueError("internal canary drawdown ceiling is invalid")
    return dict(payload)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _verify_self_fingerprint(payload: Mapping[str, Any], field: str) -> str:
    token = str(payload.get(field) or "")
    body = {key: deepcopy(value) for key, value in payload.items() if key != field}
    if token != canonical_fingerprint(body):
        raise ValueError(f"{field} mismatch")
    return token


def _internal_profile_fingerprint(profile: Mapping[str, Any]) -> str:
    return canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in profile.items()
            if key not in {"profile_id", "mutation_paths", "search_kind"}
        }
    )


def _relative_baseline_comparison(
    *,
    selected: Mapping[str, Any],
    baseline: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    selected_return = _finite(selected.get("cumulative_return_pct"))
    baseline_return = _finite(baseline.get("cumulative_return_pct"))
    selected_objective = _finite(selected.get("objective"))
    baseline_objective = _finite(baseline.get("objective"))
    selected_drawdown = _finite(selected.get("max_drawdown_pct"))
    baseline_drawdown = _finite(baseline.get("max_drawdown_pct"))
    blockers: list[str] = []
    if selected_return is None or baseline_return is None:
        blockers.append("operator_canary_return_comparison_missing")
    elif selected_return <= baseline_return:
        blockers.append("operator_canary_net_return_not_better_than_baseline")
    if selected_objective is None or baseline_objective is None:
        blockers.append("operator_canary_objective_comparison_missing")
    elif selected_objective <= baseline_objective:
        blockers.append("operator_canary_objective_not_better_than_baseline")
    if selected_drawdown is None or baseline_drawdown is None:
        blockers.append("operator_canary_drawdown_comparison_missing")
    elif selected_drawdown < baseline_drawdown:
        blockers.append("operator_canary_drawdown_worse_than_baseline")
    comparison = {
        "strictly_better": not blockers,
        "selected_cumulative_return_pct": selected_return,
        "baseline_cumulative_return_pct": baseline_return,
        "selected_objective": selected_objective,
        "baseline_objective": baseline_objective,
        "selected_max_drawdown_pct": selected_drawdown,
        "baseline_max_drawdown_pct": baseline_drawdown,
        "requirements": {
            "cumulative_return_strictly_higher": True,
            "objective_strictly_higher": True,
            "maximum_drawdown_not_worse": True,
        },
    }
    return comparison, blockers


def _rejected_report(*, blockers: list[str], config: dict[str, Any]) -> dict[str, Any]:
    return {
        "mode": CANARY_CONTRACT_VERSION,
        "orders_authorized": False,
        "automatic_promotion": {
            "status": "rejected",
            "live_apply_allowed": False,
            "config_fingerprint": config_fingerprint(config),
            "evidence_fingerprint": canonical_fingerprint(blockers),
            "blockers": blockers,
            "lanes": {},
        },
    }


def build_operator_canary_promotion_report(
    *,
    development_lock: Mapping[str, Any],
    sealed_oos_report: Mapping[str, Any],
    execution_cost_report: Mapping[str, Any],
    policy: Mapping[str, Any],
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved = config or load_premarket_parameter_config()
    try:
        approval = _validate_policy_payload(dict(policy))
    except ValueError:
        return _rejected_report(blockers=["operator_canary_approval_invalid"], config=resolved)
    try:
        lock_fingerprint = _verify_self_fingerprint(
            development_lock, "development_lock_fingerprint"
        )
        oos_fingerprint = _verify_self_fingerprint(
            sealed_oos_report, "artifact_fingerprint"
        )
        validate_execution_cost_report(dict(execution_cost_report))
        cost_fingerprint = str(execution_cost_report.get("report_fingerprint") or "")
        if len(cost_fingerprint) != 64:
            raise ValueError("execution cost report fingerprint missing")
    except ValueError as exc:
        return _rejected_report(blockers=[str(exc)], config=resolved)

    candidate = development_lock.get("consensus_profile")
    candidate_fingerprint = str(development_lock.get("consensus_profile_fingerprint") or "")
    result = sealed_oos_report.get("selected_result")
    baseline_result = sealed_oos_report.get("baseline_result")
    blockers: list[str] = []
    locked_base_identity = development_lock.get("base_identity")
    oos_base_identity = sealed_oos_report.get("base_identity")
    if (
        not isinstance(locked_base_identity, Mapping)
        or not isinstance(oos_base_identity, Mapping)
        or dict(locked_base_identity) != dict(oos_base_identity)
    ):
        blockers.append("operator_canary_base_identity_mismatch")
    if sealed_oos_report.get("development_lock_fingerprint") != lock_fingerprint:
        blockers.append("operator_canary_development_lock_mismatch")
    source_base_file_fingerprint = str(
        development_lock.get("source_base_file_fingerprint") or ""
    )
    if (
        len(source_base_file_fingerprint) != 64
        or any(
            character not in "0123456789abcdef"
            for character in source_base_file_fingerprint
        )
    ):
        blockers.append("operator_canary_source_base_fingerprint_invalid")
    if not isinstance(candidate, dict) or _internal_profile_fingerprint(candidate) != candidate_fingerprint:
        blockers.append("consensus_profile_identity_invalid")
    if int(development_lock.get("consensus_fold_count") or 0) < 2:
        blockers.append("consensus_below_two_folds")
    if sealed_oos_report.get("sealed_oos_opened") is not True or not isinstance(result, Mapping):
        blockers.append("sealed_oos_evidence_missing")
    if not isinstance(baseline_result, Mapping):
        blockers.append("sealed_oos_baseline_evidence_missing")
    selected_result_fingerprint = str(sealed_oos_report.get("selected_profile_fingerprint") or "")
    if selected_result_fingerprint != candidate_fingerprint:
        blockers.append("sealed_oos_profile_identity_mismatch")
    max_drawdown = _finite((result or {}).get("max_drawdown_pct"))
    drawdown_ceiling = _finite(approval.get("maximum_absolute_drawdown_pct")) or 0.0
    if max_drawdown is None or abs(min(0.0, max_drawdown)) > drawdown_ceiling:
        blockers.append("operator_canary_drawdown_ceiling_exceeded")
    comparison: dict[str, Any] | None = None
    if isinstance(result, Mapping) and isinstance(baseline_result, Mapping):
        comparison, comparison_blockers = _relative_baseline_comparison(
            selected=result,
            baseline=baseline_result,
        )
        blockers.extend(comparison_blockers)
    if blockers:
        return _rejected_report(blockers=blockers, config=resolved)

    shortterm = deepcopy(candidate)
    shortterm.update(
        {
            "maximum_positions": INTERNAL_CANARY_MAX_OPEN_POSITIONS,
            "maximum_new_buys_per_day": INTERNAL_CANARY_MAX_DAILY_NEW_BUYS,
            "maximum_new_buys_per_cycle": INTERNAL_CANARY_MAX_NEW_BUYS_PER_CYCLE,
            "profile_id": f"operator-canary:{candidate_fingerprint[:16]}",
        }
    )
    # The learned fill cost belongs to research evaluation. It is not a live
    # order-price parameter and the runtime profile keeps the checked-in value.
    shortterm["round_trip_cost_bps"] = float(
        resolved["evaluation"]["shortterm"]["round_trip_cost_bps"]
    )
    longterm = build_default_longterm_profile(resolved)
    shared = build_shared_promotion_metadata(shortterm, longterm)
    evidence = {
        "development_lock_fingerprint": lock_fingerprint,
        "sealed_oos_artifact_fingerprint": oos_fingerprint,
        "execution_cost_report_fingerprint": cost_fingerprint,
        "approval_id": approval["approval_id"],
        "selected_profile_fingerprint": candidate_fingerprint,
        "source_base_file_fingerprint": source_base_file_fingerprint,
        "base_identity_fingerprint": canonical_fingerprint(
            dict(locked_base_identity)
        ),
        "canary_profile_fingerprint": profile_fingerprint(shortterm),
        "non_positive_relative_winner_allowed": True,
        "strict_baseline_improvement_required": True,
        "relative_baseline_comparison": deepcopy(comparison),
        "maximum_absolute_drawdown_pct": drawdown_ceiling,
    }
    return {
        "mode": CANARY_CONTRACT_VERSION,
        "orders_authorized": False,
        "operator_canary": {
            **evidence,
            "risk_limits": {
                "maximum_positions": INTERNAL_CANARY_MAX_OPEN_POSITIONS,
                "maximum_new_buys_per_day": INTERNAL_CANARY_MAX_DAILY_NEW_BUYS,
                "maximum_new_buys_per_cycle": INTERNAL_CANARY_MAX_NEW_BUYS_PER_CYCLE,
            },
            "selected_result": deepcopy(result),
        },
        "automatic_promotion": {
            "status": "auto_live_ready",
            "live_apply_allowed": True,
            "config_fingerprint": config_fingerprint(resolved),
            "evidence_fingerprint": canonical_fingerprint(evidence),
            **shared,
            "blockers": [],
            "lanes": {
                "shortterm": {
                    "eligible": True,
                    "selected_profile": shortterm,
                    "selected_profile_fingerprint": profile_fingerprint(shortterm),
                    "blockers": [],
                },
                "longterm": {
                    "eligible": True,
                    "selected_profile": longterm,
                    "selected_profile_fingerprint": profile_fingerprint(longterm),
                    "blockers": [],
                },
            },
        },
    }
