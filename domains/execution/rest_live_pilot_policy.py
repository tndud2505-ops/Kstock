from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable


KST = timezone(timedelta(hours=9))
BUY_WINDOW_START = time(9, 30)
BUY_WINDOW_END = time(14, 30)
MAX_BUY_QTY = 1
MAX_ORDER_NOTIONAL = Decimal("100000")
MAX_TOTAL_EXPOSURE = Decimal("100000")
MAX_PLANNED_LOSS = Decimal("5000")
MIN_CASH_HEADROOM = Decimal("10000")
MAX_STATE_AGE_SECONDS = Decimal("30")


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_symbol(value: Any) -> str:
    text = _normalize_text(value).upper()
    if text.startswith("A") and len(text) == 7:
        text = text[1:]
    return text


def _is_krx_cash_symbol(value: str) -> bool:
    return len(value) == 6 and value.isascii() and value.isdigit()


def _freeze_texts(values: Iterable[Any]) -> frozenset[str]:
    return frozenset(text for value in values if (text := _normalize_text(value)))


def _freeze_symbols(values: Iterable[Any]) -> frozenset[str]:
    return frozenset(symbol for value in values if (symbol := _normalize_symbol(value)))


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _aware_kst(value: Any) -> datetime | None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        return None
    return value.astimezone(KST)


def _append_once(blockers: list[str], blocker: str) -> None:
    if blocker not in blockers:
        blockers.append(blocker)


@dataclass(frozen=True, slots=True)
class RestLivePilotPolicy:
    """Immutable identity and code allowlist for one bounded live pilot."""

    account_allowlist: frozenset[str]
    host_allowlist: frozenset[str]
    symbol_allowlist: frozenset[str]
    expected_commit_hash: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "account_allowlist", _freeze_texts(self.account_allowlist))
        object.__setattr__(self, "host_allowlist", _freeze_texts(self.host_allowlist))
        object.__setattr__(self, "symbol_allowlist", _freeze_symbols(self.symbol_allowlist))
        object.__setattr__(self, "expected_commit_hash", _normalize_text(self.expected_commit_hash))


@dataclass(frozen=True, slots=True)
class RestLivePilotArm:
    """Explicit, dated, single-use authority for one BUY policy acceptance."""

    armed: bool
    consumed: bool
    arm_date: date
    expires_at: datetime
    account_no: str
    host_id: str
    symbol: str
    commit_hash: str
    nonce: str


@dataclass(frozen=True, slots=True)
class RestLivePilotRequest:
    action: str
    account_no: str
    host_id: str
    symbol: str
    qty: int = 0
    order_type: str = ""
    limit_price: Decimal | int | float | str | None = None
    venue: str = ""
    product_type: str = ""
    strategy: str = ""
    stop_loss: Decimal | int | float | str | None = None
    planned_loss: Decimal | int | float | str | None = None
    ctx_enabled: bool = False
    ctx_entry_allowed: bool = False
    is_preclose: bool = False
    is_topup: bool = False
    is_reentry: bool = False
    arm_nonce: str = ""
    order_no: str = ""
    cancel_side: str = ""


@dataclass(frozen=True, slots=True)
class RestLivePilotWorkingOrder:
    order_no: str
    symbol: str
    side: str
    remaining_qty: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "order_no", _normalize_text(self.order_no))
        object.__setattr__(self, "symbol", _normalize_symbol(self.symbol))
        object.__setattr__(self, "side", _normalize_text(self.side).upper())


@dataclass(frozen=True, slots=True)
class RestLivePilotState:
    """Broker/runtime facts that must be supplied before a BUY can pass."""

    current_exposure: Decimal | int | float | str
    working_buy_exposure: Decimal | int | float | str
    working_order_count: int
    position_count: int
    new_buy_count_today: int
    working_order_symbols: frozenset[str]
    position_symbols: frozenset[str]
    bought_symbols_today: frozenset[str]
    orderable_cash: Decimal | int | float | str
    observed_at: datetime
    pilot_authority_nonce: str
    pilot_position_symbol: str
    pilot_sellable_qty: int
    pilot_working_orders: tuple[RestLivePilotWorkingOrder, ...]
    account_no: str
    query_complete: bool
    reconciliation_required: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, "working_order_symbols", _freeze_symbols(self.working_order_symbols))
        object.__setattr__(self, "position_symbols", _freeze_symbols(self.position_symbols))
        object.__setattr__(self, "bought_symbols_today", _freeze_symbols(self.bought_symbols_today))
        object.__setattr__(self, "pilot_authority_nonce", _normalize_text(self.pilot_authority_nonce))
        object.__setattr__(self, "pilot_position_symbol", _normalize_symbol(self.pilot_position_symbol))
        object.__setattr__(self, "pilot_working_orders", tuple(self.pilot_working_orders))
        object.__setattr__(self, "account_no", _normalize_text(self.account_no))


