from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Mapping, Sequence

from domains.anomaly.scoring_policy import (
    compute_anomaly_risk_penalty,
    compute_anomaly_risk_score,
    normalize_anomaly_risk_weights,
    normalize_anomaly_score_parameters,
)
from domains.recommendation.shortterm_feature_tape_set import (
    iter_feature_tape_set_rows,
    read_feature_tape_set_manifest,
)
from domains.recommendation.simulation_service import (
    _OpenTrade,
    _ScoreConfig,
    _SignalCandidate,
    _SymbolMeta,
    _Trade,
    _close_trade,
    _normalize_min_total_score,
    _normalize_top_n,
    _resolve_score_config,
    _simulation_entry_score,
)
from domains.strategy_parameters.evaluation_harness import (
    _objective,
    _public_shortterm_query_from_profile,
)
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from domains.rs.daily_lead_lag_score import DAILY_LEAD_LAG_SCORE_VERSION
from shared.testing.strategy_replay import ReplayRow
from shared.analysis.chart_factors import SCORE_MODEL_VERSION
from domains.recommendation.simulation_service import SHORTTERM_SIMULATION_LOGIC_VERSION


EVALUATOR_CONTRACT = "partitioned_global_single_portfolio_v1"
MAX_PROFILE_BATCH_SIZE = 7
SUPPORTED_WINDOW_SESSIONS = frozenset({21, 63, 126, 252})
_ACTIONABLE_SETUPS = frozenset({"pullback", "breakout", "rebound"})


@dataclass
class _LifecycleState:
    trades: list[_Trade] = field(default_factory=list)
    active: dict[str, _OpenTrade] = field(default_factory=dict)
    pending_entries: dict[str, _SignalCandidate] = field(default_factory=dict)
    pending_exits: set[str] = field(default_factory=set)


@dataclass
class _ProfileState:
    profile: dict[str, Any]
    query: dict[str, Any]
    score_config: _ScoreConfig
    top_n: int
    minimum_score: float
    anomaly_weights: dict[str, float]
    anomaly_parameters: dict[str, Any]
    anomaly_scoring_version: str
    lifecycle: _LifecycleState = field(default_factory=_LifecycleState)


def _replay_row(row: Mapping[str, Any]) -> ReplayRow:
    if row.get("rs_gap") is not None or row.get("similarity") is not None:
        raise ValueError("daily lead/lag tape cannot contain legacy RS components")
    return ReplayRow(
        date=str(row["session"]),
        close=float(row["close"]),
        signal_state="",
        pattern_name="",
        trade_setup=str(row.get("trade_setup") or "none"),
        trade_side=str(row.get("trade_side") or ""),
        execution_status="",
        total_score=row.get("total_score"),
        pattern_score=float(row.get("pattern_score") or 0.0),
        bullish_score=0.0,
        bearish_score=0.0,
        breakdown_score=0.0,
        rs_score=row.get("rs_score"),
        rs_gap=row.get("rs_gap"),
        similarity=row.get("similarity"),
        quality_score=row.get("quality_score"),
        lead_lag_score=row.get("lead_lag_score"),
        lead_lag_status=row.get("lead_lag_status"),
        chart_type_score=row.get("chart_type_score"),
        trend_structure_score=row.get("trend_structure_score"),
        score_model_version=row.get("score_model_version"),
        gap20=row.get("gap20"),
        gap60=row.get("gap60"),
        atr=row.get("atr"),
        vol_ratio=row.get("vol_ratio"),
        stop_loss=row.get("stop_loss"),
        target_1=row.get("target_1"),
        open=float(row["open"]),
        high=float(row["high"]),
        low=float(row["low"]),
    )


