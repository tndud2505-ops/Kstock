from __future__ import annotations

from datetime import datetime, timezone, timedelta
from functools import wraps
from typing import Any

from domains.position.position_logic_domain import compute_unrealized_pct
from domains.position.position_store_infra import PositionStore
from domains.execution.strategy_instance_ledger import CHART, LEGACY, _identity, order_owner
from domains.execution.strategy_registry import BUILTIN_KINDS, resolve_instances

_KST = timezone(timedelta(hours=9))


def _snapshot_owner(row: dict[str, Any], known_owners=BUILTIN_KINDS) -> str:
    """Compare account ownership without changing historical execution lanes."""
    label = str(row.get("engine_id") or "")
    if label == "longterm" and row.get("strategy_scope") == "longterm":
        return LEGACY
    if label and label not in known_owners:
        raise ValueError("position strategy owner conflict: unknown label")
    return label


def _position_sellable_qty(position: dict[str, Any], *, fallback: int) -> int:
    raw_value = position["sellable_qty"] if "sellable_qty" in position else fallback
    try:
        return max(0, int(raw_value))
    except (TypeError, ValueError):
        return 0


def _account_sellable_qty(row: dict[str, Any], *, holding_qty: int) -> int:
    if "sellable_qty" in row:
        raw_value = row["sellable_qty"]
    elif "orderable_qty" in row:
        raw_value = row["orderable_qty"]
    else:
        raw_value = holding_qty
    sellable_qty = int(raw_value)
    return max(0, min(sellable_qty, holding_qty))


def _serialized_mutation(method):
    @wraps(method)
    def wrapped(self, *args: Any, **kwargs: Any):
        with self._store.mutation_lock():
            return method(self, *args, **kwargs)

    return wrapped


