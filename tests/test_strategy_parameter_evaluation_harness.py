from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import date, timedelta

import pytest

from domains.rs.daily_lead_lag_score import DAILY_LEAD_LAG_SCORE_VERSION
from domains.strategy_parameters.evaluation_harness import (
    _anomaly_score,
    build_walk_forward_folds,
    evaluate_combined_metrics,
    evaluate_longterm_profile,
    evaluate_shared_deployment_profile,
    evaluate_shortterm_buy_activity_profile,
    evaluate_shortterm_profile,
    evaluate_shortterm_public_base_profile,
    run_recent_window_search,
    run_walk_forward_search,
)
from domains.recommendation.simulation_service import (
    prepare_shortterm_simulation_base,
    summarize_shortterm_simulation_base,
)
from domains.strategy_parameters.effectiveness_audit import audit_profile_effects
from domains.strategy_parameters.profile_search import (
    build_default_allocation_profile,
    build_default_longterm_profile,
    build_default_shortterm_profile,
    build_longterm_coordinate_profiles,
)
from scripts.run_trading_parameter_harness import (
    _apply_shortterm_replay_gate,
    _shared_rolling_cap_effectiveness,
    _shortterm_replay_limitations,
)


def _short_row(
    session: str,
    code: str,
    *,
    rs: float,
    pattern: float,
    quality: float,
    result: float,
    execution_status: str = "NOW",
    risk_reward: float = 2.0,
) -> dict:
    from tests.chart_factor_fixtures import factor_fields
    return {
        **factor_fields(pattern, pattern, as_of=session.replace("-", "")),
        "lead_lag_score": rs,
        "lead_lag_status": "waiting",
        "session": session,
        "code": code,
        "rs_score": rs,
        "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
        "pattern_score": pattern,
        "quality_score": quality,
        "anomaly_risk_score": 0,
        "future_return_pct": result,
        "execution_status": execution_status,
        "risk_reward": risk_reward,
        "tradable": True,
        "data_ready": True,
    }


def _fingerprint(profile: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            profile,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


@pytest.mark.parametrize("version", ["", "unknown-policy"])
def test_harness_keeps_blank_or_unknown_anomaly_version_on_legacy_formula(
    version: str,
) -> None:
    score = _anomaly_score(
        {
            "short_trade_ratio": 40.0,
            "short_trade_ratio_5d": 10.0,
            "short_trade_ratio_20d": 10.0,
            "short_trade_value_ratio": None,
            "short_trade_value_40d_multiple": None,
            "loan_change_5d_pct": 50.0,
            "risk_policy_version": version,
        },
        {"anomaly_parameters": {}},
    )

    assert score == 50.0


def _canonical_shortterm_base() -> dict:
    from tests.chart_factor_fixtures import factor_fields
    dates = [f"202601{day:02d}" for day in range(2, 10)]
    replays = []
    anomaly_history = []
    for code, rs_score, pattern, drift in (
        ("000001", 80.0, 40.0, 2.0),
        ("000002", 40.0, 90.0, -1.0),
    ):
        rows = []
        anomaly_rows = []
        for index, date in enumerate(dates):
            base_price = 100.0 + index * drift
            active = index in {1, 2, 4, 5}
            rows.append(
                {
                    **factor_fields(pattern, pattern, as_of=date),
                    "lead_lag_score": rs_score,
                    "lead_lag_status": "waiting",
                    "date": date,
                    "open": base_price,
                    "high": base_price + 3.0,
                    "low": base_price - 2.0,
                    "close": base_price + drift / 2.0,
                    "trade_setup": "breakout" if active else "none",
                    "trade_side": "long" if active else "",
                    "pattern_score": pattern,
                    "rs_score": rs_score,
                    "rs_gap": None,
                    "similarity": None,
                    "quality_score": 60.0,
                    "atr": 1.0,
                    "gap20": 1.5,
                    "gap60": 2.0,
                    "vol_ratio": None if index == 4 else 1.2,
                    "stop_loss": base_price - 8.0,
                    "target_1": base_price + 20.0,
                }
            )
            anomaly_rows.append(
                {
                    "date": date,
                    "short_trade_ratio": 5.0,
                    "short_trade_ratio_5d": 5.0,
                    "short_trade_ratio_20d": 5.0,
                    "loan_change_5d_pct": 0.0,
                }
            )
        replays.append({"code": code, "name": code, "rows": rows})
        anomaly_history.append({"code": code, "rows": anomaly_rows})
    return {
        "schema_version": 5,
        "base_id": "a" * 64,
        "max_window": "1y",
        "symbol_meta": [
            {"code": "000001", "name": "첫째", "group_key": "테스트"},
            {"code": "000002", "name": "둘째", "group_key": "테스트"},
        ],
        "replays": replays,
        "anomaly_history": anomaly_history,
        "meta": {
            "simulation_logic_version": "shortterm-pit-chart-factors-v3",
            "anomaly_history_mode": "derived_unverified_scored",
            "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
        },
    }


def test_canonical_shortterm_profile_uses_browser_lifecycle_and_separate_net_costs() -> None:
    base = _canonical_shortterm_base()
    profile = {
        "profile_id": "canonical",
        "outer_weights": {"lead_lag": 70, "chart_type": 10.0, "trend_structure": 10.0, "quality": 10},
        "rs_parameters": {
            "gap_weight": 65,
            "similarity_weight": 35,
            "score_max": 100,
        },
        "quality_parameters": {
            "atr_weight": 20,
            "gap20_weight": 30,
            "gap60_weight": 30,
            "volume_weight": 20,
        },
        "anomaly_parameters": {},
        "max_penalty": 8,
        "minimum_total_score": 50,
        "top_k": 1,
        "round_trip_cost_bps": 40,
    }
    expected = summarize_shortterm_simulation_base(
        base,
        window="3m",
        top_n=1,
        min_total_score=50,
        score_preset="custom",
        score_weights={"lead_lag": 70, "chart_type": 10, "trend_structure": 10, "quality": 10},
        quality_weights={"atr": 20, "gap20": 30, "gap60": 30, "vol_ratio": 20},
        rs_score_parameters=profile["rs_parameters"],
        anomaly_risk_weights={"max_penalty": 8},
        anomaly_score_parameters={},
    )

    result = evaluate_shortterm_public_base_profile(
        base,
        profile,
        window_sessions=63,
    )

    expected_model = expected["models"]["recommendation_lifecycle"]
    assert result["portfolio_contract"] == "public_recommendation_lifecycle_equal_weight_v1"
    assert result["gross_portfolio"]["trade_rows"] == expected_model["trade_rows"]
    assert result["gross_portfolio"]["cumulative_return_pct"] == expected_model[
        "cumulative_return_pct"
    ]
    assert result["gross_portfolio"]["max_drawdown_pct"] == expected_model[
        "max_drawdown_pct"
    ]
    assert result["cost_bps"] == 40
    assert result["cumulative_return_pct"] < result["gross_portfolio"][
        "cumulative_return_pct"
    ]
    assert result["trade_count"] == expected_model["trade_count"]


def test_canonical_shortterm_profile_scores_exactly_63_union_sessions() -> None:
    sessions = [
        (date(2026, 1, 1) + timedelta(days=index)).strftime("%Y%m%d")
        for index in range(65)
    ]
    base = _canonical_shortterm_base()
    for replay_index, replay in enumerate(base["replays"]):
        selected = sessions[1:] if replay_index == 0 else sessions[:-1]
        replay["rows"] = [
            {
                "date": session,
                "open": 100,
                "high": 101,
                "low": 99,
                "close": 100,
                "trade_setup": "none",
                "trade_side": "",
                "pattern_score": 0,
                "rs_score": 0,
                "rs_gap": None,
                "similarity": None,
                "quality_score": 0,
                "atr": 1,
                "gap20": 1.5,
                "gap60": 2,
                "vol_ratio": 1.2,
                "stop_loss": None,
                "target_1": None,
            }
            for session in selected
        ]
    base["anomaly_history"] = []

    result = evaluate_shortterm_public_base_profile(
        base,
        {
            "outer_weights": {"lead_lag": 50, "chart_type": 17.5, "trend_structure": 17.5, "quality": 15},
            "top_k": 1,
            "round_trip_cost_bps": 40,
        },
        window_sessions=63,
    )

    assert result["total_sessions"] == 63
    assert len(result["net_portfolio"]["equity_curve"]) == 63


def test_canonical_shortterm_profile_accepts_an_exact_explicit_session_slice() -> None:
    sessions = [
        (date(2026, 1, 1) + timedelta(days=index)).strftime("%Y%m%d")
        for index in range(65)
    ]
    base = _canonical_shortterm_base()
    for replay in base["replays"]:
        replay["rows"] = [
            {
                "date": session,
                "open": 100,
                "high": 101,
                "low": 99,
                "close": 100,
                "trade_setup": "none",
                "trade_side": "",
                "pattern_score": 0,
                "rs_score": 0,
                "rs_gap": None,
                "similarity": None,
                "quality_score": 0,
                "atr": 1,
                "gap20": 1.5,
                "gap60": 2,
                "vol_ratio": 1.2,
                "stop_loss": None,
                "target_1": None,
            }
            for session in sessions
        ]
    base["anomaly_history"] = []
    prepared = prepare_shortterm_simulation_base(base, window="1y")
    requested = sessions[21:31]

    result = evaluate_shortterm_public_base_profile(
        None,
        {
            "outer_weights": {"lead_lag": 50, "chart_type": 17.5, "trend_structure": 17.5, "quality": 15},
            "top_k": 1,
            "round_trip_cost_bps": 40,
        },
        prepared_base=prepared,
        session_dates=requested,
    )

    assert result["total_sessions"] == 10
    assert len(result["net_portfolio"]["equity_curve"]) == 10


def test_canonical_shortterm_profile_rejects_noncanonical_explicit_sessions() -> None:
    with pytest.raises(ValueError, match="ordered and unique"):
        evaluate_shortterm_public_base_profile(
            None,
            {"outer_weights": {"lead_lag": 50, "chart_type": 17.5, "trend_structure": 17.5, "quality": 15}},
            prepared_base={"window": "1y"},
            session_dates=["20260102", "20260101"],
        )


def test_canonical_profile_maps_internal_anomaly_window_names_to_browser_contract() -> None:
    result = evaluate_shortterm_public_base_profile(
        _canonical_shortterm_base(),
        {
            "outer_weights": {"lead_lag": 50, "chart_type": 17.5, "trend_structure": 17.5, "quality": 15},
            "top_k": 1,
            "minimum_total_score": 0,
            "anomaly_parameters": {
                "short_window_weights": {
                    "today": 70,
                    "five_day": 20,
                    "twenty_day": 10,
                },
                "composite_weights": {"short_flow": 80, "loan_balance": 20},
                "short_ratio_risk_start_pct": 10,
                "short_ratio_risk_full_pct": 40,
                "loan_change_risk_start_pct": 10,
                "loan_change_risk_full_pct": 50,
                "loan_requires_short_confirmation": True,
                "net_short_balance_enabled": False,
            },
        },
        window_sessions=63,
    )

    assert result["browser_query"]["anomaly_score_parameters"][
        "short_window_weights"
    ] == {"short_today": 70.0, "short_5d": 20.0, "short_20d": 10.0}


def test_recent_window_search_uses_only_latest_sessions_without_post_validation() -> None:
    sessions = [f"2026-session-{index:03d}" for index in range(1, 71)]
    observations = [
        {
            "session": session,
            "old_signal": 100.0 if index <= 7 else 0.0,
            "recent_signal": 1.0 if index > 7 else 0.0,
        }
        for index, session in enumerate(sessions, 1)
    ]
    profiles = [
        {"profile_id": "baseline", "mutation_paths": [], "signal": "old_signal"},
        {
            "profile_id": "recent-best",
            "mutation_paths": ["shortterm.scoring.final.outer_weights"],
            "signal": "recent_signal",
        },
    ]

    def evaluator(rows: list[dict], profile: dict) -> dict:
        objective = sum(float(row[profile["signal"]]) for row in rows)
        return {
            "objective": objective,
            "cumulative_return_pct": objective,
            "max_drawdown_pct": -1.0,
            "trade_count": len(rows),
        }

    result = run_recent_window_search(
        observations=observations,
        profiles=profiles,
        baseline_profile=profiles[0],
        evaluator=evaluator,
        expected_profile_fingerprints=[
            _fingerprint(profile) for profile in profiles
        ],
        required_profile_count=len(profiles),
        window_sessions=63,
    )

    assert result["status"] == "selected"
    assert result["selected_profile_id"] == "recent-best"
    assert result["window"]["sessions"] == sessions[-63:]
    assert result["post_selection_validation_performed"] is False
    assert result["validation_sessions"] == []
    assert result["test_sessions"] == []
    assert result["consensus_required"] is False
    assert result["promotion_eligible"] is True
    assert result["baseline_objective"] == 0.0
    assert result["selected_objective"] == 63.0
    assert result["objective_improvement"] == 63.0


def test_recent_window_search_requires_strict_improvement_over_fallback() -> None:
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 64)
    ]
    profiles = [
        {"profile_id": "baseline", "mutation_paths": []},
        {
            "profile_id": "tie-break-winner",
            "mutation_paths": ["shortterm.scoring.final.outer_weights"],
        },
    ]

    def evaluator(rows: list[dict], profile: dict) -> dict:
        is_candidate = profile["profile_id"] == "tie-break-winner"
        return {
            "objective": 5.0,
            "cumulative_return_pct": 2.0 if is_candidate else 1.0,
            "max_drawdown_pct": -1.0,
            "trade_count": len(rows),
        }

    result = run_recent_window_search(
        observations=observations,
        profiles=profiles,
        baseline_profile=profiles[0],
        evaluator=evaluator,
        expected_profile_fingerprints=[
            _fingerprint(profile) for profile in profiles
        ],
        required_profile_count=len(profiles),
        window_sessions=63,
    )

    assert result["status"] == "selected"
    assert result["selected_profile_id"] == "tie-break-winner"
    assert result["promotion_eligible"] is False
    assert result["baseline_objective"] == 5.0
    assert result["selected_objective"] == 5.0
    assert result["objective_improvement"] == 0.0
    assert result["blockers"] == [
        {
            "code": "recent_window_selected_not_better_than_fallback",
            "baseline_objective": 5.0,
            "selected_objective": 5.0,
            "objective_improvement": 0.0,
            "minimum_objective_improvement": 0.0,
            "strict_improvement_required": True,
        }
    ]


