from __future__ import annotations

from dataclasses import replace
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest

from domains.longterm.rebalance_logic_domain import build_rebalance_plan
from domains.longterm.research_service_application import LongTermResearchService
from domains.longterm.scoring_policy import (
    DEFAULT_LONGTERM_SCORE_PROFILE,
    LongTermPortfolioProfile,
    LongTermScoreProfile,
    compute_longterm_score,
    longterm_portfolio_profile_from_parameters,
    longterm_score_profile_from_parameters,
)
from shared.models.recommendation import RecommendationRowData


def _held_longterm_position(code: str, *, qty: int = 10) -> dict:
    return {
        "code": code,
        "name": code,
        "qty": qty,
        "avg_price": 80_000,
        "current_price": 80_000,
        "holding_sessions": 20,
        "strategy_scope": "longterm",
    }


def _board_without_target_allocation(
    *,
    code: str,
    trade_decision: str,
    risk_flags: list[str],
    price_trigger_confirmed: bool = False,
) -> dict:
    price_trigger_key = (
        "price_trim_confirmed"
        if trade_decision == "trim_hold"
        else "price_exit_confirmed"
    )
    return {
        "generated_at": "2026-07-31T18:05:00+09:00",
        "source_session_date": "2026-07-31",
        "candidates": [
            {
                "code": code,
                "name": code,
                "sector": "semiconductor",
                "trade_decision": trade_decision,
                "risk_flags": risk_flags,
                "close": 80_000,
                price_trigger_key: price_trigger_confirmed,
                "price_as_of_date": "2026-07-31", "feature_as_of_date": "2026-07-31",
                "return_5d_pct": -2 if price_trigger_confirmed else 2,
                "return_1m_pct": -3 if price_trigger_confirmed else 3, "return_3m_pct": 1,
            }
        ],
        "scenario_review": {
            "scenarios": [
                {
                    "scenario_id": "quality_core_monthly",
                    "max_single_weight_pct": 10.0,
                    "allocations": [],
                }
            ]
        },
    }


def test_anomaly_flags_cannot_turn_allocation_exclusion_into_a_sell() -> None:
    for flag in ("short_sale_pressure", "loan_balance_pressure"):
        code = "005930" if flag == "short_sale_pressure" else "000660"
        plan = build_rebalance_plan(
            board=_board_without_target_allocation(
                code=code,
                trade_decision="buy_or_hold",
                risk_flags=[flag],
            ),
            positions=[_held_longterm_position(code)],
            total_equity_krw=20_000_000,
            available_cash_krw=10_000_000,
        )

        action = plan["actions"][0]
        assert action["action"] == "HOLD_NO_ADD"
        assert action["qty"] == 0
        assert action["current_qty"] == action["target_qty"] == 10
        assert action["reason"] == "not_in_target_allocations_hold_no_add"


def test_only_explicit_trim_or_exit_can_sell_a_non_target_holding() -> None:
    expectations = {
        "watch_only": ("HOLD_NO_ADD", 0),
        "buy_or_hold": ("HOLD_NO_ADD", 0),
        "buy_or_add": ("HOLD_NO_ADD", 0),
        "trim_hold": ("SELL", 5),
        "exit": ("SELL", 10),
    }
    for trade_decision, expected in expectations.items():
        plan = build_rebalance_plan(
            board=_board_without_target_allocation(
                code="005930",
                trade_decision=trade_decision,
                risk_flags=[],
                price_trigger_confirmed=trade_decision in {"trim_hold", "exit"},
            ),
            positions=[_held_longterm_position("005930")],
            total_equity_krw=20_000_000,
            available_cash_krw=10_000_000,
        )
        action = plan["actions"][0]
        assert (action["action"], action["qty"]) == expected


def test_default_longterm_outer_score_preserves_60_25_15_minus_penalty() -> None:
    score = compute_longterm_score(
        industry_turnaround_score=80,
        stock_recovery_score=60,
        liquidity_risk_score=40,
        anomaly_risk_penalty=7,
        profile=DEFAULT_LONGTERM_SCORE_PROFILE,
    )

    assert score == 62.0


