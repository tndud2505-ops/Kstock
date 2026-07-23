from __future__ import annotations

import hashlib
import json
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
_WORKING_ORDER_STATES = {"ACCEPTED", "CANCEL_REQUESTED", "PARTIAL", "PENDING", "SUBMITTED", "WORKING"}
_ACCEPTED_ORDER_STATES = {"ACCEPTED", "FILLED", "PARTIAL", "PENDING", "SUBMITTED", "WORKING"}
_REJECTED_ORDER_STATES = {"CANCELLED", "ERROR", "FAILED", "REJECTED"}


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
        live_execution_enabled: bool = False,
        runtime_commit_hash: str = "",
        now_provider: Callable[[], datetime] | None = None,
        current_price_provider: Callable[[list[str]], dict[str, float]] | None = None,
    ) -> None:
        self._board_loader = board_loader
        self._positions_provider = positions_provider
        self._orders_provider = orders_provider
        self._account_context_provider = account_context_provider
        self._order_submitter = order_submitter
        self._state_path = Path(state_path)
        self._live_execution_enabled = bool(live_execution_enabled)
        self._runtime_commit_hash = str(runtime_commit_hash or "").strip()
        self._now_provider = now_provider or (lambda: datetime.now(_KST))
        self._current_price_provider = current_price_provider or (lambda codes: {})

    def _now(self) -> datetime:
        value = self._now_provider()
        if value.tzinfo is None:
            value = value.replace(tzinfo=_KST)
        return value.astimezone(_KST)

    def _now_iso(self) -> str:
        return self._now().isoformat(timespec="seconds")

    def _default_state(self) -> dict[str, Any]:
        return {
            "strategy_scope": LONGTERM_STRATEGY_SCOPE,
            "engine_state": "STOPPED",
            "is_active": False,
            "paper_only": not self._live_execution_enabled,
            "order_enabled": self._live_execution_enabled,
            "autotrade_eligible": self._live_execution_enabled,
            "live_trading_approved": self._live_execution_enabled,
            "last_close_cycle_at": None,
            "last_cycle_error": None,
            "last_cycle_summary": None,
            "last_rebalance_plan": None,
            "last_execution_result": None,
            "action_execution_ledger": {},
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
        normalized["paper_only"] = not self._live_execution_enabled
        normalized["order_enabled"] = self._live_execution_enabled
        normalized["autotrade_eligible"] = self._live_execution_enabled
        normalized["live_trading_approved"] = self._live_execution_enabled
        if not isinstance(normalized.get("action_execution_ledger"), dict):
            normalized["action_execution_ledger"] = {}
        return normalized

    def _save_state(self, state: dict[str, Any]) -> dict[str, Any]:
        payload = dict(self._default_state())
        payload.update(state)
        payload["strategy_scope"] = LONGTERM_STRATEGY_SCOPE
        payload["engine_state"] = str(payload.get("engine_state") or "STOPPED").upper()
        payload["is_active"] = bool(payload.get("is_active")) or payload["engine_state"] in _ACTIVE_STATES
        payload["paper_only"] = not self._live_execution_enabled
        payload["order_enabled"] = self._live_execution_enabled
        payload["autotrade_eligible"] = self._live_execution_enabled
        payload["live_trading_approved"] = self._live_execution_enabled
        if not isinstance(payload.get("action_execution_ledger"), dict):
            payload["action_execution_ledger"] = {}
        payload["last_updated_at"] = self._now_iso()
        save_json_dict(self._state_path, payload, module_name="longterm_engine_state_store")
        return payload

    @staticmethod
    def _source_session_date(board: dict[str, Any]) -> str | None:
        for key in ("source_session_date", "latest_completed_session_date", "as_of_date"):
            value = str(board.get(key) or "").strip()
            if value:
                try:
                    return datetime.fromisoformat(value[:10]).date().isoformat()
                except ValueError:
                    continue
        generated_at = str(board.get("generated_at") or "").strip()
        if generated_at:
            try:
                return datetime.fromisoformat(generated_at.replace("Z", "+00:00")).date().isoformat()
            except ValueError:
                return None
        return None

    @staticmethod
    def _stable_id(payload: dict[str, Any], *, prefix: str) -> str:
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
        return f"{prefix}_{digest}"

    def _identify_plan(self, plan: dict[str, Any], *, board: dict[str, Any]) -> dict[str, Any]:
        identified = dict(plan)
        source_session_date = self._source_session_date(board)
        identity_payload = {
            "runtime_commit": self._runtime_commit_hash or None,
            "source_session_date": source_session_date,
            "scenario_id": identified.get("scenario_id"),
            "actions": [
                {
                    "action": row.get("action"),
                    "code": row.get("code"),
                    "qty": row.get("qty"),
                    "reference_price": row.get("reference_price"),
                    "target_weight_pct": row.get("target_weight_pct"),
                }
                for row in list(identified.get("actions") or [])
                if isinstance(row, dict)
            ],
        }
        plan_id = self._stable_id(identity_payload, prefix="ltp")
        actions: list[dict[str, Any]] = []
        for raw_action in list(identified.get("actions") or []):
            if not isinstance(raw_action, dict):
                continue
            action = dict(raw_action)
            action["plan_id"] = plan_id
            action["source_session_date"] = source_session_date
            action["action_id"] = self._stable_id(
                {
                    "plan_id": plan_id,
                    "action": action.get("action"),
                    "code": action.get("code"),
                    "qty": action.get("qty"),
                },
                prefix="lta",
            )
            actions.append(action)
        identified["runtime_commit"] = self._runtime_commit_hash or None
        identified["source_session_date"] = source_session_date
        identified["plan_id"] = plan_id
        identified["actions"] = actions
        return identified

    def _next_session_reached(self, plan: dict[str, Any]) -> bool:
        value = str(plan.get("source_session_date") or "").strip()
        if not value:
            return False
        try:
            return self._now().date() > datetime.fromisoformat(value[:10]).date()
        except ValueError:
            return False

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
        plan = self._identify_plan(
            build_rebalance_plan(
                board=board,
                positions=self._positions_provider(),
                total_equity_krw=float(account_context.get("total_equity_krw") or 0.0),
                available_cash_krw=float(account_context.get("available_cash_krw") or 0.0),
            ),
            board=board,
        )
        summary = {
            "generated_at": self._now_iso(),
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
                "last_close_cycle_at": self._now_iso(),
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
        if not (
            self._live_execution_enabled
            and state["order_enabled"]
            and state["autotrade_eligible"]
            and state["live_trading_approved"]
        ):
            return {**self.get_state(), "ran": False, "reason": "longterm_live_execution_not_approved"}
        plan = state.get("last_rebalance_plan") if isinstance(state.get("last_rebalance_plan"), dict) else None
        if not isinstance(plan, dict):
            return {**self.get_state(), "ran": False, "reason": "missing_rebalance_plan"}
        if not self._next_session_reached(plan):
            return {**self.get_state(), "ran": False, "reason": "next_session_not_reached"}
        self._save_state({**state, "engine_state": "SUBMITTING_REBALANCE", "is_active": True})
        submitted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        ledger = dict(state.get("action_execution_ledger") or {})
        current_positions = {
            str(row.get("code") or "").strip().upper(): row
            for row in self._positions_provider()
            if isinstance(row, dict) and str(row.get("code") or "").strip()
        }
        working_orders = [
            row
            for row in self._orders_provider()
            if isinstance(row, dict) and str(row.get("status") or "").strip().upper() in _WORKING_ORDER_STATES
        ]
        buy_codes = [
            str(row.get("code") or "").strip().upper()
            for row in list(plan.get("actions") or [])
            if isinstance(row, dict)
            and str(row.get("action") or "").strip().upper() == "BUY"
            and str(row.get("code") or "").strip()
        ]
        try:
            current_prices = {
                str(code or "").strip().upper(): float(price)
                for code, price in dict(self._current_price_provider(buy_codes) or {}).items()
                if str(code or "").strip() and float(price or 0.0) > 0.0
            }
        except Exception:
            current_prices = {}
        for action in list(plan.get("actions") or []):
            if not isinstance(action, dict):
                continue
            side = str(action.get("action") or "").upper()
            code = str(action.get("code") or "").strip().upper()
            qty = int(action.get("qty") or 0)
            action_id = str(action.get("action_id") or "").strip()
            if side not in {"BUY", "SELL"} or qty <= 0:
                skipped.append({"code": action.get("code"), "reason": "non_actionable"})
                continue
            if not action_id:
                skipped.append({"code": code, "reason": "missing_action_id"})
                continue
            if action_id in ledger:
                skipped.append({"code": code, "action_id": action_id, "reason": "action_already_processed"})
                continue
            submit_action = dict(action)
            if side == "BUY":
                reference_price = float(action.get("reference_price") or 0.0)
                current_price = float(current_prices.get(code) or 0.0)
                if reference_price <= 0.0:
                    skipped.append({"code": code, "action_id": action_id, "reason": "reference_price_unavailable"})
                    continue
                if current_price <= 0.0:
                    skipped.append({"code": code, "action_id": action_id, "reason": "current_price_unavailable"})
                    continue
                max_buy_price = round(reference_price * 1.03, 4)
                if current_price > max_buy_price:
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": "price_above_next_session_guard",
                            "current_price": current_price,
                            "max_buy_price": max_buy_price,
                        }
                    )
                    continue
                submit_action["current_price"] = current_price
                submit_action["max_buy_price"] = max_buy_price
            if any(
                str(row.get("code") or "").strip().upper() == code
                and str(row.get("action") or row.get("side") or "").strip().upper() == side
                for row in working_orders
            ):
                skipped.append({"code": code, "action_id": action_id, "reason": "working_order_exists"})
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
            ledger[action_id] = {
                "status": "SUBMITTING",
                "code": code,
                "action": side,
                "qty": qty,
                "updated_at": self._now_iso(),
            }
            self._save_state({**self._load_state(), "action_execution_ledger": ledger})
            try:
                result = dict(self._order_submitter(submit_action) or {})
            except Exception as exc:
                ledger[action_id] = {
                    **ledger[action_id],
                    "status": "RECONCILIATION_REQUIRED",
                    "error": f"{type(exc).__name__}: {exc}",
                    "updated_at": self._now_iso(),
                }
                self._save_state({**self._load_state(), "action_execution_ledger": ledger})
                rejected.append({"code": code, "action_id": action_id, "status": "RECONCILIATION_REQUIRED"})
                continue
            result_status = str(result.get("status") or "").strip().upper()
            accepted = result.get("ok") is True and result_status in _ACCEPTED_ORDER_STATES
            rejected_result = result.get("ok") is False or result_status in _REJECTED_ORDER_STATES
            ledger[action_id] = {
                **ledger[action_id],
                "status": result_status if (accepted or rejected_result) else "RECONCILIATION_REQUIRED",
                "result": result,
                "updated_at": self._now_iso(),
            }
            self._save_state({**self._load_state(), "action_execution_ledger": ledger})
            if accepted:
                submitted.append(result)
            else:
                rejected.append(
                    {
                        **result,
                        "code": result.get("code") or code,
                        "action_id": action_id,
                        "status": result_status or "RECONCILIATION_REQUIRED",
                    }
                )
        execution_result = {
            "generated_at": self._now_iso(),
            "submitted_count": len(submitted),
            "rejected_count": len(rejected),
            "skipped_count": len(skipped),
            "submitted": submitted,
            "rejected": rejected,
            "skipped": skipped,
        }
        saved = self._save_state(
            {
                **self._load_state(),
                "engine_state": "RUNNING",
                "is_active": True,
                "last_execution_result": execution_result,
                "last_cycle_error": None,
                "action_execution_ledger": ledger,
            }
        )
        return {**saved, "ran": True, **execution_result}