def test_recent_window_search_blocks_non_finite_fallback_comparison() -> None:
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 64)
    ]
    profiles = [
        {"profile_id": "baseline", "mutation_paths": []},
        {
            "profile_id": "finite-candidate",
            "mutation_paths": ["shortterm.scoring.final.outer_weights"],
        },
    ]

    def evaluator(rows: list[dict], profile: dict) -> dict:
        return {
            "objective": (
                float("nan")
                if profile["profile_id"] == "baseline"
                else 5.0
            ),
            "cumulative_return_pct": 1.0,
            "max_drawdown_pct": -1.0,
            "trade_count": len(rows),
        }

    result = run_recent_window_search(
        observations=observations,
        profiles=profiles,
        baseline_profile=profiles[0],
        evaluator=evaluator,
        expected_profile_fingerprints=[
            _fingerprint(profile) for profile in profiles
        ],
        required_profile_count=len(profiles),
        window_sessions=63,
    )

    assert result["selected_profile_id"] == "finite-candidate"
    assert result["promotion_eligible"] is False
    assert result["baseline_objective"] is None
    assert result["selected_objective"] == 5.0
    assert result["objective_improvement"] is None
    assert result["blockers"] == [
        {
            "code": "recent_window_fallback_comparison_invalid",
            "baseline_objective": None,
            "selected_objective": 5.0,
        }
    ]


def test_recent_window_search_fails_closed_when_63_sessions_are_not_available() -> None:
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 63)
    ]

    baseline = {"profile_id": "baseline", "mutation_paths": []}
    result = run_recent_window_search(
        observations=observations,
        profiles=[baseline],
        baseline_profile=baseline,
        evaluator=lambda rows, _profile: {
            "objective": 1.0,
            "trade_count": len(rows),
        },
        expected_profile_fingerprints=[_fingerprint(baseline)],
        required_profile_count=1,
        window_sessions=63,
    )

    assert result["status"] == "needs_evidence"
    assert result["selected_profile_id"] is None
    assert result["blockers"] == [
        {
            "code": "recent_window_sessions_incomplete",
            "available_sessions": 62,
            "required_sessions": 63,
        }
    ]


def test_recent_window_search_fails_closed_when_exact_fallback_is_missing() -> None:
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 64)
    ]
    expected_baseline = {
        "profile_id": "checked-in-50-35-15",
        "mutation_paths": [],
        "outer_weights": {"lead_lag": 50, "chart_type": 17.5, "trend_structure": 17.5, "quality": 15},
    }
    profiles = [
        {
            "profile_id": "55-30-15",
            "mutation_paths": ["shortterm.scoring.final.outer_weights"],
            "outer_weights": {"lead_lag": 55, "chart_type": 15.0, "trend_structure": 15.0, "quality": 15},
        },
        {
            "profile_id": "60-25-15",
            "mutation_paths": ["shortterm.scoring.final.outer_weights"],
            "outer_weights": {"lead_lag": 60, "chart_type": 12.5, "trend_structure": 12.5, "quality": 15},
        },
    ]

    result = run_recent_window_search(
        observations=observations,
        profiles=profiles,
        baseline_profile=expected_baseline,
        evaluator=lambda rows, profile: {
            "objective": 2.0 if profile["profile_id"] == "60-25-15" else 1.0,
            "trade_count": len(rows),
        },
        expected_profile_fingerprints=[
            _fingerprint(profile) for profile in profiles
        ],
        required_profile_count=len(profiles),
        window_sessions=63,
    )

    assert result["status"] == "needs_evidence"
    assert result["promotion_eligible"] is False
    assert result["selected_profile_id"] is None
    assert result["blockers"][0]["code"] == (
        "recent_window_fallback_profile_missing"
    )


def _seal_overlay_source(window: dict, prior_session_date: str) -> dict:
    window["test_only_direct_evidence"] = True
    window["prior_session_date"] = prior_session_date
    state = window["initial_overlay_state"]
    state["source_session_date"] = prior_session_date
    state["source_window_end"] = prior_session_date
    state.setdefault("source_entry_fingerprint", "b" * 64)
    state["source_fingerprint"] = _fingerprint(state)
    return window


def _optimizer_proof(profile: dict, **overrides) -> dict:
    fingerprint = _fingerprint(profile)
    evidence = {
        "search_space_bounded": True,
        "bounded_candidate_count": 100,
        "evaluated_candidate_count": 100,
        "best_observed_objective": 10.0,
        "selected_objective": 9.9,
        "maximum_allowed_regret": 0.2,
        "holdout_is_independent": True,
        "selection_completed_before_holdout_evaluation": True,
        "independent_holdout_passed": True,
        "independent_holdout_observation_count": 30,
        "holdout_selected_objective": 2.0,
        "holdout_baseline_objective": 1.0,
        "minimum_holdout_delta": 0.0,
        "selected_profile_fingerprint": fingerprint,
        "holdout_profile_fingerprint": fingerprint,
    }
    evidence.update(overrides)
    return evidence


def test_shortterm_evaluation_applies_now_rr_cost_and_no_trade_metrics() -> None:
    rows = [
        _short_row("2026-01-01", "A", rs=80, pattern=70, quality=60, result=2),
        _short_row(
            "2026-01-01",
            "B",
            rs=90,
            pattern=90,
            quality=90,
            result=10,
            execution_status="WAIT",
        ),
        _short_row(
            "2026-01-02",
            "C",
            rs=90,
            pattern=90,
            quality=90,
            result=10,
            risk_reward=1.0,
        ),
    ]
    result = evaluate_shortterm_profile(
        rows,
        {
            "profile_id": "safe",
            "outer_weights": {"lead_lag": 50, "chart_type": 17.5, "trend_structure": 17.5, "quality": 15},
            "minimum_total_score": 55,
            "minimum_risk_reward": 1.5,
            "top_k": 1,
            "round_trip_cost_bps": 40,
            "enforce_execution": True,
            "inactivity_penalty": 0,
        },
    )

    assert result["trade_count"] == 1
    assert result["no_trade_sessions"] == 1
    assert result["average_trade_return_pct"] == 1.6
    assert result["cost_bps"] == 40
    assert result["account_replay_evidence"]["status"] == "unavailable"
    assert result["account_replay_evidence"]["account_pnl_evaluable"] is False
    assert result["account_objective"]["status"] == "diagnostic_only"


def test_shortterm_optional_account_replay_exposes_equity_return_drawdown_and_objective() -> None:
    replay_evidence = {
        "replay_input": {
            "initial_cash": 1_000,
            "sessions": [
                {
                    "date": "2026-01-01",
                    "bars": [],
                    "buy_orders": [
                        {
                            "order_id": "A-1",
                            "code": "A",
                            "quantity": 1,
                            "limit_price": 100,
                            "fill_price": 100,
                            "status": "filled",
                            "stop_loss": 90,
                            "target_1": 110,
                            "target_2": 120,
                            "trailing_stop_pct": 10,
                            "max_holding_sessions": 10,
                        }
                    ],
                },
                {
                    "date": "2026-01-02",
                    "bars": [
                        {"code": "A", "open": 100, "high": 115, "low": 95, "close": 110}
                    ],
                },
            ],
            "policy": {
                "max_positions": 2,
                "daily_committed_buy_cap": 500,
                "rolling_5_session_committed_buy_cap": 1_000,
                "rolling_20_session_committed_buy_cap": 2_000,
                "buy_cost_bps": 0,
                "sell_cost_bps": 0,
            },
        },
        "equity_curve": [1_000, 1_010],
    }
    result = evaluate_shortterm_profile(
        [_short_row("2026-01-01", "A", rs=80, pattern=70, quality=60, result=2)],
        {
            "profile_id": "account-aware",
            "minimum_total_score": 0,
            "top_k": 1,
            "round_trip_cost_bps": 0,
            "inactivity_penalty": 0,
            "use_account_replay_objective": True,
        },
        account_replay_evidence=replay_evidence,
    )

    account = result["account_replay_evidence"]
    assert account["status"] == "complete"
    assert account["ending_equity"] == 1_010
    assert account["net_return_pct"] == 1.0
    assert account["max_drawdown_pct"] == 0.0
    assert account["account_pnl_evaluable"] is True
    assert "near_maximum_profit_claim_eligible" not in account
    assert result["trade_level_objective"] == 2.0
    assert result["account_objective"] == {
        "enabled": True,
        "status": "applied",
        "value": 1.0,
    }
    assert result["objective"] == 1.0


