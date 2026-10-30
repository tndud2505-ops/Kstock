from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

from domains.risk.premarket_parameter_policy import (
    interpolate_allocation_parameters,
)

from .execution_policy_domain import (
    LONGTERM_STRATEGY_SCOPE,
    clamp_target_weight,
    current_holding_qty,
    is_longterm_owned,
    normalize_strategy_scope,
    price_or_none,
)
from .state_cycle_domain import (
    PRICE_SELL_POLICY,
    price_sell_confirmation,
    TRADE_DECISION_EXIT,
    TRADE_DECISION_TRIM_HOLD,
    TRADE_DECISION_WATCH_ONLY,
    normalize_trade_decision,
    trade_decision_allows_new_buy,
    scenario_trade_weight_multiplier,
    trim_sell_qty,
)
from .entry_risk_policy import ENTRY_RISK_POLICY, loss_exit_confirmation


def _candidate_lookup(board: dict[str, Any]) -> dict[str, dict[str, Any]]:
    mapped: dict[str, dict[str, Any]] = {}
    for item in list(board.get("candidates") or []):
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip().upper()
        if code:
            mapped[code] = {**item, **price_sell_confirmation(
                item, source_session_date=str(board.get("source_session_date") or "")[:10])}
    return mapped


def _primary_scenario(board: dict[str, Any]) -> dict[str, Any]:
    scenario_review = board.get("scenario_review") if isinstance(board.get("scenario_review"), dict) else {}
    scenarios = [item for item in list(scenario_review.get("scenarios") or []) if isinstance(item, dict)]
    return scenarios[0] if scenarios else {}


def _checked_in_longterm_budget_ratio() -> float:
    allocation = interpolate_allocation_parameters(25.0)
    return max(
        0.0,
        float(allocation["target_exposure_ratio"])
        * float(allocation["longterm_share_ratio"]),
    )


def holding_sessions_for_position(
    position: dict[str, Any],
    *,
    as_of: Any,
) -> int | None:
    for key in ("holding_sessions", "held_sessions"):
        try:
            value = position.get(key)
            if value not in (None, ""):
                return max(0, int(float(value)))
        except (TypeError, ValueError):
            return None
    opened_at = str(position.get("opened_at") or "").strip()
    if not opened_at:
        return None
    try:
        opened = datetime.fromisoformat(opened_at.replace("Z", "+00:00"))
        current = datetime.fromisoformat(str(as_of or "").replace("Z", "+00:00"))
        if opened.tzinfo is None and current.tzinfo is not None:
            opened = opened.replace(tzinfo=current.tzinfo)
        if current.tzinfo is None and opened.tzinfo is not None:
            current = current.replace(tzinfo=opened.tzinfo)
        cursor = opened.date()
        end = current.date()
        sessions = 0
        while cursor < end:
            cursor += timedelta(days=1)
            if cursor.weekday() < 5:
                sessions += 1
        return sessions
    except (TypeError, ValueError):
        return None


def _sell_guard_snapshot(
    *,
    position: dict[str, Any],
    candidate: dict[str, Any],
    trade_decision: str,
    minimum_holding_sessions: int,
    as_of: Any,
) -> dict[str, Any]:
    explicit_state = trade_decision in {
        TRADE_DECISION_TRIM_HOLD,
        TRADE_DECISION_EXIT,
    }
    held_sessions = holding_sessions_for_position(position, as_of=as_of)
    state_price = (
        price_or_none(candidate.get("close"))
        or price_or_none(candidate.get("current_price"))
    )
    holding_price = price_or_none(position.get("current_price"))
    holding_period_met = bool(
        held_sessions is not None
        and held_sessions >= minimum_holding_sessions
    )
    price_confirmed = bool(
        state_price is not None
        and holding_price is not None
    )
    price_trigger_key = (
        "price_trim_confirmed"
        if trade_decision == TRADE_DECISION_TRIM_HOLD
        else "price_exit_confirmed"
    )
    price_trigger_confirmed = bool(candidate.get(price_trigger_key) is True)
    price_evidence = candidate.get("price_sell_evidence") or {}
    confirmed_exit = bool(trade_decision == TRADE_DECISION_EXIT and price_trigger_confirmed
                          and price_evidence.get("policy_version") == PRICE_SELL_POLICY
                          and price_evidence.get("data_ready") is True)
    loss_evidence = loss_exit_confirmation(candidate, position,
        source_session_date=str(candidate.get("price_as_of_date") or ""))
    loss_confirmed = loss_evidence["loss_exit_confirmed"]
    return {
        "explicit_trim_or_exit": explicit_state,
        "trade_decision": trade_decision,
        "holding_sessions": held_sessions,
        "minimum_holding_sessions": minimum_holding_sessions,
        "minimum_holding_period_met": holding_period_met,
        "minimum_holding_exempt": confirmed_exit or loss_confirmed,
        "loss_exit_evidence": loss_evidence,
        "loss_exit_confirmed": loss_confirmed,
        "plan_state_price": state_price,
        "plan_holding_price": holding_price,
        "plan_price_confirmed": price_confirmed,
        "plan_price_trigger_key": price_trigger_key,
        "plan_price_trigger_confirmed": price_trigger_confirmed,
        "price_sell_evidence": price_evidence,
        "score_only_sell_allowed": False,
        "eligible": bool(
            explicit_state
            and (holding_period_met or confirmed_exit or loss_confirmed)
            and price_confirmed
            and (price_trigger_confirmed or loss_confirmed)
        ),
    }


