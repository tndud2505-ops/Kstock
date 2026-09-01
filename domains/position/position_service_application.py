from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any

from domains.position.position_logic_domain import compute_unrealized_pct
from domains.position.position_store_infra import PositionStore

_KST = timezone(timedelta(hours=9))


class PositionService:
    def __init__(self, store: PositionStore | None = None) -> None:
        self._store = store or PositionStore()

    def list_positions(self) -> list[dict[str, Any]]:
        return list(self._store.load().get("positions", {}).values())

    def get_position(self, code: str) -> dict[str, Any] | None:
        return self._store.load().get("positions", {}).get(code.upper())

    def upsert_buy(
        self,
        *,
        code: str,
        name: str,
        group_key: str,
        qty: int,
        price: float,
        stop_loss: float | None,
        target_1: float | None,
        target_2: float | None,
        atr: float | None = None,
        trade_setup: str | None = None,
        strategy_scope: str | None = None,
        engine_id: str | None = None,
        scenario_id: str | None = None,
        target_weight_pct: float | None = None,
        entry_staging_policy: str | None = None,
        entry_staging_session: str | None = None,
        entry_stage: int | None = None,
        entry_target_qty: int | None = None,
        entry_initial_qty: int | None = None,
        entry_target_notional_krw: float | None = None,
        entry_stage_confirmed: bool | None = None,
        entry_stage_confirmed_qty: int | None = None,
        entry_stage_order_no: str | None = None,
    ) -> None:
        db = self._store.load()
        positions = db.setdefault("positions", {})
        key = code.upper()
        now = datetime.now(_KST).isoformat(timespec="seconds")
        if key in positions:
            prev = positions[key]
            is_sequential_follow_up = bool(
                str(entry_staging_policy or "").strip()
                == "candidate-sequential-two-tranche-v1"
                and int(entry_stage or 0) == 2
            )
            prev_qty = int(prev.get("qty", 0))
            prev_avg = float(prev.get("avg_price", 0.0))
            new_qty = prev_qty + int(qty)
            avg = ((prev_qty * prev_avg) + (qty * price)) / max(1, new_qty)
            prev.update(
                {
                    "qty": new_qty,
                    "sellable_qty": new_qty,
                    "avg_price": round(avg, 4),
                    "last_action": "BUY",
                    "updated_at": now,
                    "synced_at": now,
                    "peak_qty": max(int(prev.get("peak_qty") or prev_qty or 0), new_qty),
                    "opened_at": str(prev.get("opened_at") or now),
                }
            )
            if atr is not None and not is_sequential_follow_up:
                prev["atr"] = float(atr)
            if trade_setup and not is_sequential_follow_up:
                prev["trade_setup"] = str(trade_setup)
            if strategy_scope:
                prev["strategy_scope"] = str(strategy_scope)
            if engine_id:
                prev["engine_id"] = str(engine_id)
            if scenario_id:
                prev["scenario_id"] = str(scenario_id)
            if target_weight_pct is not None:
                prev["target_weight_pct"] = float(target_weight_pct)
            if entry_staging_policy:
                prev["entry_staging_policy"] = str(entry_staging_policy)
            if entry_staging_session:
                prev["entry_staging_session"] = str(entry_staging_session)
            if entry_stage is not None:
                prev["entry_stage"] = int(entry_stage)
            if entry_target_qty is not None:
                prev["entry_target_qty"] = int(entry_target_qty)
            if entry_initial_qty is not None:
                prev["entry_initial_qty"] = int(entry_initial_qty)
            if entry_target_notional_krw is not None:
                prev["entry_target_notional_krw"] = float(entry_target_notional_krw)
            if entry_stage_confirmed is not None:
                prev["entry_stage_confirmed"] = bool(entry_stage_confirmed)
            if entry_stage_confirmed_qty is not None:
                prev["entry_stage_confirmed_qty"] = int(entry_stage_confirmed_qty)
            if entry_stage_order_no:
                prev["entry_stage_order_no"] = str(entry_stage_order_no)
            if not is_sequential_follow_up and float(price) > float(prev.get("highest_price") or 0.0):
                prev["highest_price"] = float(price)
                prev["highest_price_at"] = now
        else:
            new_position = {
                "code": key,
                "name": name,
                "group_key": group_key,
                "qty": int(qty),
                "sellable_qty": int(qty),
                "avg_price": float(price),
                "stop_loss": stop_loss,
                "target_1": target_1,
                "target_2": target_2,
                "partial_taken": False,
                "status": "OPEN",
                "last_action": "BUY",
                "updated_at": now,
                "synced_at": now,
                "opened_at": now,
                "peak_qty": int(qty),
                "atr": float(atr) if atr is not None else None,
                "trade_setup": str(trade_setup or ""),
                "strategy_scope": str(strategy_scope or ""),
                "engine_id": str(engine_id or ""),
                "scenario_id": str(scenario_id or ""),
                "target_weight_pct": float(target_weight_pct) if target_weight_pct is not None else None,
                "highest_price": float(price),
                "highest_price_at": now,
            }
            optional_staging_values = {
                "entry_staging_policy": str(entry_staging_policy or "") or None,
                "entry_staging_session": str(entry_staging_session or "") or None,
                "entry_stage": int(entry_stage) if entry_stage is not None else None,
                "entry_target_qty": int(entry_target_qty) if entry_target_qty is not None else None,
                "entry_initial_qty": int(entry_initial_qty) if entry_initial_qty is not None else None,
                "entry_target_notional_krw": float(entry_target_notional_krw) if entry_target_notional_krw is not None else None,
                "entry_stage_confirmed": bool(entry_stage_confirmed) if entry_stage_confirmed is not None else None,
                "entry_stage_confirmed_qty": int(entry_stage_confirmed_qty) if entry_stage_confirmed_qty is not None else None,
                "entry_stage_order_no": str(entry_stage_order_no or "") or None,
            }
            new_position.update(
                {
                    key: value
                    for key, value in optional_staging_values.items()
                    if value is not None
                }
            )
            positions[key] = new_position
        self._store.save(db)

    def reduce_or_close(self, *, code: str, qty: int, price: float, reason: str) -> dict[str, Any] | None:
        db = self._store.load()
        positions = db.setdefault("positions", {})
        pos = positions.get(code.upper())
        if pos is None:
            return None
        old_qty = int(pos.get("qty", 0))
        sell_qty = min(old_qty, max(0, int(qty)))
        if sell_qty <= 0:
            return None
        avg = float(pos.get("avg_price", 0.0))
        pnl = (price - avg) * sell_qty
        remaining = old_qty - sell_qty
        pos["qty"] = remaining
        pos["sellable_qty"] = max(0, min(int(pos.get("sellable_qty", old_qty) or old_qty), remaining))
        pos["last_action"] = reason
        pos["updated_at"] = datetime.now(_KST).isoformat(timespec="seconds")
        pos["synced_at"] = pos["updated_at"]
        if reason.upper() == "TARGET1" and remaining > 0:
            pos["partial_taken"] = True
            pos["stop_loss"] = max(float(pos.get("stop_loss") or 0.0), avg) if avg > 0 else pos.get("stop_loss")
        if remaining <= 0:
            pos["status"] = "CLOSED"
            del positions[code.upper()]
        self._store.save(db)
        return {"realized_pnl": round(pnl, 4), "sold_qty": sell_qty, "remaining_qty": remaining}

    def update_mark_price(self, code: str, current_price: float) -> dict[str, Any] | None:
        db = self._store.load()
        pos = db.setdefault("positions", {}).get(code.upper())
        if pos is None:
            return None
        avg = float(pos.get("avg_price", 0.0))
        pnl_pct = compute_unrealized_pct(avg, current_price)
        pos["current_price"] = float(current_price)
        pos["unrealized_pct"] = round(pnl_pct, 4)
        if float(current_price) > float(pos.get("highest_price") or 0.0):
            pos["highest_price"] = float(current_price)
            pos["highest_price_at"] = datetime.now(_KST).isoformat(timespec="seconds")
        self._store.save(db)
        return pos

    def promote_stop_loss(self, code: str, stop_loss: float) -> dict[str, Any] | None:
        db = self._store.load()
        pos = db.setdefault("positions", {}).get(code.upper())
        if pos is None:
            return None
        current = pos.get("stop_loss")
        if current is not None and float(current) >= float(stop_loss):
            return pos
        pos["stop_loss"] = round(float(stop_loss), 4)
        pos["updated_at"] = datetime.now(_KST).isoformat(timespec="seconds")
        pos["synced_at"] = pos["updated_at"]
        self._store.save(db)
        return pos

    def mark_exit_reprice_pending(
        self,
        *,
        code: str,
        reason: str,
        qty: int,
        original_order_no: str,
        attempt_count: int,
    ) -> dict[str, Any] | None:
        db = self._store.load()
        pos = db.setdefault("positions", {}).get(code.upper())
        if pos is None:
            return None
        now = datetime.now(_KST).isoformat(timespec="seconds")
        pos.update(
            {
                "exit_reprice_pending_after_cancel": True,
                "exit_reprice_reason": str(reason or "stop_loss"),
                "exit_reprice_qty": int(qty),
                "exit_reprice_original_order_no": str(original_order_no or ""),
                "exit_reprice_attempt_count": int(attempt_count),
                "exit_reprice_requested_at": now,
                "updated_at": now,
            }
        )
        self._store.save(db)
        return pos

    def clear_exit_reprice_pending(self, code: str) -> dict[str, Any] | None:
        db = self._store.load()
        pos = db.setdefault("positions", {}).get(code.upper())
        if pos is None:
            return None
        for key in (
            "exit_reprice_pending_after_cancel",
            "exit_reprice_reason",
            "exit_reprice_qty",
            "exit_reprice_original_order_no",
            "exit_reprice_requested_at",
        ):
            pos.pop(key, None)
        pos["updated_at"] = datetime.now(_KST).isoformat(timespec="seconds")
        self._store.save(db)
        return pos

    def replace_positions_from_account(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        db = self._store.load()
        existing = db.setdefault("positions", {})
        now = datetime.now(_KST).isoformat(timespec="seconds")
        synced: dict[str, Any] = {}

        for row in rows:
            code = str(row.get("code") or "").upper().strip()
            qty = int(row.get("qty") or 0)
            if not code or qty <= 0:
                continue

            prev = existing.get(code, {})
            previous_peak_qty = int(prev.get("peak_qty") or qty)
            peak_qty = max(previous_peak_qty, qty)
            avg_price = float(row.get("avg_price") or prev.get("avg_price") or 0.0)
            current_price = row.get("current_price")
            unrealized_pct = row.get("unrealized_pct")
            if unrealized_pct is None and current_price is not None and avg_price > 0:
                unrealized_pct = round(compute_unrealized_pct(avg_price, float(current_price)), 4)
            partial_taken = bool(prev.get("partial_taken", row.get("partial_taken", False)))
            if not partial_taken and previous_peak_qty > qty:
                partial_taken = True

            synced[code] = {
                "code": code,
                "name": str(row.get("name") or prev.get("name") or code),
                "group_key": str(prev.get("group_key") or row.get("group_key") or ""),
                "qty": qty,
                "sellable_qty": int(row.get("sellable_qty") or row.get("orderable_qty") or qty),
                "avg_price": avg_price,
                "stop_loss": prev.get("stop_loss", row.get("stop_loss")) if prev.get("stop_loss") is not None else row.get("stop_loss"),
                "target_1": prev.get("target_1", row.get("target_1")) if prev.get("target_1") is not None else row.get("target_1"),
                "target_2": prev.get("target_2", row.get("target_2")) if prev.get("target_2") is not None else row.get("target_2"),
                "partial_taken": partial_taken,
                "status": "OPEN",
                "last_action": str(prev.get("last_action") or "SYNC"),
                "updated_at": now,
                "synced_at": now,
                "opened_at": str(prev.get("opened_at") or now),
                "peak_qty": peak_qty,
                "current_price": float(current_price) if current_price is not None else prev.get("current_price"),
                "unrealized_pct": float(unrealized_pct) if unrealized_pct is not None else prev.get("unrealized_pct"),
                "unrealized_pnl": row.get("unrealized_pnl", prev.get("unrealized_pnl")),
                "atr": prev.get("atr", row.get("atr")),
                "trade_setup": prev.get("trade_setup", row.get("trade_setup")),
                "strategy_scope": str(prev.get("strategy_scope") or row.get("strategy_scope") or ""),
                "engine_id": str(prev.get("engine_id") or row.get("engine_id") or ""),
                "scenario_id": str(prev.get("scenario_id") or row.get("scenario_id") or ""),
                "target_weight_pct": row.get("target_weight_pct", prev.get("target_weight_pct")),
                "highest_price": prev.get("highest_price", current_price or avg_price),
                "highest_price_at": prev.get("highest_price_at", now),
            }
            for key in (
                "partial_fill_below_minimum_notional",
                "partial_fill_cleanup_required",
                "partial_fill_guard_reason",
                "minimum_order_notional_krw",
                "submitted_buy_qty",
                "filled_buy_qty",
                "remaining_buy_qty",
                "submitted_buy_notional",
                "filled_buy_notional",
                "exit_reprice_pending_after_cancel",
                "exit_reprice_reason",
                "exit_reprice_qty",
                "exit_reprice_original_order_no",
                "exit_reprice_attempt_count",
                "exit_reprice_requested_at",
                "entry_staging_policy",
                "entry_staging_session",
                "entry_stage",
                "entry_target_qty",
                "entry_initial_qty",
                "entry_target_notional_krw",
                "entry_stage_confirmed",
                "entry_stage_confirmed_qty",
                "entry_stage_order_no",
            ):
                if row.get(key) is not None:
                    synced[code][key] = row.get(key)
                elif prev.get(key) is not None:
                    synced[code][key] = prev.get(key)
            if current_price is not None and float(current_price) > float(synced[code].get("highest_price") or 0.0):
                synced[code]["highest_price"] = float(current_price)
                synced[code]["highest_price_at"] = now

        db["positions"] = synced
        self._store.save(db)
        return list(synced.values())

    def merge_strategy_contexts(self, strategy_by_code: dict[str, dict[str, Any]]) -> list[str]:
        db = self._store.load()
        positions = db.setdefault("positions", {})
        now = datetime.now(_KST).isoformat(timespec="seconds")
        updated: list[str] = []

        for raw_code, strategy in strategy_by_code.items():
            code = str(raw_code or "").upper().strip()
            if not code or code not in positions or not isinstance(strategy, dict):
                continue
            pos = positions[code]
            changed = False
            for key in ("group_key", "stop_loss", "target_1", "target_2", "atr", "trade_setup", "highest_price", "strategy_scope", "engine_id", "scenario_id", "target_weight_pct", "entry_staging_policy", "entry_staging_session", "entry_stage", "entry_target_qty", "entry_initial_qty", "entry_target_notional_krw", "entry_stage_confirmed", "entry_stage_confirmed_qty", "entry_stage_order_no"):
                value = strategy.get(key)
                if key == "group_key":
                    if value is not None and str(value).strip() and not str(pos.get(key) or "").strip():
                        pos[key] = str(value).strip()
                        changed = True
                elif key == "trade_setup":
                    if value is not None and str(value).strip() and not str(pos.get(key) or "").strip():
                        pos[key] = str(value).strip()
                        changed = True
                elif key in {"strategy_scope", "engine_id", "scenario_id"}:
                    if value is not None and str(value).strip() and not str(pos.get(key) or "").strip():
                        pos[key] = str(value).strip()
                        changed = True
                elif key == "entry_stage":
                    if value is not None and int(value) > int(pos.get(key) or 0):
                        pos[key] = int(value)
                        changed = True
                elif key in {
                    "entry_stage_confirmed",
                    "entry_stage_confirmed_qty",
                    "entry_stage_order_no",
                }:
                    if value is not None and pos.get(key) != value:
                        pos[key] = value
                        changed = True
                elif key in {
                    "entry_staging_policy",
                    "entry_staging_session",
                    "entry_target_qty",
                    "entry_initial_qty",
                    "entry_target_notional_krw",
                }:
                    if value is not None and pos.get(key) in (None, ""):
                        pos[key] = value
                        changed = True
                elif value is not None and pos.get(key) is None:
                    pos[key] = value
                    changed = True
            if "partial_taken" in strategy:
                pos["partial_taken"] = bool(strategy.get("partial_taken"))
                changed = True
            if "highest_price" in strategy and strategy.get("highest_price") is not None:
                highest = float(strategy.get("highest_price") or 0.0)
                if highest > float(pos.get("highest_price") or 0.0):
                    pos["highest_price"] = highest
                    pos["highest_price_at"] = now
                    changed = True
            if changed:
                pos["updated_at"] = now
                updated.append(code)

        if updated:
            self._store.save(db)
        return updated