def test_account_objective_fails_closed_when_replay_or_equity_curve_is_incomplete() -> None:
    result = evaluate_shortterm_profile(
        [_short_row("2026-01-01", "A", rs=80, pattern=70, quality=60, result=2)],
        {
            "profile_id": "account-required",
            "minimum_total_score": 0,
            "top_k": 1,
            "round_trip_cost_bps": 0,
            "inactivity_penalty": 0,
            "use_account_replay_objective": True,
        },
        account_replay_evidence={
            "replay_result": {
                "completeness": True,
                "blockers": [],
                "initial_cash": 1_000,
                "ending_equity": 1_050,
                "processed_session_count": 1,
            }
        },
    )

    assert result["trade_level_objective"] == 2.0
    assert result["objective"] == -1e12
    assert result["account_objective"]["status"] == "blocked_incomplete_evidence"
    assert result["account_replay_evidence"]["status"] == "incomplete"
    assert "account_replay_equity_curve_unavailable" in result["account_replay_evidence"]["blockers"]


def test_shortterm_harness_consumes_inner_score_and_anomaly_parameters() -> None:
    row = {
        **_short_row(
            "2026-01-01",
            "A",
            rs=0,
            pattern=0,
            quality=0,
            result=2,
        ),
        "rs_gap": None,
        "similarity": None,
        "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
        "pattern_name": "TIGHT_BASE",
        "ma_status": "BULLISH",
        "slope20": 0.10,
        "slope60": 0.06,
        "gap_ma20_pct": 1.5,
        "gap_ma60_pct": 2.0,
        "atr": 1.5,
        "pullback_from_20d_high_pct": 5,
        "rebound_from_20d_low_pct": 10,
        "vol_ratio_5_20": 1.2,
        "gap20": 1.5,
        "gap60": 2.0,
        "vol_ratio": 1.2,
        "short_trade_ratio": 25,
        "short_trade_ratio_5d": 25,
        "short_trade_ratio_20d": 25,
        "loan_change_5d_pct": 30,
    }
    baseline = evaluate_shortterm_profile(
        [row],
        {
            "outer_weights": {"lead_lag": 50, "chart_type": 17.5, "trend_structure": 17.5, "quality": 15},
            "minimum_total_score": 0,
            "max_penalty": 10,
        },
    )
    mutated = evaluate_shortterm_profile(
        [row],
        {
            "outer_weights": {"lead_lag": 50, "chart_type": 17.5, "trend_structure": 17.5, "quality": 15},
            "minimum_total_score": 0,
            "max_penalty": 10,
            "rs_parameters": {
                "gap_weight": 100,
                "similarity_weight": 0,
                "score_max": 100,
            },
            "pattern_parameters": {"slope20_weight": 0},
            "quality_parameters": {"atr_weight": 10},
            "anomaly_parameters": {
                "short_window_weights": {
                    "today": 100,
                    "five_day": 0,
                    "twenty_day": 0,
                },
                "composite_weights": {
                    "short_flow": 100,
                    "loan_balance": 0,
                },
            },
        },
    )

    assert baseline["trade_count"] == 1
    assert mutated["trade_count"] == 1
    assert baseline["selected_total_scores"] != mutated["selected_total_scores"]


def test_shortterm_harness_consumes_wait_and_trade_limits() -> None:
    rows = [
        {
            **_short_row(
                "2026-01-01",
                code,
                rs=90,
                pattern=90,
                quality=90,
                result=1,
                execution_status="WAIT",
            ),
            "wait_distance_pct": 0.4,
            "cycle": "open",
        }
        for code in ("A", "B", "C")
    ]
    blocked = evaluate_shortterm_profile(
        rows,
        {
            "minimum_total_score": 0,
            "wait_now_tolerance_pct": 0.3,
            "maximum_positions": 12,
            "maximum_new_buys_per_day": 8,
            "maximum_new_buys_per_cycle": 4,
        },
    )
    limited = evaluate_shortterm_profile(
        rows,
        {
            "minimum_total_score": 0,
            "wait_now_tolerance_pct": 0.5,
            "maximum_positions": 12,
            "maximum_new_buys_per_day": 2,
            "maximum_new_buys_per_cycle": 1,
        },
    )

    assert blocked["trade_count"] == 0
    assert limited["trade_count"] == 1


def test_buy_activity_replay_changes_daily_limit_without_claiming_cycle_parity() -> None:
    rows = [
        {
            **_short_row(
                "2026-01-01",
                code,
                rs=90,
                pattern=90,
                quality=90,
                result=1,
                risk_reward=2.5,
            ),
            "gap20": gap20,
        }
        for code, gap20 in (("A", 1), ("B", 1), ("C", 1), ("D", 1), ("E", 1), ("F", -1))
    ]
    strong = build_default_shortterm_profile()
    strong.update(
        {
            "top_k": 6,
            "minimum_total_score": 53,
            "minimum_risk_reward": 1.5,
            "round_trip_cost_bps": 0,
        }
    )
    strong["daily_overlay_parameters"]["shortterm"]["new_buy_count"][
        "anchor_market_strength"
    ] = 70
    neutral = deepcopy(strong)
    neutral["daily_overlay_parameters"]["shortterm"]["new_buy_count"][
        "anchor_market_strength"
    ] = 90

    strong_result = evaluate_shortterm_buy_activity_profile(rows, strong)
    neutral_result = evaluate_shortterm_buy_activity_profile(rows, neutral)

    assert strong_result["trade_count"] == 5  # Funded capacity no longer truncates the strong daily ceiling.
    assert neutral_result["trade_count"] == 3
    assert strong_result["buy_activity_replay"]["sessions"] == [
        {
            "session": "2026-01-01",
            "strength": 83.333333,
            "daily_limit": 5,
            "cycle_limit": 1,
            "input_count": 6,
        }
    ]
    assert strong_result["buy_activity_replay"][
        "intraday_cycle_timing_replayed"
    ] is False
    assert strong_result["buy_activity_replay"][
        "runtime_cycle_limit_unchanged"
    ] == 1


def test_shortterm_harness_consumes_weekly_allocation_ramp_and_curve() -> None:
    rows = [
        {
            **_short_row(
                "2026-01-01",
                code,
                rs=90,
                pattern=90,
                quality=90,
                result=1,
            ),
            "market_strength": 100,
            "committed_exposure_ratio": 0,
            "actual_exposure_ratio": 0,
            "candidate_notional_ratio": 0.01,
            "cycle": code,
        }
        for code in ("A", "B", "C")
    ]
    fast = build_default_shortterm_profile()
    fast.update(
        {
            "minimum_total_score": 0,
            "top_k": 3,
            "maximum_new_buys_per_day": 3,
            "maximum_new_buys_per_cycle": 3,
            "round_trip_cost_bps": 0,
            "inactivity_penalty": 0,
        }
    )
    slow = deepcopy(fast)
    fast["allocation_parameters"]["ramp_sessions"] = 20
    slow["allocation_parameters"]["ramp_sessions"] = 80

    fast_result = evaluate_shortterm_profile(rows, fast)
    slow_result = evaluate_shortterm_profile(rows, slow)

    assert fast_result["trade_count"] == 2
    assert slow_result["trade_count"] == fast_result["trade_count"]
    from domains.strategy_parameters.evaluation_harness import _profile_allocation_snapshot
    fast_snapshot = _profile_allocation_snapshot(rows[0], fast, lane="shortterm")
    slow_snapshot = _profile_allocation_snapshot(rows[0], slow, lane="shortterm")
    assert fast_snapshot["shared_daily_soft_buy_ratio"] > slow_snapshot["shared_daily_soft_buy_ratio"]
    assert fast_snapshot["shared_daily_buy_cap_ratio"] == slow_snapshot["shared_daily_buy_cap_ratio"]
    assert fast_result["allocation_parameter_evidence"]["status"] == (
        "evaluated_from_market_context"
    )
    assert fast_result["allocation_parameter_evidence"][
        "average_lane_daily_buy_cap_ratio"
    ] == slow_result["allocation_parameter_evidence"][
        "average_lane_daily_buy_cap_ratio"
    ]


def test_shortterm_evaluation_reports_bounded_replay_limitations() -> None:
    row = {
        **_short_row(
            "2026-01-01",
            "A",
            rs=80,
            pattern=70,
            quality=60,
            result=2,
        ),
        "outcome_contract": "bounded_stop_target_then_close",
        "exit_reason": "maximum_holding_close",
        "maximum_holding_sessions": 1,
        "same_bar_collision_policy": "stop_first",
        "portfolio_lifecycle_replayed": False,
        "cash_and_pending_orders_replayed": False,
        "evidence_limitations": [
            "portfolio_cash_pending_order_lifecycle_not_replayed"
        ],
    }

    result = evaluate_shortterm_profile(
        [row],
        {"minimum_total_score": 0, "round_trip_cost_bps": 0},
    )

    assert result["outcome_evidence"] == {
        "status": "bounded_replay_with_limitations",
        "bounded_outcome_observation_count": 1,
        "exit_reason_counts": {"maximum_holding_close": 1},
        "maximum_holding_sessions": [1],
        "same_bar_collision_policy": "stop_first",
        "portfolio_lifecycle_replayed": False,
        "cash_and_pending_orders_replayed": False,
        "limitations": [
            "portfolio_cash_pending_order_lifecycle_not_replayed"
        ],
    }


def test_longterm_harness_consumes_weekly_allocation_weights_and_ramp() -> None:
    rows = [
        {
            "session": "2026-01-01",
            "code": code,
            "sector": code,
            "industry_turnaround_score": 90,
            "stock_recovery_score": 90,
            "liquidity_stability_score": 90,
            "future_return_1m_pct": 2,
            "future_return_3m_pct": 4,
            "future_return_6m_pct": 6,
            "benchmark_return_1m_pct": 0,
            "benchmark_return_3m_pct": 0,
            "benchmark_return_6m_pct": 0,
            "score_input_ready": True,
            "data_ready": True,
            "market_risk_off_score": 10,
            "group_breadth_weakness_score": 60,
            "context_weakening_score": 60,
            "market_strength": 99,
            "committed_exposure_ratio": 0,
            "candidate_notional_ratio": 0.003,
            "rebalance_due": True,
        }
        for code in ("A", "B", "C")
    ]
    fast = build_default_longterm_profile()
    fast["allocation_parameters"]["ramp_sessions"] = 20
    slow = deepcopy(fast)
    slow["allocation_parameters"]["ramp_sessions"] = 80
    risk_weighted = deepcopy(fast)
    risk_weighted["allocation_parameters"]["market_strength_weights"] = {
        "market_risk_weight": 60,
        "breadth_weakness_weight": 20,
        "context_weakness_weight": 20,
    }

    fast_result = evaluate_longterm_profile(rows, fast)
    slow_result = evaluate_longterm_profile(rows, slow)
    weighted_result = evaluate_longterm_profile(rows, risk_weighted)

    assert fast_result["candidate_count"] == slow_result["candidate_count"]
    assert fast_result["allocation_parameter_evidence"][
        "average_target_exposure_ratio"
    ] != weighted_result["allocation_parameter_evidence"][
        "average_target_exposure_ratio"
    ]
    assert fast_result["objective"] != weighted_result["objective"]
    assert fast_result["allocation_parameter_evidence"][
        "market_strength_weights"
    ] == {
        "status": "candidate_weights_evaluated",
        "complete": True,
        "evaluated_session_count": 1,
        "fallback_session_count": 0,
        "required_raw_fields": [
            "market_risk_off_score",
            "group_breadth_weakness_score",
            "context_weakening_score",
        ],
    }


