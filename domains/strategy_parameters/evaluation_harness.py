from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from copy import deepcopy
from statistics import mean, pstdev
from typing import Any, Callable, Iterable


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


def _short_component_scores(
    row: dict[str, Any],
    profile: dict[str, Any],
) -> tuple[float, float, float]:
    rs_score = _number(row.get("rs_score"))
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

    result = compute_anomaly_risk_score(
        short_trade_ratio=row.get("short_trade_ratio"),
        short_trade_ratio_5d=row.get("short_trade_ratio_5d"),
        short_trade_ratio_20d=row.get("short_trade_ratio_20d"),
        loan_change_5d_pct=row.get("loan_change_5d_pct"),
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


def evaluate_shortterm_profile(
    observations: list[dict[str, Any]],
    profile: dict[str, Any],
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
        daily_limit = min(
            top_k,
            maximum_new_buys_per_day,
            capacity,
        )
        cycle_counts: Counter[str] = Counter()
        accepted = 0
        for total_score, row in candidates:
            if accepted >= daily_limit:
                break
            cycle = str(row.get("cycle") or "session")
            if cycle_counts[cycle] >= maximum_new_buys_per_cycle:
                continue
            cycle_counts[cycle] += 1
            accepted += 1
            selected.append(
                {
                    **row,
                    "computed_total_score": total_score,
                    "net_return_pct": _number(row.get("future_return_pct")) - cost_pct,
                }
            )
        representative = grouped[session][0]
        if (
            representative.get("actual_exposure_ratio") is not None
            and representative.get("target_exposure_ratio") is not None
        ):
            exposure_errors.append(
                abs(
                    _number(representative.get("actual_exposure_ratio"))
                    - _number(representative.get("target_exposure_ratio"))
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
        "outcome_evidence": _shortterm_outcome_evidence(observations),
        "limits": {
            "top_k": top_k,
            "maximum_positions": maximum_positions,
            "maximum_new_buys_per_day": maximum_new_buys_per_day,
            "maximum_new_buys_per_cycle": maximum_new_buys_per_cycle,
            "wait_now_tolerance_pct": wait_tolerance,
        },
    }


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
        for score, row in candidates:
            if len(selected) >= maximum_positions:
                break
            if not rebalance_due and not bool(row.get("held")):
                continue
            sector = str(row.get("sector") or row.get("group_key") or "UNKNOWN")
            if sector_counts[sector] >= sector_limit:
                continue
            sector_counts[sector] += 1
            selected.append((score, row))
        memberships.append({str(row.get("code") or "") for _, row in selected})
        selected_scores.extend(float(score) for score, _row in selected)
        effective_exposure = min(
            1.0,
            len(selected) * maximum_single_position_ratio,
        )
        if representative.get("target_exposure_ratio") is not None:
            exposure_errors.append(
                abs(
                    effective_exposure
                    - _number(representative.get("target_exposure_ratio"))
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
        "action_counts": dict(action_counts),
        "selected_total_scores": selected_scores,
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
    folds = build_walk_forward_folds(
        sessions,
        training_sessions=training_sessions,
        validation_sessions=validation_sessions,
        test_sessions=test_sessions,
    )
    results: list[dict[str, Any]] = []
    selected_ids: Counter[str] = Counter()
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
            evidence_count = _result_evidence_count(validation_result)
            if evidence_count < minimum_evidence_count:
                continue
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
    test_objectives = [
        _number(row.get("test", {}).get("objective"))
        for row in evaluated
    ]
    status = (
        "validated"
        if len(evaluated) >= max(1, int(minimum_folds))
        else "needs_evidence"
    )
    selected_profile_id = (
        selected_ids.most_common(1)[0][0]
        if selected_ids and status == "validated"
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
    if consensus_profile is not None:
        for fold_result in evaluated:
            consensus_test_rows = _rows_for_sessions(
                observations,
                set(fold_result.get("sessions", {}).get("test") or []),
            )
            consensus_test = evaluator(consensus_test_rows, consensus_profile)
            consensus_evidence_count = _result_evidence_count(consensus_test)
            fold_result["consensus_test"] = consensus_test
            fold_result["consensus_test_evidence_count"] = consensus_evidence_count
            fold_result["consensus_test_eligible"] = bool(
                consensus_evidence_count >= minimum_evidence_count
            )
            fold_result["consensus_paired_test_objective_delta"] = round(
                _number(consensus_test.get("objective"))
                - _number((fold_result.get("baseline_test") or {}).get("objective")),
                6,
            )
    consensus_test_objectives = [
        _number(row.get("consensus_test", {}).get("objective"))
        for row in evaluated
        if isinstance(row.get("consensus_test"), dict)
    ]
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
        "out_of_sample_metrics_profile": "consensus_profile",
        "selected_profile_counts": dict(selected_ids),
        "folds": results,
    }


def evaluate_combined_metrics(
    shortterm_result: dict[str, Any],
    longterm_result: dict[str, Any],
    *,
    shortterm_weight: float = 0.5,
) -> dict[str, Any]:
    short_weight = max(0.0, min(1.0, float(shortterm_weight)))
    long_weight = 1.0 - short_weight
    short_objective = _number(shortterm_result.get("objective"))
    long_objective = _number(longterm_result.get("objective"))
    return {
        "combined_objective": round(
            short_objective * short_weight + long_objective * long_weight,
            6,
        ),
        "shortterm_weight": round(short_weight, 6),
        "longterm_weight": round(long_weight, 6),
        "shortterm_objective": short_objective,
        "longterm_objective": long_objective,
        "verdict": (
            "usable_for_profile_comparison"
            if shortterm_result and longterm_result
            else "needs_evidence"
        ),
    }
