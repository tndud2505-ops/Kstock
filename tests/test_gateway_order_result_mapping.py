import unittest

from domains.execution.broker_client_infra import (
    BrokerClient,
    broker_payload_identity_conflicts,
    broker_payload_order_no,
)


class _GatewayOrderResultClient:
    def __init__(self, payload: dict) -> None:
        self.payload = dict(payload)

    def submit_stock_order(self, **payload):
        return dict(self.payload)


class _RestOrderResultClient(_GatewayOrderResultClient):
    kiwoom_rest_execution_adapter = True

    def __init__(self, payload: dict) -> None:
        super().__init__(payload)
        self.request: dict = {}

    def submit_stock_order(self, **payload):
        self.request = dict(payload)
        return dict(self.payload)


def _ready_context(**_: object) -> dict:
    return {"account_no": "0000009999", "live_ready": True}


class GatewayOrderResultMappingTests(unittest.TestCase):
    def test_equivalent_zero_padded_order_numbers_preserve_padded_canonical(self) -> None:
        order_no = broker_payload_order_no(
            {
                "order_no": "123",
                "broker_response": {"ord_no": "0000123"},
            }
        )

        self.assertEqual(order_no, "0000123")

    def test_nested_gateway_identity_conflict_is_detected_for_longterm_writer(self) -> None:
        conflicts = broker_payload_identity_conflicts(
            {
                "broker_response": {
                    "account_no": "1111111111",
                    "order_qty": 3,
                }
            },
            expected_account_no="0000009999",
            expected_order_qty=1,
        )

        self.assertEqual(len(conflicts), 2)

    def test_conflicting_broker_identity_becomes_reconciliation_pending(self) -> None:
        broker = BrokerClient(
            mode="real",
            client=_GatewayOrderResultClient(
                {
                    "accepted": True,
                    "submitted": True,
                    "status": "SUBMITTED",
                    "ord_no": "0000123",
                    "account_no": "1111111111",
                    "order_qty": 9,
                }
            ),
            account_context_provider=_ready_context,
        )

        result = broker.place_buy(code="005930", qty=1, price=71_000)

        self.assertFalse(result.ok)
        self.assertTrue(result.fill_pending)
        self.assertEqual(result.status, "RECONCILIATION_REQUIRED")
        self.assertEqual(result.metadata["account_no"], "0000009999")
        self.assertEqual(result.metadata["order_qty"], 1)
        self.assertEqual(len(result.metadata["broker_identity_conflicts"]), 2)

    def test_rest_order_receives_explicit_idempotency_and_pilot_context(self) -> None:
        client = _RestOrderResultClient(
            {
                "accepted": True,
                "submitted": True,
                "status": "SUBMITTED",
                "ord_no": "0000123",
                "request_name": "0000123",
                "request_id": "rest-pilot-buy-nonce-1",
            }
        )
        broker = BrokerClient(mode="real", client=client, account_context_provider=_ready_context)
        context = object()

        result = broker.place_buy(
            code="005930",
            qty=1,
            price=71_000,
            idempotency_key="rest-pilot-buy-nonce-1",
            pilot_context=context,
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.order_id, "0000123")
        self.assertEqual(result.metadata["account_no"], "0000009999")
        self.assertEqual(result.metadata["order_qty"], 1)
        self.assertEqual(client.request["rqname"], "rest-pilot-buy-nonce-1")
        self.assertIs(client.request["pilot_context"], context)

    def test_gateway_block_reason_is_preserved_in_broker_order_result(self) -> None:
        broker = BrokerClient(
            mode="real",
            client=_GatewayOrderResultClient(
                {
                    "accepted": False,
                    "submitted": False,
                    "status": "LIVE_SUBMIT_BLOCKED",
                    "blockers": ["active gateway order intent already exists"],
                    "request_id": "request-1",
                }
            ),
            account_context_provider=_ready_context,
        )

        result = broker.place_buy(code="005930", qty=1, price=71000)

        self.assertFalse(result.ok)
        self.assertFalse(result.fill_pending)
        self.assertEqual(result.status, "LIVE_SUBMIT_BLOCKED")
        self.assertEqual(result.order_id, "request-1")
        self.assertIn("active gateway order intent already exists", result.reason)
        self.assertEqual(result.metadata["blockers"], ["active gateway order intent already exists"])

    def test_gateway_reconciliation_required_is_not_reported_as_rejected(self) -> None:
        broker = BrokerClient(
            mode="real",
            client=_GatewayOrderResultClient(
                {
                    "accepted": False,
                    "submitted": True,
                    "status": "RECONCILIATION_REQUIRED",
                    "reason": "broker response timed out after submit",
                    "request_id": "request-2",
                }
            ),
            account_context_provider=_ready_context,
        )

        result = broker.place_buy(code="005930", qty=1, price=71000)

        self.assertFalse(result.ok)
        self.assertTrue(result.fill_pending)
        self.assertEqual(result.status, "RECONCILIATION_REQUIRED")
        self.assertEqual(result.order_id, "request-2")
        self.assertIn("broker response timed out after submit", result.reason)

    def test_gateway_rejected_result_is_not_fill_pending_even_if_submitted_flag_is_true(self) -> None:
        broker = BrokerClient(
            mode="real",
            client=_GatewayOrderResultClient(
                {
                    "accepted": False,
                    "submitted": True,
                    "status": "REJECTED",
                    "reason": "Kiwoom order rejected (ret_code=-308).",
                    "request_id": "request-3",
                }
            ),
            account_context_provider=_ready_context,
        )

        result = broker.place_buy(code="005930", qty=1, price=71000)

        self.assertFalse(result.ok)
        self.assertFalse(result.fill_pending)
        self.assertEqual(result.status, "REJECTED")
        self.assertEqual(result.order_id, "request-3")

    def test_gateway_terminal_cancel_replay_is_not_fill_pending(self) -> None:
        broker = BrokerClient(
            mode="real",
            client=_GatewayOrderResultClient(
                {
                    "accepted": False,
                    "submitted": False,
                    "status": "FILLED",
                    "reason": "original order already filled before cancel completed",
                    "request_id": "request-4",
                }
            ),
            account_context_provider=_ready_context,
        )

        result = broker.cancel_order(code="005930", qty=1, side="SELL", order_no="12345")

        self.assertFalse(result.ok)
        self.assertFalse(result.fill_pending)
        self.assertEqual(result.status, "FILLED")
        self.assertEqual(result.order_id, "request-4")
        self.assertIn("original order already filled", result.reason)

    def test_gateway_canceled_terminal_cancel_replay_ignores_stale_submitted_flag(self) -> None:
        broker = BrokerClient(
            mode="real",
            client=_GatewayOrderResultClient(
                {
                    "accepted": False,
                    "submitted": True,
                    "status": "CANCELED",
                    "reason": "original order already cancelled before duplicate cancel completed",
                    "request_id": "request-5",
                }
            ),
            account_context_provider=_ready_context,
        )

        result = broker.cancel_order(code="005930", qty=1, side="SELL", order_no="12345")

        self.assertFalse(result.ok)
        self.assertFalse(result.fill_pending)
        self.assertEqual(result.status, "CANCELED")
        self.assertEqual(result.order_id, "request-5")
        self.assertIn("original order already cancelled", result.reason)


if __name__ == "__main__":
    unittest.main()