def test_combined_deployment_evaluator_keeps_grid_score_fixed() -> None:
    short = build_default_shortterm_profile()
    long = build_default_longterm_profile()
    short["minimum_total_score"] = 55
    short["round_trip_cost_bps"] = 0
    long["round_trip_cost_bps"] = 0
    profile = build_default_allocation_profile()
    strict = deepcopy(profile)
    strict["profile_id"] = "strict-overlay"
    strict["daily_overlay_parameters"]["shortterm"][
        "minimum_total_score"
    ]["maximum_daily_relaxation"] = 0.5
    relaxed = deepcopy(profile)
    relaxed["profile_id"] = "relaxed-overlay"
    relaxed["daily_overlay_parameters"]["shortterm"][
        "minimum_total_score"
    ]["maximum_daily_relaxation"] = 1.0
    observations = [
        {
            **_short_row(
                "2026-01-01",
                "S",
                rs=54.3,
                pattern=54.3,
                quality=54.3,
                result=2,
            ),
            "_deployment_lane": "shortterm",
            "market_strength": 100,
        },
        {
            "_deployment_lane": "longterm",
            "session": "2026-01-01",
            "code": "L",
            "sector": "L",
            "industry_turnaround_score": 90,
            "stock_recovery_score": 90,
            "liquidity_stability_score": 90,
            "future_return_1m_pct": 2,
            "future_return_3m_pct": 4,
            "future_return_6m_pct": 6,
            "benchmark_return_1m_pct": 0,
            "benchmark_return_3m_pct": 0,
            "benchmark_return_6m_pct": 0,
            "score_input_ready": True,
            "data_ready": True,
            "market_strength": 100,
            "rebalance_due": True,
        },
    ]

    strict_result = evaluate_shared_deployment_profile(
        observations,
        strict,
        shortterm_profile=short,
        longterm_profile=long,
    )
    relaxed_result = evaluate_shared_deployment_profile(
        observations,
        relaxed,
        shortterm_profile=short,
        longterm_profile=long,
    )

    assert strict_result["shortterm"]["trade_count"] == 0
    assert relaxed_result["shortterm"]["trade_count"] == 0
    assert strict_result["objective"] == -1e12
    assert relaxed_result["objective"] == -1e12
    assert strict_result["trade_level_objective"] == relaxed_result[
        "trade_level_objective"
    ]
    assert strict_result["market_strength_weight_evidence"] == {
        "status": "untested_precomputed_market_strength_only",
        "complete": False,
        "evaluated_session_count": 0,
        "fallback_session_count": 1,
        "required_raw_fields": [
            "market_risk_off_score",
            "group_breadth_weakness_score",
            "context_weakening_score",
        ],
    }


def test_combined_deployment_evaluator_allows_two_strong_market_buys_across_cycles() -> None:
    short = build_default_shortterm_profile()
    long = build_default_longterm_profile()
    short.update(
        {
            "minimum_total_score": 0,
            "maximum_positions": 4,
            "maximum_new_buys_per_day": 1,
            "maximum_new_buys_per_cycle": 1,
            "round_trip_cost_bps": 0,
        }
    )
    profile = build_default_allocation_profile()
    observations = [
        {
            **_short_row(
                "2026-01-01",
                code,
                rs=90,
                pattern=90,
                quality=90,
                result=2,
            ),
            "_deployment_lane": "shortterm",
            "market_strength": 100,
            "cycle": cycle,
        }
        for code, cycle in (
            ("S1", "open"),
            ("S2", "open"),
            ("S3", "preclose"),
        )
    ]

    result = evaluate_shared_deployment_profile(
        observations,
        profile,
        shortterm_profile=short,
        longterm_profile=long,
    )

    assert result["shortterm"]["trade_count"] == 2
    selected_codes = set(result["shortterm"]["selected_codes"])
    assert "S3" in selected_codes
    assert len(selected_codes & {"S1", "S2"}) == 1
    assert (
        result["overlay_state_replay"]["sessions"][0][
            "shortterm_maximum_new_buys_per_day"
        ]
        == 4
    )


def _shared_long_row(session: str, code: str, risk: float) -> dict:
    return {
        "_deployment_lane": "longterm",
        "session": session,
        "code": code,
        "sector": code,
        "industry_turnaround_score": 90,
        "stock_recovery_score": 90,
        "liquidity_stability_score": 90,
        "future_return_1m_pct": 2,
        "future_return_3m_pct": 4,
        "future_return_6m_pct": 6,
        "benchmark_return_1m_pct": 0,
        "benchmark_return_3m_pct": 0,
        "benchmark_return_6m_pct": 0,
        "score_input_ready": True,
        "data_ready": True,
        "market_risk_off_score": risk,
        "group_breadth_weakness_score": risk,
        "context_weakening_score": risk,
        "rebalance_due": True,
    }


def _shared_short_row(session: str, code: str, risk: float) -> dict:
    return {
        **_short_row(session, code, rs=90, pattern=90, quality=90, result=2),
        "_deployment_lane": "shortterm",
        "market_risk_off_score": risk,
        "group_breadth_weakness_score": risk,
        "context_weakening_score": risk,
        "candidate_notional_ratio": 0,
        "cycle": code,
    }


def _buy_order(code: str, index: int) -> dict:
    return {
        "order_id": f"{code}-{index}",
        "code": code,
        "quantity": 1,
        "limit_price": 30,
        "fill_price": 30,
        "status": "filled",
        "stop_loss": 20,
        "target_1": 40,
        "target_2": 50,
        "trailing_stop_pct": 10,
        "max_holding_sessions": 1,
    }


def test_shared_overlay_replay_is_sequential_and_path_dependent() -> None:
    short = build_default_shortterm_profile()
    long = build_default_longterm_profile()
    profile = build_default_allocation_profile()

    def rows(risks: list[float]) -> list[dict]:
        result: list[dict] = []
        for index, risk in enumerate(risks, 1):
            session = f"2026-01-0{index}"
            result.extend(
                [
                    _shared_short_row(session, f"S{index}", risk),
                    _shared_long_row(session, f"L{index}", risk),
                ]
            )
        return result

    strong_then_weak = evaluate_shared_deployment_profile(
        rows([0, 100]),
        profile,
        shortterm_profile=short,
        longterm_profile=long,
    )
    weak_then_strong = evaluate_shared_deployment_profile(
        rows([100, 0]),
        profile,
        shortterm_profile=short,
        longterm_profile=long,
    )

    first_trace = strong_then_weak["overlay_state_replay"]["sessions"]
    second_trace = weak_then_strong["overlay_state_replay"]["sessions"]
    assert first_trace[-1]["effective_market_strength"] == 0
    assert second_trace[-1]["effective_market_strength"] > 0
    assert first_trace[-1]["shortterm_minimum_total_score"] == 55.0
    assert second_trace[-1]["shortterm_minimum_total_score"] == 55.0
    assert first_trace[-1]["longterm_entry_scores"] != second_trace[-1][
        "longterm_entry_scores"
    ]


def test_shared_objective_uses_candidate_ledger_and_rolling_caps() -> None:
    short = build_default_shortterm_profile()
    long = build_default_longterm_profile()
    short["minimum_total_score"] = 0
    short["maximum_positions"] = 12
    short["maximum_new_buys_per_day"] = 8
    short["maximum_new_buys_per_cycle"] = 4
    loose = build_default_allocation_profile()
    loose["allocation_parameters"]["ramp_sessions"] = 20
    strict = deepcopy(loose)
    strict["profile_id"] = "strict-rolling"
    strict["mutation_paths"] = ["allocation.curve.buy_pace_anchors"]
    for point in strict["allocation_parameters"]["curve"]:
        point["rolling_5_buy_ratio"] = min(
            float(point["rolling_5_buy_ratio"]),
            0.05,
        )
        point["rolling_20_buy_ratio"] = min(
            float(point["rolling_20_buy_ratio"]),
            0.08,
        )
    observations: list[dict] = []
    for index in range(1, 4):
        session = f"2026-01-0{index}"
        observations.extend(
            [
                _shared_short_row(session, f"S{index}", 0),
                _shared_long_row(session, f"L{index}", 0),
            ]
        )
    account = _seal_overlay_source({
        "initial_overlay_state": {
            "source": "verified_prior_session_policy",
            "smoothed_market_strength": 100,
            "shortterm": {
                "minimum_total_score": 55,
                "maximum_new_buys_per_day": 8,
                "maximum_new_buys_per_cycle": 4,
            },
            "longterm": {
                field: long[field]
                for field in ("minimum_score", "watch_score", "core_score", "add_score")
            },
        },
        "replay_input": {
            "initial_cash": 1_000,
            "sessions": [
                {
                    "date": "2026-01-01",
                    "account_equity_before": 1_000,
                    "bars": [],
                    "buy_orders": [_buy_order("S1", 1)],
                },
                {
                    "date": "2026-01-02",
                    "account_equity_before": 1_000,
                    "bars": [
                        {"code": "S1", "open": 30, "high": 32, "low": 29, "close": 32}
                    ],
                    "buy_orders": [_buy_order("S2", 2)],
                },
                {
                    "date": "2026-01-03",
                    "account_equity_before": 1_000,
                    "bars": [
                        {"code": "S2", "open": 30, "high": 32, "low": 29, "close": 32}
                    ],
                    "buy_orders": [_buy_order("S3", 3)],
                },
            ],
            "policy": {
                "max_positions": 4,
                "daily_committed_buy_cap": 100,
                "rolling_5_session_committed_buy_cap": 200,
                "rolling_20_session_committed_buy_cap": 400,
                "buy_cost_bps": 0,
                "sell_cost_bps": 0,
            },
        }
    }, "2025-12-31")

    loose_result = evaluate_shared_deployment_profile(
        observations,
        loose,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=account,
    )
    strict_result = evaluate_shared_deployment_profile(
        observations,
        strict,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=account,
    )

    assert loose_result["account_objective"]["status"] == "applied"
    assert strict_result["account_objective"]["status"] == "applied"
    assert loose_result["objective"] > strict_result["objective"]
    assert strict_result["rolling_cap_evidence"]["block_counts"] == {
        "rolling_5_session_committed_buy_cap": 1
    }
    assert loose_result["account_replay_evidence"]["candidate_specific"] is True
    effects = audit_profile_effects(
        observations=observations,
        profiles=[loose, strict],
        evaluator=lambda rows, candidate: evaluate_shared_deployment_profile(
            rows,
            candidate,
            shortterm_profile=short,
            longterm_profile=long,
            account_replay_evidence=account,
        ),
    )
    assert effects["paths"][0]["parameter_path"] == (
        "allocation.curve.buy_pace_anchors"
    )
    assert effects["paths"][0]["status"] == "effective"
    assert effects["paths"][0]["effect_level"] == "pnl_changed"
    rolling_effects = _shared_rolling_cap_effectiveness(
        observations=observations,
        profiles=[loose, strict],
        evaluator=lambda rows, candidate: evaluate_shared_deployment_profile(
            rows,
            candidate,
            shortterm_profile=short,
            longterm_profile=long,
            account_replay_evidence=account,
        ),
    )
    assert rolling_effects["complete"] is True
    assert rolling_effects["rolling_5_caps_varied"] is True
    assert rolling_effects["rolling_20_caps_varied"] is True


