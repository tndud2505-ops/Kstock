from __future__ import annotations

from dataclasses import dataclass

from domains.risk.premarket_parameter_policy import (
    LEGACY_REGIME_STRENGTH,
    interpolate_allocation_parameters,
    load_premarket_parameter_config,
)


_POLICY_CONFIG = load_premarket_parameter_config()
POLICY_ID = str(_POLICY_CONFIG["policy_key"])


@dataclass(frozen=True)
class ContinuousDeploymentParameters:
    market_strength: float
    target_exposure_ratio: float
    exposure_ceiling_ratio: float
    shortterm_share_ratio: float
    longterm_share_ratio: float
    daily_hard_buy_ratio: float
    rolling_5d_buy_cap_ratio: float
    rolling_20d_buy_cap_ratio: float
    ramp_sessions: int
    target_is_mandatory: bool = False
    forced_sell_to_target: bool = False


@dataclass(frozen=True)
class ContinuousDeploymentPlan:
    policy_id: str
    policy_mode: str
    market_strength: float
    account_equity_krw: float
    invested_notional_krw: float
    pending_buy_notional_krw: float
    current_exposure_ratio: float
    target_exposure_krw: float
    exposure_ceiling_krw: float
    shortterm_target_krw: float
    longterm_target_krw: float
    target_gap_krw: float
    ramp_sessions: int
    daily_hard_cap_krw: float
    rolling_5d_remaining_krw: float
    rolling_20d_remaining_krw: float
    exposure_ceiling_remaining_krw: float
    effective_new_buy_cap_krw: float
    planned_new_buy_krw: float
    over_exposure_ceiling: bool
    target_is_mandatory: bool
    requires_forced_sell: bool
    sell_management_unchanged: bool
    unused_budget_rolls_forward: bool
    shadow_only: bool


RegimeDeploymentParameters = ContinuousDeploymentParameters
RegimeDeploymentPlan = ContinuousDeploymentPlan


def get_continuous_deployment_parameters(
    *,
    market_strength: float,
    ramp_sessions: int | None = None,
) -> ContinuousDeploymentParameters:
    candidate_sessions = _POLICY_CONFIG["allocation"]["ramp"]["candidate_sessions"]
    selected_ramp = int(
        ramp_sessions
        if ramp_sessions is not None
        else _POLICY_CONFIG["allocation"]["ramp"]["default_sessions"]
    )
    if selected_ramp not in candidate_sessions:
        raise ValueError("ramp_sessions must be one of 20, 40, 60, or 80.")
    allocation = interpolate_allocation_parameters(
        market_strength,
        config=_POLICY_CONFIG,
    )
    return ContinuousDeploymentParameters(
        market_strength=float(allocation["market_strength"]),
        target_exposure_ratio=float(allocation["target_exposure_ratio"]),
        exposure_ceiling_ratio=float(allocation["ceiling_ratio"]),
        shortterm_share_ratio=float(allocation["shortterm_share_ratio"]),
        longterm_share_ratio=float(allocation["longterm_share_ratio"]),
        daily_hard_buy_ratio=float(allocation["daily_hard_buy_ratio"]),
        rolling_5d_buy_cap_ratio=float(allocation["rolling_5_buy_ratio"]),
        rolling_20d_buy_cap_ratio=float(allocation["rolling_20_buy_ratio"]),
        ramp_sessions=selected_ramp,
    )


def get_regime_deployment_parameters(
    regime: str,
) -> ContinuousDeploymentParameters:
    normalized = str(regime or "defensive").strip().lower()
    return get_continuous_deployment_parameters(
        market_strength=LEGACY_REGIME_STRENGTH.get(normalized, 25.0),
    )