@dataclass(frozen=True, slots=True)
class RestLivePilotSealedIntent:
    action: str
    account_no: str
    host_id: str
    symbol: str
    qty: int
    order_type: str
    limit_price: Decimal | None
    venue: str
    product_type: str
    order_no: str
    cancel_side: str
    authority_nonce: str
    fingerprint: str


@dataclass(frozen=True, slots=True)
class RestLivePilotDecision:
    accepted: bool
    action: str
    status: str
    blockers: tuple[str, ...]
    requested_notional: Decimal
    total_exposure_after: Decimal
    computed_planned_loss: Decimal
    arm_consumed: bool
    next_arm: RestLivePilotArm | None
    sealed_intent: RestLivePilotSealedIntent | None


def _identity_blockers(
    *,
    policy: RestLivePilotPolicy,
    account_no: str,
    host_id: str,
) -> list[str]:
    blockers: list[str] = []
    if not policy.account_allowlist:
        blockers.append("account_allowlist_empty")
    if not policy.host_allowlist:
        blockers.append("host_allowlist_empty")
    if account_no not in policy.account_allowlist:
        blockers.append("wrong_account")
    if host_id not in policy.host_allowlist:
        blockers.append("wrong_host")
    return blockers


def _state_time_blockers(*, state: RestLivePilotState, now: datetime | None) -> list[str]:
    current = _aware_kst(now)
    observed_at = _aware_kst(state.observed_at)
    if current is None:
        return ["now_not_timezone_aware"]
    if observed_at is None:
        return ["state_observed_at_not_timezone_aware"]
    age_seconds = Decimal(str((current - observed_at).total_seconds()))
    if age_seconds < Decimal("-5"):
        return ["state_snapshot_from_future"]
    if age_seconds > MAX_STATE_AGE_SECONDS:
        return ["state_snapshot_stale"]
    return []


