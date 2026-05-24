import unittest

from domains.execution.broker_client_infra import BrokerClient


class _GatewayOrderResultClient:
    def __init__(self, payload: dict) -> None:
        self.payload = dict(payload)

    def submit_stock_order(self, **payload):
        return dict(self.payload)


def _ready_context(**_: object) -> dict:
    return {"account_no": "0000009999", "live_ready": True}


class GatewayOrderResultMappingTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
