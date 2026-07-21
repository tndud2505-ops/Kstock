from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable

from domains.execution.kiwoom_session_port import KiwoomSessionPort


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
    ) -> OrderResult:
        return self._place_order(
            side="buy",
            code=code,
            qty=qty,
            price=price,
            idempotency_key=idempotency_key,
            pilot_context=pilot_context,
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
    ) -> OrderResult:
        if self.client is None or self.account_context_provider is None:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason="Real broker client is not configured.", status="REJECTED")

        try:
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
            result = self.client.submit_stock_order(
                **submit_kwargs,
            )
        except Exception as exc:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason=str(exc), status="REJECTED")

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
