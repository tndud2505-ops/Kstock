from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
import scripts.run_trading_parameter_harness as harness_module

from domains.risk.premarket_parameter_policy import (
    _daily_overlay_parameter_source,
    build_premarket_parameter_policy,
    derive_market_strength,
    interpolate_allocation_parameters,
    load_premarket_parameter_config,
    load_premarket_parameter_config_from_payload,
    shortterm_buy_count_limits,
    stabilize_market_strength,
)
from domains.strategy_parameters.runtime_profile import (
    build_checked_in_runtime_profile,
    build_shared_promotion_metadata,
    build_runtime_profile_from_harness,
    config_fingerprint,
    lane_profile,
    profile_fingerprint,
)


def _validated_runtime_profile(
    session_date: str = "2026-07-31",
    *,
    allocation_parameters: dict | None = None,
    daily_overlay_parameters: dict | None = None,
) -> dict:
    config = load_premarket_parameter_config()
    checked_in = build_checked_in_runtime_profile(
        config=config,
        session_date=session_date,
        generated_at=f"{session_date}T08:10:00+09:00",
    )
    shortterm = lane_profile(checked_in, "shortterm")
    longterm = lane_profile(checked_in, "longterm")
    shortterm["profile_id"] = "shortterm-auto-test"
    shortterm["outer_weights"] = {
        "rs": 50,
        "pattern": 30,
        "quality": 20,
    }
    shortterm["minimum_total_score"] = 55
    shortterm["max_penalty"] = 7
    shortterm["anomaly_parameters"]["composite_weights"] = {
        "short_flow": 80,
        "loan_balance": 20,
    }
    longterm["profile_id"] = "longterm-auto-test"
    longterm["watch_score"] = 56
    longterm["max_penalty"] = shortterm["max_penalty"]
    longterm["anomaly_parameters"] = dict(shortterm["anomaly_parameters"])
    if allocation_parameters is not None:
        shortterm["allocation_parameters"] = deepcopy(allocation_parameters)
        longterm["allocation_parameters"] = deepcopy(allocation_parameters)
    if daily_overlay_parameters is not None:
        shortterm["daily_overlay_parameters"] = deepcopy(
            daily_overlay_parameters
        )
        longterm["daily_overlay_parameters"] = deepcopy(
            daily_overlay_parameters
        )
    shared_metadata = build_shared_promotion_metadata(shortterm, longterm)
    promotion = {
                "status": "auto_live_ready",
                "live_apply_allowed": True,
                "config_fingerprint": config_fingerprint(config),
                "evidence_fingerprint": "a" * 64,
                **shared_metadata,
                "blockers": [],
                "lanes": {
                    "shortterm": {
                        "eligible": True,
                        "selected_profile": shortterm,
                        "selected_profile_fingerprint": profile_fingerprint(
                            shortterm
                        ),
                        "blockers": [],
                    },
                    "longterm": {
                        "eligible": True,
                        "selected_profile": longterm,
                        "selected_profile_fingerprint": profile_fingerprint(
                            longterm
                        ),
                        "blockers": [],
                    },
                },
    }
    return build_runtime_profile_from_harness(
        {"automatic_promotion": promotion},
        config=config,
        session_date=session_date,
        generated_at=f"{session_date}T08:15:00+09:00",
    )


