from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.effectiveness_audit import (
    audit_profile_effects,
    build_consumer_trace,
)
from domains.strategy_parameters.evidence_adapters import (
    DEFAULT_MAXIMUM_HOLDING_SESSIONS,
    load_shortterm_public_base_observations,
)
from domains.strategy_parameters.evaluation_harness import (
    evaluate_longterm_profile,
    evaluate_shortterm_profile,
    run_walk_forward_search,
)
from domains.strategy_parameters.profile_search import (
    build_longterm_search_profiles,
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
    evaluated_candidate_count = result.get("evaluated_candidate_count")
    has_evaluated_candidates = bool(
        isinstance(evaluated_candidate_count, (int, float))
        and not isinstance(evaluated_candidate_count, bool)
        and evaluated_candidate_count > 0
    )
    if key == "optimizer_coverage_evidence" and (
        result.get("independent_holdout_passed") is True
        or has_evaluated_candidates
    ):
        result.update(
            {
                "status": "incomplete",
                "evaluated_candidate_count": 0,
                "independent_holdout_passed": False,
                "holdout_is_independent": False,
            }
        )
        blockers.append("externally_supplied_optimizer_completion_not_trusted")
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
    short_observations = _rows(payload, "shortterm_observations")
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
        short_observations = load_shortterm_public_base_observations(
            shortterm_base_path,
            maximum_holding_sessions=maximum_holding_sessions,
        )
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
    short_profiles = build_shortterm_search_profiles(config)
    long_profiles = build_longterm_search_profiles(config)

    def short_evaluator(
        observations: list[dict[str, Any]],
        profile: dict[str, Any],
    ) -> dict[str, Any]:
        return evaluate_shortterm_profile(
            observations,
            profile,
            account_replay_evidence=short_account_evidence,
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
    short_effects = audit_profile_effects(
        observations=short_observations,
        profiles=short_profiles,
        evaluator=short_evaluator,
    )
    long_effects = audit_profile_effects(
        observations=long_observations,
        profiles=long_profiles,
        evaluator=long_evaluator,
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
        },
        "shortterm": short_result,
        "longterm": long_result,
        "safety": {
            "real_account_touched": False,
            "orders_sent": False,
            "deployment_performed": False,
            "forced_buy_enabled": False,
            "anomaly_forced_sell_enabled": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run short/long walk-forward parameter research."
    )
    parser.add_argument("--input", type=Path)
    parser.add_argument("--shortterm-base", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--promotion-output", type=Path)
    args = parser.parse_args()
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
    return 0 if report["status"] == "validated" else 2


if __name__ == "__main__":
    raise SystemExit(main())
