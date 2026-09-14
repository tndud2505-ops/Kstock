from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime
from statistics import mean, pstdev
from typing import Any, Callable, Iterable, Mapping

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
    normalize_allocation_parameters,
    shortterm_buy_count_limits,
)


ProfileEvaluator = Callable[[list[dict[str, Any]], dict[str, Any]], dict[str, Any]]


def _number(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(default)
    return parsed if math.isfinite(parsed) else float(default)


def _profile_fingerprint(profile: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            profile,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _normalized_weights(value: Any, keys: tuple[str, ...]) -> dict[str, float]:
    raw = value if isinstance(value, dict) else {}
    parsed = {key: max(0.0, _number(raw.get(key))) for key in keys}
    total = sum(parsed.values())
    if total <= 0.0:
        return {key: 1.0 / len(keys) for key in keys}
    return {key: parsed[key] / total for key in keys}


def _max_drawdown_pct(returns_pct: Iterable[float]) -> float:
    equity = 1.0
    peak = 1.0
    worst = 0.0
    for item in returns_pct:
        equity *= 1.0 + float(item) / 100.0
        peak = max(peak, equity)
        if peak > 0.0:
            worst = min(worst, (equity / peak - 1.0) * 100.0)
    return round(worst, 4)


def _cumulative_return_pct(returns_pct: Iterable[float]) -> float:
    equity = 1.0
    for item in returns_pct:
        equity *= 1.0 + float(item) / 100.0
    return round((equity - 1.0) * 100.0, 4)


def _unavailable_account_replay_evidence() -> dict[str, Any]:
    return {
        "status": "unavailable",
        "completeness": False,
        "blockers": ["account_replay_evidence_unavailable"],
        "initial_equity": None,
        "ending_equity": None,
        "net_return_pct": None,
        "max_drawdown_pct": None,
        "account_pnl_evaluable": False,
    }


def _account_replay_evidence(
    evidence: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if evidence is None:
        return _unavailable_account_replay_evidence()
    if not isinstance(evidence, Mapping):
        result = _unavailable_account_replay_evidence()
        result.update(
            {
                "status": "incomplete",
                "blockers": ["account_replay_evidence_must_be_mapping"],
            }
        )
        return result

    replay_result: Any = evidence.get("replay_result")
    if replay_result is None and isinstance(evidence.get("replay_input"), Mapping):
        try:
            from domains.strategy_parameters.account_ledger_replay import (
                AccountLedgerReplayPolicy,
                replay_account_ledger,
            )

            replay_input = dict(evidence["replay_input"])
            raw_policy = replay_input.get("policy")
            if isinstance(raw_policy, Mapping):
                replay_input["policy"] = AccountLedgerReplayPolicy(**dict(raw_policy))
            replay_result = replay_account_ledger(**replay_input)
        except (KeyError, TypeError, ValueError) as exc:
            result = _unavailable_account_replay_evidence()
            result.update(
                {
                    "status": "incomplete",
                    "blockers": [
                        f"account_replay_execution_failed:{type(exc).__name__}"
                    ],
                }
            )
            return result
    if replay_result is None and "completeness" in evidence:
        replay_result = evidence
    if not isinstance(replay_result, Mapping):
        result = _unavailable_account_replay_evidence()
        result.update(
            {
                "status": "incomplete",
                "blockers": ["account_replay_result_missing"],
            }
        )
        return result

    blockers = [str(item) for item in list(replay_result.get("blockers") or []) if str(item)]
    if replay_result.get("completeness") is not True:
        blockers.insert(0, "account_replay_incomplete")

    initial_equity = _number(
        evidence.get("initial_equity", replay_result.get("initial_cash")),
        math.nan,
    )
    ending_equity = _number(replay_result.get("ending_equity"), math.nan)
    if not math.isfinite(initial_equity) or initial_equity <= 0.0:
        blockers.append("account_replay_initial_equity_missing_or_nonpositive")
    if not math.isfinite(ending_equity) or ending_equity < 0.0:
        blockers.append("account_replay_ending_equity_missing_or_negative")

    raw_curve = evidence.get("equity_curve", replay_result.get("equity_curve"))
    curve: list[float] = []
    if isinstance(raw_curve, list):
        for index, item in enumerate(raw_curve):
            raw_value = item.get("equity") if isinstance(item, Mapping) else item
            parsed = _number(raw_value, math.nan)
            if not math.isfinite(parsed) or parsed < 0.0:
                blockers.append(f"account_replay_equity_curve_invalid:{index}")
                continue
            curve.append(parsed)
    else:
        blockers.append("account_replay_equity_curve_unavailable")
    processed_sessions = max(0, int(_number(replay_result.get("processed_session_count"), 0)))
    if not curve:
        blockers.append("account_replay_equity_curve_empty")
    if processed_sessions <= 0:
        blockers.append("account_replay_processed_session_count_missing")
    if curve and processed_sessions and len(curve) != processed_sessions:
        blockers.append("account_replay_equity_curve_session_count_mismatch")
    if curve and math.isfinite(ending_equity) and not math.isclose(
        curve[-1], ending_equity, rel_tol=1e-9, abs_tol=1e-6
    ):
        blockers.append("account_replay_equity_curve_ending_equity_mismatch")

    blockers = sorted(set(blockers))
    complete = not blockers
    net_return_pct = (
        round((ending_equity / initial_equity - 1.0) * 100.0, 6)
        if complete
        else None
    )
    max_drawdown_pct = None
    if complete:
        peak = initial_equity
        worst = 0.0
        for equity in curve:
            peak = max(peak, equity)
            if peak > 0.0:
                worst = min(worst, (equity / peak - 1.0) * 100.0)
        max_drawdown_pct = round(worst, 6)
    return {
        "status": "complete" if complete else "incomplete",
        "completeness": complete,
        "blockers": blockers,
        "initial_equity": round(initial_equity, 6) if math.isfinite(initial_equity) else None,
        "ending_equity": round(ending_equity, 6) if math.isfinite(ending_equity) else None,
        "processed_session_count": processed_sessions,
        "net_return_pct": net_return_pct,
        "max_drawdown_pct": max_drawdown_pct,
        "position_count": replay_result.get("position_count"),
        "pending_buy_count": replay_result.get("pending_buy_count"),
        "reserved_cash": replay_result.get("reserved_cash"),
        "available_cash": replay_result.get("available_cash"),
        "realized_pnl": replay_result.get("realized_pnl"),
        "planning_capital_krw": replay_result.get("planning_capital_krw"),
        "allocation_basis": replay_result.get("allocation_basis"),
        "holdings_goal": _holdings_goal_evidence(replay_result),
        "costs": deepcopy(replay_result.get("costs")),
        "candidate_specific": evidence.get("candidate_specific") is True,
        "session_cap_overrides_applied": (
            replay_result.get("session_cap_overrides_applied") is True
        ),
        "session_cap_ratio_overrides_applied": (
            replay_result.get("session_cap_ratio_overrides_applied") is True
        ),
        "session_allocation_overrides_applied": (
            replay_result.get("session_allocation_overrides_applied") is True
        ),
        "session_max_position_overrides_applied": (
            replay_result.get("session_max_position_overrides_applied") is True
        ),
        "rolling_cap_block_counts": dict(
            Counter(
                str(event.get("reason"))
                for event in list(replay_result.get("events") or [])
                if isinstance(event, Mapping)
                and str(event.get("reason") or "").startswith("rolling_")
            )
        ),
        "session_committed_buy_caps": [
            {
                "date": str(row.get("date") or ""),
                **deepcopy(dict(row.get("committed_buy_caps") or {})),
            }
            for row in list(replay_result.get("sessions") or [])
            if isinstance(row, Mapping)
            and isinstance(row.get("committed_buy_caps"), Mapping)
        ],
        "session_allocation_cap_evidence": [
            {
                "date": str(row.get("date") or ""),
                **deepcopy(dict(row.get("allocation_cap_evidence") or {})),
            }
            for row in list(replay_result.get("sessions") or [])
            if isinstance(row, Mapping)
            and isinstance(row.get("allocation_cap_evidence"), Mapping)
        ],
        "research_hypothetical_trade_count": sum(
            1
            for event in list(replay_result.get("events") or [])
            if isinstance(event, Mapping)
            and event.get("event") == "buy_fill"
            and event.get("research_hypothetical") is True
        ),
        "research_hypothetical_exit_count": sum(
            1
            for event in list(replay_result.get("events") or [])
            if isinstance(event, Mapping)
            and event.get("event") == "sell"
            and str(event.get("code") or "")
            in {
                str(fill.get("code") or "")
                for fill in list(replay_result.get("events") or [])
                if isinstance(fill, Mapping)
                and fill.get("event") == "buy_fill"
                and fill.get("research_hypothetical") is True
            }
        ),
        "account_pnl_evaluable": complete,
    }


def _holdings_goal_evidence(replay_result: Mapping[str, Any]) -> dict[str, Any]:
    from domains.strategy_parameters.account_ledger_replay import summarize_holdings_goal

    return summarize_holdings_goal(
        replay_result,
        **load_premarket_parameter_config()["evaluation"]["holdings_goal"],
    )


def _optimizer_coverage_evidence(
    evidence: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if evidence is None:
        return {
            "status": "unavailable",
            "completeness": False,
            "blockers": ["optimizer_coverage_evidence_unavailable"],
            "bounded_candidate_count": None,
            "evaluated_candidate_count": None,
            "coverage_ratio": None,
            "observed_regret": None,
            "maximum_allowed_regret": None,
            "independent_holdout_observation_count": None,
        }
    if not isinstance(evidence, Mapping):
        return {
            "status": "incomplete",
            "completeness": False,
            "blockers": ["optimizer_coverage_evidence_must_be_mapping"],
        }

    blockers: list[str] = [
        str(item)
        for item in list(evidence.get("identity_validation_blockers") or [])
        if str(item)
    ]
    raw_bounded_count = _number(evidence.get("bounded_candidate_count"), math.nan)
    raw_evaluated_count = _number(evidence.get("evaluated_candidate_count"), math.nan)
    bounded_count = (
        int(raw_bounded_count)
        if math.isfinite(raw_bounded_count) and raw_bounded_count.is_integer()
        else 0
    )
    evaluated_count = (
        int(raw_evaluated_count)
        if math.isfinite(raw_evaluated_count) and raw_evaluated_count.is_integer()
        else 0
    )
    if evidence.get("search_space_bounded") is not True:
        blockers.append("optimizer_search_space_not_proven_bounded")
    if bounded_count <= 0:
        blockers.append("optimizer_bounded_candidate_count_missing")
    if evaluated_count <= 0 or evaluated_count != bounded_count:
        blockers.append("optimizer_bounded_search_coverage_incomplete")
    coverage_ratio = (
        evaluated_count / bounded_count
        if bounded_count > 0
        else None
    )

    best_objective = _number(evidence.get("best_observed_objective"), math.nan)
    selected_objective = _number(evidence.get("selected_objective"), math.nan)
    maximum_allowed_regret = _number(
        evidence.get("maximum_allowed_regret"), math.nan
    )
    observed_regret = None
    if not math.isfinite(best_objective) or not math.isfinite(selected_objective):
        blockers.append("optimizer_regret_objectives_missing")
    else:
        if selected_objective > best_objective + 1e-12:
            blockers.append("optimizer_selected_objective_exceeds_best_observed")
        observed_regret = max(0.0, best_objective - selected_objective)
    system_maximum_allowed_regret = (
        max(0.25, abs(best_objective) * 0.02)
        if math.isfinite(best_objective)
        else None
    )
    if not math.isfinite(maximum_allowed_regret) or maximum_allowed_regret < 0.0:
        blockers.append("optimizer_maximum_allowed_regret_missing")
    elif (
        system_maximum_allowed_regret is not None
        and maximum_allowed_regret > system_maximum_allowed_regret + 1e-12
    ):
        blockers.append("optimizer_claimed_regret_bound_too_wide")
    elif observed_regret is not None and observed_regret > maximum_allowed_regret + 1e-12:
        blockers.append("optimizer_observed_regret_exceeds_bound")

    raw_holdout_count = _number(
        evidence.get("independent_holdout_observation_count"), math.nan
    )
    holdout_count = (
        int(raw_holdout_count)
        if math.isfinite(raw_holdout_count) and raw_holdout_count.is_integer()
        else 0
    )
    selected_fingerprint = str(evidence.get("selected_profile_fingerprint") or "")
    holdout_fingerprint = str(evidence.get("holdout_profile_fingerprint") or "")
    if evidence.get("holdout_is_independent") is not True:
        blockers.append("optimizer_holdout_independence_not_proven")
    if evidence.get("selection_completed_before_holdout_evaluation") is not True:
        blockers.append("optimizer_selection_before_holdout_not_proven")
    if evidence.get("independent_holdout_passed") is not True:
        blockers.append("optimizer_independent_holdout_not_passed")
    if holdout_count <= 0:
        blockers.append("optimizer_independent_holdout_evidence_missing")
    if (
        not selected_fingerprint
        or not holdout_fingerprint
        or selected_fingerprint != holdout_fingerprint
    ):
        blockers.append("optimizer_holdout_profile_identity_mismatch")
    holdout_selected = _number(evidence.get("holdout_selected_objective"), math.nan)
    holdout_baseline = _number(evidence.get("holdout_baseline_objective"), math.nan)
    minimum_holdout_delta = _number(evidence.get("minimum_holdout_delta"), math.nan)
    holdout_delta = None
    if not math.isfinite(holdout_selected) or not math.isfinite(holdout_baseline):
        blockers.append("optimizer_holdout_objectives_missing")
    else:
        holdout_delta = holdout_selected - holdout_baseline
    if not math.isfinite(minimum_holdout_delta) or minimum_holdout_delta < 0.0:
        blockers.append("optimizer_minimum_holdout_delta_missing")
    elif holdout_delta is not None and holdout_delta < minimum_holdout_delta - 1e-12:
        blockers.append("optimizer_holdout_delta_below_requirement")

    blockers = sorted(set(blockers))
    complete = not blockers
    return {
        "status": "complete" if complete else "incomplete",
        "completeness": complete,
        "blockers": blockers,
        "bounded_candidate_count": bounded_count or None,
        "evaluated_candidate_count": evaluated_count or None,
        "coverage_ratio": round(coverage_ratio, 6) if coverage_ratio is not None else None,
        "observed_regret": round(observed_regret, 6) if observed_regret is not None else None,
        "maximum_allowed_regret": (
            round(maximum_allowed_regret, 6)
            if math.isfinite(maximum_allowed_regret)
            else None
        ),
        "system_maximum_allowed_regret": (
            round(system_maximum_allowed_regret, 6)
            if system_maximum_allowed_regret is not None
            else None
        ),
        "independent_holdout_observation_count": holdout_count or None,
        "holdout_objective_delta": (
            round(holdout_delta, 6) if holdout_delta is not None else None
        ),
        "minimum_holdout_delta": (
            round(minimum_holdout_delta, 6)
            if math.isfinite(minimum_holdout_delta)
            else None
        ),
        "selected_profile_fingerprint": selected_fingerprint or None,
        "holdout_profile_fingerprint": holdout_fingerprint or None,
        "evidence_source": evidence.get("evidence_source"),
        "selection_completed_before_holdout_evaluation": (
            evidence.get("selection_completed_before_holdout_evaluation") is True
        ),
        "development_sessions": list(evidence.get("development_sessions") or []),
        "holdout_sessions": list(evidence.get("holdout_sessions") or []),
        "identity_validation_blockers": list(
            evidence.get("identity_validation_blockers") or []
        ),
    }


def _near_maximum_profit_claim(
    results: Iterable[Mapping[str, Any]],
    *,
    optimizer_coverage_evidence: Mapping[str, Any] | None = None,
    expected_profile_fingerprint: str | None = None,
) -> dict[str, Any]:
    evidence_rows = [
        row.get("account_replay_evidence")
        if isinstance(row.get("account_replay_evidence"), Mapping)
        else _unavailable_account_replay_evidence()
        for row in results
    ]
    blockers = sorted(
        {
            str(blocker)
            for evidence in evidence_rows
            for blocker in list(evidence.get("blockers") or [])
            if str(blocker)
        }
    )
    optimizer_evidence = _optimizer_coverage_evidence(optimizer_coverage_evidence)
    if (
        expected_profile_fingerprint
        and optimizer_evidence.get("selected_profile_fingerprint")
        != expected_profile_fingerprint
    ):
        optimizer_evidence = {
            **optimizer_evidence,
            "status": "incomplete",
            "completeness": False,
            "blockers": sorted(
                {
                    *list(optimizer_evidence.get("blockers") or []),
                    "optimizer_selected_profile_identity_mismatch",
                }
            ),
        }
    blockers.extend(str(item) for item in optimizer_evidence.get("blockers") or [])

    def has_claim_metrics(evidence: Mapping[str, Any]) -> bool:
        return all(
            math.isfinite(_number(evidence.get(field), math.nan))
            for field in ("initial_equity", "ending_equity", "net_return_pct", "max_drawdown_pct")
        )

    if any(
        evidence.get("completeness") is True and not has_claim_metrics(evidence)
        for evidence in evidence_rows
    ):
        blockers.append("account_replay_claim_metrics_missing")
    eligible = bool(evidence_rows) and all(
        evidence.get("completeness") is True
        and evidence.get("account_pnl_evaluable") is True
        and has_claim_metrics(evidence)
        for evidence in evidence_rows
    ) and optimizer_evidence.get("completeness") is True
    if any(evidence.get("completeness") is not True for evidence in evidence_rows) and not blockers:
        blockers.append("account_replay_incomplete")
    if not evidence_rows:
        blockers.append("account_replay_evaluated_fold_evidence_unavailable")
    return {
        "status": "eligible" if eligible else "blocked",
        "eligible": eligible,
        "claim_scope": "bounded_evaluated_search_only",
        "required_evidence": [
            "complete_account_ledger_replay",
            "complete_bounded_optimizer_coverage_and_regret",
            "independent_holdout",
        ],
        "evaluated_result_count": len(evidence_rows),
        "complete_result_count": sum(
            1 for evidence in evidence_rows if evidence.get("completeness") is True
        ),
        "optimizer_coverage_evidence": optimizer_evidence,
        "blockers": sorted(set(blockers)),
    }


def _objective(
    *,
    cumulative_return_pct: float,
    max_drawdown_pct: float,
    no_trade_sessions: int,
    total_sessions: int,
    target_tracking_error: float,
    drawdown_penalty: float,
    inactivity_penalty: float,
    target_tracking_penalty: float,
) -> float:
    inactivity_ratio = (
        no_trade_sessions / total_sessions
        if total_sessions > 0
        else 1.0
    )
    return round(
        cumulative_return_pct
        - abs(max_drawdown_pct) * drawdown_penalty
        - inactivity_ratio * 100.0 * inactivity_penalty
        - target_tracking_error * 100.0 * target_tracking_penalty,
        6,
    )


def _profile_allocation_snapshot(
    row: Mapping[str, Any],
    profile: Mapping[str, Any],
    *,
    lane: str,
    market_strength_override: float | None = None,
    defer_exposure_to_account_ledger: bool = False,
) -> dict[str, Any] | None:
    raw = profile.get("allocation_parameters")
    if not isinstance(raw, Mapping):
        return None
    try:
        parameters = normalize_allocation_parameters(dict(raw))
    except (TypeError, ValueError, OverflowError):
        return None
    weights = parameters["market_strength_weights"]
    component_fields = {
        "market_risk_weight": "market_risk_off_score",
        "breadth_weakness_weight": "group_breadth_weakness_score",
        "context_weakness_weight": "context_weakening_score",
    }
    raw_components_ready = all(
        row.get(field) is not None for field in component_fields.values()
    )
    if market_strength_override is not None:
        strength = max(0.0, min(100.0, float(market_strength_override)))
        strength_source = (
            "sequential_stabilized_raw_components"
            if raw_components_ready
            else "sequential_stabilized_precomputed_fallback"
        )
    elif raw_components_ready:
        weighted_risk = sum(
            max(0.0, min(100.0, _number(row.get(field))))
            * float(weights[weight_key])
            for weight_key, field in component_fields.items()
        ) / 100.0
        strength = max(0.0, min(100.0, 100.0 - weighted_risk))
        strength_source = "raw_components_reweighted"
    elif row.get("market_strength") is not None:
        strength = max(0.0, min(100.0, _number(row.get("market_strength"))))
        strength_source = "precomputed_market_strength_fallback"
    else:
        return None
    curve = parameters["curve"]
    lower = curve[0]
    upper = curve[-1]
    for index in range(1, len(curve)):
        if strength <= float(curve[index]["strength"]):
            lower = curve[index - 1]
            upper = curve[index]
            break
    span = float(upper["strength"]) - float(lower["strength"])
    progress = 0.0 if span <= 0.0 else (
        strength - float(lower["strength"])
    ) / span

    def interpolated(field: str) -> float:
        return float(lower[field]) + (
            float(upper[field]) - float(lower[field])
        ) * progress

    target = interpolated("target_exposure_ratio")
    ceiling = interpolated("ceiling_ratio")
    short_share = interpolated("shortterm_share_ratio")
    lane_share = short_share if lane == "shortterm" else 1.0 - short_share
    daily_hard = interpolated("daily_hard_buy_ratio")
    rolling_5 = interpolated("rolling_5_buy_ratio")
    rolling_20 = interpolated("rolling_20_buy_ratio")
    ramp_cap = target / float(parameters["ramp_sessions"])
    observed_committed = max(
        0.0,
        _number(
            row.get(
                "committed_exposure_ratio",
                row.get("actual_exposure_ratio"),
            ),
            0.0,
        ),
    )
    committed = 0.0 if defer_exposure_to_account_ledger else observed_committed
    shared_cap = max(
        0.0,
        min(
            daily_hard,
            target - committed,
            ceiling - committed,
        ),
    )
    return {
        "market_strength": round(strength, 6),
        "market_strength_source": strength_source,
        "candidate_weights_evaluated": raw_components_ready,
        "target_exposure_ratio": round(target, 6),
        "ceiling_ratio": round(ceiling, 6),
        "observed_committed_exposure_ratio": round(observed_committed, 6),
        "exposure_source": (
            "candidate_account_ledger_deferred"
            if defer_exposure_to_account_ledger
            else "observation_snapshot"
        ),
        "daily_hard_buy_ratio": round(daily_hard, 6),
        "rolling_5_buy_ratio": round(rolling_5, 6),
        "rolling_20_buy_ratio": round(rolling_20, 6),
        "lane_share_ratio": round(lane_share, 6),
        "lane_daily_buy_cap_ratio": round(shared_cap * lane_share, 6),
        "shared_daily_buy_cap_ratio": round(shared_cap, 6),
        "shared_daily_soft_buy_ratio": round(min(ramp_cap, shared_cap), 6),
        "shared_rolling_5_buy_cap_ratio": round(
            rolling_5,
            6,
        ),
        "shared_rolling_20_buy_cap_ratio": round(
            rolling_20,
            6,
        ),
        "ramp_sessions": float(parameters["ramp_sessions"]),
    }


def _market_strength_weight_evidence(
    snapshots: list[dict[str, Any]],
) -> dict[str, Any]:
    raw_count = sum(
        1
        for snapshot in snapshots
        if snapshot.get("candidate_weights_evaluated") is True
    )
    fallback_count = sum(
        1
        for snapshot in snapshots
        if snapshot.get("market_strength_source")
        == "precomputed_market_strength_fallback"
    )
    complete = bool(snapshots and raw_count == len(snapshots))
    if complete:
        status = "candidate_weights_evaluated"
    elif raw_count:
        status = "partial_candidate_weight_evidence"
    elif fallback_count:
        status = "untested_precomputed_market_strength_only"
    else:
        status = "untested_market_components_missing"
    return {
        "status": status,
        "complete": complete,
        "evaluated_session_count": raw_count,
        "fallback_session_count": fallback_count,
        "required_raw_fields": [
            "market_risk_off_score",
            "group_breadth_weakness_score",
            "context_weakening_score",
        ],
    }


def _short_component_scores(
    row: dict[str, Any],
    profile: dict[str, Any],
) -> tuple[float, float, float]:
    rs_score = _number(row.get("rs_score"))
    model = profile.get("rs_scoring_version")
    if model and row.get("rs_scoring_version") != model:
        raise ValueError("training row and profile scoring models do not match")
    if model and (row.get("rs_gap") is not None or row.get("similarity") is not None):
        raise ValueError("daily lead-lag row contains legacy RS components")
    if row.get("rs_gap") is not None and row.get("similarity") is not None:
        from domains.rs.rs_logic_domain import compute_rs_follow_score

        rs_parameters = (
            profile.get("rs_parameters")
            if isinstance(profile.get("rs_parameters"), dict)
            else {}
        )
        rs_score = compute_rs_follow_score(
            rs_gap=_number(row.get("rs_gap")),
            similarity=_number(row.get("similarity")),
            trend_score=_number(row.get("trend_score")),
            is_leader=bool(row.get("is_leader")),
            gap_weight=_number(rs_parameters.get("gap_weight"), 70.0),
            similarity_weight=_number(
                rs_parameters.get("similarity_weight"),
                30.0,
            ),
            score_max=_number(rs_parameters.get("score_max"), 100.0),
        )

    pattern_score = _number(row.get("pattern_score"))
    pattern_inputs = (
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
    )
    if all(row.get(key) is not None for key in pattern_inputs):
        from domains.scan.analysis_logic_domain import score_pattern

        pattern_score = score_pattern(
            pattern_name=str(row["pattern_name"]),
            ma_status=str(row["ma_status"]),
            slope20=_number(row["slope20"]),
            slope60=_number(row["slope60"]),
            gap_ma20_pct=_number(row["gap_ma20_pct"]),
            gap_ma60_pct=_number(row["gap_ma60_pct"]),
            atr=_number(row["atr"]),
            pullback_from_20d_high_pct=_number(
                row["pullback_from_20d_high_pct"]
            ),
            rebound_from_20d_low_pct=_number(
                row["rebound_from_20d_low_pct"]
            ),
            vol_ratio_5_20=_number(row["vol_ratio_5_20"]),
            parameters=profile.get("pattern_parameters"),
        )

    quality_score = _number(row.get("quality_score"))
    quality_inputs = ("atr", "gap20", "gap60", "vol_ratio")
    if all(row.get(key) is not None for key in quality_inputs):
        from domains.recommendation.scoring_logic_domain import (
            compute_quality_score,
        )

        quality_score = compute_quality_score(
            atr=_number(row["atr"]),
            gap20=_number(row["gap20"]),
            gap60=_number(row["gap60"]),
            vol_ratio=_number(row["vol_ratio"]),
            parameters=profile.get("quality_parameters"),
        )
    return float(rs_score), float(pattern_score), float(quality_score)


def _anomaly_score(
    row: dict[str, Any],
    profile: dict[str, Any],
) -> float:
    if row.get("short_trade_ratio") is None:
        return max(
            0.0,
            min(100.0, _number(row.get("anomaly_risk_score"))),
        )
    from domains.anomaly.scoring_policy import compute_anomaly_risk_score

    source_policy_version = str(
        row.get("anomaly_scoring_version")
        or row.get("risk_policy_version")
        or ""
    ).strip()

    result = compute_anomaly_risk_score(
        short_trade_ratio=row.get("short_trade_ratio"),
        short_trade_ratio_5d=row.get("short_trade_ratio_5d"),
        short_trade_ratio_20d=row.get("short_trade_ratio_20d"),
        short_trade_value_ratio=row.get("short_trade_value_ratio"),
        short_trade_value_40d_multiple=row.get("short_trade_value_40d_multiple"),
        loan_change_5d_pct=row.get("loan_change_5d_pct"),
        risk_policy_version=source_policy_version,
        parameters=profile.get("anomaly_parameters"),
    )
    return max(
        0.0,
        min(100.0, _number(result.get("anomaly_risk_score"))),
    )


def _shortterm_outcome_evidence(
    observations: list[dict[str, Any]],
) -> dict[str, Any]:
    bounded = [
        row
        for row in observations
        if row.get("outcome_contract") == "bounded_stop_target_then_close"
    ]
    limitations = sorted(
        {
            str(item)
            for row in bounded
            for item in list(row.get("evidence_limitations") or [])
            if str(item)
        }
    )
    exit_reasons = Counter(
        str(row.get("exit_reason") or "unknown")
        for row in bounded
    )
    holding_limits = sorted(
        {
            max(1, int(_number(row.get("maximum_holding_sessions"), 1)))
            for row in bounded
        }
    )
    return {
        "status": (
            "bounded_replay_with_limitations"
            if bounded and limitations
            else "bounded_replay"
            if bounded
            else "externally_supplied_outcomes_unverified"
        ),
        "bounded_outcome_observation_count": len(bounded),
        "exit_reason_counts": dict(sorted(exit_reasons.items())),
        "maximum_holding_sessions": holding_limits,
        "same_bar_collision_policy": (
            "stop_first" if bounded else None
        ),
        "portfolio_lifecycle_replayed": bool(bounded) and all(
            row.get("portfolio_lifecycle_replayed") is True
            for row in bounded
        ),
        "cash_and_pending_orders_replayed": bool(bounded) and all(
            row.get("cash_and_pending_orders_replayed") is True
            for row in bounded
        ),
        "limitations": limitations,
    }


_SHORTTERM_WINDOW_BY_SESSION_COUNT = {
    21: "1m",
    63: "3m",
    126: "6m",
    252: "1y",
}


def _public_shortterm_query_from_profile(
    profile: Mapping[str, Any],
) -> dict[str, Any]:
    outer = (
        profile.get("outer_weights")
        if isinstance(profile.get("outer_weights"), Mapping)
        else {}
    )
    quality = (
        profile.get("quality_parameters")
        if isinstance(profile.get("quality_parameters"), Mapping)
        else {}
    )
    rs = (
        profile.get("rs_parameters")
        if isinstance(profile.get("rs_parameters"), Mapping)
        else {}
    )
    anomaly = (
        profile.get("anomaly_parameters")
        if isinstance(profile.get("anomaly_parameters"), Mapping)
        else {}
    )
    anomaly_query: dict[str, Any] = dict(anomaly)
    anomaly_windows = (
        anomaly.get("short_window_weights")
        if isinstance(anomaly.get("short_window_weights"), Mapping)
        else None
    )
    if anomaly_windows is not None:
        anomaly_query["short_window_weights"] = {
            "short_today": _number(
                anomaly_windows.get(
                    "short_today",
                    anomaly_windows.get("today"),
                ),
                50.0,
            ),
            "short_5d": _number(
                anomaly_windows.get(
                    "short_5d",
                    anomaly_windows.get("five_day"),
                ),
                30.0,
            ),
            "short_20d": _number(
                anomaly_windows.get(
                    "short_20d",
                    anomaly_windows.get("twenty_day"),
                ),
                20.0,
            ),
        }
    return {
        "top_n": max(1, int(_number(profile.get("top_k"), 5))),
        "min_total_score": _number(
            profile.get("minimum_total_score"),
            55.0,
        ),
        "score_preset": "custom",
        "score_weights": {
            "rs": _number(outer.get("rs"), 50.0),
            "chart": _number(outer.get("pattern"), 35.0),
            "quality": _number(outer.get("quality"), 15.0),
        },
        "quality_weights": {
            "atr": _number(quality.get("atr_weight"), 25.0),
            "gap20": _number(quality.get("gap20_weight"), 25.0),
            "gap60": _number(quality.get("gap60_weight"), 25.0),
            "vol_ratio": _number(quality.get("volume_weight"), 25.0),
        },
        "rs_score_parameters": {
            "gap_weight": _number(rs.get("gap_weight"), 70.0),
            "similarity_weight": _number(
                rs.get("similarity_weight"),
                30.0,
            ),
            "score_max": _number(rs.get("score_max"), 100.0),
        },
        "anomaly_risk_weights": {
            "max_penalty": _number(profile.get("max_penalty"), 10.0),
        },
        "anomaly_score_parameters": anomaly_query,
    }


def _net_public_shortterm_portfolio(
    *,
    base_payload: Mapping[str, Any] | None,
    prepared_row_maps: Mapping[str, Mapping[str, Any]] | None = None,
    dates: list[str],
    trades: list[dict[str, Any]],
    round_trip_cost_bps: float,
) -> dict[str, Any]:
    rows_by_code: dict[str, dict[str, Any]] = {
        str(code): dict(rows)
        for code, rows in (prepared_row_maps or {}).items()
    }
    if not rows_by_code and base_payload is not None:
        for replay in base_payload.get("replays") or []:
            if not isinstance(replay, Mapping):
                continue
            code = str(replay.get("code") or "").strip()
            rows = replay.get("rows")
            if not code or not isinstance(rows, list):
                continue
            rows_by_code[code] = {
                str(row.get("date") or ""): row
                for row in rows
                if isinstance(row, Mapping) and str(row.get("date") or "")
            }

    def row_value(row: Any, key: str) -> Any:
        return row.get(key) if isinstance(row, Mapping) else getattr(row, key, None)

    total_cost_rate = max(0.0, float(round_trip_cost_bps)) / 10_000.0
    leg_cost_rate = total_cost_rate / 2.0
    previous_closes: dict[str, float] = {}
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0
    curve: list[dict[str, Any]] = []
    for date in dates:
        position_returns: list[float] = []
        for trade in trades:
            entry_date = str(trade.get("entry_date") or "")
            exit_date = str(trade.get("exit_date") or "")
            if not entry_date or not exit_date or not (
                entry_date <= date <= exit_date
            ):
                continue
            code = str(trade.get("code") or "")
            row = rows_by_code.get(code, {}).get(date)
            if row is None:
                continue
            start = (
                _number(trade.get("entry_price"))
                if date == entry_date
                else previous_closes.get(code)
            )
            if start is None or start <= 0.0:
                continue
            end = (
                _number(trade.get("exit_price"))
                if date == exit_date
                else _number(row_value(row, "close"))
            )
            if end <= 0.0:
                continue
            factor = end / start
            if date == entry_date:
                factor *= 1.0 - leg_cost_rate
            if date == exit_date:
                factor *= 1.0 - leg_cost_rate
            position_returns.append(factor - 1.0)
        daily_return = (
            sum(position_returns) / len(position_returns)
            if position_returns
            else 0.0
        )
        equity *= 1.0 + daily_return
        peak = max(peak, equity)
        if peak > 0.0:
            max_drawdown = min(
                max_drawdown,
                (equity / peak - 1.0) * 100.0,
            )
        curve.append(
            {
                "date": date,
                "daily_return_pct": round(daily_return * 100.0, 6),
                "cumulative_return_pct": round((equity - 1.0) * 100.0, 6),
                "open_position_count": len(position_returns),
            }
        )
        for code, row_map in rows_by_code.items():
            row = row_map.get(date)
            if row is not None:
                close = _number(row_value(row, "close"), math.nan)
                if math.isfinite(close) and close > 0.0:
                    previous_closes[code] = close

    round_trip_cost_factor = (1.0 - leg_cost_rate) ** 2
    net_trade_returns = [
        (
            (1.0 + _number(trade.get("return_pct")) / 100.0)
            * round_trip_cost_factor
            - 1.0
        )
        * 100.0
        for trade in trades
    ]
    return {
        "cumulative_return_pct": round((equity - 1.0) * 100.0, 6),
        "max_drawdown_pct": round(max_drawdown, 6),
        "win_rate_pct": (
            round(
                sum(value > 0.0 for value in net_trade_returns)
                / len(net_trade_returns)
                * 100.0,
                4,
            )
            if net_trade_returns
            else 0.0
        ),
        "average_trade_return_pct": (
            round(mean(net_trade_returns), 6) if net_trade_returns else 0.0
        ),
        "trade_count": len(trades),
        "equity_curve": curve,
    }


def evaluate_shortterm_public_base_profile(
    base_payload: dict[str, Any] | None,
    profile: dict[str, Any],
    *,
    window_sessions: int = 63,
    prepared_base: dict[str, Any] | None = None,
    session_dates: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Evaluate a profile with the same lifecycle used by the public browser.

    The browser-facing summary remains gross and cost-free.  Research ranking
    uses a separate equal-weight portfolio curve with explicit round-trip
    costs, so costs never alter the public comparison contract.
    """
    requested_dates = (
        [str(value).strip() for value in session_dates]
        if session_dates is not None
        else []
    )
    if requested_dates:
        if (
            any(not value for value in requested_dates)
            or requested_dates != sorted(set(requested_dates))
        ):
            raise ValueError(
                "explicit shortterm session_dates must be ordered and unique"
            )
        if prepared_base is not None:
            window = str(prepared_base.get("window") or "")
            if window not in _SHORTTERM_WINDOW_BY_SESSION_COUNT.values():
                raise ValueError("prepared shortterm window is invalid")
        else:
            window = "1y"
    else:
        try:
            window = _SHORTTERM_WINDOW_BY_SESSION_COUNT[int(window_sessions)]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                "canonical shortterm windows must be 21, 63, 126, or 252 sessions."
            ) from exc
    from domains.recommendation.simulation_service import (
        summarize_prepared_shortterm_simulation_base,
        summarize_shortterm_simulation_base,
    )

    query = _public_shortterm_query_from_profile(profile)
    if prepared_base is not None:
        summary = summarize_prepared_shortterm_simulation_base(
            prepared_base,
            window=window,
            industry="all",
            start_date=(requested_dates[0] if requested_dates else None),
            end_date=(requested_dates[-1] if requested_dates else None),
            **query,
        )
    elif base_payload is not None:
        summary = summarize_shortterm_simulation_base(
            base_payload,
            window=window,
            industry="all",
            start_date=(requested_dates[0] if requested_dates else None),
            end_date=(requested_dates[-1] if requested_dates else None),
            **query,
        )
    else:
        raise ValueError("canonical shortterm evaluation requires a base")
    gross = dict(summary["models"]["recommendation_lifecycle"])
    start_date = str(summary["filters"]["start_date"] or "")
    end_date = str(summary["filters"]["end_date"] or "")
    dates = [
        str(value)
        for value in summary["filters"]["date_options"]
        if start_date <= str(value) <= end_date
    ]
    if requested_dates and dates != requested_dates:
        raise ValueError(
            "explicit shortterm session_dates do not match the prepared calendar"
        )
    cost_bps = max(0.0, _number(profile.get("round_trip_cost_bps"), 40.0))
    net = _net_public_shortterm_portfolio(
        base_payload=base_payload,
        prepared_row_maps=(
            prepared_base.get("row_maps")
            if isinstance(prepared_base, dict)
            and isinstance(prepared_base.get("row_maps"), Mapping)
            else None
        ),
        dates=dates,
        trades=[dict(row) for row in gross.get("trade_rows") or []],
        round_trip_cost_bps=cost_bps,
    )
    traded_sessions = {
        str(row.get("signal_date") or "")
        for row in gross.get("trade_rows") or []
        if str(row.get("signal_date") or "")
    }
    no_trade_sessions = max(0, len(dates) - len(traded_sessions))
    objective = _objective(
        cumulative_return_pct=net["cumulative_return_pct"],
        max_drawdown_pct=net["max_drawdown_pct"],
        no_trade_sessions=no_trade_sessions,
        total_sessions=len(dates),
        target_tracking_error=0.0,
        drawdown_penalty=_number(
            profile.get("maximum_drawdown_penalty"),
            1.0,
        ),
        inactivity_penalty=_number(profile.get("inactivity_penalty"), 0.5),
        target_tracking_penalty=0.0,
    )
    trades = [dict(row) for row in gross.get("trade_rows") or []]
    return {
        "profile_id": str(profile.get("profile_id") or "unnamed"),
        "objective": objective,
        "cumulative_return_pct": net["cumulative_return_pct"],
        "max_drawdown_pct": net["max_drawdown_pct"],
        "trade_count": net["trade_count"],
        "total_sessions": len(dates),
        "traded_sessions": len(traded_sessions),
        "no_trade_sessions": no_trade_sessions,
        "win_rate_pct": net["win_rate_pct"],
        "average_trade_return_pct": net["average_trade_return_pct"],
        "selected_codes": [str(row.get("code") or "") for row in trades],
        "selected_total_scores": [
            _number(row.get("entry_score")) for row in trades
        ],
        "cost_bps": round(cost_bps, 4),
        "portfolio_contract": (
            "public_recommendation_lifecycle_equal_weight_v1"
        ),
        "gross_portfolio": gross,
        "net_portfolio": net,
        "browser_query": query,
        "evidence_limitations": [
            "current_membership_replayed_historically",
            "point_in_time_anomaly_required_for_promotion",
            "cash_and_pending_orders_not_replayed",
        ],
    }


def evaluate_shortterm_profile(
    observations: list[dict[str, Any]],
    profile: dict[str, Any],
    *,
    account_replay_evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    weights = _normalized_weights(
        profile.get("outer_weights"),
        ("rs", "pattern", "quality"),
    )
    max_penalty = max(0.0, min(10.0, _number(profile.get("max_penalty"), 10.0)))
    minimum_score = _number(profile.get("minimum_total_score"), 55.0)
    minimum_rr = _number(profile.get("minimum_risk_reward"), 1.5)
    top_k = max(1, int(_number(profile.get("top_k"), 3)))
    wait_tolerance = max(
        0.0,
        _number(profile.get("wait_now_tolerance_pct"), 0.5),
    )
    maximum_positions = max(
        1,
        int(_number(profile.get("maximum_positions"), 12)),
    )
    maximum_new_buys_per_day = max(
        0,
        int(_number(profile.get("maximum_new_buys_per_day"), 8)),
    )
    maximum_new_buys_per_cycle = max(
        0,
        int(_number(profile.get("maximum_new_buys_per_cycle"), 4)),
    )
    enforce_execution = bool(profile.get("enforce_execution", True))
    cost_pct = max(0.0, _number(profile.get("round_trip_cost_bps"), 40.0)) / 100.0

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in observations:
        session = str(row.get("session") or row.get("date") or "")
        if session:
            grouped[session].append(row)

    selected: list[dict[str, Any]] = []
    exposure_errors: list[float] = []
    allocation_snapshots: list[dict[str, Any]] = []
    account_cap_snapshots: dict[str, dict[str, Any]] = {}
    eligible_codes_by_session: dict[str, set[str]] = {}
    for session in sorted(grouped):
        candidates: list[tuple[float, dict[str, Any]]] = []
        for row in grouped[session]:
            if row.get("tradable") is False or row.get("data_ready") is False:
                continue
            if enforce_execution:
                status = str(row.get("execution_status") or "NOW").strip().upper()
                if status == "WAIT" and abs(
                    _number(row.get("wait_distance_pct"), math.inf)
                ) <= wait_tolerance:
                    status = "NOW"
                if status != "NOW":
                    continue
                if _number(row.get("risk_reward"), 0.0) < minimum_rr:
                    continue
            anomaly_score = _anomaly_score(row, profile)
            rs_score, pattern_score, quality_score = _short_component_scores(
                row,
                profile,
            )
            total_score = (
                rs_score * weights["rs"]
                + pattern_score * weights["pattern"]
                + quality_score * weights["quality"]
                - anomaly_score / 100.0 * max_penalty
            )
            if total_score < minimum_score:
                continue
            candidates.append((round(total_score, 6), row))
        candidates.sort(
            key=lambda item: (
                item[0],
                str(item[1].get("code") or ""),
            ),
            reverse=True,
        )
        capacity = max(
            0,
            maximum_positions
            - max(
                0,
                int(
                    _number(
                        grouped[session][0].get("open_positions_before"),
                        0,
                    )
                ),
            ),
        )
        representative = grouped[session][0]
        daily_limit = min(
            top_k,
            max(
                0,
                int(
                    _number(
                        representative.get("_research_daily_buy_limit"),
                        maximum_new_buys_per_day,
                    )
                ),
            ),
            capacity,
        )
        allocation_snapshot = _profile_allocation_snapshot(
            representative,
            profile,
            lane="shortterm",
        )
        if allocation_snapshot is not None:
            allocation_snapshots.append(allocation_snapshot)
        account_cap_snapshot = _profile_allocation_snapshot(
            representative,
            profile,
            lane="shortterm",
            defer_exposure_to_account_ledger=True,
        )
        if account_cap_snapshot is not None:
            account_cap_snapshots[session] = account_cap_snapshot
        cycle_counts: Counter[str] = Counter()
        accepted = 0
        accepted_notional_ratio = 0.0
        for total_score, row in candidates:
            if accepted >= daily_limit:
                break
            cycle = str(row.get("cycle") or "session")
            if cycle_counts[cycle] >= maximum_new_buys_per_cycle:
                continue
            candidate_notional_ratio = max(
                0.0,
                _number(
                    row.get(
                        "candidate_notional_ratio",
                        (
                            _number(row.get("suggested_position_pct")) / 100.0
                            if row.get("suggested_position_pct") is not None
                            else 0.0
                        ),
                    )
                ),
            )
            if (
                allocation_snapshot is not None
                and candidate_notional_ratio > 0.0
                and accepted_notional_ratio + candidate_notional_ratio
                > allocation_snapshot["lane_daily_buy_cap_ratio"] + 1e-12
            ):
                continue
            cycle_counts[cycle] += 1
            accepted += 1
            accepted_notional_ratio += candidate_notional_ratio
            selected.append(
                {
                    **row,
                    "computed_total_score": total_score,
                    "net_return_pct": _number(row.get("future_return_pct")) - cost_pct,
                }
            )
        eligible_codes_by_session[session] = {
            str(row.get("code") or "")
            for row in selected
            if str(row.get("session") or row.get("date") or "") == session
        }
        target_exposure_ratio = (
            allocation_snapshot["target_exposure_ratio"]
            if allocation_snapshot is not None
            else representative.get("target_exposure_ratio")
        )
        if (
            representative.get("actual_exposure_ratio") is not None
            and target_exposure_ratio is not None
        ):
            exposure_errors.append(
                abs(
                    _number(representative.get("actual_exposure_ratio"))
                    - _number(target_exposure_ratio)
                )
            )

    returns = [float(row["net_return_pct"]) for row in selected]
    total_sessions = len(grouped)
    traded_sessions = len(
        {
            str(row.get("session") or row.get("date") or "")
            for row in selected
        }
    )
    no_trade_sessions = max(0, total_sessions - traded_sessions)
    cumulative = _cumulative_return_pct(returns)
    drawdown = _max_drawdown_pct(returns)
    tracking_error = round(mean(exposure_errors), 6) if exposure_errors else 0.0
    objective = _objective(
        cumulative_return_pct=cumulative,
        max_drawdown_pct=drawdown,
        no_trade_sessions=no_trade_sessions,
        total_sessions=total_sessions,
        target_tracking_error=tracking_error,
        drawdown_penalty=_number(profile.get("maximum_drawdown_penalty"), 1.0),
        inactivity_penalty=_number(profile.get("inactivity_penalty"), 0.5),
        target_tracking_penalty=_number(
            profile.get("target_tracking_penalty"),
            0.25,
        ),
    )
    trade_level_objective = objective
    account_diagnostic = (
        _candidate_specific_shared_account_replay(
            evidence=account_replay_evidence,
            session_dates=sorted(grouped),
            cap_snapshots=account_cap_snapshots,
            eligible_codes=eligible_codes_by_session,
            shortterm_profile=profile,
            longterm_profile={},
        )
        if isinstance(account_replay_evidence, Mapping)
        and isinstance(account_replay_evidence.get("windows"), list)
        else _account_replay_evidence(account_replay_evidence)
    )
    account_objective_enabled = bool(profile.get("use_account_replay_objective", False))
    account_objective_value = None
    account_objective_status = "diagnostic_only"
    if account_objective_enabled:
        if account_diagnostic.get("completeness") is True:
            account_objective_value = round(
                _number(account_diagnostic.get("net_return_pct"))
                - abs(_number(account_diagnostic.get("max_drawdown_pct")))
                * _number(profile.get("maximum_drawdown_penalty"), 1.0),
                6,
            )
            objective = account_objective_value
            account_objective_status = "applied"
        else:
            objective = -1e12
            account_objective_status = "blocked_incomplete_evidence"
    return {
        "profile_id": str(profile.get("profile_id") or "unnamed"),
        "objective": objective,
        "cumulative_return_pct": cumulative,
        "max_drawdown_pct": drawdown,
        "trade_count": len(selected),
        "total_sessions": total_sessions,
        "traded_sessions": traded_sessions,
        "no_trade_sessions": no_trade_sessions,
        "win_rate_pct": (
            round(sum(1 for value in returns if value > 0.0) / len(returns) * 100.0, 4)
            if returns
            else 0.0
        ),
        "average_trade_return_pct": round(mean(returns), 6) if returns else 0.0,
        "target_tracking_error": tracking_error,
        "selected_codes": [str(row.get("code") or "") for row in selected],
        "selected_total_scores": [
            float(row["computed_total_score"])
            for row in selected
        ],
        "cost_bps": round(cost_pct * 100.0, 4),
        "trade_level_objective": trade_level_objective,
        "account_objective": {
            "enabled": account_objective_enabled,
            "status": account_objective_status,
            "value": account_objective_value,
        },
        "account_replay_evidence": account_diagnostic,
        "allocation_parameter_evidence": {
            "status": (
                "evaluated_from_market_context"
                if allocation_snapshots
                else "untested_market_context_missing"
            ),
            "evaluated_session_count": len(allocation_snapshots),
            "market_strength_weights": _market_strength_weight_evidence(
                allocation_snapshots
            ),
            "average_target_exposure_ratio": (
                round(
                    mean(
                        row["target_exposure_ratio"]
                        for row in allocation_snapshots
                    ),
                    6,
                )
                if allocation_snapshots
                else None
            ),
            "average_lane_daily_buy_cap_ratio": (
                round(
                    mean(
                        row["lane_daily_buy_cap_ratio"]
                        for row in allocation_snapshots
                    ),
                    6,
                )
                if allocation_snapshots
                else None
            ),
        },
        "outcome_evidence": _shortterm_outcome_evidence(observations),
        "limits": {
            "top_k": top_k,
            "maximum_positions": maximum_positions,
            "maximum_new_buys_per_day": maximum_new_buys_per_day,
            "maximum_new_buys_per_cycle": maximum_new_buys_per_cycle,
            "wait_now_tolerance_pct": wait_tolerance,
        },
    }


def evaluate_shortterm_buy_activity_profile(
    observations: list[dict[str, Any]],
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Replay a small BUY-activity grid using existing daily breadth inputs."""

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in observations:
        session = str(row.get("session") or row.get("date") or "")
        if session:
            grouped[session].append(row)
    overlay = profile.get("daily_overlay_parameters") or {}
    counts = (
        overlay.get("shortterm", {}).get("new_buy_count", {})
        if isinstance(overlay, dict)
        else {}
    )
    neutral = _number(counts.get("zero_count_market_strength"), 50.0)
    strong = _number(counts.get("anchor_market_strength"), 80.0)
    maximum_multiplier = _number(counts.get("maximum_multiplier"), 2.0)
    daily_buy_limits = load_premarket_parameter_config()["daily_overlay"]["daily_buy_limits"]
    annotated: list[dict[str, Any]] = []
    session_strengths: list[dict[str, Any]] = []
    for session in sorted(grouped):
        rows = grouped[session]
        valid_gap20 = [
            _number(row.get("gap20"))
            for row in rows
            if row.get("gap20") is not None
        ]
        strength = (
            sum(1 for value in valid_gap20 if value > 0.0)
            / len(valid_gap20)
            * 100.0
            if valid_gap20
            else 0.0
        )
        daily_limit, cycle_limit = shortterm_buy_count_limits(
            market_strength=strength,
            neutral_market_strength=neutral,
            strong_market_strength=strong,
            maximum_multiplier=maximum_multiplier,
            maximum_positions=int(_number(profile.get("maximum_positions"), 4)),
            base_daily_limit=int(
                _number(profile.get("maximum_new_buys_per_day"), 1)
            ),
            base_cycle_limit=int(
                _number(profile.get("maximum_new_buys_per_cycle"), 1)
            ),
            daily_buy_limits=daily_buy_limits,
        )
        session_strengths.append(
            {
                "session": session,
                "strength": round(strength, 6),
                "daily_limit": daily_limit,
                "cycle_limit": cycle_limit,
                "input_count": len(valid_gap20),
            }
        )
        for row in rows:
            annotated.append(
                {
                    **row,
                    "_research_daily_buy_limit": daily_limit,
                    "cycle": str(row.get("cycle") or f"daily-slot:{row.get('code') or ''}"),
                }
            )
    result = evaluate_shortterm_profile(annotated, profile)
    result["buy_activity_replay"] = {
        "contract": "session_gap20_positive_breadth_proxy_v1",
        "session_count": len(session_strengths),
        "sessions": session_strengths,
        "intraday_cycle_timing_replayed": False,
        "runtime_cycle_limit_unchanged": int(
            _number(profile.get("maximum_new_buys_per_cycle"), 1)
        ),
    }
    return result


def _longterm_component_scores(
    row: dict[str, Any],
    profile: dict[str, Any],
) -> tuple[float, float, float]:
    industry_score = _number(row.get("industry_turnaround_score"))
    recovery_score = _number(row.get("stock_recovery_score"))
    liquidity_score = _number(
        row.get(
            "liquidity_stability_score",
            row.get("liquidity_risk_score"),
        )
    )
    raw_parameters = (
        profile.get("longterm_scoring_parameters")
        if isinstance(profile.get("longterm_scoring_parameters"), dict)
        else {}
    )
    industry_raw = raw_parameters.get("industry")
    recovery_raw = raw_parameters.get("stock_recovery")
    liquidity_raw = raw_parameters.get("liquidity_stability")
    if (
        row.get("industry_return_3m") is not None
        or row.get("industry_return_6m") is not None
        or row.get("industry_return_12m") is not None
    ):
        from domains.longterm.scoring_policy import (
            IndustryTurnaroundScoreProfile,
            compute_industry_turnaround_score,
        )

        industry_score = compute_industry_turnaround_score(
            return_3m=row.get("industry_return_3m"),
            return_6m=row.get("industry_return_6m"),
            return_12m=row.get("industry_return_12m"),
            breadth_positive=_number(row.get("industry_breadth_positive"), 50),
            long_ma_above=_number(row.get("industry_long_ma_above"), 50),
            rs_score=_number(row.get("industry_rs_score"), 50),
            profile=IndustryTurnaroundScoreProfile(
                **(industry_raw if isinstance(industry_raw, dict) else {})
            ),
        )
    if (
        row.get("stock_return_3m") is not None
        or row.get("stock_return_6m") is not None
        or row.get("stock_return_12m") is not None
    ):
        from domains.longterm.scoring_policy import (
            StockRecoveryScoreProfile,
            compute_stock_recovery_score,
        )

        recovery_score = compute_stock_recovery_score(
            return_3m=row.get("stock_return_3m"),
            return_6m=row.get("stock_return_6m"),
            return_12m=row.get("stock_return_12m"),
            above_ma120=bool(row.get("above_ma120")),
            cycle_phase=(
                str(row.get("cycle_phase"))
                if row.get("cycle_phase") is not None
                else None
            ),
            rs_score=_number(row.get("stock_rs_score"), 50),
            gap20=_number(row.get("gap20")),
            gap60=_number(row.get("gap60")),
            profile=StockRecoveryScoreProfile(
                **(recovery_raw if isinstance(recovery_raw, dict) else {})
            ),
        )
    if row.get("vol_ratio") is not None or row.get("atr") is not None:
        from domains.longterm.scoring_policy import (
            LiquidityRiskScoreProfile,
            compute_liquidity_risk_score,
        )

        liquidity_score = compute_liquidity_risk_score(
            vol_ratio=(
                _number(row.get("vol_ratio"))
                if row.get("vol_ratio") is not None
                else None
            ),
            atr=(
                _number(row.get("atr"))
                if row.get("atr") is not None
                else None
            ),
            has_average_trading_value=bool(
                row.get("has_average_trading_value")
            ),
            profile=LiquidityRiskScoreProfile(
                **(liquidity_raw if isinstance(liquidity_raw, dict) else {})
            ),
        )
    return (
        float(industry_score),
        float(recovery_score),
        float(liquidity_score),
    )


def evaluate_longterm_profile(
    observations: list[dict[str, Any]],
    profile: dict[str, Any],
    *,
    account_replay_evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    weights = _normalized_weights(
        profile.get("outer_weights"),
        ("industry_turnaround", "stock_recovery", "liquidity_stability"),
    )
    minimum_score = _number(
        profile.get("watch_score", profile.get("minimum_score")),
        58.0,
    )
    core_score = _number(profile.get("core_score"), 72.0)
    add_score = _number(profile.get("add_score"), minimum_score)
    hold_score = _number(profile.get("hold_score"), 55.0)
    trim_score = _number(profile.get("trim_score"), 48.0)
    exit_score = _number(profile.get("exit_score"), 40.0)
    maximum_positions = max(1, int(_number(profile.get("maximum_positions"), 10)))
    maximum_single_position_ratio = max(
        0.001,
        min(
            1.0,
            _number(profile.get("maximum_single_position_ratio"), 0.10),
        ),
    )
    maximum_sector_ratio = max(
        maximum_single_position_ratio,
        min(1.0, _number(profile.get("maximum_sector_ratio"), 0.30)),
    )
    rebalance_sessions = max(
        1,
        int(_number(profile.get("rebalance_sessions"), 20)),
    )
    minimum_holding_sessions = max(
        0,
        int(_number(profile.get("minimum_holding_sessions"), 20)),
    )
    max_penalty = max(
        0.0,
        min(10.0, _number(profile.get("max_penalty"), 10.0)),
    )
    cost_pct = max(0.0, _number(profile.get("round_trip_cost_bps"), 60.0)) / 100.0
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in observations:
        session = str(row.get("session") or row.get("date") or "")
        if session:
            grouped[session].append(row)

    horizon_returns: dict[str, list[float]] = {
        "1m": [],
        "3m": [],
        "6m": [],
    }
    horizon_excess: dict[str, list[float]] = {
        "1m": [],
        "3m": [],
        "6m": [],
    }
    memberships: list[set[str]] = []
    action_counts: Counter[str] = Counter()
    exposure_errors: list[float] = []
    selected_scores: list[float] = []
    allocation_snapshots: list[dict[str, Any]] = []
    account_cap_snapshots: dict[str, dict[str, Any]] = {}
    eligible_codes_by_session: dict[str, set[str]] = {}
    raw_anomaly_component_rows = 0
    fallback_anomaly_penalty_rows = 0
    for session in sorted(grouped):
        candidates: list[tuple[float, dict[str, Any]]] = []
        for row in grouped[session]:
            if row.get("score_input_ready") is False or row.get("data_ready") is False:
                continue
            industry_score, recovery_score, liquidity_score = (
                _longterm_component_scores(row, profile)
            )
            if row.get("short_trade_ratio") is not None:
                anomaly_penalty = _anomaly_score(row, profile) / 100.0 * max_penalty
                raw_anomaly_component_rows += 1
            else:
                anomaly_penalty = max(
                    0.0,
                    min(10.0, _number(row.get("anomaly_risk_penalty"))),
                )
                fallback_anomaly_penalty_rows += 1
            score = (
                industry_score
                * weights["industry_turnaround"]
                + recovery_score
                * weights["stock_recovery"]
                + liquidity_score
                * weights["liquidity_stability"]
                - anomaly_penalty
            )
            held = bool(row.get("held"))
            holding_sessions = max(
                0,
                int(_number(row.get("holding_sessions"), 0)),
            )
            price_exit_confirmed = bool(row.get("price_exit_confirmed"))
            price_trim_confirmed = bool(row.get("price_trim_confirmed"))
            action = "WATCH"
            include = False
            if held:
                include = True
                action = "HOLD"
                if (
                    price_exit_confirmed
                    and holding_sessions >= minimum_holding_sessions
                    and score < exit_score
                ):
                    include = False
                    action = "EXIT"
                elif (
                    price_trim_confirmed
                    and holding_sessions >= minimum_holding_sessions
                    and score < trim_score
                ):
                    action = "TRIM"
                elif score < hold_score:
                    action = "HOLD_NO_ADD"
                elif score >= add_score:
                    action = (
                        "CORE_ADD_ELIGIBLE"
                        if score >= core_score
                        else "ADD_ELIGIBLE"
                    )
            elif score >= add_score:
                include = True
                action = (
                    "NEW_CORE_ELIGIBLE"
                    if score >= core_score
                    else "NEW_ELIGIBLE"
                )
            elif score >= minimum_score:
                action = "WATCH"
            action_counts[action] += 1
            if include:
                candidates.append(
                    (
                        round(score, 6),
                        {
                            **row,
                            "research_action": action,
                        },
                    )
                )
        candidates.sort(
            key=lambda item: (
                item[0],
                str(item[1].get("code") or ""),
            ),
            reverse=True,
        )
        representative = grouped[session][0]
        allocation_snapshot = _profile_allocation_snapshot(
            representative,
            profile,
            lane="longterm",
        )
        if allocation_snapshot is not None:
            allocation_snapshots.append(allocation_snapshot)
        account_cap_snapshot = _profile_allocation_snapshot(
            representative,
            profile,
            lane="longterm",
            defer_exposure_to_account_ledger=True,
        )
        if account_cap_snapshot is not None:
            account_cap_snapshots[session] = account_cap_snapshot
        rebalance_due = representative.get("rebalance_due")
        if rebalance_due is None:
            sessions_since_rebalance = representative.get(
                "sessions_since_rebalance"
            )
            rebalance_due = (
                sessions_since_rebalance is None
                or int(_number(sessions_since_rebalance)) >= rebalance_sessions
            )
        sector_limit = max(
            1,
            int(math.floor(maximum_sector_ratio / maximum_single_position_ratio)),
        )
        sector_counts: Counter[str] = Counter()
        selected: list[tuple[float, dict[str, Any]]] = []
        accepted_new_notional_ratio = 0.0
        for score, row in candidates:
            if len(selected) >= maximum_positions:
                break
            if not rebalance_due and not bool(row.get("held")):
                continue
            candidate_notional_ratio = max(
                0.0,
                _number(row.get("candidate_notional_ratio"), 0.0),
            )
            if (
                allocation_snapshot is not None
                and not bool(row.get("held"))
                and candidate_notional_ratio > 0.0
                and accepted_new_notional_ratio + candidate_notional_ratio
                > allocation_snapshot["lane_daily_buy_cap_ratio"] + 1e-12
            ):
                continue
            sector = str(row.get("sector") or row.get("group_key") or "UNKNOWN")
            if sector_counts[sector] >= sector_limit:
                continue
            sector_counts[sector] += 1
            selected.append((score, row))
            if not bool(row.get("held")):
                accepted_new_notional_ratio += candidate_notional_ratio
        memberships.append({str(row.get("code") or "") for _, row in selected})
        eligible_codes_by_session[session] = {
            str(row.get("code") or "") for _, row in selected
        }
        selected_scores.extend(float(score) for score, _row in selected)
        effective_exposure = min(
            1.0,
            len(selected) * maximum_single_position_ratio,
        )
        target_exposure_ratio = (
            allocation_snapshot["target_exposure_ratio"]
            if allocation_snapshot is not None
            else representative.get("target_exposure_ratio")
        )
        if target_exposure_ratio is not None:
            exposure_errors.append(
                abs(
                    effective_exposure
                    - _number(target_exposure_ratio)
                )
            )
        for _, row in selected:
            for horizon in ("1m", "3m", "6m"):
                return_key = f"future_return_{horizon}_pct"
                benchmark_key = f"benchmark_return_{horizon}_pct"
                if row.get(return_key) is None:
                    continue
                net_return = _number(row.get(return_key)) - cost_pct
                horizon_returns[horizon].append(net_return)
                if row.get(benchmark_key) is not None:
                    horizon_excess[horizon].append(
                        net_return - _number(row.get(benchmark_key))
                    )

    turnovers: list[float] = []
    for previous, current in zip(memberships, memberships[1:]):
        denominator = max(1, len(previous | current))
        turnovers.append(len(previous ^ current) / denominator)
    net_by_horizon = {
        horizon: (
            round(mean(values), 6)
            if values
            else 0.0
        )
        for horizon, values in horizon_returns.items()
    }
    excess_by_horizon = {
        horizon: (
            round(mean(values), 6)
            if values
            else 0.0
        )
        for horizon, values in horizon_excess.items()
    }
    candidate_count_by_horizon = {
        horizon: len(values)
        for horizon, values in horizon_returns.items()
    }
    benchmark_count_by_horizon = {
        horizon: len(values)
        for horizon, values in horizon_excess.items()
    }
    minimum_horizon_evidence_count = min(
        [*candidate_count_by_horizon.values(), *benchmark_count_by_horizon.values()],
        default=0,
    )
    primary_returns = horizon_returns["3m"]
    drawdown = _max_drawdown_pct(primary_returns)
    turnover = round(mean(turnovers), 6) if turnovers else 0.0
    tracking_error = round(mean(exposure_errors), 6) if exposure_errors else 0.0
    horizon_weights = {"1m": 0.20, "3m": 0.50, "6m": 0.30}
    weighted_net = sum(
        net_by_horizon[horizon] * weight
        for horizon, weight in horizon_weights.items()
    )
    weighted_excess = sum(
        excess_by_horizon[horizon] * weight
        for horizon, weight in horizon_weights.items()
    )
    objective = round(
        weighted_net
        + weighted_excess
        - abs(drawdown) * _number(profile.get("maximum_drawdown_penalty"), 1.0)
        - turnover * 100.0 * _number(profile.get("turnover_penalty"), 0.25)
        - tracking_error
        * 100.0
        * _number(profile.get("target_tracking_penalty"), 0.25),
        6,
    )
    trade_level_objective = objective
    account_diagnostic = (
        _candidate_specific_shared_account_replay(
            evidence=account_replay_evidence,
            session_dates=sorted(grouped),
            cap_snapshots=account_cap_snapshots,
            eligible_codes=eligible_codes_by_session,
            shortterm_profile={},
            longterm_profile=profile,
        )
        if isinstance(account_replay_evidence, Mapping)
        and isinstance(account_replay_evidence.get("windows"), list)
        else _account_replay_evidence(account_replay_evidence)
    )
    account_objective_enabled = bool(profile.get("use_account_replay_objective", False))
    account_objective_value = None
    account_objective_status = "diagnostic_only"
    if account_objective_enabled:
        if account_diagnostic.get("completeness") is True:
            account_objective_value = round(
                _number(account_diagnostic.get("net_return_pct"))
                - abs(_number(account_diagnostic.get("max_drawdown_pct")))
                * _number(profile.get("maximum_drawdown_penalty"), 1.0),
                6,
            )
            objective = account_objective_value
            account_objective_status = "applied"
        else:
            objective = -1e12
            account_objective_status = "blocked_incomplete_evidence"
    return {
        "profile_id": str(profile.get("profile_id") or "unnamed"),
        "objective": objective,
        "average_net_return_pct": net_by_horizon,
        "average_benchmark_excess_return_pct": excess_by_horizon,
        "horizon_weights": horizon_weights,
        "weighted_net_return_pct": round(weighted_net, 6),
        "weighted_benchmark_excess_return_pct": round(weighted_excess, 6),
        "max_drawdown_pct": drawdown,
        "turnover_ratio": turnover,
        "target_tracking_error": tracking_error,
        "candidate_count": len(primary_returns),
        "candidate_count_by_horizon": candidate_count_by_horizon,
        "benchmark_count_by_horizon": benchmark_count_by_horizon,
        "minimum_horizon_evidence_count": minimum_horizon_evidence_count,
        "snapshot_count": len(grouped),
        "cost_bps": round(cost_pct * 100.0, 4),
        "trade_level_objective": trade_level_objective,
        "account_objective": {
            "enabled": account_objective_enabled,
            "status": account_objective_status,
            "value": account_objective_value,
        },
        "account_replay_evidence": account_diagnostic,
        "allocation_parameter_evidence": {
            "status": (
                "evaluated_from_market_context"
                if allocation_snapshots
                else "untested_market_context_missing"
            ),
            "evaluated_session_count": len(allocation_snapshots),
            "market_strength_weights": _market_strength_weight_evidence(
                allocation_snapshots
            ),
            "average_target_exposure_ratio": (
                round(
                    mean(
                        row["target_exposure_ratio"]
                        for row in allocation_snapshots
                    ),
                    6,
                )
                if allocation_snapshots
                else None
            ),
            "average_lane_daily_buy_cap_ratio": (
                round(
                    mean(
                        row["lane_daily_buy_cap_ratio"]
                        for row in allocation_snapshots
                    ),
                    6,
                )
                if allocation_snapshots
                else None
            ),
        },
        "action_counts": dict(action_counts),
        "selected_total_scores": selected_scores,
        "selected_codes": (
            sorted(set().union(*memberships)) if memberships else []
        ),
        "anomaly_parameter_evidence": {
            "status": (
                "recomputed_from_raw_components"
                if raw_anomaly_component_rows > 0
                else "untested_raw_components_missing"
            ),
            "raw_component_row_count": raw_anomaly_component_rows,
            "fallback_penalty_row_count": fallback_anomaly_penalty_rows,
        },
        "limits": {
            "watch_score": minimum_score,
            "core_score": core_score,
            "add_score": add_score,
            "hold_score": hold_score,
            "trim_score": trim_score,
            "exit_score": exit_score,
            "maximum_positions": maximum_positions,
            "maximum_single_position_ratio": maximum_single_position_ratio,
            "maximum_sector_ratio": maximum_sector_ratio,
            "rebalance_sessions": rebalance_sessions,
            "minimum_holding_sessions": minimum_holding_sessions,
        },
    }


def build_walk_forward_folds(
    sessions: Iterable[str],
    *,
    training_sessions: int,
    validation_sessions: int,
    test_sessions: int,
) -> list[dict[str, list[str]]]:
    ordered = sorted({str(item) for item in sessions if str(item)})
    train = max(1, int(training_sessions))
    validation = max(1, int(validation_sessions))
    test = max(1, int(test_sessions))
    folds: list[dict[str, list[str]]] = []
    start = 0
    while start + train + validation + test <= len(ordered):
        train_end = start + train
        validation_end = train_end + validation
        test_end = validation_end + test
        folds.append(
            {
                "training": ordered[start:train_end],
                "validation": ordered[train_end:validation_end],
                "test": ordered[validation_end:test_end],
            }
        )
        start += test
    return folds


def _rows_for_sessions(
    observations: list[dict[str, Any]],
    sessions: set[str],
) -> list[dict[str, Any]]:
    return [
        row
        for row in observations
        if str(row.get("session") or row.get("date") or "") in sessions
    ]


def _result_evidence_count(result: dict[str, Any]) -> int:
    if result.get("minimum_horizon_evidence_count") is not None:
        return max(0, int(result.get("minimum_horizon_evidence_count") or 0))
    return max(
        0,
        int(result.get("trade_count") or result.get("candidate_count") or 0),
    )


def run_recent_window_search(
    *,
    observations: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    baseline_profile: dict[str, Any],
    evaluator: ProfileEvaluator,
    expected_profile_fingerprints: Iterable[str],
    required_profile_count: int,
    window_sessions: int = 63,
) -> dict[str, Any]:
    """Select the best profile on the latest complete window only.

    This policy intentionally performs no validation, test, holdout, or
    cross-fold consensus after selection. Input-window completeness and
    deterministic profile identity remain fail-closed runtime contracts.
    """

    required_sessions = max(1, int(window_sessions))
    ordered_sessions = sorted(
        {
            str(row.get("session") or row.get("date") or "")
            for row in observations
            if str(row.get("session") or row.get("date") or "")
        }
    )
    baseline_fingerprint = _profile_fingerprint(baseline_profile)
    supplied_profile_fingerprints = [
        _profile_fingerprint(profile) for profile in profiles
    ]
    expected_fingerprints = [
        str(value) for value in expected_profile_fingerprints
    ]
    supplied_profile_set_fingerprint = _profile_fingerprint(
        {"profile_fingerprints": sorted(supplied_profile_fingerprints)}
    )
    expected_profile_set_fingerprint = _profile_fingerprint(
        {"profile_fingerprints": sorted(expected_fingerprints)}
    )
    baseline_profile_present = any(
        _profile_fingerprint(profile) == baseline_fingerprint
        for profile in profiles
    )
    blockers: list[dict[str, Any]] = []
    if len(ordered_sessions) < required_sessions:
        blockers.append(
            {
                "code": "recent_window_sessions_incomplete",
                "available_sessions": len(ordered_sessions),
                "required_sessions": required_sessions,
            }
        )
    if not profiles:
        blockers.append({"code": "recent_window_profiles_missing"})
    if (
        len(expected_fingerprints) != int(required_profile_count)
    ):
        blockers.append(
            {
                "code": "recent_window_configured_profile_count_invalid",
                "configured_profile_count": len(expected_fingerprints),
                "required_profile_count": int(required_profile_count),
            }
        )
    if (
        sorted(supplied_profile_fingerprints)
        != sorted(expected_fingerprints)
    ):
        supplied_counts = Counter(supplied_profile_fingerprints)
        expected_counts = Counter(expected_fingerprints)
        blockers.append(
            {
                "code": "recent_window_profile_set_mismatch",
                "expected_profile_count": len(expected_fingerprints),
                "supplied_profile_count": len(supplied_profile_fingerprints),
                "expected_profile_set_fingerprint": (
                    expected_profile_set_fingerprint
                ),
                "supplied_profile_set_fingerprint": (
                    supplied_profile_set_fingerprint
                ),
                "missing_profile_fingerprints": sorted(
                    (expected_counts - supplied_counts).elements()
                ),
                "unexpected_profile_fingerprints": sorted(
                    (supplied_counts - expected_counts).elements()
                ),
            }
        )
    if not baseline_profile_present:
        blockers.append(
            {
                "code": "recent_window_fallback_profile_missing",
                "expected_baseline_profile_id": str(
                    baseline_profile.get("profile_id") or "unnamed"
                ),
                "expected_baseline_profile_fingerprint": baseline_fingerprint,
            }
        )
    selected_sessions = ordered_sessions[-required_sessions:]
    if blockers:
        return {
            "status": "needs_evidence",
            "selection_mode": "latest_window_best",
            "window": {
                "required_session_count": required_sessions,
                "available_session_count": len(ordered_sessions),
                "sessions": selected_sessions,
            },
            "selected_profile_id": None,
            "selected_profile_payload": None,
            "selected_profile_fingerprint": None,
            "selected_result": None,
            "baseline_profile_id": str(
                baseline_profile.get("profile_id") or "unnamed"
            ),
            "baseline_profile_payload": deepcopy(baseline_profile),
            "baseline_profile_fingerprint": baseline_fingerprint,
            "baseline_result": None,
            "promotion_eligible": False,
            "baseline_objective": None,
            "selected_objective": None,
            "objective_improvement": None,
            "minimum_objective_improvement": 0.0,
            "strict_improvement_required": True,
            "evaluated_candidate_count": 0,
            "supplied_profile_count": len(supplied_profile_fingerprints),
            "expected_profile_count": len(expected_fingerprints),
            "evaluated_profile_fingerprints": [],
            "evaluated_profile_set_fingerprint": _profile_fingerprint(
                {"profile_fingerprints": []}
            ),
            "evaluated_results": [],
            "evaluation_ledger_fingerprint": _profile_fingerprint(
                {"evaluated_results": []}
            ),
            "supplied_profile_fingerprints": sorted(
                supplied_profile_fingerprints
            ),
            "expected_profile_fingerprints": sorted(expected_fingerprints),
            "supplied_profile_set_fingerprint": (
                supplied_profile_set_fingerprint
            ),
            "expected_profile_set_fingerprint": (
                expected_profile_set_fingerprint
            ),
            "top_results": [],
            "post_selection_validation_performed": False,
            "validation_sessions": [],
            "test_sessions": [],
            "consensus_required": False,
            "blockers": blockers,
        }

    rows = _rows_for_sessions(observations, set(selected_sessions))
    evaluated: list[tuple[tuple[float, float, float, int, str], dict[str, Any]]] = []
    baseline_result: dict[str, Any] | None = None
    for profile in profiles:
        result = evaluator(rows, profile)
        profile_id = str(profile.get("profile_id") or "unnamed")
        profile_fingerprint = _profile_fingerprint(profile)
        if profile_fingerprint == baseline_fingerprint:
            baseline_result = deepcopy(result)
        selection_key = (
            _number(result.get("objective"), -1e12),
            _number(result.get("cumulative_return_pct"), -1e12),
            _number(result.get("max_drawdown_pct"), -1e12),
            _result_evidence_count(result),
            profile_id,
        )
        evaluated.append(
            (
                selection_key,
                {
                    "profile_id": profile_id,
                    "profile_fingerprint": profile_fingerprint,
                    "profile": profile,
                    "result": result,
                },
            )
        )
    evaluated.sort(key=lambda item: item[0], reverse=True)
    evaluated_results = [
        {
            "rank": rank,
            "profile_id": item[1]["profile_id"],
            "profile_fingerprint": item[1]["profile_fingerprint"],
            "objective": _number(item[1]["result"].get("objective")),
            "cumulative_return_pct": _number(
                item[1]["result"].get("cumulative_return_pct")
            ),
            "max_drawdown_pct": _number(
                item[1]["result"].get("max_drawdown_pct")
            ),
            "trade_count": int(item[1]["result"].get("trade_count") or 0),
            "evidence_count": _result_evidence_count(item[1]["result"]),
        }
        for rank, item in enumerate(evaluated, 1)
    ]
    selected = evaluated[0][1]
    baseline_objective = _number(
        (baseline_result or {}).get("objective"),
        math.nan,
    )
    selected_objective = _number(
        selected["result"].get("objective"),
        math.nan,
    )
    objective_improvement = (
        selected_objective - baseline_objective
        if math.isfinite(selected_objective)
        and math.isfinite(baseline_objective)
        else math.nan
    )
    minimum_objective_improvement = 0.0
    promotion_eligible = bool(
        math.isfinite(objective_improvement)
        and objective_improvement > minimum_objective_improvement
    )
    promotion_blockers: list[dict[str, Any]] = []
    if not math.isfinite(objective_improvement):
        promotion_blockers.append(
            {
                "code": "recent_window_fallback_comparison_invalid",
                "baseline_objective": (
                    round(baseline_objective, 6)
                    if math.isfinite(baseline_objective)
                    else None
                ),
                "selected_objective": (
                    round(selected_objective, 6)
                    if math.isfinite(selected_objective)
                    else None
                ),
            }
        )
    elif not promotion_eligible:
        promotion_blockers.append(
            {
                "code": "recent_window_selected_not_better_than_fallback",
                "baseline_objective": round(baseline_objective, 6),
                "selected_objective": round(selected_objective, 6),
                "objective_improvement": round(objective_improvement, 6),
                "minimum_objective_improvement": minimum_objective_improvement,
                "strict_improvement_required": True,
            }
        )
    return {
        "status": "selected",
        "selection_mode": "latest_window_best",
        "objective": "maximum_existing_shortterm_objective",
        "window": {
            "required_session_count": required_sessions,
            "available_session_count": len(ordered_sessions),
            "sessions": selected_sessions,
            "start_session": selected_sessions[0],
            "end_session": selected_sessions[-1],
        },
        "selected_profile_id": selected["profile_id"],
        "selected_profile_payload": deepcopy(selected["profile"]),
        "selected_profile_fingerprint": selected["profile_fingerprint"],
        "selected_result": deepcopy(selected["result"]),
        "baseline_profile_id": str(
            baseline_profile.get("profile_id") or "unnamed"
        ),
        "baseline_profile_payload": deepcopy(baseline_profile),
        "baseline_profile_fingerprint": baseline_fingerprint,
        "baseline_result": baseline_result,
        "promotion_eligible": promotion_eligible,
        "baseline_objective": (
            round(baseline_objective, 6)
            if math.isfinite(baseline_objective)
            else None
        ),
        "selected_objective": (
            round(selected_objective, 6)
            if math.isfinite(selected_objective)
            else None
        ),
        "objective_improvement": (
            round(objective_improvement, 6)
            if math.isfinite(objective_improvement)
            else None
        ),
        "minimum_objective_improvement": minimum_objective_improvement,
        "strict_improvement_required": True,
        "evaluated_candidate_count": len(evaluated),
        "supplied_profile_count": len(supplied_profile_fingerprints),
        "expected_profile_count": len(expected_fingerprints),
        "evaluated_profile_fingerprints": sorted(
            item[1]["profile_fingerprint"] for item in evaluated
        ),
        "evaluated_profile_set_fingerprint": _profile_fingerprint(
            {
                "profile_fingerprints": sorted(
                    item[1]["profile_fingerprint"] for item in evaluated
                )
            }
        ),
        "evaluated_results": evaluated_results,
        "evaluation_ledger_fingerprint": _profile_fingerprint(
            {"evaluated_results": evaluated_results}
        ),
        "supplied_profile_fingerprints": sorted(
            supplied_profile_fingerprints
        ),
        "expected_profile_fingerprints": sorted(expected_fingerprints),
        "supplied_profile_set_fingerprint": supplied_profile_set_fingerprint,
        "expected_profile_set_fingerprint": expected_profile_set_fingerprint,
        "top_results": deepcopy(evaluated_results[:5]),
        "post_selection_validation_performed": False,
        "validation_sessions": [],
        "test_sessions": [],
        "consensus_required": False,
        "blockers": promotion_blockers,
    }


def run_walk_forward_search(
    *,
    observations: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    evaluator: ProfileEvaluator,
    training_sessions: int,
    validation_sessions: int,
    test_sessions: int,
    minimum_folds: int = 3,
    minimum_evidence_count: int = 1,
    optimizer_coverage_evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    baseline_profile = next(
        (
            profile
            for profile in profiles
            if not profile.get("mutation_paths")
        ),
        profiles[0] if profiles else None,
    )
    profile_by_id = {
        str(profile.get("profile_id") or "unnamed"): profile
        for profile in profiles
    }
    sessions = [
        str(row.get("session") or row.get("date") or "")
        for row in observations
    ]
    ordered_sessions = sorted({session for session in sessions if session})
    final_holdout_size = max(1, int(test_sessions))
    final_holdout_sessions = ordered_sessions[-final_holdout_size:]
    development_sessions = ordered_sessions[:-final_holdout_size]
    folds = build_walk_forward_folds(
        development_sessions,
        training_sessions=training_sessions,
        validation_sessions=validation_sessions,
        test_sessions=test_sessions,
    )
    results: list[dict[str, Any]] = []
    selected_ids: Counter[str] = Counter()
    evaluated_profile_fingerprints: set[str] = set()
    development_objectives: dict[str, list[float]] = defaultdict(list)
    for index, fold in enumerate(folds, 1):
        training_rows = _rows_for_sessions(
            observations,
            set(fold["training"]),
        )
        validation_rows = _rows_for_sessions(
            observations,
            set(fold["validation"]),
        )
        test_rows = _rows_for_sessions(
            observations,
            set(fold["test"]),
        )
        scored: list[tuple[float, str, dict[str, Any], dict[str, Any]]] = []
        for profile in profiles:
            training_result = evaluator(training_rows, profile)
            validation_result = evaluator(validation_rows, profile)
            profile_fingerprint = _profile_fingerprint(profile)
            evaluated_profile_fingerprints.add(profile_fingerprint)
            evidence_count = _result_evidence_count(validation_result)
            if evidence_count < minimum_evidence_count:
                continue
            development_objectives[profile_fingerprint].append(
                _number(validation_result.get("objective"), -1e12)
            )
            profile_id = str(profile.get("profile_id") or "unnamed")
            scored.append(
                (
                    _number(validation_result.get("objective"), -1e12),
                    profile_id,
                    profile,
                    {
                        "training": training_result,
                        "validation": validation_result,
                    },
                )
            )
        if not scored:
            results.append(
                {
                    "fold": index,
                    "status": "insufficient_validation_evidence",
                    "sessions": fold,
                }
            )
            continue
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        best_validation_objective = scored[0][0]
        selection_profile = baseline_profile or profiles[0]
        tolerance_ratio = max(
            0.0,
            _number(
                selection_profile.get(
                    "near_best_validation_tolerance_ratio"
                ),
                0.02,
            ),
        )
        tolerance_absolute = max(
            0.0,
            _number(
                selection_profile.get(
                    "near_best_validation_tolerance_absolute"
                ),
                0.25,
            ),
        )
        tolerance = max(
            abs(best_validation_objective) * tolerance_ratio,
            tolerance_absolute,
        )
        near_best = [
            item
            for item in scored
            if item[0] >= best_validation_objective - tolerance
        ]

        def robust_selection_key(
            item: tuple[float, str, dict[str, Any], dict[str, Any]],
        ) -> tuple[float, float, float, str]:
            validation_objective = item[0]
            training_objective = _number(
                item[3].get("training", {}).get("objective"),
                -1e12,
            )
            return (
                min(training_objective, validation_objective),
                -abs(training_objective - validation_objective),
                validation_objective,
                item[1],
            )

        _, selected_id, selected_profile, selection_evidence = max(
            near_best,
            key=robust_selection_key,
        )
        test_result = evaluator(test_rows, selected_profile)
        baseline_test = (
            evaluator(test_rows, baseline_profile)
            if baseline_profile is not None
            else None
        )
        test_evidence_count = _result_evidence_count(test_result)
        if test_evidence_count < minimum_evidence_count:
            results.append(
                {
                    "fold": index,
                    "status": "insufficient_test_evidence",
                    "sessions": fold,
                    "selected_profile_id": selected_id,
                    "selected_profile_fingerprint": _profile_fingerprint(
                        selected_profile
                    ),
                    "test_evidence_count": test_evidence_count,
                    "minimum_test_evidence_count": minimum_evidence_count,
                    "test": test_result,
                    "baseline_test": baseline_test,
                }
            )
            continue
        selected_ids[selected_id] += 1
        results.append(
            {
                "fold": index,
                "status": "evaluated",
                "sessions": fold,
                "selected_profile_id": selected_id,
                "selected_profile_payload": deepcopy(selected_profile),
                "selected_profile_fingerprint": _profile_fingerprint(
                    selected_profile
                ),
                "baseline_profile_id": (
                    str(baseline_profile.get("profile_id") or "unnamed")
                    if baseline_profile is not None
                    else None
                ),
                "baseline_profile_fingerprint": (
                    _profile_fingerprint(baseline_profile)
                    if baseline_profile is not None
                    else None
                ),
                **selection_evidence,
                "test": test_result,
                "test_evidence_count": test_evidence_count,
                "minimum_test_evidence_count": minimum_evidence_count,
                "baseline_test": baseline_test,
                "selection_policy": {
                    "mode": "robust_near_best",
                    "best_validation_objective": round(
                        best_validation_objective,
                        6,
                    ),
                    "near_best_tolerance": round(tolerance, 6),
                    "near_best_candidate_count": len(near_best),
                    "tie_breaker": (
                        "maximin_training_validation_then_stability"
                    ),
                },
                "paired_test_objective_delta": (
                    round(
                        _number(test_result.get("objective"))
                        - _number((baseline_test or {}).get("objective")),
                        6,
                    )
                    if baseline_test is not None
                    else None
                ),
            }
        )
    evaluated = [row for row in results if row.get("status") == "evaluated"]
    fold_status = (
        "validated"
        if len(evaluated) >= max(1, int(minimum_folds))
        else "needs_evidence"
    )
    selected_profile_id = (
        selected_ids.most_common(1)[0][0]
        if selected_ids and fold_status == "validated"
        else None
    )
    consensus_profile_id = (
        selected_ids.most_common(1)[0][0]
        if selected_ids
        else None
    )
    consensus_profile = (
        profile_by_id.get(consensus_profile_id)
        if consensus_profile_id is not None
        else None
    )
    consensus_fold_count = (
        int(selected_ids.get(consensus_profile_id, 0))
        if consensus_profile_id is not None
        else 0
    )
    final_holdout: dict[str, Any] = {
        "status": "unavailable",
        "sessions": final_holdout_sessions,
        "profile_id": consensus_profile_id,
        "profile_fingerprint": (
            _profile_fingerprint(consensus_profile)
            if consensus_profile is not None
            else None
        ),
        "test": None,
        "baseline_test": None,
        "evidence_count": 0,
        "minimum_evidence_count": minimum_evidence_count,
        "eligible": False,
        "paired_objective_delta": None,
    }
    if consensus_profile is not None and final_holdout_sessions:
        final_holdout_rows = _rows_for_sessions(
            observations,
            set(final_holdout_sessions),
        )
        final_holdout_test = evaluator(final_holdout_rows, consensus_profile)
        final_holdout_baseline = None
        if baseline_profile is not None:
            final_holdout_baseline = (
                deepcopy(final_holdout_test)
                if _profile_fingerprint(baseline_profile)
                == _profile_fingerprint(consensus_profile)
                else evaluator(final_holdout_rows, baseline_profile)
            )
        final_holdout_evidence_count = _result_evidence_count(final_holdout_test)
        final_holdout_eligible = bool(
            final_holdout_evidence_count >= minimum_evidence_count
        )
        final_holdout.update(
            {
                "status": (
                    "evaluated"
                    if final_holdout_eligible
                    else "insufficient_evidence"
                ),
                "test": final_holdout_test,
                "baseline_test": final_holdout_baseline,
                "evidence_count": final_holdout_evidence_count,
                "eligible": final_holdout_eligible,
                "paired_objective_delta": (
                    round(
                        _number(final_holdout_test.get("objective"))
                        - _number(final_holdout_baseline.get("objective")),
                        6,
                    )
                    if final_holdout_baseline is not None
                    else None
                ),
            }
        )
    bounded_profile_fingerprints = {
        _profile_fingerprint(profile) for profile in profiles
    }
    aggregate_development_objectives = {
        fingerprint: mean(values)
        for fingerprint, values in development_objectives.items()
        if values
    }
    consensus_fingerprint = (
        _profile_fingerprint(consensus_profile)
        if consensus_profile is not None
        else ""
    )
    best_development_objective = (
        max(aggregate_development_objectives.values())
        if aggregate_development_objectives
        else math.nan
    )
    selected_development_objective = aggregate_development_objectives.get(
        consensus_fingerprint,
        math.nan,
    )
    system_regret_bound = (
        max(0.25, abs(best_development_objective) * 0.02)
        if math.isfinite(best_development_objective)
        else math.nan
    )
    holdout_selected_objective = _number(
        (final_holdout.get("test") or {}).get("objective")
        if isinstance(final_holdout.get("test"), Mapping)
        else None,
        math.nan,
    )
    holdout_baseline_objective = _number(
        (final_holdout.get("baseline_test") or {}).get("objective")
        if isinstance(final_holdout.get("baseline_test"), Mapping)
        else None,
        math.nan,
    )
    holdout_delta = (
        holdout_selected_objective - holdout_baseline_objective
        if math.isfinite(holdout_selected_objective)
        and math.isfinite(holdout_baseline_objective)
        else math.nan
    )
    identity_blockers: list[str] = []
    if isinstance(optimizer_coverage_evidence, Mapping):
        external_bounded_count = _number(
            optimizer_coverage_evidence.get("bounded_candidate_count"),
            math.nan,
        )
        if (
            math.isfinite(external_bounded_count)
            and int(external_bounded_count) != len(bounded_profile_fingerprints)
        ):
            identity_blockers.append(
                "external_optimizer_bounded_candidate_identity_mismatch"
            )
        for field in (
            "selected_profile_fingerprint",
            "holdout_profile_fingerprint",
        ):
            external_fingerprint = str(
                optimizer_coverage_evidence.get(field) or ""
            )
            if external_fingerprint and external_fingerprint != consensus_fingerprint:
                identity_blockers.append(
                    f"external_optimizer_{field}_mismatch"
                )
    internal_optimizer_evidence = {
        "status": "internally_evaluated",
        "evidence_source": "walk_forward_internal_bounded_search",
        "search_space_bounded": bool(bounded_profile_fingerprints),
        "bounded_candidate_count": len(bounded_profile_fingerprints),
        "evaluated_candidate_count": len(evaluated_profile_fingerprints),
        "best_observed_objective": (
            round(best_development_objective, 6)
            if math.isfinite(best_development_objective)
            else None
        ),
        "selected_objective": (
            round(selected_development_objective, 6)
            if math.isfinite(selected_development_objective)
            else None
        ),
        "maximum_allowed_regret": (
            round(system_regret_bound, 6)
            if math.isfinite(system_regret_bound)
            else None
        ),
        "holdout_is_independent": bool(
            final_holdout_sessions
            and not (set(final_holdout_sessions) & set(development_sessions))
        ),
        "selection_completed_before_holdout_evaluation": bool(
            consensus_profile is not None and development_sessions
        ),
        "independent_holdout_passed": bool(
            final_holdout.get("eligible") is True
            and math.isfinite(holdout_delta)
            and holdout_delta >= 0.0
        ),
        "independent_holdout_observation_count": int(
            final_holdout.get("evidence_count") or 0
        ),
        "holdout_selected_objective": (
            round(holdout_selected_objective, 6)
            if math.isfinite(holdout_selected_objective)
            else None
        ),
        "holdout_baseline_objective": (
            round(holdout_baseline_objective, 6)
            if math.isfinite(holdout_baseline_objective)
            else None
        ),
        "minimum_holdout_delta": 0.0,
        "selected_profile_fingerprint": consensus_fingerprint or None,
        "holdout_profile_fingerprint": (
            str(final_holdout.get("profile_fingerprint") or "") or None
        ),
        "development_sessions": development_sessions,
        "holdout_sessions": final_holdout_sessions,
        "identity_validation_blockers": sorted(set(identity_blockers)),
    }
    status = (
        "validated"
        if fold_status == "validated" and final_holdout.get("eligible") is True
        else "needs_evidence"
    )
    if status != "validated":
        selected_profile_id = None
    consensus_test_objectives = (
        [_number(final_holdout.get("test", {}).get("objective"))]
        if isinstance(final_holdout.get("test"), Mapping)
        else []
    )
    claim_results: list[Mapping[str, Any]] = []
    for row in evaluated:
        for key in ("training", "validation", "test"):
            result = row.get(key)
            if isinstance(result, Mapping):
                claim_results.append(result)
    if isinstance(final_holdout.get("test"), Mapping):
        claim_results.append(final_holdout["test"])
    for row in evaluated:
        fold_claim_rows = [
            row[key]
            for key in ("training", "validation", "test")
            if isinstance(row.get(key), Mapping)
        ]
        row["near_maximum_profit_claim"] = _near_maximum_profit_claim(
            fold_claim_rows,
            optimizer_coverage_evidence=internal_optimizer_evidence,
            expected_profile_fingerprint=(
                str(row.get("selected_profile_fingerprint") or "") or None
            ),
        )
    near_maximum_profit_claim = _near_maximum_profit_claim(
        claim_results,
        optimizer_coverage_evidence=internal_optimizer_evidence,
        expected_profile_fingerprint=(
            _profile_fingerprint(consensus_profile)
            if consensus_profile is not None
            else None
        ),
    )
    account_rows = [
        result.get("account_replay_evidence")
        if isinstance(result.get("account_replay_evidence"), Mapping)
        else _unavailable_account_replay_evidence()
        for result in claim_results
    ]
    account_replay_status = (
        "complete"
        if account_rows and all(row.get("account_pnl_evaluable") is True for row in account_rows)
        else "unavailable"
        if not account_rows or all(row.get("status") == "unavailable" for row in account_rows)
        else "incomplete"
    )
    account_blockers = sorted(
        {
            str(blocker)
            for row in account_rows
            for blocker in list(row.get("blockers") or [])
            if str(blocker)
        }
    )
    return {
        "status": status,
        "selected_profile_id": selected_profile_id,
        "selected_profile_payload": (
            deepcopy(consensus_profile)
            if selected_profile_id is not None
            and consensus_profile is not None
            else None
        ),
        "selected_profile_fingerprint": (
            _profile_fingerprint(consensus_profile)
            if selected_profile_id is not None
            and consensus_profile is not None
            else None
        ),
        "consensus_profile_id": consensus_profile_id,
        "consensus_profile_payload": (
            deepcopy(consensus_profile)
            if consensus_profile is not None
            else None
        ),
        "consensus_profile_fingerprint": (
            _profile_fingerprint(consensus_profile)
            if consensus_profile is not None
            else None
        ),
        "consensus_fold_count": consensus_fold_count,
        "consensus_ratio": (
            round(consensus_fold_count / len(evaluated), 6)
            if evaluated
            else 0.0
        ),
        "baseline_profile_id": (
            str(baseline_profile.get("profile_id") or "unnamed")
            if baseline_profile is not None
            else None
        ),
        "baseline_profile_payload": (
            deepcopy(baseline_profile)
            if baseline_profile is not None
            else None
        ),
        "baseline_profile_fingerprint": (
            _profile_fingerprint(baseline_profile)
            if baseline_profile is not None
            else None
        ),
        "fold_count": len(folds),
        "evaluated_fold_count": len(evaluated),
        "minimum_folds": max(1, int(minimum_folds)),
        "development_session_count": len(development_sessions),
        "final_holdout": final_holdout,
        "out_of_sample_objective_mean": (
            round(mean(consensus_test_objectives), 6)
            if consensus_test_objectives
            else None
        ),
        "out_of_sample_objective_stdev": (
            round(pstdev(consensus_test_objectives), 6)
            if len(consensus_test_objectives) > 1
            else 0.0
        ),
        "out_of_sample_metrics_profile": "consensus_profile_final_holdout",
        "account_replay_evidence": {
            "status": account_replay_status,
            "evaluated_result_count": len(claim_results),
            "complete_result_count": sum(
                1 for row in account_rows if row.get("account_pnl_evaluable") is True
            ),
            "blockers": account_blockers,
        },
        "near_maximum_profit_claim": near_maximum_profit_claim,
        "optimizer_coverage_evidence": _optimizer_coverage_evidence(
            internal_optimizer_evidence
        ),
        "selected_profile_counts": dict(selected_ids),
        "folds": results,
    }


def evaluate_combined_metrics(
    shortterm_result: dict[str, Any],
    longterm_result: dict[str, Any],
    *,
    shortterm_weight: float = 0.5,
    optimizer_coverage_evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    short_weight = max(0.0, min(1.0, float(shortterm_weight)))
    long_weight = 1.0 - short_weight
    short_objective = _number(shortterm_result.get("objective"))
    long_objective = _number(longterm_result.get("objective"))
    combined_profile_identity = {
        "shortterm_profile_id": str(shortterm_result.get("profile_id") or "unnamed"),
        "longterm_profile_id": str(longterm_result.get("profile_id") or "unnamed"),
        "shortterm_weight": round(short_weight, 6),
        "longterm_weight": round(long_weight, 6),
    }
    combined_profile_fingerprint = _profile_fingerprint(combined_profile_identity)
    claim = _near_maximum_profit_claim(
        [shortterm_result, longterm_result],
        optimizer_coverage_evidence=optimizer_coverage_evidence,
        expected_profile_fingerprint=combined_profile_fingerprint,
    )
    short_account = (
        shortterm_result.get("account_replay_evidence")
        if isinstance(shortterm_result.get("account_replay_evidence"), Mapping)
        else _unavailable_account_replay_evidence()
    )
    long_account = (
        longterm_result.get("account_replay_evidence")
        if isinstance(longterm_result.get("account_replay_evidence"), Mapping)
        else _unavailable_account_replay_evidence()
    )
    return {
        "combined_objective": round(
            short_objective * short_weight + long_objective * long_weight,
            6,
        ),
        "shortterm_weight": round(short_weight, 6),
        "longterm_weight": round(long_weight, 6),
        "shortterm_objective": short_objective,
        "longterm_objective": long_objective,
        "combined_profile_fingerprint": combined_profile_fingerprint,
        "account_replay_evidence": {
            "status": (
                "complete"
                if short_account.get("account_pnl_evaluable") is True
                and long_account.get("account_pnl_evaluable") is True
                else "unavailable"
                if short_account.get("status") == "unavailable"
                and long_account.get("status") == "unavailable"
                else "incomplete"
            ),
            "shortterm": short_account,
            "longterm": long_account,
        },
        "near_maximum_profit_claim": claim,
        "verdict": (
            "usable_for_profile_comparison"
            if shortterm_result and longterm_result
            else "needs_evidence"
        ),
    }


def _overlay_score_target(
    anchor: float,
    strength: float,
    neutral: float,
    deviation: float,
) -> float:
    if strength < neutral:
        return anchor + deviation * (neutral - strength) / neutral
    return anchor - deviation * (strength - neutral) / (100.0 - neutral)


def _valid_daily_universe_continuity(
    previous: Mapping[str, Any],
    current: Mapping[str, Any],
) -> bool:
    previous_end = str(
        previous.get("end_universe_membership_fingerprint")
        or previous.get("universe_membership_fingerprint")
        or ""
    )
    current_start = str(
        current.get("start_universe_membership_fingerprint")
        or current.get("universe_membership_fingerprint")
        or ""
    )
    if previous_end and previous_end == current_start:
        return True
    transition = current.get("universe_transition")
    if not isinstance(transition, Mapping):
        return False
    previous_sessions = (previous.get("replay_input") or {}).get("sessions")
    current_sessions = (current.get("replay_input") or {}).get("sessions")
    if not (
        isinstance(previous_sessions, list)
        and len(previous_sessions) == 1
        and isinstance(previous_sessions[0], Mapping)
        and isinstance(current_sessions, list)
        and len(current_sessions) == 1
        and isinstance(current_sessions[0], Mapping)
    ):
        return False
    source_session = str(previous_sessions[0].get("date") or "")
    target_session = str(current_sessions[0].get("date") or "")
    source_window_fingerprint = str(
        previous.get("source_window_fingerprint") or ""
    )
    declared = str(transition.get("transition_fingerprint") or "")
    body = deepcopy(dict(transition))
    body.pop("transition_fingerprint", None)
    source_entry_fingerprint = str(
        transition.get("source_entry_fingerprint") or ""
    )
    previous_entry_fingerprint = str(
        previous.get("source_entry_fingerprint") or ""
    )
    try:
        observed_at = datetime.fromisoformat(str(transition.get("observed_at") or ""))
        window_start = datetime.fromisoformat(str(current.get("window_start") or ""))
        time_valid = (
            observed_at.tzinfo is not None
            and window_start.tzinfo is not None
            and observed_at <= window_start
        )
    except ValueError:
        time_valid = False
    return bool(
        previous_end
        and current_start
        and str(transition.get("source_session_date") or "") == source_session
        and str(transition.get("target_session_date") or "") == target_session
        and str(transition.get("source_membership_fingerprint") or "")
        == previous_end
        and str(transition.get("target_membership_fingerprint") or "")
        == current_start
        and len(source_window_fingerprint) == 64
        and str(transition.get("source_window_fingerprint") or "")
        == source_window_fingerprint
        and len(previous_entry_fingerprint) == 64
        and source_entry_fingerprint == previous_entry_fingerprint
        and transition.get("no_hindsight") is True
        and time_valid
        and len(declared) == 64
        and declared == _profile_fingerprint(body)
    )


def _valid_previous_session_contract(
    previous: Mapping[str, Any],
    current: Mapping[str, Any],
) -> bool:
    previous_sessions = (previous.get("replay_input") or {}).get("sessions")
    if not (
        isinstance(previous_sessions, list)
        and len(previous_sessions) == 1
        and isinstance(previous_sessions[0], Mapping)
    ):
        return False
    previous_session = str(previous_sessions[0].get("date") or "")
    state = current.get("initial_overlay_state")
    if not isinstance(state, Mapping):
        return False
    declared = str(state.get("source_fingerprint") or "")
    body = deepcopy(dict(state))
    body.pop("source_fingerprint", None)
    source_entry = str(state.get("source_entry_fingerprint") or "")
    return bool(
        previous_session
        and str(current.get("prior_session_date") or "") == previous_session
        and str(state.get("source_session_date") or "") == previous_session
        and str(state.get("source_window_end") or "") == previous_session
        and len(source_entry) == 64
        and len(declared) == 64
        and declared == _profile_fingerprint(body)
    )


def _shared_account_window(
    evidence: Mapping[str, Any] | None,
    session_dates: list[str],
) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(evidence, Mapping):
        return None, "shared_candidate_account_replay_unavailable"
    candidates: list[Mapping[str, Any]] = []
    test_only_direct_evidence = evidence.get("test_only_direct_evidence") is True
    windows = evidence.get("windows")
    if isinstance(windows, list):
        candidates.extend(item for item in windows if isinstance(item, Mapping))
    candidates.append(evidence)
    for candidate in candidates:
        replay_input = candidate.get("replay_input")
        if not isinstance(replay_input, Mapping):
            continue
        replay_sessions = replay_input.get("sessions")
        if not isinstance(replay_sessions, list):
            continue
        dates = [
            str(item.get("date") or "")
            for item in replay_sessions
            if isinstance(item, Mapping)
        ]
        if dates == session_dates:
            source_windows = candidate.get("source_window_fingerprints")
            trusted_composed = bool(
                candidate.get("source")
                == "continuous_fingerprinted_daily_windows"
                and isinstance(source_windows, list)
                and len(source_windows) == len(session_dates)
                and all(len(str(item or "")) == 64 for item in source_windows)
            )
            trusted_daily = bool(
                len(session_dates) == 1
                and len(str(candidate.get("source_window_fingerprint") or ""))
                == 64
                and len(str(candidate.get("source_entry_fingerprint") or ""))
                == 64
            )
            if test_only_direct_evidence or trusted_composed or trusted_daily:
                return deepcopy(dict(candidate)), None
    daily_by_date: dict[str, Mapping[str, Any]] = {}
    for candidate in candidates:
        replay_input = candidate.get("replay_input")
        replay_sessions = (
            replay_input.get("sessions")
            if isinstance(replay_input, Mapping)
            else None
        )
        if (
            candidate.get("status") == "complete"
            and isinstance(replay_sessions, list)
            and len(replay_sessions) == 1
            and isinstance(replay_sessions[0], Mapping)
        ):
            session_date = str(replay_sessions[0].get("date") or "")
            if session_date:
                daily_by_date[session_date] = candidate
    daily_windows = [daily_by_date.get(date) for date in session_dates]
    if session_dates and all(isinstance(item, Mapping) for item in daily_windows):
        typed_windows = [dict(item) for item in daily_windows if isinstance(item, Mapping)]
        first = typed_windows[0]
        first_input = deepcopy(dict(first["replay_input"]))
        first_policy = first_input.get("policy")
        dynamic_policy_fields = {
            "max_positions",
            "daily_committed_buy_cap",
            "rolling_5_session_committed_buy_cap",
            "rolling_20_session_committed_buy_cap",
        }
        immutable_policy_identity = (
            {
                key: deepcopy(value)
                for key, value in first_policy.items()
                if key not in dynamic_policy_fields
            }
            if isinstance(first_policy, Mapping)
            else None
        )
        daily_cap_overrides: dict[str, dict[str, float]] = {}
        daily_max_position_overrides: dict[str, int] = {}
        dynamic_constraints_valid = immutable_policy_identity is not None
        for window in typed_windows:
            window_input = window.get("replay_input")
            window_policy = (
                window_input.get("policy")
                if isinstance(window_input, Mapping)
                else None
            )
            window_sessions = (
                window_input.get("sessions")
                if isinstance(window_input, Mapping)
                else None
            )
            if not (
                isinstance(window_policy, Mapping)
                and isinstance(window_sessions, list)
                and len(window_sessions) == 1
                and isinstance(window_sessions[0], Mapping)
            ):
                dynamic_constraints_valid = False
                break
            session_date = str(window_sessions[0].get("date") or "")
            immutable = {
                key: deepcopy(value)
                for key, value in window_policy.items()
                if key not in dynamic_policy_fields
            }
            caps = [
                _number(window_policy.get(field), math.nan)
                for field in (
                    "daily_committed_buy_cap",
                    "rolling_5_session_committed_buy_cap",
                    "rolling_20_session_committed_buy_cap",
                )
            ]
            raw_max_positions = _number(
                window_policy.get("max_positions"),
                math.nan,
            )
            if not (
                session_date
                and immutable == immutable_policy_identity
                and all(math.isfinite(value) and value >= 0.0 for value in caps)
                and caps[0] <= caps[1] <= caps[2]
                and math.isfinite(raw_max_positions)
                and raw_max_positions > 0
                and float(raw_max_positions).is_integer()
            ):
                dynamic_constraints_valid = False
                break
            daily_cap_overrides[session_date] = {
                "daily_committed_buy_cap": caps[0],
                "rolling_5_session_committed_buy_cap": caps[1],
                "rolling_20_session_committed_buy_cap": caps[2],
            }
            daily_max_position_overrides[session_date] = int(raw_max_positions)
        first_universe = str(first.get("universe_membership_fingerprint") or "")
        chain_valid = bool(
            isinstance(first_policy, Mapping)
            and dynamic_constraints_valid
            and first_universe
            and all(
                len(str(window.get("source_window_fingerprint") or "")) == 64
                for window in typed_windows
            )
        )
        for previous, current in zip(typed_windows, typed_windows[1:]):
            previous_end_equity = _number(
                (previous.get("account_end") or {}).get("equity_krw")
                if isinstance(previous.get("account_end"), Mapping)
                else None,
                math.nan,
            )
            current_start_equity = _number(
                (current.get("account_start") or {}).get("equity_krw")
                if isinstance(current.get("account_start"), Mapping)
                else None,
                math.nan,
            )
            previous_end_cash = _number(
                (previous.get("account_end") or {}).get("cash_krw")
                if isinstance(previous.get("account_end"), Mapping)
                else None,
                math.nan,
            )
            current_start_cash = _number(
                (current.get("account_start") or {}).get("cash_krw")
                if isinstance(current.get("account_start"), Mapping)
                else None,
                math.nan,
            )
            current_input = current.get("replay_input")
            chain_valid = bool(
                chain_valid
                and previous.get("end_position_membership_fingerprint")
                == current.get("start_position_membership_fingerprint")
                and previous.get("end_pending_membership_fingerprint")
                == current.get("start_pending_membership_fingerprint")
                and previous.get("end_position_state_fingerprint")
                and previous.get("end_position_state_fingerprint")
                == current.get("start_position_state_fingerprint")
                and previous.get("end_pending_state_fingerprint")
                and previous.get("end_pending_state_fingerprint")
                == current.get("start_pending_state_fingerprint")
                and _valid_previous_session_contract(previous, current)
                and _valid_daily_universe_continuity(previous, current)
                and isinstance(current_input, Mapping)
                and math.isfinite(previous_end_equity)
                and previous_end_equity == current_start_equity
                and math.isfinite(previous_end_cash)
                and previous_end_cash == current_start_cash
            )
            if not chain_valid:
                break
        if chain_valid:
            composed_sessions: list[dict[str, Any]] = []
            for window in typed_windows:
                for session in list(window["replay_input"].get("sessions") or []):
                    if not isinstance(session, Mapping):
                        continue
                    composed = deepcopy(dict(session))
                    composed["research_candidate_templates"] = deepcopy(
                        window.get("candidate_order_templates") or {}
                    )
                    composed_sessions.append(composed)
            first_input["sessions"] = composed_sessions
            first_input["session_cap_overrides"] = daily_cap_overrides
            first_input["session_max_position_overrides"] = (
                daily_max_position_overrides
            )
            return {
                "status": "complete",
                "source": "continuous_fingerprinted_daily_windows",
                "prior_session_date": first.get("prior_session_date"),
                "initial_overlay_state": deepcopy(
                    first.get("initial_overlay_state")
                ),
                "replay_input": first_input,
                "composed_session_dates": list(session_dates),
                "source_window_fingerprints": [
                    str(window.get("source_window_fingerprint") or "")
                    for window in typed_windows
                ],
                "immutable_policy_identity": immutable_policy_identity,
                "daily_dynamic_constraint_fingerprint": _profile_fingerprint(
                    {
                        "caps": daily_cap_overrides,
                        "max_positions": daily_max_position_overrides,
                    }
                ),
            }, None
    return None, "shared_candidate_account_window_exact_match_missing"


def _validated_initial_overlay_state(
    window: Mapping[str, Any],
    session_dates: list[str],
) -> tuple[dict[str, Any] | None, str | None]:
    state = window.get("initial_overlay_state")
    if not isinstance(state, Mapping):
        return None, "shared_candidate_initial_overlay_state_missing"
    if not session_dates:
        return None, "shared_candidate_overlay_window_sessions_missing"
    source_session_date = str(state.get("source_session_date") or "")
    source_window_end = str(state.get("source_window_end") or "")
    prior_session_date = str(window.get("prior_session_date") or "")
    if not source_session_date or not source_window_end or not prior_session_date:
        return None, "shared_candidate_overlay_source_provenance_missing"
    if not (
        source_session_date == source_window_end == prior_session_date
        and source_session_date < session_dates[0]
        and source_session_date not in set(session_dates)
    ):
        return None, "shared_candidate_overlay_source_not_immediate_prior_session"
    declared_fingerprint = str(state.get("source_fingerprint") or "")
    fingerprint_payload = deepcopy(dict(state))
    fingerprint_payload.pop("source_fingerprint", None)
    observed_fingerprint = _profile_fingerprint(fingerprint_payload)
    if (
        len(declared_fingerprint) != 64
        or declared_fingerprint != observed_fingerprint
    ):
        return None, "shared_candidate_overlay_source_fingerprint_mismatch"
    nested_state = state.get("overlay_state")
    if isinstance(nested_state, Mapping):
        runtime_state = deepcopy(dict(nested_state))
        normalized_source = "canonical_nested_account_replay_overlay"
    else:
        # Explicit compatibility path for legacy direct replay artifacts.  The
        # fingerprint above is still checked against the original flat body.
        runtime_state = deepcopy(dict(state))
        normalized_source = str(state.get("source") or "legacy_flat_overlay")
    normalized = {
        **runtime_state,
        "source": normalized_source,
        "source_session_date": source_session_date,
        "source_window_end": source_window_end,
        "source_fingerprint": declared_fingerprint,
        "source_entry_fingerprint": state.get("source_entry_fingerprint"),
        "canonical_structure": (
            "nested_overlay_state_v1"
            if isinstance(nested_state, Mapping)
            else "legacy_flat_compatibility"
        ),
    }
    return normalized, None


def _incomplete_shared_account_evidence(blocker: str) -> dict[str, Any]:
    result = _unavailable_account_replay_evidence()
    result.update(
        {
            "status": "incomplete",
            "blockers": [blocker],
            "candidate_specific": False,
            "session_cap_overrides_applied": False,
            "session_cap_ratio_overrides_applied": False,
            "session_allocation_overrides_applied": False,
            "rolling_cap_block_counts": {},
        }
    )
    return result


def _candidate_specific_shared_account_replay(
    *,
    evidence: Mapping[str, Any] | None,
    session_dates: list[str],
    cap_snapshots: Mapping[str, Mapping[str, Any]],
    eligible_codes: Mapping[str, set[str]],
    shortterm_profile: Mapping[str, Any],
    longterm_profile: Mapping[str, Any],
) -> dict[str, Any]:
    window, blocker = _shared_account_window(evidence, session_dates)
    if window is None:
        return _incomplete_shared_account_evidence(str(blocker))
    replay_input = deepcopy(dict(window["replay_input"]))
    _initial_state, overlay_blocker = _validated_initial_overlay_state(
        window,
        session_dates,
    )
    if overlay_blocker is not None:
        return _incomplete_shared_account_evidence(overlay_blocker)
    replay_sessions = replay_input.get("sessions")
    if not isinstance(replay_sessions, list):
        return _incomplete_shared_account_evidence(
            "shared_candidate_account_sessions_missing"
        )
    allocation_overrides: dict[str, dict[str, float]] = {}
    excluded_pending_order_ids: set[str] = set()
    research_intent_count = 0
    for session in replay_sessions:
        if not isinstance(session, dict):
            return _incomplete_shared_account_evidence(
                "shared_candidate_account_session_invalid"
            )
        session_date = str(session.get("date") or "")
        snapshot = cap_snapshots.get(session_date)
        if snapshot is None:
            return _incomplete_shared_account_evidence(
                "shared_candidate_market_context_missing"
            )
        allocation_overrides[session_date] = {
            "target_exposure_ratio": float(snapshot["target_exposure_ratio"]),
            "ceiling_ratio": float(snapshot["ceiling_ratio"]),
            "daily_hard_buy_ratio": float(snapshot["daily_hard_buy_ratio"]),
            "rolling_5_buy_ratio": float(snapshot["rolling_5_buy_ratio"]),
            "rolling_20_buy_ratio": float(snapshot["rolling_20_buy_ratio"]),
            "ramp_sessions": float(snapshot["ramp_sessions"]),
        }
        allowed = eligible_codes.get(session_date, set())
        raw_templates = session.pop("research_candidate_templates", None)
        if not isinstance(raw_templates, Mapping) and len(replay_sessions) == 1:
            raw_templates = window.get("candidate_order_templates")
        research_intents: list[dict[str, Any]] = []
        if isinstance(raw_templates, Mapping):
            for lane, lane_profile in (
                ("shortterm", shortterm_profile),
                ("longterm", longterm_profile),
            ):
                lane_rows = raw_templates.get(lane)
                if not isinstance(lane_rows, list):
                    continue
                for index, candidate in enumerate(lane_rows):
                    if not isinstance(candidate, Mapping):
                        continue
                    code = str(candidate.get("code") or "")
                    template = candidate.get("order_template")
                    if (
                        code not in allowed
                        or not isinstance(template, Mapping)
                        or template.get("replay_eligible") is not True
                        or str(template.get("action") or "").upper()
                        != "RESEARCH_BUY_INTENT"
                        or template.get("hypothetical") is not True
                        or template.get("broker_order") is not False
                    ):
                        continue
                    if lane == "shortterm":
                        stop_pct = float(
                            lane_profile.get("research_stop_loss_pct") or 7.0
                        )
                        target_1_r = max(
                            1.0,
                            float(lane_profile.get("minimum_risk_reward") or 1.5),
                        )
                        target_2_r = target_1_r + 1.0
                        trailing_pct = float(
                            lane_profile.get("research_trailing_stop_pct") or 7.0
                        )
                        max_holding = int(
                            lane_profile.get("maximum_holding_sessions") or 10
                        )
                    else:
                        stop_pct = float(
                            lane_profile.get("research_stop_loss_pct") or 12.0
                        )
                        target_1_r = float(
                            lane_profile.get("research_target_1_r_multiple")
                            or 1.5
                        )
                        target_2_r = float(
                            lane_profile.get("research_target_2_r_multiple")
                            or 2.5
                        )
                        trailing_pct = float(
                            lane_profile.get("research_trailing_stop_pct") or 10.0
                        )
                        max_holding = int(
                            lane_profile.get("maximum_holding_sessions") or 120
                        )
                    research_intents.append(
                        {
                            "intent_id": f"research:{session_date}:{lane}:{code}",
                            "code": code,
                            "lane": lane,
                            "action": "RESEARCH_BUY_INTENT",
                            "hypothetical": True,
                            "broker_order": False,
                            "priority": int(candidate.get("rank") or index),
                            "entry_max": template.get("entry_max"),
                            "stop_loss": template.get("stop_loss"),
                            "stop_loss_pct": stop_pct,
                            "target_1_r_multiple": target_1_r,
                            "target_2_r_multiple": target_2_r,
                            "trailing_stop_pct": trailing_pct,
                            "max_holding_sessions": max_holding,
                        }
                    )
        session["research_intents"] = research_intents
        research_intent_count += len(research_intents)
        orders = session.get("buy_orders")
        if not isinstance(orders, list):
            return _incomplete_shared_account_evidence(
                "shared_candidate_account_buy_orders_missing"
            )
        retained_orders = [
            order
            for order in orders
            if isinstance(order, Mapping)
            and str(order.get("code") or "") in allowed
        ]
        excluded_pending_order_ids.update(
            str(order.get("order_id") or "")
            for order in orders
            if isinstance(order, Mapping)
            and str(order.get("code") or "") not in allowed
            and str(order.get("status") or "filled").lower() == "pending"
            and str(order.get("order_id") or "")
        )
        session["buy_orders"] = retained_orders
    excluded_pending_update_count = 0
    for session in replay_sessions:
        updates = session.get("pending_updates", [])
        if not isinstance(updates, list):
            return _incomplete_shared_account_evidence(
                "shared_candidate_account_pending_updates_invalid"
            )
        retained_updates = [
            update
            for update in updates
            if not (
                isinstance(update, Mapping)
                and str(update.get("order_id") or "")
                in excluded_pending_order_ids
            )
        ]
        excluded_pending_update_count += len(updates) - len(retained_updates)
        session["pending_updates"] = retained_updates
    policy = replay_input.get("policy")
    if not isinstance(policy, Mapping):
        return _incomplete_shared_account_evidence(
            "shared_candidate_account_policy_missing"
        )
    replay_input["policy"] = dict(policy)
    shortterm_max_positions = int(
        _number(
            shortterm_profile.get("maximum_positions"),
            policy.get("shortterm_max_positions") or policy.get("max_positions") or 1,
        )
    )
    longterm_max_positions = int(
        _number(
            longterm_profile.get("maximum_positions"),
            policy.get("longterm_max_positions") or 1,
        )
    )
    candidate_max_positions = shortterm_max_positions + longterm_max_positions
    if shortterm_max_positions <= 0 or longterm_max_positions <= 0:
        return _incomplete_shared_account_evidence(
            "shared_candidate_max_positions_invalid"
        )
    replay_input["policy"]["max_positions"] = candidate_max_positions
    replay_input["policy"]["shortterm_max_positions"] = shortterm_max_positions
    replay_input["policy"]["longterm_max_positions"] = longterm_max_positions
    replay_input.pop("session_cap_ratio_overrides", None)
    replay_input["session_allocation_overrides"] = allocation_overrides
    result = _account_replay_evidence(
        {
            "replay_input": replay_input,
            "candidate_specific": True,
        }
    )
    result["excluded_pending_order_count"] = len(excluded_pending_order_ids)
    result["excluded_pending_update_count"] = excluded_pending_update_count
    result["research_candidate_intent_count"] = research_intent_count
    return result


def evaluate_shared_deployment_profile(
    observations: list[dict[str, Any]],
    profile: dict[str, Any],
    *,
    shortterm_profile: dict[str, Any],
    longterm_profile: dict[str, Any],
    account_replay_evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Replay shared parameters sequentially and score the combined account."""

    allocation = normalize_allocation_parameters(profile.get("allocation_parameters"))
    from domains.risk.premarket_parameter_policy import (
        load_premarket_parameter_config,
        normalize_daily_overlay_parameters,
    )

    overlay = normalize_daily_overlay_parameters(profile.get("daily_overlay_parameters"))
    daily_buy_limits = load_premarket_parameter_config()["daily_overlay"]["daily_buy_limits"]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in observations:
        session = str(row.get("session") or row.get("date") or "")
        if session:
            grouped[session].append(row)
    session_dates = sorted(grouped)
    account_window, _account_window_blocker = _shared_account_window(
        account_replay_evidence,
        session_dates,
    )
    initial_overlay_state, initial_overlay_blocker = (
        _validated_initial_overlay_state(account_window, session_dates)
        if isinstance(account_window, Mapping)
        else (None, _account_window_blocker)
    )
    initial_short_candidate = (
        initial_overlay_state.get("shortterm")
        if isinstance(initial_overlay_state, Mapping)
        else None
    )
    initial_long_candidate = (
        initial_overlay_state.get("longterm")
        if isinstance(initial_overlay_state, Mapping)
        else None
    )
    required_long_fields = list(overlay["longterm"]["entry_score"]["fields"])
    initial_state_ready = bool(
        isinstance(initial_overlay_state, Mapping)
        and str(initial_overlay_state.get("source") or "")
        and initial_overlay_state.get("smoothed_market_strength") is not None
        and isinstance(initial_short_candidate, Mapping)
        and all(
            initial_short_candidate.get(field) is not None
            for field in (
                "minimum_total_score",
                "maximum_new_buys_per_day",
                "maximum_new_buys_per_cycle",
            )
        )
        and isinstance(initial_long_candidate, Mapping)
        and all(initial_long_candidate.get(field) is not None for field in required_long_fields)
    )
    ema_sessions = int(
        load_premarket_parameter_config()["allocation"]["stability"][
            "market_strength_ema_sessions"
        ]
    )
    alpha = 2.0 / (max(1, ema_sessions) + 1.0)
    previous_smoothed = (
        _number(initial_overlay_state.get("smoothed_market_strength"))
        if initial_state_ready
        else None
    )
    initial_short_state = (
        initial_overlay_state.get("shortterm")
        if initial_state_ready
        and isinstance(initial_overlay_state.get("shortterm"), Mapping)
        else {}
    )
    previous_short_score = _number(
        initial_short_state.get("minimum_total_score"),
        float(shortterm_profile.get("minimum_total_score") or 55.0),
    )
    previous_day_count = int(
        _number(
            initial_short_state.get("maximum_new_buys_per_day"),
            int(daily_buy_limits["neutral"]),
        )
    )
    previous_cycle_count = int(
        _number(
            initial_short_state.get("maximum_new_buys_per_cycle"),
            int(shortterm_profile.get("maximum_new_buys_per_cycle") or 0),
        )
    )
    initial_long_state = (
        initial_overlay_state.get("longterm")
        if initial_state_ready
        and isinstance(initial_overlay_state.get("longterm"), Mapping)
        else {}
    )
    previous_long = {
        field: _number(initial_long_state.get(field), float(longterm_profile[field]))
        for field in overlay["longterm"]["entry_score"]["fields"]
        if field in longterm_profile
    }
    raw_snapshots: list[dict[str, Any]] = []
    cap_snapshots: dict[str, dict[str, Any]] = {}
    eligible_codes: dict[str, set[str]] = {}
    short_results: list[dict[str, Any]] = []
    long_results: list[dict[str, Any]] = []
    state_trace: list[dict[str, Any]] = []

    for session_date in session_dates:
        rows = grouped[session_date]
        representative = rows[0]
        raw_snapshot = _profile_allocation_snapshot(
            representative,
            {"allocation_parameters": allocation},
            lane="shortterm",
        )
        raw_strength = (
            float(raw_snapshot["market_strength"])
            if raw_snapshot is not None
            else 50.0
        )
        smoothed = (
            raw_strength
            if previous_smoothed is None
            else previous_smoothed + alpha * (raw_strength - previous_smoothed)
        )
        strength = min(raw_strength, smoothed)
        previous_smoothed = smoothed
        if raw_snapshot is not None:
            raw_snapshots.append(raw_snapshot)
        cap_snapshot = _profile_allocation_snapshot(
            representative,
            {"allocation_parameters": allocation},
            lane="shortterm",
            market_strength_override=strength,
            defer_exposure_to_account_ledger=True,
        )
        if cap_snapshot is not None:
            cap_snapshots[session_date] = cap_snapshot

        effective_short = deepcopy(shortterm_profile)
        effective_long = deepcopy(longterm_profile)
        for target in (effective_short, effective_long):
            target["allocation_parameters"] = deepcopy(allocation)
            target["daily_overlay_parameters"] = deepcopy(overlay)

        score_parameters = overlay["shortterm"]["minimum_total_score"]
        score_anchor = float(shortterm_profile.get("minimum_total_score") or 55.0)
        score_target = _overlay_score_target(
            score_anchor,
            strength,
            float(score_parameters["neutral_market_strength"]),
            float(score_parameters["maximum_anchor_deviation"]),
        )
        score_target = max(
            max(float(score_parameters["absolute_min"]), score_anchor - float(score_parameters["maximum_anchor_deviation"])),
            min(
                min(float(score_parameters["absolute_max"]), score_anchor + float(score_parameters["maximum_anchor_deviation"])),
                score_target,
            ),
        )
        effective_score = (
            score_target
            if score_target >= score_anchor
            else max(
                score_target,
                previous_short_score
                - float(score_parameters["maximum_daily_relaxation"]),
            )
        )
        effective_short["minimum_total_score"] = effective_score
        previous_short_score = effective_score

        buy_parameters = overlay["shortterm"]["new_buy_count"]
        zero_strength = float(buy_parameters["zero_count_market_strength"])
        anchor_strength = float(buy_parameters["anchor_market_strength"])
        maximum_multiplier = float(buy_parameters["maximum_multiplier"])
        target_day, target_cycle = shortterm_buy_count_limits(
            market_strength=strength,
            neutral_market_strength=zero_strength,
            strong_market_strength=anchor_strength,
            maximum_multiplier=maximum_multiplier,
            maximum_positions=int(shortterm_profile.get("maximum_positions") or 0),
            base_daily_limit=int(
                shortterm_profile.get("maximum_new_buys_per_day") or 0
            ),
            base_cycle_limit=int(
                shortterm_profile.get("maximum_new_buys_per_cycle") or 0
            ),
            daily_buy_limits=daily_buy_limits,
        )
        daily_increase = int(buy_parameters["maximum_daily_increase"])
        effective_day = (
            min(target_day, previous_day_count + daily_increase)
            if target_day > previous_day_count
            else target_day
        )
        effective_cycle = (
            min(target_cycle, previous_cycle_count + daily_increase)
            if target_cycle > previous_cycle_count
            else target_cycle
        )
        effective_cycle = min(effective_day, effective_cycle)
        effective_short["maximum_new_buys_per_day"] = effective_day
        effective_short["maximum_new_buys_per_cycle"] = effective_cycle
        previous_day_count = effective_day
        previous_cycle_count = effective_cycle

        long_parameters = overlay["longterm"]["entry_score"]
        for field in long_parameters["fields"]:
            if field not in effective_long:
                continue
            anchor = float(longterm_profile[field])
            target = _overlay_score_target(
                anchor,
                strength,
                float(long_parameters["neutral_market_strength"]),
                float(long_parameters["maximum_anchor_deviation"]),
            )
            effective = (
                target
                if target >= anchor
                else max(
                    target,
                    previous_long.get(field, anchor)
                    - float(long_parameters["maximum_daily_relaxation"]),
                )
            )
            effective_long[field] = effective
            previous_long[field] = effective
        effective_long["add_score"] = max(
            float(effective_long["add_score"]),
            float(longterm_profile["hold_score"]),
        )
        for field in overlay["longterm"]["protected_fields"]:
            effective_long[field] = longterm_profile[field]

        short_rows = [
            row for row in rows
            if str(row.get("_deployment_lane") or "") == "shortterm"
        ]
        long_rows = [
            row for row in rows
            if str(row.get("_deployment_lane") or "") == "longterm"
        ]
        short_result = evaluate_shortterm_profile(short_rows, effective_short)
        long_result = evaluate_longterm_profile(long_rows, effective_long)
        short_results.append(short_result)
        long_results.append(long_result)
        eligible_codes[session_date] = {
            *[str(code) for code in short_result.get("selected_codes") or []],
            *[str(code) for code in long_result.get("selected_codes") or []],
        }
        state_trace.append(
            {
                "session": session_date,
                "raw_market_strength": round(raw_strength, 6),
                "smoothed_market_strength": round(smoothed, 6),
                "effective_market_strength": round(strength, 6),
                "shortterm_minimum_total_score": round(effective_score, 6),
                "shortterm_maximum_new_buys_per_day": effective_day,
                "longterm_entry_scores": deepcopy(previous_long),
            }
        )

    short_result = {
        "trade_count": sum(int(item.get("trade_count") or 0) for item in short_results),
        "selected_codes": [
            code for item in short_results for code in list(item.get("selected_codes") or [])
        ],
        "objective": round(mean([float(item.get("objective") or 0.0) for item in short_results]), 6) if short_results else -1e12,
        "max_drawdown_pct": min([float(item.get("max_drawdown_pct") or 0.0) for item in short_results], default=0.0),
        "target_tracking_error": round(mean([float(item.get("target_tracking_error") or 0.0) for item in short_results]), 6) if short_results else 0.0,
    }
    long_result = {
        "candidate_count": sum(int(item.get("candidate_count") or 0) for item in long_results),
        "minimum_horizon_evidence_count": sum(int(item.get("minimum_horizon_evidence_count") or 0) for item in long_results),
        "selected_codes": [
            code for item in long_results for code in list(item.get("selected_codes") or [])
        ],
        "objective": round(mean([float(item.get("objective") or 0.0) for item in long_results]), 6) if long_results else -1e12,
        "turnover_ratio": round(mean([float(item.get("turnover_ratio") or 0.0) for item in long_results]), 6) if long_results else 0.0,
        "target_tracking_error": round(mean([float(item.get("target_tracking_error") or 0.0) for item in long_results]), 6) if long_results else 0.0,
    }
    account = _candidate_specific_shared_account_replay(
        evidence=account_replay_evidence,
        session_dates=session_dates,
        cap_snapshots=cap_snapshots,
        eligible_codes=eligible_codes,
        shortterm_profile=shortterm_profile,
        longterm_profile=longterm_profile,
    )
    account_complete = bool(
        account.get("completeness") is True
        and account.get("candidate_specific") is True
        and account.get("session_cap_overrides_applied") is True
        and account.get("session_allocation_overrides_applied") is True
    )
    objective = (
        round(
            float(account.get("net_return_pct") or 0.0)
            - abs(float(account.get("max_drawdown_pct") or 0.0)) * 1.0,
            6,
        )
        if account_complete
        else -1e12
    )
    minimum_evidence = min(
        int(short_result["trade_count"]),
        int(long_result["minimum_horizon_evidence_count"]),
    )
    weight_evidence = _market_strength_weight_evidence(raw_snapshots)
    exact_shortterm_profile = deepcopy(shortterm_profile)
    exact_longterm_profile = deepcopy(longterm_profile)
    for exact_profile in (exact_shortterm_profile, exact_longterm_profile):
        exact_profile["allocation_parameters"] = deepcopy(allocation)
        exact_profile["daily_overlay_parameters"] = deepcopy(overlay)
    exact_lane_fingerprints = {
        "shortterm": _profile_fingerprint(exact_shortterm_profile),
        "longterm": _profile_fingerprint(exact_longterm_profile),
    }
    exact_deployment_fingerprint = _profile_fingerprint(
        {
            "shortterm_profile_fingerprint": exact_lane_fingerprints[
                "shortterm"
            ],
            "longterm_profile_fingerprint": exact_lane_fingerprints[
                "longterm"
            ],
            "shared_profile_fingerprint": _profile_fingerprint(profile),
        }
    )
    return {
        "profile_id": str(profile.get("profile_id") or "unnamed"),
        "objective": objective,
        "trade_level_objective": round(
            mean([short_result["objective"], long_result["objective"]]), 6
        ),
        "account_objective": {
            "status": "applied" if account_complete else "blocked_incomplete_evidence",
            "value": objective if account_complete else None,
        },
        "trade_count": minimum_evidence,
        "minimum_horizon_evidence_count": minimum_evidence,
        "max_drawdown_pct": account.get("max_drawdown_pct") if account_complete else 0.0,
        "turnover_ratio": float(long_result.get("turnover_ratio") or 0.0),
        "target_tracking_error": round(
            mean([float(short_result["target_tracking_error"]), float(long_result["target_tracking_error"])]),
            6,
        ),
        "average_market_strength": round(mean([row["effective_market_strength"] for row in state_trace]), 6) if state_trace else 50.0,
        "market_strength_weight_evidence": weight_evidence,
        "exact_deployment_profile_fingerprint": exact_deployment_fingerprint,
        "exact_lane_profile_fingerprints": exact_lane_fingerprints,
        "shared_profile_fingerprint": _profile_fingerprint(profile),
        "overlay_state_replay": {
            "status": (
                "sequential_runtime_equivalent"
                if state_trace and initial_state_ready
                else "initial_state_missing"
                if state_trace
                else "untested"
            ),
            "initial_state_source": (
                str(initial_overlay_state.get("source"))
                if initial_state_ready
                else None
            ),
            "initial_state_blocker": (
                initial_overlay_blocker if not initial_state_ready else None
            ),
            "ema_sessions": ema_sessions,
            "sessions": state_trace,
        },
        "rolling_cap_evidence": {
            "status": "candidate_specific_account_replay" if account_complete else "untested",
            "session_count": len(cap_snapshots),
            "block_counts": deepcopy(account.get("rolling_cap_block_counts") or {}),
            "session_caps": deepcopy(
                account.get("session_committed_buy_caps") or []
            ),
        },
        "shortterm": short_result,
        "longterm": long_result,
        "account_replay_evidence": account,
    }
