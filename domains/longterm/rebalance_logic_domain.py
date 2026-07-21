from __future__ import annotations

import math
from typing import Any

from .execution_policy_domain import (
    LONGTERM_STRATEGY_SCOPE,
    clamp_target_weight,
    current_holding_qty,
    is_longterm_owned,
    normalize_strategy_scope,
    price_or_none,
)
from .state_cycle_domain import (
    TRADE_DECISION_EXIT,
    TRADE_DECISION_TRIM_HOLD,
    TRADE_DECISION_WATCH_ONLY,
    normalize_trade_decision,
    trade_decision_allows_new_buy,
    trim_sell_qty,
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
    conflicting_by_code = {
        str(row.get("code") or "").strip().upper(): row
        for row in positions
        if str(row.get("code") or "").strip()
        and not is_longterm_owned(row)
        and current_holding_qty(row) > 0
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
        conflicting_row = conflicting_by_code.get(code)
        if conflicting_row is not None:
            actions.append(
                {
                    "action": "SKIP",
                    "code": code,
                    "name": allocation.get("name") or code,
                    "sector": allocation.get("sector") or "",
                    "qty": 0,
                    "current_qty": 0,
                    "target_qty": 0,
                    "target_weight_pct": round(target_weight_pct, 4),
                    "target_value_krw": 0.0,
                    "strategy_scope": LONGTERM_STRATEGY_SCOPE,
                    "scenario_id": str(scenario.get("scenario_id") or ""),
                    "data_quality": allocation.get("data_quality"),
                    "review_bucket": allocation.get("review_bucket"),
                    "risk_flags": list(allocation.get("risk_flags") or []),
                    "reason": "symbol_owned_by_other_strategy_scope",
                    "conflicting_qty": int(current_holding_qty(conflicting_row)),
                    "conflicting_strategy_scope": normalize_strategy_scope(
                        conflicting_row.get("strategy_scope"),
                        default="unscoped",
                    ),
                }
            )
            continue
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
        raw_trade_decision = allocation.get("trade_decision") or candidate.get("trade_decision")
        trade_decision = normalize_trade_decision(raw_trade_decision) if raw_trade_decision else ""
        delta_qty = desired_qty - current_qty
        action = "HOLD"
        qty = 0
        reason = ""
        if delta_qty > 0 and current_qty <= 0 and trade_decision and not trade_decision_allows_new_buy(trade_decision):
            action = "SKIP"
            reason = "state_blocks_new_buy"
        elif delta_qty > 0:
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
                "trade_decision": trade_decision,
                "industry_state": allocation.get("industry_state") or candidate.get("industry_state"),
                "stock_state": allocation.get("stock_state") or candidate.get("stock_state"),
                "reason": reason,
            }
        )

    for code, held_row in owned_by_code.items():
        if code in target_codes:
            continue
        qty = current_holding_qty(held_row)
        if qty <= 0:
            continue
        candidate = candidate_by_code.get(code)
        trade_decision = normalize_trade_decision(candidate.get("trade_decision")) if isinstance(candidate, dict) else ""
        action = "SELL"
        sell_qty = int(qty)
        reason = "not_in_target_allocations"
        if trade_decision == TRADE_DECISION_WATCH_ONLY:
            action = "HOLD"
            sell_qty = 0
            reason = "watch_only_state"
        elif trade_decision == TRADE_DECISION_TRIM_HOLD:
            action = "SELL"
            sell_qty = trim_sell_qty(qty)
            reason = "state_trim_reduce"
        elif trade_decision == TRADE_DECISION_EXIT:
            action = "SELL"
            sell_qty = int(qty)
            reason = "state_exit"
        actions.append(
            {
                "action": action,
                "code": code,
                "name": held_row.get("name") or code,
                "sector": (candidate or {}).get("sector") or held_row.get("group_key") or "",
                "reference_price": price_or_none(held_row.get("current_price")) or price_or_none(held_row.get("avg_price")) or 0.0,
                "qty": int(sell_qty),
                "current_qty": int(qty),
                "target_qty": 0 if action == "SELL" else int(qty),
                "target_weight_pct": 0.0,
                "target_value_krw": 0.0,
                "strategy_scope": LONGTERM_STRATEGY_SCOPE,
                "scenario_id": str(scenario.get("scenario_id") or ""),
                "data_quality": (candidate or {}).get("data_quality") or held_row.get("data_quality"),
                "review_bucket": (candidate or {}).get("review_bucket") or held_row.get("review_bucket"),
                "risk_flags": list((candidate or {}).get("risk_flags") or []),
                "trade_decision": trade_decision,
                "industry_state": (candidate or {}).get("industry_state"),
                "stock_state": (candidate or {}).get("stock_state"),
                "reason": reason,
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