def _state_sell_guard(guard: dict[str, Any]) -> tuple[bool, str]:
    if not guard["explicit_trim_or_exit"]:
        return False, "score_or_target_change_cannot_sell"
    if guard["holding_sessions"] is None and not guard["minimum_holding_exempt"]:
        return False, "minimum_holding_evidence_missing"
    if not guard["minimum_holding_period_met"] and not guard["minimum_holding_exempt"]:
        return False, "minimum_holding_period_not_met"
    if not guard["plan_price_trigger_confirmed"] and not guard.get("loss_exit_confirmed"):
        return False, f"{guard['plan_price_trigger_key']}_not_confirmed"
    if not guard["plan_price_confirmed"]:
        return False, "price_confirmed_state_missing"
    return True, (
        "state_trim_reduce"
        if guard["trade_decision"] == TRADE_DECISION_TRIM_HOLD
        else "state_exit_loss_confirmed" if guard.get("loss_exit_confirmed") and not guard["plan_price_trigger_confirmed"]
        else "state_exit"
    )


def build_rebalance_plan(
    *,
    board: dict[str, Any],
    positions: list[dict[str, Any]],
    total_equity_krw: float,
    available_cash_krw: float,
    engine_budget_ratio: float | None = None,
    minimum_holding_sessions: int | None = None,
    rebalance_due: bool = True,
    sell_episodes: dict[str, dict[str, Any]] | None = None,
    waiting_candidates: dict[str, dict[str, Any]] | None = None,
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
    current_allocations = {str(item.get("code") or "").upper(): item for item in allocations}
    # Risk classification belongs to this scenario, including eligible stocks
    # no longer selected by today's ranking/sector limits.
    current_risk_tiers = scenario.get("eligible_risk_tiers") or {}
    previous_waiting = {code: dict(row) for code, row in (waiting_candidates or {}).items()
                        if isinstance(row, dict)}
    waiting = {} if rebalance_due else dict(previous_waiting)
    if not rebalance_due:
        allocations = []
        # Reuse the original selected basket. The ordinary scenario evaluator
        # supplies current eligibility; no fresh universe selection is added.
        eligible_codes = set(scenario.get("eligible_codes") or [])
        for code, pending in waiting.items():
            if pending.get("state") in {"completed", "superseded"}:
                continue
            executed_target = int(pending.get("execution_target_qty") or 0)
            if executed_target > 0 and current_holding_qty(owned_by_code.get(code)) >= executed_target:
                pending.update(state="completed", reason="confirmed_holding_reached_wait_target",
                               reviewed_session=board.get("source_session_date"))
                continue
            if pending.get("scenario_id") != scenario.get("scenario_id"):
                pending.update(state="superseded", reason="scenario_changed")
                continue
            if code not in eligible_codes or code not in candidate_by_code:
                pending.update(state="waiting", reason="current_scenario_eligibility_failed",
                               reviewed_session=board.get("source_session_date"))
                continue
            current = candidate_by_code[code]
            selected = pending["allocation"]
            selected_multiplier = float(selected.get("trade_weight_multiplier") or
                scenario_trade_weight_multiplier(selected.get("trade_decision"), selected.get("scenario_risk_tier")) or 1.0)
            risk_tier = current_risk_tiers.get(code) or current_allocations.get(code, {}).get("scenario_risk_tier")
            # Old producers have no all-eligible risk map. Retain any selected
            # soft cap rather than interpreting absent evidence as risk clear.
            risk_tier = risk_tier or selected.get("scenario_risk_tier") or "clear"
            current_multiplier = scenario_trade_weight_multiplier(current.get("trade_decision"), risk_tier)
            weight = float(selected.get("target_weight_pct") or selected.get("paper_weight_pct") or 0)
            allocations.append({**pending["allocation"],
                "target_weight_pct": weight * min(1.0, current_multiplier / selected_multiplier),
                "scenario_risk_tier": risk_tier,
                "trade_weight_multiplier": current_multiplier,
                "reference_price": current.get("close"),
                "trade_decision": current.get("trade_decision"),
                "portfolio_score_action": current.get("portfolio_score_action"),
                "industry_state": current.get("industry_state"), "stock_state": current.get("stock_state")})
    max_single_weight_pct = float(scenario.get("max_single_weight_pct") or 10.0)
    resolved_budget_ratio = max(
        0.0,
        min(
            1.0,
            float(
                engine_budget_ratio
                if engine_budget_ratio is not None
                else scenario.get("engine_budget_ratio")
                or _checked_in_longterm_budget_ratio()
            ),
        ),
    )
    engine_budget_pct = resolved_budget_ratio * 100.0
    budget_krw = max(
        0.0,
        float(total_equity_krw or 0.0) * resolved_budget_ratio,
    )
    resolved_minimum_holding_sessions = max(
        0,
        int(
            minimum_holding_sessions
            if minimum_holding_sessions is not None
            else scenario.get("minimum_holding_sessions")
            or 20
        ),
    )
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
        portfolio_score_action = str(
            allocation.get("portfolio_score_action")
            or candidate.get("portfolio_score_action")
            or ""
        ).strip().lower()
        sell_guard = {}
        delta_qty = desired_qty - current_qty
        action = "HOLD"
        qty = 0
        reason = ""
        if delta_qty > 0 and portfolio_score_action and portfolio_score_action != "add":
            action = "SKIP" if current_qty <= 0 else "HOLD_NO_ADD"
            desired_qty = current_qty
            reason = "portfolio_score_blocks_new_buy"
        elif delta_qty > 0 and trade_decision and not trade_decision_allows_new_buy(trade_decision):
            action = "SKIP" if current_qty <= 0 else "HOLD_NO_ADD"
            desired_qty = current_qty
            reason = "state_blocks_new_buy"
        elif delta_qty > 0:
            action = "BUY"
            qty = delta_qty
        elif delta_qty < 0:
            action = "HOLD_NO_ADD"
            desired_qty = current_qty
            reason = "score_or_target_change_cannot_sell"
        guard = dict(candidate.get("runup_guard") or {
            "policy_version": ENTRY_RISK_POLICY, "state": "unknown",
            "buy_allowed": False, "reason": "daily_evidence_missing"})
        buy_eligible = (trade_decision_allows_new_buy(trade_decision)
                        and portfolio_score_action == "add")
        if buy_eligible and guard.get("buy_allowed") is not True:
            action, qty, desired_qty = "HOLD_NO_ADD" if current_qty else "SKIP", 0, current_qty
            reason = str(guard.get("reason") or "runup_unknown")
            old = {} if rebalance_due else previous_waiting.get(code) or {}
            waiting[code] = {**old, "code": code, "scenario_id": scenario.get("scenario_id"),
                "selected_session": old.get("selected_session") if not rebalance_due else board.get("source_session_date"),
                "selection_candidate_id": old.get("selection_candidate_id") or candidate.get("candidate_id"),
                "allocation": old.get("allocation") or {**allocation, "trade_decision": trade_decision},
                "state": "waiting", "reason": reason,
                "reviewed_session": board.get("source_session_date"), "runup_guard": guard}
        released = bool(not rebalance_due and code in previous_waiting and buy_eligible
                        and guard.get("buy_allowed") is True)
        if released:
            # Next-session recovery always recalculates this quantity from the
            # current account, even when the close allocation was ready.
            action, qty, reason = "HOLD", 0, "runup_wait_released_recheck_at_execution"
            waiting[code].update(state="released_pending_execution", reason=reason,
                                reviewed_session=board.get("source_session_date"), runup_guard=guard)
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
                "portfolio_score_action": portfolio_score_action,
                "minimum_holding_sessions": resolved_minimum_holding_sessions,
                "sell_guard": sell_guard,
                "industry_state": allocation.get("industry_state") or candidate.get("industry_state"),
                "stock_state": allocation.get("stock_state") or candidate.get("stock_state"),
                "reason": reason,
                "runup_guard": guard,
                "waitlist_released": released,
                "wait_history": waiting.get(code),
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
        portfolio_score_action = str(
            (candidate or {}).get("portfolio_score_action") or ""
        ).strip().lower()
        sell_guard = {}
        action = "HOLD_NO_ADD"
        sell_qty = 0
        reason = "not_in_target_allocations_hold_no_add"
        if trade_decision == TRADE_DECISION_WATCH_ONLY:
            action = "HOLD_NO_ADD"
            reason = "watch_only_state"
        actions.append(
            {
                "action": action,
                "code": code,
                "name": held_row.get("name") or code,
                "sector": (candidate or {}).get("sector") or held_row.get("group_key") or "",
                "reference_price": price_or_none(held_row.get("current_price")) or price_or_none(held_row.get("avg_price")) or 0.0,
                "qty": int(sell_qty),
                "current_qty": int(qty),
                "target_qty": int(qty) - int(sell_qty),
                "target_weight_pct": 0.0,
                "target_value_krw": 0.0,
                "strategy_scope": LONGTERM_STRATEGY_SCOPE,
                "scenario_id": str(scenario.get("scenario_id") or ""),
                "data_quality": (candidate or {}).get("data_quality") or held_row.get("data_quality"),
                "review_bucket": (candidate or {}).get("review_bucket") or held_row.get("review_bucket"),
                "risk_flags": list((candidate or {}).get("risk_flags") or []),
                "trade_decision": trade_decision,
                "portfolio_score_action": portfolio_score_action,
                "minimum_holding_sessions": resolved_minimum_holding_sessions,
                "sell_guard": sell_guard,
                "industry_state": (candidate or {}).get("industry_state"),
                "stock_state": (candidate or {}).get("stock_state"),
                "reason": reason,
            }
        )

    # State exits apply to every owned holding, including a stale allocation
    # which still contains it. Rank/target changes alone never sell.
    episodes = {code: dict(row) for code, row in (sell_episodes or {}).items()
                if code in owned_by_code and current_holding_qty(owned_by_code[code]) > 0}
    action_by_code = {row["code"]: row for row in actions}
    for code, position in owned_by_code.items():
        current_qty = current_holding_qty(position)
        if current_qty <= 0 or code not in action_by_code:
            continue
        candidate = candidate_by_code.get(code, {})
        evidence = candidate.get("price_sell_evidence") or {}
        decision = normalize_trade_decision(candidate.get("trade_decision"))
        opened_at = str(position.get("opened_at") or "")
        previous_episode = episodes.get(code) or {}
        if opened_at and previous_episode.get("position_opened_at") and opened_at != previous_episode["position_opened_at"]:
            episodes.pop(code, None)
        if (evidence.get("data_ready") is True
                and evidence.get("stock_weakness_confirmed") is False
                and trade_decision_allows_new_buy(decision)):
            episodes.pop(code, None)
        if decision not in {TRADE_DECISION_EXIT, TRADE_DECISION_TRIM_HOLD}:
            continue
        action = action_by_code[code]
        guard = _sell_guard_snapshot(position=position, candidate=candidate,
            trade_decision=decision, minimum_holding_sessions=resolved_minimum_holding_sessions,
            as_of=board.get("generated_at"))
        allowed, reason = _state_sell_guard(guard)
        target_qty = current_qty
        if allowed:
            target_qty = 0
            if decision == TRADE_DECISION_TRIM_HOLD:
                episode = episodes.get(code)
                if episode is None:
                    episode = {"started_session": str(board.get("source_session_date") or ""),
                               "position_opened_at": opened_at,
                               "initial_qty": current_qty, "target_qty": current_qty - trim_sell_qty(current_qty)}
                    episodes[code] = episode
                target_qty = min(current_qty, max(0, int(episode["target_qty"])))
                action["sell_episode"] = dict(episode)
                if target_qty == current_qty:
                    reason = "state_trim_target_already_reached"
        action.update(action="SELL" if target_qty < current_qty else "HOLD_NO_ADD",
                      qty=current_qty - target_qty, current_qty=current_qty, target_qty=target_qty,
                      trade_decision=decision, reason=reason, sell_guard=guard,
                      position_opened_at=opened_at,
                      minimum_holding_sessions=resolved_minimum_holding_sessions)
    actionable = [
        item for item in actions
        if str(item.get("action") or "").upper() in {"BUY", "SELL"} and int(item.get("qty") or 0) > 0
    ]
    return {
        "generated_at": board.get("generated_at"),
        "rebalance_due": rebalance_due,
        "sell_policy_version": PRICE_SELL_POLICY,
        "entry_risk_policy_version": ENTRY_RISK_POLICY,
        "waiting_candidates": waiting,
        "sell_episodes": episodes,
        "strategy_scope": LONGTERM_STRATEGY_SCOPE,
        "engine_budget_pct": round(engine_budget_pct, 4),
        "engine_budget_ratio": round(resolved_budget_ratio, 6),
        "budget_krw": round(budget_krw, 4),
        "available_cash_krw": round(max(0.0, float(available_cash_krw or 0.0)), 4),
        "scenario_id": str(scenario.get("scenario_id") or ""),
        "scenario_label": str(scenario.get("label") or scenario.get("scenario_id") or ""),
        "rebalance_interval": str(scenario.get("rebalance_interval") or ""),
        "rebalance_sessions": max(
            1,
            int(scenario.get("rebalance_sessions") or 20),
        ),
        "minimum_holding_sessions": resolved_minimum_holding_sessions,
        "action_count": len(actions),
        "actionable_count": len(actionable),
        "actions": actions,
    }