def test_checked_in_fallback_uses_continuous_equity_scaled_targets() -> None:
    policy = build_premarket_parameter_policy(
        candidate_score_weights={"rs": 65, "pattern": 15, "quality": 20},
        account_equity_krw=20_000_000,
        market_strength=25,
        ramp_sessions=60,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert policy["schema_version"] == 2
    assert policy["mode"] == "automatic"
    assert policy["shadow_only"] is False
    assert policy["live_applied"] is True
    assert policy["fallback_used"] is True
    assert policy["candidate_score_weights"] == {
        "rs": 45,
        "pattern": 40,
        "quality": 15,
    }
    assert (
        policy["effective"]["trade_parameters"]["shortterm"][
            "wait_now_tolerance_pct"
        ]
        == 0.0
    )
    active = policy["active_allocation_parameters"]
    assert active["market_strength"] == 25.0
    assert active["target_exposure_ratio"] == 0.15
    assert active["target_exposure_krw"] == 3_000_000.0
    assert active["exposure_ceiling_krw"] == 4_000_000.0
    assert active["ramp_sessions"] == 40
    assert policy["orders_ready"] is False
    assert active["display_reference_only"] is True
    assert active["daily_new_buy_hard_krw"] > 0.0

    scaled = build_premarket_parameter_policy(
        account_equity_krw=30_000_000,
        market_strength=25,
    )
    assert scaled["active_allocation_parameters"]["target_exposure_krw"] == 4_500_000.0


def test_active_allocation_caps_daily_buys_by_positive_target_gap() -> None:
    policy = build_premarket_parameter_policy(
        account_equity_krw=20_000_000,
        market_strength=25,
        current_invested_notional_krw=2_900_000,
        pending_buy_notional_krw=80_000,
        session_date="2026-07-31",
    )

    active = policy["active_allocation_parameters"]
    assert active["current_invested_notional_krw"] == 2_900_000.0
    assert active["pending_buy_notional_krw"] == 80_000.0
    assert active["committed_exposure_krw"] == 2_980_000.0
    assert active["target_gap_krw"] == 20_000.0
    assert active["ceiling_remaining_krw"] == 1_020_000.0
    assert active["effective_ramp_daily_buy_cap_krw"] == 75_000.0
    assert active["daily_new_buy_soft_krw"] == 20_000.0
    assert active["daily_new_buy_hard_krw"] == 20_000.0
    assert active["forced_sell_to_target"] is False


def test_at_or_above_target_blocks_new_buy_caps_without_forcing_sell() -> None:
    policy = build_premarket_parameter_policy(
        account_equity_krw=20_000_000,
        market_strength=25,
        current_invested_notional_krw=3_100_000,
        session_date="2026-07-31",
    )

    active = policy["active_allocation_parameters"]
    assert active["target_gap_krw"] == 0.0
    assert active["daily_new_buy_soft_krw"] == 0.0
    assert active["daily_new_buy_hard_krw"] == 0.0
    assert active["forced_sell_to_target"] is False


def test_good_market_turnover_cap_is_separate_from_forty_session_exposure_pace() -> None:
    policy = build_premarket_parameter_policy(
        account_equity_krw=20_000_000,
        market_strength=100,
        ramp_sessions=60,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
    )

    active = policy["active_allocation_parameters"]
    expected_ramp_cap = active["target_exposure_krw"] / 40
    assert active["ramp_sessions"] == 40
    assert active["target_exposure_krw"] == 16_000_000.0
    assert active["uncapped_policy_daily_hard_buy_krw"] == 800_000.0
    assert active["effective_ramp_daily_buy_cap_krw"] == pytest.approx(
        expected_ramp_cap
    )
    assert active["daily_new_buy_soft_krw"] == pytest.approx(expected_ramp_cap)
    assert active["daily_new_buy_hard_krw"] == 800_000.0
    assert active["daily_turnover_buy_cap_krw"] == 800_000.0

    excess = build_premarket_parameter_policy(
        account_equity_krw=20_000_000,
        market_strength=100,
        ramp_sessions=60,
        current_invested_notional_krw=16_000_001,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
    )["active_allocation_parameters"]
    assert excess["target_gap_krw"] == 0.0
    assert excess["effective_ramp_daily_buy_cap_krw"] == pytest.approx(
        expected_ramp_cap
    )
    assert excess["daily_new_buy_hard_krw"] == 0.0
    assert excess["forced_sell_to_target"] is False


def test_fixed_strength_turnover_cap_reaches_target_without_exceeding_it() -> None:
    committed_krw = 0.0
    target_krw = 16_000_000.0

    for _ in range(60):
        active = build_premarket_parameter_policy(
            account_equity_krw=20_000_000,
            market_strength=100,
            ramp_sessions=60,
            current_invested_notional_krw=committed_krw,
            readiness={
                "profile_fresh": True,
                "market_data_fresh": True,
                "account_equity_ready": True,
                "position_snapshot_ready": True,
            },
            session_date="2026-07-31",
        )["active_allocation_parameters"]
        committed_krw += active["daily_new_buy_hard_krw"]

    assert committed_krw == pytest.approx(target_krw, abs=0.01)
    assert active["effective_ramp_daily_buy_cap_krw"] == pytest.approx(
        target_krw / 40
    )


def test_market_strength_scales_exposure_target_and_daily_turnover_separately() -> None:
    weak = build_premarket_parameter_policy(
        account_equity_krw=20_000_000,
        market_strength=0,
        session_date="2026-07-31",
    )["active_allocation_parameters"]
    strong = build_premarket_parameter_policy(
        account_equity_krw=20_000_000,
        market_strength=100,
        session_date="2026-07-31",
    )["active_allocation_parameters"]

    assert weak["target_exposure_ratio"] == 0.10
    assert weak["daily_turnover_buy_cap_krw"] == 100_000.0
    assert strong["target_exposure_ratio"] == 0.80
    assert strong["daily_turnover_buy_cap_krw"] == 800_000.0


def test_allocation_exposure_inputs_default_to_zero_and_reject_negative() -> None:
    active = build_premarket_parameter_policy(
        account_equity_krw=20_000_000,
        market_strength=25,
    )["active_allocation_parameters"]
    assert active["current_invested_notional_krw"] == 0.0
    assert active["pending_buy_notional_krw"] == 0.0
    assert active["committed_exposure_krw"] == 0.0

    with pytest.raises(ValueError, match="must not be negative"):
        build_premarket_parameter_policy(
            current_invested_notional_krw=-1,
        )


def test_market_strength_and_allocation_interpolate_instead_of_using_fixed_regimes() -> None:
    strength = derive_market_strength(
        market_risk_off_score=20,
        breadth_weakness_score=40,
        context_weakness_score=60,
    )
    allocation = interpolate_allocation_parameters(strength)

    assert strength == 62.0
    assert 0.35 < allocation["target_exposure_ratio"] < 0.55
    assert 0.50 < allocation["shortterm_share_ratio"] < 0.55


def test_checked_in_score_fallback_keeps_ready_market_allocation_dynamic() -> None:
    policy = build_premarket_parameter_policy(
        runtime_profile=None,
        account_equity_krw=20_000_000,
        market_strength=90,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    active = policy["active_allocation_parameters"]
    assert policy["fallback_used"] is True
    assert policy["orders_ready"] is True
    assert active["market_strength"] == 90.0
    assert active["target_exposure_ratio"] > 0.60
    assert active["daily_new_buy_hard_krw"] > 0.0
    assert active["rolling_20_session_buy_cap_krw"] > 0.0
    assert active["ramp_sessions"] == 40


def test_atomic_automatic_apply_falls_back_when_readiness_is_incomplete() -> None:
    policy = build_premarket_parameter_policy(
        market_strength=90,
        ramp_sessions=20,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": False,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
    )

    assert policy["fallback_used"] is True
    assert policy["atomic_application"]["status"] == "fallback_applied"
    assert policy["effective"]["ramp_sessions"] == 40
    assert "market_data_fresh" in policy["fallback_reasons"]
    assert policy["orders_ready"] is False
    assert policy["active_allocation_parameters"][
        "daily_new_buy_hard_krw"
    ] == 0.0
    assert policy["active_allocation_parameters"][
        "daily_turnover_buy_cap_krw"
    ] == 0.0
    assert policy["active_allocation_parameters"][
        "rolling_20_session_buy_cap_krw"
    ] == 0.0
    assert policy["live_applied"] is True
    assert policy["parameter_application"] == {
        "status": "checked_in_fallback_applied",
        "automatic": True,
        "parameter_profile_applied": True,
        "broker_order_authority_changed": False,
        "orders_authorized": False,
    }
    assert policy["effective"]["shortterm_profile"]["profile_id"].endswith(
        ":short:default"
    )
    assert policy["effective"]["longterm_profile"]["profile_id"].endswith(
        ":long:default"
    )


def test_valid_same_session_runtime_profile_applies_full_profiles() -> None:
    policy = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile(),
        account_equity_krw=20_000_000,
        market_strength=75,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert policy["mode"] == "automatic"
    assert policy["shadow_only"] is False
    assert policy["live_applied"] is True
    assert policy["promotion_eligible"] is True
    assert policy["fallback_used"] is False
    assert policy["atomic_application"]["status"] == "applied"
    assert policy["candidate_score_weights"] == {
        "rs": 50.0,
        "pattern": 30.0,
        "quality": 20.0,
    }
    effective = policy["effective"]
    assert effective["shortterm_profile"]["minimum_total_score"] == 55
    assert effective["longterm_profile"]["watch_score"] == 55.5
    assert effective["outer_weights"]["shortterm"]["rs"] == 50.0
    assert policy["requested"]["anomaly_max_penalty"] == 7.0
    assert effective["anomaly_parameters"]["max_penalty"] == 0.0
    assert policy["anomaly_execution"] == {
        "mode": "shadow",
        "live_max_penalty": 0.0,
        "activation_requires_separate_change": True,
    }
    assert effective["anomaly_parameters"]["composite_weights"] == {
        "short_flow": 80,
        "loan_balance": 20,
    }
    assert effective["trade_parameters"]["shortterm"][
        "wait_now_tolerance_pct"
    ] == 0.0
    assert effective["trade_parameters"]["longterm"]["minimum_score"] == 57.5
    assert "manual_live_approval_required" not in policy


def test_recent_window_runtime_profile_falls_back_to_checked_in_weights() -> None:
    runtime_profile = build_runtime_profile_from_harness(
        {
            "automatic_promotion": {
                "selection_contract": {
                    "mode": "latest_63_session_best",
                    "window_sessions": 63,
                    "post_selection_validation": False,
                }
            }
        },
        session_date="2026-07-31",
        generated_at="2026-07-31T08:15:00+09:00",
    )
    policy = build_premarket_parameter_policy(
        runtime_profile=runtime_profile,
        account_equity_krw=20_000_000,
        market_strength=75,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert runtime_profile["status"] == "fallback_applied"
    assert policy["fallback_used"] is True
    assert policy["candidate_score_weights"] == {
        "rs": 45,
        "pattern": 40,
        "quality": 15,
    }


def test_promoted_allocation_profile_drives_market_strength_curve_and_ramp() -> None:
    config = load_premarket_parameter_config()
    allocation_parameters = {
        "market_strength_weights": {
            "market_risk_weight": 60,
            "breadth_weakness_weight": 20,
            "context_weakness_weight": 20,
        },
        "curve": deepcopy(config["allocation"]["curve"]),
        "ramp_sessions": 40,
    }
    for point in allocation_parameters["curve"]:
        point["target_exposure_ratio"] = round(
            min(
                point["ceiling_ratio"],
                point["target_exposure_ratio"] * 1.15,
            ),
            6,
        )
    policy = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile(
            allocation_parameters=allocation_parameters
        ),
        account_equity_krw=20_000_000,
        market_strength=60,
        market_risk_off_score=10,
        breadth_weakness_score=60,
        context_weakness_score=60,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
    )

    active = policy["active_allocation_parameters"]
    assert policy["fallback_used"] is False
    assert policy["requested"]["market_strength"] == 70.0
    assert active["market_strength"] == 70.0
    assert active["target_exposure_ratio"] == pytest.approx(0.6005)
    assert active["ramp_sessions"] == 40
    assert active["target_is_mandatory"] is False
    assert active["forced_sell_to_target"] is False

    compatibility = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile(
            allocation_parameters=allocation_parameters
        ),
        account_equity_krw=20_000_000,
        market_strength=62,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
    )
    assert compatibility["requested"]["market_strength"] == 62.0
    assert compatibility["active_allocation_parameters"][
        "market_strength"
    ] == 62.0


def test_promoted_lane_allocation_mismatch_falls_back_atomically() -> None:
    config = load_premarket_parameter_config()
    checked_in = build_checked_in_runtime_profile(
        config=config,
        session_date="2026-07-31",
    )
    shortterm = lane_profile(checked_in, "shortterm")
    longterm = lane_profile(checked_in, "longterm")
    shortterm["profile_id"] = "short-allocation"
    longterm["profile_id"] = "long-allocation"
    longterm["allocation_parameters"]["ramp_sessions"] = 60
    runtime = build_runtime_profile_from_harness(
        {
            "automatic_promotion": {
                "status": "auto_live_ready",
                "live_apply_allowed": True,
                "config_fingerprint": config_fingerprint(config),
                "evidence_fingerprint": "b" * 64,
                "blockers": [],
                "lanes": {
                    "shortterm": {
                        "eligible": True,
                        "selected_profile": shortterm,
                        "selected_profile_fingerprint": profile_fingerprint(
                            shortterm
                        ),
                        "blockers": [],
                    },
                    "longterm": {
                        "eligible": True,
                        "selected_profile": longterm,
                        "selected_profile_fingerprint": profile_fingerprint(
                            longterm
                        ),
                        "blockers": [],
                    },
                },
            }
        },
        config=config,
        session_date="2026-07-31",
    )

    assert runtime["fallback_used"] is True
    assert "atomic_shared_allocation_profile_mismatch" in runtime[
        "fallback_reasons"
    ]


def test_promoted_daily_overlay_profile_is_consumed_with_protected_exits() -> None:
    config = load_premarket_parameter_config()
    parameters = {
        "schema_version": 1,
        **deepcopy(config["daily_overlay"]["defaults"]),
    }
    parameters["shortterm"]["minimum_total_score"][
        "maximum_daily_relaxation"
    ] = 0.5
    parameters["longterm"]["entry_score"][
        "maximum_daily_relaxation"
    ] = 0.25
    policy = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile(
            daily_overlay_parameters=parameters
        ),
        account_equity_krw=20_000_000,
        market_strength=100,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
    )

    assert policy["daily_overlay"]["parameter_source"]["source"] == (
        "weekly_fingerprinted_lane_profiles"
    )
    assert policy["effective"]["shortterm_profile"][
        "minimum_total_score"
    ] == 55.0
    assert policy["effective"]["longterm_profile"]["watch_score"] == 55.75
    assert policy["effective"]["longterm_profile"]["hold_score"] == 55
    assert policy["effective"]["longterm_profile"]["trim_score"] == 48
    assert policy["effective"]["longterm_profile"]["exit_score"] == 40


