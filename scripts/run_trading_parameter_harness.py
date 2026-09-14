from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.recommendation.simulation_service import (
    prepare_shortterm_simulation_base,
    validate_shortterm_simulation_base_identity,
)
from domains.strategy_parameters.effectiveness_audit import (
    audit_profile_effects,
    build_consumer_trace,
)
from domains.strategy_parameters.evidence_adapters import (
    DEFAULT_MAXIMUM_HOLDING_SESSIONS,
    load_shortterm_public_base_payload,
    load_shortterm_public_base_observations,
    resolve_shortterm_public_base_sessions,
)
from domains.strategy_parameters.evaluation_harness import (
    evaluate_longterm_profile,
    evaluate_shared_deployment_profile,
    evaluate_shortterm_buy_activity_profile,
    evaluate_shortterm_profile,
    evaluate_shortterm_public_base_profile,
    run_recent_window_search,
    run_walk_forward_search,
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
    searched_parameter_paths,
)
from domains.strategy_parameters.promotion_policy import (
    build_atomic_promotion_decision,
    canonical_fingerprint,
    evaluate_lane_promotion,
    write_json_atomic,
)


def _load_input(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"parameter harness input is unreadable: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError("parameter harness input must be an object.")
    return value


def _rows(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = payload.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or any(
        not isinstance(row, dict)
        for row in value
    ):
        raise ValueError(f"{key} must be an array of objects.")
    return [dict(row) for row in value]


def _lane_evidence(
    payload: dict[str, Any],
    key: str,
    scope: str,
) -> dict[str, Any] | None:
    root = payload.get(key)
    if not isinstance(root, dict):
        return None
    lane = root.get(scope)
    if not isinstance(lane, dict):
        return None
    result = dict(lane)
    blockers = [
        str(item)
        for item in list(result.get("blockers") or [])
        if str(item)
    ]
    if key == "account_replay_evidence" and (
        result.get("completeness") is True
        or result.get("account_pnl_evaluable") is True
    ):
        result.update(
            {
                "status": "incomplete",
                "completeness": False,
                "account_pnl_evaluable": False,
            }
        )
        blockers.append("externally_supplied_account_completion_not_trusted")
    if key == "optimizer_coverage_evidence":
        # The search builds coverage, regret, and sealed-holdout proof itself.
        # External rows are retained only as optional candidate/profile identity
        # assertions and never override internally observed optimizer success.
        result = {
            field: result.get(field)
            for field in (
                "bounded_candidate_count",
                "selected_profile_fingerprint",
                "holdout_profile_fingerprint",
            )
            if result.get(field) is not None
        }
        blockers = []
    result["blockers"] = sorted(set(blockers))
    return result


def _complete_field_count(
    rows: list[dict[str, Any]],
    fields: tuple[str, ...],
) -> int:
    return sum(
        1
        for row in rows
        if all(row.get(field) is not None for field in fields)
    )


def _shared_base_profile_from_development_folds(
    walk_forward: dict[str, Any],
    profiles: list[dict[str, Any]],
    *,
    sealed_sessions: set[str],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    profile_by_id = {
        str(profile.get("profile_id") or "unnamed"): profile
        for profile in profiles
    }
    selected: Counter[str] = Counter()
    eligible_folds = 0
    for fold in list(walk_forward.get("folds") or []):
        if not isinstance(fold, dict) or fold.get("status") != "evaluated":
            continue
        sessions = fold.get("sessions")
        if not isinstance(sessions, dict):
            continue
        used_sessions = {
            str(session)
            for phase in ("training", "validation", "test")
            for session in list(sessions.get(phase) or [])
            if str(session)
        }
        if used_sessions & sealed_sessions:
            continue
        profile_id = str(fold.get("selected_profile_id") or "")
        if profile_id not in profile_by_id:
            continue
        selected[profile_id] += 1
        eligible_folds += 1
    selected_id = selected.most_common(1)[0][0] if selected else None
    return (
        deepcopy(profile_by_id[selected_id]) if selected_id is not None else None,
        {
            "status": (
                "selected_without_shared_holdout"
                if selected_id is not None
                else "insufficient_prefinal_folds"
            ),
            "complete": selected_id is not None,
            "selected_profile_id": selected_id,
            "eligible_fold_count": eligible_folds,
            "sealed_sessions": sorted(sealed_sessions),
        },
    )


def _shared_rolling_cap_effectiveness(
    *,
    observations: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    evaluator: Any,
) -> dict[str, Any]:
    path = "allocation.curve.buy_pace_anchors"
    baseline = next(
        (profile for profile in profiles if not profile.get("mutation_paths")),
        None,
    )
    candidates = [
        profile
        for profile in profiles
        if list(profile.get("mutation_paths") or []) == [path]
    ]
    evaluated_profiles = ([baseline] if baseline is not None else []) + candidates
    rows: list[dict[str, Any]] = []
    for candidate in evaluated_profiles:
        result = evaluator(observations, candidate)
        evidence = result.get("rolling_cap_evidence")
        session_caps = (
            list(evidence.get("session_caps") or [])
            if isinstance(evidence, dict)
            else []
        )
        rows.append(
            {
                "profile_id": candidate.get("profile_id"),
                "status": evidence.get("status") if isinstance(evidence, dict) else None,
                "rolling_5_caps": [
                    item.get("rolling_5_sessions")
                    for item in session_caps
                    if isinstance(item, dict)
                ],
                "rolling_20_caps": [
                    item.get("rolling_20_sessions")
                    for item in session_caps
                    if isinstance(item, dict)
                ],
                "objective": result.get("objective"),
                "block_counts": (
                    dict(evidence.get("block_counts") or {})
                    if isinstance(evidence, dict)
                    else {}
                ),
            }
        )
    applied = bool(rows) and all(
        row["status"] == "candidate_specific_account_replay" for row in rows
    )
    rolling_5_varied = len(
        {json.dumps(row["rolling_5_caps"], sort_keys=True) for row in rows}
    ) > 1
    rolling_20_varied = len(
        {json.dumps(row["rolling_20_caps"], sort_keys=True) for row in rows}
    ) > 1
    outcome_varied = len(
        {
            json.dumps(
                {
                    "objective": row["objective"],
                    "block_counts": row["block_counts"],
                },
                sort_keys=True,
            )
            for row in rows
        }
    ) > 1
    complete = bool(
        baseline is not None
        and candidates
        and applied
        and rolling_5_varied
        and rolling_20_varied
        and outcome_varied
    )
    return {
        "status": "effective" if complete else "needs_evidence",
        "complete": complete,
        "parameter_path": path,
        "candidate_count": len(candidates),
        "candidate_specific_replay_applied": applied,
        "rolling_5_caps_varied": rolling_5_varied,
        "rolling_20_caps_varied": rolling_20_varied,
        "account_outcome_varied": outcome_varied,
        "profiles": rows,
    }


def _development_only_observations(
    observations: list[dict[str, Any]],
    walk_forward: dict[str, Any],
) -> list[dict[str, Any]]:
    """Exclude the sealed final holdout from every candidate-wide audit.

    ``run_walk_forward_search`` owns the only final-holdout evaluation: the
    exact selected profile against its baseline.  Effectiveness and rolling-cap
    coverage inspect every candidate, so allowing those audits to see the
    sealed sessions would leak final evidence back into the promotion gate.
    """

    final_holdout = (
        walk_forward.get("final_holdout")
        if isinstance(walk_forward.get("final_holdout"), dict)
        else {}
    )
    sealed_sessions = {
        str(session)
        for session in list(final_holdout.get("sessions") or [])
        if str(session)
    }
    if not sealed_sessions:
        return list(observations)
    return [
        row
        for row in observations
        if str(row.get("session") or row.get("date") or "")
        not in sealed_sessions
    ]


def _exact_shared_deployment_profiles(
    *,
    shortterm_base: dict[str, Any],
    longterm_base: dict[str, Any],
    shared_profile: dict[str, Any],
) -> dict[str, Any]:
    lanes = {
        "shortterm": deepcopy(shortterm_base),
        "longterm": deepcopy(longterm_base),
    }
    for payload in lanes.values():
        payload["allocation_parameters"] = deepcopy(
            shared_profile["allocation_parameters"]
        )
        payload["daily_overlay_parameters"] = deepcopy(
            shared_profile["daily_overlay_parameters"]
        )
    lane_fingerprints = {
        lane: canonical_fingerprint(payload)
        for lane, payload in lanes.items()
    }
    components = {
        "shortterm_profile_fingerprint": lane_fingerprints["shortterm"],
        "longterm_profile_fingerprint": lane_fingerprints["longterm"],
        "shared_profile_fingerprint": canonical_fingerprint(shared_profile),
    }
    return {
        "lanes": lanes,
        "lane_fingerprints": lane_fingerprints,
        "components": components,
        "fingerprint": canonical_fingerprint(components),
    }


def _shared_exact_holdout_gate(
    *,
    shared_result: dict[str, Any],
    final_test: dict[str, Any] | None,
    exact_deployment: dict[str, Any] | None,
    maximum_drawdown_pct: float = 20.0,
) -> dict[str, Any]:
    final_holdout = (
        shared_result.get("final_holdout")
        if isinstance(shared_result.get("final_holdout"), dict)
        else {}
    )
    objective = (
        float(final_test.get("objective"))
        if isinstance(final_test, dict)
        and isinstance(final_test.get("objective"), (int, float))
        else None
    )
    paired_delta = (
        float(final_holdout.get("paired_objective_delta"))
        if isinstance(final_holdout.get("paired_objective_delta"), (int, float))
        else None
    )
    drawdown = (
        float(final_test.get("max_drawdown_pct"))
        if isinstance(final_test, dict)
        and isinstance(final_test.get("max_drawdown_pct"), (int, float))
        else None
    )
    identity_ready = bool(
        isinstance(exact_deployment, dict)
        and isinstance(final_test, dict)
        and final_test.get("exact_deployment_profile_fingerprint")
        == exact_deployment["fingerprint"]
        and final_test.get("exact_lane_profile_fingerprints")
        == exact_deployment["lane_fingerprints"]
        and final_test.get("shared_profile_fingerprint")
        == exact_deployment["components"]["shared_profile_fingerprint"]
    )
    performance_ready = bool(
        objective is not None
        and objective > 0.0
        and paired_delta is not None
        and paired_delta > 0.0
        and drawdown is not None
        and drawdown >= -abs(float(maximum_drawdown_pct))
    )
    return {
        "ready": identity_ready and performance_ready,
        "identity_ready": identity_ready,
        "performance_ready": performance_ready,
        "objective": objective,
        "paired_objective_delta": paired_delta,
        "max_drawdown_pct": drawdown,
        "maximum_drawdown_pct": abs(float(maximum_drawdown_pct)),
        "exact_deployment_profile_fingerprint": (
            exact_deployment.get("fingerprint")
            if isinstance(exact_deployment, dict)
            else None
        ),
        "observed_deployment_profile_fingerprint": (
            final_test.get("exact_deployment_profile_fingerprint")
            if isinstance(final_test, dict)
            else None
        ),
    }


def _shortterm_input_coverage(
    rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    groups = {
        "rs_raw_components": ("rs_gap", "similarity"),
        "pattern_raw_components": (
            "pattern_name",
            "ma_status",
            "slope20",
            "slope60",
            "gap_ma20_pct",
            "gap_ma60_pct",
            "atr",
            "pullback_from_20d_high_pct",
            "rebound_from_20d_low_pct",
            "vol_ratio_5_20",
        ),
        "quality_raw_components": ("atr", "gap20", "gap60", "vol_ratio"),
        "anomaly_raw_components": (
            "short_trade_ratio",
            "short_trade_ratio_5d",
            "short_trade_ratio_20d",
            "loan_change_5d_pct",
        ),
        "anomaly_value_evidence": (
            "short_trade_value_ratio",
            "short_trade_value_40d_multiple",
        ),
        "wait_distance": ("wait_distance_pct",),
    }
    return {
        name: {
            "required_fields": list(fields),
            "complete_observations": _complete_field_count(rows, fields),
        }
        for name, fields in groups.items()
    }


def _shortterm_replay_limitations(
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not rows:
        return []
    evidence_contracts = (
        (
            "shortterm_rs_raw_components_missing",
            ("rs_gap", "similarity"),
        ),
        (
            "shortterm_pattern_raw_components_missing",
            (
                "pattern_name",
                "ma_status",
                "slope20",
                "slope60",
                "gap_ma20_pct",
                "gap_ma60_pct",
                "atr",
                "pullback_from_20d_high_pct",
                "rebound_from_20d_low_pct",
                "vol_ratio_5_20",
            ),
        ),
        (
            "shortterm_quality_raw_components_missing",
            ("atr", "gap20", "gap60", "vol_ratio"),
        ),
        (
            "shortterm_point_in_time_anomaly_raw_components_missing",
            (
                "short_trade_ratio",
                "short_trade_ratio_5d",
                "short_trade_ratio_20d",
                "loan_change_5d_pct",
            ),
        ),
    )
    completeness = {
        code: _complete_field_count(rows, fields)
        for code, fields in evidence_contracts
    }
    completeness["shortterm_bounded_trade_outcome_incomplete"] = sum(
        1
        for row in rows
        if row.get("outcome_contract") == "bounded_stop_target_then_close"
        and row.get("entry_price") is not None
        and row.get("exit_price") is not None
        and row.get("holding_sessions") is not None
    )
    portfolio = sum(
        1
        for row in rows
        if row.get("portfolio_lifecycle_replayed") is True
    )
    cash_pending = sum(
        1
        for row in rows
        if row.get("cash_and_pending_orders_replayed") is True
    )
    trailing = sum(
        1
        for row in rows
        if row.get("trailing_exit_replayed") is True
    )
    limitations: list[dict[str, Any]] = []
    completeness.update(
        {
            "shortterm_portfolio_lifecycle_not_replayed": portfolio,
            "shortterm_cash_pending_orders_not_replayed": cash_pending,
            "shortterm_trailing_exit_state_not_replayed": trailing,
        }
    )
    for code, complete in completeness.items():
        if complete < len(rows):
            limitations.append(
                {
                    "code": code,
                    "complete_observations": complete,
                    "required_observations": len(rows),
                    "blocks_promotion": True,
                }
            )
    return limitations


def _apply_shortterm_replay_gate(
    lane: dict[str, Any],
    limitations: list[dict[str, Any]],
) -> dict[str, Any]:
    blocking = [
        {key: value for key, value in limitation.items() if key != "blocks_promotion"}
        for limitation in limitations
        if limitation.get("blocks_promotion") is True
    ]
    if not blocking:
        return lane
    existing_codes = {
        str(row.get("code") or "")
        for row in list(lane.get("blockers") or [])
        if isinstance(row, dict)
    }
    lane["blockers"] = [
        *list(lane.get("blockers") or []),
        *[
            blocker
            for blocker in blocking
            if str(blocker.get("code") or "") not in existing_codes
        ],
    ]
    lane["status"] = "rejected"
    lane["shadow_eligible"] = False
    lane["auto_live_allowed"] = False
    return lane


def _apply_required_evidence_gate(
    *,
    scope: str,
    lane: dict[str, Any],
    walk_forward: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    account = (
        walk_forward.get("account_replay_evidence")
        if isinstance(walk_forward.get("account_replay_evidence"), dict)
        else {}
    )
    claim = (
        walk_forward.get("near_maximum_profit_claim")
        if isinstance(walk_forward.get("near_maximum_profit_claim"), dict)
        else {}
    )
    evaluated_results = max(
        0,
        int(account.get("evaluated_result_count") or 0),
    )
    complete_results = max(
        0,
        int(account.get("complete_result_count") or 0),
    )
    account_complete = bool(
        account.get("status") == "complete"
        and evaluated_results > 0
        and complete_results == evaluated_results
    )
    near_maximum_complete = claim.get("eligible") is True
    evidence_blockers: list[dict[str, Any]] = []
    if not account_complete:
        evidence_blockers.append(
            {
                "code": f"{scope}_account_ledger_replay_incomplete",
                "status": account.get("status") or "unavailable",
                "complete_result_count": complete_results,
                "evaluated_result_count": evaluated_results,
                "evidence_blockers": [
                    str(item)
                    for item in list(account.get("blockers") or [])
                    if str(item)
                ],
            }
        )
    if not near_maximum_complete:
        evidence_blockers.append(
            {
                "code": f"{scope}_near_maximum_profit_evidence_incomplete",
                "claim_status": claim.get("status") or "blocked",
                "evidence_blockers": [
                    str(item)
                    for item in list(claim.get("blockers") or [])
                    if str(item)
                ],
            }
        )
    if evidence_blockers:
        existing_codes = {
            str(row.get("code") or "")
            for row in list(lane.get("blockers") or [])
            if isinstance(row, dict)
        }
        lane["blockers"] = [
            *list(lane.get("blockers") or []),
            *[
                blocker
                for blocker in evidence_blockers
                if str(blocker.get("code") or "") not in existing_codes
            ],
        ]
        lane["status"] = "rejected"
        lane["shadow_eligible"] = False
        lane["auto_live_allowed"] = False
    return lane, {
        "complete": account_complete and near_maximum_complete,
        "account_ledger_replay_complete": account_complete,
        "independent_holdout_and_optimizer_complete": near_maximum_complete,
        "account_replay": dict(account),
        "near_maximum_profit_claim": dict(claim),
    }


def _lane_provenance(
    payload: dict[str, Any],
    *,
    scope: str,
    config_fingerprint: str,
    evidence_fingerprint: str,
) -> dict[str, Any]:
    root = (
        payload.get("provenance")
        if isinstance(payload.get("provenance"), dict)
        else {}
    )
    shared = {
        key: value
        for key, value in root.items()
        if key not in {"shortterm", "longterm"}
    }
    lane = (
        root.get(scope)
        if isinstance(root.get(scope), dict)
        else {}
    )
    merged = {**shared, **lane}
    return {
        **merged,
        "point_in_time_membership": (
            merged.get("point_in_time_membership") is True
        ),
        "fees_slippage_included": (
            merged.get("fees_slippage_included") is True
        ),
        "point_in_time_anomaly": (
            merged.get("point_in_time_anomaly") is True
        ),
        "lookahead_free": merged.get("lookahead_free") is True,
        "config_fingerprint": config_fingerprint,
        "evidence_fingerprint": evidence_fingerprint,
    }


def _recent_weight_profiles(
    profiles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    target_path = "shortterm.scoring.final.outer_weights"
    return [
        profile
        for profile in profiles
        if not profile.get("mutation_paths")
        or list(profile.get("mutation_paths") or []) == [target_path]
    ]


def _run_recent_window_weight_harness(
    *,
    config: dict[str, Any],
    short_observations: list[dict[str, Any]],
    short_profiles: list[dict[str, Any]],
    short_evaluator: Any,
    evaluation_contract: str = "bounded_observation_trade_v1",
    sealed_base_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    selection = config["evaluation"]["selection"]
    window_sessions = max(1, int(selection.get("window_sessions") or 63))
    weight_profiles = _recent_weight_profiles(short_profiles)
    expected_weight_profiles = build_recent_shortterm_outer_weight_profiles(
        config
    )
    expected_profile_fingerprints = [
        canonical_fingerprint(profile) for profile in expected_weight_profiles
    ]
    checked_in_shortterm_default = build_default_shortterm_profile(config)
    recent = run_recent_window_search(
        observations=short_observations,
        profiles=weight_profiles,
        baseline_profile=checked_in_shortterm_default,
        evaluator=short_evaluator,
        window_sessions=window_sessions,
        expected_profile_fingerprints=expected_profile_fingerprints,
        required_profile_count=(
            RECENT_SHORTTERM_OUTER_WEIGHT_PROFILE_COUNT
        ),
    )
    selection_completed = recent.get("status") == "selected"
    outer_selection_ready = bool(
        selection_completed and recent.get("promotion_eligible") is True
    )
    outer_shortterm_base = (
        deepcopy(recent["selected_profile_payload"])
        if outer_selection_ready
        else deepcopy(checked_in_shortterm_default)
    )
    buy_activity_profiles = build_shortterm_buy_activity_profiles(
        config,
        base_profile=outer_shortterm_base,
    )
    buy_activity_baseline = next(
        profile
        for profile in buy_activity_profiles
        if float(
            profile["daily_overlay_parameters"]["shortterm"]["new_buy_count"][
                "anchor_market_strength"
            ]
        ) == 80.0
        and float(profile["minimum_total_score"]) == 55.0
        and float(profile["minimum_risk_reward"]) == 1.5
    )
    buy_activity = run_recent_window_search(
        observations=short_observations,
        profiles=buy_activity_profiles,
        baseline_profile=buy_activity_baseline,
        evaluator=evaluate_shortterm_buy_activity_profile,
        window_sessions=window_sessions,
        expected_profile_fingerprints=[
            canonical_fingerprint(profile)
            for profile in buy_activity_profiles
        ],
        required_profile_count=27,
    )
    buy_activity_completed = buy_activity.get("status") == "selected"
    buy_activity_improved = bool(
        buy_activity_completed
        and buy_activity.get("promotion_eligible") is True
    )
    # The live contract promotes only the outer RS/pattern/quality winner.
    # The separate buy-activity grid remains research evidence and must not
    # silently change minimum score, RR, or buy-count anchors.
    shortterm_base = deepcopy(outer_shortterm_base)
    selection_ready = outer_selection_ready
    longterm_base = build_default_longterm_profile(config)
    shared_profile = build_allocation_search_profiles(config)[0]
    exact_deployment = _exact_shared_deployment_profiles(
        shortterm_base=shortterm_base,
        longterm_base=longterm_base,
        shared_profile=shared_profile,
    )
    selection_contract = {
        "mode": "latest_63_session_best",
        "window_sessions": window_sessions,
        "profile_scope": "shortterm_outer_weights_only",
        "evaluation_contract": evaluation_contract,
        "objective": str(
            selection.get("objective")
            or "existing_shortterm_objective"
        ),
        "post_selection_validation": False,
        "validation_sessions": 0,
        "test_sessions": 0,
        "consensus_required": False,
        "longterm_policy": "checked_in_default_retained",
        "promotion_baseline": "checked_in_shortterm_default",
        "promotion_baseline_profile_fingerprint": recent.get(
            "baseline_profile_fingerprint"
        ),
        "strict_objective_improvement_required": True,
        "minimum_objective_improvement": 0.0,
        "exact_profile_set_required": True,
        "expected_profile_count": recent.get("expected_profile_count"),
        "evaluated_profile_count": recent.get(
            "evaluated_candidate_count"
        ),
        "expected_profile_set_fingerprint": recent.get(
            "expected_profile_set_fingerprint"
        ),
        "evaluated_profile_set_fingerprint": recent.get(
            "evaluated_profile_set_fingerprint"
        ),
        "evaluation_ledger_fingerprint": recent.get(
            "evaluation_ledger_fingerprint"
        ),
    }
    recent_sessions = set((recent.get("window") or {}).get("sessions") or [])
    evidence_rows = [
        row
        for row in short_observations
        if str(row.get("session") or row.get("date") or "")
        in recent_sessions
    ]
    config_fingerprint = canonical_fingerprint(config)
    evidence_fingerprint = canonical_fingerprint(
        {
            "selection_contract": selection_contract,
            "window": recent.get("window"),
            "buy_activity": {
                "window": buy_activity.get("window"),
                "evaluation_ledger_fingerprint": buy_activity.get(
                    "evaluation_ledger_fingerprint"
                ),
            },
            "observations": evidence_rows,
            "sealed_base": sealed_base_evidence,
        }
    )
    selection_blockers = [
        dict(blocker)
        for blocker in list(recent.get("blockers") or [])
        if isinstance(blocker, dict)
    ]
    if not buy_activity_completed:
        selection_blockers.extend(
            dict(blocker)
            for blocker in list(buy_activity.get("blockers") or [])
            if isinstance(blocker, dict)
        )
    auto_live_blockers: list[dict[str, Any]] = []
    lanes: dict[str, dict[str, Any]] = {}
    for scope in ("shortterm", "longterm"):
        profile = exact_deployment["lanes"][scope]
        profile_fingerprint = exact_deployment["lane_fingerprints"][scope]
        lanes[scope] = {
            "scope": scope,
            "status": (
                "recent_window_selected"
                if selection_ready and scope == "shortterm"
                else "checked_in_default_retained"
                if selection_ready
                else "rejected"
            ),
            "shadow_eligible": selection_ready,
            "auto_live_allowed": selection_ready,
            "blockers": [] if selection_ready else selection_blockers,
            "auto_live_blockers": (
                auto_live_blockers
                if selection_ready
                else [*selection_blockers, *auto_live_blockers]
            ),
            "profile_id": str(profile.get("profile_id") or scope),
            "profile_payload": profile,
            "profile_fingerprint": profile_fingerprint,
            "baseline_profile_id": recent.get("baseline_profile_id"),
            "baseline_profile_fingerprint": recent.get(
                "baseline_profile_fingerprint"
            ),
            "shared_deployment_profile_fingerprint": exact_deployment[
                "fingerprint"
            ],
            "shared_deployment_components": deepcopy(
                exact_deployment["components"]
            ),
            "metrics": (
                {
                    "selection_mode": selection_contract["mode"],
                    "window": deepcopy(recent.get("window") or {}),
                    "selected_result": deepcopy(
                        recent.get("selected_result") or {}
                    ),
                    "baseline_objective": recent.get("baseline_objective"),
                    "selected_objective": recent.get("selected_objective"),
                    "objective_improvement": recent.get(
                        "objective_improvement"
                    ),
                    "post_selection_validation_performed": False,
                    "buy_activity_selected_result": deepcopy(
                        buy_activity.get("selected_result") or {}
                    ),
                    "buy_activity_objective_improvement": buy_activity.get(
                        "objective_improvement"
                    ),
                }
                if scope == "shortterm"
                else {
                    "selection_mode": "checked_in_default_retained",
                    "post_selection_validation_performed": False,
                }
            ),
            "provenance": {
                "config_fingerprint": config_fingerprint,
                "evidence_fingerprint": evidence_fingerprint,
            },
        }
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    promotion_artifact = build_atomic_promotion_decision(
        policy_key=config["policy_key"],
        generated_at=generated_at,
        config_fingerprint=config_fingerprint,
        shortterm=lanes["shortterm"],
        longterm=lanes["longterm"],
        selection_contract=selection_contract,
    )
    automatic_promotion = {
        "status": promotion_artifact["status"],
        "live_apply_allowed": promotion_artifact["live_apply_allowed"],
        "blockers": [
            *promotion_artifact["blockers"],
            *promotion_artifact["auto_live_blockers"],
        ],
        "config_fingerprint": config_fingerprint,
        "evidence_fingerprint": evidence_fingerprint,
        "selection_contract": selection_contract,
        "shared_anomaly_profile_required": promotion_artifact[
            "shared_anomaly_profile_required"
        ],
        "shared_anomaly_profile_fingerprint": promotion_artifact[
            "shared_anomaly_profile_fingerprint"
        ],
        "shared_allocation_profile_required": promotion_artifact[
            "shared_allocation_profile_required"
        ],
        "shared_allocation_profile_fingerprint": promotion_artifact[
            "shared_allocation_profile_fingerprint"
        ],
        "shared_daily_overlay_profile_required": promotion_artifact[
            "shared_daily_overlay_profile_required"
        ],
        "shared_daily_overlay_profile_fingerprint": promotion_artifact[
            "shared_daily_overlay_profile_fingerprint"
        ],
        "shared_deployment_profile_required": promotion_artifact[
            "shared_deployment_profile_required"
        ],
        "shared_deployment_profile_fingerprint": promotion_artifact[
            "shared_deployment_profile_fingerprint"
        ],
        "shared_deployment_components": promotion_artifact[
            "shared_deployment_components"
        ],
        "lanes": {
            scope: {
                "eligible": bool(lane["auto_live_allowed"]),
                "selected_profile": lane["profile_payload"],
                "selected_profile_fingerprint": lane["profile_fingerprint"],
                "status": lane["status"],
                "blockers": lane["blockers"],
                "auto_live_blockers": lane["auto_live_blockers"],
                "metrics": lane["metrics"],
            }
            for scope, lane in lanes.items()
        },
    }
    selected_profile = recent.get("selected_profile_payload") or {}
    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "status": "selected" if selection_ready else "needs_evidence",
        "live_apply_allowed": promotion_artifact["live_apply_allowed"],
        "promotion_allowed": promotion_artifact["promotion_allowed"],
        "config_policy_key": config["policy_key"],
        "config_fingerprint": config_fingerprint,
        "evidence_fingerprints": {
            "combined": evidence_fingerprint,
            "shortterm": evidence_fingerprint,
            "longterm": None,
        },
        "selection_contract": selection_contract,
        "selected_weights": deepcopy(selected_profile.get("outer_weights")),
        "profile_counts": {
            "shortterm": len(weight_profiles),
            "buy_activity": len(buy_activity_profiles),
            "longterm": 1,
            "shared_allocation": 1,
        },
        "search_strategy": {
            "mode": "bounded_outer_weight_then_buy_activity_grid",
            "post_selection_validation": False,
            "buy_activity": {
                "profile_count": len(buy_activity_profiles),
                "contract": "session_gap20_positive_breadth_proxy_v1",
            },
        },
        "evidence_counts": {
            "shortterm_observations": len(evidence_rows),
            "longterm_observations": 0,
        },
        "evidence_input_coverage": {
            "shortterm": {
                "session_count": len(recent_sessions),
                "required_session_count": window_sessions,
                "sealed_base": deepcopy(sealed_base_evidence),
            },
            "longterm": {"policy": "checked_in_default_retained"},
        },
        "evidence_limitations": {
            "shortterm": [
                {
                    "code": "post_selection_validation_intentionally_disabled",
                    "blocks_selection": False,
                }
            ],
            "longterm": [],
        },
        "evidence_contract": {
            "shortterm": {
                "complete": selection_ready,
                "window_sessions": window_sessions,
            },
            "longterm": {
                "complete": True,
                "policy": "checked_in_default_retained",
            },
        },
        "promotion_blockers": automatic_promotion["blockers"],
        "automatic_promotion": automatic_promotion,
        "promotion_artifact": promotion_artifact,
        "searched_parameter_paths": [
            "shortterm.scoring.final.outer_weights",
            "allocation.daily_overlay.shortterm.new_buy_anchor_strength",
            "shortterm.trade.minimum_total_score",
            "shortterm.trade.minimum_risk_reward",
        ],
        "parameter_consumer_trace": build_consumer_trace(),
        "parameter_effectiveness": {
            "shortterm": {
                "status": "bounded_weight_and_buy_activity_grids_evaluated"
                if selection_ready
                else "needs_evidence"
            },
            "longterm": {"status": "checked_in_default_retained"},
            "shared_allocation": {"status": "checked_in_default_retained"},
        },
        "shortterm": recent,
        "buy_activity": buy_activity,
        "longterm": {
            "status": "checked_in_default_retained",
            "selected_profile_id": exact_deployment["lanes"]["longterm"].get(
                "profile_id"
            ),
            "selected_profile_payload": exact_deployment["lanes"]["longterm"],
        },
        "shared_allocation": {
            "status": "checked_in_default_retained",
            "promotion_ready": selection_ready,
            "promotion_blockers": [] if selection_ready else selection_blockers,
        },
        "safety": {
            "real_account_touched": False,
            "orders_sent": False,
            "deployment_performed": False,
            "forced_buy_enabled": False,
            "anomaly_forced_sell_enabled": False,
            "broker_order_gates_unchanged": True,
        },
    }


def run_harness(
    payload: dict[str, Any],
    *,
    shortterm_base_path: str | Path | None = None,
) -> dict[str, Any]:
    config = load_premarket_parameter_config()
    evaluation = config["evaluation"]
    walk_forward = evaluation["walk_forward"]
    short_folds = (
        walk_forward.get("shortterm") or walk_forward
    )
    long_folds = (
        walk_forward.get("longterm") or walk_forward
    )
    selection = evaluation.get("selection", {})
    selection_mode = str(
        selection.get("mode") or "walk_forward_oos"
    )
    shortterm_window_sessions = (
        max(1, int(selection.get("window_sessions") or 63))
        if selection_mode == "latest_63_session_best"
        else None
    )
    short_observations = _rows(payload, "shortterm_observations")
    shortterm_public_base: dict[str, Any] | None = None
    shortterm_prepared_base: dict[str, Any] | None = None
    shortterm_base_evidence: dict[str, Any] | None = None
    if shortterm_base_path is not None:
        if short_observations:
            raise ValueError(
                "shortterm observations must come from either the harness "
                "input or shortterm_base_path, not both."
            )
        research_contract = (
            config.get("shortterm", {})
            .get("trade", {})
            .get("research_contract", {})
        )
        maximum_holding_sessions = max(
            1,
            int(
                research_contract.get(
                    "maximum_holding_sessions",
                    DEFAULT_MAXIMUM_HOLDING_SESSIONS,
                )
            ),
        )
        shortterm_public_base = load_shortterm_public_base_payload(
            shortterm_base_path
        )
        shortterm_base_evidence = validate_shortterm_simulation_base_identity(
            shortterm_public_base
        )
        shortterm_prepared_base = prepare_shortterm_simulation_base(
            shortterm_public_base,
            window="3m",
        )
        short_observations = load_shortterm_public_base_observations(
            shortterm_base_path,
            maximum_holding_sessions=maximum_holding_sessions,
            window_sessions=shortterm_window_sessions,
            base_payload=shortterm_public_base,
        )
        canonical_sessions = resolve_shortterm_public_base_sessions(
            shortterm_public_base,
            window_sessions=shortterm_window_sessions or 63,
        )
        observed_sessions = {
            str(row.get("session") or row.get("date") or "")
            for row in short_observations
        }
        short_observations.extend(
            {
                "session": session,
                "evidence_marker": True,
                "data_ready": False,
                "evidence_source": str(shortterm_base_path),
            }
            for session in canonical_sessions
            if session not in observed_sessions
        )
        shortterm_public_base = None
    long_observations = _rows(payload, "longterm_observations")
    short_account_evidence = _lane_evidence(
        payload,
        "account_replay_evidence",
        "shortterm",
    )
    long_account_evidence = _lane_evidence(
        payload,
        "account_replay_evidence",
        "longterm",
    )
    short_optimizer_evidence = _lane_evidence(
        payload,
        "optimizer_coverage_evidence",
        "shortterm",
    )
    long_optimizer_evidence = _lane_evidence(
        payload,
        "optimizer_coverage_evidence",
        "longterm",
    )
    shared_account_evidence = _lane_evidence(
        payload,
        "account_replay_evidence",
        "shared_allocation",
    )
    shared_optimizer_evidence = _lane_evidence(
        payload,
        "optimizer_coverage_evidence",
        "shared_allocation",
    )
    short_profiles = build_shortterm_search_profiles(config)
    long_profiles = build_longterm_search_profiles(config)
    shared_profiles = build_allocation_search_profiles(config)

    def short_evaluator(
        observations: list[dict[str, Any]],
        profile: dict[str, Any],
    ) -> dict[str, Any]:
        if shortterm_prepared_base is not None:
            return evaluate_shortterm_public_base_profile(
                None,
                profile,
                window_sessions=shortterm_window_sessions or 63,
                prepared_base=shortterm_prepared_base,
            )
        return evaluate_shortterm_profile(
            observations,
            profile,
            account_replay_evidence=short_account_evidence,
        )

    if selection_mode == "latest_63_session_best":
        return _run_recent_window_weight_harness(
            config=config,
            short_observations=short_observations,
            short_profiles=short_profiles,
            short_evaluator=short_evaluator,
            evaluation_contract=(
                "public_recommendation_lifecycle_equal_weight_v1"
                if shortterm_prepared_base is not None
                else "bounded_observation_trade_v1"
            ),
            sealed_base_evidence=shortterm_base_evidence,
        )

    def long_evaluator(
        observations: list[dict[str, Any]],
        profile: dict[str, Any],
    ) -> dict[str, Any]:
        return evaluate_longterm_profile(
            observations,
            profile,
            account_replay_evidence=long_account_evidence,
        )

    short_result = run_walk_forward_search(
        observations=short_observations,
        profiles=short_profiles,
        evaluator=short_evaluator,
        training_sessions=short_folds["training_sessions"],
        validation_sessions=short_folds["validation_sessions"],
        test_sessions=short_folds["test_sessions"],
        minimum_folds=short_folds["minimum_folds"],
        minimum_evidence_count=evaluation["shortterm"]["minimum_trade_count"],
        optimizer_coverage_evidence=short_optimizer_evidence,
    )
    long_result = run_walk_forward_search(
        observations=long_observations,
        profiles=long_profiles,
        evaluator=long_evaluator,
        training_sessions=long_folds["training_sessions"],
        validation_sessions=long_folds["validation_sessions"],
        test_sessions=long_folds["test_sessions"],
        minimum_folds=long_folds["minimum_folds"],
        minimum_evidence_count=evaluation["longterm"][
            "minimum_candidate_count"
        ],
        optimizer_coverage_evidence=long_optimizer_evidence,
    )
    shared_session_dates = sorted(
        {
            str(row.get("session") or row.get("date") or "")
            for row in [*short_observations, *long_observations]
            if str(row.get("session") or row.get("date") or "")
        }
    )
    shared_sealed_sessions = set(
        shared_session_dates[-int(long_folds["test_sessions"]) :]
    )
    short_shared_base, short_shared_base_evidence = (
        _shared_base_profile_from_development_folds(
            short_result,
            short_profiles,
            sealed_sessions=shared_sealed_sessions,
        )
    )
    long_shared_base, long_shared_base_evidence = (
        _shared_base_profile_from_development_folds(
            long_result,
            long_profiles,
            sealed_sessions=shared_sealed_sessions,
        )
    )
    if short_shared_base is None:
        short_shared_base = build_default_shortterm_profile(config)
    if long_shared_base is None:
        long_shared_base = build_default_longterm_profile(config)
    shared_observations = [
        {**row, "_deployment_lane": "shortterm"}
        for row in short_observations
    ] + [
        {**row, "_deployment_lane": "longterm"}
        for row in long_observations
    ]

    def shared_evaluator(
        observations: list[dict[str, Any]],
        profile: dict[str, Any],
    ) -> dict[str, Any]:
        return evaluate_shared_deployment_profile(
            observations,
            profile,
            shortterm_profile=short_shared_base,
            longterm_profile=long_shared_base,
            account_replay_evidence=shared_account_evidence,
        )

    shared_result = run_walk_forward_search(
        observations=shared_observations,
        profiles=shared_profiles,
        evaluator=shared_evaluator,
        training_sessions=long_folds["training_sessions"],
        validation_sessions=long_folds["validation_sessions"],
        test_sessions=long_folds["test_sessions"],
        minimum_folds=long_folds["minimum_folds"],
        minimum_evidence_count=max(
            evaluation["shortterm"]["minimum_trade_count"],
            evaluation["longterm"]["minimum_candidate_count"],
        ),
        optimizer_coverage_evidence=shared_optimizer_evidence,
    )
    short_development_observations = _development_only_observations(
        short_observations,
        short_result,
    )
    long_development_observations = _development_only_observations(
        long_observations,
        long_result,
    )
    shared_development_observations = _development_only_observations(
        shared_observations,
        shared_result,
    )
    short_effects = audit_profile_effects(
        observations=short_development_observations,
        profiles=short_profiles,
        evaluator=short_evaluator,
    )
    long_effects = audit_profile_effects(
        observations=long_development_observations,
        profiles=long_profiles,
        evaluator=long_evaluator,
    )
    shared_effects = audit_profile_effects(
        observations=shared_development_observations,
        profiles=shared_profiles,
        evaluator=shared_evaluator,
    )
    shared_rolling_cap_effects = _shared_rolling_cap_effectiveness(
        observations=shared_development_observations,
        profiles=shared_profiles,
        evaluator=shared_evaluator,
    )
    config_fingerprint = canonical_fingerprint(config)
    short_evidence_fingerprint = canonical_fingerprint(
        {
            "observations": short_observations,
            "account_replay_evidence": short_account_evidence,
            "optimizer_coverage_evidence": short_optimizer_evidence,
        }
    )
    long_evidence_fingerprint = canonical_fingerprint(
        {
            "observations": long_observations,
            "account_replay_evidence": long_account_evidence,
            "optimizer_coverage_evidence": long_optimizer_evidence,
        }
    )
    evidence_fingerprint = canonical_fingerprint(
        {
            "shortterm": short_evidence_fingerprint,
            "longterm": long_evidence_fingerprint,
        }
    )
    short_coverage = _shortterm_input_coverage(short_observations)
    short_replay_limitations = _shortterm_replay_limitations(
        short_observations
    )
    long_coverage = {"observations": len(long_observations)}
    short_promotion = evaluate_lane_promotion(
        scope="shortterm",
        walk_forward=short_result,
        effectiveness=short_effects,
        observation_count=len(short_observations),
        input_coverage=short_coverage,
        provenance=_lane_provenance(
            payload,
            scope="shortterm",
            config_fingerprint=config_fingerprint,
            evidence_fingerprint=short_evidence_fingerprint,
        ),
    )
    short_promotion = _apply_shortterm_replay_gate(
        short_promotion,
        short_replay_limitations,
    )
    short_promotion, short_evidence_contract = _apply_required_evidence_gate(
        scope="shortterm",
        lane=short_promotion,
        walk_forward=short_result,
    )
    long_promotion = evaluate_lane_promotion(
        scope="longterm",
        walk_forward=long_result,
        effectiveness=long_effects,
        observation_count=len(long_observations),
        input_coverage=long_coverage,
        provenance=_lane_provenance(
            payload,
            scope="longterm",
            config_fingerprint=config_fingerprint,
            evidence_fingerprint=long_evidence_fingerprint,
        ),
    )
    long_promotion, long_evidence_contract = _apply_required_evidence_gate(
        scope="longterm",
        lane=long_promotion,
        walk_forward=long_result,
    )
    shared_selected = shared_result.get("consensus_profile_payload")
    shared_claim = (
        shared_result.get("near_maximum_profit_claim")
        if isinstance(shared_result.get("near_maximum_profit_claim"), dict)
        else {}
    )
    shared_final_test = (
        shared_result.get("final_holdout", {}).get("test")
        if isinstance(shared_result.get("final_holdout"), dict)
        else None
    )
    exact_shared_deployment = (
        _exact_shared_deployment_profiles(
            shortterm_base=short_shared_base,
            longterm_base=long_shared_base,
            shared_profile=shared_selected,
        )
        if isinstance(shared_selected, dict)
        else None
    )
    shared_exact_gate = _shared_exact_holdout_gate(
        shared_result=shared_result,
        final_test=shared_final_test,
        exact_deployment=exact_shared_deployment,
    )
    shared_final_objective = shared_exact_gate["objective"]
    shared_final_delta = shared_exact_gate["paired_objective_delta"]
    shared_final_drawdown = shared_exact_gate["max_drawdown_pct"]
    shared_exact_identity_ready = shared_exact_gate["identity_ready"]
    shared_positive_holdout_ready = shared_exact_gate["performance_ready"]
    shared_weight_evidence = (
        shared_final_test.get("market_strength_weight_evidence")
        if isinstance(shared_final_test, dict)
        and isinstance(
            shared_final_test.get("market_strength_weight_evidence"),
            dict,
        )
        else {}
    )
    shared_weights_ready = bool(
        shared_weight_evidence.get("status")
        == "candidate_weights_evaluated"
        and shared_weight_evidence.get("complete") is True
        and int(shared_weight_evidence.get("evaluated_session_count") or 0)
        > 0
    )
    shared_bases_ready = bool(
        short_shared_base_evidence.get("complete") is True
        and long_shared_base_evidence.get("complete") is True
    )
    shared_account_objective_ready = bool(
        isinstance(shared_final_test, dict)
        and shared_final_test.get("account_objective", {}).get("status")
        == "applied"
        and shared_final_test.get("account_replay_evidence", {}).get(
            "candidate_specific"
        )
        is True
        and shared_final_test.get("rolling_cap_evidence", {}).get("status")
        == "candidate_specific_account_replay"
        and shared_final_test.get("overlay_state_replay", {}).get("status")
        == "sequential_runtime_equivalent"
    )
    rolling_cap_path = "allocation.curve.buy_pace_anchors"
    shared_rolling_cap_effect_ready = bool(
        shared_rolling_cap_effects.get("complete") is True
    )
    shared_ready = bool(
        shared_result.get("status") == "validated"
        and isinstance(shared_selected, dict)
        and shared_claim.get("eligible") is True
        and shared_weights_ready
        and shared_bases_ready
        and shared_account_objective_ready
        and shared_rolling_cap_effect_ready
        and shared_exact_identity_ready
        and shared_positive_holdout_ready
        and all(
            isinstance(lane.get("profile_payload"), dict)
            for lane in (short_promotion, long_promotion)
        )
    )
    shared_blockers: list[dict[str, Any]] = []
    if shared_result.get("status") != "validated":
        shared_blockers.append(
            {"code": "shared_allocation_walk_forward_not_validated"}
        )
    if not isinstance(shared_selected, dict):
        shared_blockers.append(
            {"code": "shared_allocation_consensus_profile_missing"}
        )
    if shared_claim.get("eligible") is not True:
        shared_blockers.append(
            {
                "code": "shared_allocation_account_or_holdout_evidence_incomplete",
                "evidence_blockers": list(shared_claim.get("blockers") or []),
            }
        )
    if not shared_weights_ready:
        shared_blockers.append(
            {
                "code": "shared_market_strength_weights_not_evaluated_from_raw_components",
                "evidence": shared_weight_evidence,
            }
        )
    if not shared_bases_ready:
        shared_blockers.append(
            {
                "code": "shared_upstream_base_profile_holdout_isolation_incomplete",
                "shortterm": short_shared_base_evidence,
                "longterm": long_shared_base_evidence,
            }
        )
    if not shared_account_objective_ready:
        shared_blockers.append(
            {
                "code": "shared_candidate_specific_account_objective_incomplete",
                "account_objective": (
                    shared_final_test.get("account_objective")
                    if isinstance(shared_final_test, dict)
                    else None
                ),
            }
        )
    if not shared_rolling_cap_effect_ready:
        shared_blockers.append(
            {
                "code": "shared_rolling_5_20_cap_effect_not_materially_verified",
                "parameter_path": rolling_cap_path,
                "evidence": shared_rolling_cap_effects,
            }
        )
    if not shared_exact_identity_ready:
        shared_blockers.append(
            {
                "code": "shared_exact_deployment_profile_identity_mismatch",
                "expected_fingerprint": (
                    exact_shared_deployment.get("fingerprint")
                    if isinstance(exact_shared_deployment, dict)
                    else None
                ),
                "observed_fingerprint": (
                    shared_final_test.get("exact_deployment_profile_fingerprint")
                    if isinstance(shared_final_test, dict)
                    else None
                ),
            }
        )
    if not shared_positive_holdout_ready:
        shared_blockers.append(
            {
                "code": "shared_exact_final_holdout_not_positive_or_not_better",
                "objective": shared_final_objective,
                "paired_objective_delta": shared_final_delta,
                "max_drawdown_pct": shared_final_drawdown,
                "maximum_drawdown_pct": 20.0,
            }
        )
    for lane in (short_promotion, long_promotion):
        if shared_ready:
            scope = str(lane.get("scope") or "")
            lane["profile_payload"] = deepcopy(
                exact_shared_deployment["lanes"][scope]
            )
            lane["profile_id"] = (
                f"{lane['profile_payload'].get('profile_id') or scope}"
                f"+{shared_selected.get('profile_id') or 'shared'}"
            )
            lane["profile_fingerprint"] = exact_shared_deployment[
                "lane_fingerprints"
            ][scope]
            lane["shared_deployment_profile_fingerprint"] = (
                exact_shared_deployment["fingerprint"]
            )
            lane["shared_deployment_components"] = deepcopy(
                exact_shared_deployment["components"]
            )
            lane["metrics"] = {
                **dict(lane.get("metrics") or {}),
                "profile_identity": "exact_shared_sealed_holdout_profile",
                "exact_profile_fingerprint": lane["profile_fingerprint"],
                "shared_final_holdout_objective": shared_final_objective,
                "shared_final_holdout_paired_objective_delta": shared_final_delta,
                "shared_final_holdout_max_drawdown_pct": shared_final_drawdown,
                "shared_lane_metrics": deepcopy(
                    shared_final_test.get(scope) or {}
                ),
            }
        else:
            lane["auto_live_allowed"] = False
            lane["shadow_eligible"] = False
            lane["status"] = "rejected"
            lane["blockers"] = [
                *list(lane.get("blockers") or []),
                *shared_blockers,
            ]
            lane["auto_live_blockers"] = [
                *list(lane.get("auto_live_blockers") or []),
                *shared_blockers,
            ]
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    promotion_artifact = build_atomic_promotion_decision(
        policy_key=config["policy_key"],
        generated_at=generated_at,
        config_fingerprint=config_fingerprint,
        shortterm=short_promotion,
        longterm=long_promotion,
    )
    automatic_promotion = {
        "status": promotion_artifact["status"],
        "live_apply_allowed": promotion_artifact[
            "live_apply_allowed"
        ],
        "blockers": [
            *promotion_artifact["blockers"],
            *promotion_artifact["auto_live_blockers"],
        ],
        "config_fingerprint": config_fingerprint,
        "evidence_fingerprint": evidence_fingerprint,
        "shared_anomaly_profile_required": promotion_artifact[
            "shared_anomaly_profile_required"
        ],
        "shared_anomaly_profile_fingerprint": promotion_artifact[
            "shared_anomaly_profile_fingerprint"
        ],
        "shared_allocation_profile_required": promotion_artifact[
            "shared_allocation_profile_required"
        ],
        "shared_allocation_profile_fingerprint": promotion_artifact[
            "shared_allocation_profile_fingerprint"
        ],
        "shared_daily_overlay_profile_required": promotion_artifact[
            "shared_daily_overlay_profile_required"
        ],
        "shared_daily_overlay_profile_fingerprint": promotion_artifact[
            "shared_daily_overlay_profile_fingerprint"
        ],
        "shared_deployment_profile_required": promotion_artifact[
            "shared_deployment_profile_required"
        ],
        "shared_deployment_profile_fingerprint": promotion_artifact[
            "shared_deployment_profile_fingerprint"
        ],
        "shared_deployment_components": promotion_artifact[
            "shared_deployment_components"
        ],
        "lanes": {
            scope: {
                "eligible": bool(lane["auto_live_allowed"]),
                "selected_profile": lane["profile_payload"],
                "selected_profile_fingerprint": lane[
                    "profile_fingerprint"
                ],
                "status": lane["status"],
                "blockers": lane["blockers"],
                "auto_live_blockers": lane["auto_live_blockers"],
                "metrics": lane["metrics"],
            }
            for scope, lane in (
                ("shortterm", short_promotion),
                ("longterm", long_promotion),
            )
        },
    }
    status = (
        "validated"
        if promotion_artifact["live_apply_allowed"]
        else "needs_evidence"
    )
    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "status": status,
        "live_apply_allowed": promotion_artifact[
            "live_apply_allowed"
        ],
        "promotion_allowed": promotion_artifact[
            "promotion_allowed"
        ],
        "config_policy_key": config["policy_key"],
        "config_fingerprint": config_fingerprint,
        "evidence_fingerprints": {
            "combined": evidence_fingerprint,
            "shortterm": short_evidence_fingerprint,
            "longterm": long_evidence_fingerprint,
        },
        "profile_counts": {
            "shortterm": len(short_profiles),
            "longterm": len(long_profiles),
            "shared_allocation": len(shared_profiles),
        },
        "search_strategy": {
            "mode": "coordinate_plus_deterministic_interaction",
            "selection": "robust_near_best_maximin_training_validation",
            "shortterm": {
                "coordinate_profiles": sum(
                    1
                    for profile in short_profiles
                    if profile.get("search_kind") != "deterministic_interaction"
                ),
                "interaction_profiles": sum(
                    1
                    for profile in short_profiles
                    if profile.get("search_kind") == "deterministic_interaction"
                ),
            },
            "longterm": {
                "coordinate_profiles": sum(
                    1
                    for profile in long_profiles
                    if profile.get("search_kind")
                    != "deterministic_interaction"
                ),
                "interaction_profiles": sum(
                    1
                    for profile in long_profiles
                    if profile.get("search_kind")
                    == "deterministic_interaction"
                ),
            },
            "shared_allocation": {
                "coordinate_profiles": sum(
                    1
                    for profile in shared_profiles
                    if profile.get("search_kind")
                    != "deterministic_interaction"
                ),
                "interaction_profiles": sum(
                    1
                    for profile in shared_profiles
                    if profile.get("search_kind")
                    == "deterministic_interaction"
                ),
                "selection": "combined_shortterm_longterm_objective",
            },
        },
        "evidence_counts": {
            "shortterm_observations": len(short_observations),
            "longterm_observations": len(long_observations),
        },
        "evidence_input_coverage": {
            "shortterm": short_coverage,
            "longterm": long_coverage,
        },
        "evidence_limitations": {
            "shortterm": short_replay_limitations,
            "longterm": [],
        },
        "evidence_contract": {
            "shortterm": short_evidence_contract,
            "longterm": long_evidence_contract,
        },
        "promotion_blockers": automatic_promotion["blockers"],
        "automatic_promotion": automatic_promotion,
        "promotion_artifact": promotion_artifact,
        "searched_parameter_paths": searched_parameter_paths(config),
        "parameter_consumer_trace": build_consumer_trace(),
        "parameter_effectiveness": {
            "shortterm": short_effects,
            "longterm": long_effects,
            "shared_allocation": shared_effects,
            "shared_rolling_caps": shared_rolling_cap_effects,
        },
        "shortterm": short_result,
        "longterm": long_result,
        "shared_allocation": {
            **shared_result,
            "promotion_ready": shared_ready,
            "promotion_blockers": shared_blockers,
            "upstream_base_profile_evidence": {
                "shortterm": short_shared_base_evidence,
                "longterm": long_shared_base_evidence,
            },
        },
        "safety": {
            "real_account_touched": False,
            "orders_sent": False,
            "deployment_performed": False,
            "forced_buy_enabled": False,
            "anomaly_forced_sell_enabled": False,
        },
    }


def run_holdings_goal_scenarios() -> dict[str, Any]:
    """Combined-lane structural stress checks, not historical profit proof."""
    from domains.risk.premarket_parameter_policy import interpolate_allocation_parameters
    from domains.strategy_parameters.account_ledger_replay import (
        AccountLedgerReplayPolicy, replay_account_ledger, summarize_holdings_goal,
    )

    config = load_premarket_parameter_config()
    goal = config["evaluation"]["holdings_goal"]
    capital = goal["planning_capital_krw"]
    shortterm_defaults = config["shortterm"]["trade"]["defaults"]
    longterm_defaults = config["longterm"]["portfolio"]["defaults"]
    position_capacities = {
        "shortterm": int(shortterm_defaults["maximum_positions"]),
        "longterm": int(longterm_defaults["maximum_positions"]),
    }
    position_capacity = sum(position_capacities.values())
    strong_allocation = interpolate_allocation_parameters(100, config=config)
    dates = []
    cursor = date(2026, 1, 5)
    while len(dates) < goal["horizon_sessions"]:
        if cursor.weekday() < 5:
            dates.append(cursor.isoformat())
        cursor += timedelta(days=1)
    shortterm_codes = [
        f"STS{index:03}" for index in range(position_capacities["shortterm"])
    ]
    longterm_codes = [
        f"LTS{index:03}" for index in range(position_capacities["longterm"])
    ]
    codes = shortterm_codes + longterm_codes

    def research_intent(*, session: str, code: str, lane: str, priority: int) -> dict[str, Any]:
        return {
            "intent_id": f"{session}:{lane}:{code}",
            "code": code,
            "lane": lane,
            "action": "RESEARCH_BUY_INTENT",
            "hypothetical": True,
            "broker_order": False,
            "priority": priority,
            "entry_max": 10000,
            "stop_loss": 9000,
            "stop_loss_pct": 10,
            "target_1_r_multiple": 1.5,
            "target_2_r_multiple": 2.5,
            "trailing_stop_pct": 10,
            "max_holding_sessions": 80 if lane == "shortterm" else 120,
        }

    reports = {}
    for scenario in ("strong_cash_start", "weak_market", "data_outage", "protective_sell", "pending_cash"):
        sessions, overrides = [], {}
        modeled_buy_block_reasons: dict[str, list[str]] = {}
        for index, session in enumerate(dates):
            strength = 25 if scenario == "weak_market" else 100
            allocation = interpolate_allocation_parameters(strength, config=config)
            ready = not (scenario == "data_outage" and 10 <= index < 20)
            if scenario == "weak_market":
                modeled_buy_block_reasons[session] = [
                    "market_strength_below_activity_condition"
                ]
            elif not ready:
                modeled_buy_block_reasons[session] = ["data_readiness_unavailable"]
            bars = [dict(code=code, open=10000, high=10000, low=10000, close=10000) for code in codes]
            if scenario == "protective_sell" and index == 20:
                bars[0].update(open=8900, high=8900, low=8800, close=8900)
            intents = []
            if ready and scenario not in {"weak_market", "pending_cash"}:
                intents = [
                    research_intent(
                        session=session,
                        code=shortterm_codes[index % len(shortterm_codes)],
                        lane="shortterm",
                        priority=0,
                    ),
                    research_intent(
                        session=session,
                        code=longterm_codes[index % len(longterm_codes)],
                        lane="longterm",
                        priority=1,
                    ),
                ]
            orders = []
            if scenario == "pending_cash" and index == 0:
                orders = [dict(
                    order_id=f"{session}:pending", code=shortterm_codes[0],
                    strategy_scope="shortterm", quantity=100,
                    limit_price=10000, status="pending",
                    stop_loss=9000, target_1=11000, target_2=12000,
                    trailing_stop_pct=10, max_holding_sessions=80,
                )]
            elif scenario == "pending_cash" and index == 1:
                orders = [dict(
                    order_id=f"{session}:cash-check", code=shortterm_codes[1],
                    strategy_scope="shortterm", quantity=100,
                    limit_price=10000, fill_price=10000, status="filled",
                    stop_loss=9000, target_1=11000, target_2=12000,
                    trailing_stop_pct=10, max_holding_sessions=80,
                )]
            sessions.append(
                dict(
                    date=session,
                    bars=bars,
                    buy_orders=orders,
                    research_intents=intents,
                )
            )
            overrides[session] = {
                key: allocation[key] for key in (
                    "target_exposure_ratio", "ceiling_ratio", "daily_hard_buy_ratio",
                    "rolling_5_buy_ratio", "rolling_20_buy_ratio",
                )
            }
            overrides[session]["ramp_sessions"] = config["allocation"]["ramp"]["default_sessions"]
        initial_positions = []
        initial_cash = capital
        if scenario == "protective_sell":
            initial_cash = 19000000
            initial_positions = [dict(
                code=shortterm_codes[0], strategy_scope="shortterm",
                quantity=3100, avg_price=10000,
                opened_on="2026-01-02", holding_sessions=0,
                stop_loss=9000, target_1=11000, target_2=12000,
                trailing_stop_pct=10, max_holding_sessions=80,
            )]
        if scenario == "pending_cash":
            initial_cash = 1500000
        replay = replay_account_ledger(
            initial_cash=initial_cash, initial_positions=initial_positions,
            sessions=sessions,
            # Cash stress deliberately uses planning caps with less actual cash.
            session_allocation_overrides=None if scenario == "pending_cash" else overrides,
            policy=AccountLedgerReplayPolicy(
                max_positions=position_capacity,
                shortterm_max_positions=position_capacities["shortterm"],
                longterm_max_positions=position_capacities["longterm"],
                planning_capital_krw=capital,
                minimum_position_notional_krw=300000,
                daily_committed_buy_cap=capital * strong_allocation["daily_hard_buy_ratio"],
                rolling_5_session_committed_buy_cap=capital * strong_allocation["rolling_5_buy_ratio"],
                rolling_20_session_committed_buy_cap=capital * strong_allocation["rolling_20_buy_ratio"],
                buy_cost_bps=20, sell_cost_bps=20,
            ),
        )
        reports[scenario] = {
            "goal": summarize_holdings_goal(replay, **goal),
            "completeness": replay["completeness"],
            "blockers": replay["blockers"],
            "initial_cash": initial_cash,
            "events": replay["events"],
            "sessions": replay["sessions"],
            "modeled_buy_block_reasons": modeled_buy_block_reasons,
        }
    return {
        "status": "research_only", "config_fingerprint": canonical_fingerprint(config),
        "goal": goal, "scenarios": reports,
        "scope": "combined_shortterm_longterm_capacity_stress",
        "position_capacity": position_capacity,
        "position_capacities": position_capacities,
        "orders_authorized": False, "promotion_eligible": False,
        "limitations": [
            "synthetic_weekdays_and_flat_prices_not_historical_market_evidence",
            "readiness_is_modeled_by_absent_buy_intents_not_live_gate_proof",
            "count_stabilization_is_simplified_not_a_full_runtime_replay",
            "topups_only_repair_under_minimum_positions_not_general_scaling",
            "not_a_full_intraday_broker_risk_or_live_readiness_proof",
            "historical_candidate_evidence_is_reported_separately_when_available",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run short/long walk-forward parameter research."
    )
    parser.add_argument("--input", type=Path)
    parser.add_argument("--shortterm-base", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--promotion-output", type=Path)
    parser.add_argument("--holdings-goal-scenarios", action="store_true")
    args = parser.parse_args()
    if args.holdings_goal_scenarios:
        if args.input or args.shortterm_base or args.promotion_output:
            parser.error("goal scenarios cannot be combined with input or promotion")
        report = run_holdings_goal_scenarios()
        write_json_atomic(args.output, report)
        print(json.dumps({"status": report["status"], "output": str(args.output)}))
        return 0
    if args.input is None and args.shortterm_base is None:
        parser.error("--input or --shortterm-base is required")
    payload = (
        _load_input(args.input)
        if args.input is not None
        else {}
    )
    report = run_harness(
        payload,
        shortterm_base_path=args.shortterm_base,
    )
    write_json_atomic(args.output, report)
    if args.promotion_output is not None:
        write_json_atomic(
            args.promotion_output,
            report["promotion_artifact"],
        )
    print(
        json.dumps(
            {
                "status": report["status"],
                "output": str(args.output),
                "profile_counts": report["profile_counts"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["status"] in {"selected", "validated"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
