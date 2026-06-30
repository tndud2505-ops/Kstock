from __future__ import annotations

import math
from typing import Any

from .execution_policy_domain import (
    LONGTERM_STRATEGY_SCOPE,
    clamp_target_weight,
    current_holding_qty,
    is_longterm_owned,
    price_or_none,
)


def _candidate_lookup(board: dict[str, Any]) -> dict[str, dict[str, Any]]:
    mapped: dict[str, dict[str, Any]] = {}
    for item in list(board.get("candidates") or []):
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip().upper()
        if code:
            mapped[code] = item
    return mapped


def _primary_scenario(board: dict[str, Any]) -> dict[str, Any]:
    scenario_review = board.get("scenario_review") if isinstance(board.get("scenario_review"), dict) else {}
    scenarios = [item for item in list(scenario_review.get("scenarios") or []) if isinstance(item, dict)]
    return scenarios[0] if scenarios else {}


def build_rebalance_plan(
    *,
    board: dict[str, Any],
    positions: list[dict[str, Any]],
    total_equity_krw: float,
    available_cash_krw: float,
) -> dict[str, Any]:
    scenario = _primary_scenario(board)
    candidate_by_code = _candidate_lookup(board)
    owned_positions = [row for row in positions if is_longterm_owned(row)]
    owned_by_code = {
        str(row.get("code") or "").strip().upper(): row
        for row in owned_positions
        if str(row.get("code") or "").strip()
    }
    allocations = [item for item in list(scenario.get("allocations") or []) if isinstance(item, dict)]
    max_single_weight_pct = float(scenario.get("max_single_weight_pct") or 10.0)
    engine_budget_pct = float(scenario.get("engine_budget_pct") or 35.0)
    budget_krw = max(0.0, float(total_equity_krw or 0.0) * engine_budget_pct / 100.0)
    actions: list[dict[str, Any]] = []
    target_codes: set[str] = set()

    for allocation in allocations:
        code = str(allocation.get("code") or "").strip().upper()
        if not code:
            continue
        target_codes.add(code)
        candidate = candidate_by_code.get(code, {})
        target_weight_pct = clamp_target_weight(
            float(allocation.get("target_weight_pct") or allocation.get("paper_weight_pct") or 0.0),
            max_single_weight_pct=max_single_weight_pct,
        )
        reference_price = (
            price_or_none(allocation.get("reference_price"))
            or price_or_none(candidate.get("close"))
            or price_or_none(candidate.get("current_price"))
            or price_or_none(allocation.get("avg_price"))
        )
        if reference_price is None:
            actions.append(
                {
                    "action": "SKIP",
                    "code": code,
                    "name": allocation.get("name") or candidate.get("name") or code,
                    "strategy_scope": LONGTERM_STRATEGY_SCOPE,
                    "reason": "missing_reference_price",
                }
            )
            continue
        target_value = budget_krw * target_weight_pct / 100.0
        desired_qty = max(0, int(math.floor(target_value / reference_price)))
        held_row = owned_by_code.get(code, {})
        current_qty = current_holding_qty(held_row)
        delta_qty = desired_qty - current_qty
        action = "HOLD"
        qty = 0
        if delta_qty > 0:
            action = "BUY"
            qty = delta_qty
        elif delta_qty < 0:
            action = "SELL"
            qty = abs(delta_qty)
        actions.append(
            {
                "action": action,
                "code": code,
                "name": allocation.get("name") or candidate.get("name") or code,
                "sector": allocation.get("sector") or candidate.get("sector") or "",
                "reference_price": round(reference_price, 4),
                "qty": int(qty),
                "current_qty": int(current_qty),
                "target_qty": int(desired_qty),
                "target_weight_pct": round(target_weight_pct, 4),
                "target_value_krw": round(target_value, 4),
                "strategy_scope": LONGTERM_STRATEGY_SCOPE,
                "scenario_id": str(scenario.get("scenario_id") or ""),
                "data_quality": allocation.get("data_quality") or candidate.get("data_quality"),
                "review_bucket": allocation.get("review_bucket") or candidate.get("review_bucket"),
                "risk_flags": list(allocation.get("risk_flags") or candidate.get("risk_flags") or []),
            }
        )

    for code, held_row in owned_by_code.items():
        if code in target_codes:
            continue
        qty = current_holding_qty(held_row)
        if qty <= 0:
            continue
        actions.append(
            {
                "action": "SELL",
                "code": code,
                "name": held_row.get("name") or code,
                "sector": held_row.get("group_key") or "",
                "reference_price": price_or_none(held_row.get("current_price")) or price_or_none(held_row.get("avg_price")) or 0.0,
                "qty": int(qty),
                "current_qty": int(qty),
                "target_qty": 0,
                "target_weight_pct": 0.0,
                "target_value_krw": 0.0,
                "strategy_scope": LONGTERM_STRATEGY_SCOPE,
                "scenario_id": str(scenario.get("scenario_id") or ""),
                "data_quality": held_row.get("data_quality"),
                "review_bucket": held_row.get("review_bucket"),
                "risk_flags": [],
                "reason": "not_in_target_allocations",
            }
        )

    actionable = [
        item for item in actions
        if str(item.get("action") or "").upper() in {"BUY", "SELL"} and int(item.get("qty") or 0) > 0
    ]
    return {
        "generated_at": board.get("generated_at"),
        "strategy_scope": LONGTERM_STRATEGY_SCOPE,
        "engine_budget_pct": round(engine_budget_pct, 4),
        "budget_krw": round(budget_krw, 4),
        "available_cash_krw": round(max(0.0, float(available_cash_krw or 0.0)), 4),
        "scenario_id": str(scenario.get("scenario_id") or ""),
        "scenario_label": str(scenario.get("label") or scenario.get("scenario_id") or ""),
        "rebalance_interval": str(scenario.get("rebalance_interval") or ""),
        "action_count": len(actions),
        "actionable_count": len(actionable),
        "actions": actions,
    }
