from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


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
        client: Any | None = None,
        account_context_provider: Callable[[], dict[str, Any] | None] | None = None,
        default_hoga: str = "00",
    ) -> None:
        self.mode = mode
        self.client = client
        self.account_context_provider = account_context_provider
        self.default_hoga = default_hoga

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_buy(self, *, code: str, qty: int, price: float) -> OrderResult:
        return self._place_order(side="buy", code=code, qty=qty, price=price)

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return self._place_order(side="sell", code=code, qty=qty, price=price)

    def _place_order(self, *, side: str, code: str, qty: int, price: float) -> OrderResult:
        if qty <= 0:
            return OrderResult(ok=False, order_id="", fill_price=price, filled_qty=0, reason="Order quantity must be positive.")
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

        if self.client is None or self.account_context_provider is None:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason="Real broker client is not configured.")

        context = self.account_context_provider() or {}
        account_no = str(context.get("account_no") or "").strip()
        if not account_no:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason="Resolved Kiwoom account number is missing.")
        if not bool(context.get("live_ready")):
            return OrderResult(
                ok=False,
                order_id="",
                fill_price=0.0,
                filled_qty=0,
                reason=str(context.get("reason") or "Live trading readiness check failed."),
            )

        requested_price = int(round(float(price or 0)))
        try:
            result = self.client.submit_stock_order(
                account_no=account_no,
                code=code,
                side=side,
                qty=qty,
                price=requested_price,
                hoga=self.default_hoga,
            )
        except Exception as exc:
            return OrderResult(ok=False, order_id="", fill_price=0.0, filled_qty=0, reason=str(exc))

        if not bool(result.get("accepted")):
            return OrderResult(
                ok=False,
                order_id=str(result.get("request_name") or ""),
                fill_price=0.0,
                filled_qty=0,
                reason=f"Kiwoom order rejected (ret_code={result.get('ret_code')}).",
                status="REJECTED",
                submitted_price=requested_price,
                broker_response_code=int(result.get("ret_code") or 0),
                metadata=result,
            )

        return OrderResult(
            ok=True,
            order_id=str(result.get("request_name") or ""),
            fill_price=0.0,
            filled_qty=0,
            reason="real_order_submitted",
            status="SUBMITTED",
            submitted_price=requested_price,
            fill_pending=True,
            broker_response_code=int(result.get("ret_code") or 0),
            metadata=result,
        )
