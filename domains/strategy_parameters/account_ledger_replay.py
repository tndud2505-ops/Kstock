from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable, Mapping


_ZERO = Decimal("0")
_BPS = Decimal("10000")
_MONEY_QUANTUM = Decimal("0.000001")


@dataclass(frozen=True)
class AccountLedgerReplayPolicy:
    """Policy inputs for a research-only, stateful account replay.

    BUY caps apply to committed order notional when an order is accepted. A
    later cancel or sell releases cash or exposure, but does not restore the
    committed BUY allowance for that rolling session window.
    """

    max_positions: int
    daily_committed_buy_cap: float
    rolling_5_session_committed_buy_cap: float
    rolling_20_session_committed_buy_cap: float
    buy_cost_bps: float = 0.0
    sell_cost_bps: float = 0.0
    target_1_sell_fraction: float = 0.5

    def __post_init__(self) -> None:
        if self.max_positions <= 0:
            raise ValueError("max_positions must be positive")
        caps = (
            self.daily_committed_buy_cap,
            self.rolling_5_session_committed_buy_cap,
            self.rolling_20_session_committed_buy_cap,
        )
        if any(_decimal(value) <= _ZERO for value in caps):
            raise ValueError("committed BUY caps must be positive")
        if not (
            _decimal(self.daily_committed_buy_cap)
            <= _decimal(self.rolling_5_session_committed_buy_cap)
            <= _decimal(self.rolling_20_session_committed_buy_cap)
        ):
            raise ValueError("committed BUY caps must be monotonic across 1/5/20 sessions")
        if _decimal(self.buy_cost_bps) < _ZERO or _decimal(self.sell_cost_bps) < _ZERO:
            raise ValueError("cost bps must be zero or positive")
        fraction = _decimal(self.target_1_sell_fraction)
        if fraction <= _ZERO or fraction >= Decimal("1"):
            raise ValueError("target_1_sell_fraction must be between zero and one")


class _InputProblem(ValueError):
    pass


