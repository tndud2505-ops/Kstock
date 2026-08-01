from __future__ import annotations

import math

from domains.strategy_parameters.profile_search import (
    build_default_longterm_profile,
    build_default_shortterm_profile,
    build_longterm_coordinate_profiles,
    build_longterm_search_profiles,
    build_shortterm_coordinate_profiles,
    build_shortterm_search_profiles,
    searched_parameter_paths,
)


def test_default_profiles_match_checked_in_policy() -> None:
    shortterm = build_default_shortterm_profile()
    longterm = build_default_longterm_profile()

    assert shortterm["outer_weights"] == {
        "rs": 50,
        "pattern": 35,
        "quality": 15,
    }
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
