from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any

from domains.execution.order_logic_domain import compute_stop_width_pct
from domains.risk.risk_logic_domain import (
    can_open_new_position,
    daily_buy_limit_blocked,
    group_exposure_blocked,
    snapshot_is_fresh,
    stop_loss_streak_blocked,
    stop_width_is_valid,
    symbol_buy_limit_blocked,
    total_positions_blocked,
    targets_are_valid,
    within_buy_window,
)

_KST = timezone(timedelta(hours=9))
_HARD_MAX_OPEN_POSITIONS = 12
FUNDED_MAX_OPEN_POSITIONS = 24
_HARD_MAX_DAILY_NEW_POSITIONS = 8
_HARD_MAX_NEW_BUYS_PER_CYCLE = 4
_FALLBACK_MINIMUM_RISK_REWARD = 1.5
_MINIMUM_SEARCH_RISK_REWARD = 1.3
_FAST_SEED_CAPITAL_PROFILES = frozenset(
    {"small_seed_10m", "seed_15m", "seed_30m", "seed_50m"}
)


@dataclass
class RiskConfig:
    daily_loss_limit: float = 300000.0
    max_daily_trade_actions: int = 20
    max_group_positions: int = 2
    max_open_positions: int = FUNDED_MAX_OPEN_POSITIONS
    max_daily_new_positions: int = 8
    max_new_buys_per_cycle: int = 4
    minimum_risk_reward: float = 1.5
    max_consecutive_stop_losses: int = 3
    per_trade_risk_pct: float = 0.006
    min_stop_width_pct: float = 0.8
    max_stop_width_pct: float = 12.0
    max_unrealized_drawdown_loss_ratio: float = 0.5
    snapshot_refresh_minutes: int = 180
    buy_start_hour: int = 9
    buy_start_minute: int = 15
    buy_end_hour: int = 15
    buy_end_minute: int = 20
    risk_off_daily_new_buy_target_krw: float = 0.0
    risk_off_daily_new_buy_cap_krw: float = 0.0
    risk_off_minimum_order_notional_krw: float = 0.0
    defensive_daily_new_buy_target_krw: float = 200_000.0
    defensive_daily_new_buy_cap_krw: float = 300_000.0
    defensive_minimum_order_notional_krw: float = 100_000.0
    neutral_daily_new_buy_target_krw: float = 400_000.0
    neutral_daily_new_buy_cap_krw: float = 500_000.0
    neutral_minimum_order_notional_krw: float = 200_000.0
    good_daily_new_buy_target_krw: float = 700_000.0
    good_daily_new_buy_cap_krw: float = 900_000.0
    good_minimum_order_notional_krw: float = 300_000.0
    runtime_allocation_active: bool = False
    runtime_target_investment_ratio: float = 0.0
    runtime_daily_new_buy_target_krw: float = 0.0
    runtime_daily_new_buy_cap_krw: float = 0.0
    runtime_total_daily_new_buy_target_krw: float = 0.0
    runtime_total_daily_new_buy_cap_krw: float = 0.0
    runtime_rolling_5_session_buy_cap_krw: float = 0.0
    runtime_rolling_20_session_buy_cap_krw: float = 0.0
    runtime_shortterm_share_ratio: float = 0.0
    runtime_target_position_count: int = 0


@dataclass(frozen=True)
class CapitalProfile:
    name: str
    capital_base: float
    daily_loss_limit: float
    max_group_positions: int
    max_open_positions: int
    max_daily_new_positions: int
    per_trade_risk_pct: float
    cash_reserve_pct: float
    position_pct_multiplier: float
    position_pct_cap: float


@dataclass(frozen=True)
class MarketRegimeProfile:
    name: str
    target_investment_ratio: float
    target_position_count: int
    max_new_buys_per_cycle: int
    allow_new_buys: bool
    reason: str
    daily_new_buy_target_krw: float
    daily_new_buy_cap_krw: float
    effective_minimum_order_notional_krw: float


@dataclass(frozen=True)
class LossReassessmentProfile:
    state: str
    classification: str
    allow_new_buys: bool
    position_scale: float
    reason: str
    reasons: tuple[str, ...] = ()
    next_unlock_conditions: tuple[str, ...] = ()


