from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import BrokerClient, OrderResult
from domains.execution.order_logic_domain import build_order_plan, in_entry_range
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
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
        initial_state = self.state_store.load()
        self._engine_state = str(initial_state.get("engine_state") or "STOPPED").upper()
        self.broker.set_mode(self._normalize_mode(str(initial_state.get("mode") or self.broker.mode or "paper")))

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

    def _buy_count_today(self, *, code: str) -> int:
        today = datetime.now(_KST).date().isoformat()
        target = str(code or "").upper()
        count = 0
        for row in self.order_store.list_recent(500):
            if not str(row.get("ts", "")).startswith(today):
                continue
            if str(row.get("code", "")).upper() != target:
                continue
            if str(row.get("action", "")).upper() != "BUY":
                continue
            if str(row.get("status", "")).upper() == "REJECTED":
                continue
            count += 1
        return count

    def _buy_count_today_total(self) -> int:
        today = datetime.now(_KST).date().isoformat()
        count = 0
        for row in self.order_store.list_recent(1000):
            if not str(row.get("ts", "")).startswith(today):
                continue
            if str(row.get("action", "")).upper() != "BUY":
                continue
            if str(row.get("status", "")).upper() == "REJECTED":
                continue
            count += 1
        return count

    def _trade_count_today_total(self) -> int:
        today = datetime.now(_KST).date().isoformat()
        count = 0
        for row in self.order_store.list_recent(1000):
            if not str(row.get("ts", "")).startswith(today):
                continue
            if str(row.get("status", "")).upper() == "REJECTED":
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
        for row in reversed(self.order_store.list_recent(1000)):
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
                "position_avg_price",
                "cost_basis_price",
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
    ) -> dict[str, Any]:
        is_preclose_entry = self._is_pullback_preclose_candidate(candidate=candidate, current_price=float(current_price), now=now)
        if self._engine_state not in _ACTIVE_ENGINE_STATES:
            return {"ok": False, "reason": "Autotrade engine is not active."}
        if self.position_service.get_position(candidate.code) is not None:
            return {"ok": False, "reason": "Position already exists for this symbol."}
        if self._has_pending_order(code=candidate.code, action="BUY"):
            return {"ok": False, "reason": "A submitted buy order is already pending for this symbol."}
        if self._buy_count_today(code=candidate.code) >= int(self.config.max_buys_per_symbol_per_day):
            return {"ok": False, "reason": "Daily buy limit already reached for this symbol."}
        if not in_entry_range(current_price=current_price, entry_min=candidate.entry_min, entry_max=candidate.entry_max) and not is_preclose_entry:
            return {"ok": False, "reason": "Current price is outside the entry range."}
        if candidate.target_1 is not None and current_price >= float(candidate.target_1) * 0.99:
            return {"ok": False, "reason": "Price is too close to the first target."}

        daily_pnl = self.order_store.realized_pnl_today()
        positions = self.position_service.list_positions()
        portfolio_unrealized_pnl = self._portfolio_unrealized_pnl(positions)
        current_open_positions = len(positions)
        equity_base = max(float(account_equity or available_cash), float(available_cash), float(current_price))
        current_investment_ratio = 0.0 if equity_base <= 0 else max(
            0.0,
            min(1.0, (equity_base - float(available_cash)) / equity_base),
        )
        consecutive_stop_losses = self._consecutive_stop_loss_count()
        capital_profile = self.risk_service.build_capital_profile(
            account_equity=float(account_equity or available_cash),
            available_cash=float(available_cash),
            current_price=float(current_price),
        )
        preflight = self.risk_service.build_buy_preflight(
            daily_realized_pnl=daily_pnl,
            current_group_count=current_group_count,
            current_open_positions=current_open_positions,
            today_buy_count_total=self._buy_count_today_total(),
            today_trade_count_total=self._trade_count_today_total(),
            today_symbol_buy_count=self._buy_count_today(code=candidate.code),
            max_buys_per_symbol_per_day=int(self.config.max_buys_per_symbol_per_day),
            consecutive_stop_losses=consecutive_stop_losses,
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
            now=now,
        )
        if not preflight.get("ok"):
            blockers = list(preflight.get("blockers") or [])
            return {
                "ok": False,
                "reason": blockers[0] if blockers else "Risk checks blocked a new entry.",
                "blockers": blockers,
                "preflight": preflight,
            }
        regime_info = preflight.get("market_regime") if isinstance(preflight.get("market_regime"), dict) else {}

        order_plan = build_order_plan(
            available_cash=float(available_cash),
            account_equity=float(account_equity or available_cash),
            suggested_position_pct=float(getattr(candidate, "suggested_position_pct", 0.0) or 0.0),
            current_price=float(current_price),
            stop_loss=getattr(candidate, "stop_loss", None),
            atr_pct=getattr(candidate, "atr", None),
            risk_reward_1=getattr(candidate, "risk_reward_1", None),
            same_group_penalty=(current_group_count > 0),
            max_account_risk_pct=float(capital_profile.per_trade_risk_pct),
            cash_reserve_pct=float(capital_profile.cash_reserve_pct),
            min_stop_width_pct=float(self.risk_service.config.min_stop_width_pct),
            strategy_multiplier=self._strategy_multiplier(str(getattr(candidate, "trade_setup", "") or "")),
            volume_heat_penalty=self._volume_heat_penalty(getattr(candidate, "vol_ratio", None)),
            drawdown_penalty=self._drawdown_penalty(daily_pnl + min(0.0, portfolio_unrealized_pnl)),
            position_pct_multiplier=float(capital_profile.position_pct_multiplier),
            allocation_cap=float(capital_profile.position_pct_cap),
            current_investment_ratio=current_investment_ratio,
            target_investment_ratio=regime_info.get("target_investment_ratio"),
            target_position_count=regime_info.get("target_position_count"),
            current_open_positions=current_open_positions,
        )
        qty = int(order_plan["qty"])
        if is_preclose_entry and qty > 0:
            qty = max(1, int(qty * float(self.config.preclose_entry_position_scale)))
        if qty <= 0:
            return {
                "ok": False,
                "reason": "Computed order quantity was zero.",
                "preflight": preflight,
                "order_plan": order_plan,
            }

        order = self.broker.place_buy(code=candidate.code, qty=qty, price=current_price)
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
            }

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
        }

    def monitor_and_sell(
        self,
        *,
        current_price_by_code: dict[str, float],
        price_source_by_code: dict[str, str] | None = None,
        require_live_prices: bool = False,
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []
        positions = self.position_service.list_positions()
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
            if self._has_pending_order(code=code, action="SELL"):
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
        order = self.broker.place_sell(code=code, qty=qty, price=current_price)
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

    def last_orders(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.order_store.list_recent(limit)

    def now_kst(self) -> str:
        return datetime.now(_KST).isoformat(timespec="seconds")
