from __future__ import annotations

import math

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)

from domains.strategy_parameters.profile_search import (
    build_allocation_search_profiles,
    build_default_longterm_profile,
    build_default_shortterm_profile,
    build_longterm_coordinate_profiles,
    build_longterm_search_profiles,
    build_shortterm_coordinate_profiles,
    build_recent_shortterm_outer_weight_profiles,
    build_shortterm_buy_activity_profiles,
    build_shortterm_search_profiles,
    searched_parameter_paths,
)


def test_default_profiles_match_checked_in_policy() -> None:
    config = load_premarket_parameter_config()
    shortterm = build_default_shortterm_profile()
    longterm = build_default_longterm_profile()

    assert shortterm["outer_weights"] == {
        "lead_lag": 45,
        "chart_type": 10,
        "trend_structure": 30,
        "quality": 15,
    }
    assert shortterm["rs_parameters"] == {
        "gap_weight": 70,
        "similarity_weight": 30,
        "score_max": 100,
    }
    assert {
        key: shortterm["quality_parameters"][key]
        for key in ("atr_weight", "volume_weight")
    } == {
        "atr_weight": 55,
        "volume_weight": 45,
    }
    assert not any(key.startswith("gap") for key in shortterm["quality_parameters"])
    assert shortterm["score_model_version"] == "candidate-four-factor-v1"
    assert shortterm["chart_type_parameters"] == config["shortterm"]["scoring"][
        "chart_type"
    ]["defaults"]
    assert "slope20_weight" in shortterm["trend_structure_parameters"]
    assert shortterm["maximum_positions"] == config["shortterm"]["trade"][
        "defaults"
    ]["maximum_positions"]
    assert shortterm["maximum_new_buys_per_day"] == 1
    assert shortterm["maximum_new_buys_per_cycle"] == 1
    assert shortterm["anomaly_parameters"]["short_window_weights"] == {
        "today": 50,
        "five_day": 30,
        "twenty_day": 20,
    }
    assert shortterm["anomaly_parameters"]["composite_weights"] == {
        "short_flow": 85,
        "loan_balance": 15,
    }
    assert longterm["anomaly_parameters"]["short_window_weights"] == {
        "today": 50,
        "five_day": 30,
        "twenty_day": 20,
    }
    assert longterm["anomaly_parameters"]["composite_weights"] == {
        "short_flow": 85,
        "loan_balance": 15,
    }
    assert longterm["max_penalty"] == 10
    assert longterm["turnover_penalty"] == 0.25
    assert longterm["outer_weights"] == {
        "industry_turnaround": 60,
        "stock_recovery": 25,
        "liquidity_stability": 15,
    }
    assert shortterm["allocation_parameters"] == longterm[
        "allocation_parameters"
    ]
    assert shortterm["daily_overlay_parameters"] == longterm[
        "daily_overlay_parameters"
    ]
    assert shortterm["allocation_parameters"]["ramp_sessions"] == config[
        "allocation"
    ]["ramp"]["default_sessions"]
    assert shortterm["allocation_parameters"]["market_strength_weights"] == {
        "market_risk_weight": 40.0,
        "breadth_weakness_weight": 30.0,
        "context_weakness_weight": 30.0,
    }


def test_recent_outer_grid_uses_the_complete_ten_point_simplex() -> None:
    profiles = build_recent_shortterm_outer_weight_profiles()
    baseline = build_default_shortterm_profile()
    grid = [
        profile["outer_weights"]
        for profile in profiles
        if profile.get("mutation_paths")
    ]

    expected = {
        (float(rs), float(pattern), float(100 - rs - pattern))
        for rs in range(10, 90, 10)
        for pattern in range(10, 90, 10)
        if 10 <= 100 - rs - pattern <= 80
    }
    observed = {
        (float(row["rs"]), float(row["pattern"]), float(row["quality"]))
        for row in grid
    }

    assert len(profiles) == 37
    assert len(grid) == 36
    assert observed == expected
    assert max(row["quality"] for row in grid) == 80
    assert baseline["outer_weights"] not in grid


def test_buy_activity_grid_is_exactly_three_by_three_by_three() -> None:
    profiles = build_shortterm_buy_activity_profiles()
    combinations = {
        (
            float(
                profile["daily_overlay_parameters"]["shortterm"][
                    "new_buy_count"
                ]["anchor_market_strength"]
            ),
            float(profile["minimum_total_score"]),
            float(profile["minimum_risk_reward"]),
        )
        for profile in profiles
    }

    assert len(profiles) == 27
    assert combinations == {
        (threshold, score, risk_reward)
        for threshold in (70.0, 80.0, 90.0)
        for score in (53.0, 55.0, 57.0)
        for risk_reward in (1.5, 1.8, 2.0)
    }
    assert all(profile["maximum_positions"] == 4 for profile in profiles)
    assert all(
        profile["maximum_new_buys_per_day"] == 1
        and profile["maximum_new_buys_per_cycle"] == 1
        for profile in profiles
    )


