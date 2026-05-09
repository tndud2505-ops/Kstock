from __future__ import annotations

from datetime import datetime, time


def can_open_new_position(*, daily_realized_pnl: float, daily_loss_limit: float) -> tuple[bool, str | None]:
    if daily_realized_pnl <= -abs(daily_loss_limit):
        return False, "Daily realized loss limit reached."
    return True, None


def group_exposure_blocked(*, current_group_count: int, max_group_positions: int) -> tuple[bool, str | None]:
    if current_group_count >= max_group_positions:
        return True, "Group exposure limit reached."
    return False, None


def total_positions_blocked(*, current_open_positions: int, max_open_positions: int) -> tuple[bool, str | None]:
    if current_open_positions >= max_open_positions:
        return True, "Maximum concurrent positions reached."
    return False, None


def daily_buy_limit_blocked(*, today_buy_count_total: int, max_daily_new_positions: int) -> tuple[bool, str | None]:
    if today_buy_count_total >= max_daily_new_positions:
        return True, "Daily new-buy limit reached."
    return False, None


def symbol_buy_limit_blocked(*, today_symbol_buy_count: int, max_buys_per_symbol_per_day: int) -> tuple[bool, str | None]:
    if today_symbol_buy_count >= max_buys_per_symbol_per_day:
        return True, "Per-symbol daily buy limit reached."
    return False, None


def stop_loss_streak_blocked(*, consecutive_stop_losses: int, max_consecutive_stop_losses: int) -> tuple[bool, str | None]:
    if consecutive_stop_losses >= max_consecutive_stop_losses:
        return True, "Consecutive stop-loss limit reached."
    return False, None


def within_buy_window(
    *,
    now: datetime,
    start_hour: int,
    start_minute: int,
    end_hour: int,
    end_minute: int,
) -> tuple[bool, str | None]:
    current = now.timetz().replace(tzinfo=None)
    start = time(hour=start_hour, minute=start_minute)
    end = time(hour=end_hour, minute=end_minute)
    if current < start:
        return False, f"New buys start at {start.strftime('%H:%M')} KST."
    if current > end:
        return False, f"New buys stop after {end.strftime('%H:%M')} KST."
    return True, None


def snapshot_is_fresh(*, snapshot_age_minutes: float | None, max_age_minutes: int) -> tuple[bool, str | None]:
    if snapshot_age_minutes is None:
        return False, "Candidate snapshot age is unknown."
    if snapshot_age_minutes > float(max_age_minutes):
        return False, f"Candidate snapshot is older than {max_age_minutes} minutes."
    return True, None


def stop_width_is_valid(
    *,
    stop_width_pct: float | None,
    min_stop_width_pct: float,
    max_stop_width_pct: float,
) -> tuple[bool, str | None]:
    if stop_width_pct is None:
        return False, "Stop loss is required."
    if stop_width_pct < float(min_stop_width_pct):
        return False, "Stop width is too tight."
    if stop_width_pct > float(max_stop_width_pct):
        return False, "Stop width is too wide."
    return True, None


def targets_are_valid(
    *,
    current_price: float,
    stop_loss: float | None,
    target_1: float | None,
) -> tuple[bool, str | None]:
    if stop_loss is None or float(stop_loss) >= float(current_price):
        return False, "Stop loss must be below the current price."
    if target_1 is None or float(target_1) <= float(current_price):
        return False, "Target 1 must be above the current price."
    return True, None
