from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import time
from typing import Any, Callable

from domains.execution.kiwoom_session_port import KiwoomSessionPort
from domains.execution.kiwoom_rest_execution_adapter import KiwoomRestOrderIntent


_KST = timezone(timedelta(hours=9))


def exact_live_order_identity(
    *,
    account_no: Any,
    order_qty: Any,
    order_no: Any = "",
    order_date: Any = None,
) -> dict[str, Any]:
    """Build the strict top-level identity shared by every real-order writer."""
    account = str(account_no or "").strip()
    if not account.isdigit() or len(account) < 8:
        raise ValueError("exact live order account number is invalid")
    try:
        quantity_number = float(order_qty)
    except (TypeError, ValueError) as exc:
        raise ValueError("exact live order quantity is invalid") from exc
    if quantity_number <= 0 or not quantity_number.is_integer():
        raise ValueError("exact live order quantity is invalid")
    canonical_order_no = str(order_no or "").strip()
    if canonical_order_no and (
        not canonical_order_no.isdigit() or int(canonical_order_no) <= 0
    ):
        canonical_order_no = ""
    raw_date = str(order_date or "").strip().replace("-", "")
    if len(raw_date) < 8 or not raw_date[:8].isdigit():
        session_date = datetime.now(_KST).date().isoformat()
    else:
        session_date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
    return {
        "account_no": account,
        "order_qty": int(quantity_number),
        "order_date": session_date,
        "order_no": canonical_order_no,
    }


def broker_payload_order_no(payload: Any, *, fallback: Any = "") -> str:
    source = payload if isinstance(payload, dict) else {}
    nested = source.get("broker_response") if isinstance(source.get("broker_response"), dict) else {}
    candidates = (
        source.get("ord_no"),
        source.get("order_no"),
        source.get("broker_order_no"),
        nested.get("ord_no"),
        nested.get("order_no"),
        nested.get("broker_order_no"),
        fallback,
    )
    canonical_candidates = [
        str(value).strip()
        for value in candidates
        if str(value or "").strip().isdigit() and int(str(value).strip()) > 0
    ]
    numeric_order_numbers = {int(value) for value in canonical_candidates}
    if len(numeric_order_numbers) > 1:
        raise ValueError("conflicting broker order numbers")
    if not canonical_candidates:
        return ""
    # Equivalent broker values such as ``0000123`` and ``123`` identify the
    # same order. Preserve the most explicit zero-padded representation.
    return max(canonical_candidates, key=len)


def broker_payload_identity_conflicts(
    payload: Any,
    *,
    expected_account_no: str,
    expected_order_qty: int,
) -> list[str]:
    source = payload if isinstance(payload, dict) else {}
    nested = source.get("broker_response") if isinstance(source.get("broker_response"), dict) else {}
    conflicts: list[str] = []
    for reported in (source.get("account_no"), nested.get("account_no")):
        value = str(reported or "").strip()
        if value and value != str(expected_account_no or "").strip():
            conflicts.append("broker response account number conflicts with submitted account")
            break
    for reported in (source.get("order_qty"), nested.get("order_qty")):
        if reported in (None, ""):
            continue
        try:
            matches = float(reported) == float(expected_order_qty)
        except (TypeError, ValueError):
            matches = False
        if not matches:
            conflicts.append("broker response quantity conflicts with submitted quantity")
            break
    return conflicts


def _safe_int_or_none(value: Any) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


@dataclass
class OrderResult:
    ok: bool
    order_id: str
    fill_price: float
    filled_qty: int
    reason: str = ""
    status: str = "FILLED"
    submitted_price: float | None = None
    fill_pending: bool = False
    broker_response_code: int | None = None
    metadata: dict[str, Any] | None = None