def test_shared_profiles_use_candidate_ledger_exposure_and_candidate_caps() -> None:
    short = build_default_shortterm_profile()
    long = build_default_longterm_profile()
    short["minimum_total_score"] = 0
    short["maximum_positions"] = 12
    short["maximum_new_buys_per_day"] = 8
    short["maximum_new_buys_per_cycle"] = 4

    low = build_default_allocation_profile()
    low["profile_id"] = "low-dynamic-target"
    low["allocation_parameters"]["ramp_sessions"] = 20
    high = deepcopy(low)
    high["profile_id"] = "high-dynamic-target"
    for point in low["allocation_parameters"]["curve"]:
        point.update(
            {
                "target_exposure_ratio": 0.03,
                "ceiling_ratio": 0.04,
                "daily_hard_buy_ratio": 0.03,
                "rolling_5_buy_ratio": 0.08,
                "rolling_20_buy_ratio": 0.12,
            }
        )
    for point in high["allocation_parameters"]["curve"]:
        point.update(
            {
                "target_exposure_ratio": 0.06,
                "ceiling_ratio": 0.07,
                "daily_hard_buy_ratio": 0.03,
                "rolling_5_buy_ratio": 0.08,
                "rolling_20_buy_ratio": 0.12,
            }
        )

    observations = []
    replay_sessions = []
    open_codes: list[str] = []
    for day in range(1, 22):
        session = f"2026-01-{day:02d}"
        code = f"S{day}"
        observations.extend(
            [
                {
                    **_shared_short_row(session, code, 0),
                    # Historical exposure is verification-only. It must not
                    # drive a candidate profile's next-session cap.
                    "actual_exposure_ratio": 0.95,
                },
                _shared_long_row(session, f"L{day}", 0),
            ]
        )
        replay_sessions.append(
            {
                "date": session,
                "bars": [
                    {
                        "code": existing,
                        "open": 1.5,
                        "high": 1.5,
                        "low": 1.5,
                        "close": 1.5,
                    }
                    for existing in open_codes
                ],
                "buy_orders": [
                    {
                        "order_id": f"{code}-{day}",
                        "code": code,
                        "quantity": 1,
                        "limit_price": 1.5,
                        "fill_price": 1.5,
                        "status": "filled",
                        "stop_loss": 1,
                        "target_1": 3,
                        "target_2": 4,
                        "trailing_stop_pct": 10,
                        "max_holding_sessions": 40,
                    }
                ],
            }
        )
        open_codes.append(code)
    account = _seal_overlay_source(
        {
            "initial_overlay_state": {
                "source": "verified_prior_session_policy",
                "smoothed_market_strength": 100,
                "shortterm": {
                    "minimum_total_score": 55,
                    "maximum_new_buys_per_day": 8,
                    "maximum_new_buys_per_cycle": 4,
                },
                "longterm": {
                    field: long[field]
                    for field in (
                        "minimum_score",
                        "watch_score",
                        "core_score",
                        "add_score",
                    )
                },
            },
            "replay_input": {
                "initial_cash": 1_000,
                "sessions": replay_sessions,
                "policy": {
                    "max_positions": 50,
                    "daily_committed_buy_cap": 1_000,
                    "rolling_5_session_committed_buy_cap": 1_000,
                    "rolling_20_session_committed_buy_cap": 1_000,
                    "buy_cost_bps": 0,
                    "sell_cost_bps": 0,
                },
            },
        },
        "2025-12-31",
    )

    low_result = evaluate_shared_deployment_profile(
        observations,
        low,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=account,
    )
    high_result = evaluate_shared_deployment_profile(
        observations,
        high,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=account,
    )

    low_caps = low_result["account_replay_evidence"][
        "session_allocation_cap_evidence"
    ]
    high_caps = high_result["account_replay_evidence"][
        "session_allocation_cap_evidence"
    ]
    assert low_caps[0]["starting_exposure_ratio"] == 0
    assert low_caps[20]["starting_committed_exposure"] > 0
    assert low_caps[20]["effective_daily_buy_cap_ratio"] == pytest.approx(
        low_caps[20]["target_exposure_ratio"] - low_caps[20]["starting_exposure_ratio"]
    )
    assert high_caps[20]["effective_daily_buy_cap_ratio"] == 0.03
    assert low_result["account_replay_evidence"]["session_allocation_overrides_applied"] is True
    assert high_result["account_replay_evidence"]["session_allocation_overrides_applied"] is True
    assert low_caps[20]["target_exposure_ratio"] == 0.03
    assert high_caps[20]["target_exposure_ratio"] == 0.06


def test_shared_candidate_filter_removes_updates_for_excluded_pending_orders() -> None:
    short = build_default_shortterm_profile()
    long = build_default_longterm_profile()
    profile = build_default_allocation_profile()
    observations = [
        _shared_short_row("2026-01-01", "S1", 0),
        _shared_long_row("2026-01-01", "L1", 0),
        _shared_short_row("2026-01-02", "S2", 0),
        _shared_long_row("2026-01-02", "L2", 0),
    ]
    excluded = _buy_order("EXCLUDED", 1)
    excluded["status"] = "pending"
    combined_window = _seal_overlay_source(
        {
            "initial_overlay_state": {
                "source": "verified_prior_session_policy",
                "smoothed_market_strength": 50,
                "shortterm": {
                    "minimum_total_score": short["minimum_total_score"],
                    "maximum_new_buys_per_day": short[
                        "maximum_new_buys_per_day"
                    ],
                    "maximum_new_buys_per_cycle": short[
                        "maximum_new_buys_per_cycle"
                    ],
                },
                "longterm": {
                    field: long[field]
                    for field in (
                        "minimum_score",
                        "watch_score",
                        "core_score",
                        "add_score",
                    )
                },
            },
            "replay_input": {
                "initial_cash": 1_000,
                "sessions": [
                    {
                        "date": "2026-01-01",
                        "bars": [],
                        "buy_orders": [excluded],
                    },
                    {
                        "date": "2026-01-02",
                        "bars": [],
                        "pending_updates": [
                            {
                                "order_id": excluded["order_id"],
                                "status": "cancelled",
                            }
                        ],
                        "buy_orders": [],
                    },
                ],
                "policy": {
                    "max_positions": 4,
                    "daily_committed_buy_cap": 100,
                    "rolling_5_session_committed_buy_cap": 200,
                    "rolling_20_session_committed_buy_cap": 400,
                    "buy_cost_bps": 0,
                    "sell_cost_bps": 0,
                },
            },
        },
        "2025-12-31",
    )
    common_identity = {
        "universe_membership_fingerprint": "1" * 64,
        "start_position_membership_fingerprint": "2" * 64,
        "end_position_membership_fingerprint": "2" * 64,
        "start_position_state_fingerprint": "3" * 64,
        "end_position_state_fingerprint": "3" * 64,
        "source_window_fingerprint": "8" * 64,
        "source_entry_fingerprint": "d" * 64,
    }
    first_window = {
        **common_identity,
        "status": "complete",
        "prior_session_date": combined_window["prior_session_date"],
        "initial_overlay_state": deepcopy(
            combined_window["initial_overlay_state"]
        ),
        "start_pending_membership_fingerprint": "4" * 64,
        "end_pending_membership_fingerprint": "5" * 64,
        "start_pending_state_fingerprint": "6" * 64,
        "end_pending_state_fingerprint": "7" * 64,
        "account_start": {"equity_krw": 1_000, "cash_krw": 1_000},
        "account_end": {"equity_krw": 1_000, "cash_krw": 1_000},
        "replay_input": {
            **deepcopy(combined_window["replay_input"]),
            "sessions": [
                deepcopy(combined_window["replay_input"]["sessions"][0])
            ],
        },
    }
    second_window = {
        **common_identity,
        "status": "complete",
        "prior_session_date": "2026-01-01",
        "initial_overlay_state": deepcopy(
            combined_window["initial_overlay_state"]
        ),
        "start_pending_membership_fingerprint": "5" * 64,
        "end_pending_membership_fingerprint": "4" * 64,
        "start_pending_state_fingerprint": "7" * 64,
        "end_pending_state_fingerprint": "6" * 64,
        "account_start": {"equity_krw": 1_000, "cash_krw": 1_000},
        "account_end": {"equity_krw": 1_000, "cash_krw": 1_000},
        "replay_input": {
            **deepcopy(combined_window["replay_input"]),
            "sessions": [
                deepcopy(combined_window["replay_input"]["sessions"][1])
            ],
        },
    }
    second_window["initial_overlay_state"]["source_session_date"] = "2026-01-01"
    second_window["initial_overlay_state"]["source_window_end"] = "2026-01-01"
    second_window["initial_overlay_state"]["source_entry_fingerprint"] = "c" * 64
    second_window["initial_overlay_state"]["source_fingerprint"] = _fingerprint(
        {
            key: value
            for key, value in second_window["initial_overlay_state"].items()
            if key != "source_fingerprint"
        }
    )
    account = {"windows": [first_window, second_window]}

    result = evaluate_shared_deployment_profile(
        observations,
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=account,
    )

    evidence = result["account_replay_evidence"]
    assert evidence["completeness"] is True
    assert evidence["excluded_pending_order_count"] == 1
    assert evidence["excluded_pending_update_count"] == 1
    assert not any("pending_update_unknown_order" in item for item in evidence["blockers"])

    untrusted_direct = deepcopy(combined_window)
    untrusted_direct.pop("test_only_direct_evidence", None)
    untrusted_result = evaluate_shared_deployment_profile(
        observations,
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=untrusted_direct,
    )
    assert untrusted_result["account_replay_evidence"]["blockers"] == [
        "shared_candidate_account_window_exact_match_missing"
    ]

    broken_chain = deepcopy(account)
    broken_chain["windows"][1]["start_position_state_fingerprint"] = "9" * 64
    blocked = evaluate_shared_deployment_profile(
        observations,
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=broken_chain,
    )
    assert blocked["account_replay_evidence"]["blockers"] == [
        "shared_candidate_account_window_exact_match_missing"
    ]

    changed_universe = deepcopy(account)
    changed_universe["windows"][1].update(
        {
            "universe_membership_fingerprint": "9" * 64,
            "start_universe_membership_fingerprint": "9" * 64,
            "end_universe_membership_fingerprint": "9" * 64,
            "window_start": "2026-01-02T08:00:00+09:00",
        }
    )
    missing_transition = evaluate_shared_deployment_profile(
        observations,
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=changed_universe,
    )
    assert missing_transition["account_replay_evidence"]["blockers"] == [
        "shared_candidate_account_window_exact_match_missing"
    ]

    transition = {
        "source_session_date": "2026-01-01",
        "target_session_date": "2026-01-02",
        "source_membership_fingerprint": "1" * 64,
        "target_membership_fingerprint": "9" * 64,
        "source_window_fingerprint": "8" * 64,
        "source_entry_fingerprint": "d" * 64,
        "observed_at": "2026-01-02T08:00:00+09:00",
        "no_hindsight": True,
    }
    transition["transition_fingerprint"] = _fingerprint(transition)
    changed_universe["windows"][1]["universe_transition"] = transition
    accepted_transition = evaluate_shared_deployment_profile(
        observations,
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=changed_universe,
    )
    assert accepted_transition["account_replay_evidence"]["completeness"] is True

    dynamic_daily_policy = deepcopy(account)
    dynamic_daily_policy["windows"][1]["replay_input"]["policy"].update(
        {
            "max_positions": 3,
            "daily_committed_buy_cap": 50,
            "rolling_5_session_committed_buy_cap": 150,
            "rolling_20_session_committed_buy_cap": 300,
        }
    )
    accepted_dynamic_policy = evaluate_shared_deployment_profile(
        observations,
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=dynamic_daily_policy,
    )
    dynamic_evidence = accepted_dynamic_policy["account_replay_evidence"]
    assert dynamic_evidence["completeness"] is True
    assert dynamic_evidence["session_cap_overrides_applied"] is True
    assert dynamic_evidence["session_max_position_overrides_applied"] is True

    changed_execution_identity = deepcopy(dynamic_daily_policy)
    changed_execution_identity["windows"][1]["replay_input"]["policy"][
        "sell_cost_bps"
    ] = 1
    rejected_execution_identity = evaluate_shared_deployment_profile(
        observations,
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=changed_execution_identity,
    )
    assert rejected_execution_identity["account_replay_evidence"]["blockers"] == [
        "shared_candidate_account_window_exact_match_missing"
    ]


