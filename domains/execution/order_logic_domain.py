from __future__ import annotations

from typing import Any


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def compute_stop_width_pct(*, current_price: float, stop_loss: float | None) -> float | None:
    if current_price <= 0 or stop_loss is None:
        return None
    try:
        stop_width = (float(current_price) - float(stop_loss)) / float(current_price) * 100.0
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if stop_width <= 0:
        return None
    return stop_width


def build_order_plan(
    *,
    available_cash: float,
    account_equity: float | None,
    suggested_position_pct: float,
    current_price: float,
    stop_loss: float | None,
    atr_pct: float | None,
    risk_reward_1: float | None,
    same_group_penalty: bool,
    max_account_risk_pct: float,
    cash_reserve_pct: float = 0.02,
    min_stop_width_pct: float = 0.5,
    strategy_multiplier: float = 1.0,
    volume_heat_penalty: float = 1.0,
    drawdown_penalty: float = 1.0,
    position_pct_multiplier: float = 1.0,
    allocation_cap: float = 0.30,
) -> dict[str, Any]:
    if current_price <= 0:
        return {
            "qty": 0,
            "allocation_budget": 0.0,
            "risk_budget": 0.0,
            "stop_width_pct": None,
            "risk_per_share": None,
            "budget_qty": 0,
            "risk_qty": 0,
            "capped_by": "price",
        }

    allocation_ratio = _clamp(
        float(suggested_position_pct or 0.0) / 100.0,
        0.01,
        max(0.01, float(allocation_cap or 0.30)),
    )
    allocation_ratio *= _clamp(float(position_pct_multiplier or 1.0), 0.30, 1.20)
    if atr_pct is not None and float(atr_pct) >= 3.0:
        allocation_ratio *= 0.80
    if risk_reward_1 is not None and float(risk_reward_1) < 2.0:
        allocation_ratio *= 0.85
    if same_group_penalty:
        allocation_ratio *= 0.65
    allocation_ratio *= _clamp(float(strategy_multiplier or 1.0), 0.2, 1.2)
    allocation_ratio *= _clamp(float(volume_heat_penalty or 1.0), 0.3, 1.0)
    allocation_ratio *= _clamp(float(drawdown_penalty or 1.0), 0.2, 1.0)
    allocation_ratio = _clamp(allocation_ratio, 0.005, max(0.01, float(allocation_cap or 0.30)))

    reserve_cash = max(0.0, float(available_cash) * _clamp(float(cash_reserve_pct), 0.0, 0.25))
    spendable_cash = max(0.0, float(available_cash) - reserve_cash)
    allocation_budget = spendable_cash * allocation_ratio
    budget_qty = int(allocation_budget // float(current_price))

    stop_width_pct = compute_stop_width_pct(current_price=float(current_price), stop_loss=stop_loss)
    normalized_stop_width = max(float(min_stop_width_pct), float(stop_width_pct or 0.0)) if stop_width_pct is not None else None
    risk_per_share = None if normalized_stop_width is None else float(current_price) * normalized_stop_width / 100.0

    equity_base = max(float(account_equity or 0.0), float(available_cash), float(current_price))
    risk_budget = equity_base * max(0.001, float(max_account_risk_pct or 0.0))
    if same_group_penalty:
        risk_budget *= 0.80

    if risk_per_share is None or risk_per_share <= 0:
        risk_qty = budget_qty
    else:
        risk_qty = int(risk_budget // risk_per_share)

    qty = max(0, min(budget_qty, risk_qty))
    capped_by = "cash"
    if qty == risk_qty and risk_qty < budget_qty:
        capped_by = "risk"
    elif qty == 0:
        capped_by = "none"

    return {
        "qty": qty,
        "allocation_budget": round(allocation_budget, 4),
        "risk_budget": round(risk_budget, 4),
        "stop_width_pct": round(normalized_stop_width, 4) if normalized_stop_width is not None else None,
        "risk_per_share": round(risk_per_share, 4) if risk_per_share is not None else None,
        "budget_qty": budget_qty,
        "risk_qty": risk_qty,
        "capped_by": capped_by,
        "allocation_ratio": round(allocation_ratio, 6),
        "reserve_cash": round(reserve_cash, 4),
    }


def compute_order_qty(
    *,
    available_cash: float,
    account_equity: float | None,
    suggested_position_pct: float,
    current_price: float,
    stop_loss: float | None,
    atr_pct: float | None,
    risk_reward_1: float | None,
    same_group_penalty: bool,
    max_account_risk_pct: float,
) -> int:
    plan = build_order_plan(
        available_cash=available_cash,
        account_equity=account_equity,
        suggested_position_pct=suggested_position_pct,
        current_price=current_price,
        stop_loss=stop_loss,
        atr_pct=atr_pct,
        risk_reward_1=risk_reward_1,
        same_group_penalty=same_group_penalty,
        max_account_risk_pct=max_account_risk_pct,
    )
    return int(plan["qty"])


def in_entry_range(*, current_price: float, entry_min: float | None, entry_max: float | None) -> bool:
    if entry_min is None or entry_max is None:
        return False
    return float(entry_min) <= float(current_price) <= float(entry_max)