class PositionService:
    def __init__(self, store: PositionStore | None = None) -> None:
        self._store = store or PositionStore()
        self._strategy_kinds = dict(BUILTIN_KINDS)

    def configure_strategy_instances(self, registry) -> None:
        kinds = {item.id: item.kind for item in resolve_instances(registry)}
        for position in self.list_positions():
            owner = _snapshot_owner(position, kinds)
            prior = position.get("strategy_kind") or BUILTIN_KINDS.get(owner)
            if owner and prior and kinds.get(owner) != prior:
                raise ValueError("held strategy family changed")
        self._strategy_kinds = kinds

    def is_chart_owner(self, owner) -> bool:
        return self._strategy_kinds.get(owner) == "chart_structure"

    def list_positions(self) -> list[dict[str, Any]]:
        return list(self._store.load().get("positions", {}).values())

    def get_position(self, code: str) -> dict[str, Any] | None:
        return self._store.load().get("positions", {}).get(code.upper())

    @_serialized_mutation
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
        account_no: str | None = None,
        position_entry_key: str | None = None,
        strategy_kind: str | None = None,
        target_weight_pct: float | None = None,
        entry_evidence_ids: list[str] | None = None,
    ) -> None:
        db = self._store.load()
        positions = db.setdefault("positions", {})
        key = code.upper()
        if engine_id and engine_id in self._strategy_kinds:
            expected_kind = self._strategy_kinds[engine_id]
            if strategy_kind and strategy_kind != expected_kind:
                raise ValueError("position strategy family conflict")
            strategy_kind = expected_kind
        now = datetime.now(_KST).isoformat(timespec="seconds")
        if key in positions:
            prev = positions[key]
            if engine_id and engine_id != LEGACY and account_no and prev.get("account_no") and prev["account_no"] != account_no:
                raise ValueError(f"position account conflict: {key}")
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
            if atr is not None:
                prev["atr"] = float(atr)
            if trade_setup:
                prev["trade_setup"] = str(trade_setup)
            if strategy_scope:
                prev["strategy_scope"] = str(strategy_scope)
            if engine_id:
                prev["engine_id"] = str(engine_id)
                prev["strategy_kind"] = strategy_kind
            if scenario_id:
                prev["scenario_id"] = str(scenario_id)
            if target_weight_pct is not None:
                prev["target_weight_pct"] = float(target_weight_pct)
            if float(price) > float(prev.get("highest_price") or 0.0):
                prev["highest_price"] = float(price)
                prev["highest_price_at"] = now
            if float(price) < float(prev.get("lowest_price") or price):
                prev["lowest_price"] = float(price)
                prev["lowest_price_at"] = now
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
                "opened_at": now,
                "peak_qty": int(qty),
                "atr": float(atr) if atr is not None else None,
                "trade_setup": str(trade_setup or ""),
                "strategy_scope": str(strategy_scope or ""),
                "engine_id": str(engine_id or ""),
                "strategy_kind": strategy_kind,
                "scenario_id": str(scenario_id or ""),
                "target_weight_pct": float(target_weight_pct) if target_weight_pct is not None else None,
                "highest_price": float(price),
                "highest_price_at": now,
                "lowest_price": float(price),
                "lowest_price_at": now,
                "max_favorable_excursion_pct": 0.0,
                "max_adverse_excursion_pct": 0.0,
                "observed_holding_sessions": 1,
                "last_observed_session_date": now[:10],
                "target_1_status": "below_target" if target_1 is not None else "missing_target",
            }
            if engine_id and engine_id != LEGACY and account_no:
                positions[key]["account_no"] = str(account_no)
            if engine_id and engine_id != LEGACY and position_entry_key:
                positions[key]["position_entry_key"] = position_entry_key
        if entry_evidence_ids:
            positions[key]["entry_evidence_ids"] = sorted(set(
                positions[key].get("entry_evidence_ids") or []).union(entry_evidence_ids))
        self._store.save(db)

    @_serialized_mutation
    def reduce_or_close(self, *, code: str, qty: int, price: float, reason: str,
                        executed_at: datetime | None = None) -> dict[str, Any] | None:
        filled_at = executed_at or datetime.now(_KST)
        if filled_at.utcoffset() is None:
            raise ValueError("confirmed fill requires timezone")
        filled_at = filled_at.astimezone(_KST)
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
        pos["sellable_qty"] = min(
            _position_sellable_qty(pos, fallback=old_qty),
            remaining,
        )
        pos["last_action"] = reason
        pos["updated_at"] = filled_at.isoformat(timespec="seconds")
        pos["synced_at"] = pos["updated_at"]
        normalized_reason = reason.upper().replace("_", "").replace("-", "")
        if normalized_reason == "TARGET1" and remaining > 0:
            pos["partial_taken"] = True
            if self.is_chart_owner(pos.get("engine_id")):
                pos.setdefault("chart_partial_session", filled_at.strftime("%Y%m%d"))
            else:
                pos["stop_loss"] = max(float(pos.get("stop_loss") or 0.0), avg) if avg > 0 else pos.get("stop_loss")
        if remaining <= 0:
            pos["status"] = "CLOSED"
            del positions[code.upper()]
        self._store.save(db)
        return {"realized_pnl": round(pnl, 4), "sold_qty": sell_qty, "remaining_qty": remaining}

    @_serialized_mutation
    def update_mark_price(self, code: str, current_price: float) -> dict[str, Any] | None:
        db = self._store.load()
        pos = db.setdefault("positions", {}).get(code.upper())
        if pos is None:
            return None
        avg = float(pos.get("avg_price", 0.0))
        pnl_pct = compute_unrealized_pct(avg, current_price)
        now = datetime.now(_KST)
        now_text = now.isoformat(timespec="seconds")
        session_date = now.date().isoformat()
        pos["current_price"] = float(current_price)
        pos["unrealized_pct"] = round(pnl_pct, 4)
        if float(current_price) > float(pos.get("highest_price") or 0.0):
            pos["highest_price"] = float(current_price)
            pos["highest_price_at"] = now_text
        if float(current_price) < float(pos.get("lowest_price") or current_price):
            pos["lowest_price"] = float(current_price)
            pos["lowest_price_at"] = now_text
        if str(pos.get("last_observed_session_date") or "") != session_date:
            pos["observed_holding_sessions"] = max(
                1,
                int(pos.get("observed_holding_sessions") or 0) + 1,
            )
            pos["last_observed_session_date"] = session_date
        highest = float(pos.get("highest_price") or current_price)
        lowest = float(pos.get("lowest_price") or current_price)
        if avg > 0.0:
            pos["max_favorable_excursion_pct"] = round((highest - avg) / avg * 100.0, 4)
            pos["max_adverse_excursion_pct"] = round((lowest - avg) / avg * 100.0, 4)
        target_1 = pos.get("target_1")
        if bool(pos.get("partial_taken")):
            pos["target_1_status"] = "reached_partial"
        elif target_1 is None:
            pos["target_1_status"] = "missing_target"
        elif float(current_price) < float(target_1):
            pos["target_1_status"] = "below_target"
        else:
            pos["target_1_status"] = "reached_pending_exit"
        self._store.save(db)
        return pos

    @_serialized_mutation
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

    @_serialized_mutation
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

    @_serialized_mutation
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

    @_serialized_mutation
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
            # An explicit account projection must not be hidden by stale cached
            # ownership. Validate before saving the replacement snapshot.
            prior_owner = _snapshot_owner(prev, self._strategy_kinds)
            incoming_owner = _snapshot_owner(row, self._strategy_kinds)
            if prior_owner and incoming_owner and prior_owner != incoming_owner:
                raise ValueError(f"position strategy owner conflict: {code}")
            chart_owned = (prior_owner or incoming_owner) not in {"", LEGACY}
            account_no = str(row.get("account_no") or prev.get("account_no") or "")
            if chart_owned and prev.get("account_no") and account_no != prev["account_no"]:
                raise ValueError(f"position account conflict: {code}")
            incoming_key = str(row.get("position_entry_key") or "")
            if chart_owned and "position_entry_key" in row and not incoming_key:
                # An authoritative null anchor cannot attest the cached cycle.
                # Retain only the already stored protective stop, not age/targets.
                prev = {key: prev[key] for key in ("engine_id", "account_no", "stop_loss") if key in prev}
            if (chart_owned and incoming_key
                    and incoming_key != prev.get("position_entry_key")):
                # The journal's new entry anchor proves a different round trip.
                # Never carry the previous cycle's stop/partial/age into it.
                prev = {}
            peak_qty = int(prev.get("peak_qty") or qty)
            avg_price = float(row.get("avg_price") or prev.get("avg_price") or 0.0)
            current_price = row.get("current_price")
            unrealized_pct = row.get("unrealized_pct")
            if unrealized_pct is None and current_price is not None and avg_price > 0:
                unrealized_pct = round(compute_unrealized_pct(avg_price, float(current_price)), 4)
            partial_taken = bool(prev.get("partial_taken", False if chart_owned else row.get("partial_taken", False)))
            # A holding decrease alone does not identify a chart target_1 fill.
            if not chart_owned and not partial_taken and peak_qty > qty:
                partial_taken = True

            synced[code] = {
                "code": code,
                "name": str(row.get("name") or prev.get("name") or code),
                "group_key": str(prev.get("group_key") or row.get("group_key") or ""),
                "qty": qty,
                "sellable_qty": _account_sellable_qty(row, holding_qty=qty),
                "avg_price": avg_price,
                "stop_loss": prev.get("stop_loss", row.get("stop_loss")) if prev.get("stop_loss") is not None else row.get("stop_loss"),
                "target_1": prev.get("target_1", row.get("target_1")) if prev.get("target_1") is not None else row.get("target_1"),
                "target_2": prev.get("target_2", row.get("target_2")) if prev.get("target_2") is not None else row.get("target_2"),
                "partial_taken": partial_taken,
                "status": "OPEN",
                "last_action": str(prev.get("last_action") or "SYNC"),
                "updated_at": now,
                "synced_at": now,
                "opened_at": str(prev.get("opened_at") or (row.get("opened_at") if chart_owned else now) or ""),
                "peak_qty": peak_qty,
                "current_price": float(current_price) if current_price is not None else prev.get("current_price"),
                "unrealized_pct": float(unrealized_pct) if unrealized_pct is not None else prev.get("unrealized_pct"),
                "unrealized_pnl": row.get("unrealized_pnl", prev.get("unrealized_pnl")),
                "atr": prev.get("atr", row.get("atr")),
                "trade_setup": prev.get("trade_setup", row.get("trade_setup")),
                "entry_evidence_ids": sorted(set(prev.get("entry_evidence_ids") or []).union(
                    row.get("entry_evidence_ids") or [])),
                "strategy_scope": str(prev.get("strategy_scope") or row.get("strategy_scope") or ""),
                "engine_id": str(prev.get("engine_id") or row.get("engine_id") or ""),
                "strategy_kind": prev.get("strategy_kind") or row.get("strategy_kind") or self._strategy_kinds.get(prior_owner or incoming_owner),
                "scenario_id": str(prev.get("scenario_id") or row.get("scenario_id") or ""),
                "target_weight_pct": row.get("target_weight_pct", prev.get("target_weight_pct")),
                "highest_price": prev.get("highest_price", current_price or avg_price),
                "highest_price_at": prev.get("highest_price_at", now),
                "lowest_price": prev.get("lowest_price", current_price or avg_price),
                "lowest_price_at": prev.get("lowest_price_at", now),
                "max_favorable_excursion_pct": prev.get("max_favorable_excursion_pct", 0.0),
                "max_adverse_excursion_pct": prev.get("max_adverse_excursion_pct", 0.0),
                "observed_holding_sessions": max(1, int(prev.get("observed_holding_sessions") or 1)),
                "last_observed_session_date": prev.get("last_observed_session_date", now[:10]),
                "target_1_status": prev.get(
                    "target_1_status",
                    "below_target" if row.get("target_1") is not None else "missing_target",
                ),
            }
            # This date is set by a confirmed fill path, not an account quantity
            # snapshot or candidate context. Keep it across ordinary resyncs.
            if chart_owned and prev.get("chart_partial_session"):
                synced[code]["chart_partial_session"] = prev["chart_partial_session"]
            if chart_owned and prev.get("chart_entry_session"):
                synced[code]["chart_entry_session"] = prev["chart_entry_session"]
            if chart_owned and (incoming_key or prev.get("position_entry_key")):
                synced[code]["position_entry_key"] = incoming_key or prev["position_entry_key"]
            # A pre-existing unbound cache is not proof of this account's entry
            # cycle. Only a new position snapshot or already-bound cache may
            # retain the synchronized account identity.
            if chart_owned and account_no and (not prev or prev.get("account_no")):
                synced[code]["account_no"] = account_no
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

    @_serialized_mutation
    def apply_confirmed_chart_partials(self, orders: list[dict[str, Any]], *, account_no: str) -> list[str]:
        """Restore scoped partials and chart sessions from exact account/cycle evidence.

        Dated positive KRX day-order fills establish a session, not a timestamp.
        Old caches without an entry anchor retain the narrower partial-only
        timestamp binding; no age/session is inferred from observation time.
        """
        account_no = str(account_no or "").strip()
        if not account_no.isdigit() or len(account_no) < 8:
            return []
        db = self._store.load()
        positions = db.setdefault("positions", {})
        updated = []
        for order in orders:
            code = str(order.get("code") or "").upper().strip()
            pos = positions.get(code)
            if (not pos or pos.get("engine_id") in {None, "", LEGACY}
                    or pos.get("engine_id") not in self._strategy_kinds
                    or pos.get("account_no") != account_no
                    or order.get("account_no") != account_no
                    or order.get("engine_id") != pos.get("engine_id")
                    or str(order.get("broker_mode") or "").lower() != "real"
                    or (self.is_chart_owner(pos.get("engine_id")) and
                        (not pos.get("scenario_id") or order.get("scenario_id") != pos["scenario_id"]))
                    or str(order.get("normalized_status") or order.get("status") or "").upper()
                    not in {"PARTIAL", "FILLED", "CANCELLED", "CANCELED", "EXPIRED"}):
                continue
            try:
                observed = datetime.fromisoformat(order["broker_fill_observed_at"])
                quantities = [float(order[key]) for key in
                              ("broker_confirmed_filled_qty", "filled_qty", "order_qty")]
                if (observed.utcoffset() is None
                        or not all(v.is_integer() for v in quantities)
                        or not 0 < quantities[0] <= quantities[1] <= quantities[2]
                        or not str(order.get("order_no") or "").isdigit()
                        or int(order["order_no"]) <= 0 or not order.get("order_date")):
                    continue
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            action = str(order.get("action") or "").upper()
            is_partial = action == "SELL" and str(order.get("reason") or "").lower().replace("_", "") == "target1"
            entry_key = pos.get("position_entry_key")
            fill_session = None
            if entry_key:
                try:
                    if (order_owner(order) != pos.get("engine_id") or
                        (action == "BUY" and _identity(order) != entry_key) or
                        (action == "SELL" and order.get("position_entry_key") != entry_key)):
                        continue
                    raw_session = order.get("broker_fill_session")
                    if raw_session:
                        day = datetime.strptime(raw_session, "%Y%m%d").date()
                        if (raw_session != str(order.get("order_date")) or
                                day > observed.astimezone(_KST).date()):
                            continue
                        fill_session = raw_session
                except (ValueError, TypeError):
                    continue
            else:
                if not self.is_chart_owner(pos.get("engine_id")):
                    continue  # Custom owners always require the canonical entry key.
                try:
                    opened = datetime.fromisoformat(pos["opened_at"])
                    if (opened.utcoffset() is None or observed < opened
                            or order.get("position_opened_at") != pos["opened_at"]):
                        continue
                except (KeyError, TypeError, ValueError):
                    continue
            changed = False
            if self.is_chart_owner(pos.get("engine_id")) and action == "BUY" and entry_key and fill_session and not pos.get("chart_entry_session"):
                pos["chart_entry_session"] = fill_session
                changed = True
            if is_partial:
                if not pos.get("partial_taken"):
                    pos["partial_taken"] = True
                    pos["target_1_status"] = "reached_partial"
                    changed = True
                if not self.is_chart_owner(pos.get("engine_id")):
                    stop = max(float(pos.get("stop_loss") or 0), float(pos.get("avg_price") or 0))
                    if stop > float(pos.get("stop_loss") or 0):
                        pos["stop_loss"] = stop
                        changed = True
                if self.is_chart_owner(pos.get("engine_id")) and fill_session and (not pos.get("chart_partial_session")
                                     or fill_session < pos["chart_partial_session"]):
                    pos["chart_partial_session"] = fill_session
                    changed = True
            if not changed:
                continue
            pos["updated_at"] = datetime.now(_KST).isoformat(timespec="seconds")
            if code not in updated:
                updated.append(code)
        if updated:
            self._store.save(db)
        return updated

    @_serialized_mutation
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
            for key in ("group_key", "stop_loss", "target_1", "target_2", "atr", "trade_setup", "highest_price", "strategy_scope", "engine_id", "scenario_id", "target_weight_pct"):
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
                elif value is not None and pos.get(key) is None:
                    pos[key] = value
                    changed = True
            if "partial_taken" in strategy and not self.is_chart_owner(pos.get("engine_id")):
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
