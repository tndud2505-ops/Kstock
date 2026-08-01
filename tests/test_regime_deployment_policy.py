from __future__ import annotations

from domains.risk.regime_deployment_policy import (
    build_continuous_deployment_plan,
    build_regime_deployment_plan,
    get_continuous_deployment_parameters,
)


def test_continuous_strength_scales_target_and_short_long_split() -> None:
    parameters = get_continuous_deployment_parameters(
        market_strength=75,
        ramp_sessions=60,
    )
    plan = build_continuous_deployment_plan(
        market_strength=75,
        ramp_sessions=60,
        account_equity_krw=20_000_000,
        invested_notional_krw=0,
    )

    assert parameters.target_exposure_ratio == 0.55
    assert parameters.shortterm_share_ratio == 0.55
    assert parameters.longterm_share_ratio == 0.45
    assert plan.target_exposure_krw == 11_000_000.0
    assert plan.shortterm_target_krw == 6_050_000.0
    assert plan.longterm_target_krw == 4_950_000.0
    assert plan.planned_new_buy_krw == round(11_000_000 / 60, 4)
    assert plan.shadow_only is True


def test_intermediate_strength_does_not_jump_between_named_regimes() -> None:
    lower = get_continuous_deployment_parameters(market_strength=50)
    middle = get_continuous_deployment_parameters(market_strength=62.5)
    upper = get_continuous_deployment_parameters(market_strength=75)

    assert lower.target_exposure_ratio < middle.target_exposure_ratio < upper.target_exposure_ratio
    assert middle.target_exposure_ratio == 0.45


def test_target_is_not_mandatory_and_overexposure_never_forces_sell() -> None:
    plan = build_continuous_deployment_plan(
        market_strength=25,
        account_equity_krw=20_000_000,
        invested_notional_krw=5_000_000,
    )

    assert plan.current_exposure_ratio == 0.25
    assert plan.effective_new_buy_cap_krw == 0.0
    assert plan.planned_new_buy_krw == 0.0
    assert plan.over_exposure_ceiling is True
    assert plan.requires_forced_sell is False
    assert plan.target_is_mandatory is False


def test_rolling_caps_limit_gradual_buy_plan() -> None:
    plan = build_continuous_deployment_plan(
        market_strength=75,
        ramp_sessions=20,
        account_equity_krw=20_000_000,
        invested_notional_krw=4_000_000,
        rolling_5d_buy_krw=1_350_000,
        rolling_20d_buy_krw=2_350_000,
    )

    assert plan.rolling_5d_remaining_krw == 50_000.0
    assert plan.rolling_20d_remaining_krw == 50_000.0
    assert plan.effective_new_buy_cap_krw == 50_000.0
    assert plan.planned_new_buy_krw == 50_000.0


def test_legacy_regime_api_is_only_a_continuous_curve_alias() -> None:
    plan = build_regime_deployment_plan(
        regime="good",
        account_equity_krw=20_000_000,
        invested_notional_krw=0,
    )

    assert plan.market_strength == 100.0
    assert plan.target_exposure_krw == 14_000_000.0
    assert plan.policy_mode == "continuous_curve_legacy_label_alias"