def _anomaly_penalty(row: Mapping[str, Any], state: _ProfileState) -> float:
    if str(row.get("anomaly_availability_status") or "") == "unavailable":
        return 0.0
    integrated = compute_anomaly_risk_score(
        short_trade_ratio=row.get("short_trade_ratio"),
        short_trade_ratio_5d=row.get("short_trade_ratio_5d"),
        short_trade_ratio_20d=row.get("short_trade_ratio_20d"),
        short_trade_value_ratio=row.get("short_trade_value_ratio"),
        short_trade_value_40d_multiple=row.get("short_trade_value_40d_multiple"),
        loan_change_5d_pct=row.get("loan_change_5d_pct"),
        risk_policy_version=state.anomaly_scoring_version,
        parameters=state.anomaly_parameters,
    )
    return float(
        compute_anomaly_risk_penalty(
            anomaly_risk_score=integrated.get("anomaly_risk_score"),
            weights=state.anomaly_weights,
            horizon="shortterm",
        )
    )


def _selected_for_session(
    rows: Sequence[Mapping[str, Any]],
    *,
    state: _ProfileState,
    symbols: Mapping[str, _SymbolMeta],
) -> tuple[dict[str, _SignalCandidate], int]:
    candidates: list[_SignalCandidate] = []
    for raw in rows:
        code = str(raw["code"])
        meta = symbols.get(code)
        if (
            meta is None
            or str(raw.get("trade_side") or "") != "long"
            or str(raw.get("trade_setup") or "") not in _ACTIONABLE_SETUPS
            or raw.get("chart_type_score") is None or raw.get("trend_structure_score") is None
        ):
            continue
        replay = _replay_row(raw)
        score = round(
            _simulation_entry_score(replay, meta, state.score_config)
            - _anomaly_penalty(raw, state),
            4,
        )
        if score < state.minimum_score:
            continue
        candidates.append(
            _SignalCandidate(
                code=code,
                name=meta.name,
                group_key=meta.group_key,
                date=replay.date,
                entry_score=score,
                trade_setup=replay.trade_setup,
                close=replay.close,
                high=float(replay.high if replay.high is not None else replay.close),
                low=float(replay.low if replay.low is not None else replay.close),
                stop_loss=replay.stop_loss,
                target_1=replay.target_1,
            )
        )
    ranked = sorted(candidates, key=lambda item: (-item.entry_score, item.code))[
        : state.top_n
    ]
    return {item.code: item for item in ranked}, len(candidates)


def _advance_lifecycle(
    state: _LifecycleState,
    *,
    session: str,
    session_index: int,
    rows: Mapping[str, ReplayRow],
    selected: Mapping[str, _SignalCandidate],
) -> None:
    for code in sorted(tuple(state.pending_exits)):
        existing = state.active.get(code)
        row = rows.get(code)
        if existing is None:
            state.pending_exits.discard(code)
            continue
        if row is None:
            continue
        state.trades.append(
            _close_trade(
                model="recommendation_lifecycle",
                open_trade=state.active.pop(code),
                exit_date=session,
                exit_index=session_index,
                exit_price=float(row.open if row.open is not None else row.close),
                exit_reason="signal_clear",
            )
        )
        state.pending_exits.discard(code)

    entries_today = state.pending_entries
    state.pending_entries = {}
    for code, candidate in entries_today.items():
        if code in state.active:
            continue
        row = rows.get(code)
        if row is None or row.open is None or float(row.open) <= 0.0:
            state.pending_entries[code] = candidate
            continue
        state.active[code] = _OpenTrade(
            code=candidate.code,
            name=candidate.name,
            group_key=candidate.group_key,
            setup=candidate.trade_setup,
            signal_date=candidate.date,
            entry_date=session,
            entry_index=session_index,
            entry_price=float(row.open),
            entry_score=float(candidate.entry_score),
            stop_loss=candidate.stop_loss,
            target_1=candidate.target_1,
        )

    selected_codes = set(selected)
    state.pending_exits.update(code for code in state.active if code not in selected_codes)
    for code, candidate in selected.items():
        if code not in state.active:
            state.pending_entries[code] = candidate


def _finalize_lifecycle(
    state: _LifecycleState,
    *,
    session: str,
    session_index: int,
    rows: Mapping[str, ReplayRow],
) -> None:
    for code in sorted(tuple(state.active)):
        row = rows.get(code)
        if row is None:
            continue
        state.trades.append(
            _close_trade(
                model="recommendation_lifecycle",
                open_trade=state.active.pop(code),
                exit_date=session,
                exit_index=session_index,
                exit_price=float(row.close),
                exit_reason="window_end",
            )
        )


