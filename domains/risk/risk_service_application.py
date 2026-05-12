from __future__ import annotations

from dataclasses import dataclass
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


@dataclass
class RiskConfig:
    daily_loss_limit: float = 300000.0
    max_group_positions: int = 2
    max_open_positions: int = 5
    max_daily_new_positions: int = 3
    max_consecutive_stop_losses: int = 3
    per_trade_risk_pct: float = 0.006
    min_stop_width_pct: float = 0.8
    max_stop_width_pct: float = 12.0
    snapshot_refresh_minutes: int = 180
    buy_start_hour: int = 9
    buy_start_minute: int = 15
    buy_end_hour: int = 15
    buy_end_minute: int = 0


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


class RiskService:
    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config or RiskConfig()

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
                max_group_positions=min(int(self.config.max_group_positions), 1),
                max_open_positions=min(int(self.config.max_open_positions), 3),
                max_daily_new_positions=min(int(self.config.max_daily_new_positions), 2),
                per_trade_risk_pct=min(float(self.config.per_trade_risk_pct), 0.004),
                cash_reserve_pct=0.10,
                position_pct_multiplier=0.78,
                position_pct_cap=0.12,
            )
        return CapitalProfile(
            name="default",
            capital_base=capital_base,
            daily_loss_limit=float(self.config.daily_loss_limit),
            max_group_positions=int(self.config.max_group_positions),
            max_open_positions=int(self.config.max_open_positions),
            max_daily_new_positions=int(self.config.max_daily_new_positions),
            per_trade_risk_pct=float(self.config.per_trade_risk_pct),
            cash_reserve_pct=0.02,
            position_pct_multiplier=1.0,
            position_pct_cap=0.30,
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
        today_symbol_buy_count: int = 0,
        max_buys_per_symbol_per_day: int = 1,
        consecutive_stop_losses: int = 0,
        profile: CapitalProfile | None = None,
    ) -> tuple[bool, str | None]:
        effective_profile = profile or self.build_capital_profile()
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
        today_symbol_buy_count: int = 0,
        max_buys_per_symbol_per_day: int = 1,
        consecutive_stop_losses: int = 0,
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
        now: datetime | None = None,
    ) -> dict[str, Any]:
        profile = self.build_capital_profile(
            account_equity=account_equity,
            available_cash=available_cash,
            current_price=current_price,
        )
        blockers: list[str] = []
        ok, reason = self.validate_open(
            daily_realized_pnl=daily_realized_pnl,
            current_group_count=current_group_count,
            current_open_positions=current_open_positions,
            today_buy_count_total=today_buy_count_total,
            today_symbol_buy_count=today_symbol_buy_count,
            max_buys_per_symbol_per_day=max_buys_per_symbol_per_day,
            consecutive_stop_losses=consecutive_stop_losses,
            profile=profile,
        )
        if not ok and reason:
            blockers.append(reason)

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
        if risk_reward_1 is None or float(risk_reward_1) < 1.5:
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

        return {
            "ok": len(blockers) == 0,
            "blockers": blockers,
            "buy_window_open": window_open,
            "buy_window_reason": window_reason,
            "snapshot_fresh": fresh,
            "snapshot_reason": fresh_reason,
            "stop_width_pct": stop_width_pct,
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
        }
