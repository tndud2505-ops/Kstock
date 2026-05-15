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


@dataclass
class EngineConfig:
    max_buys_per_symbol_per_day: int = 1
    max_new_buys_per_cycle: int = 2
    monitor_interval_sec: int = 20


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
        count = 0
        for row in reversed(self.order_store.list_recent(1000)):
            if str(row.get("action", "")).upper() != "SELL":
                continue
            if str(row.get("reason", "")).lower() == "stop_loss":
                count += 1
                continue
            break
        return count

    def _strategy_multiplier(self, trade_setup: str) -> float:
        normalized = str(trade_setup or "").lower()
        if normalized == "pullback":
            return 1.0
        if normalized == "breakout":
            return 0.85
        if normalized == "rebound":
            return 0.6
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
            for key in ("group_key", "stop_loss", "target_1", "target_2", "partial_taken"):
                if key in strategy_context:
                    payload[key] = strategy_context.get(key)
        self.order_store.add(payload)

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
        if self._engine_state not in _ACTIVE_ENGINE_STATES:
            return {"ok": False, "reason": "Autotrade engine is not active."}
        if self.position_service.get_position(candidate.code) is not None:
            return {"ok": False, "reason": "Position already exists for this symbol."}
        if self._has_pending_order(code=candidate.code, action="BUY"):
            return {"ok": False, "reason": "A submitted buy order is already pending for this symbol."}
        if self._buy_count_today(code=candidate.code) >= int(self.config.max_buys_per_symbol_per_day):
            return {"ok": False, "reason": "Daily buy limit already reached for this symbol."}
        if not in_entry_range(current_price=current_price, entry_min=candidate.entry_min, entry_max=candidate.entry_max):
            return {"ok": False, "reason": "Current price is outside the entry range."}
        if candidate.target_1 is not None and current_price >= float(candidate.target_1) * 0.99:
            return {"ok": False, "reason": "Price is too close to the first target."}

        daily_pnl = self.order_store.realized_pnl_today()
        positions = self.position_service.list_positions()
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
            drawdown_penalty=self._drawdown_penalty(daily_pnl),
            position_pct_multiplier=float(capital_profile.position_pct_multiplier),
            allocation_cap=float(capital_profile.position_pct_cap),
            current_investment_ratio=current_investment_ratio,
            target_investment_ratio=regime_info.get("target_investment_ratio"),
            target_position_count=regime_info.get("target_position_count"),
            current_open_positions=current_open_positions,
        )
        qty = int(order_plan["qty"])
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
        }
        if not order.ok:
            return {
                "ok": False,
                "reason": order.reason or "Buy order failed.",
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
            "preflight": preflight,
            "order_plan": order_plan,
        }

    def monitor_and_sell(
        self,
        *,
        current_price_by_code: dict[str, float],
        price_source_by_code: dict[str, str] | None = None,
        require_live_prices: bool = False,
    ) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []
        positions = self.position_service.list_positions()
        for pos in positions:
            code = str(pos.get("code", "")).upper()
            if code not in current_price_by_code:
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
            self.position_service.update_mark_price(code, cur)
            qty = int(pos.get("qty", 0))
            if qty <= 0:
                continue
            if self._has_pending_order(code=code, action="SELL"):
                continue

            stop_loss = pos.get("stop_loss")
            target_1 = pos.get("target_1")
            target_2 = pos.get("target_2")
            partial_taken = bool(pos.get("partial_taken", False))

            if stop_loss is not None and cur <= float(stop_loss):
                self._handle_sell_action(
                    actions=actions,
                    pos=pos,
                    code=code,
                    qty=qty,
                    current_price=cur,
                    reason="stop_loss",
                    label="SELL_ALL",
                )
                continue

            if (not partial_taken) and target_1 is not None and cur >= float(target_1):
                qty_part = max(1, qty // 2)
                self._handle_sell_action(
                    actions=actions,
                    pos=pos,
                    code=code,
                    qty=qty_part,
                    current_price=cur,
                    reason="target_1",
                    label="SELL_PART",
                )
                continue

            if target_2 is not None and cur >= float(target_2):
                self._handle_sell_action(
                    actions=actions,
                    pos=pos,
                    code=code,
                    qty=qty,
                    current_price=cur,
                    reason="target_2",
                    label="SELL_ALL",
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
        order = self.broker.place_sell(code=code, qty=qty, price=current_price)
        if not order.ok:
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