def test_user_anomaly_payload_can_override_only_maximum_penalty() -> None:
    policy = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile(),
        anomaly_risk_weights={
            "max_penalty": 4,
            "composite_weights": {
                "short_flow": 1,
                "loan_balance": 99,
            },
            "short_window_weights": {
                "today": 1,
                "five_day": 1,
                "twenty_day": 98,
            },
        },
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
    )

    anomaly = policy["effective"]["anomaly_parameters"]
    assert policy["requested"]["anomaly_max_penalty"] == 4.0
    assert anomaly["max_penalty"] == 0.0
    assert anomaly["composite_weights"] == {
        "short_flow": 80,
        "loan_balance": 20,
    }


def test_market_strength_stability_uses_ema_change_cap_and_profile_hold() -> None:
    stable = stabilize_market_strength(
        100,
        previous_market_strength=25,
        previous_target_exposure_ratio=0.15,
        previous_regime="defensive",
        sessions_in_regime=1,
    )

    assert stable["market_strength"] == 50.0
    assert stable["target_exposure_ratio"] == 0.175
    assert stable["requested_regime"] == "neutral"
    assert stable["effective_regime"] == "defensive"

    runtime_profile = _validated_runtime_profile()
    previous = build_premarket_parameter_policy(
        runtime_profile=runtime_profile,
        market_strength=25,
        account_equity_krw=20_000_000,
        session_date="2026-07-31",
    )
    next_policy = build_premarket_parameter_policy(
        runtime_profile=runtime_profile,
        market_strength=100,
        account_equity_krw=20_000_000,
        previous_policy=previous,
        sessions_in_regime=3,
        session_date="2026-07-31",
    )

    assert next_policy["market_strength"] == 50.0
    assert (
        next_policy["active_allocation_parameters"]["target_exposure_ratio"]
        == 0.175
    )
    assert (
        next_policy["active_allocation_parameters"]["target_exposure_krw"]
        == 3_500_000.0
    )


