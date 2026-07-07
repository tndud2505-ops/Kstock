from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from common.json_store_utils import load_json_dict, save_json_dict

from .execution_policy_domain import (
    LONGTERM_STRATEGY_SCOPE,
    current_holding_qty,
    is_longterm_owned,
    normalize_strategy_scope,
)
from .rebalance_logic_domain import build_rebalance_plan


_KST = timezone(timedelta(hours=9))
_ACTIVE_STATES = {"SCHEDULED", "ANALYZING_CLOSE", "READY_FOR_NEXT_SESSION", "SUBMITTING_REBALANCE", "RUNNING", "PAUSED"}


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


class LongTermEngineService:
    def __init__(
        self,
        *,
        board_loader: Callable[[bool], dict[str, Any]],
        positions_provider: Callable[[], list[dict[str, Any]]],
        orders_provider: Callable[[], list[dict[str, Any]]],
        account_context_provider: Callable[[], dict[str, Any] | None],
        order_submitter: Callable[[dict[str, Any]], dict[str, Any]],
        state_path: str | Path = "cache/longterm_engine_state.json",
    ) -> None:
        self._board_loader = board_loader
        self._positions_provider = positions_provider
        self._orders_provider = orders_provider
        self._account_context_provider = account_context_provider
        self._order_submitter = order_submitter
        self._state_path = Path(state_path)

    def _default_state(self) -> dict[str, Any]:
        return {
            "strategy_scope": LONGTERM_STRATEGY_SCOPE,
            "engine_state": "STOPPED",
            "is_active": False,
            "paper_only": False,
            "order_enabled": True,
            "autotrade_eligible": True,
            "live_trading_approved": True,
            "last_close_cycle_at": None,
            "last_cycle_error": None,
            "last_cycle_summary": None,
            "last_rebalance_plan": None,
            "last_execution_result": None,
        }

    def _load_state(self) -> dict[str, Any]:
        payload = load_json_dict(
            self._state_path,
            default=self._default_state(),
            module_name="longterm_engine_state_store",
        )
        normalized = self._default_state()
        normalized.update(payload)
        normalized["strategy_scope"] = LONGTERM_STRATEGY_SCOPE
        normalized["engine_state"] = str(normalized.get("engine_state") or "STOPPED").upper()
        normalized["is_active"] = bool(normalized.get("is_active")) or normalized["engine_state"] in _ACTIVE_STATES
        return normalized

    def _save_state(self, state: dict[str, Any]) -> dict[str, Any]:
        payload = dict(self._default_state())
        payload.update(state)
        payload["strategy_scope"] = LONGTERM_STRATEGY_SCOPE
        payload["engine_state"] = str(payload.get("engine_state") or "STOPPED").upper()
        payload["is_active"] = bool(payload.get("is_active")) or payload["engine_state"] in _ACTIVE_STATES
        payload["last_updated_at"] = _now_iso()
        save_json_dict(self._state_path, payload, module_name="longterm_engine_state_store")
        return payload

    def _readiness(self, board: dict[str, Any] | None = None) -> dict[str, Any]:
        current_board = board or self._board_loader(False) or {}
        freshness_status = str(current_board.get("freshness_status") or "")
        blockers: list[str] = []
        if freshness_status and freshness_status != "fresh":
            blockers.append(f"board freshness is not fresh: {freshness_status}")
        scenarios = (
            (current_board.get("scenario_review") or {}).get("scenarios")
            if isinstance(current_board.get("scenario_review"), dict)
            else []
        ) or []
        if not scenarios:
            blockers.append("no longterm scenario allocations are available")
        return {
            "ready": not blockers,
            "blockers": blockers,
            "freshness_status": freshness_status or None,
            "board_generated_at": current_board.get("generated_at"),
        }

    def get_state(self) -> dict[str, Any]:
        state = self._load_state()
        readiness = self._readiness()
        return {
            **state,
            "start_available": not state["is_active"] and readiness["ready"],
            "stop_available": state["is_active"],
            "readiness": readiness,
            "owned_position_count": len([row for row in self._positions_provider() if is_longterm_owned(row)]),
        }

    def start(self) -> dict[str, Any]:
        state = self._load_state()
        readiness = self._readiness()
        if not readiness["ready"]:
            raise RuntimeError("; ".join(readiness["blockers"]) or "longterm engine is not ready")
        state.update(
            {
                "engine_state": "SCHEDULED",
                "is_active": True,
                "last_cycle_error": None,
            }
        )
        self._save_state(state)
        return self.get_state()

    def stop(self, *, reason: str = "manual_stop") -> dict[str, Any]:
        state = self._load_state()
        state.update(
            {
                "engine_state": "STOPPED",
                "is_active": False,
                "stop_reason": str(reason or "manual_stop"),
            }
        )
        self._save_state(state)
        return self.get_state()

    def run_close_cycle(self, *, force_refresh: bool = True) -> dict[str, Any]:
        state = self._load_state()
        if not state["is_active"]:
            return {
                **self.get_state(),
                "ran": False,
                "reason": "longterm_engine_inactive",
            }
        self._save_state({**state, "engine_state": "ANALYZING_CLOSE", "is_active": True})
        board = self._board_loader(bool(force_refresh)) or {}
        readiness = self._readiness(board)
        if not readiness["ready"]:
            saved = self._save_state(
                {
                    **self._load_state(),
                    "engine_state": "ERROR",
                    "is_active": True,
                    "last_cycle_error": "; ".join(readiness["blockers"]),
                }
            )
            return {**saved, "ran": False, "readiness": readiness}
        account_context = self._account_context_provider() or {}
        plan = build_rebalance_plan(
            board=board,
            positions=self._positions_provider(),
            total_equity_krw=float(account_context.get("total_equity_krw") or 0.0),
            available_cash_krw=float(account_context.get("available_cash_krw") or 0.0),
        )
        summary = {
            "generated_at": _now_iso(),
            "board_generated_at": board.get("generated_at"),
            "actionable_count": int(plan.get("actionable_count") or 0),
            "scenario_id": plan.get("scenario_id"),
            "freshness_status": board.get("freshness_status"),
        }
        saved = self._save_state(
            {
                **self._load_state(),
                "engine_state": "READY_FOR_NEXT_SESSION",
                "is_active": True,
                "last_close_cycle_at": _now_iso(),
                "last_cycle_error": None,
                "last_cycle_summary": summary,
                "last_rebalance_plan": plan,
            }
        )
        return {**saved, "ran": True, "rebalance_plan": plan, "readiness": readiness}

    def run_next_session_orders(self) -> dict[str, Any]:
        state = self._load_state()
        if not state["is_active"]:
            return {**self.get_state(), "ran": False, "reason": "longterm_engine_inactive"}
        plan = state.get("last_rebalance_plan") if isinstance(state.get("last_rebalance_plan"), dict) else None
        if not isinstance(plan, dict):
            return {**self.get_state(), "ran": False, "reason": "missing_rebalance_plan"}
        self._save_state({**state, "engine_state": "SUBMITTING_REBALANCE", "is_active": True})
        submitted: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        current_positions = {
            str(row.get("code") or "").strip().upper(): row
            for row in self._positions_provider()
            if isinstance(row, dict) and str(row.get("code") or "").strip()
        }
        for action in list(plan.get("actions") or []):
            if not isinstance(action, dict):
                continue
            side = str(action.get("action") or "").upper()
            code = str(action.get("code") or "").strip().upper()
            qty = int(action.get("qty") or 0)
            if side not in {"BUY", "SELL"} or qty <= 0:
                skipped.append({"code": action.get("code"), "reason": "non_actionable"})
                continue
            conflicting_row = current_positions.get(code)
            if (
                side == "BUY"
                and conflicting_row is not None
                and not is_longterm_owned(conflicting_row)
                and current_holding_qty(conflicting_row) > 0
            ):
                skipped.append(
                    {
                        "code": code,
                        "reason": "symbol_owned_by_other_strategy_scope",
                        "conflicting_qty": int(current_holding_qty(conflicting_row)),
                        "conflicting_strategy_scope": normalize_strategy_scope(
                            conflicting_row.get("strategy_scope"),
                            default="unscoped",
                        ),
                    }
                )
                continue
            result = self._order_submitter(dict(action))
            submitted.append(dict(result or {}))
        execution_result = {
            "generated_at": _now_iso(),
            "submitted_count": len(submitted),
            "skipped_count": len(skipped),
            "submitted": submitted,
            "skipped": skipped,
        }
        saved = self._save_state(
            {
                **self._load_state(),
                "engine_state": "RUNNING",
                "is_active": True,
                "last_execution_result": execution_result,
                "last_cycle_error": None,
            }
        )
        return {**saved, "ran": True, **execution_result}