def test_outer_weight_mutation_changes_pure_score_and_research_consumer() -> None:
    industry_profile = LongTermScoreProfile(
        industry_turnaround_weight=100,
        stock_recovery_weight=0,
        liquidity_risk_weight=0,
    )
    recovery_profile = LongTermScoreProfile(
        industry_turnaround_weight=0,
        stock_recovery_weight=100,
        liquidity_risk_weight=0,
    )
    pure_industry = compute_longterm_score(
        industry_turnaround_score=80,
        stock_recovery_score=40,
        liquidity_risk_score=20,
        anomaly_risk_penalty=0,
        profile=industry_profile,
    )
    pure_recovery = compute_longterm_score(
        industry_turnaround_score=80,
        stock_recovery_score=40,
        liquidity_risk_score=20,
        anomaly_risk_penalty=0,
        profile=recovery_profile,
    )
    assert pure_industry == 80.0
    assert pure_recovery == 40.0

    row = RecommendationRowData(
        rank=1,
        total_score=70,
        signal_state="RESEARCH_ONLY",
        code="005930",
        name="Samsung Electronics",
        group_key="semiconductor",
        pattern_name="LONGTERM_UNIVERSE",
        pattern_score=0,
        rs_score=50,
        quality_score=50,
        reason="test",
        atr=3.0,
        vol_ratio=1.2,
    )
    metrics = {
        "available": True,
        "return_5d_pct": 2.0,
        "return_1m_pct": 4.0,
        "return_3m_pct": 5.0,
        "return_6m_pct": 8.0,
        "return_12m_pct": 12.0,
        "above_ma120": True,
        "avg_trading_value_20": 1_000_000_000,
        "max_drawdown_6m_pct": -10.0,
        "volatility_60d_pct": 20.0,
    }
    sector = {
        "sector_rotation_score": 80.0,
        "industry_state": "uptrend",
        "return_5d_pct": 2.0,
        "return_1m_pct": 4.0,
        "return_3m_pct": 5.0,
    }
    classification = {
        "is_classified": True,
        "sector": row.group_key,
        "confidence": 0.9,
        "industry": "semiconductor",
        "sub_industry": "memory",
        "value_chain": "chip",
        "theme_tags": [],
    }

    def consumer_score(profile: LongTermScoreProfile) -> dict:
        service = LongTermResearchService(
            daily_cache_dir=".",
            taxonomy_path=None,
            theme_taxonomy_path=None,
            news_topic_taxonomy_path=None,
            issue_policy_path=None,
            score_profile=profile,
        )
        return service._build_candidates(
            [row],
            {row.code: metrics},
            {row.group_key: sector},
            [],
            {row.code: classification},
        )[0]

    industry_candidate = consumer_score(industry_profile)
    recovery_candidate = consumer_score(recovery_profile)

    assert industry_candidate["longterm_score"] == 80.0
    assert recovery_candidate["longterm_score"] != 80.0
    assert (
        industry_candidate["score_breakdown"]["industry_turnaround_weight"]
        == 100.0
    )
    assert (
        recovery_candidate["score_breakdown"]["stock_recovery_weight"]
        == 100.0
    )