def test_market_strength_stability_tightens_buy_target_immediately() -> None:
    falling = stabilize_market_strength(
        0,
        previous_market_strength=100,
        previous_target_exposure_ratio=0.70,
        previous_regime="good",
        sessions_in_regime=4,
    )

    assert falling["market_strength"] > 0.0
    assert falling["target_market_strength"] == 0.0
    assert falling["target_exposure_ratio"] == 0.10
    assert falling["target_exposure_ratio"] < 0.675


def test_daily_overlay_relaxes_gradually_but_tightens_immediately() -> None:
    ready = {
        "profile_fresh": True,
        "market_data_fresh": True,
        "account_equity_ready": True,
        "position_snapshot_ready": True,
    }
    first_runtime_profile = _validated_runtime_profile("2026-07-31")
    first_good = build_premarket_parameter_policy(
        runtime_profile=first_runtime_profile,
        market_strength=100,
        readiness=ready,
        session_date="2026-07-31",
    )
    repeated_same_session = build_premarket_parameter_policy(
        runtime_profile=first_runtime_profile,
        market_strength=100,
        readiness=ready,
        previous_policy=first_good,
        session_date="2026-07-31",
    )
    second_runtime_profile = _validated_runtime_profile("2026-08-01")
    second_good = build_premarket_parameter_policy(
        runtime_profile=second_runtime_profile,
        market_strength=100,
        readiness=ready,
        previous_policy=repeated_same_session,
        session_date="2026-08-01",
    )
    weak = build_premarket_parameter_policy(
        runtime_profile=second_runtime_profile,
        market_strength=0,
        readiness=ready,
        previous_policy=second_good,
        session_date="2026-08-01",
    )

    assert first_good["daily_overlay"]["shortterm"]["effective"] == {
        "minimum_total_score": 55.0,
        "maximum_new_buys_per_day": 4,
        "maximum_new_buys_per_cycle": 1,
    }
    assert repeated_same_session["daily_overlay"]["prior_day"] == {
        "compatible": True,
        "same_session": True,
        "reason": "same_session_overlay_compatible",
    }
    assert repeated_same_session["effective"]["shortterm_profile"][
        "minimum_total_score"
    ] == 55.0
    assert repeated_same_session["effective"]["shortterm_profile"][
        "maximum_new_buys_per_day"
    ] == 4
    assert second_good["daily_overlay"]["prior_day"]["compatible"] is True
    assert second_good["daily_overlay"]["prior_day"]["same_session"] is False
    assert second_good["effective"]["shortterm_profile"][
        "minimum_total_score"
    ] == 55.0
    assert second_good["effective"]["shortterm_profile"][
        "maximum_new_buys_per_day"
    ] == 5
    assert first_good["daily_overlay"]["shortterm"]["target"]["maximum_new_buys_per_day"] == 5
    assert first_good["daily_overlay"]["shortterm"]["anchor"]["maximum_positions"] == 24
    assert first_good["daily_overlay"]["daily_buy_limits"] == {"neutral": 3, "strong": 5}
    assert weak["effective"]["shortterm_profile"][
        "minimum_total_score"
    ] == 55.0
    assert weak["effective"]["shortterm_profile"][
        "maximum_new_buys_per_day"
    ] == 0
    assert weak["daily_overlay"]["raw_market_strength"] == 0.0
    assert weak["daily_overlay"]["smoothed_market_strength"] > 0.0
    assert weak["daily_overlay"]["market_strength"] == 0.0


