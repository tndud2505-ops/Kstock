from __future__ import annotations

import math
from typing import Any


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def existing_position_top_up_context(
    *, position: dict[str, Any] | None, current_price: float,
    minimum_order_notional: float | None,
) -> dict[str, Any]:
    """Shared live/replay eligibility for minimum-position repair, not pyramiding."""
    if not isinstance(position, dict) or not position:
        return {"has_position": False, "allowed": False}
    minimum_notional = max(0.0, float(minimum_order_notional or 0.0))
    qty = int(position.get("qty") or 0)
    current_notional = max(0.0, float(qty) * float(current_price or 0.0))
    base = {
        "has_position": True, "allowed": False,
        "minimum_position_notional": round(minimum_notional, 4),
        "existing_position_notional": round(current_notional, 4),
        "existing_position_qty": qty,
    }
    if bool(position.get("partial_fill_cleanup_required")) or bool(position.get("partial_fill_below_minimum_notional")):
        return {**base, "reason": "Under-minimum partial fill cleanup is required before adding."}
    if minimum_notional <= 0.0 or qty <= 0 or float(current_price or 0.0) <= 0.0:
        return {**base, "reason": "Position already exists for this symbol."}
    if current_notional >= minimum_notional:
        return {**base, "reason": "Position already exists for this symbol."}
    needed_qty = int(math.ceil((minimum_notional - current_notional) / float(current_price)))
    if needed_qty <= 0:
        return {**base, "reason": "Position already exists for this symbol."}
    return {
        **base, "allowed": True, "reason": "minimum_position_notional_top_up",
        "minimum_position_top_up_qty": needed_qty,
        "target_position_notional_after_buy": round((float(qty) + float(needed_qty)) * float(current_price), 4),
    }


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
    current_investment_ratio: float | None = None,
    target_investment_ratio: float | None = None,
    target_position_count: int | None = None,
    current_open_positions: int = 0,
    minimum_order_notional: float | None = None,
    max_order_qty: int | None = None,
    max_order_value: float | None = None,
) -> dict[str, Any]:
    minimum_notional = max(0.0, float(minimum_order_notional or 0.0))
    gateway_max_qty = int(max_order_qty) if max_order_qty is not None and int(max_order_qty) > 0 else None
    gateway_max_value = float(max_order_value) if max_order_value is not None and float(max_order_value) > 0.0 else None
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
            "notional": 0.0,
            "minimum_order_notional": round(minimum_notional, 4),
            "computed_notional_before_minimum": 0.0,
            "computed_notional_before_gateway_cap": 0.0,
            "minimum_notional_qty": 0,
            "minimum_notional_uplift_qty": 0,
            "gateway_max_order_qty": gateway_max_qty,
            "gateway_max_order_value": round(gateway_max_value, 4) if gateway_max_value is not None else None,
            "gateway_max_value_qty": None,
            "gateway_capped_qty": 0,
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
    target_floor_budget = 0.0
    target_remaining_value: float | None = None

    equity_base = max(float(account_equity or 0.0), float(available_cash), float(current_price))
    current_invested_value = max(
        0.0,
        min(
            equity_base,
            equity_base * _clamp(float(current_investment_ratio or 0.0), 0.0, 1.0),
        ),
    )
    if target_investment_ratio is not None and target_position_count is not None and equity_base > 0:
        desired_total_investment = equity_base * _clamp(float(target_investment_ratio), 0.0, 1.0)
        remaining_target_value = max(0.0, desired_total_investment - current_invested_value)
        target_remaining_value = remaining_target_value
        remaining_slots = max(1, int(target_position_count) - max(0, int(current_open_positions)))
        target_floor_budget = min(spendable_cash, remaining_target_value / float(remaining_slots))
        max_single_position_budget = spendable_cash * max(0.01, float(allocation_cap or 0.30))
        allocation_budget = min(
            remaining_target_value,
            spendable_cash,
            max_single_position_budget,
            max(allocation_budget, target_floor_budget),
        )
    budget_qty = int(allocation_budget // float(current_price))
    cash_qty = int(spendable_cash // float(current_price))
    cap_qty = int((spendable_cash * max(0.01, float(allocation_cap or 0.30))) // float(current_price))

    stop_width_pct = compute_stop_width_pct(current_price=float(current_price), stop_loss=stop_loss)
    normalized_stop_width = max(float(min_stop_width_pct), float(stop_width_pct or 0.0)) if stop_width_pct is not None else None
    risk_per_share = None if normalized_stop_width is None else float(current_price) * normalized_stop_width / 100.0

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
        capped_by = "target_investment_ratio" if target_remaining_value == 0.0 else "none"
    computed_notional_before_minimum = float(qty) * float(current_price)
    notional = computed_notional_before_minimum
    minimum_notional_qty = int(math.ceil(minimum_notional / float(current_price))) if minimum_notional > 0.0 else 0
    minimum_notional_uplift_qty = 0
    if qty > 0 and minimum_notional > 0.0 and computed_notional_before_minimum < minimum_notional:
        minimum_notional_uplift_qty = minimum_notional_qty
        if minimum_notional_qty <= 0:
            qty = 0
            notional = 0.0
            capped_by = "minimum_notional"
        elif cash_qty < minimum_notional_qty:
            qty = 0
            notional = 0.0
            capped_by = "minimum_notional_cash"
        elif risk_qty < minimum_notional_qty:
            qty = 0
            notional = 0.0
            capped_by = "minimum_notional_risk"
        else:
            qty = minimum_notional_qty
            notional = float(qty) * float(current_price)
            capped_by = "minimum_notional_uplift"
    if qty > 0 and target_remaining_value is not None and notional > target_remaining_value:
        target_cap_qty = int(target_remaining_value // float(current_price))
        if target_cap_qty <= 0 or (
            minimum_notional > 0.0
            and float(target_cap_qty) * float(current_price) < minimum_notional
        ):
            qty = 0
            notional = 0.0
            capped_by = "target_investment_ratio_below_minimum_notional"
        else:
            qty = target_cap_qty
            notional = float(qty) * float(current_price)
            capped_by = "target_investment_ratio"
    computed_notional_before_gateway_cap = float(qty) * float(current_price)
    gateway_max_value_qty = int(gateway_max_value // float(current_price)) if gateway_max_value is not None else None
    gateway_cap_qty_candidates: list[tuple[int, str]] = []
    if gateway_max_qty is not None:
        gateway_cap_qty_candidates.append((gateway_max_qty, "gateway_max_quantity"))
    if gateway_max_value_qty is not None:
        gateway_cap_qty_candidates.append((gateway_max_value_qty, "gateway_max_value"))
    gateway_capped_qty = qty
    if qty > 0 and gateway_cap_qty_candidates:
        effective_gateway_qty, gateway_cap_reason = min(gateway_cap_qty_candidates, key=lambda item: item[0])
        if qty > effective_gateway_qty:
            gateway_capped_qty = max(0, int(effective_gateway_qty))
            qty = gateway_capped_qty
            notional = float(qty) * float(current_price)
            capped_by = gateway_cap_reason
            if qty <= 0:
                notional = 0.0
            elif minimum_notional > 0.0 and notional < minimum_notional:
                qty = 0
                notional = 0.0
                capped_by = f"{gateway_cap_reason}_below_minimum_notional"

    return {
        "qty": qty,
        "allocation_budget": round(allocation_budget, 4),
        "risk_budget": round(risk_budget, 4),
        "stop_width_pct": round(normalized_stop_width, 4) if normalized_stop_width is not None else None,
        "risk_per_share": round(risk_per_share, 4) if risk_per_share is not None else None,
        "budget_qty": budget_qty,
        "risk_qty": risk_qty,
        "capped_by": capped_by,
        "notional": round(notional, 4),
        "minimum_order_notional": round(minimum_notional, 4),
        "computed_notional_before_minimum": round(computed_notional_before_minimum, 4),
        "computed_notional_before_gateway_cap": round(computed_notional_before_gateway_cap, 4),
        "minimum_notional_qty": minimum_notional_qty,
        "minimum_notional_uplift_qty": minimum_notional_uplift_qty,
        "gateway_max_order_qty": gateway_max_qty,
        "gateway_max_order_value": round(gateway_max_value, 4) if gateway_max_value is not None else None,
        "gateway_max_value_qty": gateway_max_value_qty,
        "gateway_capped_qty": gateway_capped_qty,
        "cash_qty": cash_qty,
        "cap_qty": cap_qty,
        "allocation_ratio": round(allocation_ratio, 6),
        "reserve_cash": round(reserve_cash, 4),
        "target_floor_budget": round(target_floor_budget, 4),
        "target_remaining_value": round(target_remaining_value, 4) if target_remaining_value is not None else None,
        "current_investment_ratio": round(current_invested_value / equity_base, 6) if equity_base > 0 else 0.0,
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