def test_inner_score_profile_mutations_are_consumed_by_research_service() -> None:
    default_service = LongTermResearchService(
        daily_cache_dir=".",
        taxonomy_path=None,
        theme_taxonomy_path=None,
        news_topic_taxonomy_path=None,
        issue_policy_path=None,
    )
    mutated_profile = replace(
        DEFAULT_LONGTERM_SCORE_PROFILE,
        industry=replace(
            DEFAULT_LONGTERM_SCORE_PROFILE.industry,
            return_3m_multiplier=0.0,
        ),
        recovery=replace(
            DEFAULT_LONGTERM_SCORE_PROFILE.recovery,
            above_ma120_bonus=0.0,
        ),
        liquidity=replace(
            DEFAULT_LONGTERM_SCORE_PROFILE.liquidity,
            volume_strong_bonus=0.0,
        ),
    )
    mutated_service = LongTermResearchService(
        daily_cache_dir=".",
        taxonomy_path=None,
        theme_taxonomy_path=None,
        news_topic_taxonomy_path=None,
        issue_policy_path=None,
        score_profile=mutated_profile,
    )
    industry_inputs = {
        "return_3m": 5.0,
        "return_6m": 8.0,
        "return_12m": 12.0,
        "breadth_positive": 60.0,
        "long_ma_above": 70.0,
        "rs_score": 65.0,
    }
    row = RecommendationRowData(
        rank=1,
        total_score=70,
        signal_state="RESEARCH_ONLY",
        code="005930",
        name="Samsung Electronics",
        group_key="semiconductor",
        pattern_name="LONGTERM_UNIVERSE",
        pattern_score=0,
        rs_score=50,
        quality_score=50,
        reason="test",
        atr=3.0,
        vol_ratio=1.2,
    )
    metrics = {
        "return_5d_pct": 2.0,
        "return_1m_pct": 4.0,
        "return_3m_pct": 5.0,
        "return_6m_pct": 8.0,
        "return_12m_pct": 12.0,
        "above_ma120": True,
        "avg_trading_value_20": 1_000_000_000,
    }

    default_industry = default_service._industry_turnaround_score(
        **industry_inputs
    )
    mutated_industry = mutated_service._industry_turnaround_score(
        **industry_inputs
    )
    default_recovery = default_service._stock_recovery_score(row, metrics)
    mutated_recovery = mutated_service._stock_recovery_score(row, metrics)
    default_liquidity = default_service._liquidity_risk_score(row, metrics)
    mutated_liquidity = mutated_service._liquidity_risk_score(row, metrics)

    assert default_industry == 73.45
    assert mutated_industry == 69.7
    assert default_recovery == 67.1
    assert mutated_recovery == 62.1
    assert default_liquidity == 96.0
    assert mutated_liquidity == 84.0


def test_runtime_profile_mapping_consumes_outer_and_nested_longterm_parameters() -> None:
    mapped = longterm_score_profile_from_parameters(
        {
            "outer_weights": {
                "industry_turnaround": 10,
                "stock_recovery": 70,
                "liquidity_stability": 20,
            },
            "longterm_scoring_parameters": {
                "industry": {"base_score": 12},
                "stock_recovery": {"above_ma120_bonus": 30},
                "liquidity_stability": {"volume_strong_bonus": 25},
            },
        }
    )

    assert mapped.percentage_weights() == {
        "industry_turnaround_weight": 10.0,
        "stock_recovery_weight": 70.0,
        "liquidity_risk_weight": 20.0,
    }
    assert mapped.industry.base_score == 12
    assert mapped.recovery.above_ma120_bonus == 30
    assert mapped.liquidity.volume_strong_bonus == 25


def test_outer_profile_mutation_changes_candidate_rank_order() -> None:
    industry_profile = LongTermScoreProfile(
        industry_turnaround_weight=100,
        stock_recovery_weight=0,
        liquidity_risk_weight=0,
    )
    recovery_profile = LongTermScoreProfile(
        industry_turnaround_weight=0,
        stock_recovery_weight=100,
        liquidity_risk_weight=0,
    )
    components = {
        "industry_leader": (90, 30),
        "stock_recovery": (40, 85),
    }

    def ordered_codes(profile: LongTermScoreProfile) -> list[str]:
        service = LongTermResearchService(
            daily_cache_dir=".",
            taxonomy_path=None,
            theme_taxonomy_path=None,
            news_topic_taxonomy_path=None,
            issue_policy_path=None,
            score_profile=profile,
        )
        candidates = [
            {
                "code": code,
                "rank_eligible": True,
                "review_bucket": "core_review",
                "score_state": "watch_only",
                "longterm_score": compute_longterm_score(
                    industry_turnaround_score=values[0],
                    stock_recovery_score=values[1],
                    liquidity_risk_score=50,
                    anomaly_risk_penalty=0,
                    profile=profile,
                ),
            }
            for code, values in components.items()
        ]
        service._rerank_candidates(candidates)
        return [str(item["code"]) for item in candidates]

    assert ordered_codes(industry_profile) == [
        "industry_leader",
        "stock_recovery",
    ]
    assert ordered_codes(recovery_profile) == [
        "stock_recovery",
        "industry_leader",
    ]