def test_daily_overlay_reuses_existing_three_candidates_for_distinct_buy_limits() -> None:
    config = load_premarket_parameter_config()

    assert config["daily_overlay"]["search"][
        "shortterm_new_buy_maximum_multiplier"
    ]["values"] == [2.0]

    ready = {
        "profile_fresh": True,
        "market_data_fresh": True,
        "account_equity_ready": True,
        "position_snapshot_ready": True,
    }
    neutral = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile("2026-07-31"),
        market_strength=50,
        readiness=ready,
        session_date="2026-07-31",
    )
    strong = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile("2026-07-31"),
        market_strength=100,
        readiness=ready,
        session_date="2026-07-31",
    )

    assert neutral["effective"]["shortterm_profile"][
        "maximum_new_buys_per_day"
    ] == 3
    assert strong["effective"]["shortterm_profile"][
        "maximum_new_buys_per_day"
    ] == 4
    assert strong["effective"]["shortterm_profile"][
        "maximum_new_buys_per_cycle"
    ] == 1

    moderately_strong = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile("2026-07-31"),
        market_strength=75,
        readiness=ready,
        session_date="2026-07-31",
    )
    assert moderately_strong["effective"]["shortterm_profile"][
        "maximum_new_buys_per_day"
    ] == 3
    assert moderately_strong["effective"]["shortterm_profile"][
        "maximum_new_buys_per_cycle"
    ] == 1


@pytest.mark.parametrize(
    ("strength", "strong_threshold", "expected"),
    (
        (49.999, 70, (0, 0)),
        (50, 70, (1, 1)),
        (69.999, 70, (1, 1)),
        (70, 70, (2, 1)),
        (79.999, 80, (1, 1)),
        (80, 80, (2, 1)),
        (89.999, 90, (1, 1)),
        (90, 90, (2, 1)),
    ),
)
def test_shortterm_buy_count_limits_use_discrete_weak_neutral_strong_bands(
    strength: float,
    strong_threshold: float,
    expected: tuple[int, int],
) -> None:
    assert shortterm_buy_count_limits(
        market_strength=strength,
        neutral_market_strength=50,
        strong_market_strength=strong_threshold,
        maximum_multiplier=2,
        maximum_positions=4,
        base_daily_limit=1,
        base_cycle_limit=1,
    ) == expected


def test_daily_overlay_uses_smoothed_strength_when_market_improves() -> None:
    ready = {
        "profile_fresh": True,
        "market_data_fresh": True,
        "account_equity_ready": True,
        "position_snapshot_ready": True,
    }
    weak = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile("2026-07-31"),
        market_strength=0,
        readiness=ready,
        session_date="2026-07-31",
    )
    improving = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile("2026-08-01"),
        market_strength=100,
        readiness=ready,
        previous_policy=weak,
        session_date="2026-08-01",
    )

    overlay = improving["daily_overlay"]
    assert overlay["raw_market_strength"] == 100.0
    assert overlay["smoothed_market_strength"] < 100.0
    assert overlay["market_strength"] == overlay["smoothed_market_strength"]
    assert overlay["market_strength_source"] == (
        "raw_if_weaker_otherwise_smoothed_daily_market_strength"
    )