def _seal_intent(
    *,
    action: str,
    account_no: str,
    host_id: str,
    symbol: str,
    qty: int,
    order_type: str,
    limit_price: Decimal | None,
    venue: str,
    product_type: str,
    order_no: str,
    cancel_side: str,
    authority_nonce: str,
) -> RestLivePilotSealedIntent:
    normalized_payload = {
        "account_no": account_no,
        "action": action,
        "authority_nonce": authority_nonce,
        "cancel_side": cancel_side,
        "host_id": host_id,
        "limit_price": None if limit_price is None else str(limit_price),
        "order_no": order_no,
        "order_type": order_type,
        "product_type": product_type,
        "qty": qty,
        "symbol": symbol,
        "venue": venue,
    }
    fingerprint = hashlib.sha256(
        json.dumps(normalized_payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()
    return RestLivePilotSealedIntent(
        action=action,
        account_no=account_no,
        host_id=host_id,
        symbol=symbol,
        qty=qty,
        order_type=order_type,
        limit_price=limit_price,
        venue=venue,
        product_type=product_type,
        order_no=order_no,
        cancel_side=cancel_side,
        authority_nonce=authority_nonce,
        fingerprint=fingerprint,
    )


def _decision(
    *,
    action: str,
    blockers: list[str],
    requested_notional: Decimal = Decimal("0"),
    total_exposure_after: Decimal = Decimal("0"),
    computed_planned_loss: Decimal = Decimal("0"),
    arm: RestLivePilotArm | None,
    sealed_intent: RestLivePilotSealedIntent | None = None,
) -> RestLivePilotDecision:
    if blockers:
        return RestLivePilotDecision(
            accepted=False,
            action=action,
            status="BLOCKED",
            blockers=tuple(blockers),
            requested_notional=requested_notional,
            total_exposure_after=total_exposure_after,
            computed_planned_loss=computed_planned_loss,
            arm_consumed=False,
            next_arm=arm,
            sealed_intent=None,
        )

    if action in {"SELL", "CANCEL"}:
        return RestLivePilotDecision(
            accepted=True,
            action=action,
            status="EXIT_AUTHORIZED",
            blockers=(),
            requested_notional=Decimal("0"),
            total_exposure_after=total_exposure_after,
            computed_planned_loss=Decimal("0"),
            arm_consumed=False,
            next_arm=arm,
            sealed_intent=sealed_intent,
        )

    if arm is None or sealed_intent is None:
        raise AssertionError("BUY cannot be accepted without an arm")
    consumed_arm = replace(arm, consumed=True)
    return RestLivePilotDecision(
        accepted=True,
        action=action,
        status="BUY_ACCEPTED_ARM_CONSUMED",
        blockers=(),
        requested_notional=requested_notional,
        total_exposure_after=total_exposure_after,
        computed_planned_loss=computed_planned_loss,
        arm_consumed=True,
        next_arm=consumed_arm,
        sealed_intent=sealed_intent,
    )


def evaluate_rest_live_pilot(
    *,
    policy: RestLivePilotPolicy,
    request: RestLivePilotRequest,
    state: RestLivePilotState | None = None,
    arm: RestLivePilotArm | None = None,
    now: datetime | None = None,
    runtime_commit_hash: str = "",
) -> RestLivePilotDecision:
    """Evaluate a live-pilot intent without submitting or mutating an order.

    BUY is fail-closed and requires an explicit single-use arm. SELL and CANCEL
    bypass BUY-only arm/time gates, but remain limited to broker-verified pilot
    inventory and working orders supplied in a fresh state snapshot.
    """

    action = _normalize_text(request.action).upper()
    account_no = _normalize_text(request.account_no)
    host_id = _normalize_text(request.host_id)
    symbol = _normalize_symbol(request.symbol)
    venue = _normalize_text(request.venue).upper()
    product_type = _normalize_text(request.product_type).upper()
    order_type = _normalize_text(request.order_type).upper()
    order_no = _normalize_text(request.order_no)
    cancel_side = _normalize_text(request.cancel_side).upper()
    blockers = _identity_blockers(
        policy=policy,
        account_no=account_no,
        host_id=host_id,
    )

    if action not in {"BUY", "SELL", "CANCEL"}:
        _append_once(blockers, "unsupported_action")
        return _decision(action=action, blockers=blockers, arm=arm)

    if not policy.symbol_allowlist:
        blockers.append("symbol_allowlist_empty")
    if not _is_krx_cash_symbol(symbol):
        blockers.append("symbol_invalid")
    if symbol not in policy.symbol_allowlist:
        blockers.append("symbol_not_allowlisted")
    if venue != "KRX":
        blockers.append("venue_must_be_krx")
    if product_type != "CASH":
        blockers.append("product_must_be_cash")

    if action in {"SELL", "CANCEL"}:
        valid_exit_qty = type(request.qty) is int and request.qty == 1
        if not valid_exit_qty:
            blockers.append("exit_qty_must_equal_one")
        if state is None:
            blockers.append("exit_state_missing")
            authority_nonce = ""
        else:
            blockers.extend(_state_time_blockers(state=state, now=now or datetime.now(KST)))
            if state.account_no != account_no:
                blockers.append("state_account_mismatch")
            if state.query_complete is not True:
                blockers.append("state_query_incomplete")
            if state.reconciliation_required is not False:
                blockers.append("state_reconciliation_required")
            authority_nonce = state.pilot_authority_nonce
            if not authority_nonce:
                blockers.append("pilot_authority_nonce_missing")

            if action == "SELL":
                if order_type not in {"LIMIT", "MARKET"}:
                    blockers.append("sell_order_type_invalid")
                if state.pilot_position_symbol != symbol:
                    blockers.append("sell_symbol_not_pilot_owned")
                if type(state.pilot_sellable_qty) is not int or state.pilot_sellable_qty < request.qty:
                    blockers.append("sell_qty_exceeds_pilot_owned")
            else:
                if order_type != "CANCEL":
                    blockers.append("cancel_order_type_required")
                if cancel_side not in {"BUY", "SELL"}:
                    blockers.append("cancel_side_invalid")
                if not order_no:
                    blockers.append("cancel_order_no_required")
                matched_order = next(
                    (
                        row
                        for row in state.pilot_working_orders
                        if row.order_no == order_no
                        and row.symbol == symbol
                        and row.side == cancel_side
                        and type(row.remaining_qty) is int
                        and row.remaining_qty >= request.qty
                    ),
                    None,
                )
                if matched_order is None:
                    blockers.append("cancel_order_not_pilot_owned")

        sealed_intent = None
        if not blockers and state is not None:
            exit_limit_price = _decimal(request.limit_price) if order_type == "LIMIT" else None
            if order_type == "LIMIT" and (
                exit_limit_price is None
                or exit_limit_price <= 0
                or exit_limit_price != exit_limit_price.to_integral_value()
            ):
                blockers.append("positive_integer_limit_price_required")
            if not blockers:
                sealed_intent = _seal_intent(
                    action=action,
                    account_no=account_no,
                    host_id=host_id,
                    symbol=symbol,
                    qty=request.qty,
                    order_type=order_type,
                    limit_price=exit_limit_price,
                    venue=venue,
                    product_type=product_type,
                    order_no=order_no,
                    cancel_side=cancel_side,
                    authority_nonce=authority_nonce,
                )
        return _decision(action=action, blockers=blockers, arm=arm, sealed_intent=sealed_intent)

    current = _aware_kst(now or datetime.now(KST))
    if current is None:
        blockers.append("now_not_timezone_aware")
    elif current.weekday() >= 5:
        blockers.append("non_trading_weekday")
    elif not (BUY_WINDOW_START <= current.timetz().replace(tzinfo=None) <= BUY_WINDOW_END):
        blockers.append("outside_buy_window")

    expected_commit_hash = policy.expected_commit_hash
    actual_commit_hash = _normalize_text(runtime_commit_hash)
    if not expected_commit_hash:
        blockers.append("policy_commit_missing")
    if not actual_commit_hash:
        blockers.append("runtime_commit_missing")
    elif actual_commit_hash != expected_commit_hash:
        blockers.append("runtime_commit_mismatch")

    if arm is None:
        blockers.append("arm_missing")
    else:
        if arm.armed is not True:
            blockers.append("arm_disarmed")
        if arm.consumed is not False:
            blockers.append("arm_consumed")

        if current is not None and arm.arm_date != current.date():
            blockers.append("arm_date_mismatch")

        expiry = _aware_kst(arm.expires_at)
        if expiry is None:
            blockers.append("arm_expiry_not_timezone_aware")
        else:
            if expiry.date() != arm.arm_date:
                blockers.append("arm_expiry_date_mismatch")
            if current is not None and current >= expiry:
                blockers.append("arm_expired")

        if _normalize_text(arm.account_no) != account_no:
            blockers.append("arm_account_mismatch")
        if _normalize_text(arm.host_id) != host_id:
            blockers.append("arm_host_mismatch")
        if _normalize_symbol(arm.symbol) != symbol:
            blockers.append("arm_symbol_mismatch")

        arm_commit_hash = _normalize_text(arm.commit_hash)
        if not arm_commit_hash:
            blockers.append("arm_commit_missing")
        elif arm_commit_hash != expected_commit_hash:
            blockers.append("arm_commit_mismatch")

        arm_nonce = _normalize_text(arm.nonce)
        request_nonce = _normalize_text(request.arm_nonce)
        if not arm_nonce:
            blockers.append("arm_nonce_missing")
        if not request_nonce:
            blockers.append("request_arm_nonce_missing")
        elif request_nonce != arm_nonce:
            blockers.append("arm_nonce_mismatch")

    valid_integer_qty = type(request.qty) is int and request.qty > 0
    if not valid_integer_qty or request.qty != MAX_BUY_QTY:
        blockers.append("buy_qty_must_equal_one")

    if order_type != "LIMIT":
        blockers.append("order_type_must_be_limit")
    limit_price = _decimal(request.limit_price)
    if limit_price is None or limit_price <= 0:
        blockers.append("positive_limit_price_required")
        requested_notional = Decimal("0")
    else:
        if limit_price != limit_price.to_integral_value():
            blockers.append("limit_price_must_be_integer")
        requested_qty = request.qty if valid_integer_qty else 0
        requested_notional = limit_price * Decimal(requested_qty)
        if requested_notional > MAX_ORDER_NOTIONAL:
            blockers.append("order_notional_exceeds_100000")

    if _normalize_text(request.strategy).lower() != "pullback":
        blockers.append("strategy_must_be_pullback")
    if request.is_preclose is not False:
        blockers.append("preclose_forbidden")
    if request.is_topup is not False:
        blockers.append("topup_forbidden")
    if request.is_reentry is not False:
        blockers.append("reentry_forbidden")
    if request.ctx_enabled is not True:
        blockers.append("ctx_must_be_enabled")
    if request.ctx_entry_allowed is not True:
        blockers.append("ctx_entry_not_allowed")

    stop_loss = _decimal(request.stop_loss)
    computed_planned_loss = Decimal("0")
    if stop_loss is None:
        blockers.append("stop_loss_required")
    elif stop_loss <= 0:
        blockers.append("stop_loss_must_be_positive")
    elif limit_price is not None and stop_loss >= limit_price:
        blockers.append("stop_loss_must_be_below_limit_price")
    elif limit_price is not None and valid_integer_qty:
        computed_planned_loss = (limit_price - stop_loss) * Decimal(request.qty)

    supplied_planned_loss = _decimal(request.planned_loss)
    if supplied_planned_loss is not None and supplied_planned_loss != computed_planned_loss:
        blockers.append("planned_loss_mismatch")
    if computed_planned_loss > MAX_PLANNED_LOSS:
        blockers.append("planned_loss_exceeds_5000")

    total_exposure_after = requested_notional
    if state is None:
        blockers.append("state_missing")
    else:
        blockers.extend(_state_time_blockers(state=state, now=current))
        if state.account_no != account_no:
            blockers.append("state_account_mismatch")
        if state.query_complete is not True:
            blockers.append("state_query_incomplete")
        if state.reconciliation_required is not False:
            blockers.append("state_reconciliation_required")
        current_exposure = _decimal(state.current_exposure)
        working_buy_exposure = _decimal(state.working_buy_exposure)
        if (
            current_exposure is None
            or current_exposure < 0
            or working_buy_exposure is None
            or working_buy_exposure < 0
        ):
            blockers.append("state_exposure_invalid")
            current_exposure = Decimal("0")
            working_buy_exposure = Decimal("0")
        total_exposure_after = current_exposure + working_buy_exposure + requested_notional
        if total_exposure_after > MAX_TOTAL_EXPOSURE:
            blockers.append("total_exposure_exceeds_100000")

        orderable_cash = _decimal(state.orderable_cash)
        if orderable_cash is None or orderable_cash < 0:
            blockers.append("state_orderable_cash_invalid")
        elif orderable_cash - requested_notional < MIN_CASH_HEADROOM:
            blockers.append("cash_headroom_below_10000")

        counts = (
            state.working_order_count,
            state.position_count,
            state.new_buy_count_today,
        )
        counts_valid = all(type(value) is int and value >= 0 for value in counts)
        if not counts_valid:
            blockers.append("state_counts_invalid")
        if current_exposure > 0 and state.position_count == 0:
            blockers.append("state_position_exposure_inconsistent")
        if working_buy_exposure > 0 and state.working_order_count == 0:
            blockers.append("state_working_exposure_inconsistent")
        if type(state.position_count) is int and state.position_count != len(state.position_symbols):
            blockers.append("state_position_count_inconsistent")
        if type(state.working_order_count) is int and state.working_order_count != len(state.working_order_symbols):
            blockers.append("state_working_order_count_inconsistent")

        if type(state.working_order_count) is not int or state.working_order_count != 0:
            blockers.append("working_order_limit_reached")
        if state.working_order_symbols:
            _append_once(blockers, "working_order_limit_reached")
        if symbol in state.working_order_symbols:
            blockers.append("symbol_working_order_exists")

        if type(state.position_count) is not int or state.position_count != 0:
            blockers.append("position_limit_reached")
        if state.position_symbols:
            _append_once(blockers, "position_limit_reached")
        if symbol in state.position_symbols:
            blockers.append("symbol_position_exists")

        if type(state.new_buy_count_today) is not int or state.new_buy_count_today != 0:
            blockers.append("daily_new_buy_limit_reached")
        if state.bought_symbols_today:
            _append_once(blockers, "daily_new_buy_limit_reached")
        if symbol in state.bought_symbols_today:
            blockers.append("symbol_already_bought_today")

    sealed_intent = None
    authority_nonce = _normalize_text(arm.nonce) if arm is not None else ""
    if not blockers:
        sealed_intent = _seal_intent(
            action=action,
            account_no=account_no,
            host_id=host_id,
            symbol=symbol,
            qty=request.qty,
            order_type=order_type,
            limit_price=limit_price,
            venue=venue,
            product_type=product_type,
            order_no="",
            cancel_side="",
            authority_nonce=authority_nonce,
        )

    return _decision(
        action=action,
        blockers=blockers,
        requested_notional=requested_notional,
        total_exposure_after=total_exposure_after,
        computed_planned_loss=computed_planned_loss,
        arm=arm,
        sealed_intent=sealed_intent,
    )


__all__ = [
    "BUY_WINDOW_END",
    "BUY_WINDOW_START",
    "KST",
    "MAX_BUY_QTY",
    "MAX_ORDER_NOTIONAL",
    "MAX_PLANNED_LOSS",
    "MAX_STATE_AGE_SECONDS",
    "MAX_TOTAL_EXPOSURE",
    "MIN_CASH_HEADROOM",
    "RestLivePilotArm",
    "RestLivePilotDecision",
    "RestLivePilotPolicy",
    "RestLivePilotRequest",
    "RestLivePilotSealedIntent",
    "RestLivePilotState",
    "RestLivePilotWorkingOrder",
    "evaluate_rest_live_pilot",
]
