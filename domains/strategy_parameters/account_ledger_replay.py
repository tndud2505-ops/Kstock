from __future__ import annotations

from dataclasses import dataclass
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable, Mapping

from domains.execution.order_logic_domain import existing_position_top_up_context


_ZERO = Decimal("0")
_BPS = Decimal("10000")
_MONEY_QUANTUM = Decimal("0.000001")


@dataclass(frozen=True)
class AccountLedgerReplayPolicy:
    """Policy inputs for a research-only, stateful account replay.

    Money usage is filled notional plus working reservations. Cancellation
    releases unfilled money, not the accepted-order event/count. Completed
    SELL proceeds recycle rolling capacity from the next session only.
    """

    max_positions: int
    daily_committed_buy_cap: float
    rolling_5_session_committed_buy_cap: float
    rolling_20_session_committed_buy_cap: float
    buy_cost_bps: float = 0.0
    sell_cost_bps: float = 0.0
    target_1_sell_fraction: float = 0.5
    planning_capital_krw: float | None = None
    strategy_remaining_capital_stop_krw: float = 500_000.0
    minimum_position_notional_krw: float = 0.0
    shortterm_max_positions: int | None = None
    longterm_max_positions: int | None = None

    def __post_init__(self) -> None:
        if self.planning_capital_krw is not None:
            _positive_decimal(self.planning_capital_krw, "planning_capital_krw")
        if _decimal(self.strategy_remaining_capital_stop_krw) < _ZERO or _decimal(self.minimum_position_notional_krw) < _ZERO:
            raise ValueError("capital floor and minimum position must be nonnegative")
        if self.max_positions <= 0:
            raise ValueError("max_positions must be positive")
        for field, value in (
            ("shortterm_max_positions", self.shortterm_max_positions),
            ("longterm_max_positions", self.longterm_max_positions),
        ):
            if value is not None and (
                isinstance(value, bool) or int(value) <= 0 or float(value) != int(value)
            ):
                raise ValueError(f"{field} must be a positive integer")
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


def _strategy_scope(row: Mapping[str, Any], *, prefix: str) -> str:
    value = row.get("strategy_scope", row.get("lane"))
    scope = str(value or "unscoped").strip().lower()
    if scope not in {"shortterm", "longterm", "unscoped"}:
        raise _InputProblem(f"{prefix}.strategy_scope:invalid")
    return scope