def test_portfolio_profile_changes_bucket_score_action_and_scenario_shape() -> None:
    default_service = LongTermResearchService(
        daily_cache_dir=".",
        taxonomy_path=None,
        theme_taxonomy_path=None,
        news_topic_taxonomy_path=None,
        issue_policy_path=None,
    )
    mutated_profile = LongTermPortfolioProfile(
        watch_score=40,
        core_score=55,
        add_score=60,
        hold_score=50,
        trim_score=45,
        exit_score=35,
        maximum_positions=1,
        maximum_single_position_ratio=0.07,
        maximum_sector_ratio=0.20,
        rebalance_sessions=10,
        minimum_holding_sessions=40,
    )
    mutated_service = LongTermResearchService(
        daily_cache_dir=".",
        taxonomy_path=None,
        theme_taxonomy_path=None,
        news_topic_taxonomy_path=None,
        issue_policy_path=None,
        portfolio_profile=mutated_profile,
    )

    assert default_service._review_bucket(60, [])[0] == "watch_review"
    assert mutated_service._review_bucket(60, [])[0] == "core_review"
    assert mutated_service._portfolio_score_action(61) == "add"
    assert mutated_service._portfolio_score_action(52) == "hold"
    assert mutated_service._portfolio_score_action(44) == "trim"
    assert mutated_service._portfolio_score_action(30) == "exit"

    candidates = [
        {
            "code": code,
            "name": code,
            "sector": sector,
            "review_bucket": "core_review",
            "longterm_score": score,
            "risk_flags": [],
            "data_quality": "daily_cache",
            "trade_decision": "buy_or_hold",
        }
        for code, sector, score in (
            ("111111", "alpha", 80),
            ("222222", "beta", 75),
        )
    ]
    scenario = mutated_service._build_scenario_review(
        {
            "candidates": candidates,
            "portfolio_review": {"warnings": []},
            "snapshot_stale": False,
            "research_stale": False,
        }
    )["scenarios"][0]

    assert scenario["selected_count"] == 1
    assert scenario["max_positions"] == 1
    assert scenario["max_single_weight_pct"] == 7.0
    assert scenario["max_sector_weight_pct"] == 20.0
    assert all(
        float(weight) <= 20.0
        for weight in scenario["sector_weights_pct"].values()
    )
    assert all(
        float(row["paper_weight_pct"]) <= 7.0
        for row in scenario["allocations"]
    )
    assert scenario["rebalance_sessions"] == 10
    assert scenario["minimum_holding_sessions"] == 40


def test_invalid_nested_and_inconsistent_longterm_profiles_fail_closed() -> None:
    with pytest.raises(ValueError, match="industry.base_score"):
        longterm_score_profile_from_parameters(
            {
                "longterm_scoring_parameters": {
                    "industry": {"base_score": "not-a-number"},
                }
            }
        )

    with pytest.raises(ValueError, match="add_score"):
        longterm_portfolio_profile_from_parameters(
            {
                "add_score": 50,
                "hold_score": 60,
            }
        )


def test_scenario_and_engine_consume_add_vs_hold_threshold() -> None:
    service = LongTermResearchService(
        daily_cache_dir=".",
        taxonomy_path=None,
        theme_taxonomy_path=None,
        news_topic_taxonomy_path=None,
        issue_policy_path=None,
    )
    candidates = [
        {
            "code": "111111",
            "name": "add",
            "sector": "alpha",
            "review_bucket": "core_review",
            "longterm_score": 80,
            "risk_flags": [],
            "data_quality": "daily_cache",
            "trade_decision": "buy_or_hold",
        },
        {
            "code": "222222",
            "name": "hold",
            "sector": "beta",
            "review_bucket": "watch_review",
            "longterm_score": 60,
            "risk_flags": [],
            "data_quality": "daily_cache",
            "trade_decision": "buy_or_hold",
        },
    ]
    scenario = service._build_scenario_review(
        {
            "candidates": candidates,
            "portfolio_review": {"warnings": []},
            "snapshot_stale": False,
            "research_stale": False,
        }
    )["scenarios"][0]

    assert [row["code"] for row in scenario["allocations"]] == ["111111"]
    assert scenario["excluded_counts"]["portfolio_score_action_not_add"] == 1
    assert scenario["allocations"][0]["portfolio_score_action"] == "add"

    hold_only_board = {
        "generated_at": "2026-07-31T18:05:00+09:00",
        "candidates": [
            {
                **candidates[1],
                "close": 10_000,
                "portfolio_score_action": "hold",
            }
        ],
        "scenario_review": {
            "scenarios": [
                {
                    "scenario_id": "quality_core_monthly",
                    "max_single_weight_pct": 10.0,
                    "allocations": [
                        {
                            "code": "222222",
                            "paper_weight_pct": 10.0,
                            "trade_decision": "buy_or_hold",
                            "portfolio_score_action": "hold",
                        }
                    ],
                }
            ]
        },
    }
    action = build_rebalance_plan(
        board=hold_only_board,
        positions=[],
        total_equity_krw=20_000_000,
        available_cash_krw=10_000_000,
    )["actions"][0]

    assert action["action"] == "SKIP"
    assert action["reason"] == "portfolio_score_blocks_new_buy"


