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

    def upsert_buy(self, *, code: str, name: str, group_key: str, qty: int, price: float, stop_loss: float | None, target_1: float | None, target_2: float | None) -> None:
        db = self._store.load()
        positions = db.setdefault("positions", {})
        key = code.upper()
        now = datetime.now(_KST).isoformat(timespec="seconds")
        if key in positions:
            prev = positions[key]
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
                }
            )
        else:
            positions[key] = {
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
            }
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
            avg_price = float(row.get("avg_price") or prev.get("avg_price") or 0.0)
            current_price = row.get("current_price")
            unrealized_pct = row.get("unrealized_pct")
            if unrealized_pct is None and current_price is not None and avg_price > 0:
                unrealized_pct = round(compute_unrealized_pct(avg_price, float(current_price)), 4)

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
                "partial_taken": bool(prev.get("partial_taken", row.get("partial_taken", False))),
                "status": "OPEN",
                "last_action": str(prev.get("last_action") or "SYNC"),
                "updated_at": now,
                "synced_at": now,
                "current_price": float(current_price) if current_price is not None else prev.get("current_price"),
                "unrealized_pct": float(unrealized_pct) if unrealized_pct is not None else prev.get("unrealized_pct"),
                "unrealized_pnl": row.get("unrealized_pnl", prev.get("unrealized_pnl")),
            }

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
            for key in ("group_key", "stop_loss", "target_1", "target_2"):
                value = strategy.get(key)
                if key == "group_key":
                    if value is not None and str(value).strip() and not str(pos.get(key) or "").strip():
                        pos[key] = str(value).strip()
                        changed = True
                elif value is not None and pos.get(key) is None:
                    pos[key] = value
                    changed = True
            if "partial_taken" in strategy and "partial_taken" not in pos:
                pos["partial_taken"] = bool(strategy.get("partial_taken"))
                changed = True
            if changed:
                pos["updated_at"] = now
                updated.append(code)

        if updated:
            self._store.save(db)
        return updated