def _event_scope(scope: Any) -> dict[str, str]:
    normalized = str(scope or "unscoped")
    return {} if normalized == "unscoped" else {"strategy_scope": normalized}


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
        "strategy_scope": _strategy_scope(row, prefix=prefix),
        "quantity": quantity,
        "avg_price": avg_price,
        **plan,
        "opened_on": opened_on,
        "holding_sessions": holding_sessions,
        "highest_price": highest_price,
        "partial_taken": _boolean(row.get("partial_taken", False), f"{prefix}.partial_taken"),
        "remaining_buy_cost": remaining_buy_cost,
        "mark_price": avg_price,
        "partial_fill_cleanup_required": _boolean(row.get("partial_fill_cleanup_required", False), f"{prefix}.partial_fill_cleanup_required"),
        "partial_fill_below_minimum_notional": _boolean(row.get("partial_fill_below_minimum_notional", False), f"{prefix}.partial_fill_below_minimum_notional"),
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
        "strategy_scope": _strategy_scope(row, prefix=prefix),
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
    session_cap_overrides: Mapping[str, Mapping[str, Any]] | None = None,
    session_cap_ratio_overrides: Mapping[str, Mapping[str, Any]] | None = None,
    session_allocation_overrides: Mapping[str, Mapping[str, Any]] | None = None,
    session_max_position_overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Replay a deterministic account ledger without touching production consumers.

    Session order is: manage positions from the session OHLC, process existing
    pending-order updates, then accept new BUY orders. This deliberately avoids
    claiming an intraday path for a BUY that has only a daily bar.

    ``prior_committed_buys`` contains one row for every earlier account session,
    including zero-BUY sessions, and excludes orders supplied separately in
    ``initial_pending_buys``. Active pending orders are added to the committed
    ledger from their own ``submitted_on`` date.

    Ratio overrides are converted to money caps from each session's actual
    starting equity. Allocation overrides additionally derive the effective
    target/ceiling gap from the candidate ledger's positions and working BUY
    reservations at the start of every session. That makes later caps follow
    the candidate's own prior fills instead of a pre-supplied exposure ratio.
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

    normalized_cap_overrides: dict[str, dict[str, Decimal]] = {}
    if session_cap_overrides is not None:
        if not isinstance(session_cap_overrides, Mapping):
            blockers.append("session_cap_overrides:must_be_mapping")
        else:
            for raw_date, raw_caps in session_cap_overrides.items():
                try:
                    cap_date = _iso_date(raw_date, "session_cap_overrides.date")
                    if not isinstance(raw_caps, Mapping):
                        raise _InputProblem(
                            f"session_cap_overrides[{cap_date}]:must_be_mapping"
                        )
                    daily = _decimal(raw_caps.get("daily_committed_buy_cap"))
                    rolling_5 = _decimal(
                        raw_caps.get("rolling_5_session_committed_buy_cap")
                    )
                    rolling_20 = _decimal(
                        raw_caps.get("rolling_20_session_committed_buy_cap")
                    )
                    if any(value < _ZERO for value in (daily, rolling_5, rolling_20)):
                        raise _InputProblem(
                            f"session_cap_overrides[{cap_date}]:caps_must_be_zero_or_positive"
                        )
                    if not daily <= rolling_5 <= rolling_20:
                        raise _InputProblem(
                            f"session_cap_overrides[{cap_date}]:caps_must_be_monotonic"
                        )
                    normalized_cap_overrides[cap_date] = {
                        "daily_committed_buy_cap": daily,
                        "rolling_5_session_committed_buy_cap": rolling_5,
                        "rolling_20_session_committed_buy_cap": rolling_20,
                    }
                except _InputProblem as exc:
                    blockers.append(str(exc))

    normalized_cap_ratio_overrides: dict[str, dict[str, Decimal]] = {}
    if session_cap_ratio_overrides is not None:
        if not isinstance(session_cap_ratio_overrides, Mapping):
            blockers.append("session_cap_ratio_overrides:must_be_mapping")
        else:
            for raw_date, raw_ratios in session_cap_ratio_overrides.items():
                try:
                    ratio_date = _iso_date(
                        raw_date,
                        "session_cap_ratio_overrides.date",
                    )
                    if not isinstance(raw_ratios, Mapping):
                        raise _InputProblem(
                            f"session_cap_ratio_overrides[{ratio_date}]:must_be_mapping"
                        )
                    daily = _decimal(raw_ratios.get("daily_committed_buy_cap_ratio"))
                    rolling_5 = _decimal(
                        raw_ratios.get("rolling_5_session_committed_buy_cap_ratio")
                    )
                    rolling_20 = _decimal(
                        raw_ratios.get("rolling_20_session_committed_buy_cap_ratio")
                    )
                    if any(value < _ZERO for value in (daily, rolling_5, rolling_20)):
                        raise _InputProblem(
                            f"session_cap_ratio_overrides[{ratio_date}]:ratios_must_be_zero_or_positive"
                        )
                    if not daily <= rolling_5 <= rolling_20:
                        raise _InputProblem(
                            f"session_cap_ratio_overrides[{ratio_date}]:ratios_must_be_monotonic"
                        )
                    normalized_cap_ratio_overrides[ratio_date] = {
                        "daily_committed_buy_cap_ratio": daily,
                        "rolling_5_session_committed_buy_cap_ratio": rolling_5,
                        "rolling_20_session_committed_buy_cap_ratio": rolling_20,
                    }
                except _InputProblem as exc:
                    blockers.append(str(exc))

    normalized_allocation_overrides: dict[str, dict[str, Decimal]] = {}
    if session_allocation_overrides is not None:
        if not isinstance(session_allocation_overrides, Mapping):
            blockers.append("session_allocation_overrides:must_be_mapping")
        else:
            for raw_date, raw_allocation in session_allocation_overrides.items():
                try:
                    allocation_date = _iso_date(
                        raw_date,
                        "session_allocation_overrides.date",
                    )
                    if not isinstance(raw_allocation, Mapping):
                        raise _InputProblem(
                            f"session_allocation_overrides[{allocation_date}]:must_be_mapping"
                        )
                    fields = {
                        field: _decimal(raw_allocation.get(field))
                        for field in (
                            "target_exposure_ratio",
                            "ceiling_ratio",
                            "daily_hard_buy_ratio",
                            "rolling_5_buy_ratio",
                            "rolling_20_buy_ratio",
                            "ramp_sessions",
                        )
                    }
                    ratio_fields = tuple(field for field in fields if field != "ramp_sessions")
                    if any(
                        fields[field] < _ZERO or fields[field] > Decimal("1")
                        for field in ratio_fields
                    ):
                        raise _InputProblem(
                            f"session_allocation_overrides[{allocation_date}]:ratios_must_be_between_zero_and_one"
                        )
                    if fields["ramp_sessions"] <= _ZERO:
                        raise _InputProblem(
                            f"session_allocation_overrides[{allocation_date}]:ramp_sessions_must_be_positive"
                        )
                    if fields["target_exposure_ratio"] > fields["ceiling_ratio"]:
                        raise _InputProblem(
                            f"session_allocation_overrides[{allocation_date}]:target_must_not_exceed_ceiling"
                        )
                    if not (
                        fields["daily_hard_buy_ratio"]
                        <= fields["rolling_5_buy_ratio"]
                        <= fields["rolling_20_buy_ratio"]
                    ):
                        raise _InputProblem(
                            f"session_allocation_overrides[{allocation_date}]:buy_ratios_must_be_monotonic"
                        )
                    normalized_allocation_overrides[allocation_date] = fields
                except _InputProblem as exc:
                    blockers.append(str(exc))

    normalized_max_position_overrides: dict[str, int] = {}
    if session_max_position_overrides is not None:
        if not isinstance(session_max_position_overrides, Mapping):
            blockers.append("session_max_position_overrides:must_be_mapping")
        else:
            for raw_date, raw_limit in session_max_position_overrides.items():
                try:
                    limit_date = _iso_date(
                        raw_date,
                        "session_max_position_overrides.date",
                    )
                    if isinstance(raw_limit, bool):
                        raise _InputProblem(
                            f"session_max_position_overrides[{limit_date}]:must_be_positive_integer"
                        )
                    limit = int(raw_limit)
                    if limit <= 0 or float(raw_limit) != float(limit):
                        raise _InputProblem(
                            f"session_max_position_overrides[{limit_date}]:must_be_positive_integer"
                        )
                    normalized_max_position_overrides[limit_date] = limit
                except (TypeError, ValueError, _InputProblem) as exc:
                    blockers.append(str(exc))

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
                if status not in {"filled", "cancelled", "partially_filled"}:
                    raise _InputProblem(f"{update_prefix}.status:unsupported")
                fill_price = None
                if status != "cancelled" or update_raw.get("fill_price") is not None:
                    fill_price = _positive_decimal(
                        update_raw.get("fill_price"), f"{update_prefix}.fill_price"
                    )
                filled_quantity = (
                    _nonnegative_int(update_raw["filled_quantity"], f"{update_prefix}.filled_quantity")
                    if "filled_quantity" in update_raw else None
                )
                if status == "partially_filled" and filled_quantity is None:
                    raise _InputProblem(f"{update_prefix}.filled_quantity:required_cumulative_quantity")
                updates.append({"order_id": order_id, "status": status, "fill_price": fill_price, "filled_quantity": filled_quantity})
            orders = [
                _normalize_buy(order_raw, prefix=f"{prefix}.buy_orders[{order_index}]")
                for order_index, order_raw in enumerate(raw.get("buy_orders", ()))
            ]
            research_intents: list[dict[str, Any]] = []
            for intent_index, intent_raw in enumerate(raw.get("research_intents", ())):
                intent_prefix = f"{prefix}.research_intents[{intent_index}]"
                if not isinstance(intent_raw, Mapping):
                    raise _InputProblem(f"{intent_prefix}:must_be_mapping")
                action = str(intent_raw.get("action") or "").upper()
                if action != "RESEARCH_BUY_INTENT":
                    raise _InputProblem(
                        f"{intent_prefix}.action:must_be_research_buy_intent"
                    )
                if (
                    intent_raw.get("hypothetical") is not True
                    or intent_raw.get("broker_order") is not False
                ):
                    raise _InputProblem(
                        f"{intent_prefix}:hypothetical_nonbroker_contract_required"
                    )
                lane = str(intent_raw.get("lane") or "").lower()
                if lane not in {"shortterm", "longterm"}:
                    raise _InputProblem(f"{intent_prefix}.lane:invalid")
                normalized_intent = {
                    "intent_id": _text(
                        intent_raw.get("intent_id"),
                        f"{intent_prefix}.intent_id",
                    ),
                    "code": _text(
                        intent_raw.get("code"),
                        f"{intent_prefix}.code",
                    ),
                    "lane": lane,
                    "action": action,
                    "hypothetical": True,
                    "broker_order": False,
                    "priority": int(intent_raw.get("priority") or 0),
                    "entry_max": (
                        _positive_decimal(
                            intent_raw.get("entry_max"),
                            f"{intent_prefix}.entry_max",
                        )
                        if intent_raw.get("entry_max") not in (None, "")
                        else None
                    ),
                    "stop_loss": (
                        _positive_decimal(
                            intent_raw.get("stop_loss"),
                            f"{intent_prefix}.stop_loss",
                        )
                        if intent_raw.get("stop_loss") not in (None, "")
                        else None
                    ),
                    "stop_loss_pct": _positive_decimal(
                        intent_raw.get("stop_loss_pct"),
                        f"{intent_prefix}.stop_loss_pct",
                    ),
                    "target_1_r_multiple": _positive_decimal(
                        intent_raw.get("target_1_r_multiple"),
                        f"{intent_prefix}.target_1_r_multiple",
                    ),
                    "target_2_r_multiple": _positive_decimal(
                        intent_raw.get("target_2_r_multiple"),
                        f"{intent_prefix}.target_2_r_multiple",
                    ),
                    "trailing_stop_pct": _positive_decimal(
                        intent_raw.get("trailing_stop_pct"),
                        f"{intent_prefix}.trailing_stop_pct",
                    ),
                    "max_holding_sessions": _positive_int(
                        intent_raw.get("max_holding_sessions"),
                        f"{intent_prefix}.max_holding_sessions",
                    ),
                }
                research_intents.append(normalized_intent)
            normalized_sessions.append(
                {
                    "date": session_date,
                    "bars": bars,
                    "pending_updates": sorted(updates, key=lambda item: item["order_id"]),
                    "buy_orders": sorted(
                        orders,
                        key=lambda item: (item["priority"], item["code"], item["order_id"]),
                    ),
                    "research_intents": sorted(
                        research_intents,
                        key=lambda item: (
                            item["priority"],
                            item["lane"],
                            item["code"],
                            item["intent_id"],
                        ),
                    ),
                }
            )
        except (AttributeError, TypeError, ValueError, _InputProblem) as exc:
            blockers.append(str(exc))

    if not normalized_sessions:
        blockers.append("sessions:at_least_one_complete_session_required")
    unknown_ratio_dates = sorted(
        set(normalized_cap_ratio_overrides)
        - {item["date"] for item in normalized_sessions}
    )
    blockers.extend(
        f"session_cap_ratio_overrides:unknown_session:{session_date}"
        for session_date in unknown_ratio_dates
    )
    unknown_allocation_dates = sorted(
        set(normalized_allocation_overrides)
        - {item["date"] for item in normalized_sessions}
    )
    blockers.extend(
        f"session_allocation_overrides:unknown_session:{session_date}"
        for session_date in unknown_allocation_dates
    )

    position_codes = set(normalized_positions)
    pending_code_list = [row["code"] for row in normalized_pending.values()]
    pending_codes = set(pending_code_list)
    if len(pending_codes) != len(pending_code_list):
        blockers.append("initial_state:duplicate_pending_code")
    duplicate_scope = position_codes & pending_codes
    if duplicate_scope:
        blockers.extend(f"initial_state:position_and_pending_overlap:{code}" for code in duplicate_scope)
    first_session_date = (
        normalized_sessions[0]["date"] if normalized_sessions else None
    )
    initial_max_positions = min(
        policy.max_positions,
        normalized_max_position_overrides.get(
            first_session_date,
            policy.max_positions,
        ),
    )
    if len(position_codes | pending_codes) > initial_max_positions:
        blockers.append("initial_state:projected_position_count_exceeds_limit")
    for scope, limit in (
        ("shortterm", policy.shortterm_max_positions),
        ("longterm", policy.longterm_max_positions),
    ):
        if limit is None:
            continue
        scoped_codes = {
            code
            for code, position in normalized_positions.items()
            if position["strategy_scope"] == scope
        } | {
            pending["code"]
            for pending in normalized_pending.values()
            if pending["strategy_scope"] == scope
        }
        if len(scoped_codes) > limit:
            blockers.append(
                f"initial_state:{scope}_projected_position_count_exceeds_limit"
            )

    buy_cost_bps = _decimal(policy.buy_cost_bps)
    sell_cost_bps = _decimal(policy.sell_cost_bps)

    active_ratio_caps: dict[str, dict[str, Decimal]] = {}

    def cap_for(session_date: str, field: str, default: float) -> Decimal:
        dynamic = active_ratio_caps.get(session_date, {}).get(field)
        safety = normalized_cap_overrides.get(session_date, {}).get(field)
        if dynamic is not None and safety is not None:
            return min(dynamic, safety)
        if dynamic is not None:
            return dynamic
        if safety is not None:
            return safety
        return _decimal(default)

    def max_positions_for(session_date: str) -> int:
        return min(
            policy.max_positions,
            normalized_max_position_overrides.get(
                session_date,
                policy.max_positions,
            ),
        )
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
        if daily > cap_for(
            committed_date,
            "daily_committed_buy_cap",
            policy.daily_committed_buy_cap,
        ):
            blockers.append(f"initial_state:daily_committed_buy_cap_exceeded:{committed_date}")
        if rolling_5 > cap_for(
            committed_date,
            "rolling_5_session_committed_buy_cap",
            policy.rolling_5_session_committed_buy_cap,
        ):
            blockers.append(
                f"initial_state:rolling_5_session_committed_buy_cap_exceeded:{committed_date}"
            )
        if rolling_20 > cap_for(
            committed_date,
            "rolling_20_session_committed_buy_cap",
            policy.rolling_20_session_committed_buy_cap,
        ):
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
    recycled_sell_by_date: dict[str, Decimal] = {}
    total_buy_cost = _ZERO
    total_sell_cost = _ZERO
    realized_pnl = _ZERO
    terminal_updates: dict[str, dict[str, Any]] = {}
    accepted_order_ids = set(pending_buys)

    def apply_buy_fill(order: dict[str, Any], quantity: int, price: Decimal, cost: Decimal, session_date: str) -> None:
        existing = positions.get(order["code"])
        if existing is not None:
            total_quantity = existing["quantity"] + quantity
            existing["avg_price"] = (
                (existing["avg_price"] * existing["quantity"] + price * quantity) / total_quantity
            ).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            existing["quantity"] = total_quantity
            existing["highest_price"] = max(existing["highest_price"], price)
            existing["remaining_buy_cost"] += cost
            # Session OHLC already marked the existing holding before fills.
        else:
            positions[order["code"]] = {
                **order, "quantity": quantity, "avg_price": price,
                "strategy_scope": order.get("research_lane")
                or order.get("strategy_scope")
                or "unscoped",
                "opened_on": session_date, "holding_sessions": 0,
                "highest_price": price, "partial_taken": False,
                "remaining_buy_cost": cost,
                "mark_price": bars[order["code"]]["close"] if order["code"] in bars else price,
            }

    def rolling_committed(current_date: str, window: int) -> Decimal:
        eligible = [item for item in session_calendar if item <= current_date]
        window_dates = eligible[-window:]
        gross = sum((committed_by_date.get(item, _ZERO) for item in window_dates), _ZERO)
        recycled = sum(
            (
                recycled_sell_by_date.get(item, _ZERO)
                for item in window_dates
                if item < current_date
            ),
            _ZERO,
        )
        return max(_ZERO, gross - recycled)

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
        released_capital = gross
        recycled_sell_by_date[session_date] = (
            recycled_sell_by_date.get(session_date, _ZERO) + released_capital
        )
        position["quantity"] -= quantity
        position["remaining_buy_cost"] -= allocated_buy_cost
        append_event(
            "sell",
            session_date,
            code=code,
            **_event_scope(position.get("strategy_scope")),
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
        starting_market_value = sum(
            (
                position["mark_price"] * position["quantity"]
                for position in positions.values()
            ),
            _ZERO,
        )
        starting_equity = cash + starting_market_value
        starting_reserved_notional = sum(
            (
                pending["limit_price"] * pending["quantity"]
                for pending in pending_buys.values()
            ),
            _ZERO,
        )
        starting_committed_exposure = (
            starting_market_value + starting_reserved_notional
        )
        allocation_capital = starting_equity
        if policy.planning_capital_krw is not None:
            allocation_capital = _decimal(policy.planning_capital_krw)
            starting_committed_exposure = sum(
                (position["avg_price"] * position["quantity"] for position in positions.values()), _ZERO
            ) + starting_reserved_notional
        starting_exposure_ratio = (
            starting_committed_exposure / allocation_capital
            if allocation_capital > _ZERO
            else Decimal("1") if starting_committed_exposure > _ZERO else _ZERO
        )
        allocation_override = normalized_allocation_overrides.get(session_date)
        allocation_cap_evidence: dict[str, Any] | None = None
        if allocation_override is not None:
            target = allocation_override["target_exposure_ratio"]
            ceiling = allocation_override["ceiling_ratio"]
            exposure_gap = max(
                _ZERO,
                min(target - starting_exposure_ratio, ceiling - starting_exposure_ratio),
            )
            ramp_cap = target / allocation_override["ramp_sessions"]
            effective_daily = min(
                allocation_override["daily_hard_buy_ratio"],
                exposure_gap,
            )
            effective_rolling_5 = allocation_override["rolling_5_buy_ratio"]
            effective_rolling_20 = allocation_override["rolling_20_buy_ratio"]
            active_ratio_caps[session_date] = {
                "daily_committed_buy_cap": allocation_capital * effective_daily,
                "rolling_5_session_committed_buy_cap": (
                    allocation_capital * effective_rolling_5
                ),
                "rolling_20_session_committed_buy_cap": (
                    allocation_capital * effective_rolling_20
                ),
            }
            allocation_cap_evidence = {
                "allocation_capital_krw": _money(allocation_capital),
                "exposure_basis": "cost" if policy.planning_capital_krw is not None else "market_value",
                "starting_committed_exposure": _money(starting_committed_exposure),
                "starting_exposure_ratio": float(starting_exposure_ratio),
                "target_exposure_ratio": float(target),
                "ceiling_ratio": float(ceiling),
                "available_exposure_gap_ratio": float(exposure_gap),
                "ramp_buy_cap_ratio": float(ramp_cap),
                "effective_daily_buy_cap_ratio": float(effective_daily),
                "effective_rolling_5_buy_cap_ratio": float(effective_rolling_5),
                "effective_rolling_20_buy_cap_ratio": float(effective_rolling_20),
            }
        ratios = normalized_cap_ratio_overrides.get(session_date)
        if ratios is not None and allocation_override is None:
            active_ratio_caps[session_date] = {
                "daily_committed_buy_cap": (
                    allocation_capital * ratios["daily_committed_buy_cap_ratio"]
                ),
                "rolling_5_session_committed_buy_cap": (
                    allocation_capital
                    * ratios["rolling_5_session_committed_buy_cap_ratio"]
                ),
                "rolling_20_session_committed_buy_cap": (
                    allocation_capital
                    * ratios["rolling_20_session_committed_buy_cap_ratio"]
                ),
            }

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
            if position.get("partial_fill_cleanup_required"):
                if not any(item["code"] == code for item in pending_buys.values()):
                    sell_position(code=code, quantity=position["quantity"], price=bar["open"],
                                  reason="under_minimum_partial_fill_cleanup", session_date=session_date)
                continue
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
                if terminal_updates.get(update["order_id"]) == update:
                    continue
                dynamic_blockers.append(
                    f"{session_date}:pending_update_unknown_order:{update['order_id']}"
                )
                break
            original_qty = pending.get("original_quantity", pending["quantity"])
            prior_filled = pending.get("filled_quantity", 0)
            prior_notional = pending.get("filled_notional", _ZERO)
            cumulative_qty = update["filled_quantity"]
            if cumulative_qty is None:
                cumulative_qty = original_qty if update["status"] == "filled" else prior_filled
            if not prior_filled <= cumulative_qty <= original_qty or (
                update["status"] == "filled" and cumulative_qty != original_qty
            ) or (update["status"] == "partially_filled" and not 0 < cumulative_qty < original_qty):
                dynamic_blockers.append(f"{session_date}:invalid_cumulative_fill:{update['order_id']}")
                break
            cumulative_notional = (
                update["fill_price"] * cumulative_qty
                if update["fill_price"] is not None else prior_notional
            )
            delta_qty = cumulative_qty - prior_filled
            gross = cumulative_notional - prior_notional
            if (delta_qty == 0 and gross != _ZERO) or (delta_qty > 0 and (gross <= _ZERO or update["fill_price"] is None)):
                dynamic_blockers.append(f"{session_date}:invalid_cumulative_fill_price:{update['order_id']}")
                break
            fill_price = gross / delta_qty if delta_qty else pending["limit_price"]
            if fill_price > pending["limit_price"]:
                dynamic_blockers.append(
                    f"{session_date}:pending_fill_above_limit:{update['order_id']}"
                )
                break
            if pending["code"] in positions and not (pending.get("is_top_up") or prior_filled):
                dynamic_blockers.append(
                    f"{session_date}:pending_fill_overlaps_position:{pending['code']}"
                )
                break
            buy_cost = _cost(gross, buy_cost_bps)
            other_reserved = sum((item["limit_price"] * item["quantity"] + _cost(item["limit_price"] * item["quantity"], buy_cost_bps)
                                  for order_id, item in pending_buys.items() if order_id != update["order_id"]), _ZERO)
            if gross + buy_cost > cash - other_reserved:
                dynamic_blockers.append(
                    f"{session_date}:pending_fill_exceeds_cash:{update['order_id']}"
                )
                break
            cash -= gross + buy_cost
            total_buy_cost += buy_cost
            remaining_qty = original_qty - cumulative_qty
            old_usage = prior_notional + pending["quantity"] * pending["limit_price"]
            new_usage = cumulative_notional + (remaining_qty * pending["limit_price"] if update["status"] != "cancelled" else _ZERO)
            committed_by_date[pending["submitted_on"]] += new_usage - old_usage
            if delta_qty:
                apply_buy_fill(pending, delta_qty, fill_price, buy_cost, session_date)
                append_event("buy_fill", session_date, order_id=update["order_id"], code=pending["code"],
                             quantity=delta_qty, price=fill_price, cost=buy_cost, source="pending_update")
            pending.update(original_quantity=original_qty, filled_quantity=cumulative_qty,
                           filled_notional=cumulative_notional, quantity=remaining_qty)
            if update["status"] in {"filled", "cancelled"}:
                terminal_updates[update["order_id"]] = dict(update)
                del pending_buys[update["order_id"]]
                if update["status"] == "cancelled":
                    append_event("buy_cancel", session_date, order_id=update["order_id"], code=pending["code"])
                    held = positions.get(pending["code"])
                    minimum = _decimal(policy.minimum_position_notional_krw)
                    if (held and minimum > _ZERO and original_qty * pending["limit_price"] >= minimum
                            and 0 < held["quantity"] < original_qty
                            and held["avg_price"] * held["quantity"] < minimum):
                        held["partial_fill_cleanup_required"] = True
                        held["partial_fill_below_minimum_notional"] = True
        if dynamic_blockers:
            break

        candidate_orders = list(session["buy_orders"])
        planned_research_committed = _ZERO
        planned_research_reserved_cash = _ZERO
        for intent_index, intent in enumerate(session["research_intents"]):
            code = intent["code"]
            bar = bars.get(code)
            if bar is None:
                dynamic_blockers.append(
                    f"{session_date}:missing_bar_for_research_intent:{code}"
                )
                break
            limit_price = intent["entry_max"] or bar["open"]
            if bar["low"] > limit_price:
                append_event(
                    "research_intent_no_fill",
                    session_date,
                    intent_id=intent["intent_id"],
                    code=code,
                    lane=intent["lane"],
                    limit_price=limit_price,
                )
                continue
            fill_price = min(bar["open"], limit_price)
            reserved_for_working = sum(
                (
                    item["limit_price"] * item["quantity"]
                    + _cost(
                        item["limit_price"] * item["quantity"],
                        buy_cost_bps,
                    )
                    for item in pending_buys.values()
                ),
                _ZERO,
            )
            budget = max(
                _ZERO,
                min(
                    cap_for(
                        session_date,
                        "daily_committed_buy_cap",
                        policy.daily_committed_buy_cap,
                    )
                    - committed_by_date.get(session_date, _ZERO)
                    - planned_research_committed,
                    cap_for(
                        session_date,
                        "rolling_5_session_committed_buy_cap",
                        policy.rolling_5_session_committed_buy_cap,
                    )
                    - rolling_committed(session_date, 5)
                    - planned_research_committed,
                    cap_for(
                        session_date,
                        "rolling_20_session_committed_buy_cap",
                        policy.rolling_20_session_committed_buy_cap,
                    )
                    - rolling_committed(session_date, 20)
                    - planned_research_committed,
                    cash
                    - reserved_for_working
                    - planned_research_reserved_cash,
                ),
            )
            remaining_intent_count = max(
                1,
                len(session["research_intents"]) - intent_index,
            )
            budget = budget / Decimal(remaining_intent_count)
            unit_cash = fill_price + _cost(fill_price, buy_cost_bps)
            quantity = int(budget // unit_cash) if unit_cash > _ZERO else 0
            if quantity <= 0:
                append_event(
                    "research_intent_blocked",
                    session_date,
                    intent_id=intent["intent_id"],
                    code=code,
                    lane=intent["lane"],
                    reason="candidate_account_or_cap_capacity",
                )
                continue
            signal_stop = intent["stop_loss"]
            stop_loss = (
                signal_stop
                if signal_stop is not None and signal_stop < fill_price
                else fill_price
                * (Decimal("1") - intent["stop_loss_pct"] / Decimal("100"))
            )
            risk = fill_price - stop_loss
            candidate_orders.append(
                {
                    "order_id": f"research:{session_date}:{intent['lane']}:{code}",
                    "code": code,
                    "quantity": quantity,
                    "limit_price": limit_price,
                    "status": "filled",
                    "fill_price": fill_price,
                    "stop_loss": stop_loss,
                    "target_1": fill_price
                    + risk * intent["target_1_r_multiple"],
                    "target_2": fill_price
                    + risk * intent["target_2_r_multiple"],
                    "trailing_stop_pct": intent["trailing_stop_pct"],
                    "max_holding_sessions": intent["max_holding_sessions"],
                    "submitted_on": session_date,
                    "priority": intent["priority"],
                    "research_hypothetical": True,
                    "research_lane": intent["lane"],
                    "strategy_scope": intent["lane"],
                    "intent_id": intent["intent_id"],
                }
            )
            planned_committed = limit_price * quantity
            planned_research_committed += planned_committed
            planned_research_reserved_cash += planned_committed + _cost(
                planned_committed,
                buy_cost_bps,
            )
        if dynamic_blockers:
            break

        for order in candidate_orders:
            code = order["code"]
            order_id = order["order_id"]
            committed = order["limit_price"] * order["quantity"]
            projected_codes = set(positions) | {item["code"] for item in pending_buys.values()}
            existing = positions.get(code)
            strategy_scope = str(
                order.get("research_lane")
                or order.get("strategy_scope")
                or "unscoped"
            )
            top_up = existing_position_top_up_context(
                position={**existing, "qty": existing["quantity"]} if existing else None,
                current_price=float(order["limit_price"]),
                minimum_order_notional=policy.minimum_position_notional_krw,
            )
            is_top_up = bool(top_up.get("allowed")) and order["quantity"] == top_up.get("minimum_position_top_up_qty")
            block_reason = None
            if order_id in accepted_order_ids:
                block_reason = "duplicate_order_id"
            elif any(item["code"] == code for item in pending_buys.values()) or (existing is not None and not is_top_up):
                block_reason = "existing_or_pending_position"
            elif not is_top_up and len(projected_codes) >= max_positions_for(session_date):
                block_reason = "max_positions"
            elif not is_top_up and strategy_scope in {"shortterm", "longterm"}:
                scope_limit = (
                    policy.shortterm_max_positions
                    if strategy_scope == "shortterm"
                    else policy.longterm_max_positions
                )
                scoped_codes = {
                    item_code
                    for item_code, position in positions.items()
                    if position.get("strategy_scope") == strategy_scope
                } | {
                    pending["code"]
                    for pending in pending_buys.values()
                    if pending.get("strategy_scope") == strategy_scope
                }
                if scope_limit is not None and len(scoped_codes) >= scope_limit:
                    block_reason = f"{strategy_scope}_max_positions"
            elif not is_top_up and committed < _decimal(policy.minimum_position_notional_krw):
                block_reason = "minimum_order_notional"
            elif committed_by_date.get(session_date, _ZERO) + committed > cap_for(
                session_date,
                "daily_committed_buy_cap",
                policy.daily_committed_buy_cap,
            ):
                block_reason = "daily_committed_buy_cap"
            elif rolling_committed(session_date, 5) + committed > cap_for(
                session_date,
                "rolling_5_session_committed_buy_cap",
                policy.rolling_5_session_committed_buy_cap,
            ):
                block_reason = "rolling_5_session_committed_buy_cap"
            elif rolling_committed(session_date, 20) + committed > cap_for(
                session_date,
                "rolling_20_session_committed_buy_cap",
                policy.rolling_20_session_committed_buy_cap,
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
            if block_reason is None and policy.planning_capital_krw is not None:
                deployed_cost = sum((position["avg_price"] * position["quantity"] for position in positions.values()), _ZERO)
                working_notional = sum((item["limit_price"] * item["quantity"] for item in pending_buys.values()), _ZERO)
                remaining_capital = _decimal(policy.planning_capital_krw) - deployed_cost - working_notional
                if remaining_capital <= _decimal(policy.strategy_remaining_capital_stop_krw):
                    block_reason = "strategy_remaining_capital_at_or_below_stop_floor"
                elif committed > remaining_capital:
                    block_reason = "strategy_remaining_capital"
            if block_reason is not None:
                append_event(
                    "buy_blocked",
                    session_date,
                    order_id=order_id,
                    code=code,
                    **_event_scope(strategy_scope),
                    committed_notional=committed,
                    reason=block_reason,
                )
                continue

            accepted_order_ids.add(order_id)
            order["is_top_up"] = is_top_up
            committed_by_date[session_date] = committed_by_date.get(session_date, _ZERO) + committed
            if order["status"] == "pending":
                order["submitted_on"] = session_date
                pending_buys[order_id] = order
                append_event(
                    "buy_pending",
                    session_date,
                    order_id=order_id,
                    code=code,
                    **_event_scope(strategy_scope),
                    quantity=order["quantity"],
                    limit_price=order["limit_price"],
                    committed_notional=committed,
                    reserved_cash=required_cash,
                )
                continue

            fill_price = order["fill_price"]
            gross = fill_price * order["quantity"]
            committed_by_date[session_date] += gross - committed
            buy_cost = _cost(gross, buy_cost_bps)
            cash -= gross + buy_cost
            total_buy_cost += buy_cost
            apply_buy_fill(order, order["quantity"], fill_price, buy_cost, session_date)
            if order.get("research_hypothetical") is True and code in bars:
                positions[code]["mark_price"] = bars[code]["close"]
            append_event(
                "buy_fill",
                session_date,
                order_id=order_id,
                code=code,
                quantity=order["quantity"],
                price=fill_price,
                committed_notional=gross,
                cost=buy_cost,
                source=(
                    "research_hypothetical_intent"
                    if order.get("research_hypothetical") is True
                    else "new_order"
                ),
                research_hypothetical=(
                    order.get("research_hypothetical") is True
                ),
                research_lane=order.get("research_lane"),
                **_event_scope(strategy_scope),
                intent_id=order.get("intent_id"),
            )

        reserved_cash = sum(
            (
                item["limit_price"] * item["quantity"]
                + _cost(item["limit_price"] * item["quantity"], buy_cost_bps)
                for item in pending_buys.values()
            ),
            _ZERO,
        )
        session_market_value = sum(
            (
                position["mark_price"] * position["quantity"]
                for position in positions.values()
            ),
            _ZERO,
        )
        session_market_value_by_scope = {
            scope: _money(
                sum(
                    (
                        position["mark_price"] * position["quantity"]
                        for position in positions.values()
                        if position.get("strategy_scope") == scope
                    ),
                    _ZERO,
                )
            )
            for scope in ("shortterm", "longterm", "unscoped")
        }
        session_position_count_by_scope = {
            scope: sum(
                1
                for position in positions.values()
                if position.get("strategy_scope") == scope
            )
            for scope in ("shortterm", "longterm", "unscoped")
        }
        session_reports.append(
            {
                "date": session_date,
                "starting_equity": _money(starting_equity),
                "cash": _money(cash),
                "reserved_cash": _money(reserved_cash),
                "available_cash": _money(cash - reserved_cash),
                "position_count": len(positions),
                "projected_position_count": len(
                    set(positions) | {item["code"] for item in pending_buys.values()}
                ),
                "pending_buy_count": len(pending_buys),
                "market_value": _money(session_market_value),
                "market_value_by_scope": session_market_value_by_scope,
                "position_count_by_scope": session_position_count_by_scope,
                "equity": _money(cash + session_market_value),
                "committed_buy": {
                    "daily": _money(committed_by_date.get(session_date, _ZERO)),
                    "rolling_5_sessions": _money(rolling_committed(session_date, 5)),
                    "rolling_20_sessions": _money(rolling_committed(session_date, 20)),
                },
                "committed_buy_caps": {
                    "daily": _money(
                        cap_for(
                            session_date,
                            "daily_committed_buy_cap",
                            policy.daily_committed_buy_cap,
                        )
                    ),
                    "rolling_5_sessions": _money(
                        cap_for(
                            session_date,
                            "rolling_5_session_committed_buy_cap",
                            policy.rolling_5_session_committed_buy_cap,
                        )
                    ),
                    "rolling_20_sessions": _money(
                        cap_for(
                            session_date,
                            "rolling_20_session_committed_buy_cap",
                            policy.rolling_20_session_committed_buy_cap,
                        )
                    ),
                },
                "allocation_cap_evidence": allocation_cap_evidence,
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
            "opened_on": position["opened_on"],
            "max_holding_sessions": position["max_holding_sessions"],
            "strategy_scope": position.get("strategy_scope", "unscoped"),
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
            "filled_quantity": pending.get("filled_quantity", 0),
            "strategy_scope": pending.get("strategy_scope", "unscoped"),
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
        "planning_capital_krw": policy.planning_capital_krw,
        "allocation_basis": "fixed_capital_cost_exposure" if policy.planning_capital_krw is not None else "mark_equity",
        "minimum_position_notional_krw": policy.minimum_position_notional_krw,
        "initial_cash": _money(_decimal(initial_cash)),
        "ending_cash": _money(cash),
        "reserved_cash": _money(reserved_cash),
        "available_cash": _money(cash - reserved_cash),
        "market_value": _money(market_value),
        "ending_equity": _money(cash + market_value),
        "position_count": len(positions),
        "position_count_by_scope": {
            scope: sum(
                1
                for position in positions.values()
                if position.get("strategy_scope") == scope
            )
            for scope in ("shortterm", "longterm", "unscoped")
        },
        "projected_position_count": len(
            set(positions) | {item["code"] for item in pending_buys.values()}
        ),
        "pending_buy_count": len(pending_buys),
        "pending_buy_count_by_scope": {
            scope: sum(
                1
                for pending in pending_buys.values()
                if pending.get("strategy_scope") == scope
            )
            for scope in ("shortterm", "longterm", "unscoped")
        },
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
        "recycled_sell_by_session": [
            {
                "date": session_date,
                "amount": _money(recycled_sell_by_date.get(session_date, _ZERO)),
            }
            for session_date in session_calendar
        ],
        "equity_curve": [
            {"date": row["date"], "equity": row["equity"]}
            for row in session_reports
        ],
        "session_cap_overrides_applied": bool(
            normalized_cap_overrides
            or normalized_cap_ratio_overrides
            or normalized_allocation_overrides
        ),
        "session_cap_ratio_overrides_applied": bool(
            normalized_cap_ratio_overrides
        ),
        "session_allocation_overrides_applied": bool(
            normalized_allocation_overrides
        ),
        "session_max_position_overrides_applied": bool(
            normalized_max_position_overrides
        ),
        "events": events,
        "sessions": session_reports,
    }


def summarize_holdings_goal(
    replay: Mapping[str, Any],
    *,
    planning_capital_krw: float,
    horizon_sessions: int,
    target_min_ratio: float,
    target_max_ratio: float,
) -> dict[str, Any]:
    """Advisory stock-exposure goal, never a return objective or order gate."""
    capital = _positive_decimal(planning_capital_krw, "planning_capital_krw")
    horizon = _positive_int(horizon_sessions, "horizon_sessions")
    low, high = _decimal(target_min_ratio), _decimal(target_max_ratio)
    if not _ZERO < low <= high <= Decimal("1"):
        raise ValueError("holdings goal ratios require 0 < min <= max <= 1")
    minimum, maximum = capital * low, capital * high
    raw_rows = replay.get("sessions")
    rows = raw_rows if isinstance(raw_rows, list) else []
    complete = replay.get("completeness") is True
    valid = complete and bool(rows)
    try:
        dates = [_iso_date(row.get("date"), "goal.session.date") for row in rows]
        values = [_decimal(row.get("market_value")) for row in rows]
        valid = valid and dates == sorted(set(dates)) and all(value >= _ZERO for value in values)
        if replay.get("processed_session_count") is not None:
            valid = valid and replay["processed_session_count"] == len(rows)
    except (AttributeError, TypeError, ValueError):
        valid = False
    checkpoint = rows[min(horizon, len(rows)) - 1] if valid else None
    value = _decimal(checkpoint["market_value"]) if checkpoint else None
    status = (
        "not_evaluable" if value is None
        else "in_progress" if len(rows) < horizon
        else "below_goal" if value < minimum
        else "above_goal" if value > maximum
        else "within_goal"
    )
    allocation = (checkpoint.get("allocation_cap_evidence") or {}) if checkpoint else {}
    adaptive_target = None
    try:
        if checkpoint and isinstance(allocation, Mapping) and allocation.get("target_exposure_ratio") is not None:
            adaptive_target = _decimal(allocation.get("allocation_capital_krw", checkpoint["starting_equity"])) * _decimal(allocation["target_exposure_ratio"])
    except (KeyError, TypeError, ValueError):
        pass
    events = replay.get("events")
    events = events if isinstance(events, list) else []
    return {
        "status": status,
        "metric": "filled_stock_market_value_after_sells",
        "evidence_warning": None if valid else "incomplete_or_invalid_session_holdings",
        "planning_capital_krw": _money(capital),
        "horizon_sessions": horizon,
        "observed_sessions": len(rows),
        "checkpoint_date": checkpoint.get("date") if checkpoint else None,
        "target_min_krw": _money(minimum),
        "target_max_krw": _money(maximum),
        "checkpoint_holdings_krw": _money(value) if value is not None else None,
        "checkpoint_holdings_by_scope_krw": (
            dict(checkpoint.get("market_value_by_scope") or {})
            if checkpoint
            else {}
        ),
        "shortfall_krw": _money(max(_ZERO, minimum - value)) if value is not None else None,
        "checkpoint_cash_krw": checkpoint.get("cash") if checkpoint else None,
        "checkpoint_reserved_cash_krw": checkpoint.get("reserved_cash") if checkpoint else None,
        "checkpoint_total_equity_krw": checkpoint.get("equity") if checkpoint else None,
        "checkpoint_adaptive_target_krw": _money(adaptive_target) if adaptive_target is not None else None,
        "buy_block_reasons": dict(Counter(
            str(event.get("reason")) for event in events
            if isinstance(event, Mapping) and event.get("event") in {"buy_blocked", "research_intent_blocked"}
        )),
        "advisory_only": True,
        "orders_authorized": False,
        "promotion_eligible": False,
        "forced_buy": False,
        "forced_sell": False,
        "limitations": [
            "40_sessions_is_a_two_month_proxy_not_a_calendar_deadline",
            "planning_capital_is_not_confirmed_broker_cash",
            "market_value_goal_is_not_cost_based_runtime_capital",
            "goal_shortfall_never_relaxes_cash_risk_or_sell_rules",
        ],
    }


__all__ = [
    "AccountLedgerReplayPolicy",
    "replay_account_ledger",
    "summarize_holdings_goal",
]