def test_target_weight_or_score_change_cannot_sell_without_explicit_state() -> None:
    board = {
        "generated_at": "2026-07-31T18:05:00+09:00",
        "candidates": [
            {
                "code": "005930",
                "trade_decision": "buy_or_hold",
                "longterm_score": 10,
                "close": 80_000,
            }
        ],
        "scenario_review": {
            "scenarios": [
                {
                    "scenario_id": "quality_core_monthly",
                    "max_single_weight_pct": 1.0,
                    "minimum_holding_sessions": 20,
                    "allocations": [
                        {
                            "code": "005930",
                            "paper_weight_pct": 1.0,
                            "trade_decision": "buy_or_hold",
                        }
                    ],
                }
            ]
        },
    }

    plan = build_rebalance_plan(
        board=board,
        positions=[_held_longterm_position("005930", qty=10)],
        total_equity_krw=20_000_000,
        available_cash_krw=10_000_000,
    )
    action = plan["actions"][0]

    assert action["action"] == "HOLD_NO_ADD"
    assert action["qty"] == 0
    assert action["reason"] == "score_or_target_change_cannot_sell"


def test_minimum_holding_and_price_evidence_gate_explicit_state_sell() -> None:
    board = _board_without_target_allocation(
        code="005930",
        trade_decision="trim_hold",
        risk_flags=[],
        price_trigger_confirmed=True,
    )
    too_new = _held_longterm_position("005930")
    too_new["holding_sessions"] = 5
    missing_price = _held_longterm_position("005930")
    missing_price.pop("current_price")

    too_new_action = build_rebalance_plan(
        board=board,
        positions=[too_new],
        total_equity_krw=20_000_000,
        available_cash_krw=10_000_000,
        minimum_holding_sessions=20,
    )["actions"][0]
    missing_price_action = build_rebalance_plan(
        board=board,
        positions=[missing_price],
        total_equity_krw=20_000_000,
        available_cash_krw=10_000_000,
        minimum_holding_sessions=20,
    )["actions"][0]

    assert too_new_action["action"] == "HOLD_NO_ADD"
    assert too_new_action["reason"] == "minimum_holding_period_not_met"
    assert missing_price_action["action"] == "HOLD_NO_ADD"
    assert missing_price_action["reason"] == "price_confirmed_state_missing"


def test_explicit_state_and_prices_cannot_sell_without_price_trigger() -> None:
    plan = build_rebalance_plan(
        board=_board_without_target_allocation(
            code="005930",
            trade_decision="exit",
            risk_flags=[],
        ),
        positions=[_held_longterm_position("005930")],
        total_equity_krw=20_000_000,
        available_cash_krw=10_000_000,
    )

    action = plan["actions"][0]
    assert action["action"] == "HOLD_NO_ADD"
    assert action["qty"] == 0
    assert action["reason"] == "price_exit_confirmed_not_confirmed"
    assert action["sell_guard"]["plan_price_trigger_confirmed"] is False