class BrokerClient:
    def __init__(
        self,
        mode: str = "paper",
        *,
        client: KiwoomSessionPort | Any | None = None,
        account_context_provider: Callable[..., dict[str, Any] | None] | None = None,
        default_hoga: str = "00",
    ) -> None:
        self.mode = mode
        self.client = client
        self.account_context_provider = account_context_provider
        self.default_hoga = default_hoga

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_buy(
        self,
        *,
        code: str,
        qty: int,
        price: float,
        idempotency_key: str | None = None,
        pilot_context: Any | None = None,
        entry_context: dict[str, Any] | None = None,
    ) -> OrderResult:
        return self._place_order(
            side="buy",
            code=code,
            qty=qty,
            price=price,
            idempotency_key=idempotency_key,
            pilot_context=pilot_context,
            entry_context=entry_context,
        )

    def place_sell(
        self,
        *,
        code: str,
        qty: int,
        price: float,
        hoga: str | None = None,
        idempotency_key: str | None = None,
        pilot_context: Any | None = None,
    ) -> OrderResult:
        return self._place_order(
            side="sell",
            code=code,
            qty=qty,
            price=price,
            hoga=hoga,
            idempotency_key=idempotency_key,
            pilot_context=pilot_context,
        )

    def cancel_order(
        self,
        *,
        code: str,
        qty: int,
        side: str,
        order_no: str,
        idempotency_key: str | None = None,
        pilot_context: Any | None = None,
    ) -> OrderResult:
        cancel_side = self._normalize_cancel_side(side)
        if qty <= 0:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason="Cancel quantity must be positive.")
        normalized_order_no = str(order_no or "").strip()
        if not normalized_order_no:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason="Original order number is required for live cancellation.")
        if self.mode != "real":
            return OrderResult(
                ok=True,
                order_id=f"PAPER_{cancel_side.upper()}_{code}",
                fill_price=0.0,
                filled_qty=0,
                reason="paper_cancel",
                status="CANCELLED",
                metadata={"order_no": normalized_order_no, "side": cancel_side},
            )
        return self._submit_real_order(
            side=cancel_side,
            code=code,
            qty=qty,
            price=0,
            order_no=normalized_order_no,
            accepted_reason="real_cancel_submitted",
            accepted_status="CANCEL_SUBMITTED",
            fill_pending=False,
            idempotency_key=idempotency_key,
            pilot_context=pilot_context,
        )

    def _normalize_cancel_side(self, side: str) -> str:
        normalized = str(side or "").strip().lower()
        if normalized in {"buy", "cancel_buy", "buy_cancel"}:
            return "cancel_buy"
        if normalized in {"sell", "cancel_sell", "sell_cancel"}:
            return "cancel_sell"
        raise ValueError(f"Unsupported cancel side: {side}")

    def _place_order(
        self,
        *,
        side: str,
        code: str,
        qty: int,
        price: float,
        hoga: str | None = None,
        idempotency_key: str | None = None,
        pilot_context: Any | None = None,
        entry_context: dict[str, Any] | None = None,
    ) -> OrderResult:
        if qty <= 0:
            return OrderResult(ok=False, order_id="", fill_price=price, filled_qty=0, reason="Order quantity must be positive.", status="REJECTED")
        if self.mode != "real":
            action = "BUY" if side == "buy" else "SELL"
            return OrderResult(
                ok=True,
                order_id=f"{action}-{code}",
                fill_price=price,
                filled_qty=qty,
                reason="paper_fill",
                status="FILLED",
                submitted_price=price,
                metadata={**(entry_context or {}), "idempotency_key": idempotency_key},
            )
        normalized_hoga = str(hoga or self.default_hoga)
        requested_price = 0 if normalized_hoga == "03" else int(round(float(price or 0)))
        return self._submit_real_order(
            side=side,
            code=code,
            qty=qty,
            price=requested_price,
            order_no="",
            accepted_reason="real_order_submitted",
            accepted_status="SUBMITTED",
            fill_pending=True,
            hoga=normalized_hoga,
            idempotency_key=idempotency_key,
            pilot_context=pilot_context,
            entry_context=entry_context,
        )

    def _submit_real_order(
        self,
        *,
        side: str,
        code: str,
        qty: int,
        price: int,
        order_no: str,
        accepted_reason: str,
        accepted_status: str,
        fill_pending: bool,
        hoga: str | None = None,
        idempotency_key: str | None = None,
        pilot_context: Any | None = None,
        entry_context: dict[str, Any] | None = None,
    ) -> OrderResult:
        if self.client is None or self.account_context_provider is None:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason="Real broker client is not configured.", status="REJECTED")

        try:
            if side == "buy" and bool(getattr(self.client, "kiwoom_rest_execution_adapter", False)) and idempotency_key:
                readiness_intent = KiwoomRestOrderIntent(
                    account_no="", code=code, side=side, qty=qty, price=price,
                    hoga=str(hoga or self.default_hoga), order_no=order_no,
                    idempotency_key=idempotency_key,
                    entry_context=entry_context,
                )
                try:
                    context = self.account_context_provider(side=side, order_intent=readiness_intent) or {}
                except TypeError:
                    context = self.account_context_provider(side=side) or {}
            else:
                context = self.account_context_provider(side=side) or {}
        except TypeError:
            context = self.account_context_provider() or {}
        account_no = str(context.get("account_no") or "").strip()
        if not account_no:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason="Resolved Kiwoom account number is missing.", status="REJECTED")
        if not bool(context.get("live_ready")):
            return OrderResult(
                ok=False,
                order_id="",
                fill_price=0.0,
                filled_qty=0,
                reason=str(context.get("reason") or "Live trading readiness check failed."),
                status="REJECTED",
            )

        try:
            submit_kwargs = {
                "account_no": account_no,
                "code": code,
                "side": side,
                "qty": qty,
                "price": price,
                "hoga": str(hoga or self.default_hoga),
                "order_no": order_no,
            }
            is_rest_execution = bool(getattr(self.client, "kiwoom_rest_execution_adapter", False))
            effective_idempotency_key = str(idempotency_key or "").strip()
            if is_rest_execution and not effective_idempotency_key:
                is_rest_pilot = bool(getattr(self.client, "kiwoom_rest_pilot", True))
                if side == "sell":
                    if is_rest_pilot:
                        effective_idempotency_key = f"rest-pilot-sell-{code}"
                    else:
                        effective_idempotency_key = f"rest-general-sell-{code}-{time.time_ns()}"
                elif side in {"cancel_buy", "cancel_sell"}:
                    prefix = "rest-pilot" if is_rest_pilot else "rest-general"
                    effective_idempotency_key = f"{prefix}-cancel-{order_no}"
            if effective_idempotency_key:
                submit_kwargs["rqname"] = effective_idempotency_key
            if is_rest_execution:
                submit_kwargs["pilot_context"] = pilot_context
            if entry_context:
                submit_kwargs["entry_context"] = dict(entry_context)
            result = self.client.submit_stock_order(
                **submit_kwargs,
            )
            result = dict(result)
            if entry_context:
                result.update(entry_context)
                result.setdefault("idempotency_key", effective_idempotency_key)
            # Persist the exact account/quantity identity used at the broker
            # boundary.  The order store needs these fields to bind a later
            # ka10075/ka10076 row to this one submitted intent without falling
            # back to symbol-only matching.
            identity_conflicts: list[str] = []
            reported_account = str(result.get("account_no") or "").strip()
            if reported_account and reported_account != account_no:
                identity_conflicts.append("broker response account number conflicts with submitted account")
                result["broker_reported_account_no"] = reported_account
            reported_qty = result.get("order_qty")
            if reported_qty not in (None, ""):
                try:
                    if float(reported_qty) != float(qty):
                        identity_conflicts.append("broker response quantity conflicts with submitted quantity")
                        result["broker_reported_order_qty"] = reported_qty
                except (TypeError, ValueError):
                    identity_conflicts.append("broker response quantity is invalid")
                    result["broker_reported_order_qty"] = reported_qty
            result["account_no"] = account_no
            result["order_qty"] = int(qty)
            if identity_conflicts:
                result["broker_identity_conflicts"] = identity_conflicts
        except Exception as exc:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason=str(exc), status="REJECTED")

        if result.get("broker_identity_conflicts"):
            return OrderResult(
                ok=False,
                order_id=str(result.get("ord_no") or result.get("order_no") or result.get("request_name") or result.get("request_id") or ""),
                fill_price=0.0,
                filled_qty=0,
                reason="; ".join(result["broker_identity_conflicts"]),
                status="RECONCILIATION_REQUIRED",
                submitted_price=price,
                fill_pending=True,
                broker_response_code=_safe_int_or_none(result.get("ret_code")),
                metadata=result,
            )

        if not bool(result.get("accepted")):
            status = str(result.get("status") or "").strip().upper() or "REJECTED"
            blockers = [
                str(blocker).strip()
                for blocker in list(result.get("blockers") or [])
                if str(blocker).strip()
            ]
            reason = str(result.get("reason") or result.get("error") or "").strip()
            if not reason and blockers:
                reason = "; ".join(blockers)
            if not reason:
                reason = f"Kiwoom order rejected (ret_code={result.get('ret_code')})."
            terminal_blocked_statuses = {
                "CANCELED",
                "CANCELLED",
                "CANCEL_BLOCKED",
                "EXPIRED",
                "FILLED",
                "IDEMPOTENCY_KEY_CONFLICT",
                "LIVE_SUBMIT_BLOCKED",
                "NOT_IMPLEMENTED",
                "ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED",
                "PREVIEW_BLOCKED",
                "REJECTED",
            }
            submitted = status in {"RECONCILIATION_REQUIRED", "SUBMITTING"} or (
                bool(result.get("submitted")) and status not in terminal_blocked_statuses
            )
            return OrderResult(
                ok=False,
                order_id=str(result.get("ord_no") or result.get("order_no") or result.get("request_name") or result.get("request_id") or ""),
                fill_price=0.0,
                filled_qty=0,
                reason=reason,
                status=status,
                submitted_price=price,
                fill_pending=submitted,
                broker_response_code=_safe_int_or_none(result.get("ret_code")),
                metadata=result,
            )

        return OrderResult(
            ok=True,
            order_id=str(result.get("ord_no") or result.get("order_no") or result.get("request_name") or result.get("request_id") or ""),
            fill_price=0.0,
            filled_qty=0,
            reason=accepted_reason,
            status=accepted_status,
            submitted_price=price,
            fill_pending=fill_pending,
            broker_response_code=_safe_int_or_none(result.get("ret_code")),
            metadata=result,
        )