class RiskService:
    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config or RiskConfig()
        self._hard_max_open_positions = min(
            FUNDED_MAX_OPEN_POSITIONS,
            max(1, int(self.config.max_open_positions)),
        )
        self._hard_max_daily_new_positions = min(
            _HARD_MAX_DAILY_NEW_POSITIONS,
            max(1, int(self.config.max_daily_new_positions)),
        )
        self._hard_max_new_buys_per_cycle = min(
            _HARD_MAX_NEW_BUYS_PER_CYCLE,
            max(1, int(self.config.max_new_buys_per_cycle)),
        )
        self.apply_runtime_parameters(
            shortterm_profile=None,
            active_allocation_parameters=None,
        )

    def apply_runtime_parameters(
        self,
        *,
        shortterm_profile: dict[str, Any] | None,
        active_allocation_parameters: dict[str, Any] | None,
    ) -> dict[str, Any]:
        profile = (
            shortterm_profile
            if isinstance(shortterm_profile, dict)
            else {}
        )
        allocation = (
            active_allocation_parameters
            if isinstance(active_allocation_parameters, dict)
            else {}
        )

        def finite(value: Any, fallback: float) -> float:
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                return float(fallback)
            return parsed if math.isfinite(parsed) else float(fallback)

        def bounded_count(
            key: str,
            *,
            fallback: int,
            minimum: int,
            hard_ceiling: int,
        ) -> int:
            requested = int(finite(profile.get(key), fallback))
            return max(minimum, min(requested, hard_ceiling))

        self.config.minimum_risk_reward = max(
            _MINIMUM_SEARCH_RISK_REWARD,
            min(
                finite(
                    profile.get("minimum_risk_reward"),
                    _FALLBACK_MINIMUM_RISK_REWARD,
                ),
                5.0,
            ),
        )
        self.config.max_open_positions = bounded_count(
            "maximum_positions",
            fallback=_HARD_MAX_OPEN_POSITIONS,
            minimum=1,
            hard_ceiling=self._hard_max_open_positions,
        )
        self.config.max_daily_new_positions = bounded_count(
            "maximum_new_buys_per_day",
            fallback=_HARD_MAX_DAILY_NEW_POSITIONS,
            minimum=0,
            hard_ceiling=self._hard_max_daily_new_positions,
        )
        self.config.max_new_buys_per_cycle = bounded_count(
            "maximum_new_buys_per_cycle",
            fallback=_HARD_MAX_NEW_BUYS_PER_CYCLE,
            minimum=0,
            hard_ceiling=self._hard_max_new_buys_per_cycle,
        )

        soft_buy_krw = finite(
            allocation.get("daily_new_buy_soft_krw"),
            -1.0,
        )
        hard_buy_krw = finite(
            allocation.get("daily_new_buy_hard_krw"),
            -1.0,
        )
        target_ratio = finite(
            allocation.get("target_exposure_ratio"),
            -1.0,
        )
        rolling_5_cap_krw = finite(
            allocation.get("rolling_5_session_buy_cap_krw"),
            -1.0,
        )
        rolling_20_cap_krw = finite(
            allocation.get("rolling_20_session_buy_cap_krw"),
            -1.0,
        )
        shortterm_share_ratio = finite(
            allocation.get("shortterm_share_ratio"),
            -1.0,
        )
        orders_ready = allocation.get("orders_ready")
        if orders_ready is False:
            soft_buy_krw = 0.0
            hard_buy_krw = 0.0
            rolling_5_cap_krw = 0.0
            rolling_20_cap_krw = 0.0
            target_ratio = 0.0
        allocation_active = bool(
            profile
            and allocation
            and soft_buy_krw >= 0.0
            and hard_buy_krw >= 0.0
            and rolling_5_cap_krw >= 0.0
            and rolling_20_cap_krw >= 0.0
            and 0.0 <= target_ratio <= 1.0
            and 0.0 <= shortterm_share_ratio <= 1.0
        )
        funded_count = int(finite(allocation.get("shortterm_target_position_count"), 0))
        self.config.runtime_target_position_count = (
            min(funded_count, self._hard_max_open_positions)
            if allocation_active and orders_ready is True and 0 < funded_count <= FUNDED_MAX_OPEN_POSITIONS
            else 0
        )
        self.config.max_open_positions = bounded_count(
            "maximum_positions", fallback=_HARD_MAX_OPEN_POSITIONS, minimum=1,
            hard_ceiling=(self._hard_max_open_positions if self.config.runtime_target_position_count else min(self._hard_max_open_positions, _HARD_MAX_OPEN_POSITIONS)),
        )
        self.config.runtime_allocation_active = allocation_active
        self.config.runtime_total_daily_new_buy_cap_krw = (
            max(0.0, hard_buy_krw)
            if allocation_active
            else 0.0
        )
        self.config.runtime_total_daily_new_buy_target_krw = (
            min(
                max(0.0, soft_buy_krw),
                self.config.runtime_total_daily_new_buy_cap_krw,
            )
            if allocation_active
            else 0.0
        )
        self.config.runtime_shortterm_share_ratio = (
            max(0.0, min(1.0, shortterm_share_ratio))
            if allocation_active
            else 0.0
        )
        self.config.runtime_daily_new_buy_cap_krw = (
            round(
                self.config.runtime_total_daily_new_buy_cap_krw
                * self.config.runtime_shortterm_share_ratio,
                4,
            )
            if allocation_active
            else 0.0
        )
        self.config.runtime_daily_new_buy_target_krw = (
            round(
                self.config.runtime_total_daily_new_buy_target_krw
                * self.config.runtime_shortterm_share_ratio,
                4,
            )
            if allocation_active
            else 0.0
        )
        self.config.runtime_rolling_5_session_buy_cap_krw = (
            max(0.0, rolling_5_cap_krw)
            if allocation_active
            else 0.0
        )
        self.config.runtime_rolling_20_session_buy_cap_krw = (
            max(0.0, rolling_20_cap_krw)
            if allocation_active
            else 0.0
        )
        self.config.runtime_target_investment_ratio = (
            round(
                max(0.0, min(1.0, target_ratio))
                * self.config.runtime_shortterm_share_ratio,
                6,
            )
            if allocation_active
            else 0.0
        )
        return {
            "applied": True,
            "orders_authorized": False,
            "minimum_risk_reward": round(
                self.config.minimum_risk_reward,
                6,
            ),
            "maximum_positions": int(self.config.max_open_positions),
            "target_position_count": self.config.runtime_target_position_count,
            "maximum_new_buys_per_day": int(
                self.config.max_daily_new_positions
            ),
            "maximum_new_buys_per_cycle": int(
                self.config.max_new_buys_per_cycle
            ),
            "runtime_allocation_active": allocation_active,
            "orders_ready": orders_ready is not False,
            "daily_new_buy_target_krw": round(
                self.config.runtime_daily_new_buy_target_krw,
                4,
            ),
            "daily_new_buy_cap_krw": round(
                self.config.runtime_daily_new_buy_cap_krw,
                4,
            ),
            "target_investment_ratio": round(
                self.config.runtime_target_investment_ratio,
                6,
            ),
            "shortterm_share_ratio": round(
                self.config.runtime_shortterm_share_ratio,
                6,
            ),
            "rolling_5_session_buy_cap_krw": round(
                self.config.runtime_rolling_5_session_buy_cap_krw,
                4,
            ),
            "rolling_20_session_buy_cap_krw": round(
                self.config.runtime_rolling_20_session_buy_cap_krw,
                4,
            ),
        }

    def build_capital_profile(
        self,
        *,
        account_equity: float | None = None,
        available_cash: float | None = None,
        current_price: float | None = None,
    ) -> CapitalProfile:
        capital_base = max(
            float(account_equity or 0.0),
            float(available_cash or 0.0),
            float(current_price or 0.0),
        )
        if capital_base <= 12_000_000:
            return CapitalProfile(
                name="small_seed_10m",
                capital_base=capital_base,
                daily_loss_limit=min(float(self.config.daily_loss_limit), max(80_000.0, capital_base * 0.012)),
                max_group_positions=min(int(self.config.max_group_positions), 2),
                max_open_positions=min(
                    int(self.config.max_open_positions),
                    _HARD_MAX_OPEN_POSITIONS,
                ),
                max_daily_new_positions=min(
                    int(self.config.max_daily_new_positions),
                    _HARD_MAX_DAILY_NEW_POSITIONS,
                ),
                per_trade_risk_pct=min(float(self.config.per_trade_risk_pct), 0.004),
                cash_reserve_pct=0.04,
                position_pct_multiplier=1.0,
                position_pct_cap=0.12,
            )
        if capital_base <= 20_000_000:
            return CapitalProfile(
                name="seed_15m",
                capital_base=capital_base,
                daily_loss_limit=max(float(self.config.daily_loss_limit), capital_base * 0.012),
                max_group_positions=max(int(self.config.max_group_positions), 2),
                max_open_positions=min(
                    int(self.config.max_open_positions),
                    _HARD_MAX_OPEN_POSITIONS,
                ),
                max_daily_new_positions=min(
                    int(self.config.max_daily_new_positions),
                    _HARD_MAX_DAILY_NEW_POSITIONS,
                ),
                per_trade_risk_pct=min(float(self.config.per_trade_risk_pct), 0.0045),
                cash_reserve_pct=0.04,
                position_pct_multiplier=1.0,
                position_pct_cap=0.14,
            )
        if capital_base <= 40_000_000:
            return CapitalProfile(
                name="seed_30m",
                capital_base=capital_base,
                daily_loss_limit=max(float(self.config.daily_loss_limit), capital_base * 0.015),
                max_group_positions=max(int(self.config.max_group_positions), 3),
                max_open_positions=min(
                    int(self.config.max_open_positions),
                    _HARD_MAX_OPEN_POSITIONS,
                ),
                max_daily_new_positions=min(
                    int(self.config.max_daily_new_positions),
                    _HARD_MAX_DAILY_NEW_POSITIONS,
                ),
                per_trade_risk_pct=min(float(self.config.per_trade_risk_pct), 0.005),
                cash_reserve_pct=0.03,
                position_pct_multiplier=1.05,
                position_pct_cap=0.16,
            )
        if capital_base <= 70_000_000:
            return CapitalProfile(
                name="seed_50m",
                capital_base=capital_base,
                daily_loss_limit=max(float(self.config.daily_loss_limit), capital_base * 0.012),
                max_group_positions=max(int(self.config.max_group_positions), 3),
                max_open_positions=min(
                    int(self.config.max_open_positions),
                    self._position_limit("seed_50m"),
                ),
                max_daily_new_positions=min(
                    int(self.config.max_daily_new_positions),
                    _HARD_MAX_DAILY_NEW_POSITIONS,
                ),
                per_trade_risk_pct=min(float(self.config.per_trade_risk_pct), 0.0045),
                cash_reserve_pct=0.03,
                position_pct_multiplier=1.0,
                position_pct_cap=0.14,
            )
        return CapitalProfile(
            name="default",
            capital_base=capital_base,
            daily_loss_limit=float(self.config.daily_loss_limit),
            max_group_positions=int(self.config.max_group_positions),
            max_open_positions=int(self.config.max_open_positions),
            max_daily_new_positions=int(self.config.max_daily_new_positions),
            per_trade_risk_pct=float(self.config.per_trade_risk_pct),
            cash_reserve_pct=0.03,
            position_pct_multiplier=1.0,
            position_pct_cap=0.12,
        )

    def _position_limit(self, capital_profile_name: str) -> int:
        return min(
            self._hard_max_open_positions,
            self.config.max_open_positions
            if capital_profile_name == "seed_50m" and self.config.runtime_target_position_count > 0
            else _HARD_MAX_OPEN_POSITIONS,
        )

    def assess_market_regime(
        self,
        *,
        actionable_candidates_count: int,
        top_candidate_score: float | None,
        consecutive_stop_losses: int = 0,
        daily_realized_pnl: float = 0.0,
        daily_loss_limit: float | None = None,
        capital_deployment_profile: str = "current_safe",
        capital_profile_name: str | None = None,
        market_risk_off_score: float | None = None,
        group_breadth_weakness_score: float | None = None,
        context_weakening_score: float | None = None,
    ) -> MarketRegimeProfile:
        score = float(top_candidate_score or 0.0)
        actionables = max(0, int(actionable_candidates_count or 0))
        effective_daily_loss_limit = abs(float(daily_loss_limit if daily_loss_limit is not None else self.config.daily_loss_limit))
        fast_seed_profile = (
            str(capital_deployment_profile or "current_safe").strip() == "seed_15m_fast"
            and str(capital_profile_name or "").strip() in _FAST_SEED_CAPITAL_PROFILES
        )
        effective_position_limit = (
            self._position_limit(capital_profile_name)
            if fast_seed_profile
            else min(
                int(self.config.max_open_positions),
                self._position_limit(capital_profile_name),
            )
        )
        effective_cycle_ceiling = (
            self._hard_max_new_buys_per_cycle
            if fast_seed_profile
            else min(
                int(self.config.max_new_buys_per_cycle),
                self._hard_max_new_buys_per_cycle,
            )
        )
        market_risk = max(0.0, min(100.0, float(market_risk_off_score or 0.0)))
        breadth_weakness = max(0.0, min(100.0, float(group_breadth_weakness_score or 0.0)))
        context_weakness = max(0.0, min(100.0, float(context_weakening_score or 0.0)))

        def profile(
            *,
            name: str,
            target_investment_ratio: float,
            target_position_count: int,
            max_new_buys_per_cycle: int,
            allow_new_buys: bool,
            reason: str,
        ) -> MarketRegimeProfile:
            risk_off = name == "risk_off" or not allow_new_buys
            runtime_allocation_active = bool(
                self.config.runtime_allocation_active
                and not risk_off
            )
            effective_target_ratio = (
                self.config.runtime_target_investment_ratio
                if runtime_allocation_active
                else (0.0 if risk_off else target_investment_ratio)
            )
            effective_target_count = (
                0
                if risk_off
                else min(
                    max(0, int(self.config.runtime_target_position_count))
                    if runtime_allocation_active and capital_profile_name == "seed_50m" and self.config.runtime_target_position_count > 0
                    else max(0, int(target_position_count)),
                    effective_position_limit,
                    self._hard_max_open_positions,
                )
            )
            effective_cycle_limit = (
                0
                if risk_off
                else min(
                    max(0, int(max_new_buys_per_cycle)),
                    effective_cycle_ceiling,
                )
            )
            effective_daily_target = (
                self.config.runtime_daily_new_buy_target_krw
                if runtime_allocation_active
                else float(
                    getattr(
                        self.config,
                        f"{name}_daily_new_buy_target_krw",
                    )
                )
            )
            effective_daily_cap = (
                self.config.runtime_daily_new_buy_cap_krw
                if runtime_allocation_active
                else float(
                    getattr(
                        self.config,
                        f"{name}_daily_new_buy_cap_krw",
                    )
                )
            )
            configured_minimum_order_notional = float(
                getattr(self.config, f"{name}_minimum_order_notional_krw")
            )
            if runtime_allocation_active:
                per_order_budget = (
                    effective_daily_target / max(1, effective_cycle_limit)
                    if effective_daily_target > 0.0
                    else effective_daily_cap / max(1, effective_cycle_limit)
                )
                effective_minimum_order_notional = min(
                    configured_minimum_order_notional,
                    effective_daily_cap,
                    max(0.0, per_order_budget),
                )
            else:
                effective_minimum_order_notional = (
                    configured_minimum_order_notional
                )
            return MarketRegimeProfile(
                name=name,
                target_investment_ratio=effective_target_ratio,
                target_position_count=effective_target_count,
                max_new_buys_per_cycle=effective_cycle_limit,
                allow_new_buys=allow_new_buys and not risk_off,
                reason=reason,
                daily_new_buy_target_krw=effective_daily_target,
                daily_new_buy_cap_krw=effective_daily_cap,
                effective_minimum_order_notional_krw=(
                    effective_minimum_order_notional
                ),
            )

        if consecutive_stop_losses >= 2:
            return profile(
                name="risk_off",
                target_investment_ratio=0.0,
                target_position_count=0,
                max_new_buys_per_cycle=0,
                allow_new_buys=False,
                reason="Consecutive stop-loss limit tightened the engine into risk-off mode.",
            )
        if daily_realized_pnl <= -(effective_daily_loss_limit * 0.4):
            return profile(
                name="risk_off",
                target_investment_ratio=0.0,
                target_position_count=0,
                max_new_buys_per_cycle=0,
                allow_new_buys=False,
                reason="Daily loss drawdown exceeded the defensive threshold.",
            )
        weak_market_context = (
            market_risk >= 60.0
            or breadth_weakness >= 65.0
            or context_weakness >= 70.0
        )
        if weak_market_context:
            if fast_seed_profile:
                return profile(
                    name="defensive",
                    target_investment_ratio=0.30,
                    target_position_count=6,
                    max_new_buys_per_cycle=1,
                    allow_new_buys=True,
                    reason="Weak market, group breadth, or context evidence keeps the engine in defensive mode.",
                )
            return profile(
                name="defensive",
                target_investment_ratio=0.18,
                target_position_count=3,
                max_new_buys_per_cycle=1,
                allow_new_buys=True,
                reason="Weak market, group breadth, or context evidence keeps the engine in defensive mode.",
            )
        good_context = market_risk <= 35.0 and breadth_weakness <= 45.0 and context_weakness <= 50.0
        if (
            actionables >= 5
            and score >= 67.0
            and daily_realized_pnl >= -(effective_daily_loss_limit * 0.2)
            and good_context
        ):
            if fast_seed_profile:
                return profile(
                    name="good",
                    target_investment_ratio=1.00,
                    target_position_count=12,
                    max_new_buys_per_cycle=3,
                    allow_new_buys=True,
                    reason="Seed fast profile allows stronger combined exposure when candidate breadth and quality are good.",
                )
            return profile(
                name="good",
                target_investment_ratio=0.78,
                target_position_count=9,
                max_new_buys_per_cycle=4,
                allow_new_buys=True,
                reason="Candidate breadth and quality are strong enough to expand deployed capital and press the best intraday setups.",
            )
        neutral_context = market_risk <= 55.0 and breadth_weakness <= 60.0 and context_weakness <= 65.0
        if (
            actionables >= 2
            and score >= 63.0
            and daily_realized_pnl > -(effective_daily_loss_limit * 0.45)
            and neutral_context
        ):
            if fast_seed_profile:
                return profile(
                    name="neutral",
                    target_investment_ratio=0.50,
                    target_position_count=9,
                    max_new_buys_per_cycle=2,
                    allow_new_buys=True,
                    reason="Seed fast profile deploys toward nine positions when breadth is acceptable.",
                )
            return profile(
                name="neutral",
                target_investment_ratio=0.36,
                target_position_count=5,
                max_new_buys_per_cycle=1,
                allow_new_buys=True,
                reason="Candidate breadth is acceptable, but deployed capital stays moderate until the session proves stronger.",
            )
        if fast_seed_profile:
            return profile(
                name="defensive",
                target_investment_ratio=0.30,
                target_position_count=6,
                max_new_buys_per_cycle=1,
                allow_new_buys=True,
                reason="Seed fast profile targets about 30 percent combined exposure in defensive mode.",
            )
        return profile(
            name="defensive",
            target_investment_ratio=0.18,
            target_position_count=3,
            max_new_buys_per_cycle=1,
            allow_new_buys=True,
            reason="Candidate breadth or score quality is weaker, so only a small controlled rotation should stay active.",
        )

    def buy_window_status(self, *, now: datetime | None = None) -> tuple[bool, str | None]:
        current = now or datetime.now(_KST)
        return within_buy_window(
            now=current,
            start_hour=self.config.buy_start_hour,
            start_minute=self.config.buy_start_minute,
            end_hour=self.config.buy_end_hour,
            end_minute=self.config.buy_end_minute,
        )

    def assess_loss_reassessment(
        self,
        *,
        consecutive_stop_losses: int = 0,
        daily_stop_loss_count: int = 0,
        recent_stop_loss_count: int = 0,
        stop_loss_symbol_count: int = 0,
        stop_loss_group_count: int = 0,
        daily_realized_pnl: float = 0.0,
        daily_unrealized_pnl: float = 0.0,
        daily_loss_limit: float | None = None,
        market_risk_off_score: float | None = None,
        group_breadth_weakness_score: float | None = None,
        context_weakening_score: float | None = None,
        top_candidate_score: float | None = None,
        actionable_candidates_count: int = 0,
        trade_setup: str | None = None,
    ) -> LossReassessmentProfile:
        effective_daily_loss_limit = abs(float(daily_loss_limit if daily_loss_limit is not None else self.config.daily_loss_limit))
        realized_drawdown = min(0.0, float(daily_realized_pnl or 0.0))
        unrealized_drawdown = min(0.0, float(daily_unrealized_pnl or 0.0))
        total_drawdown = realized_drawdown + unrealized_drawdown
        market_risk = float(market_risk_off_score or 0.0)
        breadth_risk = float(group_breadth_weakness_score or 0.0)
        context_risk = float(context_weakening_score or 0.0)
        setup = str(trade_setup or "").strip().lower()
        score = float(top_candidate_score or 0.0)
        actionables = max(0, int(actionable_candidates_count or 0))
        stop_count = max(int(consecutive_stop_losses or 0), int(daily_stop_loss_count or 0), int(recent_stop_loss_count or 0))
        loss_pressure = (
            stop_count >= 2
            or total_drawdown <= -(effective_daily_loss_limit * 0.35)
            or realized_drawdown <= -(effective_daily_loss_limit * 0.40)
        )
        if not loss_pressure:
            return LossReassessmentProfile(
                state="normal",
                classification="normal",
                allow_new_buys=True,
                position_scale=1.0,
                reason="No loss reassessment trigger is active.",
                reasons=("loss_pressure=false",),
                next_unlock_conditions=(),
            )

        reasons: list[str] = []
        if stop_count >= 2:
            reasons.append("same-day stop-loss pressure")
        if total_drawdown <= -(effective_daily_loss_limit * 0.35):
            reasons.append("account drawdown pressure")
        if market_risk >= 70.0:
            reasons.append("broad market risk-off")
        if breadth_risk >= 70.0:
            reasons.append("group breadth weakness")
        if context_risk >= 70.0:
            reasons.append("context weakening")
        if int(stop_loss_group_count or 0) >= 2:
            reasons.append("stop losses are not isolated to one group")

        if (
            market_risk >= 70.0
            and breadth_risk >= 70.0
            and (stop_count >= 2 or total_drawdown <= -(effective_daily_loss_limit * 0.35))
        ) or (int(stop_loss_group_count or 0) >= 2 and stop_count >= 2 and context_risk >= 60.0):
            return LossReassessmentProfile(
                state="blocked",
                classification="market_or_sector_breakdown",
                allow_new_buys=False,
                position_scale=0.0,
                reason="Loss reassessment classified the session as market or sector breakdown.",
                reasons=tuple(reasons),
                next_unlock_conditions=(
                    "market risk-off score below 55",
                    "group breadth weakness below 55",
                    "fresh candidate rerank after loss pressure",
                ),
            )

        if setup == "rebound":
            return LossReassessmentProfile(
                state="watch",
                classification="reversal_candidate_needs_confirmation",
                allow_new_buys=False,
                position_scale=0.0,
                reason="Rebound setups stay watch-only after loss pressure until recovery evidence is explicit.",
                reasons=tuple(reasons + ["rebound setup after loss pressure"]),
                next_unlock_conditions=(
                    "market or sector VWAP recovery evidence",
                    "candidate holds above recovery level",
                    "fresh breadth improvement",
                ),
            )

        isolated = int(stop_loss_symbol_count or 0) <= 2 and int(stop_loss_group_count or 0) <= 1
        if (
            isolated
            and market_risk < 55.0
            and breadth_risk < 60.0
            and context_risk < 60.0
            and setup in {"pullback", "breakout"}
            and score >= 63.0
            and actionables >= 1
        ):
            return LossReassessmentProfile(
                state="actionable",
                classification="idiosyncratic_failure_rerank",
                allow_new_buys=True,
                position_scale=0.5,
                reason="Loss reassessment allows reduced-size rotation because damage looks isolated and the candidate remains high quality.",
                reasons=tuple(reasons + ["isolated stop-loss profile", f"{setup} setup"]),
                next_unlock_conditions=(),
            )

        return LossReassessmentProfile(
            state="cooldown",
            classification="unknown_wait",
            allow_new_buys=False,
            position_scale=0.0,
            reason="Loss reassessment needs cleaner market, sector, or chart evidence before new buys resume.",
            reasons=tuple(reasons or ["loss pressure is active"]),
            next_unlock_conditions=(
                "fresh market and sector recovery evidence",
                "candidate rerank after cooldown",
                "non-rebound setup with valid risk/reward",
            ),
        )

    def compute_risk_budget(self, *, account_equity: float, per_trade_risk_pct: float | None = None) -> float:
        risk_pct = float(self.config.per_trade_risk_pct if per_trade_risk_pct is None else per_trade_risk_pct)
        return max(0.0, float(account_equity) * risk_pct)

    def validate_open(
        self,
        *,
        daily_realized_pnl: float,
        current_group_count: int,
        current_open_positions: int = 0,
        today_buy_count_total: int = 0,
        today_trade_count_total: int = 0,
        today_symbol_buy_count: int = 0,
        max_buys_per_symbol_per_day: int = 1,
        consecutive_stop_losses: int = 0,
        loss_reassessment: LossReassessmentProfile | None = None,
        market_regime: MarketRegimeProfile | None = None,
        profile: CapitalProfile | None = None,
    ) -> tuple[bool, str | None]:
        effective_profile = profile or self.build_capital_profile()
        effective_regime = market_regime or self.assess_market_regime(
            actionable_candidates_count=0,
            top_candidate_score=None,
            consecutive_stop_losses=consecutive_stop_losses,
            daily_realized_pnl=daily_realized_pnl,
        )
        if loss_reassessment is not None and not loss_reassessment.allow_new_buys:
            return False, loss_reassessment.reason
        if not effective_regime.allow_new_buys:
            return False, effective_regime.reason
        if today_trade_count_total >= int(self.config.max_daily_trade_actions):
            return False, "Daily total trade limit has been reached."
        ok, reason = can_open_new_position(
            daily_realized_pnl=daily_realized_pnl,
            daily_loss_limit=effective_profile.daily_loss_limit,
        )
        if not ok:
            return False, reason
        blocked, reason = daily_buy_limit_blocked(
            today_buy_count_total=today_buy_count_total,
            max_daily_new_positions=effective_profile.max_daily_new_positions,
        )
        if blocked:
            return False, reason
        blocked, reason = symbol_buy_limit_blocked(
            today_symbol_buy_count=today_symbol_buy_count,
            max_buys_per_symbol_per_day=max_buys_per_symbol_per_day,
        )
        if blocked:
            return False, reason
        blocked, reason = total_positions_blocked(
            current_open_positions=current_open_positions,
            max_open_positions=effective_profile.max_open_positions,
        )
        if blocked:
            return False, reason
        blocked, reason = stop_loss_streak_blocked(
            consecutive_stop_losses=consecutive_stop_losses,
            max_consecutive_stop_losses=self.config.max_consecutive_stop_losses,
        )
        if blocked:
            return False, reason
        blocked, reason = group_exposure_blocked(
            current_group_count=current_group_count,
            max_group_positions=effective_profile.max_group_positions,
        )
        if blocked:
            return False, reason
        return True, None

    def build_buy_preflight(
        self,
        *,
        daily_realized_pnl: float,
        current_group_count: int,
        current_open_positions: int = 0,
        today_buy_count_total: int = 0,
        today_trade_count_total: int = 0,
        today_symbol_buy_count: int = 0,
        max_buys_per_symbol_per_day: int = 1,
        consecutive_stop_losses: int = 0,
        daily_stop_loss_count: int = 0,
        recent_stop_loss_count: int = 0,
        stop_loss_symbol_count: int = 0,
        stop_loss_group_count: int = 0,
        daily_unrealized_pnl: float = 0.0,
        actionable_candidates_count: int = 0,
        top_candidate_score: float | None = None,
        current_price: float,
        available_cash: float,
        account_equity: float | None = None,
        stop_loss: float | None,
        target_1: float | None,
        risk_reward_1: float | None,
        suggested_position_pct: float | None,
        snapshot_age_minutes: float | None,
        has_position: bool,
        has_pending_buy: bool,
        trade_setup: str | None = None,
        market_risk_off_score: float | None = None,
        group_breadth_weakness_score: float | None = None,
        context_weakening_score: float | None = None,
        now: datetime | None = None,
        capital_deployment_profile: str = "current_safe",
    ) -> dict[str, Any]:
        profile = self.build_capital_profile(
            account_equity=account_equity,
            available_cash=available_cash,
            current_price=current_price,
        )
        if (
            str(capital_deployment_profile or "current_safe").strip()
            == "seed_15m_fast"
            and profile.name in _FAST_SEED_CAPITAL_PROFILES
        ):
            profile = replace(
                profile,
                max_open_positions=max(
                    int(profile.max_open_positions),
                    int(self._position_limit(profile.name)),
                ),
            )
        market_regime = self.assess_market_regime(
            actionable_candidates_count=actionable_candidates_count,
            top_candidate_score=top_candidate_score,
            consecutive_stop_losses=consecutive_stop_losses,
            daily_realized_pnl=daily_realized_pnl,
            daily_loss_limit=profile.daily_loss_limit,
            capital_deployment_profile=capital_deployment_profile,
            capital_profile_name=profile.name,
            market_risk_off_score=market_risk_off_score,
            group_breadth_weakness_score=group_breadth_weakness_score,
            context_weakening_score=context_weakening_score,
        )
        loss_reassessment = self.assess_loss_reassessment(
            consecutive_stop_losses=consecutive_stop_losses,
            daily_stop_loss_count=daily_stop_loss_count,
            recent_stop_loss_count=recent_stop_loss_count,
            stop_loss_symbol_count=stop_loss_symbol_count,
            stop_loss_group_count=stop_loss_group_count,
            daily_realized_pnl=daily_realized_pnl,
            daily_unrealized_pnl=daily_unrealized_pnl,
            daily_loss_limit=profile.daily_loss_limit,
            market_risk_off_score=market_risk_off_score,
            group_breadth_weakness_score=group_breadth_weakness_score,
            context_weakening_score=context_weakening_score,
            top_candidate_score=top_candidate_score,
            actionable_candidates_count=actionable_candidates_count,
            trade_setup=trade_setup,
        )
        blockers: list[str] = []
        ok, reason = self.validate_open(
            daily_realized_pnl=daily_realized_pnl,
            current_group_count=current_group_count,
            current_open_positions=current_open_positions,
            today_buy_count_total=today_buy_count_total,
            today_trade_count_total=today_trade_count_total,
            today_symbol_buy_count=today_symbol_buy_count,
            max_buys_per_symbol_per_day=max_buys_per_symbol_per_day,
            consecutive_stop_losses=consecutive_stop_losses,
            loss_reassessment=loss_reassessment,
            market_regime=market_regime,
            profile=profile,
        )
        if not ok and reason:
            blockers.append(reason)

        unrealized_drawdown = min(0.0, float(daily_unrealized_pnl or 0.0))
        unrealized_limit = abs(float(profile.daily_loss_limit)) * float(self.config.max_unrealized_drawdown_loss_ratio)
        if unrealized_drawdown <= -unrealized_limit:
            blockers.append("Open-position drawdown is too high for new buys.")

        window_open, window_reason = self.buy_window_status(now=now)
        if not window_open and window_reason:
            blockers.append(window_reason)

        fresh, fresh_reason = snapshot_is_fresh(
            snapshot_age_minutes=snapshot_age_minutes,
            max_age_minutes=self.config.snapshot_refresh_minutes,
        )
        if not fresh and fresh_reason:
            blockers.append(fresh_reason)

        if has_position:
            blockers.append("Position already exists for this symbol.")
        if has_pending_buy:
            blockers.append("A buy order is already pending for this symbol.")
        if float(current_price or 0.0) <= 0:
            blockers.append("Current price is unavailable.")
        if float(available_cash or 0.0) < float(current_price or 0.0):
            blockers.append("Available cash is too low for one share.")
        if float(suggested_position_pct or 0.0) <= 0:
            blockers.append("Suggested position size is not available.")
        if (
            risk_reward_1 is None
            or float(risk_reward_1) < float(self.config.minimum_risk_reward)
        ):
            blockers.append("Risk/reward is below the minimum threshold.")

        stop_width_pct = compute_stop_width_pct(current_price=float(current_price or 0.0), stop_loss=stop_loss)
        stop_ok, stop_reason = stop_width_is_valid(
            stop_width_pct=stop_width_pct,
            min_stop_width_pct=self.config.min_stop_width_pct,
            max_stop_width_pct=self.config.max_stop_width_pct,
        )
        if not stop_ok and stop_reason:
            blockers.append(stop_reason)

        target_ok, target_reason = targets_are_valid(
            current_price=float(current_price or 0.0),
            stop_loss=stop_loss,
            target_1=target_1,
        )
        if not target_ok and target_reason:
            blockers.append(target_reason)

        loss_blocks_new_buys = not loss_reassessment.allow_new_buys
        effective_regime_allows_buys = bool(
            market_regime.allow_new_buys and not loss_blocks_new_buys
        )
        effective_daily_target_krw = (
            market_regime.daily_new_buy_target_krw
            if effective_regime_allows_buys
            else 0.0
        )
        effective_daily_cap_krw = (
            market_regime.daily_new_buy_cap_krw
            if effective_regime_allows_buys
            else 0.0
        )
        effective_cycle_limit = (
            market_regime.max_new_buys_per_cycle
            if effective_regime_allows_buys
            else 0
        )

        return {
            "ok": len(blockers) == 0,
            "blockers": blockers,
            "buy_window_open": window_open,
            "buy_window_reason": window_reason,
            "snapshot_fresh": fresh,
            "snapshot_reason": fresh_reason,
            "stop_width_pct": stop_width_pct,
            "portfolio_unrealized_pnl": round(float(daily_unrealized_pnl or 0.0), 4),
            "unrealized_drawdown_limit": round(unrealized_limit, 4),
            "risk_budget": round(
                self.compute_risk_budget(
                    account_equity=max(
                        float(account_equity or 0.0),
                        float(available_cash or 0.0),
                        float(current_price or 0.0),
                    ),
                    per_trade_risk_pct=profile.per_trade_risk_pct,
                ),
                4,
            ),
            "capital_profile": {
                "name": profile.name,
                "capital_base": round(profile.capital_base, 4),
                "daily_loss_limit": round(profile.daily_loss_limit, 4),
                "max_group_positions": int(profile.max_group_positions),
                "max_open_positions": int(profile.max_open_positions),
                "max_daily_new_positions": int(profile.max_daily_new_positions),
                "per_trade_risk_pct": round(profile.per_trade_risk_pct, 6),
                "cash_reserve_pct": round(profile.cash_reserve_pct, 4),
                "position_pct_multiplier": round(profile.position_pct_multiplier, 4),
                "position_pct_cap": round(profile.position_pct_cap, 4),
            },
            "market_regime": {
                "name": market_regime.name,
                "target_investment_ratio": round(market_regime.target_investment_ratio, 4),
                "target_position_count": int(market_regime.target_position_count),
                "max_new_buys_per_cycle": int(effective_cycle_limit),
                "allow_new_buys": effective_regime_allows_buys,
                "reason": market_regime.reason,
                "daily_new_buy_target_krw": round(effective_daily_target_krw, 4),
                "daily_new_buy_cap_krw": round(effective_daily_cap_krw, 4),
                "effective_minimum_order_notional_krw": round(
                    market_regime.effective_minimum_order_notional_krw,
                    4,
                ),
            },
            "loss_reassessment": {
                "state": loss_reassessment.state,
                "classification": loss_reassessment.classification,
                "allow_new_buys": bool(loss_reassessment.allow_new_buys),
                "position_scale": round(float(loss_reassessment.position_scale), 4),
                "reason": loss_reassessment.reason,
                "reasons": list(loss_reassessment.reasons),
                "next_unlock_conditions": list(loss_reassessment.next_unlock_conditions),
            },
            "capital_deployment_profile": str(capital_deployment_profile or "current_safe").strip() or "current_safe",
        }