@pytest.mark.parametrize("strength,expected", [(0, 0), (49.999, 0), (50, 3), (79.999, 3), (80, 5), (100, 5)])
def test_operator_daily_capacity_is_independent_of_learned_position_and_multiplier_caps(strength, expected) -> None:
    limits = load_premarket_parameter_config()["daily_overlay"]["daily_buy_limits"]
    assert shortterm_buy_count_limits(
        market_strength=strength, neutral_market_strength=50, strong_market_strength=80,
        maximum_multiplier=100, maximum_positions=4, base_daily_limit=100,
        base_cycle_limit=1, daily_buy_limits=limits,
    ) == (expected, min(expected, 1))


@pytest.mark.parametrize("limits", [{"neutral": 3, "strong": 9}, {"neutral": 6, "strong": 5}, {"neutral": 2.5, "strong": 5}])
def test_invalid_operator_daily_limits_are_rejected(limits) -> None:
    config = load_premarket_parameter_config()
    config["daily_overlay"]["daily_buy_limits"] = limits
    with pytest.raises(ValueError):
        load_premarket_parameter_config_from_payload(config)


def test_tampered_previous_daily_capacity_cannot_relax_current_limit() -> None:
    ready = {"profile_fresh": True, "market_data_fresh": True, "account_equity_ready": True, "position_snapshot_ready": True}
    runtime = _validated_runtime_profile()
    previous = build_premarket_parameter_policy(runtime_profile=runtime, market_strength=100, readiness=ready, session_date="2026-07-31")
    previous["daily_overlay"]["shortterm"]["stabilized"]["maximum_new_buys_per_day"] = 8
    current = build_premarket_parameter_policy(runtime_profile=runtime, market_strength=100, readiness=ready, previous_policy=previous, session_date="2026-07-31")
    assert current["daily_overlay"]["prior_day"]["reason"] == "previous_overlay_fingerprint_invalid"
    assert current["daily_overlay"]["shortterm"]["target"]["maximum_new_buys_per_day"] == 5
    assert current["daily_overlay"]["shortterm"]["effective"]["maximum_new_buys_per_day"] == 4


def test_daily_overlay_fail_closes_buy_counts_and_caps() -> None:
    policy = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile(),
        market_strength=100,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": False,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        session_date="2026-07-31",
    )

    assert policy["daily_overlay"]["status"] == "fail_closed"
    assert policy["daily_overlay"]["readiness"][
        "buy_count_fail_closed"
    ] is True
    assert policy["effective"]["shortterm_profile"][
        "maximum_new_buys_per_day"
    ] == 0
    assert policy["effective"]["shortterm_profile"][
        "maximum_new_buys_per_cycle"
    ] == 0
    assert policy["active_allocation_parameters"][
        "daily_new_buy_hard_krw"
    ] == 0.0
    assert policy["active_allocation_parameters"][
        "rolling_20_session_buy_cap_krw"
    ] == 0.0

    recovered = build_premarket_parameter_policy(
        runtime_profile=None,
        market_strength=100,
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
        previous_policy=build_premarket_parameter_policy(
            runtime_profile=None,
            market_strength=100,
            readiness={
                "profile_fresh": True,
                "market_data_fresh": False,
                "account_equity_ready": True,
                "position_snapshot_ready": True,
            },
            session_date="2026-07-31",
        ),
        session_date="2026-07-31",
    )
    assert recovered["daily_overlay"]["prior_day"]["same_session"] is True
    assert recovered["effective"]["shortterm_profile"][
        "maximum_new_buys_per_day"
    ] == 4


def test_daily_overlay_changes_only_longterm_entry_and_add_thresholds() -> None:
    ready = {
        "profile_fresh": True,
        "market_data_fresh": True,
        "account_equity_ready": True,
        "position_snapshot_ready": True,
    }
    policy = build_premarket_parameter_policy(
        runtime_profile=_validated_runtime_profile(),
        market_strength=100,
        readiness=ready,
        session_date="2026-07-31",
    )
    anchor = policy["daily_overlay"]["longterm"]["anchor"]
    effective = policy["effective"]["longterm_profile"]

    assert effective["watch_score"] == anchor["watch_score"] - 0.5
    assert effective["core_score"] == anchor["core_score"] - 0.5
    assert effective["add_score"] == anchor["add_score"] - 0.5
    assert effective["hold_score"] == anchor["hold_score"]
    assert effective["trim_score"] == anchor["trim_score"]
    assert effective["exit_score"] == anchor["exit_score"]
    assert policy["daily_overlay"]["safety"] == {
        "forced_buy_enabled": False,
        "forced_sell_enabled": False,
        "longterm_hold_trim_exit_changed": False,
    }


def test_daily_overlay_is_fingerprinted_into_effective_policy() -> None:
    first = build_premarket_parameter_policy(
        market_strength=25,
        session_date="2026-07-31",
    )
    second = build_premarket_parameter_policy(
        market_strength=75,
        session_date="2026-07-31",
    )

    assert len(first["daily_overlay"]["overlay_fingerprint"]) == 64
    assert first["effective"]["daily_overlay"] == first["daily_overlay"]
    assert first["policy_id"] != second["policy_id"]
    assert first["daily_overlay"]["provenance"]["source"] == (
        "checked_in_conservative_domain"
    )