def test_shared_overlay_source_from_first_or_holdout_session_is_blocked() -> None:
    short = build_default_shortterm_profile()
    long = build_default_longterm_profile()
    profile = build_default_allocation_profile()
    state = {
        "source": "leaked_current_window_state",
        "source_session_date": "2026-01-01",
        "source_window_end": "2026-01-01",
        "smoothed_market_strength": 50,
        "shortterm": {
            "minimum_total_score": short["minimum_total_score"],
            "maximum_new_buys_per_day": short["maximum_new_buys_per_day"],
            "maximum_new_buys_per_cycle": short["maximum_new_buys_per_cycle"],
        },
        "longterm": {
            field: long[field]
            for field in ("minimum_score", "watch_score", "core_score", "add_score")
        },
    }
    state["source_fingerprint"] = _fingerprint(state)
    account = {
        "test_only_direct_evidence": True,
        "prior_session_date": "2026-01-01",
        "initial_overlay_state": state,
        "replay_input": {
            "initial_cash": 1_000,
            "sessions": [
                {"date": "2026-01-01", "bars": [], "buy_orders": []}
            ],
            "policy": {
                "max_positions": 4,
                "daily_committed_buy_cap": 100,
                "rolling_5_session_committed_buy_cap": 200,
                "rolling_20_session_committed_buy_cap": 400,
                "buy_cost_bps": 0,
                "sell_cost_bps": 0,
            },
        },
    }

    result = evaluate_shared_deployment_profile(
        [
            _shared_short_row("2026-01-01", "S1", 0),
            _shared_long_row("2026-01-01", "L1", 0),
        ],
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=account,
    )

    assert result["account_objective"]["status"] == "blocked_incomplete_evidence"
    assert result["account_replay_evidence"]["blockers"] == [
        "shared_candidate_overlay_source_not_immediate_prior_session"
    ]
    assert result["overlay_state_replay"]["initial_state_blocker"] == (
        "shared_candidate_overlay_source_not_immediate_prior_session"
    )

    fingerprint_tampered = deepcopy(account)
    fingerprint_tampered["prior_session_date"] = "2025-12-31"
    fingerprint_tampered["initial_overlay_state"][
        "source_session_date"
    ] = "2025-12-31"
    fingerprint_tampered["initial_overlay_state"][
        "source_window_end"
    ] = "2025-12-31"
    fingerprint_tampered["initial_overlay_state"]["source_fingerprint"] = "f" * 64
    tampered_result = evaluate_shared_deployment_profile(
        [
            _shared_short_row("2026-01-01", "S1", 0),
            _shared_long_row("2026-01-01", "L1", 0),
        ],
        profile,
        shortterm_profile=short,
        longterm_profile=long,
        account_replay_evidence=fingerprint_tampered,
    )
    assert tampered_result["account_replay_evidence"]["blockers"] == [
        "shared_candidate_overlay_source_fingerprint_mismatch"
    ]


def test_effectiveness_audit_rejects_retired_pattern_weight_coordinate() -> None:
    row = {
        **_short_row(
            "2026-01-01",
            "A",
            rs=70,
            pattern=0,
            quality=50,
            result=2,
        ),
        "pattern_name": "UP_CHANNEL",
        "ma_status": "BULLISH",
        "slope20": 0.10,
        "slope60": 0.06,
        "gap_ma20_pct": 1.5,
        "gap_ma60_pct": 2.0,
        "atr": 1.5,
        "pullback_from_20d_high_pct": 5,
        "rebound_from_20d_low_pct": 10,
        "vol_ratio_5_20": 1.2,
        "gap20": 1.5,
        "gap60": 2.0,
        "vol_ratio": 1.2,
    }
    profiles = [
        {
            "profile_id": "baseline",
            "mutation_paths": [],
            "minimum_total_score": 0,
            "round_trip_cost_bps": 0,
        },
        {
            "profile_id": "slope-muted",
            "mutation_paths": [
                "shortterm.scoring.pattern.component_weights.slope20"
            ],
            "minimum_total_score": 0,
            "round_trip_cost_bps": 0,
            "pattern_parameters": {"slope20_weight": 0},
        },
    ]

    result = audit_profile_effects(
        observations=[row],
        profiles=profiles,
        evaluator=evaluate_shortterm_profile,
    )

    assert result["dead_parameter_paths"] == ["shortterm.scoring.pattern.component_weights.slope20"]
    assert result["paths"][0]["status"] == "no_observed_effect"


def test_incomplete_order_lifecycle_is_reported_and_blocks_promotion() -> None:
    rows = [
        {
            "entry_price": 100,
            "exit_price": 102,
            "holding_sessions": 1,
            "outcome_contract": "bounded_stop_target_then_close",
            "portfolio_lifecycle_replayed": False,
            "cash_and_pending_orders_replayed": False,
            "trailing_exit_replayed": False,
            "rs_gap": 5,
            "similarity": 0.8,
            "pattern_name": "UP_CHANNEL",
            "ma_status": "BULLISH",
            "slope20": 0.1,
            "slope60": 0.05,
            "gap_ma20_pct": 1,
            "gap_ma60_pct": 2,
            "atr": 1.5,
            "pullback_from_20d_high_pct": 4,
            "rebound_from_20d_low_pct": 8,
            "vol_ratio_5_20": 1.2,
            "gap20": 1,
            "gap60": 2,
            "vol_ratio": 1.2,
            "short_trade_ratio": 5,
            "short_trade_ratio_5d": 5,
            "short_trade_ratio_20d": 5,
            "loan_change_5d_pct": 1,
        }
    ]

    limitations = _shortterm_replay_limitations(rows)
    lane = _apply_shortterm_replay_gate(
        {
            "status": "auto_live_eligible",
            "shadow_eligible": True,
            "auto_live_allowed": True,
            "blockers": [],
        },
        limitations,
    )

    assert {row["code"] for row in limitations} == {
        "shortterm_portfolio_lifecycle_not_replayed",
        "shortterm_cash_pending_orders_not_replayed",
        "shortterm_trailing_exit_state_not_replayed",
    }
    assert lane["status"] == "rejected"
    assert lane["shadow_eligible"] is False
    assert lane["auto_live_allowed"] is False
    assert {row["code"] for row in lane["blockers"]} == {
        "shortterm_portfolio_lifecycle_not_replayed",
        "shortterm_cash_pending_orders_not_replayed",
        "shortterm_trailing_exit_state_not_replayed",
    }


def test_complete_replay_evidence_does_not_add_a_gate() -> None:
    rows = [
        {
            "entry_price": 100,
            "exit_price": 102,
            "holding_sessions": 1,
            "outcome_contract": "bounded_stop_target_then_close",
            "portfolio_lifecycle_replayed": True,
            "cash_and_pending_orders_replayed": True,
            "trailing_exit_replayed": True,
            "rs_gap": 5,
            "similarity": 0.8,
            "pattern_name": "UP_CHANNEL",
            "ma_status": "BULLISH",
            "slope20": 0.1,
            "slope60": 0.05,
            "gap_ma20_pct": 1,
            "gap_ma60_pct": 2,
            "atr": 1.5,
            "pullback_from_20d_high_pct": 4,
            "rebound_from_20d_low_pct": 8,
            "vol_ratio_5_20": 1.2,
            "gap20": 1,
            "gap60": 2,
            "vol_ratio": 1.2,
            "short_trade_ratio": 5,
            "short_trade_ratio_5d": 5,
            "short_trade_ratio_20d": 5,
            "loan_change_5d_pct": 1,
        }
    ]

    limitations = _shortterm_replay_limitations(rows)
    lane = {
        "status": "auto_live_eligible",
        "shadow_eligible": True,
        "auto_live_allowed": True,
        "blockers": [],
    }

    assert limitations == []
    assert _apply_shortterm_replay_gate(lane, limitations) == lane


def test_walk_forward_selects_on_validation_and_reports_unseen_test() -> None:
    sessions = [f"2026-01-{day:02d}" for day in range(1, 17)]
    rows: list[dict] = []
    for index, session in enumerate(sessions):
        rows.append(
            _short_row(
                session,
                "RS",
                rs=90,
                pattern=10,
                quality=10,
                result=3 if 4 <= index < 8 else (-4 if index >= 8 else 1),
            )
        )
        rows.append(
            _short_row(
                session,
                "PATTERN",
                rs=10,
                pattern=90,
                quality=10,
                result=1 if 4 <= index < 8 else (2 if index >= 8 else 1),
            )
        )
    profiles = [
        {
            "profile_id": "rs",
            "outer_weights": {"lead_lag": 80, "chart_type": 5.0, "trend_structure": 5.0, "quality": 10},
            "minimum_total_score": 0,
            "top_k": 1,
            "round_trip_cost_bps": 0,
            "inactivity_penalty": 0,
        },
        {
            "profile_id": "pattern",
            "outer_weights": {"lead_lag": 10, "chart_type": 40.0, "trend_structure": 40.0, "quality": 10},
            "minimum_total_score": 0,
            "top_k": 1,
            "round_trip_cost_bps": 0,
            "inactivity_penalty": 0,
        },
    ]
    result = run_walk_forward_search(
        observations=rows,
        profiles=profiles,
        evaluator=evaluate_shortterm_profile,
        training_sessions=4,
        validation_sessions=4,
        test_sessions=4,
        minimum_folds=1,
    )

    assert result["status"] == "validated"
    assert result["folds"][0]["selected_profile_id"] == "rs"
    assert result["folds"][0]["selected_profile_payload"] == profiles[0]
    assert len(result["folds"][0]["selected_profile_fingerprint"]) == 64
    assert result["folds"][0]["baseline_test"]["profile_id"] == "rs"
    assert result["consensus_profile_payload"] == profiles[0]
    assert result["selected_profile_payload"] == profiles[0]
    assert result["consensus_ratio"] == 1.0
    assert result["folds"][0]["test"]["cumulative_return_pct"] < 0
    assert result["final_holdout"]["sessions"] == sessions[-4:]
    assert result["final_holdout"]["eligible"] is True
    assert "consensus_test" not in result["folds"][0]


