from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import (
    BrokerClient,
    OrderResult,
    broker_payload_order_no,
    exact_live_order_identity,
)
from domains.execution.kiwoom_rest_execution_adapter import KiwoomRestPilotOrderContext
from domains.execution.order_logic_domain import build_order_plan, in_entry_range
from domains.execution.order_store_infra import OrderStore
from domains.longterm.execution_policy_domain import is_shortterm_owned
from domains.position.position_service_application import PositionService
from domains.risk.daily_buy_budget_policy import shared_buy_budget_limits
from domains.risk.risk_service_application import RiskService

_KST = timezone(timedelta(hours=9))
_ACTIVE_ENGINE_STATES = {
    "INIT_DATA_LOADING",
    "ACCOUNT_SYNCING",
    "BUILDING_SNAPSHOT",
    "PRICE_WARMUP",
    "READY",
    "RUNNING",
    "PAUSED",
}
_TERMINAL_CANCEL_STATUSES = {"FILLED", "CANCELLED", "CANCELED", "EXPIRED"}
_ACTIVE_GATEWAY_INTENT_BLOCK_TEXT = "active gateway order intent already exists"
_SELL_INTENT_RETRY_SUPPRESSION_SEC = 120.0
_SELL_REPRICE_REASONS = {
    "stop_loss",
    "trailing_stop",
    "break_even_stop",
    "under_minimum_partial_fill_cleanup",
}
_MARKET_SELL_HOGA = "03"
_NON_COUNTING_TRADE_STATUSES = {
    "BLOCKED",
    "IDEMPOTENCY_KEY_CONFLICT",
    "LIVE_SUBMIT_BLOCKED",
    "NOT_IMPLEMENTED",
    "ORDER_NOT_AUTHORIZED",
    "ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED",
    "PREVIEW_BLOCKED",
    "PREVIEW_OK",
    "REJECTED",
    "RISK_BLOCKED",
}
_SEQUENTIAL_ENTRY_POLICY = "candidate-sequential-two-tranche-v1"
_SEQUENTIAL_ENTRY_MAX_BUYS_PER_SYMBOL_SESSION = 2
_SEQUENTIAL_ENTRY_INITIAL_SHARE = 0.5
_WORKING_BUY_STATUSES = {"SUBMITTED", "PARTIAL", "ACCEPTED", "RECONCILIATION_REQUIRED"}


@dataclass
class EngineConfig:
    max_buys_per_symbol_per_day: int = 1
    max_new_buys_per_cycle: int = 4
    monitor_interval_sec: int = 20
    preclose_entry_start_hour: int = 14
    preclose_entry_start_minute: int = 40
    preclose_entry_end_hour: int = 15
    preclose_entry_end_minute: int = 20
    preclose_entry_position_scale: float = 0.5
    trailing_atr_multiplier: float = 0.8
    trailing_stop_min_pct: float = 1.2
    trailing_stop_max_pct: float = 2.2
    opening_trailing_phase_end_hour: int = 10
    opening_trailing_phase_end_minute: int = 0
    close_trailing_phase_start_hour: int = 14
    close_trailing_phase_start_minute: int = 30
    live_sell_start_hour: int = 9
    live_sell_start_minute: int = 0
    live_sell_end_hour: int = 15
    live_sell_end_minute: int = 20
    stale_sell_reprice_after_sec: int = 180
    stale_sell_reprice_max_attempts: int = 2