@pytest.mark.parametrize(
    ("anchor", "strength", "expected"),
    ((50, 100, 50.0), (70, 0, 70.0)),
)
def test_daily_overlay_shortterm_score_stays_inside_absolute_50_70(
    anchor: int,
    strength: int,
    expected: float,
) -> None:
    config = load_premarket_parameter_config()
    config["shortterm"]["trade"]["defaults"]["minimum_total_score"] = anchor

    policy = build_premarket_parameter_policy(
        market_strength=strength,
        session_date="2026-07-31",
        config=config,
    )

    assert policy["effective"]["shortterm_profile"][
        "minimum_total_score"
    ] == expected


def test_weekly_fingerprinted_overlay_schema_has_a_future_consumer() -> None:
    config = load_premarket_parameter_config()
    config["daily_overlay"]["weekly_search_enabled"] = True
    config = load_premarket_parameter_config_from_payload(config)
    parameters = config["daily_overlay"]["defaults"]
    shortterm = {"daily_overlay_parameters": parameters}
    longterm = {"daily_overlay_parameters": parameters}

    resolved, provenance = _daily_overlay_parameter_source(
        runtime_profile={"status": "auto_validated_applied"},
        shortterm_profile=shortterm,
        longterm_profile=longterm,
        config=config,
    )

    assert resolved == parameters
    assert provenance["source"] == "weekly_fingerprinted_lane_profiles"
    assert provenance["fallback_reasons"] == []


def test_all_scoring_and_trading_parameter_groups_are_present() -> None:
    policy = build_premarket_parameter_policy(
        anomaly_risk_weights={"max_penalty": 8},
        market_strength=75,
    )

    assert policy["requested"]["anomaly_max_penalty"] == 8.0
    assert policy["anomaly_risk_weights"] == {"max_penalty": 0.0}
    assert policy["anomaly"]["execution"]["mode"] == "shadow"
    assert policy["shortterm"]["scoring"]["rs"]["defaults"]["gap_weight"] == 70
    assert policy["shortterm"]["scoring"]["pattern"]["defaults"]["component_weights"]["atr"] == 15
    assert policy["shortterm"]["scoring"]["quality"]["defaults"]["component_weights"] == {
        "atr": 25,
        "gap20": 25,
        "gap60": 30,
        "volume": 20,
    }
    assert policy["longterm"]["scoring"]["defaults"]["industry_turnaround_weight"] == 60
    assert policy["longterm"]["portfolio"]["defaults"]["core_score"] == 72
    assert policy["anomaly"]["defaults"]["short_window_weights"] == {
        "today": 50,
        "five_day": 30,
        "twenty_day": 20,
    }
    assert policy["anomaly"]["defaults"]["composite_weights"] == {
        "short_flow": 85,
        "loan_balance": 15,
    }
    assert policy["anomaly"]["defaults"]["short_evidence_weights"] == {
        "volume_ratio_flow": 70,
        "trade_value_ratio": 15,
        "trade_value_spike": 15,
    }
    assert sum(policy["anomaly"]["defaults"]["short_evidence_weights"].values()) == 100
    assert policy["anomaly"]["user_controls"] == [
        "short_window_weights",
        "short_evidence_weights",
        "composite_weights",
        "risk_range_scale",
        "max_penalty",
    ]
    assert policy["safety"]["anomaly_forced_sell_enabled"] is False
    assert policy["safety"]["target_forced_buy_enabled"] is False
    assert policy["safety"]["parameter_application_authorizes_orders"] is False
    assert policy["safety"]["broker_order_authority_unchanged"] is True
    assert policy["sell_policy"] == {
        "price_evidence_required": True,
        "regime_forced_sell_enabled": False,
        "anomaly_forced_sell_enabled": False,
    }
    assert len(policy["config_fingerprint"]) == 64


def test_fifty_million_goal_has_funded_slots_and_forty_session_capacity() -> None:
    from domains.risk.risk_service_application import RiskService

    policy = build_premarket_parameter_policy(
        account_equity_krw=50_000_000,
        market_strength=100,
        readiness={key: True for key in load_premarket_parameter_config()["premarket"]["required_readiness"]},
        session_date="2026-09-08",
    )
    allocation = policy["active_allocation_parameters"]
    assert allocation["ramp_sessions"] == 40
    assert 30_000_000 <= allocation["target_exposure_krw"] <= 40_000_000
    assert allocation["shortterm_target_position_count"] == 24
    assert allocation["longterm_target_position_count"] == 16
    assert allocation["rolling_20_session_buy_cap_krw"] * 2 >= allocation["target_exposure_krw"]
    assert allocation["shortterm_position_notional_krw"] == 1_000_000
    risk = RiskService()
    receipt = risk.apply_runtime_parameters(
        shortterm_profile=policy["shortterm"]["effective_profile"],
        active_allocation_parameters=allocation,
    )
    assert receipt["orders_authorized"] is False
    capital = risk.build_capital_profile(account_equity=50_000_000)
    regime = risk.assess_market_regime(
        actionable_candidates_count=5, top_candidate_score=70,
        consecutive_stop_losses=0, daily_realized_pnl=0,
        capital_deployment_profile="seed_15m_fast", capital_profile_name=capital.name,
    )
    assert capital.max_open_positions == 24
    assert regime.target_position_count == 24
    assert risk.build_capital_profile(account_equity=10_000_000).max_open_positions == 12
    blocked = build_premarket_parameter_policy(
        account_equity_krw=50_000_000, market_strength=100,
        readiness={key: False for key in load_premarket_parameter_config()["premarket"]["required_readiness"]},
        session_date="2026-09-08",
    )
    risk.apply_runtime_parameters(
        shortterm_profile=blocked["shortterm"]["effective_profile"],
        active_allocation_parameters=blocked["active_allocation_parameters"],
    )
    assert risk.config.runtime_target_position_count == 0
    assert risk.config.runtime_daily_new_buy_cap_krw == 0
    assert risk.build_capital_profile(account_equity=50_000_000).max_open_positions == 12
    risk.apply_runtime_parameters(shortterm_profile=None, active_allocation_parameters=None)
    assert risk.build_capital_profile(account_equity=50_000_000).max_open_positions == 12