def test_walk_forward_seals_final_holdout_and_evaluates_consensus_once() -> None:
    sessions = [f"2026-02-{day:02d}" for day in range(1, 9)]
    observations = [{"session": session} for session in sessions]
    profiles = [
        {"profile_id": "baseline", "mutation_paths": []},
        {"profile_id": "candidate", "mutation_paths": ["candidate.weight"]},
    ]
    holdout_calls: list[str] = []

    def evaluator(rows: list[dict], profile: dict) -> dict:
        row_sessions = [row["session"] for row in rows]
        if row_sessions == sessions[-2:]:
            holdout_calls.append(profile["profile_id"])
        objective = 2.0 if profile["profile_id"] == "candidate" else 1.0
        return {
            "objective": objective,
            "trade_count": len(rows),
            "cumulative_return_pct": objective,
            "max_drawdown_pct": 0.0,
        }

    result = run_walk_forward_search(
        observations=observations,
        profiles=profiles,
        evaluator=evaluator,
        training_sessions=2,
        validation_sessions=2,
        test_sessions=2,
        minimum_folds=1,
    )

    assert result["status"] == "validated"
    assert result["consensus_profile_id"] == "candidate"
    assert result["final_holdout"]["sessions"] == sessions[-2:]
    assert holdout_calls.count("candidate") == 1
    assert holdout_calls.count("baseline") == 1
    development_fold_sessions = {
        session
        for fold in result["folds"]
        for phase_sessions in fold["sessions"].values()
        for session in phase_sessions
    }
    assert development_fold_sessions.isdisjoint(result["final_holdout"]["sessions"])
    assert all("consensus_test" not in fold for fold in result["folds"])


def test_walk_forward_uses_training_confirmed_profile_within_near_best_band() -> None:
    observations = [
        {"session": "2026-01-01", "phase": "training"},
        {"session": "2026-01-02", "phase": "validation"},
        {"session": "2026-01-03", "phase": "test"},
        {"session": "2026-01-04", "phase": "holdout"},
    ]
    profiles = [
        {
            "profile_id": "validation-spike",
            "mutation_paths": [],
            "near_best_validation_tolerance_ratio": 0.02,
            "near_best_validation_tolerance_absolute": 0.0,
        },
        {
            "profile_id": "stable-near-best",
            "mutation_paths": ["example.stable"],
            "near_best_validation_tolerance_ratio": 0.02,
            "near_best_validation_tolerance_absolute": 0.0,
        },
    ]

    def evaluator(rows: list[dict], profile: dict) -> dict:
        phase = rows[0]["phase"]
        if profile["profile_id"] == "validation-spike":
            objective = {
                "training": 1.0,
                "validation": 10.0,
                "test": -2.0,
                "holdout": -3.0,
            }[phase]
        else:
            objective = {
                "training": 8.0,
                "validation": 9.9,
                "test": 3.0,
                "holdout": 4.0,
            }[phase]
        return {
            "objective": objective,
            "trade_count": 1,
            "cumulative_return_pct": objective,
            "max_drawdown_pct": min(0.0, objective),
        }

    result = run_walk_forward_search(
        observations=observations,
        profiles=profiles,
        evaluator=evaluator,
        training_sessions=1,
        validation_sessions=1,
        test_sessions=1,
        minimum_folds=1,
    )

    fold = result["folds"][0]
    assert fold["selected_profile_id"] == "stable-near-best"
    assert fold["selection_policy"]["mode"] == "robust_near_best"
    assert fold["selection_policy"]["near_best_candidate_count"] == 2
    assert result["account_replay_evidence"]["status"] == "unavailable"
    assert result["near_maximum_profit_claim"]["eligible"] is False
    assert result["final_holdout"]["test"]["objective"] == 4.0


def test_walk_forward_builds_internal_optimizer_and_holdout_proof() -> None:
    observations = [
        {"session": "2026-01-01", "phase": "training"},
        {"session": "2026-01-02", "phase": "validation"},
        {"session": "2026-01-03", "phase": "test"},
        {"session": "2026-01-04", "phase": "holdout"},
    ]
    complete_account = {
        "status": "complete",
        "completeness": True,
        "blockers": [],
        "initial_equity": 1_000,
        "ending_equity": 1_010,
        "net_return_pct": 1.0,
        "max_drawdown_pct": 0.0,
        "account_pnl_evaluable": True,
    }

    def evaluator(rows: list[dict], profile: dict) -> dict:
        return {
            "objective": 1.0,
            "trade_count": 1,
            "account_replay_evidence": complete_account,
        }

    result = run_walk_forward_search(
        observations=observations,
        profiles=[{"profile_id": "complete", "mutation_paths": []}],
        evaluator=evaluator,
        training_sessions=1,
        validation_sessions=1,
        test_sessions=1,
        minimum_folds=1,
    )

    assert result["status"] == "validated"
    assert result["account_replay_evidence"]["status"] == "complete"
    assert result["near_maximum_profit_claim"]["eligible"] is True
    optimizer = result["optimizer_coverage_evidence"]
    assert optimizer["bounded_candidate_count"] == 1
    assert optimizer["evaluated_candidate_count"] == 1
    assert optimizer["coverage_ratio"] == 1.0
    assert optimizer["selection_completed_before_holdout_evaluation"] is True
    assert result["final_holdout"]["sessions"] == ["2026-01-04"]
    assert set(result["final_holdout"]["sessions"]).isdisjoint(
        optimizer["development_sessions"]
    )
    assert optimizer["holdout_sessions"] == ["2026-01-04"]
    assert result["folds"][0]["near_maximum_profit_claim"]["eligible"] is True


def test_walk_forward_near_maximum_profit_claim_requires_optimizer_and_holdout_proof() -> None:
    observations = [
        {"session": "2026-01-01"},
        {"session": "2026-01-02"},
        {"session": "2026-01-03"},
        {"session": "2026-01-04"},
    ]
    profile = {"profile_id": "complete", "mutation_paths": []}
    complete_account = {
        "status": "complete",
        "completeness": True,
        "blockers": [],
        "initial_equity": 1_000,
        "ending_equity": 1_010,
        "net_return_pct": 1.0,
        "max_drawdown_pct": 0.0,
        "account_pnl_evaluable": True,
    }

    def evaluator(rows: list[dict], current_profile: dict) -> dict:
        return {
            "objective": 1.0,
            "trade_count": 1,
            "account_replay_evidence": complete_account,
        }

    result = run_walk_forward_search(
        observations=observations,
        profiles=[profile],
        evaluator=evaluator,
        training_sessions=1,
        validation_sessions=1,
        test_sessions=1,
        minimum_folds=1,
    )

    assert result["near_maximum_profit_claim"]["eligible"] is True
    assert result["near_maximum_profit_claim"]["claim_scope"] == "bounded_evaluated_search_only"
    assert result["near_maximum_profit_claim"]["optimizer_coverage_evidence"]["coverage_ratio"] == 1.0


def test_external_optimizer_rows_only_validate_internal_candidate_identity() -> None:
    observations = [
        {"session": "2026-01-01"},
        {"session": "2026-01-02"},
        {"session": "2026-01-03"},
        {"session": "2026-01-04"},
    ]
    profile = {"profile_id": "complete", "mutation_paths": []}
    complete_account = {
        "status": "complete",
        "completeness": True,
        "blockers": [],
        "initial_equity": 1_000,
        "ending_equity": 1_010,
        "net_return_pct": 1.0,
        "max_drawdown_pct": 0.0,
        "account_pnl_evaluable": True,
    }

    def evaluator(rows: list[dict], current_profile: dict) -> dict:
        return {"objective": 1.0, "trade_count": 1, "account_replay_evidence": complete_account}

    result = run_walk_forward_search(
        observations=observations,
        profiles=[profile],
        evaluator=evaluator,
        training_sessions=1,
        validation_sessions=1,
        test_sessions=1,
        minimum_folds=1,
        optimizer_coverage_evidence=_optimizer_proof(
            profile,
            evaluated_candidate_count=80,
            selected_objective=8.0,
            holdout_is_independent=False,
            selected_profile_fingerprint="f" * 64,
            holdout_profile_fingerprint="f" * 64,
        ),
    )

    blockers = result["near_maximum_profit_claim"]["blockers"]
    assert result["near_maximum_profit_claim"]["eligible"] is False
    assert result["optimizer_coverage_evidence"]["coverage_ratio"] == 1.0
    assert "external_optimizer_bounded_candidate_identity_mismatch" in blockers
    assert "external_optimizer_selected_profile_fingerprint_mismatch" in blockers
    assert "external_optimizer_holdout_profile_fingerprint_mismatch" in blockers


def test_walk_forward_rejects_fold_with_insufficient_unseen_test_evidence() -> None:
    observations = [
        {"session": "2026-01-01", "phase": "training"},
        {"session": "2026-01-02", "phase": "validation"},
        {"session": "2026-01-03", "phase": "test"},
        {"session": "2026-01-04", "phase": "holdout"},
    ]

    def evaluator(rows: list[dict], profile: dict) -> dict:
        phase = rows[0]["phase"]
        return {
            "objective": 1.0,
            "trade_count": 30 if phase != "test" else 12,
            "cumulative_return_pct": 1.0,
            "max_drawdown_pct": 0.0,
        }

    result = run_walk_forward_search(
        observations=observations,
        profiles=[{"profile_id": "baseline", "mutation_paths": []}],
        evaluator=evaluator,
        training_sessions=1,
        validation_sessions=1,
        test_sessions=1,
        minimum_folds=1,
        minimum_evidence_count=30,
    )

    fold = result["folds"][0]
    assert result["status"] == "needs_evidence"
    assert result["evaluated_fold_count"] == 0
    assert fold["status"] == "insufficient_test_evidence"
    assert fold["test_evidence_count"] == 12
    assert fold["minimum_test_evidence_count"] == 30


def test_longterm_evaluation_reports_all_horizons_and_benchmark_excess() -> None:
    rows = [
        {
            "session": "2026-01-31",
            "code": "A",
            "industry_turnaround_score": 80,
            "stock_recovery_score": 70,
            "liquidity_stability_score": 60,
            "anomaly_risk_penalty": 2,
            "future_return_1m_pct": 3,
            "future_return_3m_pct": 9,
            "future_return_6m_pct": 14,
            "benchmark_return_1m_pct": 1,
            "benchmark_return_3m_pct": 4,
            "benchmark_return_6m_pct": 8,
            "score_input_ready": True,
            "data_ready": True,
        }
    ]
    result = evaluate_longterm_profile(
        rows,
        {
            "profile_id": "long",
            "outer_weights": {
                "industry_turnaround": 60,
                "stock_recovery": 25,
                "liquidity_stability": 15,
            },
            "minimum_score": 58,
            "round_trip_cost_bps": 60,
            "turnover_penalty": 0,
        },
    )

    assert result["candidate_count"] == 1
    assert result["average_net_return_pct"]["3m"] == 8.4
    assert result["average_benchmark_excess_return_pct"]["3m"] == 4.4


def test_longterm_core_score_changes_observed_research_state() -> None:
    row = {
        "session": "2026-01-31",
        "code": "A",
        "industry_turnaround_score": 70,
        "stock_recovery_score": 70,
        "liquidity_stability_score": 70,
        "future_return_3m_pct": 2,
        "benchmark_return_3m_pct": 1,
        "score_input_ready": True,
        "data_ready": True,
    }
    standard = evaluate_longterm_profile(
        [row],
        {
            "add_score": 60,
            "core_score": 72,
            "round_trip_cost_bps": 0,
        },
    )
    core = evaluate_longterm_profile(
        [row],
        {
            "add_score": 60,
            "core_score": 68,
            "round_trip_cost_bps": 0,
        },
    )

    assert standard["action_counts"]["NEW_ELIGIBLE"] == 1
    assert core["action_counts"]["NEW_CORE_ELIGIBLE"] == 1
    assert standard["limits"]["core_score"] == 72
    assert core["limits"]["core_score"] == 68