class ExecutionService:
    def __init__(
        self,
        *,
        position_service: PositionService,
        risk_service: RiskService,
        broker_client: BrokerClient | None = None,
        order_store: OrderStore | None = None,
        state_store: AutoTradeStateStore | None = None,
        config: EngineConfig | None = None,
    ) -> None:
        self.position_service = position_service
        self.risk_service = risk_service
        self.broker = broker_client or BrokerClient()
        self.order_store = order_store or OrderStore()
        self.state_store = state_store or AutoTradeStateStore()
        self.config = config or EngineConfig()
        self._hard_max_new_buys_per_cycle = min(
            4,
            max(1, int(self.config.max_new_buys_per_cycle)),
        )
        self.config.max_new_buys_per_cycle = self._hard_max_new_buys_per_cycle
        initial_state = self.state_store.load()
        self._engine_state = str(initial_state.get("engine_state") or "STOPPED").upper()
        self._broker_working_buy_orders_count = max(
            0,
            int(initial_state.get("live_open_buy_orders_count") or 0),
        )
        self.broker.set_mode(self._normalize_mode(str(initial_state.get("mode") or self.broker.mode or "paper")))

    def apply_runtime_parameters(
        self,
        *,
        shortterm_profile: dict[str, Any] | None,
        active_allocation_parameters: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Apply validated parameters without authorizing or submitting orders."""

        risk_result = self.risk_service.apply_runtime_parameters(
            shortterm_profile=shortterm_profile,
            active_allocation_parameters=active_allocation_parameters,
        )
        runtime_cycle_limit = risk_result.get(
            "maximum_new_buys_per_cycle"
        )
        if runtime_cycle_limit is None:
            runtime_cycle_limit = self._hard_max_new_buys_per_cycle
        self.config.max_new_buys_per_cycle = min(
            self._hard_max_new_buys_per_cycle,
            max(0, int(runtime_cycle_limit)),
        )
        return {
            "applied": True,
            "orders_authorized": False,
            "orders_submitted": 0,
            "execution": {
                "maximum_new_buys_per_cycle": int(
                    self.config.max_new_buys_per_cycle
                ),
            },
            "risk": risk_result,
        }

    def _normalize_mode(self, mode: str) -> str:
        normalized = str(mode or "paper").strip().lower()
        if normalized not in {"paper", "real"}:
            raise ValueError(f"Unsupported autotrade mode: {mode}")
        return normalized

    def _save_state(self, **extra: Any) -> None:
        state = self.state_store.load()
        state.update({"engine_state": self._engine_state, "mode": self.broker.mode})
        state.update(extra)
        self.state_store.save(state)

    def _counts_toward_daily_trade_limits(self, row: dict[str, Any]) -> bool:
        status = str(row.get("normalized_status") or row.get("status") or "").upper()
        if status in _NON_COUNTING_TRADE_STATUSES:
            return False
        if bool(row.get("fill_pending")):
            return True
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        if bool(metadata.get("submitted")) or bool(metadata.get("accepted")):
            return True
        if metadata.get("submitted") is False:
            return False
        return True

    def _shortterm_positions(self) -> list[dict[str, Any]]:
        return [row for row in self.position_service.list_positions() if is_shortterm_owned(row, include_unscoped=True)]

    def _shortterm_orders(self, limit: int) -> list[dict[str, Any]]:
        return [
            row
            for row in self.order_store.list_recent(limit)
            if is_shortterm_owned(row, include_unscoped=True)
        ]

    def _all_order_rows(self) -> list[dict[str, Any]]:
        list_all = getattr(self.order_store, "list_all", None)
        if callable(list_all):
            return [row for row in list(list_all() or []) if isinstance(row, dict)]
        list_recent = getattr(self.order_store, "list_recent", None)
        if callable(list_recent):
            rows = list_recent(5000)
        else:
            rows = self.order_store.list_pending(5000)
        return [
            row
            for row in list(rows or [])
            if isinstance(row, dict)
        ]

    def _has_any_working_buy_order(self) -> bool:
        if int(getattr(self, "_broker_working_buy_orders_count", 0) or 0) > 0:
            return True
        for row in self._all_order_rows():
            action = str(row.get("action") or row.get("side") or "").strip().upper()
            status = str(row.get("normalized_status") or row.get("status") or "").strip().upper()
            if action == "BUY" and (bool(row.get("fill_pending")) or status in _WORKING_BUY_STATUSES):
                return True
        return False

    def _has_sequential_entry_attempt(
        self,
        *,
        code: str,
        session: str,
        stage: int,
    ) -> bool:
        target_code = self._position_slot_code(code)
        for row in self._all_order_rows():
            if str(row.get("action") or row.get("side") or "").strip().upper() != "BUY":
                continue
            if self._position_slot_code(row.get("code")) != target_code:
                continue
            if str(row.get("entry_staging_policy") or "").strip() != _SEQUENTIAL_ENTRY_POLICY:
                continue
            if str(row.get("entry_staging_session") or "").strip() != str(session or "").strip():
                continue
            try:
                row_stage = int(row.get("entry_stage") or 0)
            except (TypeError, ValueError):
                row_stage = 0
            if row_stage == int(stage):
                return True
        return False

    def _sequential_entry_idempotency_key(
        self,
        *,
        code: str,
        session: str,
        stage: int,
    ) -> str:
        compact_session = str(session or "").replace("-", "")
        return (
            f"sequential-buy-{compact_session}-"
            f"{self._position_slot_code(code)}-stage-{int(stage)}"
        )

    @staticmethod
    def _position_slot_code(value: Any) -> str:
        code = str(value or "").strip().upper()
        if code.startswith("A") and len(code) >= 7:
            code = code[1:]
        return code[-6:] if len(code) >= 6 else code

    def _reserved_new_position_buy_slots(
        self,
        *,
        positions: list[dict[str, Any]] | None = None,
    ) -> int:
        active_positions = positions if positions is not None else self._shortterm_positions()
        position_codes = {
            self._position_slot_code(row.get("code"))
            for row in active_positions
            if self._position_slot_code(row.get("code"))
        }
        pending_new_codes: set[str] = set()
        for row in self.order_store.list_pending(1000):
            if not is_shortterm_owned(row, include_unscoped=True):
                continue
            if str(row.get("action") or row.get("side") or "").strip().upper() != "BUY":
                continue
            code = self._position_slot_code(row.get("code"))
            if code and code not in position_codes:
                pending_new_codes.add(code)
        return len(pending_new_codes)

    def _buy_count_today(self, *, code: str) -> int:
        today = datetime.now(_KST).date().isoformat()
        target = str(code or "").upper()
        count = 0
        for row in self._shortterm_orders(500):
            if not str(row.get("ts", "")).startswith(today):
                continue
            if str(row.get("code", "")).upper() != target:
                continue
            if str(row.get("action", "")).upper() != "BUY":
                continue
            if not self._counts_toward_daily_trade_limits(row):
                continue
            count += 1
        return count

    def _buy_count_today_total(self) -> int:
        today = datetime.now(_KST).date().isoformat()
        count = 0
        for row in self._shortterm_orders(1000):
            if not str(row.get("ts", "")).startswith(today):
                continue
            if str(row.get("action", "")).upper() != "BUY":
                continue
            if not self._counts_toward_daily_trade_limits(row):
                continue
            count += 1
        return count

    def _trade_count_today_total(self) -> int:
        today = datetime.now(_KST).date().isoformat()
        count = 0
        for row in self._shortterm_orders(1000):
            if not str(row.get("ts", "")).startswith(today):
                continue
            if not self._counts_toward_daily_trade_limits(row):
                continue
            action = str(row.get("action", "")).upper()
            if action not in {"BUY", "SELL"}:
                continue
            count += 1
        return count

    def _consecutive_stop_loss_count(self) -> int:
        today = datetime.now(_KST).date().isoformat()
        count = 0
        seen_stop_events: set[str] = set()
        for row in reversed(self._shortterm_orders(1000)):
            if not str(row.get("ts", "")).startswith(today):
                continue
            if str(row.get("action", "")).upper() != "SELL":
                continue
            if str(row.get("reason", "")).lower() == "stop_loss":
                event_key = self._sell_event_key(row)
                if event_key in seen_stop_events:
                    continue
                seen_stop_events.add(event_key)
                count += 1
                continue
            break
        return count

    def _stop_loss_summary_today(self, *, now: datetime | None = None, recent_minutes: int = 45) -> dict[str, Any]:
        current = (now or datetime.now(_KST)).astimezone(_KST)
        today = current.date().isoformat()
        recent_cutoff = current - timedelta(minutes=max(1, int(recent_minutes)))
        seen_stop_events: set[str] = set()
        symbols: set[str] = set()
        groups: set[str] = set()
        count = 0
        recent_count = 0
        position_groups = {
            str(pos.get("code") or "").strip().upper(): str(pos.get("group_key") or "").strip()
            for pos in self._shortterm_positions()
        }
        for row in self._shortterm_orders(1000):
            if str(row.get("action", "")).upper() != "SELL":
                continue
            if str(row.get("reason", "")).lower() != "stop_loss":
                continue
            row_ts = str(row.get("filled_at") or row.get("ts") or "")
            if not row_ts.startswith(today):
                continue
            event_key = self._sell_event_key(row)
            if event_key in seen_stop_events:
                continue
            seen_stop_events.add(event_key)
            count += 1
            code = str(row.get("code") or "").strip().upper()
            if code:
                symbols.add(code)
            group_key = str(row.get("group_key") or row.get("group") or "").strip()
            if not group_key and code:
                group_key = position_groups.get(code, "")
            groups.add(group_key or f"unknown:{code or event_key}")
            parsed_ts = None
            for fmt_value in (row.get("filled_at"), row.get("ts")):
                if not fmt_value:
                    continue
                try:
                    parsed_ts = datetime.fromisoformat(str(fmt_value).replace("Z", "+00:00"))
                    break
                except ValueError:
                    continue
            if parsed_ts is not None:
                if parsed_ts.tzinfo is None:
                    parsed_ts = parsed_ts.replace(tzinfo=_KST)
                if parsed_ts.astimezone(_KST) >= recent_cutoff:
                    recent_count += 1
        return {
            "daily_stop_loss_count": count,
            "recent_stop_loss_count": recent_count,
            "stop_loss_symbol_count": len(symbols),
            "stop_loss_group_count": len(groups),
            "recent_minutes": max(1, int(recent_minutes)),
        }

    def _sell_event_key(self, row: dict[str, Any]) -> str:
        order_no = str(row.get("order_no") or "").strip()
        if order_no:
            return f"order_no:{order_no}"
        order_id = str(row.get("order_id") or "").strip()
        if order_id:
            return f"order_id:{order_id}"
        return "|".join(
            [
                str(row.get("code") or "").strip().upper(),
                str(row.get("qty") or row.get("order_qty") or "").strip(),
                str(row.get("price") or row.get("fill_price") or row.get("submitted_price") or "").strip(),
                str(row.get("reason") or "").strip().lower(),
            ]
        )

    def _portfolio_unrealized_pnl(self, positions: list[dict[str, Any]]) -> float:
        total = 0.0
        for pos in positions:
            if pos.get("unrealized_pnl") not in (None, ""):
                total += float(pos.get("unrealized_pnl") or 0.0)
                continue
            qty = int(pos.get("qty") or 0)
            avg_price = float(pos.get("avg_price") or 0.0)
            current_price = pos.get("current_price")
            if qty > 0 and avg_price > 0 and current_price not in (None, ""):
                total += (float(current_price) - avg_price) * qty
        return round(total, 4)

    def _portfolio_negative_position_ratio(self, positions: list[dict[str, Any]]) -> float:
        if not positions:
            return 0.0
        negative = 0
        for pos in positions:
            pnl = pos.get("unrealized_pnl")
            if pnl in (None, ""):
                qty = int(pos.get("qty") or 0)
                avg_price = float(pos.get("avg_price") or 0.0)
                current_price = pos.get("current_price")
                pnl = (float(current_price) - avg_price) * qty if qty > 0 and avg_price > 0 and current_price not in (None, "") else 0.0
            if float(pnl or 0.0) < 0.0:
                negative += 1
        return round(float(negative) / float(len(positions)), 4)

    def _strategy_multiplier(self, trade_setup: str) -> float:
        normalized = str(trade_setup or "").lower()
        if normalized == "pullback":
            return 1.0
        if normalized == "breakout":
            return 0.9
        if normalized == "rebound":
            return 0.45
        return 0.0

    def _volume_heat_penalty(self, vol_ratio: float | None) -> float:
        if vol_ratio is None:
            return 1.0
        if float(vol_ratio) >= 3.5:
            return 0.5
        if float(vol_ratio) >= 2.2:
            return 0.7
        return 1.0

    def _drawdown_penalty(self, daily_realized_pnl: float) -> float:
        limit = abs(float(self.risk_service.config.daily_loss_limit))
        if daily_realized_pnl >= 0:
            return 1.0
        if daily_realized_pnl <= -limit:
            return 0.0
        if daily_realized_pnl <= -(limit * 0.5):
            return 0.5
        return 0.75

    def _has_pending_order(self, *, code: str, action: str) -> bool:
        return self.order_store.has_working_order(code=code, action=action)

    def _working_order_for_code_action(self, *, code: str, action: str) -> dict[str, Any] | None:
        target_code = str(code or "").strip().upper()
        target_action = str(action or "").strip().upper()
        for row in reversed(self.order_store.list_pending(1000)):
            row_code = str(row.get("code") or "").strip().upper()
            if row_code.startswith("A") and len(row_code) >= 7:
                row_code = row_code[1:]
            if row_code[-6:] != target_code[-6:]:
                continue
            if str(row.get("action") or "").strip().upper() != target_action:
                continue
            return dict(row)
        return None

    def _parse_order_timestamp(self, value: Any) -> datetime | None:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=_KST)
        return parsed.astimezone(_KST)

    def _stale_sell_reprice_attempt_count(self, *, row: dict[str, Any], pos: dict[str, Any]) -> int:
        for value in (
            pos.get("exit_reprice_attempt_count"),
            row.get("stale_sell_reprice_attempts"),
            row.get("exit_reprice_attempt_count"),
        ):
            try:
                if value not in (None, ""):
                    return max(0, int(value))
            except (TypeError, ValueError):
                continue
        return 0

    def _stale_sell_reprice_candidate(
        self,
        *,
        row: dict[str, Any],
        pos: dict[str, Any],
        current_price: float,
        now: datetime,
    ) -> dict[str, Any] | None:
        reason = str(row.get("reason") or pos.get("exit_reprice_reason") or "").strip().lower()
        if reason not in _SELL_REPRICE_REASONS:
            return None
        if bool(row.get("cancel_requested")):
            return None
        order_no = str(row.get("order_no") or "").strip()
        if not order_no:
            return None
        submitted = row.get("submitted_price", row.get("price"))
        try:
            submitted_price = float(submitted or 0.0)
        except (TypeError, ValueError):
            return None
        if submitted_price <= 0:
            return None
        if float(current_price) >= submitted_price:
            return None
        created_at = self._parse_order_timestamp(row.get("ts")) or self._parse_order_timestamp(row.get("updated_at"))
        if created_at is None:
            return None
        age_sec = max(0.0, (now.astimezone(_KST) - created_at).total_seconds())
        if age_sec < float(self.config.stale_sell_reprice_after_sec):
            return None
        attempt_count = self._stale_sell_reprice_attempt_count(row=row, pos=pos)
        if attempt_count >= int(self.config.stale_sell_reprice_max_attempts):
            return None
        qty = int(abs(float(row.get("remaining_qty") or row.get("order_qty") or row.get("qty") or pos.get("sellable_qty") or pos.get("qty") or 0)))
        sellable_qty = int(pos.get("sellable_qty") or pos.get("qty") or qty)
        qty = max(0, min(qty, sellable_qty, int(pos.get("qty") or qty)))
        if qty <= 0:
            return None
        return {
            "reason": reason,
            "order_no": order_no,
            "submitted_price": submitted_price,
            "age_sec": int(age_sec),
            "attempt_count": attempt_count,
            "qty": qty,
        }

    def _request_stale_sell_reprice_cancel(
        self,
        *,
        actions: list[dict[str, Any]],
        row: dict[str, Any],
        pos: dict[str, Any],
        current_price: float,
        now: datetime,
    ) -> bool:
        candidate = self._stale_sell_reprice_candidate(row=row, pos=pos, current_price=current_price, now=now)
        if candidate is None:
            return False
        code = str(pos.get("code") or row.get("code") or "").upper()
        attempt = int(candidate["attempt_count"]) + 1
        cancel = self.broker.cancel_order(
            code=code,
            qty=int(candidate["qty"]),
            side="SELL",
            order_no=str(candidate["order_no"]),
        )
        cancel_reason = f"stale_{candidate['reason']}_sell_reprice"
        if cancel.ok or cancel.fill_pending:
            self.order_store.mark_cancel_requested(
                order_no=str(candidate["order_no"]),
                code=code,
                action="SELL",
                cancel_order_id=cancel.order_id,
                reason=cancel_reason,
                metadata={
                    "current_price": float(current_price),
                    "submitted_price": float(candidate["submitted_price"]),
                    "age_sec": int(candidate["age_sec"]),
                    "attempt": attempt,
                    "cancel_status": cancel.status,
                    "cancel_metadata": cancel.metadata or {},
                },
            )
            self.position_service.mark_exit_reprice_pending(
                code=code,
                reason=str(candidate["reason"]),
                qty=int(candidate["qty"]),
                original_order_no=str(candidate["order_no"]),
                attempt_count=attempt,
            )
            if str(candidate["reason"]) != "under_minimum_partial_fill_cleanup":
                pause_reason = "working_sell_orders_pending_reprice"
                self._save_state(
                    new_buys_paused=True,
                    sell_only=True,
                    new_buys_paused_reason=pause_reason,
                    sell_only_reason=pause_reason,
                    new_buys_paused_updated_at=now.astimezone(_KST).isoformat(timespec="seconds"),
                    new_buys_paused_updated_by="stale_sell_reprice",
                )
            actions.append(
                {
                    "code": code,
                    "name": str(pos.get("name") or row.get("name") or ""),
                    "action": "SELL_REPRICE_CANCEL_SUBMITTED",
                    "reason": cancel_reason,
                    "trigger_reason": str(candidate["reason"]),
                    "price": float(current_price),
                    "submitted_price": float(candidate["submitted_price"]),
                    "qty": int(candidate["qty"]),
                    "order_no": str(candidate["order_no"]),
                    "cancel_order_id": cancel.order_id,
                    "status": cancel.status,
                    "ok": True,
                    "fill_pending": bool(cancel.fill_pending),
                    "reprice_after_cancel": True,
                    "attempt": attempt,
                    "age_sec": int(candidate["age_sec"]),
                }
            )
            return True
        actions.append(
            {
                "code": code,
                "name": str(pos.get("name") or row.get("name") or ""),
                "action": "SELL_REPRICE_CANCEL_REJECTED",
                "reason": cancel_reason,
                "trigger_reason": str(candidate["reason"]),
                "price": float(current_price),
                "submitted_price": float(candidate["submitted_price"]),
                "qty": int(candidate["qty"]),
                "order_no": str(candidate["order_no"]),
                "status": cancel.status,
                "message": cancel.reason,
                "ok": False,
                "attempt": attempt,
            }
        )
        return True

    def _active_gateway_intent_block(self, order: OrderResult) -> dict[str, Any] | None:
        if str(order.status or "").upper() != "LIVE_SUBMIT_BLOCKED":
            return None
        metadata = order.metadata if isinstance(order.metadata, dict) else {}
        blockers = [
            str(blocker).strip()
            for blocker in list(metadata.get("blockers") or [])
            if str(blocker).strip()
        ]
        joined = " ".join([str(order.reason or "").strip(), *blockers]).lower()
        if _ACTIVE_GATEWAY_INTENT_BLOCK_TEXT not in joined:
            return None
        return {
            "active_idempotency_key": str(metadata.get("active_idempotency_key") or "").strip() or None,
            "active_status": str(metadata.get("active_status") or "").strip().upper() or None,
            "request_id": str(metadata.get("request_id") or metadata.get("request_name") or "").strip() or None,
            "retry_after_sec": int(_SELL_INTENT_RETRY_SUPPRESSION_SEC),
        }

    def _recent_sell_intent_block(self, *, code: str) -> dict[str, Any] | None:
        cutoff = datetime.now(_KST) - timedelta(seconds=_SELL_INTENT_RETRY_SUPPRESSION_SEC)
        target_code = str(code or "").upper()
        for row in reversed(self.order_store.list_recent(400)):
            if str(row.get("code") or "").upper() != target_code:
                continue
            if str(row.get("action") or "").upper() != "SELL":
                continue
            if str(row.get("status") or "").upper() != "LIVE_SUBMIT_BLOCKED":
                continue
            metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
            blockers = [
                str(blocker).strip().lower()
                for blocker in list(metadata.get("blockers") or [])
                if str(blocker).strip()
            ]
            if not any(_ACTIVE_GATEWAY_INTENT_BLOCK_TEXT in blocker for blocker in blockers):
                continue
            blocked_at = self._parse_order_timestamp(row.get("ts"))
            if blocked_at is None or blocked_at < cutoff:
                return None
            return {
                "blocked_at": blocked_at.isoformat(timespec="seconds"),
                "exit_reason": str(row.get("reason") or "").strip() or None,
                "active_idempotency_key": str(metadata.get("active_idempotency_key") or "").strip() or None,
                "active_status": str(metadata.get("active_status") or "").strip().upper() or None,
                "request_id": str(metadata.get("request_id") or metadata.get("request_name") or "").strip() or None,
                "retry_after_sec": int(_SELL_INTENT_RETRY_SUPPRESSION_SEC),
            }
        return None

    def _record_order(
        self,
        *,
        action: str,
        code: str,
        name: str | None,
        qty: int,
        price: float,
        reason: str,
        realized_pnl: float,
        order: OrderResult,
        strategy_context: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "action": action,
            "strategy_scope": "shortterm",
            "code": code,
            "price": price,
            "qty": qty,
            "reason": reason,
            "realized_pnl": realized_pnl,
            "status": order.status,
            "broker_mode": self.broker.mode,
            "order_id": order.order_id,
            "fill_pending": order.fill_pending,
        }
        if name:
            payload["name"] = name
        if order.submitted_price is not None:
            payload["submitted_price"] = order.submitted_price
        if order.broker_response_code is not None:
            payload["broker_response_code"] = order.broker_response_code
        if order.metadata is not None:
            payload["metadata"] = order.metadata
        metadata = order.metadata if isinstance(order.metadata, dict) else {}
        broker_account_no = str(metadata.get("account_no") or "").strip()
        raw_order_qty = metadata.get("order_qty")
        identity_errors: list[str] = []
        try:
            broker_order_qty_number = float(raw_order_qty)
        except (TypeError, ValueError):
            broker_order_qty_number = 0.0
        identity_fields_valid = (
            math.isfinite(broker_order_qty_number)
            and broker_order_qty_number > 0.0
            and broker_order_qty_number.is_integer()
            and int(broker_order_qty_number) == int(qty)
            and broker_account_no.isdigit()
            and len(broker_account_no) >= 8
        )
        requires_exact_identity = (
            str(self.broker.mode or "").strip().lower() == "real"
            and (
                bool(order.fill_pending)
                or str(order.status or "").strip().upper()
                in {"ACCEPTED", "SUBMITTED", "SUBMITTING", "RECONCILIATION_REQUIRED"}
            )
        )
        if identity_fields_valid:
            try:
                payload.update(
                    exact_live_order_identity(
                        account_no=broker_account_no,
                        order_qty=int(broker_order_qty_number),
                        order_no=broker_payload_order_no(
                            metadata,
                            fallback=order.order_id,
                        ),
                    )
                )
            except ValueError as exc:
                identity_errors.append(str(exc))
        elif requires_exact_identity:
            identity_errors.append(
                "submitted real order is missing exact account/quantity identity"
            )
        if requires_exact_identity and identity_errors:
            payload["status"] = "RECONCILIATION_REQUIRED"
            payload["fill_pending"] = True
            identity_metadata = dict(metadata)
            identity_metadata["identity_error"] = "; ".join(identity_errors)
            payload["metadata"] = identity_metadata
        if strategy_context:
            for key in (
                "group_key",
                "stop_loss",
                "target_1",
                "target_2",
                "partial_taken",
                "atr",
                "trade_setup",
                "highest_price",
                "preclose_entry",
                "entry_reason",
                "preclose_decision_id",
                "preclose_rank",
                "snapshot_scanned_at",
                "preclose_price_at",
                "position_avg_price",
                "cost_basis_price",
                "existing_position_top_up",
                "existing_position_notional",
                "minimum_position_notional",
                "target_position_notional_after_buy",
                "entry_staging_policy",
                "entry_staging_session",
                "entry_stage",
                "entry_target_qty",
                "entry_initial_qty",
                "entry_target_notional_krw",
                "entry_stage_confirmed",
                "entry_stage_confirmed_qty",
                "entry_stage_order_no",
                "exit_reprice_mode",
                "exit_reprice_hoga",
                "exit_reprice_original_order_no",
            ):
                if key in strategy_context:
                    payload[key] = strategy_context.get(key)
        self.order_store.add(payload)

    def _is_preclose_window(self, now: datetime | None) -> bool:
        current = now or datetime.now(_KST)
        start = current.replace(
            hour=int(self.config.preclose_entry_start_hour),
            minute=int(self.config.preclose_entry_start_minute),
            second=0,
            microsecond=0,
        )
        end = current.replace(
            hour=int(self.config.preclose_entry_end_hour),
            minute=int(self.config.preclose_entry_end_minute),
            second=0,
            microsecond=0,
        )
        return start <= current <= end

    def _is_pullback_preclose_candidate(self, *, candidate: Any, current_price: float, now: datetime | None) -> bool:
        if not bool(getattr(candidate, "preclose_entry_ready", False)):
            return False
        if str(getattr(candidate, "trade_setup", "") or "").lower() != "pullback":
            return False
        if not self._is_preclose_window(now):
            return False
        entry_min = getattr(candidate, "entry_min", None)
        stop_loss = getattr(candidate, "stop_loss", None)
        if entry_min is None or stop_loss is None:
            return False
        if float(current_price) > float(entry_min) * 1.01:
            return False
        if float(current_price) <= float(stop_loss) * 1.02:
            return False
        return True

    def _intraday_trailing_phase(self, now: datetime | None) -> str:
        current = now or datetime.now(_KST)
        opening_end = current.replace(
            hour=int(self.config.opening_trailing_phase_end_hour),
            minute=int(self.config.opening_trailing_phase_end_minute),
            second=0,
            microsecond=0,
        )
        close_start = current.replace(
            hour=int(self.config.close_trailing_phase_start_hour),
            minute=int(self.config.close_trailing_phase_start_minute),
            second=0,
            microsecond=0,
        )
        if current < opening_end:
            return "open"
        if current >= close_start:
            return "close"
        return "regular"

    def _trailing_stop_width_pct(self, *, atr_pct: float | None, now: datetime | None) -> float:
        atr_base = float(atr_pct or 0.0) * float(self.config.trailing_atr_multiplier)
        width = max(float(self.config.trailing_stop_min_pct), min(float(self.config.trailing_stop_max_pct), atr_base or 1.8))
        phase = self._intraday_trailing_phase(now)
        if phase == "open":
            return round(width * 1.15, 4)
        if phase == "close":
            return round(width * 0.85, 4)
        return round(width, 4)

    def _dynamic_stop_price(self, *, pos: dict[str, Any], now: datetime | None) -> float | None:
        stop_candidates: list[float] = []
        stop_loss = pos.get("stop_loss")
        avg_price = float(pos.get("avg_price") or 0.0)
        highest_price = float(pos.get("highest_price") or 0.0)
        if stop_loss is not None:
            stop_candidates.append(float(stop_loss))
        if bool(pos.get("partial_taken")) and avg_price > 0:
            stop_candidates.append(avg_price)
            if highest_price > 0:
                width_pct = self._trailing_stop_width_pct(atr_pct=pos.get("atr"), now=now)
                trailing_price = highest_price * (1.0 - (width_pct / 100.0))
                stop_candidates.append(trailing_price)
        if not stop_candidates:
            return None
        return max(stop_candidates)

    def _existing_position_top_up_context(
        self,
        *,
        position: dict[str, Any] | None,
        current_price: float,
        minimum_order_notional: float | None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if not isinstance(position, dict) or not position:
            return {"has_position": False, "allowed": False}
        minimum_notional = max(0.0, float(minimum_order_notional or 0.0))
        qty = int(position.get("qty") or 0)
        current_notional = max(0.0, float(qty) * float(current_price or 0.0))
        base = {
            "has_position": True,
            "allowed": False,
            "minimum_position_notional": round(minimum_notional, 4),
            "existing_position_notional": round(current_notional, 4),
            "existing_position_qty": qty,
        }
        if bool(position.get("partial_fill_cleanup_required")) or bool(position.get("partial_fill_below_minimum_notional")):
            return {**base, "reason": "Under-minimum partial fill cleanup is required before adding."}
        staging_policy = str(position.get("entry_staging_policy") or "").strip()
        if staging_policy == _SEQUENTIAL_ENTRY_POLICY:
            current = now or datetime.now(_KST)
            if current.tzinfo is None:
                current = current.replace(tzinfo=_KST)
            staging_session = str(position.get("entry_staging_session") or "").strip()
            try:
                entry_stage = int(position.get("entry_stage") or 0)
                target_qty = int(position.get("entry_target_qty") or 0)
                initial_qty = int(position.get("entry_initial_qty") or 0)
                confirmed_qty = int(position.get("entry_stage_confirmed_qty") or 0)
            except (TypeError, ValueError):
                entry_stage = 0
                target_qty = 0
                initial_qty = 0
                confirmed_qty = 0
            if (
                str(position.get("strategy_scope") or "").strip().lower() != "shortterm"
                or bool(position.get("partial_taken"))
                or entry_stage != 1
                or staging_session != current.astimezone(_KST).date().isoformat()
                or initial_qty <= 0
                or position.get("entry_stage_confirmed") is not True
                or confirmed_qty < initial_qty
                or not str(position.get("entry_stage_order_no") or "").strip()
                or qty != initial_qty
                or target_qty <= qty
            ):
                return {**base, "reason": "Position already exists for this symbol."}
            return {
                **base,
                "allowed": True,
                "reason": "sequential_entry_second_tranche",
                "top_up_kind": "sequential_entry",
                "entry_staging_policy": staging_policy,
                "entry_staging_session": staging_session,
                "entry_stage": entry_stage,
                "entry_target_qty": target_qty,
                "entry_initial_qty": initial_qty,
                "entry_target_notional_krw": float(position.get("entry_target_notional_krw") or 0.0),
                "entry_stage_confirmed": True,
                "entry_stage_confirmed_qty": confirmed_qty,
                "entry_stage_order_no": str(position.get("entry_stage_order_no") or "").strip(),
                "entry_remaining_qty": target_qty - qty,
            }
        if minimum_notional <= 0.0 or qty <= 0 or float(current_price or 0.0) <= 0.0:
            return {**base, "reason": "Position already exists for this symbol."}
        if current_notional >= minimum_notional:
            return {**base, "reason": "Position already exists for this symbol."}
        needed_qty = int(math.ceil((minimum_notional - current_notional) / float(current_price)))
        if needed_qty <= 0:
            return {**base, "reason": "Position already exists for this symbol."}
        return {
            **base,
            "allowed": True,
            "reason": "minimum_position_notional_top_up",
            "top_up_kind": "minimum_position_notional",
            "minimum_position_top_up_qty": needed_qty,
            "target_position_notional_after_buy": round((float(qty) + float(needed_qty)) * float(current_price), 4),
        }

    def _symbol_buy_limit_for_top_up(self, top_up_context: dict[str, Any]) -> int:
        configured_limit = int(self.config.max_buys_per_symbol_per_day)
        if bool(
            top_up_context.get("allowed")
            and top_up_context.get("top_up_kind") == "sequential_entry"
        ):
            return max(
                configured_limit,
                _SEQUENTIAL_ENTRY_MAX_BUYS_PER_SYMBOL_SESSION,
            )
        return configured_limit

    def set_mode(self, mode: str) -> None:
        self.broker.set_mode(self._normalize_mode(mode))
        self._save_state()

    def set_engine_state(self, state: str, **extra: Any) -> None:
        self._engine_state = str(state or "STOPPED").upper()
        self._save_state(**extra)

    def start(self, mode: str = "paper") -> None:
        self.broker.set_mode(self._normalize_mode(mode))
        self.set_engine_state("INIT_DATA_LOADING")

    def stop(self) -> None:
        self.set_engine_state("STOPPED")

    def engine_state(self) -> str:
        return self._engine_state

    def is_active(self) -> bool:
        return self._engine_state in _ACTIVE_ENGINE_STATES

    def cancel_working_live_orders(
        self,
        *,
        reason: str = "operator_cancel",
        code: str | None = None,
        side: str | None = None,
    ) -> list[dict[str, Any]]:
        target_code = str(code or "").strip().upper()
        target_side = str(side or "").strip().upper()
        actions: list[dict[str, Any]] = []
        for row in self.order_store.list_pending(500):
            broker_mode = str(row.get("broker_mode") or self.broker.mode or "").lower()
            if broker_mode != "real":
                continue
            row_code = str(row.get("code") or "").strip().upper()
            action = str(row.get("action") or "").strip().upper()
            if target_code and row_code != target_code:
                continue
            if target_side and action != target_side:
                continue
            if action not in {"BUY", "SELL"}:
                actions.append(
                    {
                        "code": row_code,
                        "action": "CANCEL_SKIPPED",
                        "reason": "unsupported_order_action",
                        "order_action": action,
                        "ok": False,
                    }
                )
                continue
            if bool(row.get("cancel_requested")):
                actions.append(
                    {
                        "code": row_code,
                        "action": "CANCEL_ALREADY_REQUESTED",
                        "reason": "cancel_already_requested",
                        "order_no": row.get("order_no"),
                        "ok": True,
                    }
                )
                continue
            order_no = str(row.get("order_no") or "").strip()
            if not order_no:
                actions.append(
                    {
                        "code": row_code,
                        "action": "CANCEL_SKIPPED",
                        "reason": "missing_original_order_no",
                        "ok": False,
                    }
                )
                continue
            qty = int(abs(float(row.get("remaining_qty") or row.get("qty") or row.get("order_qty") or 0)))
            if qty <= 0:
                actions.append(
                    {
                        "code": row_code,
                        "action": "CANCEL_SKIPPED",
                        "reason": "remaining_qty_unavailable",
                        "order_no": order_no,
                        "ok": False,
                    }
                )
                continue
            cancel = self.broker.cancel_order(code=row_code, qty=qty, side=action, order_no=order_no)
            if not cancel.ok:
                cancel_status = str(cancel.status or "").strip().upper()
                if cancel_status in _TERMINAL_CANCEL_STATUSES:
                    reconciliation_source = None
                    if isinstance(cancel.metadata, dict):
                        reconciliation_source = cancel.metadata.get("reconciliation_source")
                    actions.append(
                        {
                            "code": row_code,
                            "action": "CANCEL_TERMINAL",
                            "reason": cancel.reason or "cancel_terminal_reconciled",
                            "status": cancel_status,
                            "order_no": order_no,
                            "cancel_order_id": cancel.order_id,
                            "reconciliation_source": reconciliation_source,
                            "ok": True,
                        }
                    )
                    continue
                actions.append(
                    {
                        "code": row_code,
                        "action": "CANCEL_REJECTED",
                        "reason": cancel.reason or "cancel_order_failed",
                        "order_no": order_no,
                        "ok": False,
                    }
                )
                continue
            marked = self.order_store.mark_cancel_requested(
                order_no=order_no,
                code=row_code,
                action=action,
                cancel_order_id=cancel.order_id,
                reason=reason,
                metadata=cancel.metadata,
            )
            actions.append(
                {
                    "code": row_code,
                    "action": "CANCEL_SUBMITTED",
                    "reason": reason,
                    "order_no": order_no,
                    "cancel_order_id": cancel.order_id,
                    "marked": marked,
                    "ok": True,
                }
            )
        return actions

    def evaluate_and_buy(
        self,
        *,
        candidate: Any,
        available_cash: float,
        current_price: float,
        current_group_count: int,
        account_equity: float | None = None,
        snapshot_age_minutes: float | None = None,
        actionable_candidates_count: int = 0,
        top_candidate_score: float | None = None,
        now: datetime | None = None,
        capital_deployment_profile: str = "current_safe",
        minimum_order_notional: float | None = None,
        max_order_qty: int | None = None,
        max_order_value: float | None = None,
        pilot_arm_nonce: str | None = None,
        ctx_enabled: bool | None = None,
        ctx_entry_allowed: bool | None = None,
        strategy_planning_capital: float | None = None,
        strategy_deployed_capital: float | None = None,
        strategy_remaining_capital: float | None = None,
        strategy_remaining_stop_floor: float | None = None,
    ) -> dict[str, Any]:
        is_preclose_entry = self._is_pullback_preclose_candidate(candidate=candidate, current_price=float(current_price), now=now)
        if self._engine_state not in _ACTIVE_ENGINE_STATES:
            return {"ok": False, "reason": "Autotrade engine is not active."}
        if self._has_any_working_buy_order():
            return {"ok": False, "reason": "A submitted buy order is still working for the account."}
        strategy_capital_values = (
            strategy_planning_capital,
            strategy_deployed_capital,
            strategy_remaining_capital,
            strategy_remaining_stop_floor,
        )
        strategy_capital_policy: dict[str, Any] | None = None
        if any(value is not None for value in strategy_capital_values):
            errors: list[str] = []
            try:
                planning_capital = float(strategy_planning_capital)
                deployed_capital = float(strategy_deployed_capital)
                remaining_capital = float(strategy_remaining_capital)
                stop_floor = float(strategy_remaining_stop_floor)
            except (TypeError, ValueError):
                planning_capital = deployed_capital = remaining_capital = stop_floor = 0.0
                errors.append("fixed strategy capital values must all be numeric")
            if not all(
                math.isfinite(value)
                for value in (
                    planning_capital,
                    deployed_capital,
                    remaining_capital,
                    stop_floor,
                )
            ):
                errors.append("fixed strategy capital values must all be finite")
            if planning_capital <= 0.0:
                errors.append("strategy planning capital must be positive")
            if deployed_capital < 0.0 or remaining_capital < 0.0 or stop_floor < 0.0:
                errors.append("strategy deployed, remaining, and stop-floor values must be non-negative")
            if stop_floor >= planning_capital:
                errors.append("strategy remaining stop floor must be below planning capital")
            expected_remaining = max(0.0, planning_capital - deployed_capital)
            if abs(expected_remaining - remaining_capital) > 1.0:
                errors.append("strategy remaining capital does not match planning minus deployed capital")
            if account_equity is None or abs(float(account_equity) - planning_capital) > 1.0:
                errors.append("strategy equity must match fixed planning capital")
            strategy_capital_policy = {
                "policy_version": "fixed-strategy-capital-v1",
                "strategy_planning_capital_krw": round(planning_capital, 4),
                "strategy_deployed_capital_krw": round(deployed_capital, 4),
                "strategy_remaining_capital_krw": round(remaining_capital, 4),
                "stop_new_buys_at_or_below_krw": round(stop_floor, 4),
                "errors": errors,
            }
            if errors:
                return {
                    "ok": False,
                    "reason": "Fixed strategy capital policy is invalid.",
                    "blockers": list(errors),
                    "strategy_capital_policy": strategy_capital_policy,
                }
            if remaining_capital <= stop_floor:
                return {
                    "ok": False,
                    "reason": "Strategy remaining capital is at or below the new-BUY stop floor.",
                    "blockers": ["strategy_remaining_capital_at_or_below_stop_floor"],
                    "strategy_capital_policy": strategy_capital_policy,
                }
            available_cash = min(float(available_cash), remaining_capital)
            account_equity = planning_capital
        existing_position = self.position_service.get_position(candidate.code)
        top_up_context = self._existing_position_top_up_context(
            position=existing_position,
            current_price=float(current_price),
            minimum_order_notional=minimum_order_notional,
            now=now,
        )
        existing_top_up_allowed = bool(top_up_context.get("allowed"))
        staged_top_up_allowed = bool(
            existing_top_up_allowed
            and top_up_context.get("top_up_kind") == "sequential_entry"
        )
        if existing_position is not None and not existing_top_up_allowed:
            return {"ok": False, "reason": str(top_up_context.get("reason") or "Position already exists for this symbol.")}
        if self._has_pending_order(code=candidate.code, action="BUY"):
            return {"ok": False, "reason": "A submitted buy order is already pending for this symbol."}
        symbol_buy_limit = self._symbol_buy_limit_for_top_up(top_up_context)
        if self._buy_count_today(code=candidate.code) >= symbol_buy_limit:
            return {"ok": False, "reason": "Daily buy limit already reached for this symbol."}
        if not in_entry_range(current_price=current_price, entry_min=candidate.entry_min, entry_max=candidate.entry_max) and not is_preclose_entry:
            return {"ok": False, "reason": "Current price is outside the entry range."}
        if candidate.target_1 is not None and current_price >= float(candidate.target_1) * 0.99:
            return {"ok": False, "reason": "Price is too close to the first target."}

        daily_pnl = self.order_store.realized_pnl_today()
        positions = self._shortterm_positions()
        portfolio_unrealized_pnl = self._portfolio_unrealized_pnl(positions)
        negative_position_ratio = self._portfolio_negative_position_ratio(positions)
        current_open_positions = len(positions) + self._reserved_new_position_buy_slots(
            positions=positions
        )
        preflight_open_positions = max(0, current_open_positions - 1) if existing_top_up_allowed else current_open_positions
        preflight_group_count = max(0, int(current_group_count) - 1) if existing_top_up_allowed else int(current_group_count)
        equity_base = max(float(account_equity or available_cash), float(available_cash), float(current_price))
        if strategy_capital_policy is not None:
            current_investment_ratio = max(
                0.0,
                min(
                    1.0,
                    float(
                        strategy_capital_policy["strategy_deployed_capital_krw"]
                    )
                    / equity_base,
                ),
            )
        else:
            current_investment_ratio = 0.0 if equity_base <= 0 else max(
                0.0,
                min(1.0, (equity_base - float(available_cash)) / equity_base),
            )
        consecutive_stop_losses = self._consecutive_stop_loss_count()
        stop_loss_summary = self._stop_loss_summary_today(now=now)
        capital_profile = self.risk_service.build_capital_profile(
            account_equity=float(account_equity or available_cash),
            available_cash=float(available_cash),
            current_price=float(current_price),
        )
        preflight = self.risk_service.build_buy_preflight(
            daily_realized_pnl=daily_pnl,
            current_group_count=preflight_group_count,
            current_open_positions=preflight_open_positions,
            today_buy_count_total=self._buy_count_today_total(),
            today_trade_count_total=self._trade_count_today_total(),
            today_symbol_buy_count=self._buy_count_today(code=candidate.code),
            max_buys_per_symbol_per_day=symbol_buy_limit,
            consecutive_stop_losses=consecutive_stop_losses,
            daily_stop_loss_count=int(stop_loss_summary.get("daily_stop_loss_count") or 0),
            recent_stop_loss_count=int(stop_loss_summary.get("recent_stop_loss_count") or 0),
            stop_loss_symbol_count=int(stop_loss_summary.get("stop_loss_symbol_count") or 0),
            stop_loss_group_count=int(stop_loss_summary.get("stop_loss_group_count") or 0),
            daily_unrealized_pnl=portfolio_unrealized_pnl,
            actionable_candidates_count=actionable_candidates_count,
            top_candidate_score=top_candidate_score,
            current_price=float(current_price),
            available_cash=float(available_cash),
            account_equity=float(account_equity or available_cash),
            stop_loss=getattr(candidate, "stop_loss", None),
            target_1=getattr(candidate, "target_1", None),
            risk_reward_1=getattr(candidate, "risk_reward_1", None),
            suggested_position_pct=getattr(candidate, "suggested_position_pct", None),
            snapshot_age_minutes=snapshot_age_minutes,
            has_position=False,
            has_pending_buy=False,
            trade_setup=getattr(candidate, "trade_setup", None),
            market_risk_off_score=getattr(candidate, "market_risk_off_score", None),
            group_breadth_weakness_score=getattr(candidate, "group_breadth_weakness_score", None),
            context_weakening_score=getattr(candidate, "context_weakening_score", None),
            now=now,
            capital_deployment_profile=capital_deployment_profile,
        )
        if strategy_capital_policy is not None:
            preflight["strategy_capital_policy"] = strategy_capital_policy
        if not preflight.get("ok"):
            blockers = list(preflight.get("blockers") or [])
            return {
                "ok": False,
                "reason": blockers[0] if blockers else "Risk checks blocked a new entry.",
                "blockers": blockers,
                "preflight": preflight,
                "loss_reassessment": preflight.get("loss_reassessment"),
                "stop_loss_summary": stop_loss_summary,
                "negative_position_ratio": negative_position_ratio,
            }
        regime_info = preflight.get("market_regime") if isinstance(preflight.get("market_regime"), dict) else {}
        loss_reassessment = preflight.get("loss_reassessment") if isinstance(preflight.get("loss_reassessment"), dict) else {}
        loss_position_scale = float(loss_reassessment.get("position_scale") or 1.0)
        runtime_allocation_active = bool(
            self.risk_service.config.runtime_allocation_active
        )
        daily_buy_cap_krw = max(
            0.0,
            float(
                self.risk_service.config.runtime_total_daily_new_buy_cap_krw
                if runtime_allocation_active
                else regime_info.get("daily_new_buy_cap_krw") or 0.0
            ),
        )
        budget_limits = shared_buy_budget_limits(
            self.order_store.list_recent_sessions(20),
            daily_cap_krw=daily_buy_cap_krw,
            rolling_5_session_cap_krw=(
                self.risk_service.config.runtime_rolling_5_session_buy_cap_krw
                if runtime_allocation_active
                else None
            ),
            rolling_20_session_cap_krw=(
                self.risk_service.config.runtime_rolling_20_session_buy_cap_krw
                if runtime_allocation_active
                else None
            ),
            now=now,
            strategy_scope="shortterm" if runtime_allocation_active else None,
            strategy_share_ratio=(
                self.risk_service.config.runtime_shortterm_share_ratio
                if runtime_allocation_active
                else None
            ),
        )
        daily_period = dict(
            budget_limits.get("periods", {}).get("daily") or {}
        )
        committed_buy_notional_krw = float(
            daily_period.get(
                "lane_committed_krw"
                if runtime_allocation_active
                else "total_committed_krw"
            )
            or 0.0
        )
        remaining_daily_buy_budget_krw = float(
            budget_limits.get("effective_remaining_krw") or 0.0
        )
        daily_buy_budget = {
            **budget_limits,
            "target_krw": round(float(regime_info.get("daily_new_buy_target_krw") or 0.0), 4),
            "cap_krw": round(
                float(
                    daily_period.get("lane_cap_krw")
                    if runtime_allocation_active
                    else daily_buy_cap_krw
                ),
                4,
            ),
            "committed_krw": round(committed_buy_notional_krw, 4),
            "remaining_krw": round(remaining_daily_buy_budget_krw, 4),
            "strategy_scope": "shortterm",
        }
        preflight["daily_buy_budget"] = daily_buy_budget
        if remaining_daily_buy_budget_krw < float(current_price):
            return {
                "ok": False,
                "reason": "Shared BUY hard caps have no room for one share.",
                "preflight": preflight,
                "daily_buy_budget": daily_buy_budget,
                "loss_reassessment": loss_reassessment,
                "stop_loss_summary": stop_loss_summary,
                "negative_position_ratio": negative_position_ratio,
            }
        configured_minimum_notional = max(0.0, float(minimum_order_notional or 0.0))
        effective_minimum_order_notional = configured_minimum_notional
        effective_max_order_value = remaining_daily_buy_budget_krw
        if max_order_value is not None and float(max_order_value) > 0.0:
            effective_max_order_value = min(effective_max_order_value, float(max_order_value))

        order_plan = build_order_plan(
            available_cash=float(available_cash),
            account_equity=float(account_equity or available_cash),
            suggested_position_pct=float(getattr(candidate, "suggested_position_pct", 0.0) or 0.0),
            current_price=float(current_price),
            stop_loss=getattr(candidate, "stop_loss", None),
            atr_pct=getattr(candidate, "atr", None),
            risk_reward_1=getattr(candidate, "risk_reward_1", None),
            same_group_penalty=(preflight_group_count > 0),
            max_account_risk_pct=float(capital_profile.per_trade_risk_pct),
            cash_reserve_pct=float(capital_profile.cash_reserve_pct),
            min_stop_width_pct=float(self.risk_service.config.min_stop_width_pct),
            strategy_multiplier=self._strategy_multiplier(str(getattr(candidate, "trade_setup", "") or "")),
            volume_heat_penalty=self._volume_heat_penalty(getattr(candidate, "vol_ratio", None)),
            drawdown_penalty=self._drawdown_penalty(daily_pnl + min(0.0, portfolio_unrealized_pnl)),
            position_pct_multiplier=float(capital_profile.position_pct_multiplier) * max(0.0, min(1.0, loss_position_scale)),
            allocation_cap=float(capital_profile.position_pct_cap),
            current_investment_ratio=current_investment_ratio,
            target_investment_ratio=regime_info.get("target_investment_ratio"),
            target_position_count=regime_info.get("target_position_count"),
            current_open_positions=preflight_open_positions,
            minimum_order_notional=(
                None
                if existing_top_up_allowed and not staged_top_up_allowed
                else effective_minimum_order_notional
            ),
            max_order_qty=max_order_qty,
            max_order_value=effective_max_order_value,
        )
        order_plan = {
            **order_plan,
            "daily_buy_budget": daily_buy_budget,
            "configured_minimum_order_notional": round(configured_minimum_notional, 4),
            "effective_minimum_order_notional": round(effective_minimum_order_notional, 4),
            "strategy_capital_policy": strategy_capital_policy,
        }
        if (
            str(order_plan.get("capped_by") or "") == "minimum_notional_uplift"
            and str(loss_reassessment.get("state") or "normal") != "normal"
        ):
            order_plan = dict(order_plan)
            order_plan["qty"] = 0
            order_plan["notional"] = 0.0
            order_plan["capped_by"] = "minimum_notional_uplift_loss_reassessment"
        qty = int(order_plan["qty"])
        entry_staging_context: dict[str, Any] = {}
        if staged_top_up_allowed:
            order_plan = dict(order_plan)
            remaining_qty = int(top_up_context.get("entry_remaining_qty") or 0)
            existing_position_qty = int(top_up_context.get("existing_position_qty") or 0)
            qty = min(qty, remaining_qty)
            staged_notional = float(qty) * float(current_price)
            if qty <= 0:
                order_plan["capped_by"] = "sequential_entry_target_complete"
            elif (
                effective_minimum_order_notional > 0.0
                and staged_notional < effective_minimum_order_notional
            ):
                qty = 0
                staged_notional = 0.0
                order_plan["capped_by"] = "sequential_entry_remaining_below_minimum_notional"
            else:
                order_plan["capped_by"] = "sequential_entry_remaining_target"
            effective_target_qty = (
                existing_position_qty + qty
                if qty > 0
                else int(top_up_context.get("entry_target_qty") or 0)
            )
            order_plan.update(
                {
                    "qty": qty,
                    "notional": round(staged_notional, 4),
                    "existing_position_top_up": True,
                    "existing_position_qty": existing_position_qty,
                    "existing_position_notional": top_up_context.get("existing_position_notional"),
                    "entry_staging_policy": _SEQUENTIAL_ENTRY_POLICY,
                    "entry_staging_session": top_up_context.get("entry_staging_session"),
                    "entry_stage": 2,
                    "entry_target_qty": effective_target_qty,
                    "entry_initial_qty": int(top_up_context.get("entry_initial_qty") or 0),
                    "entry_target_notional_krw": round(
                        float(effective_target_qty) * float(current_price),
                        4,
                    ),
                    "entry_remaining_qty_before_order": remaining_qty,
                }
            )
            entry_staging_context = {
                key: order_plan.get(key)
                for key in (
                    "entry_staging_policy",
                    "entry_staging_session",
                    "entry_stage",
                    "entry_target_qty",
                    "entry_initial_qty",
                    "entry_target_notional_krw",
                )
            }
        elif existing_top_up_allowed:
            order_plan = dict(order_plan)
            needed_qty = int(top_up_context.get("minimum_position_top_up_qty") or 0)
            needed_notional = float(needed_qty) * float(current_price)
            if needed_qty <= 0:
                qty = 0
                order_plan["qty"] = 0
                order_plan["notional"] = 0.0
                order_plan["capped_by"] = "minimum_position_notional"
            elif needed_notional > remaining_daily_buy_budget_krw:
                qty = 0
                order_plan["qty"] = 0
                order_plan["notional"] = 0.0
                order_plan["capped_by"] = "shared_daily_buy_budget"
            elif int(order_plan.get("cash_qty") or 0) < needed_qty:
                qty = 0
                order_plan["qty"] = 0
                order_plan["notional"] = 0.0
                order_plan["capped_by"] = "minimum_position_notional_cash"
            elif int(order_plan.get("risk_qty") or 0) < needed_qty:
                qty = 0
                order_plan["qty"] = 0
                order_plan["notional"] = 0.0
                order_plan["capped_by"] = "minimum_position_notional_risk"
            else:
                qty = needed_qty
                order_plan["qty"] = qty
                order_plan["notional"] = round(float(qty) * float(current_price), 4)
                order_plan["capped_by"] = "minimum_position_notional_top_up"
            order_plan.update(
                {
                    "existing_position_top_up": True,
                    "existing_position_qty": int(top_up_context.get("existing_position_qty") or 0),
                    "existing_position_notional": top_up_context.get("existing_position_notional"),
                    "minimum_position_notional": top_up_context.get("minimum_position_notional"),
                    "minimum_position_top_up_qty": needed_qty,
                    "target_position_notional_after_buy": round(
                        (float(top_up_context.get("existing_position_qty") or 0) + float(qty)) * float(current_price),
                        4,
                    ),
                }
            )
        if is_preclose_entry and qty > 0 and not staged_top_up_allowed:
            original_qty_before_preclose_scale = qty
            qty = max(1, int(qty * float(self.config.preclose_entry_position_scale)))
            if effective_minimum_order_notional > 0.0:
                scaled_notional = float(qty) * float(current_price)
                if scaled_notional < effective_minimum_order_notional:
                    order_plan = dict(order_plan)
                    minimum_qty = int(order_plan.get("minimum_notional_qty") or 0)
                    if minimum_qty > 0 and int(order_plan.get("risk_qty") or 0) >= minimum_qty and int(order_plan.get("cash_qty") or 0) >= minimum_qty:
                        qty = min(original_qty_before_preclose_scale, minimum_qty)
                        order_plan["qty"] = qty
                        order_plan["notional"] = round(float(qty) * float(current_price), 4)
                        order_plan["capped_by"] = "minimum_notional_uplift_after_preclose_scale"
                    else:
                        order_plan["qty"] = 0
                        order_plan["notional"] = 0.0
                        order_plan["capped_by"] = "minimum_notional_risk" if int(order_plan.get("risk_qty") or 0) < minimum_qty else "minimum_notional_cash"
                        qty = 0
                    order_plan["computed_notional_before_minimum"] = round(scaled_notional, 4)
                    order_plan["preclose_scaled_qty"] = max(1, int(original_qty_before_preclose_scale * float(self.config.preclose_entry_position_scale)))
            order_plan = {
                **order_plan,
                "qty": qty,
                "notional": round(float(qty) * float(current_price), 4),
                "preclose_original_qty": original_qty_before_preclose_scale,
                "preclose_scaled_qty": qty,
            }
            if qty > 0 and str(order_plan.get("capped_by") or "") not in {
                "minimum_notional_uplift_after_preclose_scale",
                "minimum_notional_risk",
                "minimum_notional_cash",
            }:
                order_plan["capped_by"] = "preclose_position_scale"
        if not existing_top_up_allowed and not is_preclose_entry and qty > 1:
            entry_target_qty = qty
            initial_qty = max(
                1,
                int(math.ceil(float(entry_target_qty) * _SEQUENTIAL_ENTRY_INITIAL_SHARE)),
            )
            remaining_qty = entry_target_qty - initial_qty
            minimum_for_each = float(effective_minimum_order_notional)
            initial_notional = float(initial_qty) * float(current_price)
            remaining_notional = float(remaining_qty) * float(current_price)
            if (
                remaining_qty > 0
                and (minimum_for_each <= 0.0 or initial_notional >= minimum_for_each)
                and (minimum_for_each <= 0.0 or remaining_notional >= minimum_for_each)
            ):
                staging_now = now or datetime.now(_KST)
                if staging_now.tzinfo is None:
                    staging_now = staging_now.replace(tzinfo=_KST)
                qty = initial_qty
                entry_staging_context = {
                    "entry_staging_policy": _SEQUENTIAL_ENTRY_POLICY,
                    "entry_staging_session": staging_now.astimezone(_KST).date().isoformat(),
                    "entry_stage": 1,
                    "entry_target_qty": entry_target_qty,
                    "entry_initial_qty": initial_qty,
                    "entry_target_notional_krw": round(
                        float(entry_target_qty) * float(current_price),
                        4,
                    ),
                }
                order_plan = {
                    **order_plan,
                    **entry_staging_context,
                    "qty": qty,
                    "notional": round(float(qty) * float(current_price), 4),
                    "capped_by": "sequential_entry_initial_tranche",
                    "entry_remaining_qty_after_order": remaining_qty,
                }
        if qty <= 0:
            minimum_block_reasons = {
                "minimum_notional": "Minimum order notional is below {minimum} KRW.",
                "minimum_notional_cash": "Minimum order notional requires more spendable cash than available.",
                "minimum_notional_risk": "Minimum order notional would exceed the per-trade risk budget.",
                "minimum_position_notional_cash": "Minimum position top-up requires more spendable cash than available.",
                "minimum_position_notional_risk": "Minimum position top-up would exceed the per-trade risk budget.",
                "minimum_notional_uplift_loss_reassessment": "Minimum order notional uplift is blocked during loss reassessment.",
                "gateway_max_quantity_below_minimum_notional": "Gateway max order quantity is below the minimum order notional.",
                "gateway_max_value_below_minimum_notional": "Gateway max order value is below the minimum order notional.",
                "shared_daily_buy_budget": "Shared daily new-buy budget is below the required position top-up.",
                "sequential_entry_remaining_below_minimum_notional": "The remaining staged entry is below the minimum order notional.",
            }
            capped_by = str(order_plan.get("capped_by") or "")
            if capped_by in minimum_block_reasons:
                minimum_text = int(effective_minimum_order_notional)
                return {
                    "ok": False,
                    "reason": minimum_block_reasons[capped_by].format(minimum=minimum_text),
                    "preflight": preflight,
                    "order_plan": order_plan,
                    "loss_reassessment": loss_reassessment,
                    "stop_loss_summary": stop_loss_summary,
                    "negative_position_ratio": negative_position_ratio,
                }
            return {
                "ok": False,
                "reason": "Computed order quantity was zero.",
                "preflight": preflight,
                "order_plan": order_plan,
                "loss_reassessment": loss_reassessment,
                "stop_loss_summary": stop_loss_summary,
                "negative_position_ratio": negative_position_ratio,
            }

        sequential_stage = int(entry_staging_context.get("entry_stage") or 0)
        sequential_session = str(entry_staging_context.get("entry_staging_session") or "").strip()
        sequential_idempotency_key = ""
        if sequential_stage in {1, 2} and sequential_session:
            sequential_idempotency_key = self._sequential_entry_idempotency_key(
                code=candidate.code,
                session=sequential_session,
                stage=sequential_stage,
            )
            if self._has_sequential_entry_attempt(
                code=candidate.code,
                session=sequential_session,
                stage=sequential_stage,
            ):
                return {
                    "ok": False,
                    "reason": "This staged buy was already attempted for the session.",
                    "preflight": preflight,
                    "order_plan": order_plan,
                }

        broker_submit_kwargs: dict[str, Any] = {}
        broker_client = getattr(self.broker, "client", None)
        if isinstance(self.broker, BrokerClient) and bool(
            getattr(broker_client, "kiwoom_rest_execution_adapter", False)
            and getattr(broker_client, "kiwoom_rest_pilot", True)
        ):
            arm_nonce = str(pilot_arm_nonce or "").strip()
            stop_loss_value = getattr(candidate, "stop_loss", None)
            try:
                normalized_stop_loss = float(stop_loss_value)
            except (TypeError, ValueError):
                normalized_stop_loss = 0.0
            if not arm_nonce:
                return {
                    "ok": False,
                    "reason": "REST live pilot arm nonce is missing.",
                    "preflight": preflight,
                    "order_plan": order_plan,
                }
            if not normalized_stop_loss.is_integer() or normalized_stop_loss <= 0:
                return {
                    "ok": False,
                    "reason": "REST live pilot stop loss must be a positive whole-won price.",
                    "preflight": preflight,
                    "order_plan": order_plan,
                }
            planned_loss = (float(current_price) - normalized_stop_loss) * int(qty)
            if not float(current_price).is_integer() or not float(planned_loss).is_integer() or planned_loss < 0:
                return {
                    "ok": False,
                    "reason": "REST live pilot price and planned loss must be whole-won values.",
                    "preflight": preflight,
                    "order_plan": order_plan,
                }
            try:
                pilot_context = KiwoomRestPilotOrderContext(
                    arm_nonce=arm_nonce,
                    strategy=str(getattr(candidate, "trade_setup", "") or ""),
                    stop_loss=int(normalized_stop_loss),
                    planned_loss=int(planned_loss),
                    is_preclose=bool(is_preclose_entry),
                    is_topup=bool(existing_top_up_allowed),
                    is_reentry=self._buy_count_today(code=candidate.code) > 0,
                    ctx_enabled=ctx_enabled is True,
                    ctx_entry_allowed=ctx_entry_allowed is True,
                )
            except (TypeError, ValueError) as exc:
                return {
                    "ok": False,
                    "reason": f"REST live pilot context is invalid: {exc}",
                    "preflight": preflight,
                    "order_plan": order_plan,
                }
            broker_submit_kwargs = {
                "idempotency_key": (
                    sequential_idempotency_key
                    or f"rest-pilot-buy-{arm_nonce}"
                ),
                "pilot_context": pilot_context,
            }
        elif isinstance(self.broker, BrokerClient) and bool(
            getattr(broker_client, "kiwoom_rest_execution_adapter", False)
        ):
            preclose_decision_id = str(getattr(candidate, "preclose_decision_id", "") or "").strip()
            if sequential_idempotency_key:
                general_idempotency_key = sequential_idempotency_key
            elif is_preclose_entry and preclose_decision_id:
                general_idempotency_key = f"preclose-buy-{preclose_decision_id}-{candidate.code}"
            else:
                general_idempotency_key = (
                    f"rest-general-buy-{candidate.code}-"
                    f"{int((now or datetime.now(_KST)).timestamp() * 1000000)}"
                )
            broker_submit_kwargs = {
                "idempotency_key": general_idempotency_key,
            }
        elif isinstance(self.broker, BrokerClient) and sequential_idempotency_key:
            broker_submit_kwargs = {
                "idempotency_key": sequential_idempotency_key,
            }
        order = self.broker.place_buy(
            code=candidate.code,
            qty=qty,
            price=current_price,
            **broker_submit_kwargs,
        )
        strategy_context = {
            "group_key": getattr(candidate, "group_key", ""),
            "stop_loss": getattr(candidate, "stop_loss", None),
            "target_1": getattr(candidate, "target_1", None),
            "target_2": getattr(candidate, "target_2", None),
            "partial_taken": False,
            "atr": getattr(candidate, "atr", None),
            "trade_setup": getattr(candidate, "trade_setup", None),
            "highest_price": float(current_price),
            "preclose_entry": is_preclose_entry,
        }
        if staged_top_up_allowed and isinstance(existing_position, dict):
            for key in (
                "group_key",
                "stop_loss",
                "target_1",
                "target_2",
                "partial_taken",
                "atr",
                "trade_setup",
                "highest_price",
            ):
                if key in existing_position:
                    strategy_context[key] = existing_position.get(key)
        if is_preclose_entry:
            strategy_context.update(
                {
                    "entry_reason": "preclose_current_price_rerank",
                    "preclose_decision_id": getattr(candidate, "preclose_decision_id", None),
                    "preclose_rank": getattr(candidate, "preclose_rank", None),
                    "snapshot_scanned_at": getattr(candidate, "snapshot_scanned_at", None),
                    "preclose_price_at": getattr(candidate, "preclose_price_at", None),
                }
            )
        if existing_top_up_allowed:
            strategy_context["existing_position_top_up"] = True
            strategy_context["existing_position_notional"] = order_plan.get("existing_position_notional")
            strategy_context["minimum_position_notional"] = order_plan.get("minimum_position_notional")
            strategy_context["target_position_notional_after_buy"] = order_plan.get("target_position_notional_after_buy")
        strategy_context.update(entry_staging_context)
        if not order.ok and order.fill_pending:
            self._record_order(
                action="BUY",
                code=candidate.code,
                name=candidate.name,
                qty=qty,
                price=float(order.submitted_price or current_price),
                reason="rule_engine_buy",
                realized_pnl=0.0,
                order=order,
                strategy_context=strategy_context,
            )
            return {
                "ok": False,
                "reason": order.reason or "Buy order requires broker reconciliation.",
                "code": candidate.code,
                "name": candidate.name,
                "group_key": candidate.group_key,
                "qty": qty,
                "price": float(order.submitted_price or current_price),
                "status": order.status,
                "fill_pending": True,
                "cash_delta": 0.0,
                "preclose_entry": is_preclose_entry,
                "preflight": preflight,
                "order_plan": order_plan,
                "loss_reassessment": loss_reassessment,
                "stop_loss_summary": stop_loss_summary,
                "negative_position_ratio": negative_position_ratio,
            }
        if not order.ok:
            self._record_order(
                action="BUY",
                code=candidate.code,
                name=candidate.name,
                qty=qty,
                price=float(order.submitted_price or current_price),
                reason="rule_engine_buy",
                realized_pnl=0.0,
                order=order,
                strategy_context=strategy_context,
            )
            return {
                "ok": False,
                "reason": order.reason or "Buy order failed.",
                "code": candidate.code,
                "name": candidate.name,
                "group_key": candidate.group_key,
                "qty": qty,
                "price": float(order.submitted_price or current_price),
                "status": order.status,
                "fill_pending": False,
                "cash_delta": 0.0,
                "preclose_entry": is_preclose_entry,
                "preflight": preflight,
                "order_plan": order_plan,
                "loss_reassessment": loss_reassessment,
                "stop_loss_summary": stop_loss_summary,
                "negative_position_ratio": negative_position_ratio,
            }
        if order.fill_pending:
            self._record_order(
                action="BUY",
                code=candidate.code,
                name=candidate.name,
                qty=qty,
                price=float(order.submitted_price or current_price),
                reason="rule_engine_buy",
                realized_pnl=0.0,
                order=order,
                strategy_context=strategy_context,
            )
            return {
                "ok": True,
                "reason": "Buy order submitted to Kiwoom.",
                "code": candidate.code,
                "name": candidate.name,
                "group_key": candidate.group_key,
                "qty": qty,
                "price": float(order.submitted_price or current_price),
                "status": order.status,
                "fill_pending": True,
                "cash_delta": 0.0,
                "preclose_entry": is_preclose_entry,
                "preflight": preflight,
                "order_plan": order_plan,
                "loss_reassessment": loss_reassessment,
                "stop_loss_summary": stop_loss_summary,
                "negative_position_ratio": negative_position_ratio,
            }

        if sequential_stage in {1, 2}:
            stage_order_no = broker_payload_order_no(
                order.metadata,
                fallback=order.order_id,
            )
            if (
                str(self.broker.mode or "").strip().lower() != "real"
                or not isinstance(self.broker, BrokerClient)
            ):
                stage_order_no = stage_order_no or str(order.order_id or "").strip()
            stage_identity_exact = True
            if (
                str(self.broker.mode or "").strip().lower() == "real"
                and isinstance(self.broker, BrokerClient)
            ):
                stage_metadata = order.metadata if isinstance(order.metadata, dict) else {}
                stage_account_no = str(stage_metadata.get("account_no") or "").strip()
                try:
                    stage_order_qty = int(stage_metadata.get("order_qty") or 0)
                except (TypeError, ValueError):
                    stage_order_qty = 0
                stage_identity_exact = bool(
                    stage_account_no.isdigit()
                    and len(stage_account_no) >= 8
                    and stage_order_qty == int(qty)
                    and stage_order_no
                )
            full_stage_fill = bool(
                str(order.status or "").strip().upper() == "FILLED"
                and int(order.filled_qty or 0) == int(qty)
                and stage_order_no
                and stage_identity_exact
            )
            if not full_stage_fill:
                self._record_order(
                    action="BUY",
                    code=candidate.code,
                    name=candidate.name,
                    qty=qty,
                    price=float(order.fill_price or order.submitted_price or current_price),
                    reason="rule_engine_buy",
                    realized_pnl=0.0,
                    order=order,
                    strategy_context=strategy_context,
                )
                return {
                    "ok": False,
                    "reason": "Staged buy fill could not be confirmed exactly.",
                    "code": candidate.code,
                    "name": candidate.name,
                    "qty": int(order.filled_qty or 0),
                    "price": float(order.fill_price or order.submitted_price or current_price),
                    "status": order.status,
                    "fill_pending": False,
                    "cash_delta": 0.0,
                    "preflight": preflight,
                    "order_plan": order_plan,
                }
            strategy_context.update(
                {
                    "entry_stage_confirmed": True,
                    "entry_stage_confirmed_qty": int(order.filled_qty),
                    "entry_stage_order_no": stage_order_no,
                }
            )

        self.position_service.upsert_buy(
            code=candidate.code,
            name=candidate.name,
            group_key=candidate.group_key,
            qty=order.filled_qty,
            price=order.fill_price,
            stop_loss=candidate.stop_loss,
            target_1=candidate.target_1,
            target_2=candidate.target_2,
            atr=getattr(candidate, "atr", None),
            trade_setup=getattr(candidate, "trade_setup", None),
            strategy_scope="shortterm",
            entry_staging_policy=entry_staging_context.get("entry_staging_policy"),
            entry_staging_session=entry_staging_context.get("entry_staging_session"),
            entry_stage=entry_staging_context.get("entry_stage"),
            entry_target_qty=entry_staging_context.get("entry_target_qty"),
            entry_initial_qty=entry_staging_context.get("entry_initial_qty"),
            entry_target_notional_krw=entry_staging_context.get("entry_target_notional_krw"),
            entry_stage_confirmed=strategy_context.get("entry_stage_confirmed"),
            entry_stage_confirmed_qty=strategy_context.get("entry_stage_confirmed_qty"),
            entry_stage_order_no=strategy_context.get("entry_stage_order_no"),
        )
        self._record_order(
            action="BUY",
            code=candidate.code,
            name=candidate.name,
            qty=order.filled_qty,
            price=order.fill_price,
            reason="rule_engine_buy",
            realized_pnl=0.0,
            order=order,
            strategy_context=strategy_context,
        )
        filled_cost = float(order.fill_price) * int(order.filled_qty)
        return {
            "ok": True,
            "reason": "Buy order filled.",
            "code": candidate.code,
            "name": candidate.name,
            "group_key": candidate.group_key,
            "qty": int(order.filled_qty),
            "price": float(order.fill_price),
            "status": order.status,
            "fill_pending": False,
            "cash_delta": -filled_cost,
            "preclose_entry": is_preclose_entry,
            "preflight": preflight,
            "order_plan": order_plan,
            "loss_reassessment": loss_reassessment,
            "stop_loss_summary": stop_loss_summary,
            "negative_position_ratio": negative_position_ratio,
        }

    def monitor_and_sell(
        self,
        *,
        current_price_by_code: dict[str, float],
        price_source_by_code: dict[str, str] | None = None,
        require_live_prices: bool = False,
        enforce_live_sell_window: bool = False,
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []
        current_time = (now or datetime.now(_KST)).astimezone(_KST)
        if enforce_live_sell_window and self.broker.mode == "real":
            current_minute = current_time.hour * 60 + current_time.minute
            start_minute = (
                int(self.config.live_sell_start_hour) * 60
                + int(self.config.live_sell_start_minute)
            )
            end_minute = (
                int(self.config.live_sell_end_hour) * 60
                + int(self.config.live_sell_end_minute)
            )
            if not (start_minute <= current_minute < end_minute):
                return actions
        positions = self._shortterm_positions()
        for pos in positions:
            code = str(pos.get("code", "")).upper()
            if code not in current_price_by_code:
                actions.append(
                    {
                        "code": code,
                        "action": "SELL_SKIPPED",
                        "reason": "current_price_unavailable",
                        "message": "Current price is required before stop/target sell decisions.",
                        "ok": False,
                    }
                )
                continue
            if require_live_prices and str((price_source_by_code or {}).get(code) or "") != "live":
                actions.append(
                    {
                        "code": code,
                        "action": "SELL_SKIPPED",
                        "reason": "live_quote_required",
                        "message": "Live quote is required before real sell decisions.",
                        "ok": False,
                    }
                )
                continue
            cur = float(current_price_by_code[code])
            updated_pos = self.position_service.update_mark_price(code, cur) or pos
            qty = int(updated_pos.get("qty", 0))
            if qty <= 0:
                continue
            pending_sell = self._working_order_for_code_action(code=code, action="SELL")
            if pending_sell is not None:
                self._request_stale_sell_reprice_cancel(
                    actions=actions,
                    row=pending_sell,
                    pos=updated_pos,
                    current_price=cur,
                    now=current_time,
                )
                continue
            if bool(updated_pos.get("exit_reprice_pending_after_cancel")):
                reprice_qty = int(updated_pos.get("exit_reprice_qty") or qty)
                sellable_qty = int(updated_pos.get("sellable_qty") or qty)
                reprice_qty = max(0, min(qty, sellable_qty, reprice_qty))
                if reprice_qty <= 0:
                    actions.append(
                        {
                            "code": code,
                            "name": str(updated_pos.get("name") or ""),
                            "action": "SELL_SKIPPED",
                            "reason": "exit_reprice_not_sellable",
                            "price": cur,
                            "qty": qty,
                            "ok": False,
                        }
                    )
                    continue
                self._handle_sell_action(
                    actions=actions,
                    pos=updated_pos,
                    code=code,
                    qty=reprice_qty,
                    current_price=cur,
                    reason=str(updated_pos.get("exit_reprice_reason") or "stop_loss"),
                    label="SELL_ALL",
                    hoga=_MARKET_SELL_HOGA,
                    reprice_mode="market_after_cancel",
                )
                if actions and actions[-1].get("code") == code and actions[-1].get("action") in {"SELL_ALL", "SELL_PART"} and actions[-1].get("ok"):
                    self.position_service.clear_exit_reprice_pending(code)
                continue
            if bool(updated_pos.get("partial_fill_cleanup_required")):
                if self._has_pending_order(code=code, action="BUY"):
                    actions.append(
                        {
                            "code": code,
                            "name": str(updated_pos.get("name") or ""),
                            "action": "SELL_SKIPPED",
                            "reason": "under_minimum_partial_fill_buy_still_working",
                            "price": cur,
                            "qty": qty,
                            "ok": False,
                        }
                    )
                    continue
                sellable_qty = int(updated_pos.get("sellable_qty") or qty)
                cleanup_qty = max(0, min(qty, sellable_qty))
                if cleanup_qty <= 0:
                    actions.append(
                        {
                            "code": code,
                            "name": str(updated_pos.get("name") or ""),
                            "action": "SELL_SKIPPED",
                            "reason": "under_minimum_partial_fill_not_sellable",
                            "price": cur,
                            "qty": qty,
                            "ok": False,
                        }
                    )
                    continue
                self._handle_sell_action(
                    actions=actions,
                    pos=updated_pos,
                    code=code,
                    qty=cleanup_qty,
                    current_price=cur,
                    reason="under_minimum_partial_fill_cleanup",
                    label="SELL_ALL",
                )
                continue

            dynamic_stop = self._dynamic_stop_price(pos=updated_pos, now=now)
            avg_price = float(updated_pos.get("avg_price") or 0.0)
            target_1 = updated_pos.get("target_1")
            target_2 = updated_pos.get("target_2")
            partial_taken = bool(updated_pos.get("partial_taken", False))
            if dynamic_stop is not None:
                self.position_service.promote_stop_loss(code, dynamic_stop)
            if dynamic_stop is not None and cur <= float(dynamic_stop):
                exit_reason = "trailing_stop" if partial_taken and float(dynamic_stop) > avg_price else "break_even_stop" if partial_taken else "stop_loss"
                self._handle_sell_action(
                    actions=actions,
                    pos=updated_pos,
                    code=code,
                    qty=qty,
                    current_price=cur,
                    reason=exit_reason,
                    label="SELL_ALL",
                )
                continue

            if target_2 is not None and cur >= float(target_2):
                self._handle_sell_action(
                    actions=actions,
                    pos=updated_pos,
                    code=code,
                    qty=qty,
                    current_price=cur,
                    reason="target_2",
                    label="SELL_ALL",
                )
                continue

            if (not partial_taken) and target_1 is not None and cur >= float(target_1):
                qty_part = max(1, qty // 2)
                self._handle_sell_action(
                    actions=actions,
                    pos=updated_pos,
                    code=code,
                    qty=qty_part,
                    current_price=cur,
                    reason="target_1",
                    label="SELL_PART",
                )

        return actions

    def _handle_sell_action(
        self,
        *,
        actions: list[dict[str, Any]],
        pos: dict[str, Any],
        code: str,
        qty: int,
        current_price: float,
        reason: str,
        label: str,
        hoga: str | None = None,
        reprice_mode: str | None = None,
    ) -> None:
        avg_price = float(pos.get("avg_price") or 0.0)
        recent_intent_block = self._recent_sell_intent_block(code=code)
        if recent_intent_block is not None:
            actions.append(
                {
                    "code": code,
                    "name": str(pos.get("name") or ""),
                    "action": "SELL_SKIPPED",
                    "reason": "active_gateway_intent_pending",
                    "trigger_reason": reason,
                    "price": current_price,
                    "message": "Recent sell attempt is still blocked by an active gateway order intent. Reconcile or wait before retrying.",
                    "ok": False,
                    "retry_suppressed": True,
                    "retry_after_sec": int(recent_intent_block.get("retry_after_sec") or 0),
                    "blocked_at": recent_intent_block.get("blocked_at"),
                    "active_gateway_intent": {
                        "active_idempotency_key": recent_intent_block.get("active_idempotency_key"),
                        "active_status": recent_intent_block.get("active_status"),
                        "request_id": recent_intent_block.get("request_id"),
                    },
                }
            )
            return
        sell_context = {
            "position_avg_price": avg_price,
            "cost_basis_price": avg_price,
        }
        if reprice_mode:
            sell_context["exit_reprice_mode"] = reprice_mode
            sell_context["exit_reprice_hoga"] = hoga
            sell_context["exit_reprice_original_order_no"] = pos.get("exit_reprice_original_order_no")
        if hoga is None:
            order = self.broker.place_sell(code=code, qty=qty, price=current_price)
        else:
            order = self.broker.place_sell(code=code, qty=qty, price=current_price, hoga=hoga)
        if not order.ok and order.fill_pending:
            self._record_order(
                action="SELL",
                code=code,
                name=str(pos.get("name") or ""),
                qty=qty,
                price=float(order.submitted_price or current_price),
                reason=reason,
                realized_pnl=0.0,
                order=order,
                strategy_context=sell_context,
            )
            actions.append(
                {
                    "code": code,
                    "name": str(pos.get("name") or ""),
                    "action": label,
                    "reason": reason,
                    "price": current_price,
                    "qty": qty,
                    "status": order.status,
                    "message": order.reason,
                    "ok": False,
                    "fill_pending": True,
                    "cash_delta": 0.0,
                }
            )
            if reprice_mode:
                actions[-1]["reprice_mode"] = reprice_mode
            return
        if not order.ok:
            intent_block = self._active_gateway_intent_block(order)
            self._record_order(
                action="SELL",
                code=code,
                name=str(pos.get("name") or ""),
                qty=qty,
                price=float(order.submitted_price or current_price),
                reason=reason,
                realized_pnl=0.0,
                order=order,
                strategy_context=sell_context,
            )
            if intent_block is not None:
                actions.append(
                    {
                        "code": code,
                        "name": str(pos.get("name") or ""),
                        "action": "SELL_BLOCKED_ACTIVE_INTENT",
                        "reason": reason,
                        "price": current_price,
                        "message": "Gateway still has an active order intent for this symbol and side. Reconcile it before sending another sell.",
                        "status": order.status,
                        "ok": False,
                        "fill_pending": False,
                        "retry_after_sec": int(intent_block.get("retry_after_sec") or 0),
                        "active_gateway_intent": {
                            "active_idempotency_key": intent_block.get("active_idempotency_key"),
                            "active_status": intent_block.get("active_status"),
                            "request_id": intent_block.get("request_id"),
                        },
                    }
                )
                if reprice_mode:
                    actions[-1]["reprice_mode"] = reprice_mode
                return
            actions.append(
                {
                    "code": code,
                    "action": "SELL_REJECTED",
                    "reason": reason,
                    "price": current_price,
                    "message": order.reason,
                    "ok": False,
                }
            )
            if reprice_mode:
                actions[-1]["reprice_mode"] = reprice_mode
            return

        if order.fill_pending:
            self._record_order(
                action="SELL",
                code=code,
                name=str(pos.get("name") or ""),
                qty=qty,
                price=float(order.submitted_price or current_price),
                reason=reason,
                realized_pnl=0.0,
                order=order,
                strategy_context=sell_context,
            )
            actions.append(
                {
                    "code": code,
                    "name": str(pos.get("name") or ""),
                    "action": label,
                    "reason": reason,
                    "price": current_price,
                    "qty": qty,
                    "status": "SUBMITTED",
                    "ok": True,
                    "fill_pending": True,
                    "cash_delta": 0.0,
                }
            )
            if reprice_mode:
                actions[-1]["reprice_mode"] = reprice_mode
            return

        sold = self.position_service.reduce_or_close(code=code, qty=qty, price=current_price, reason=reason.upper())
        realized = float((sold or {}).get("realized_pnl", 0.0))
        self._record_order(
            action="SELL",
            code=code,
            name=str(pos.get("name") or ""),
            qty=qty,
            price=current_price,
            reason=reason,
            realized_pnl=realized,
            order=order,
            strategy_context=sell_context,
        )
        actions.append(
            {
                "code": code,
                "name": str(pos.get("name") or ""),
                "action": label,
                "reason": reason,
                "price": current_price,
                "qty": qty,
                "status": "FILLED",
                "ok": True,
                "fill_pending": False,
                "realized_pnl": realized,
                "cash_delta": float(current_price) * int(qty),
            }
        )
        if reprice_mode:
            actions[-1]["reprice_mode"] = reprice_mode

    def last_orders(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.order_store.list_recent(limit)

    def now_kst(self) -> str:
        return datetime.now(_KST).isoformat(timespec="seconds")