def test_coordinate_search_covers_score_trade_anomaly_and_longterm_groups() -> None:
    shortterm = build_shortterm_coordinate_profiles()
    longterm = build_longterm_coordinate_profiles()
    paths = searched_parameter_paths()

    assert len(shortterm) > 100
    assert len(longterm) > 20
    assert "shortterm.scoring.rs.gap_weight" in paths["shortterm"]
    assert "shortterm.scoring.rs.score_max" in paths["shortterm"]
    assert (
        "shortterm.scoring.pattern.component_weights.slope20"
        in paths["shortterm"]
    )
    assert (
        "shortterm.scoring.pattern.ranges.slope20_cap"
        in paths["shortterm"]
    )
    assert (
        "shortterm.scoring.pattern.ranges.volume_partial_ratio"
        in paths["shortterm"]
    )
    assert (
        "shortterm.scoring.pattern.pattern_adjustments.TIGHT_BASE"
        in paths["shortterm"]
    )
    assert (
        "shortterm.scoring.quality.component_weights.atr"
        in paths["shortterm"]
    )
    assert (
        "shortterm.scoring.quality.ranges.gap20_ideal"
        in paths["shortterm"]
    )
    assert "shortterm.scoring.final.outer_weights" in paths["shortterm"]
    assert "shortterm.trade.minimum_total_score" in paths["shortterm"]
    assert "anomaly.short_window_weights" in paths["shortterm"]
    assert "anomaly.composite_weights" in paths["shortterm"]
    assert "anomaly.risk_range_scale" in paths["shortterm"]
    assert "anomaly.max_penalty" in paths["shortterm"]
    assert "anomaly.short_window_weights" in paths["longterm"]
    assert "anomaly.composite_weights" in paths["longterm"]
    assert "anomaly.risk_range_scale" in paths["longterm"]
    assert "anomaly.max_penalty" in paths["longterm"]
    assert "longterm.scoring.outer_weights" in paths["longterm"]
    assert (
        "longterm.scoring.industry.return_3m_multiplier"
        in paths["longterm"]
    )
    assert (
        "longterm.scoring.stock_recovery.early_turn_bonus"
        in paths["longterm"]
    )
    assert (
        "longterm.scoring.liquidity_stability.atr_high_floor"
        in paths["longterm"]
    )
    assert "longterm.portfolio.maximum_positions" in paths["longterm"]
    assert "longterm.portfolio.core_score" in paths["longterm"]
    assert "longterm.portfolio.add_score" in paths["longterm"]
    assert "longterm.portfolio.hold_score" in paths["longterm"]
    assert "longterm.portfolio.trim_score" in paths["longterm"]
    assert "longterm.portfolio.exit_score" in paths["longterm"]
    assert "longterm.portfolio.state_score_step" not in paths["longterm"]
    shared = paths["shared_allocation"]
    assert "allocation.market_strength.weights" in shared
    assert "allocation.curve.target_exposure_anchors" in shared
    assert "allocation.curve.buy_pace_anchors" in shared
    assert "allocation.curve.shortterm_share_anchors" in shared
    assert "allocation.ramp.sessions" in shared
    assert "allocation.daily_overlay.shortterm.score_anchor_deviation" not in shared
    assert "allocation.daily_overlay.shortterm.new_buy_anchor_strength" in shared
    assert "allocation.daily_overlay.longterm.entry_daily_relaxation" in shared


def test_all_generated_profiles_have_stable_unique_ids() -> None:
    for profiles in (
        build_shortterm_coordinate_profiles(),
        build_longterm_coordinate_profiles(),
    ):
        profile_ids = [str(profile["profile_id"]) for profile in profiles]
        assert len(profile_ids) == len(set(profile_ids))