@pytest.mark.parametrize("outage_sessions,protective_sell", [(set(), False), ({5, 6, 7}, False), (set(), True)])
def test_goal_capacity_uses_real_budget_reader_over_forty_sessions(outage_sessions, protective_sell) -> None:
    """Capacity only: abundant qualified signals and flat prices are synthetic."""
    from datetime import datetime, timedelta, timezone
    from domains.risk.daily_buy_budget_policy import shared_buy_budget_limits

    now = datetime(2026, 9, 8, 11, 0, tzinfo=timezone(timedelta(hours=9)))
    rows, holdings = [], []
    config = load_premarket_parameter_config()
    for session in range(40):
        if session:
            now += timedelta(days=1)
            while now.weekday() >= 5:
                now += timedelta(days=1)
        if protective_sell and session == 15 and holdings:
            sold = holdings.pop(0)
            rows.append({**sold, "action": "SELL", "ts": now.isoformat(), "order_id": f"sell-{session}"})
        ready = session not in outage_sessions
        for lane in ("shortterm", "longterm"):
            invested = sum(row["qty"] * row["price"] for row in holdings)
            policy = build_premarket_parameter_policy(
                account_equity_krw=50_000_000, market_strength=100,
                current_invested_notional_krw=invested,
                readiness={key: ready for key in config["premarket"]["required_readiness"]},
                session_date=now.date(),
            )
            allocation = policy["active_allocation_parameters"]
            limits = shared_buy_budget_limits(
                rows, daily_cap_krw=allocation["daily_new_buy_hard_krw"],
                rolling_5_session_cap_krw=allocation["rolling_5_session_buy_cap_krw"],
                rolling_20_session_cap_krw=allocation["rolling_20_session_buy_cap_krw"],
                now=now, strategy_scope=lane,
                strategy_share_ratio=allocation["shortterm_share_ratio"] if lane == "shortterm" else allocation["longterm_share_ratio"],
            )
            if not ready:
                assert limits["effective_remaining_krw"] == 0
                continue
            lane_holdings = [row for row in holdings if row["strategy_scope"] == lane]
            if len(lane_holdings) >= allocation[f"{lane}_target_position_count"]:
                continue
            quantity = int(min(1_000_000, limits["effective_remaining_krw"], 50_000_000 - invested) / 10_000)
            if quantity < 20:
                continue
            row = {"code": f"{lane}-{session}", "order_id": f"{lane}-{session}", "action": "BUY", "status": "FILLED", "qty": quantity, "filled_qty": quantity, "price": 10_000, "fill_price": 10_000, "ts": now.isoformat(), "strategy_scope": lane}
            rows.append(row)
            holdings.append(row)
    value = sum(row["qty"] * row["price"] for row in holdings)
    assert 30_000_000 <= value <= 40_000_000
    assert len(holdings) > 12
    assert len([row for row in holdings if row["strategy_scope"] == "shortterm"]) <= 24
    assert len([row for row in holdings if row["strategy_scope"] == "longterm"]) <= 16


def test_policy_id_is_stable_for_same_effective_inputs() -> None:
    kwargs = {
        "candidate_score_weights": {"rs": 50, "pattern": 35, "quality": 15},
        "market_strength": 51.5,
        "ramp_sessions": 80,
        "session_date": "2026-07-31",
        "generated_at": "2026-07-31T08:20:00+09:00",
    }
    first = build_premarket_parameter_policy(**kwargs)
    second = build_premarket_parameter_policy(**kwargs)

    assert first["policy_id"] == second["policy_id"]


def test_config_rejects_non_automatic_mode(tmp_path: Path) -> None:
    payload = load_premarket_parameter_config()
    payload["mode"] = "shadow"
    path = tmp_path / "premarket.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="mode must remain automatic"):
        load_premarket_parameter_config(path)


def test_config_has_no_manual_parameter_approval_contract() -> None:
    config_path = (
        Path(__file__).resolve().parents[1]
        / "config"
        / "premarket_parameter_policy.json"
    )
    raw = config_path.read_text(encoding="utf-8")
    config = load_premarket_parameter_config()

    assert "manual" not in raw.lower()
    assert "approval" not in raw.lower()
    assert "live_apply_requires_separate_approval" not in raw
    assert config["premarket"]["automatic_validation"] is True
    assert config["premarket"]["automatic_runtime_profile_apply"] is True
    assert config["premarket"]["atomic_runtime_apply"] is True
    assert config["shortterm"]["trade"]["defaults"][
        "wait_now_tolerance_pct"
    ] == 0.0
    assert 0.0 in config["shortterm"]["trade"]["search"][
        "wait_now_tolerance_pct"
    ]["values"]


def test_config_rejects_non_monotonic_allocation_curve(tmp_path: Path) -> None:
    payload = load_premarket_parameter_config()
    payload["allocation"]["curve"][2]["target_exposure_ratio"] = 0.05
    path = tmp_path / "premarket.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="target exposure must be monotonic"):
        load_premarket_parameter_config(path)
