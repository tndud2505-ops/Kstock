from __future__ import annotations

import hashlib
import json

from domains.strategy_parameters.evaluation_harness import (
    build_walk_forward_folds,
    evaluate_combined_metrics,
    evaluate_longterm_profile,
    evaluate_shortterm_profile,
    run_walk_forward_search,
)
from domains.strategy_parameters.effectiveness_audit import audit_profile_effects
from domains.strategy_parameters.profile_search import (
    build_longterm_coordinate_profiles,
)
from scripts.run_trading_parameter_harness import (
    _apply_shortterm_replay_gate,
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
    return {
        "session": session,
        "code": code,
        "rs_score": rs,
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
            "outer_weights": {"rs": 50, "pattern": 35, "quality": 15},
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
        "rs_gap": 10,
        "similarity": 0.8,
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
            "outer_weights": {"rs": 50, "pattern": 35, "quality": 15},
            "minimum_total_score": 0,
            "max_penalty": 10,
        },
    )
    mutated = evaluate_shortterm_profile(
        [row],
        {
            "outer_weights": {"rs": 50, "pattern": 35, "quality": 15},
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


def test_effectiveness_audit_observes_pattern_parameter_through_raw_path() -> None:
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

    assert result["dead_parameter_paths"] == []
    assert result["paths"] == [
        {
            "parameter_path": (
                "shortterm.scoring.pattern.component_weights.slope20"
                ),
                "status": "effective",
                "effect_level": "score_changed",
                "candidate_profile_count": 1,
            "distinct_result_count": 1,
        }
    ]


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
            "outer_weights": {"rs": 80, "pattern": 10, "quality": 10},
            "minimum_total_score": 0,
            "top_k": 1,
            "round_trip_cost_bps": 0,
            "inactivity_penalty": 0,
        },
        {
            "profile_id": "pattern",
            "outer_weights": {"rs": 10, "pattern": 80, "quality": 10},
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


def test_complete_account_replay_alone_does_not_allow_near_maximum_profit_claim() -> None:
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
    assert result["near_maximum_profit_claim"]["eligible"] is False
    assert "optimizer_coverage_evidence_unavailable" in result["near_maximum_profit_claim"]["blockers"]
    assert result["folds"][0]["near_maximum_profit_claim"]["eligible"] is False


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
        optimizer_coverage_evidence=_optimizer_proof(profile),
    )

    assert result["near_maximum_profit_claim"]["eligible"] is True
    assert result["near_maximum_profit_claim"]["claim_scope"] == "bounded_evaluated_search_only"
    assert result["near_maximum_profit_claim"]["optimizer_coverage_evidence"]["coverage_ratio"] == 1.0


def test_optimizer_claim_blocks_partial_search_excess_regret_and_nonindependent_holdout() -> None:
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
    assert "optimizer_bounded_search_coverage_incomplete" in blockers
    assert "optimizer_observed_regret_exceeds_bound" in blockers
    assert "optimizer_holdout_independence_not_proven" in blockers
    assert "optimizer_selected_profile_identity_mismatch" in blockers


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