def test_longterm_harness_consumes_inner_parameters_and_price_sell_evidence() -> None:
    row = {
        "session": "2026-01-31",
        "code": "A",
        "industry_turnaround_score": 0,
        "stock_recovery_score": 0,
        "liquidity_stability_score": 0,
        "industry_return_3m": 10,
        "industry_return_6m": 12,
        "industry_return_12m": 15,
        "industry_breadth_positive": 60,
        "industry_long_ma_above": 55,
        "industry_rs_score": 65,
        "stock_return_3m": 8,
        "stock_return_6m": 12,
        "stock_return_12m": 15,
        "above_ma120": True,
        "cycle_phase": "early_turn",
        "stock_rs_score": 65,
        "gap20": 2,
        "gap60": 4,
        "vol_ratio": 1.3,
        "atr": 3,
        "has_average_trading_value": True,
        "anomaly_risk_penalty": 10,
        "future_return_1m_pct": 3,
        "future_return_3m_pct": 9,
        "future_return_6m_pct": 14,
        "benchmark_return_1m_pct": 1,
        "benchmark_return_3m_pct": 4,
        "benchmark_return_6m_pct": 8,
        "score_input_ready": True,
        "data_ready": True,
        "held": True,
        "holding_sessions": 30,
    }
    baseline = evaluate_longterm_profile(
        [row],
        {
            "minimum_score": 0,
            "add_score": 0,
            "round_trip_cost_bps": 0,
        },
    )
    mutated = evaluate_longterm_profile(
        [row],
        {
            "minimum_score": 0,
            "add_score": 0,
            "round_trip_cost_bps": 0,
            "longterm_scoring_parameters": {
                "industry": {"return_3m_multiplier": 0},
                "stock_recovery": {"early_turn_bonus": 0},
                "liquidity_stability": {"atr_stable_bonus": 0},
            },
        },
    )
    confirmed_exit = evaluate_longterm_profile(
        [
            {
                **row,
                "price_exit_confirmed": True,
                "trade_decision": "exit", "base_close": 100,
                "price_as_of_date": "2026-01-31", "feature_as_of_date": "2026-01-31",
                "return_5d_pct": -2, "return_1m_pct": -3, "return_3m_pct": 1,
                "industry_turnaround_score": 0,
                "stock_recovery_score": 0,
                "liquidity_stability_score": 0,
                "industry_return_3m": None,
                "industry_return_6m": None,
                "industry_return_12m": None,
                "stock_return_3m": None,
                "stock_return_6m": None,
                "stock_return_12m": None,
                "vol_ratio": None,
                "atr": None,
            }
        ],
        {
            "minimum_score": 0,
            "exit_score": 40,
            "minimum_holding_sessions": 20,
            "round_trip_cost_bps": 0,
        },
    )

    assert baseline["candidate_count"] == 1
    assert mutated["candidate_count"] == 1
    assert baseline["selected_total_scores"] != mutated["selected_total_scores"]
    assert confirmed_exit["candidate_count"] == 0
    assert confirmed_exit["action_counts"]["EXIT"] == 1


def test_longterm_harness_recomputes_anomaly_from_raw_components() -> None:
    row = {
        "session": "2026-01-31",
        "code": "A",
        "industry_turnaround_score": 70,
        "stock_recovery_score": 70,
        "liquidity_stability_score": 70,
        "anomaly_risk_penalty": 1,
        "short_trade_ratio": 25,
        "short_trade_ratio_5d": 25,
        "short_trade_ratio_20d": 25,
        "loan_change_5d_pct": 30,
        "future_return_3m_pct": 2,
        "benchmark_return_3m_pct": 1,
        "score_input_ready": True,
        "data_ready": True,
    }
    baseline = evaluate_longterm_profile(
        [row],
        {
            "add_score": 0,
            "round_trip_cost_bps": 0,
            "max_penalty": 10,
            "anomaly_parameters": {
                "short_window_weights": {
                    "today": 50,
                    "five_day": 30,
                    "twenty_day": 20,
                },
                "composite_weights": {
                    "short_flow": 85,
                    "loan_balance": 15,
                },
            },
        },
    )
    muted = evaluate_longterm_profile(
        [row],
        {
            "add_score": 0,
            "round_trip_cost_bps": 0,
            "max_penalty": 0,
            "anomaly_parameters": {
                "short_window_weights": {
                    "today": 100,
                    "five_day": 0,
                    "twenty_day": 0,
                },
                "composite_weights": {
                    "short_flow": 100,
                    "loan_balance": 0,
                },
            },
        },
    )

    assert baseline["selected_total_scores"] != muted["selected_total_scores"]
    assert baseline["anomaly_parameter_evidence"] == {
        "status": "recomputed_from_raw_components",
        "raw_component_row_count": 1,
        "fallback_penalty_row_count": 0,
    }


def test_longterm_harness_marks_anomaly_parameters_untested_without_raw_components() -> None:
    row = {
        "session": "2026-01-31",
        "code": "A",
        "industry_turnaround_score": 70,
        "stock_recovery_score": 70,
        "liquidity_stability_score": 70,
        "anomaly_risk_penalty": 4,
        "future_return_3m_pct": 2,
        "benchmark_return_3m_pct": 1,
        "score_input_ready": True,
        "data_ready": True,
    }
    result = evaluate_longterm_profile(
        [row],
        {
            "add_score": 0,
            "round_trip_cost_bps": 0,
            "max_penalty": 0,
        },
    )

    assert result["selected_total_scores"] == [66.0]
    assert result["anomaly_parameter_evidence"] == {
        "status": "untested_raw_components_missing",
        "raw_component_row_count": 0,
        "fallback_penalty_row_count": 1,
    }


def test_longterm_anomaly_search_paths_have_observed_effect_with_raw_evidence() -> None:
    profiles = build_longterm_coordinate_profiles()
    anomaly_profiles = [
        profile
        for profile in profiles
        if not profile.get("mutation_paths")
        or str(profile["mutation_paths"][0]).startswith("anomaly.")
    ]
    rows = [
        {
            "session": "2026-01-31",
            "code": str(index),
            "industry_turnaround_score": 90,
            "stock_recovery_score": 90,
            "liquidity_stability_score": 90,
            "short_trade_ratio": today,
            "short_trade_ratio_5d": five_day,
            "short_trade_ratio_20d": twenty_day,
            "loan_change_5d_pct": loan,
            "future_return_3m_pct": 2,
            "benchmark_return_3m_pct": 1,
            "score_input_ready": True,
            "data_ready": True,
        }
        for index, (today, five_day, twenty_day, loan) in enumerate(
            (
                (12, 25, 38, 15),
                (25, 10, 40, 30),
                (38, 20, 12, 48),
            )
        )
    ]

    result = audit_profile_effects(
        observations=rows,
        profiles=anomaly_profiles,
        evaluator=evaluate_longterm_profile,
    )

    assert result["status"] == "effective"
    assert result["dead_parameter_paths"] == []
    assert {row["parameter_path"] for row in result["paths"]} == {
        "anomaly.composite_weights",
        "anomaly.max_penalty",
        "anomaly.risk_range_scale",
        "anomaly.short_window_weights",
    }


def test_longterm_anomaly_search_paths_are_dead_without_raw_evidence() -> None:
    profiles = build_longterm_coordinate_profiles()
    anomaly_profiles = [
        profile
        for profile in profiles
        if not profile.get("mutation_paths")
        or str(profile["mutation_paths"][0]).startswith("anomaly.")
    ]
    result = audit_profile_effects(
        observations=[
            {
                "session": "2026-01-31",
                "code": "A",
                "industry_turnaround_score": 90,
                "stock_recovery_score": 90,
                "liquidity_stability_score": 90,
                "anomaly_risk_penalty": 4,
                "future_return_3m_pct": 2,
                "benchmark_return_3m_pct": 1,
                "score_input_ready": True,
                "data_ready": True,
            }
        ],
        profiles=anomaly_profiles,
        evaluator=evaluate_longterm_profile,
    )

    assert result["status"] == "dead_parameters_detected"
    assert set(result["dead_parameter_paths"]) == {
        "anomaly.composite_weights",
        "anomaly.max_penalty",
        "anomaly.risk_range_scale",
        "anomaly.short_window_weights",
    }


def test_longterm_harness_consumes_sector_rebalance_and_holding_limits() -> None:
    rows = [
        {
            "session": "2026-01-31",
            "code": code,
            "sector": "ONE",
            "industry_turnaround_score": 90,
            "stock_recovery_score": 90,
            "liquidity_stability_score": 90,
            "anomaly_risk_penalty": 0,
            "future_return_3m_pct": 2,
            "benchmark_return_3m_pct": 1,
            "score_input_ready": True,
            "data_ready": True,
            "rebalance_due": True,
        }
        for code in ("A", "B", "C")
    ]
    result = evaluate_longterm_profile(
        rows,
        {
            "add_score": 50,
            "maximum_positions": 10,
            "maximum_single_position_ratio": 0.10,
            "maximum_sector_ratio": 0.20,
            "round_trip_cost_bps": 0,
        },
    )
    not_due = evaluate_longterm_profile(
        [{**row, "rebalance_due": False} for row in rows],
        {
            "add_score": 50,
            "maximum_positions": 10,
            "maximum_single_position_ratio": 0.10,
            "maximum_sector_ratio": 0.30,
            "round_trip_cost_bps": 0,
        },
    )

    assert result["candidate_count"] == 2
    assert not_due["candidate_count"] == 0


def test_insufficient_walk_forward_data_fails_closed() -> None:
    folds = build_walk_forward_folds(
        ["2026-01-01", "2026-01-02"],
        training_sessions=2,
        validation_sessions=1,
        test_sessions=1,
    )
    result = run_walk_forward_search(
        observations=[],
        profiles=[],
        evaluator=evaluate_shortterm_profile,
        training_sessions=2,
        validation_sessions=1,
        test_sessions=1,
        minimum_folds=3,
    )

    assert folds == []
    assert result["status"] == "needs_evidence"
    assert result["selected_profile_id"] is None


def test_combined_metrics_preserve_short_and_long_evidence() -> None:
    result = evaluate_combined_metrics(
        {"objective": 4},
        {"objective": 2},
        shortterm_weight=0.6,
    )

    assert result["combined_objective"] == 3.2
    assert result["verdict"] == "usable_for_profile_comparison"
    assert result["account_replay_evidence"]["status"] == "unavailable"
    assert result["near_maximum_profit_claim"]["eligible"] is False


def test_combined_near_maximum_profit_claim_requires_both_complete_ledgers() -> None:
    complete = {
        "status": "complete",
        "completeness": True,
        "blockers": [],
        "initial_equity": 1_000,
        "ending_equity": 1_010,
        "net_return_pct": 1.0,
        "max_drawdown_pct": 0.0,
        "account_pnl_evaluable": True,
    }
    incomplete = {
        "status": "incomplete",
        "completeness": False,
        "blockers": ["missing_longterm_positions"],
        "account_pnl_evaluable": False,
    }

    blocked = evaluate_combined_metrics(
        {"objective": 4, "account_replay_evidence": complete},
        {"objective": 2, "account_replay_evidence": incomplete},
    )
    eligible = evaluate_combined_metrics(
        {"objective": 4, "account_replay_evidence": complete},
        {"objective": 2, "account_replay_evidence": complete},
        optimizer_coverage_evidence=_optimizer_proof(
            {
                "shortterm_profile_id": "unnamed",
                "longterm_profile_id": "unnamed",
                "shortterm_weight": 0.5,
                "longterm_weight": 0.5,
            }
        ),
    )

    assert blocked["near_maximum_profit_claim"]["eligible"] is False
    assert "missing_longterm_positions" in blocked["near_maximum_profit_claim"]["blockers"]
    assert eligible["account_replay_evidence"]["status"] == "complete"
    assert eligible["near_maximum_profit_claim"]["eligible"] is True