def _group_rows(
    rows: Iterable[dict[str, Any]],
) -> Iterable[tuple[str, list[dict[str, Any]]]]:
    current_session = ""
    current: list[dict[str, Any]] = []
    for row in rows:
        session = str(row.get("session") or "")
        if current_session and session != current_session:
            yield current_session, current
            current = []
        current_session = session
        current.append(row)
    if current:
        yield current_session, current


def _profile_state(
    profile: Mapping[str, Any],
    *,
    anomaly_scoring_version: str,
) -> _ProfileState:
    resolved = dict(profile)
    query = _public_shortterm_query_from_profile(resolved)
    return _ProfileState(
        profile=resolved,
        query=query,
        score_config=_resolve_score_config(
            score_preset=str(query["score_preset"]),
            main_weights=dict(query["score_weights"]),
            quality_weights=dict(query["quality_weights"]),
            rs_score_parameters=dict(query["rs_score_parameters"]),
        ),
        top_n=_normalize_top_n(int(query["top_n"])),
        minimum_score=_normalize_min_total_score(float(query["min_total_score"])),
        anomaly_weights=normalize_anomaly_risk_weights(
            dict(query["anomaly_risk_weights"])
        ),
        anomaly_parameters=normalize_anomaly_score_parameters(
            dict(query["anomaly_score_parameters"])
        ),
        anomaly_scoring_version=str(anomaly_scoring_version),
    )


def _trade_payload(trade: _Trade) -> dict[str, Any]:
    return {
        "model": trade.model,
        "code": trade.code,
        "name": trade.name,
        "group_key": trade.group_key,
        "setup": trade.setup,
        "signal_date": trade.signal_date,
        "entry_date": trade.entry_date,
        "exit_date": trade.exit_date,
        "entry_price": trade.entry_price,
        "exit_price": trade.exit_price,
        "return_pct": trade.return_pct,
        "hold_days": trade.hold_days,
        "exit_reason": trade.exit_reason,
        "entry_score": trade.entry_score,
    }


def _median_hold_days(trades: Sequence[_Trade]) -> int:
    return int(median([trade.hold_days for trade in trades])) if trades else 0


def _profile_float(profile: Mapping[str, Any], key: str, default: float) -> float:
    value = profile.get(key)
    return float(default if value is None else value)