def _decimal(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise _InputProblem("value is not numeric")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise _InputProblem("value is not numeric") from None
    if not result.is_finite():
        raise _InputProblem("value must be finite")
    return result


def _positive_decimal(value: Any, field: str) -> Decimal:
    try:
        result = _decimal(value)
    except _InputProblem as exc:
        raise _InputProblem(f"{field}:{exc}") from None
    if result <= _ZERO:
        raise _InputProblem(f"{field}:must_be_positive")
    return result


def _positive_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise _InputProblem(f"{field}:must_be_positive_integer")
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise _InputProblem(f"{field}:must_be_positive_integer") from None
    if result <= 0 or str(value).strip() not in {str(result), f"{result}.0"}:
        raise _InputProblem(f"{field}:must_be_positive_integer")
    return result


def _nonnegative_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise _InputProblem(f"{field}:must_be_zero_or_positive_integer")
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise _InputProblem(f"{field}:must_be_zero_or_positive_integer") from None
    if result < 0 or str(value).strip() not in {str(result), f"{result}.0"}:
        raise _InputProblem(f"{field}:must_be_zero_or_positive_integer")
    return result


def _boolean(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise _InputProblem(f"{field}:must_be_boolean")
    return value


def _iso_date(value: Any, field: str) -> str:
    text = str(value or "").strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        raise _InputProblem(f"{field}:must_be_iso_date") from None
    if parsed.isoformat() != text:
        raise _InputProblem(f"{field}:must_be_iso_date")
    return text


def _text(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise _InputProblem(f"{field}:required")
    return text


def _money(value: Decimal) -> float:
    return float(value.quantize(_MONEY_QUANTUM, rounding=ROUND_HALF_UP))


def _cost(notional: Decimal, bps: Decimal) -> Decimal:
    return notional * bps / _BPS


def _normalize_plan(row: Mapping[str, Any], *, prefix: str, entry_price: Decimal) -> dict[str, Any]:
    stop_loss = _positive_decimal(row.get("stop_loss"), f"{prefix}.stop_loss")
    target_1 = _positive_decimal(row.get("target_1"), f"{prefix}.target_1")
    target_2 = _positive_decimal(row.get("target_2"), f"{prefix}.target_2")
    trailing_stop_pct = _positive_decimal(
        row.get("trailing_stop_pct"), f"{prefix}.trailing_stop_pct"
    )
    max_holding_sessions = _positive_int(
        row.get("max_holding_sessions"), f"{prefix}.max_holding_sessions"
    )
    if not stop_loss < entry_price < target_1 < target_2:
        raise _InputProblem(f"{prefix}.price_plan:requires_stop_entry_target1_target2_order")
    if trailing_stop_pct >= Decimal("100"):
        raise _InputProblem(f"{prefix}.trailing_stop_pct:must_be_below_100")
    return {
        "stop_loss": stop_loss,
        "target_1": target_1,
        "target_2": target_2,
        "trailing_stop_pct": trailing_stop_pct,
        "max_holding_sessions": max_holding_sessions,
    }


def _normalize_position(row: Mapping[str, Any], *, prefix: str) -> dict[str, Any]:
    code = _text(row.get("code"), f"{prefix}.code")
    quantity = _positive_int(row.get("quantity"), f"{prefix}.quantity")
    avg_price = _positive_decimal(row.get("avg_price"), f"{prefix}.avg_price")
    plan = _normalize_plan(row, prefix=prefix, entry_price=avg_price)
    opened_on = _iso_date(row.get("opened_on"), f"{prefix}.opened_on")
    holding_sessions = _nonnegative_int(
        row.get("holding_sessions", 0), f"{prefix}.holding_sessions"
    )
    highest_price = _positive_decimal(
        row.get("highest_price", avg_price), f"{prefix}.highest_price"
    )
    if highest_price < avg_price:
        raise _InputProblem(f"{prefix}.highest_price:must_not_be_below_avg_price")
    remaining_buy_cost = _decimal(row.get("remaining_buy_cost", 0))
    if remaining_buy_cost < _ZERO:
        raise _InputProblem(f"{prefix}.remaining_buy_cost:must_be_zero_or_positive")
    return {
        "code": code,
        "quantity": quantity,
        "avg_price": avg_price,
        **plan,
        "opened_on": opened_on,
        "holding_sessions": holding_sessions,
        "highest_price": highest_price,
        "partial_taken": _boolean(row.get("partial_taken", False), f"{prefix}.partial_taken"),
        "remaining_buy_cost": remaining_buy_cost,
        "mark_price": avg_price,
    }


def _normalize_buy(row: Mapping[str, Any], *, prefix: str, initial: bool = False) -> dict[str, Any]:
    order_id = _text(row.get("order_id"), f"{prefix}.order_id")
    code = _text(row.get("code"), f"{prefix}.code")
    quantity = _positive_int(row.get("quantity"), f"{prefix}.quantity")
    limit_price = _positive_decimal(row.get("limit_price"), f"{prefix}.limit_price")
    plan = _normalize_plan(row, prefix=prefix, entry_price=limit_price)
    status = str(row.get("status", "pending" if initial else "filled")).strip().lower()
    if status not in {"filled", "pending"}:
        raise _InputProblem(f"{prefix}.status:must_be_filled_or_pending")
    fill_price = None
    if status == "filled":
        fill_price = _positive_decimal(row.get("fill_price", limit_price), f"{prefix}.fill_price")
        if fill_price > limit_price:
            raise _InputProblem(f"{prefix}.fill_price:must_not_exceed_buy_limit")
    priority = _nonnegative_int(row.get("priority", 0), f"{prefix}.priority")
    if initial:
        submitted_on = _iso_date(row.get("submitted_on"), f"{prefix}.submitted_on")
    else:
        submitted_on = None
    return {
        "order_id": order_id,
        "code": code,
        "quantity": quantity,
        "limit_price": limit_price,
        **plan,
        "status": status,
        "fill_price": fill_price,
        "priority": priority,
        "submitted_on": submitted_on,
    }


def _normalize_bar(row: Mapping[str, Any], *, prefix: str) -> dict[str, Any]:
    code = _text(row.get("code"), f"{prefix}.code")
    open_price = _positive_decimal(row.get("open"), f"{prefix}.open")
    high = _positive_decimal(row.get("high"), f"{prefix}.high")
    low = _positive_decimal(row.get("low"), f"{prefix}.low")
    close = _positive_decimal(row.get("close"), f"{prefix}.close")
    if low > min(open_price, close) or high < max(open_price, close) or low > high:
        raise _InputProblem(f"{prefix}.ohlc:inconsistent")
    return {"code": code, "open": open_price, "high": high, "low": low, "close": close}


def _incomplete_report(blockers: Iterable[str], *, initial_cash: Any) -> dict[str, Any]:
    try:
        cash = _money(_decimal(initial_cash))
    except _InputProblem:
        cash = None
    return {
        "completeness": False,
        "blockers": sorted(set(blockers)),
        "processed_session_count": 0,
        "initial_cash": cash,
        "ending_cash": cash,
        "reserved_cash": None,
        "available_cash": None,
        "ending_equity": None,
        "position_count": None,
        "pending_buy_count": None,
        "events": [],
        "sessions": [],
    }


def replay_account_ledger(
    *,
    initial_cash: float,
    sessions: Iterable[Mapping[str, Any]],
    policy: AccountLedgerReplayPolicy,
    initial_positions: Iterable[Mapping[str, Any]] = (),
    initial_pending_buys: Iterable[Mapping[str, Any]] = (),
    prior_committed_buys: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Replay a deterministic account ledger without touching production consumers.

    Session order is: manage positions from the session OHLC, process existing
    pending-order updates, then accept new BUY orders. This deliberately avoids
    claiming an intraday path for a BUY that has only a daily bar.

    ``prior_committed_buys`` contains one row for every earlier account session,
    including zero-BUY sessions, and excludes orders supplied separately in
    ``initial_pending_buys``. Active pending orders are added to the committed
    ledger from their own ``submitted_on`` date.
    """

    blockers: list[str] = []
    try:
        cash = _decimal(initial_cash)
        if cash < _ZERO:
            raise _InputProblem("initial_cash:must_be_zero_or_positive")
    except _InputProblem as exc:
        return _incomplete_report([str(exc)], initial_cash=initial_cash)

    try:
        position_inputs = list(initial_positions)
    except TypeError:
        return _incomplete_report(
            ["initial_positions:must_be_iterable"], initial_cash=initial_cash
        )
    try:
        pending_inputs = list(initial_pending_buys)
    except TypeError:
        return _incomplete_report(
            ["initial_pending_buys:must_be_iterable"], initial_cash=initial_cash
        )
    try:
        prior_committed_inputs = list(prior_committed_buys)
    except TypeError:
        return _incomplete_report(
            ["prior_committed_buys:must_be_iterable"], initial_cash=initial_cash
        )
    try:
        session_inputs = list(sessions)
    except TypeError:
        return _incomplete_report(["sessions:must_be_iterable"], initial_cash=initial_cash)

    normalized_positions: dict[str, dict[str, Any]] = {}
    for index, raw in enumerate(position_inputs):
        try:
            position = _normalize_position(raw, prefix=f"initial_positions[{index}]")
            if position["code"] in normalized_positions:
                raise _InputProblem(f"initial_positions[{index}].code:duplicate")
            normalized_positions[position["code"]] = position
        except (TypeError, _InputProblem) as exc:
            blockers.append(str(exc))

    normalized_pending: dict[str, dict[str, Any]] = {}
    for index, raw in enumerate(pending_inputs):
        try:
            pending = _normalize_buy(raw, prefix=f"initial_pending_buys[{index}]", initial=True)
            if pending["status"] != "pending":
                raise _InputProblem(f"initial_pending_buys[{index}].status:must_be_pending")
            if pending["order_id"] in normalized_pending:
                raise _InputProblem(f"initial_pending_buys[{index}].order_id:duplicate")
            normalized_pending[pending["order_id"]] = pending
        except (TypeError, _InputProblem) as exc:
            blockers.append(str(exc))

    committed_by_date: dict[str, Decimal] = {}
    for index, raw in enumerate(prior_committed_inputs):
        try:
            session_date = _iso_date(raw.get("date"), f"prior_committed_buys[{index}].date")
            amount = _decimal(raw.get("amount"))
            if amount < _ZERO:
                raise _InputProblem(f"prior_committed_buys[{index}].amount:must_be_zero_or_positive")
            committed_by_date[session_date] = committed_by_date.get(session_date, _ZERO) + amount
        except (AttributeError, _InputProblem) as exc:
            blockers.append(str(exc))

    normalized_sessions: list[dict[str, Any]] = []
    seen_dates: set[str] = set()
    previous_date = ""
    for session_index, raw in enumerate(session_inputs):
        prefix = f"sessions[{session_index}]"
        try:
            session_date = _iso_date(raw.get("date"), f"{prefix}.date")
            if session_date in seen_dates or (previous_date and session_date <= previous_date):
                raise _InputProblem(f"{prefix}.date:must_be_unique_and_strictly_increasing")
            previous_date = session_date
            seen_dates.add(session_date)
            bars: dict[str, dict[str, Any]] = {}
            for bar_index, bar_raw in enumerate(raw.get("bars", ())):
                bar = _normalize_bar(bar_raw, prefix=f"{prefix}.bars[{bar_index}]")
                if bar["code"] in bars:
                    raise _InputProblem(f"{prefix}.bars[{bar_index}].code:duplicate")
                bars[bar["code"]] = bar
            updates: list[dict[str, Any]] = []
            for update_index, update_raw in enumerate(raw.get("pending_updates", ())):
                update_prefix = f"{prefix}.pending_updates[{update_index}]"
                order_id = _text(update_raw.get("order_id"), f"{update_prefix}.order_id")
                status = str(update_raw.get("status") or "").strip().lower()
                if status not in {"filled", "cancelled"}:
                    raise _InputProblem(f"{update_prefix}.status:must_be_filled_or_cancelled")
                fill_price = None
                if status == "filled":
                    fill_price = _positive_decimal(
                        update_raw.get("fill_price"), f"{update_prefix}.fill_price"
                    )
                updates.append({"order_id": order_id, "status": status, "fill_price": fill_price})
            orders = [
                _normalize_buy(order_raw, prefix=f"{prefix}.buy_orders[{order_index}]")
                for order_index, order_raw in enumerate(raw.get("buy_orders", ()))
            ]
            normalized_sessions.append(
                {
                    "date": session_date,
                    "bars": bars,
                    "pending_updates": sorted(updates, key=lambda item: item["order_id"]),
                    "buy_orders": sorted(
                        orders,
                        key=lambda item: (item["priority"], item["code"], item["order_id"]),
                    ),
                }
            )
        except (AttributeError, TypeError, ValueError, _InputProblem) as exc:
            blockers.append(str(exc))

    if not normalized_sessions:
        blockers.append("sessions:at_least_one_complete_session_required")

    position_codes = set(normalized_positions)
    pending_code_list = [row["code"] for row in normalized_pending.values()]
    pending_codes = set(pending_code_list)
    if len(pending_codes) != len(pending_code_list):
        blockers.append("initial_state:duplicate_pending_code")
    duplicate_scope = position_codes & pending_codes
    if duplicate_scope:
        blockers.extend(f"initial_state:position_and_pending_overlap:{code}" for code in duplicate_scope)
    if len(position_codes | pending_codes) > policy.max_positions:
        blockers.append("initial_state:projected_position_count_exceeds_limit")

    buy_cost_bps = _decimal(policy.buy_cost_bps)
    sell_cost_bps = _decimal(policy.sell_cost_bps)
    for pending in normalized_pending.values():
        committed = pending["limit_price"] * pending["quantity"]
        committed_by_date[pending["submitted_on"]] = (
            committed_by_date.get(pending["submitted_on"], _ZERO) + committed
        )
    reserved_cash = sum(
        (
            pending["limit_price"] * pending["quantity"]
            + _cost(pending["limit_price"] * pending["quantity"], buy_cost_bps)
            for pending in normalized_pending.values()
        ),
        _ZERO,
    )
    if reserved_cash > cash:
        blockers.append("initial_state:pending_buy_reservations_exceed_cash")

    committed_dates = sorted(committed_by_date)
    for index, committed_date in enumerate(committed_dates):
        daily = committed_by_date[committed_date]
        rolling_5 = sum(
            (committed_by_date[item] for item in committed_dates[max(0, index - 4) : index + 1]),
            _ZERO,
        )
        rolling_20 = sum(
            (committed_by_date[item] for item in committed_dates[max(0, index - 19) : index + 1]),
            _ZERO,
        )
        if daily > _decimal(policy.daily_committed_buy_cap):
            blockers.append(f"initial_state:daily_committed_buy_cap_exceeded:{committed_date}")
        if rolling_5 > _decimal(policy.rolling_5_session_committed_buy_cap):
            blockers.append(
                f"initial_state:rolling_5_session_committed_buy_cap_exceeded:{committed_date}"
            )
        if rolling_20 > _decimal(policy.rolling_20_session_committed_buy_cap):
            blockers.append(
                f"initial_state:rolling_20_session_committed_buy_cap_exceeded:{committed_date}"
            )

    if blockers:
        return _incomplete_report(blockers, initial_cash=initial_cash)

    positions = normalized_positions
    pending_buys = normalized_pending
    session_calendar = sorted(set(committed_by_date) | {item["date"] for item in normalized_sessions})
    events: list[dict[str, Any]] = []
    session_reports: list[dict[str, Any]] = []
    total_buy_cost = _ZERO
    total_sell_cost = _ZERO
    realized_pnl = _ZERO

    def rolling_committed(current_date: str, window: int) -> Decimal:
        eligible = [item for item in session_calendar if item <= current_date]
        return sum((committed_by_date.get(item, _ZERO) for item in eligible[-window:]), _ZERO)

    def append_event(kind: str, session_date: str, **payload: Any) -> None:
        event = {"date": session_date, "event": kind}
        for key, value in payload.items():
            event[key] = _money(value) if isinstance(value, Decimal) else value
        events.append(event)

    def sell_position(
        *, code: str, quantity: int, price: Decimal, reason: str, session_date: str
    ) -> None:
        nonlocal cash, total_sell_cost, realized_pnl
        position = positions[code]
        quantity_before = position["quantity"]
        gross = price * quantity
        sell_cost = _cost(gross, sell_cost_bps)
        allocated_buy_cost = position["remaining_buy_cost"] * Decimal(quantity) / Decimal(quantity_before)
        pnl = gross - sell_cost - (position["avg_price"] * quantity) - allocated_buy_cost
        cash += gross - sell_cost
        total_sell_cost += sell_cost
        realized_pnl += pnl
        position["quantity"] -= quantity
        position["remaining_buy_cost"] -= allocated_buy_cost
        append_event(
            "sell",
            session_date,
            code=code,
            quantity=quantity,
            price=price,
            reason=reason,
            cost=sell_cost,
            realized_pnl=pnl,
        )
        if position["quantity"] == 0:
            del positions[code]
        elif reason == "target_1":
            position["partial_taken"] = True

    dynamic_blockers: list[str] = []
    for session in normalized_sessions:
        session_date = session["date"]
        bars = session["bars"]

        missing_position_bars = sorted(code for code in positions if code not in bars)
        if missing_position_bars:
            dynamic_blockers.extend(
                f"{session_date}:missing_bar_for_open_position:{code}"
                for code in missing_position_bars
            )
            break

        # Existing positions are managed before same-session BUY fills because
        # daily OHLC does not reveal a reliable intraday order of events.
        for code in sorted(tuple(positions)):
            position = positions[code]
            bar = bars.get(code)
            position["holding_sessions"] += 1
            position["mark_price"] = bar["close"]
            stop_price = position["stop_loss"]
            if position["partial_taken"]:
                trailing_price = position["highest_price"] * (
                    Decimal("1") - position["trailing_stop_pct"] / Decimal("100")
                )
                stop_price = max(stop_price, position["avg_price"], trailing_price)
            if bar["low"] <= stop_price:
                reason = (
                    "trailing_stop"
                    if position["partial_taken"] and stop_price > position["avg_price"]
                    else "break_even_stop"
                    if position["partial_taken"]
                    else "stop_loss"
                )
                sell_position(
                    code=code,
                    quantity=position["quantity"],
                    price=min(bar["open"], stop_price),
                    reason=reason,
                    session_date=session_date,
                )
                continue
            if bar["high"] >= position["target_2"]:
                sell_position(
                    code=code,
                    quantity=position["quantity"],
                    price=position["target_2"],
                    reason="target_2",
                    session_date=session_date,
                )
                continue
            if not position["partial_taken"] and bar["high"] >= position["target_1"]:
                sell_quantity = max(
                    1,
                    int(Decimal(position["quantity"]) * _decimal(policy.target_1_sell_fraction)),
                )
                sell_position(
                    code=code,
                    quantity=sell_quantity,
                    price=position["target_1"],
                    reason="target_1",
                    session_date=session_date,
                )
                if code in positions:
                    positions[code]["highest_price"] = max(
                        positions[code]["highest_price"], bar["high"]
                    )
                continue
            position["highest_price"] = max(position["highest_price"], bar["high"])
            if position["holding_sessions"] >= position["max_holding_sessions"]:
                sell_position(
                    code=code,
                    quantity=position["quantity"],
                    price=bar["close"],
                    reason="max_holding_sessions",
                    session_date=session_date,
                )
        if dynamic_blockers:
            break

        for update in session["pending_updates"]:
            pending = pending_buys.get(update["order_id"])
            if pending is None:
                dynamic_blockers.append(
                    f"{session_date}:pending_update_unknown_order:{update['order_id']}"
                )
                break
            if update["status"] == "cancelled":
                del pending_buys[update["order_id"]]
                append_event(
                    "buy_cancel",
                    session_date,
                    order_id=update["order_id"],
                    code=pending["code"],
                )
                continue
            fill_price = update["fill_price"]
            if fill_price > pending["limit_price"]:
                dynamic_blockers.append(
                    f"{session_date}:pending_fill_above_limit:{update['order_id']}"
                )
                break
            if pending["code"] in positions:
                dynamic_blockers.append(
                    f"{session_date}:pending_fill_overlaps_position:{pending['code']}"
                )
                break
            gross = fill_price * pending["quantity"]
            buy_cost = _cost(gross, buy_cost_bps)
            if gross + buy_cost > cash:
                dynamic_blockers.append(
                    f"{session_date}:pending_fill_exceeds_cash:{update['order_id']}"
                )
                break
            cash -= gross + buy_cost
            total_buy_cost += buy_cost
            positions[pending["code"]] = {
                **pending,
                "avg_price": fill_price,
                "opened_on": session_date,
                "holding_sessions": 0,
                "highest_price": fill_price,
                "partial_taken": False,
                "remaining_buy_cost": buy_cost,
                "mark_price": fill_price,
            }
            del pending_buys[update["order_id"]]
            append_event(
                "buy_fill",
                session_date,
                order_id=update["order_id"],
                code=pending["code"],
                quantity=pending["quantity"],
                price=fill_price,
                cost=buy_cost,
                source="pending_update",
            )
        if dynamic_blockers:
            break

        for order in session["buy_orders"]:
            code = order["code"]
            order_id = order["order_id"]
            committed = order["limit_price"] * order["quantity"]
            projected_codes = set(positions) | {item["code"] for item in pending_buys.values()}
            block_reason = None
            if order_id in pending_buys:
                block_reason = "duplicate_order_id"
            elif code in projected_codes:
                block_reason = "existing_or_pending_position"
            elif len(projected_codes) >= policy.max_positions:
                block_reason = "max_positions"
            elif committed_by_date.get(session_date, _ZERO) + committed > _decimal(
                policy.daily_committed_buy_cap
            ):
                block_reason = "daily_committed_buy_cap"
            elif rolling_committed(session_date, 5) + committed > _decimal(
                policy.rolling_5_session_committed_buy_cap
            ):
                block_reason = "rolling_5_session_committed_buy_cap"
            elif rolling_committed(session_date, 20) + committed > _decimal(
                policy.rolling_20_session_committed_buy_cap
            ):
                block_reason = "rolling_20_session_committed_buy_cap"
            required_cash = committed + _cost(committed, buy_cost_bps)
            current_reserved = sum(
                (
                    item["limit_price"] * item["quantity"]
                    + _cost(item["limit_price"] * item["quantity"], buy_cost_bps)
                    for item in pending_buys.values()
                ),
                _ZERO,
            )
            if block_reason is None and required_cash > cash - current_reserved:
                block_reason = "available_cash"
            if block_reason is not None:
                append_event(
                    "buy_blocked",
                    session_date,
                    order_id=order_id,
                    code=code,
                    committed_notional=committed,
                    reason=block_reason,
                )
                continue

            committed_by_date[session_date] = committed_by_date.get(session_date, _ZERO) + committed
            if order["status"] == "pending":
                order["submitted_on"] = session_date
                pending_buys[order_id] = order
                append_event(
                    "buy_pending",
                    session_date,
                    order_id=order_id,
                    code=code,
                    quantity=order["quantity"],
                    limit_price=order["limit_price"],
                    committed_notional=committed,
                    reserved_cash=required_cash,
                )
                continue

            fill_price = order["fill_price"]
            gross = fill_price * order["quantity"]
            buy_cost = _cost(gross, buy_cost_bps)
            cash -= gross + buy_cost
            total_buy_cost += buy_cost
            positions[code] = {
                **order,
                "avg_price": fill_price,
                "opened_on": session_date,
                "holding_sessions": 0,
                "highest_price": fill_price,
                "partial_taken": False,
                "remaining_buy_cost": buy_cost,
                "mark_price": fill_price,
            }
            append_event(
                "buy_fill",
                session_date,
                order_id=order_id,
                code=code,
                quantity=order["quantity"],
                price=fill_price,
                committed_notional=committed,
                cost=buy_cost,
                source="new_order",
            )

        reserved_cash = sum(
            (
                item["limit_price"] * item["quantity"]
                + _cost(item["limit_price"] * item["quantity"], buy_cost_bps)
                for item in pending_buys.values()
            ),
            _ZERO,
        )
        session_reports.append(
            {
                "date": session_date,
                "cash": _money(cash),
                "reserved_cash": _money(reserved_cash),
                "available_cash": _money(cash - reserved_cash),
                "position_count": len(positions),
                "projected_position_count": len(
                    set(positions) | {item["code"] for item in pending_buys.values()}
                ),
                "pending_buy_count": len(pending_buys),
                "committed_buy": {
                    "daily": _money(committed_by_date.get(session_date, _ZERO)),
                    "rolling_5_sessions": _money(rolling_committed(session_date, 5)),
                    "rolling_20_sessions": _money(rolling_committed(session_date, 20)),
                },
            }
        )

    if dynamic_blockers:
        reserved_cash = sum(
            (
                item["limit_price"] * item["quantity"]
                + _cost(item["limit_price"] * item["quantity"], buy_cost_bps)
                for item in pending_buys.values()
            ),
            _ZERO,
        )
        return {
            "completeness": False,
            "blockers": sorted(set(dynamic_blockers)),
            "processed_session_count": len(session_reports),
            "initial_cash": _money(_decimal(initial_cash)),
            "ending_cash": _money(cash),
            "reserved_cash": _money(reserved_cash),
            "available_cash": _money(cash - reserved_cash),
            "ending_equity": None,
            "position_count": len(positions),
            "pending_buy_count": len(pending_buys),
            "events": events,
            "sessions": session_reports,
        }

    reserved_cash = sum(
        (
            item["limit_price"] * item["quantity"]
            + _cost(item["limit_price"] * item["quantity"], buy_cost_bps)
            for item in pending_buys.values()
        ),
        _ZERO,
    )
    market_value = sum(
        (position["mark_price"] * position["quantity"] for position in positions.values()),
        _ZERO,
    )
    position_rows = [
        {
            "code": code,
            "quantity": position["quantity"],
            "avg_price": _money(position["avg_price"]),
            "mark_price": _money(position["mark_price"]),
            "stop_loss": _money(position["stop_loss"]),
            "target_1": _money(position["target_1"]),
            "target_2": _money(position["target_2"]),
            "highest_price": _money(position["highest_price"]),
            "partial_taken": position["partial_taken"],
            "holding_sessions": position["holding_sessions"],
            "max_holding_sessions": position["max_holding_sessions"],
        }
        for code, position in sorted(positions.items())
    ]
    pending_rows = [
        {
            "order_id": order_id,
            "code": pending["code"],
            "quantity": pending["quantity"],
            "limit_price": _money(pending["limit_price"]),
            "submitted_on": pending["submitted_on"],
            "reserved_cash": _money(
                pending["limit_price"] * pending["quantity"]
                + _cost(pending["limit_price"] * pending["quantity"], buy_cost_bps)
            ),
        }
        for order_id, pending in sorted(pending_buys.items())
    ]
    return {
        "completeness": True,
        "blockers": [],
        "processed_session_count": len(session_reports),
        "initial_cash": _money(_decimal(initial_cash)),
        "ending_cash": _money(cash),
        "reserved_cash": _money(reserved_cash),
        "available_cash": _money(cash - reserved_cash),
        "market_value": _money(market_value),
        "ending_equity": _money(cash + market_value),
        "position_count": len(positions),
        "projected_position_count": len(
            set(positions) | {item["code"] for item in pending_buys.values()}
        ),
        "pending_buy_count": len(pending_buys),
        "realized_pnl": _money(realized_pnl),
        "costs": {
            "buy": _money(total_buy_cost),
            "sell": _money(total_sell_cost),
            "total": _money(total_buy_cost + total_sell_cost),
        },
        "positions": position_rows,
        "pending_buys": pending_rows,
        "committed_buy_by_session": [
            {"date": session_date, "amount": _money(committed_by_date.get(session_date, _ZERO))}
            for session_date in session_calendar
        ],
        "events": events,
        "sessions": session_reports,
    }


__all__ = [
    "AccountLedgerReplayPolicy",
    "replay_account_ledger",
]
