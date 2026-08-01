from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Mapping


def _finite_nonnegative(value: float, *, field: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0.0:
        raise ValueError(f"{field} must be a finite non-negative number.")
    return parsed


def _finite(value: Any, *, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite number.") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be a finite number.")
    return parsed


def _validate_numeric_dataclass(value: Any, *, prefix: str) -> None:
    for item in fields(type(value)):
        _finite(getattr(value, item.name), field=f"{prefix}.{item.name}")


def _clamp(value: float, minimum: float = 0.0, maximum: float = 100.0) -> float:
    return max(minimum, min(maximum, float(value)))


@dataclass(frozen=True)
class IndustryTurnaroundScoreProfile:
    fallback_rs_weight: float = 0.45
    fallback_breadth_weight: float = 0.35
    fallback_long_ma_weight: float = 0.20
    base_score: float = 52.0
    return_3m_floor: float = -15.0
    return_3m_ceiling: float = 25.0
    return_3m_multiplier: float = 0.75
    return_6m_floor: float = -25.0
    return_6m_ceiling: float = 35.0
    return_6m_multiplier: float = 0.55
    return_12m_low_ceiling: float = 18.0
    return_12m_low_bonus: float = 9.0
    return_12m_mid_ceiling: float = 45.0
    return_12m_mid_bonus: float = 3.0
    return_12m_overheat_penalty_multiplier: float = 0.28
    return_12m_overheat_penalty_cap: float = 20.0
    acceleration_monthly_spread_min: float = 0.75
    acceleration_return_6m_min: float = 6.0
    acceleration_bonus: float = 12.0
    slowdown_monthly_spread_min: float = 1.5
    slowdown_return_12m_min: float = 25.0
    slowdown_penalty: float = 8.0
    breadth_center: float = 50.0
    breadth_multiplier: float = 0.12
    long_ma_center: float = 50.0
    long_ma_multiplier: float = 0.08
    rs_center: float = 50.0
    rs_multiplier: float = 0.10


@dataclass(frozen=True)
class StockRecoveryScoreProfile:
    base_score: float = 46.0
    return_3m_floor: float = -15.0
    return_3m_ceiling: float = 30.0
    return_3m_multiplier: float = 0.9
    return_6m_floor: float = -25.0
    return_6m_ceiling: float = 40.0
    return_6m_multiplier: float = 0.45
    return_12m_low_ceiling: float = 20.0
    return_12m_low_bonus: float = 8.0
    return_12m_overheat_floor: float = 80.0
    return_12m_overheat_penalty_multiplier: float = 0.18
    return_12m_overheat_penalty_cap: float = 22.0
    above_ma120_bonus: float = 5.0
    early_turn_bonus: float = 12.0
    extended_momentum_penalty: float = 14.0
    fallback_rs_weight: float = 0.35
    fallback_gap20_weight: float = 0.35
    fallback_gap60_weight: float = 0.30


@dataclass(frozen=True)
class LiquidityRiskScoreProfile:
    base_score: float = 72.0
    volume_strong_floor: float = 1.2
    volume_strong_bonus: float = 12.0
    volume_thin_ceiling: float = 0.7
    volume_thin_penalty: float = 12.0
    atr_stable_ceiling: float = 4.0
    atr_stable_bonus: float = 8.0
    atr_high_floor: float = 9.0
    atr_high_penalty: float = 18.0
    trading_value_available_bonus: float = 4.0


@dataclass(frozen=True)
class LongTermScoreProfile:
    industry_turnaround_weight: float = 60.0
    stock_recovery_weight: float = 25.0
    liquidity_risk_weight: float = 15.0
    industry: IndustryTurnaroundScoreProfile = field(
        default_factory=IndustryTurnaroundScoreProfile
    )
    recovery: StockRecoveryScoreProfile = field(
        default_factory=StockRecoveryScoreProfile
    )
    liquidity: LiquidityRiskScoreProfile = field(
        default_factory=LiquidityRiskScoreProfile
    )

    def normalized_weights(self) -> tuple[float, float, float]:
        industry = _finite_nonnegative(
            self.industry_turnaround_weight,
            field="industry_turnaround_weight",
        )
        recovery = _finite_nonnegative(
            self.stock_recovery_weight,
            field="stock_recovery_weight",
        )
        liquidity = _finite_nonnegative(
            self.liquidity_risk_weight,
            field="liquidity_risk_weight",
        )
        total = industry + recovery + liquidity
        if total <= 0.0:
            raise ValueError("Long-term score profile weights must have a positive sum.")
        return industry / total, recovery / total, liquidity / total

    def percentage_weights(self) -> dict[str, float]:
        industry, recovery, liquidity = self.normalized_weights()
        return {
            "industry_turnaround_weight": round(industry * 100.0, 4),
            "stock_recovery_weight": round(recovery * 100.0, 4),
            "liquidity_risk_weight": round(liquidity * 100.0, 4),
        }


DEFAULT_LONGTERM_SCORE_PROFILE = LongTermScoreProfile()


@dataclass(frozen=True)
class LongTermPortfolioProfile:
    watch_score: float = 58.0
    core_score: float = 72.0
    add_score: float = 68.0
    hold_score: float = 55.0
    trim_score: float = 48.0
    exit_score: float = 40.0
    maximum_positions: int = 10
    maximum_single_position_ratio: float = 0.10
    maximum_sector_ratio: float = 0.30
    rebalance_sessions: int = 20
    minimum_holding_sessions: int = 20

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_LONGTERM_PORTFOLIO_PROFILE = LongTermPortfolioProfile()


def _dataclass_from_mapping(
    type_: type[Any],
    value: Mapping[str, Any] | None,
    default: Any,
) -> Any:
    if not isinstance(value, Mapping):
        return default
    allowed = {item.name for item in fields(type_)}
    payload = {
        key: item
        for key, item in dict(value).items()
        if key in allowed
    }
    return type_(**payload)


def longterm_score_profile_from_parameters(
    profile: Mapping[str, Any] | None,
) -> LongTermScoreProfile:
    if not isinstance(profile, Mapping):
        return DEFAULT_LONGTERM_SCORE_PROFILE
    outer = profile.get("outer_weights")
    scoring = profile.get("longterm_scoring_parameters")
    outer = outer if isinstance(outer, Mapping) else {}
    scoring = scoring if isinstance(scoring, Mapping) else {}
    resolved = LongTermScoreProfile(
        industry_turnaround_weight=float(
            outer.get(
                "industry_turnaround",
                scoring.get(
                    "industry_turnaround_weight",
                    DEFAULT_LONGTERM_SCORE_PROFILE.industry_turnaround_weight,
                ),
            )
        ),
        stock_recovery_weight=float(
            outer.get(
                "stock_recovery",
                scoring.get(
                    "stock_recovery_weight",
                    DEFAULT_LONGTERM_SCORE_PROFILE.stock_recovery_weight,
                ),
            )
        ),
        liquidity_risk_weight=float(
            outer.get(
                "liquidity_stability",
                scoring.get(
                    "liquidity_stability_weight",
                    DEFAULT_LONGTERM_SCORE_PROFILE.liquidity_risk_weight,
                ),
            )
        ),
        industry=_dataclass_from_mapping(
            IndustryTurnaroundScoreProfile,
            scoring.get("industry") if isinstance(scoring, Mapping) else None,
            DEFAULT_LONGTERM_SCORE_PROFILE.industry,
        ),
        recovery=_dataclass_from_mapping(
            StockRecoveryScoreProfile,
            scoring.get("stock_recovery") if isinstance(scoring, Mapping) else None,
            DEFAULT_LONGTERM_SCORE_PROFILE.recovery,
        ),
        liquidity=_dataclass_from_mapping(
            LiquidityRiskScoreProfile,
            scoring.get("liquidity_stability") if isinstance(scoring, Mapping) else None,
            DEFAULT_LONGTERM_SCORE_PROFILE.liquidity,
        ),
    )
    resolved.normalized_weights()
    _validate_numeric_dataclass(resolved.industry, prefix="industry")
    _validate_numeric_dataclass(resolved.recovery, prefix="stock_recovery")
    _validate_numeric_dataclass(
        resolved.liquidity,
        prefix="liquidity_stability",
    )
    return resolved


def longterm_portfolio_profile_from_parameters(
    profile: Mapping[str, Any] | None,
) -> LongTermPortfolioProfile:
    resolved = _dataclass_from_mapping(
        LongTermPortfolioProfile,
        profile,
        DEFAULT_LONGTERM_PORTFOLIO_PROFILE,
    )
    normalized = LongTermPortfolioProfile(
        watch_score=_finite(resolved.watch_score, field="watch_score"),
        core_score=_finite(resolved.core_score, field="core_score"),
        add_score=_finite(resolved.add_score, field="add_score"),
        hold_score=_finite(resolved.hold_score, field="hold_score"),
        trim_score=_finite(resolved.trim_score, field="trim_score"),
        exit_score=_finite(resolved.exit_score, field="exit_score"),
        maximum_positions=max(1, int(resolved.maximum_positions)),
        maximum_single_position_ratio=max(
            0.0,
            min(
                1.0,
                _finite(
                    resolved.maximum_single_position_ratio,
                    field="maximum_single_position_ratio",
                ),
            ),
        ),
        maximum_sector_ratio=max(
            0.0,
            min(
                1.0,
                _finite(
                    resolved.maximum_sector_ratio,
                    field="maximum_sector_ratio",
                ),
            ),
        ),
        rebalance_sessions=max(1, int(resolved.rebalance_sessions)),
        minimum_holding_sessions=max(0, int(resolved.minimum_holding_sessions)),
    )
    if normalized.core_score < normalized.watch_score:
        raise ValueError("core_score must be greater than or equal to watch_score.")
    if not (
        normalized.add_score
        >= normalized.hold_score
        >= normalized.trim_score
        >= normalized.exit_score
    ):
        raise ValueError(
            "Portfolio score thresholds must satisfy "
            "add_score >= hold_score >= trim_score >= exit_score."
        )
    if (
        normalized.maximum_sector_ratio
        < normalized.maximum_single_position_ratio
    ):
        raise ValueError(
            "maximum_sector_ratio must be greater than or equal to "
            "maximum_single_position_ratio."
        )
    return normalized


def compute_industry_turnaround_score(
    *,
    return_3m: float | None,
    return_6m: float | None,
    return_12m: float | None,
    breadth_positive: float,
    long_ma_above: float,
    rs_score: float,
    profile: IndustryTurnaroundScoreProfile,
) -> float:
    if return_3m is None and return_6m is None and return_12m is None:
        return _clamp(
            rs_score * profile.fallback_rs_weight
            + breadth_positive * profile.fallback_breadth_weight
            + long_ma_above * profile.fallback_long_ma_weight
        )

    score = profile.base_score
    if return_3m is not None:
        score += _clamp(
            return_3m,
            profile.return_3m_floor,
            profile.return_3m_ceiling,
        ) * profile.return_3m_multiplier
    if return_6m is not None:
        score += _clamp(
            return_6m,
            profile.return_6m_floor,
            profile.return_6m_ceiling,
        ) * profile.return_6m_multiplier
    if return_12m is not None:
        if return_12m <= profile.return_12m_low_ceiling:
            score += profile.return_12m_low_bonus
        elif return_12m <= profile.return_12m_mid_ceiling:
            score += profile.return_12m_mid_bonus
        else:
            score -= min(
                profile.return_12m_overheat_penalty_cap,
                (return_12m - profile.return_12m_mid_ceiling)
                * profile.return_12m_overheat_penalty_multiplier,
            )
    if return_3m is not None and return_6m is not None and return_12m is not None:
        monthly_3m = return_3m / 3.0
        monthly_6m = return_6m / 6.0
        monthly_12m = return_12m / 12.0
        if (
            monthly_3m
            >= monthly_12m + profile.acceleration_monthly_spread_min
            and return_6m > profile.acceleration_return_6m_min
        ):
            score += profile.acceleration_bonus
        if (
            monthly_3m
            < monthly_6m - profile.slowdown_monthly_spread_min
            and return_12m > profile.slowdown_return_12m_min
        ):
            score -= profile.slowdown_penalty
    score += (
        breadth_positive - profile.breadth_center
    ) * profile.breadth_multiplier
    score += (long_ma_above - profile.long_ma_center) * profile.long_ma_multiplier
    score += (rs_score - profile.rs_center) * profile.rs_multiplier
    return _clamp(score)


def compute_stock_recovery_score(
    *,
    return_3m: float | None,
    return_6m: float | None,
    return_12m: float | None,
    above_ma120: bool,
    cycle_phase: str | None,
    rs_score: float,
    gap20: float,
    gap60: float,
    profile: StockRecoveryScoreProfile,
) -> float:
    if return_3m is not None or return_6m is not None or return_12m is not None:
        score = profile.base_score
        if return_3m is not None:
            score += _clamp(
                return_3m,
                profile.return_3m_floor,
                profile.return_3m_ceiling,
            ) * profile.return_3m_multiplier
        if return_6m is not None:
            score += _clamp(
                return_6m,
                profile.return_6m_floor,
                profile.return_6m_ceiling,
            ) * profile.return_6m_multiplier
        if return_12m is not None:
            if return_12m <= profile.return_12m_low_ceiling:
                score += profile.return_12m_low_bonus
            elif return_12m >= profile.return_12m_overheat_floor:
                score -= min(
                    profile.return_12m_overheat_penalty_cap,
                    (return_12m - profile.return_12m_overheat_floor)
                    * profile.return_12m_overheat_penalty_multiplier,
                )
        if above_ma120:
            score += profile.above_ma120_bonus
        if cycle_phase == "early_turn":
            score += profile.early_turn_bonus
        if cycle_phase == "extended_momentum":
            score -= profile.extended_momentum_penalty
        return _clamp(score)

    return _clamp(
        _clamp(rs_score) * profile.fallback_rs_weight
        + _clamp(50.0 + gap20) * profile.fallback_gap20_weight
        + _clamp(50.0 + gap60) * profile.fallback_gap60_weight
    )


def compute_liquidity_risk_score(
    *,
    vol_ratio: float | None,
    atr: float | None,
    has_average_trading_value: bool,
    profile: LiquidityRiskScoreProfile,
) -> float:
    score = profile.base_score
    if vol_ratio is not None:
        if vol_ratio >= profile.volume_strong_floor:
            score += profile.volume_strong_bonus
        elif vol_ratio < profile.volume_thin_ceiling:
            score -= profile.volume_thin_penalty
    if atr is not None:
        if atr <= profile.atr_stable_ceiling:
            score += profile.atr_stable_bonus
        elif atr >= profile.atr_high_floor:
            score -= profile.atr_high_penalty
    if has_average_trading_value:
        score += profile.trading_value_available_bonus
    return _clamp(score)


def compute_longterm_score(
    *,
    industry_turnaround_score: float,
    stock_recovery_score: float,
    liquidity_risk_score: float,
    anomaly_risk_penalty: float,
    profile: LongTermScoreProfile = DEFAULT_LONGTERM_SCORE_PROFILE,
) -> float:
    industry_weight, recovery_weight, liquidity_weight = (
        profile.normalized_weights()
    )
    weighted_score = (
        _clamp(industry_turnaround_score) * industry_weight
        + _clamp(stock_recovery_score) * recovery_weight
        + _clamp(liquidity_risk_score) * liquidity_weight
    )
    penalty = _clamp(anomaly_risk_penalty, 0.0, 10.0)
    return _clamp(weighted_score - penalty)