def test_board_exposes_runtime_profile_source_and_portfolio_parameters() -> None:
    profile = LongTermPortfolioProfile(maximum_positions=6)
    service = LongTermResearchService(
        daily_cache_dir=".",
        taxonomy_path=None,
        theme_taxonomy_path=None,
        news_topic_taxonomy_path=None,
        issue_policy_path=None,
        portfolio_profile=profile,
        runtime_profile_metadata={
            "source": "auto_validated_walk_forward",
            "profile_id": "longterm-test",
            "profile_fingerprint": "lane-fingerprint",
            "runtime_profile_fingerprint": "runtime-fingerprint",
            "fallback_used": False,
            "fallback_reasons": [],
        },
    )

    board = service.build_board(rows=[])

    assert board["runtime_parameter_profile"]["source"] == (
        "auto_validated_walk_forward"
    )
    assert board["runtime_parameter_profile"]["runtime_profile_fingerprint"] == (
        "runtime-fingerprint"
    )
    assert board["runtime_parameter_profile"]["orders_authorized"] is False
    assert board["portfolio_parameters"]["maximum_positions"] == 6
    assert board["scenario_review"]["scenarios"][0]["max_positions"] == 6


def test_cached_board_marks_score_recalculation_when_lane_profile_changes() -> None:
    service = LongTermResearchService(
        daily_cache_dir=".",
        taxonomy_path=None,
        theme_taxonomy_path=None,
        news_topic_taxonomy_path=None,
        issue_policy_path=None,
        runtime_profile_metadata={
            "source": "auto_validated_walk_forward",
            "profile_id": "new-profile",
            "profile_fingerprint": "new-lane-fingerprint",
            "runtime_profile_fingerprint": "new-runtime-fingerprint",
            "fallback_used": False,
            "fallback_reasons": [],
        },
    )

    board = service._with_staleness(
        {
            "generated_at": "2026-07-30T18:05:00+09:00",
            "score_calculation_profile_fingerprint": "old-lane-fingerprint",
            "runtime_parameter_profile": {
                "profile_fingerprint": "old-lane-fingerprint",
            },
            "candidates": [
                {
                    "code": "005930",
                    "longterm_score": 70,
                    "risk_flags": [],
                }
            ],
        }
    )

    assert board["runtime_parameter_profile"]["profile_fingerprint"] == (
        "new-lane-fingerprint"
    )
    assert board["runtime_parameter_profile"][
        "score_recalculation_required"
    ] is True
    assert board["runtime_parameter_profile"][
        "calculation_profile_fingerprint"
    ] == "old-lane-fingerprint"


def test_api_builder_loads_current_session_longterm_lane() -> None:
    target = (
        Path(__file__).resolve().parents[1]
        / "platform"
        / "api"
        / "api_server.py"
    )
    spec = importlib.util.spec_from_file_location(
        "longterm_parameter_api_server",
        target,
    )
    assert spec is not None and spec.loader is not None
    api_server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_server)

    captured: dict = {}
    lane = {
        "profile_id": "runtime-longterm",
        "outer_weights": {
            "industry_turnaround": 10,
            "stock_recovery": 70,
            "liquidity_stability": 20,
        },
        "longterm_scoring_parameters": {
            "industry": {"base_score": 12},
            "stock_recovery": {"above_ma120_bonus": 30},
            "liquidity_stability": {"volume_strong_bonus": 25},
        },
        "watch_score": 44,
        "core_score": 55,
        "maximum_positions": 6,
    }
    runtime = {
        "profile_fingerprint": "runtime-fingerprint",
        "fallback_used": False,
        "fallback_reasons": [],
        "lanes": {
            "longterm": {
                "source": "auto_validated_walk_forward",
                "profile_id": "runtime-longterm",
                "profile_fingerprint": "lane-fingerprint",
                "profile": lane,
            }
        },
    }

    def fake_load_runtime_profile(**kwargs):
        captured.update(kwargs)
        return runtime

    with patch.object(
        api_server,
        "load_current_runtime_profile",
        side_effect=fake_load_runtime_profile,
    ), patch.object(
        api_server,
        "_longterm_engine_allocation_policy",
        return_value=None,
    ):
        service = api_server._build_longterm_service()

    assert captured["now"].date() == api_server.datetime.now(
        api_server._KST
    ).date()
    assert service.score_profile.percentage_weights()[
        "stock_recovery_weight"
    ] == 70.0
    assert service.score_profile.recovery.above_ma120_bonus == 30
    assert service.portfolio_profile.maximum_positions == 6
    assert service.runtime_profile_metadata["source"] == (
        "auto_validated_walk_forward"
    )
    assert service.runtime_profile_metadata["daily_entry_overlay"][
        "applied"
    ] is False


