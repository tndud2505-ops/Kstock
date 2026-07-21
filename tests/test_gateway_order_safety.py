import unittest
from datetime import datetime, timedelta, timezone

from domains.execution.gateway_order_safety import GatewayOrderRequest, preview_gateway_order

KST = timezone(timedelta(hours=9))


def buy(code: str = "005930", *, qty: int = 1, limit_price: float = 10000) -> GatewayOrderRequest:
    return GatewayOrderRequest(
        account_no="0000009999",
        code=code,
        side="BUY",
        qty=qty,
        price_type="limit",
        limit_price=limit_price,
        idempotency_key="test-key",
    )


def sell_qty(code: str, qty: int) -> GatewayOrderRequest:
    return GatewayOrderRequest(
        account_no="0000009999",
        code=code,
        side="SELL",
        qty=qty,
        price_type="limit",
        limit_price=10000,
        idempotency_key="test-key",
    )


def market_sell_qty(code: str, qty: int) -> GatewayOrderRequest:
    return GatewayOrderRequest(
        account_no="0000009999",
        code=code,
        side="SELL",
        qty=qty,
        price_type="market",
        limit_price=None,
        idempotency_key="test-key",
    )


def snapshot(**updates):
    payload = {
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "financial_snapshot_ready": True,
        "orderable_cash": 100000,
        "holdings": [{"code": "005930", "qty": 5, "sellable_qty": 5}],
        "open_orders": [],
    }
    payload.update(updates)
    return payload


class GatewayOrderSafetyTests(unittest.TestCase):
    def test_blocks_duplicate_same_symbol_side_working_order(self) -> None:
        result = preview_gateway_order(
            snapshot=snapshot(open_orders=[{"code": "005930", "side": "BUY", "remaining_qty": 1}]),
            request=buy("005930"),
        )

        self.assertIn("working order already exists", result.blockers)
        self.assertFalse(result.accepted)

    def test_blocks_buy_when_pending_exposure_exceeds_cash(self) -> None:
        result = preview_gateway_order(
            snapshot=snapshot(orderable_cash=10000, open_orders=[{"code": "000660", "side": "BUY", "remaining_qty": 1, "price": 9000}]),
            request=buy("005930", qty=1, limit_price=5000),
        )

        self.assertIn("pending buy exposure exceeds orderable cash", result.blockers)
        self.assertFalse(result.accepted)

    def test_blocks_buy_when_orderable_cash_is_unavailable_or_zero(self) -> None:
        result = preview_gateway_order(snapshot=snapshot(orderable_cash=0), request=buy("005930", qty=1, limit_price=5000))

        self.assertIn("orderable cash is unavailable", result.blockers)
        self.assertFalse(result.accepted)

    def test_blocks_sell_above_broker_sellable_quantity(self) -> None:
        result = preview_gateway_order(
            snapshot=snapshot(holdings=[{"code": "005930", "qty": 5, "sellable_qty": 3}]),
            request=sell_qty("005930", 4),
        )

        self.assertIn("sell quantity exceeds broker sellable quantity", result.blockers)
        self.assertFalse(result.accepted)

    def test_blocks_stale_snapshot_for_live_order_preview(self) -> None:
        stale_at = (datetime.now(KST) - timedelta(minutes=10)).isoformat(timespec="seconds")

        result = preview_gateway_order(snapshot=snapshot(generated_at=stale_at), request=buy("005930"))

        self.assertIn("gateway snapshot is stale", result.blockers)
        self.assertFalse(result.accepted)

    def test_accepts_small_buy_when_cash_snapshot_and_idempotency_are_valid(self) -> None:
        result = preview_gateway_order(snapshot=snapshot(orderable_cash=100000), request=buy("005930", qty=1, limit_price=10000))

        self.assertTrue(result.accepted)
        self.assertEqual(result.normalized_request["code"], "005930")
        self.assertEqual(result.reserved_exposure["requested_value"], 10000)

    def test_accepts_market_sell_without_limit_price_when_sellable_qty_is_available(self) -> None:
        result = preview_gateway_order(snapshot=snapshot(), request=market_sell_qty("005930", 1))

        self.assertTrue(result.accepted)
        self.assertNotIn("positive limit_price is required for limit preview", result.blockers)


if __name__ == "__main__":
    unittest.main()
