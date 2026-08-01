from __future__ import annotations

import json
from pathlib import Path

import pytest

from domains.risk.premarket_parameter_policy import (
    build_premarket_parameter_policy,
    derive_market_strength,
    interpolate_allocation_parameters,
    load_premarket_parameter_config,
    stabilize_market_strength,
)
from domains.strategy_parameters.runtime_profile import (
    build_checked_in_runtime_profile,
    build_runtime_profile_from_harness,
    config_fingerprint,
    lane_profile,
    profile_fingerprint,
)


def _validated_runtime_profile() -> dict:
    config = load_premarket_parameter_config()
    checked_in = build_checked_in_runtime_profile(
        config=config,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:10:00+09:00",
    )
    shortterm = lane_profile(checked_in, "shortterm")
    longterm = lane_profile(checked_in, "longterm")
    shortterm["profile_id"] = "shortterm-auto-test"
    shortterm["outer_weights"] = {
        "rs": 55,
        "pattern": 30,
        "quality": 15,
    }
    shortterm["minimum_total_score"] = 54
    shortterm["max_penalty"] = 7
    shortterm["anomaly_parameters"]["composite_weights"] = {
        "short_flow": 80,
        "loan_balance": 20,
    }
    longterm["profile_id"] = "longterm-auto-test"
    longterm["watch_score"] = 56
    longterm["max_penalty"] = shortterm["max_penalty"]
    longterm["anomaly_parameters"] = dict(shortterm["anomaly_parameters"])
    return build_runtime_profile_from_harness(
        {
            "automatic_promotion": {
                "status": "auto_live_ready",
                "live_apply_allowed": True,
                "config_fingerprint": config_fingerprint(config),
                "evidence_fingerprint": "a" * 64,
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
        generated_at="2026-07-31T08:15:00+09:00",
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
        "rs": 50.0,
        "pattern": 35.0,
        "quality": 15.0,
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
    assert active["ramp_sessions"] == 60
    assert policy["orders_ready"] is False
    assert active["display_reference_only"] is True
    assert active["daily_new_buy_hard_krw"] > 0.0

    scaled = build_premarket_parameter_policy(
        account_equity_krw=30_000_000,
        market_strength=25,
    )
    assert scaled["active_allocation_parameters"]["target_exposure_krw"] == 4_500_000.0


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
    assert active["ramp_sessions"] == 60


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
    assert policy["effective"]["ramp_sessions"] == 60
    assert "market_data_fresh" in policy["fallback_reasons"]
    assert policy["orders_ready"] is False
    assert policy["active_allocation_parameters"][
        "daily_new_buy_hard_krw"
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
        "rs": 55.0,
        "pattern": 30.0,
        "quality": 15.0,
    }
    effective = policy["effective"]
    assert effective["shortterm_profile"]["minimum_total_score"] == 54
    assert effective["longterm_profile"]["watch_score"] == 56
    assert effective["outer_weights"]["shortterm"]["rs"] == 55.0
    assert effective["anomaly_parameters"]["max_penalty"] == 7.0
    assert effective["anomaly_parameters"]["composite_weights"] == {
        "short_flow": 80,
        "loan_balance": 20,
    }
    assert effective["trade_parameters"]["shortterm"][
        "wait_now_tolerance_pct"
    ] == 0.0
    assert effective["trade_parameters"]["longterm"]["minimum_score"] == 58
    assert "manual_live_approval_required" not in policy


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
    assert anomaly["max_penalty"] == 4.0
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


def test_all_scoring_and_trading_parameter_groups_are_present() -> None:
    policy = build_premarket_parameter_policy(
        anomaly_risk_weights={"max_penalty": 8},
        market_strength=75,
    )

    assert policy["anomaly_risk_weights"] == {"max_penalty": 8.0}
    assert policy["shortterm"]["scoring"]["rs"]["defaults"]["gap_weight"] == 70
    assert policy["shortterm"]["scoring"]["pattern"]["defaults"]["component_weights"]["atr"] == 15
    assert policy["shortterm"]["scoring"]["quality"]["defaults"]["component_weights"]["volume"] == 25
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
    assert policy["anomaly"]["user_controls"] == ["max_penalty"]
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