def build_continuous_deployment_plan(
    *,
    market_strength: float,
    account_equity_krw: float,
    invested_notional_krw: float,
    pending_buy_notional_krw: float = 0.0,
    rolling_5d_buy_krw: float = 0.0,
    rolling_20d_buy_krw: float = 0.0,
    ramp_sessions: int | None = None,
    policy_mode: str = "continuous_curve",
) -> ContinuousDeploymentPlan:
    parameters = get_continuous_deployment_parameters(
        market_strength=market_strength,
        ramp_sessions=ramp_sessions,
    )
    equity = max(0.0, float(account_equity_krw or 0.0))
    invested = max(0.0, float(invested_notional_krw or 0.0))
    pending = max(0.0, float(pending_buy_notional_krw or 0.0))
    rolling_5d = max(0.0, float(rolling_5d_buy_krw or 0.0))
    rolling_20d = max(0.0, float(rolling_20d_buy_krw or 0.0))
    committed_exposure = invested + pending

    target_exposure_krw = equity * parameters.target_exposure_ratio
    exposure_ceiling_krw = equity * parameters.exposure_ceiling_ratio
    shortterm_target_krw = (
        target_exposure_krw * parameters.shortterm_share_ratio
    )
    longterm_target_krw = target_exposure_krw - shortterm_target_krw
    target_gap_krw = max(0.0, target_exposure_krw - committed_exposure)
    exposure_ceiling_remaining_krw = max(
        0.0,
        exposure_ceiling_krw - committed_exposure,
    )
    daily_hard_cap_krw = equity * parameters.daily_hard_buy_ratio
    rolling_5d_remaining_krw = max(
        0.0,
        equity * parameters.rolling_5d_buy_cap_ratio - rolling_5d,
    )
    rolling_20d_remaining_krw = max(
        0.0,
        equity * parameters.rolling_20d_buy_cap_ratio - rolling_20d,
    )
    effective_new_buy_cap_krw = min(
        daily_hard_cap_krw,
        rolling_5d_remaining_krw,
        rolling_20d_remaining_krw,
        exposure_ceiling_remaining_krw,
    )
    gradual_target_krw = (
        target_gap_krw / parameters.ramp_sessions
        if parameters.ramp_sessions > 0
        else 0.0
    )
    planned_new_buy_krw = min(
        gradual_target_krw,
        effective_new_buy_cap_krw,
    )
    return ContinuousDeploymentPlan(
        policy_id=POLICY_ID,
        policy_mode=str(policy_mode),
        market_strength=round(parameters.market_strength, 4),
        account_equity_krw=round(equity, 4),
        invested_notional_krw=round(invested, 4),
        pending_buy_notional_krw=round(pending, 4),
        current_exposure_ratio=round(invested / equity, 4) if equity > 0.0 else 0.0,
        target_exposure_krw=round(target_exposure_krw, 4),
        exposure_ceiling_krw=round(exposure_ceiling_krw, 4),
        shortterm_target_krw=round(shortterm_target_krw, 4),
        longterm_target_krw=round(longterm_target_krw, 4),
        target_gap_krw=round(target_gap_krw, 4),
        ramp_sessions=parameters.ramp_sessions,
        daily_hard_cap_krw=round(daily_hard_cap_krw, 4),
        rolling_5d_remaining_krw=round(rolling_5d_remaining_krw, 4),
        rolling_20d_remaining_krw=round(rolling_20d_remaining_krw, 4),
        exposure_ceiling_remaining_krw=round(
            exposure_ceiling_remaining_krw,
            4,
        ),
        effective_new_buy_cap_krw=round(effective_new_buy_cap_krw, 4),
        planned_new_buy_krw=round(planned_new_buy_krw, 4),
        over_exposure_ceiling=committed_exposure > exposure_ceiling_krw,
        target_is_mandatory=False,
        requires_forced_sell=False,
        sell_management_unchanged=True,
        unused_budget_rolls_forward=False,
        shadow_only=True,
    )


def build_regime_deployment_plan(
    *,
    regime: str,
    account_equity_krw: float,
    invested_notional_krw: float,
    pending_buy_notional_krw: float = 0.0,
    rolling_5d_buy_krw: float = 0.0,
    rolling_20d_buy_krw: float = 0.0,
) -> ContinuousDeploymentPlan:
    normalized = str(regime or "defensive").strip().lower()
    return build_continuous_deployment_plan(
        market_strength=LEGACY_REGIME_STRENGTH.get(normalized, 25.0),
        account_equity_krw=account_equity_krw,
        invested_notional_krw=invested_notional_krw,
        pending_buy_notional_krw=pending_buy_notional_krw,
        rolling_5d_buy_krw=rolling_5d_buy_krw,
        rolling_20d_buy_krw=rolling_20d_buy_krw,
        policy_mode="continuous_curve_legacy_label_alias",
    )