def test_search_profiles_include_deterministic_multi_parameter_interactions() -> None:
    shortterm = build_shortterm_search_profiles()
    longterm = build_longterm_search_profiles()
    short_interactions = [
        profile
        for profile in shortterm
        if profile.get("search_kind") == "deterministic_interaction"
    ]
    long_interactions = [
        profile
        for profile in longterm
        if profile.get("search_kind") == "deterministic_interaction"
    ]

    assert short_interactions
    assert long_interactions
    assert max(
        int(profile["interaction_dimension_count"])
        for profile in short_interactions
    ) > 10
    assert max(
        int(profile["interaction_dimension_count"])
        for profile in long_interactions
    ) > 10
    assert [profile["profile_id"] for profile in shortterm] == [
        profile["profile_id"]
        for profile in build_shortterm_search_profiles()
    ]
    expected_paths = searched_parameter_paths()
    assert {
        path
        for profile in short_interactions
        for path in profile["mutation_paths"]
    } == set(expected_paths["shortterm"])
    assert {
        path
        for profile in long_interactions
        for path in profile["mutation_paths"]
    } == set(expected_paths["longterm"])
    allocation_interactions = [
        profile
        for profile in build_allocation_search_profiles()
        if profile.get("search_kind") == "deterministic_interaction"
    ]
    assert allocation_interactions
    assert {
        path
        for profile in allocation_interactions
        for path in profile["mutation_paths"]
    } == set(expected_paths["shared_allocation"])


def test_search_profiles_reject_incoherent_trade_and_score_hierarchies() -> None:
    for profile in build_shortterm_search_profiles():
        assert 1 <= int(profile["maximum_new_buys_per_cycle"])
        assert int(profile["maximum_new_buys_per_cycle"]) <= int(
            profile["maximum_new_buys_per_day"]
        ) <= int(profile["maximum_positions"])
    for profile in build_longterm_search_profiles():
        scores = [
            float(profile[key])
            for key in (
                "core_score",
                "add_score",
                "watch_score",
                "hold_score",
                "trim_score",
                "exit_score",
            )
        ]
        assert scores == sorted(scores, reverse=True)


def test_longterm_internal_fallback_weight_groups_stay_normalized() -> None:
    groups = {
        "industry": (
            "fallback_rs_weight",
            "fallback_breadth_weight",
            "fallback_long_ma_weight",
        ),
        "stock_recovery": (
            "fallback_rs_weight",
            "fallback_gap20_weight",
            "fallback_gap60_weight",
        ),
    }

    for profile in build_longterm_search_profiles():
        scoring = profile["longterm_scoring_parameters"]
        for section, fields in groups.items():
            weights = [float(scoring[section][field]) for field in fields]
            assert all(weight >= 0.0 for weight in weights)
            assert math.isclose(sum(weights), 1.0, abs_tol=1e-6)


def test_allocation_search_profiles_are_bounded_and_keep_hard_ceilings() -> None:
    assert load_premarket_parameter_config()["allocation"]["search"][
        "buy_pace_scale"
    ]["values"] == [0.75, 1.0]
    for profiles in (build_allocation_search_profiles(),):
        baseline = profiles[0]["allocation_parameters"]
        baseline_overlay = profiles[0]["daily_overlay_parameters"]
        baseline_ceilings = [
            point["ceiling_ratio"] for point in baseline["curve"]
        ]
        observed_ramps = set()
        observed_targets = set()
        for profile in profiles:
            allocation = profile["allocation_parameters"]
            observed_ramps.add(int(allocation["ramp_sessions"]))
            observed_targets.add(
                tuple(point["target_exposure_ratio"] for point in allocation["curve"])
            )
            assert [point["ceiling_ratio"] for point in allocation["curve"]] == (
                baseline_ceilings
            )
            assert all(
                point["target_exposure_ratio"] <= point["ceiling_ratio"]
                for point in allocation["curve"]
            )
            weights = allocation["market_strength_weights"]
            assert math.isclose(sum(weights.values()), 100.0, abs_tol=1e-6)
            assert all(20.0 <= value <= 60.0 for value in weights.values())
            overlay = profile["daily_overlay_parameters"]
            assert overlay["shortterm"]["minimum_total_score"][
                "absolute_min"
            ] == baseline_overlay["shortterm"]["minimum_total_score"][
                "absolute_min"
            ]
            assert overlay["shortterm"]["minimum_total_score"][
                "absolute_max"
            ] == baseline_overlay["shortterm"]["minimum_total_score"][
                "absolute_max"
            ]
            assert overlay["shortterm"]["new_buy_count"][
                "maximum_daily_increase"
            ] == 1
            assert overlay["longterm"]["protected_fields"] == [
                "hold_score",
                "trim_score",
                "exit_score",
            ]
        assert observed_ramps == {20, 40, 60, 80}
        assert len(observed_targets) >= 3
        for profile in profiles:
            for index, point in enumerate(profile["allocation_parameters"]["curve"]):
                assert point["daily_hard_buy_ratio"] <= baseline["curve"][index][
                    "daily_hard_buy_ratio"
                ]
                assert point["rolling_5_buy_ratio"] <= baseline["curve"][index][
                    "rolling_5_buy_ratio"
                ]
                assert point["rolling_20_buy_ratio"] <= baseline["curve"][index][
                    "rolling_20_buy_ratio"
                ]