def _results_from_second_pass(
    *,
    states: Sequence[_ProfileState],
    scoped_sessions: Sequence[str],
    rows_by_session: Iterable[tuple[str, list[dict[str, Any]]]],
) -> list[dict[str, Any]]:
    session_indexes = {value: index for index, value in enumerate(scoped_sessions)}
    relevant_codes = {
        trade.code for state in states for trade in state.lifecycle.trades
    }
    previous_closes: dict[str, float] = {}
    accumulators: list[dict[str, Any]] = []
    for state in states:
        trades = state.lifecycle.trades
        starts: dict[int, list[_Trade]] = {}
        ends: dict[int, list[_Trade]] = {}
        for trade in trades:
            starts.setdefault(trade.entry_index, []).append(trade)
            ends.setdefault(trade.exit_index, []).append(trade)
        accumulators.append(
            {
                "active": [],
                "starts": starts,
                "ends": ends,
                "gross_equity": 1.0,
                "gross_peak": 1.0,
                "gross_mdd": 0.0,
                "gross_curve": [],
                "net_equity": 1.0,
                "net_peak": 1.0,
                "net_mdd": 0.0,
                "net_curve": [],
            }
        )

    for session, raw_rows in rows_by_session:
        date_index = session_indexes.get(session)
        if date_index is None:
            continue
        rows = {
            str(row["code"]): _replay_row(row)
            for row in raw_rows
            if str(row["code"]) in relevant_codes
        }
        for state, accumulator in zip(states, accumulators):
            active: list[_Trade] = accumulator["active"]
            active.extend(accumulator["starts"].get(date_index, []))
            gross_returns: list[float] = []
            net_returns: list[float] = []
            leg_cost = max(
                0.0,
                _profile_float(state.profile, "round_trip_cost_bps", 40.0),
            ) / 20_000.0
            for trade in active:
                row = rows.get(trade.code)
                if row is None:
                    continue
                start = (
                    float(trade.entry_price)
                    if date_index == trade.entry_index
                    else previous_closes.get(trade.code)
                )
                if start is None or start <= 0.0:
                    continue
                end = (
                    float(trade.exit_price)
                    if date_index == trade.exit_index
                    else float(row.close)
                )
                gross_factor = end / start
                net_factor = gross_factor
                if date_index == trade.entry_index:
                    net_factor *= 1.0 - leg_cost
                if date_index == trade.exit_index:
                    net_factor *= 1.0 - leg_cost
                gross_returns.append(gross_factor - 1.0)
                net_returns.append(net_factor - 1.0)
            gross_daily = (
                sum(gross_returns) / len(gross_returns) if gross_returns else 0.0
            )
            net_daily = sum(net_returns) / len(net_returns) if net_returns else 0.0
            for prefix, daily, digits in (
                ("gross", gross_daily, 4),
                ("net", net_daily, 6),
            ):
                equity_key = f"{prefix}_equity"
                peak_key = f"{prefix}_peak"
                mdd_key = f"{prefix}_mdd"
                accumulator[equity_key] *= 1.0 + daily
                accumulator[peak_key] = max(
                    accumulator[peak_key], accumulator[equity_key]
                )
                drawdown = (
                    accumulator[equity_key] / accumulator[peak_key] - 1.0
                ) * 100.0
                accumulator[mdd_key] = min(accumulator[mdd_key], drawdown)
                accumulator[f"{prefix}_curve"].append(
                    {
                        "date": session,
                        "daily_return_pct": round(daily * 100.0, digits),
                        "cumulative_return_pct": round(
                            (accumulator[equity_key] - 1.0) * 100.0,
                            digits,
                        ),
                        "open_position_count": len(
                            gross_returns if prefix == "gross" else net_returns
                        ),
                    }
                )
            ending = set(accumulator["ends"].get(date_index, []))
            accumulator["active"] = [
                trade for trade in active if trade not in ending
            ]
        for code, row in rows.items():
            previous_closes[code] = float(row.close)

    results: list[dict[str, Any]] = []
    for state, accumulator in zip(states, accumulators):
        trades = state.lifecycle.trades
        trade_rows = [_trade_payload(trade) for trade in trades]
        gross_returns = [trade.return_pct for trade in trades]
        round_trip_cost = max(
            0.0, _profile_float(state.profile, "round_trip_cost_bps", 40.0)
        ) / 10_000.0
        net_trade_returns = [
            ((1.0 + value / 100.0) * (1.0 - round_trip_cost / 2.0) ** 2 - 1.0)
            * 100.0
            for value in gross_returns
        ]
        gross_curve = accumulator["gross_curve"] if trades else []
        net_curve = accumulator["net_curve"] if trades else [
            {
                "date": session,
                "daily_return_pct": 0.0,
                "cumulative_return_pct": 0.0,
                "open_position_count": 0,
            }
            for session in scoped_sessions
        ]
        gross = {
            "cumulative_return_pct": (
                gross_curve[-1]["cumulative_return_pct"] if gross_curve else 0.0
            ),
            "max_drawdown_pct": round(float(accumulator["gross_mdd"]), 4),
            "win_rate_pct": (
                round(sum(value > 0.0 for value in gross_returns) / len(trades) * 100.0, 2)
                if trades
                else 0.0
            ),
            "average_trade_return_pct": (
                round(sum(gross_returns) / len(gross_returns), 4) if trades else 0.0
            ),
            "median_hold_days": _median_hold_days(trades),
            "trade_count": len(trades),
            "equity_curve": gross_curve,
            "trade_rows": trade_rows,
        }
        net = {
            "cumulative_return_pct": (
                net_curve[-1]["cumulative_return_pct"] if net_curve else 0.0
            ),
            "max_drawdown_pct": round(float(accumulator["net_mdd"]), 6),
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
                round(sum(net_trade_returns) / len(net_trade_returns), 6)
                if net_trade_returns
                else 0.0
            ),
            "trade_count": len(trades),
            "equity_curve": net_curve,
        }
        traded_sessions = {trade.signal_date for trade in trades if trade.signal_date}
        no_trade_sessions = max(0, len(scoped_sessions) - len(traded_sessions))
        objective = _objective(
            cumulative_return_pct=float(net["cumulative_return_pct"]),
            max_drawdown_pct=float(net["max_drawdown_pct"]),
            no_trade_sessions=no_trade_sessions,
            total_sessions=len(scoped_sessions),
            target_tracking_error=0.0,
            drawdown_penalty=float(
                _profile_float(state.profile, "maximum_drawdown_penalty", 1.0)
            ),
            inactivity_penalty=_profile_float(
                state.profile, "inactivity_penalty", 0.5
            ),
            target_tracking_penalty=0.0,
        )
        results.append(
            {
                "profile_id": str(state.profile.get("profile_id") or "unnamed"),
                "objective": objective,
                "cumulative_return_pct": net["cumulative_return_pct"],
                "max_drawdown_pct": net["max_drawdown_pct"],
                "trade_count": len(trades),
                "total_sessions": len(scoped_sessions),
                "traded_sessions": len(traded_sessions),
                "no_trade_sessions": no_trade_sessions,
                "win_rate_pct": net["win_rate_pct"],
                "average_trade_return_pct": net["average_trade_return_pct"],
                "selected_codes": [trade.code for trade in trades],
                "selected_total_scores": [trade.entry_score for trade in trades],
                "cost_bps": round(round_trip_cost * 10_000.0, 4),
                "portfolio_contract": "public_recommendation_lifecycle_equal_weight_v1",
                "gross_portfolio": gross,
                "net_portfolio": net,
                "browser_query": state.query,
                "evidence_limitations": [
                    "current_membership_replayed_historically",
                    "point_in_time_anomaly_required_for_promotion",
                    "cash_and_pending_orders_not_replayed",
                ],
            }
        )
    return results