def test_api_builder_applies_only_current_daily_longterm_entry_thresholds() -> None:
    target = (
        Path(__file__).resolve().parents[1]
        / "platform"
        / "api"
        / "api_server.py"
    )
    spec = importlib.util.spec_from_file_location(
        "longterm_daily_overlay_api_server",
        target,
    )
    assert spec is not None and spec.loader is not None
    api_server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_server)

    weekly_lane = {
        "profile_id": "runtime-longterm",
        "watch_score": 58.0,
        "core_score": 72.0,
        "add_score": 68.0,
        "hold_score": 55.0,
        "trim_score": 48.0,
        "exit_score": 40.0,
    }
    runtime = {
        "status": "auto_validated_applied",
        "profile_fingerprint": "runtime-fingerprint",
        "fallback_used": False,
        "fallback_reasons": [],
        "lanes": {
            "longterm": {
                "source": "auto_validated_walk_forward",
                "profile_id": "runtime-longterm",
                "profile_fingerprint": "weekly-lane-fingerprint",
                "profile": weekly_lane,
            }
        },
    }
    current_policy = {
        "policy_id": "daily-policy-id",
        "runtime_profile_fingerprint": "runtime-fingerprint",
        "longterm_profile_id": "runtime-longterm",
        "daily_longterm_entry_parameters": {
            "minimum_score": 57.5,
            "watch_score": 57.5,
            "core_score": 71.5,
            "add_score": 67.5,
        },
    }

    with patch.object(
        api_server,
        "load_current_runtime_profile",
        return_value=runtime,
    ), patch.object(
        api_server,
        "_research_only_api_mode",
        return_value=False,
    ), patch.object(
        api_server,
        "_longterm_engine_allocation_policy",
        return_value=current_policy,
    ):
        service = api_server._build_longterm_service()

    assert service.portfolio_profile.watch_score == 57.5
    assert service.portfolio_profile.core_score == 71.5
    assert service.portfolio_profile.add_score == 67.5
    assert service.portfolio_profile.hold_score == 55.0
    assert service.portfolio_profile.trim_score == 48.0
    assert service.portfolio_profile.exit_score == 40.0
    metadata = service.runtime_profile_metadata
    assert metadata["source"] == "auto_validated_walk_forward"
    assert metadata["profile_id"] == "runtime-longterm"
    assert metadata["profile_fingerprint"] == "weekly-lane-fingerprint"
    assert metadata["daily_entry_overlay"] == {
        "applied": True,
        "policy_id": "daily-policy-id",
        "fields": [
            "minimum_score",
            "watch_score",
            "core_score",
            "add_score",
        ],
        "weekly_profile_id": "runtime-longterm",
        "reason": "current_daily_entry_overlay_applied",
        "effective_parameters": {
            "minimum_score": 57.5,
            "watch_score": 57.5,
            "core_score": 71.5,
            "add_score": 67.5,
        },
    }


def test_api_builder_falls_back_when_longterm_lane_values_are_invalid() -> None:
    target = (
        Path(__file__).resolve().parents[1]
        / "platform"
        / "api"
        / "api_server.py"
    )
    spec = importlib.util.spec_from_file_location(
        "longterm_parameter_api_server_invalid",
        target,
    )
    assert spec is not None and spec.loader is not None
    api_server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_server)
    runtime = {
        "profile_fingerprint": "runtime-fingerprint",
        "fallback_used": False,
        "fallback_reasons": [],
        "lanes": {
            "longterm": {
                "source": "auto_validated_walk_forward",
                "profile_id": "runtime-longterm",
                "profile_fingerprint": "lane-fingerprint",
                "profile": {
                    "outer_weights": {
                        "industry_turnaround": "invalid",
                        "stock_recovery": 70,
                        "liquidity_stability": 20,
                    }
                },
            }
        },
    }

    with patch.object(
        api_server,
        "load_current_runtime_profile",
        return_value=runtime,
    ), patch.object(
        api_server,
        "_longterm_engine_allocation_policy",
        return_value=None,
    ):
        service = api_server._build_longterm_service()

    assert service.score_profile == DEFAULT_LONGTERM_SCORE_PROFILE
    assert service.runtime_profile_metadata["fallback_used"] is True
    assert (
        "longterm_runtime_profile_consumer_validation_failed"
        in service.runtime_profile_metadata["fallback_reasons"]
    )


def test_longterm_allocation_provider_requires_current_live_consumer_state() -> None:
    target = (
        Path(__file__).resolve().parents[1]
        / "platform"
        / "api"
        / "api_server.py"
    )
    spec = importlib.util.spec_from_file_location(
        "longterm_allocation_policy_api_server",
        target,
    )
    assert spec is not None and spec.loader is not None
    api_server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_server)
    current_session = api_server.datetime.now(
        api_server._KST
    ).date().isoformat()
    active = {
        "target_exposure_ratio": 0.50,
        "longterm_share_ratio": 0.40,
        "daily_hard_buy_ratio": 0.03,
        "rolling_5_buy_ratio": 0.08,
        "rolling_20_buy_ratio": 0.14,
        "orders_ready": True,
        "display_reference_only": False,
    }
    ready_state = {
        "premarket_parameter_policy": {
            "policy_id": "policy-current",
            "session_date": current_session,
            "live_applied": True,
            "orders_ready": True,
            "active_allocation_parameters": active,
            "effective": {
                "longterm_profile": {
                    "profile_id": "long-current",
                    "minimum_score": 57.5,
                    "watch_score": 57.5,
                    "core_score": 71.5,
                    "add_score": 67.5,
                },
                "runtime_profile_fingerprint": "runtime-current",
            },
        },
        "premarket_parameter_policy_status": "ready",
        "runtime_parameter_consumer_application": {"applied": True},
        "runtime_parameter_consumers_current": True,
    }

    class FakeWebShell:
        def __init__(self, state: dict) -> None:
            self.state = state

        def get_autotrade_state(self) -> dict:
            return self.state

        def _runtime_parameter_consumers_current(self, state: dict) -> bool:
            raise AssertionError("projected state must not be revalidated as raw state")

    valid_shell = FakeWebShell(ready_state)
    with patch.object(
        api_server,
        "_get_web_shell_service",
        return_value=valid_shell,
    ):
        policy = api_server._longterm_engine_allocation_policy()

    assert policy is not None
    assert policy["orders_ready"] is True
    assert policy["live_applied"] is True
    assert policy["runtime_consumers_current"] is True
    assert policy["active_allocation_parameters"] == active
    assert policy["daily_longterm_entry_parameters"] == {
        "minimum_score": 57.5,
        "watch_score": 57.5,
        "core_score": 71.5,
        "add_score": 67.5,
    }

    invalid_states = {
        "display_preview": {
            **ready_state,
            "premarket_parameter_policy_status": "automatic_preview",
        },
        "display_reference_only": {
            **ready_state,
            "premarket_parameter_policy": {
                **ready_state["premarket_parameter_policy"],
                "active_allocation_parameters": {
                    **active,
                    "display_reference_only": True,
                },
            },
        },
        "stale": {
            **ready_state,
            "premarket_parameter_policy": {
                **ready_state["premarket_parameter_policy"],
                "session_date": "2026-01-01",
            },
        },
        "missing": {},
        "readiness_blocked": {
            **ready_state,
            "premarket_parameter_policy_status": "blocked_readiness",
        },
        "consumer_not_applied": {
            **ready_state,
            "runtime_parameter_consumer_application": {"applied": False},
        },
        "consumer_not_current": ready_state,
    }
    for label, state in invalid_states.items():
        if label == "consumer_not_current":
            state = {**state, "runtime_parameter_consumers_current": False}
        shell = FakeWebShell(state)
        with patch.object(
            api_server,
            "_get_web_shell_service",
            return_value=shell,
        ):
            assert api_server._longterm_engine_allocation_policy() is None