def evaluate_partitioned_shortterm_profile_batch(
    manifest_path: Path,
    *,
    baseline_profile: Mapping[str, Any],
    expected_set_id: str,
    candidate_profiles: Sequence[Mapping[str, Any]] = (),
    window_sessions: int = 63,
    session_dates: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Evaluate a small profile batch as one global partition-spanning portfolio.

    Partitions are storage boundaries only. Every session is globally ranked
    before the one lifecycle/equity reducer runs. The function is deliberately
    research-only and cannot produce a runtime profile or order authority.
    """
    profiles = [dict(baseline_profile), *[dict(value) for value in candidate_profiles]]
    if not 1 <= len(profiles) <= MAX_PROFILE_BATCH_SIZE:
        raise ValueError("partitioned evaluator profile batch must contain 1 to 7 profiles")
    if int(window_sessions) not in SUPPORTED_WINDOW_SESSIONS:
        raise ValueError("partitioned evaluator window must be 21, 63, 126, or 252 sessions")
    baseline_pattern = baseline_profile.get("pattern_parameters")
    checked_in_pattern = build_default_shortterm_profile().get("pattern_parameters")
    if baseline_pattern != checked_in_pattern:
        raise ValueError(
            "partitioned tape requires the checked-in default pattern parameters"
        )
    if any(profile.get("pattern_parameters") != baseline_pattern for profile in profiles):
        raise ValueError("partitioned tape cannot learn pattern parameters from precomputed scores")

    manifest = read_feature_tape_set_manifest(
        Path(manifest_path), expected_set_id=expected_set_id
    )
    if manifest["global_base_identity"].get("simulation_logic_version") != SHORTTERM_SIMULATION_LOGIC_VERSION:
        raise ValueError("chart-factor tape must be rebuilt from completed historical bars")
    if manifest["global_base_identity"].get("rs_scoring_version") != DAILY_LEAD_LAG_SCORE_VERSION or any(
        profile.get("rs_scoring_version") != DAILY_LEAD_LAG_SCORE_VERSION
        or profile.get("score_model_version") != SCORE_MODEL_VERSION
        for profile in profiles
    ):
        raise ValueError("daily lead/lag tape and profile model identity must match")
    available_sessions = [str(value) for value in manifest["sessions"]]
    requested = [str(value) for value in session_dates] if session_dates is not None else []
    if requested:
        indexes = [
            available_sessions.index(value)
            for value in requested
            if value in available_sessions
        ]
        if (
            requested != sorted(set(requested))
            or len(indexes) != len(requested)
            or indexes != list(range(indexes[0], indexes[0] + len(indexes)))
        ):
            raise ValueError("partitioned evaluator session_dates are invalid")
        scoped_sessions = requested
    else:
        scoped_sessions = available_sessions[-int(window_sessions) :]
    scoped = set(scoped_sessions)
    symbols = {
        str(row["code"]): _SymbolMeta(
            code=str(row["code"]),
            name=str(row.get("name") or row["code"]),
            group_key=str(row.get("group_key") or "other"),
            rs_score=float(row.get("rs_score") or 0.0),
            rs_group_key=str(row.get("rs_group_key") or row.get("group_key") or "other"),
        )
        for row in manifest["global_symbol_meta"]
    }
    states = [
        _profile_state(
            profile,
            anomaly_scoring_version=str(manifest["global_simulation_meta"].get("anomaly_scoring_version") or ""),
        )
        for profile in profiles
    ]
    max_session_rows = 0
    max_scoring_candidates = 0
    last_rows: dict[str, ReplayRow] = {}
    session_index = {value: index for index, value in enumerate(scoped_sessions)}
    for session, raw_rows in _group_rows(
        iter_feature_tape_set_rows(
            Path(manifest_path), expected_set_id=str(manifest["set_id"])
        )
    ):
        if session not in scoped:
            continue
        max_session_rows = max(max_session_rows, len(raw_rows))
        rows = {str(row["code"]): _replay_row(row) for row in raw_rows}
        for state in states:
            selected, candidate_count = _selected_for_session(
                raw_rows, state=state, symbols=symbols
            )
            max_scoring_candidates = max(max_scoring_candidates, candidate_count)
            _advance_lifecycle(
                state.lifecycle,
                session=session,
                session_index=session_index[session],
                rows=rows,
                selected=selected,
            )
        if session == scoped_sessions[-1]:
            last_rows = rows
    if scoped_sessions:
        for state in states:
            _finalize_lifecycle(
                state.lifecycle,
                session=scoped_sessions[-1],
                session_index=len(scoped_sessions) - 1,
                rows=last_rows,
            )

    results = _results_from_second_pass(
        states=states,
        scoped_sessions=scoped_sessions,
        rows_by_session=(
            (session, rows)
            for session, rows in _group_rows(
                iter_feature_tape_set_rows(
                    Path(manifest_path), expected_set_id=str(manifest["set_id"])
                )
            )
            if session in scoped
        ),
    )
    return {
        "schema_version": 1,
        "evaluator_contract": EVALUATOR_CONTRACT,
        "research_only": True,
        "live_apply_allowed": False,
        "promotion_allowed": False,
        "orders_authorized": False,
        "set_id": manifest["set_id"],
        "universe_count": manifest["universe_count"],
        "partition_count": len(manifest["partitions"]),
        "session_dates": scoped_sessions,
        "profile_count": len(states),
        "results": results,
        "evidence_limitations": [
            "pattern_score_precomputed_baseline_only",
            "partitioned_research_not_runtime_authority",
        ],
        "instrumentation": {
            "pass_count": 2,
            "max_session_rows": max_session_rows,
            "max_scoring_candidates_per_profile_session": max_scoring_candidates,
            "max_retained_top_n_candidates": sum(state.top_n for state in states),
            "full_horizon_row_graph_built": False,
            "partition_summaries_combined": False,
            "global_top_n_before_single_portfolio": True,
        },
    }


__all__ = [
    "EVALUATOR_CONTRACT",
    "MAX_PROFILE_BATCH_SIZE",
    "evaluate_partitioned_shortterm_profile_batch",
]
