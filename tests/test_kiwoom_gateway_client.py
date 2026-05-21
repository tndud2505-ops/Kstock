import unittest

from domains.execution.account_service_application import AccountService
from domains.execution.kiwoom_gateway_client import KiwoomGatewayClient


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses if isinstance(responses, list) else [responses])
        self.requests: list[dict] = []

    def __call__(self, payload: dict) -> dict:
        self.requests.append(dict(payload))
        if not self.responses:
            return {"ok": True}
        return dict(self.responses.pop(0))


class KiwoomGatewayClientTests(unittest.TestCase):
    def test_gateway_client_implements_session_port_without_raw_kiwoom_client(self) -> None:
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=FakeTransport({"ok": True}))

        self.assertTrue(client.kiwoom_session_port)
        self.assertIsNone(client.raw_client)

    def test_gateway_client_status_maps_connected_and_backend(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "backend": "external_gateway", "session_id": "abc"},
                {"ok": True, "connected": True, "backend": "external_gateway", "session_id": "abc"},
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        self.assertTrue(client.is_connected())
        status = client.backend_status()

        self.assertEqual(status["backend"], "external_gateway")
        self.assertTrue(status["connected"])
        self.assertEqual(status["session_id"], "abc")
        self.assertEqual(transport.requests[0]["action"], "status")

    def test_gateway_client_backend_status_refreshes_instead_of_reusing_stale_connection(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "backend": "external_gateway", "session_id": "abc"},
                {"ok": True, "connected": False, "backend": "external_gateway", "session_id": "abc"},
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        self.assertTrue(client.backend_status()["connected"])
        self.assertFalse(client.backend_status()["connected"])
        self.assertEqual([request["action"] for request in transport.requests], ["status", "status"])

    def test_gateway_client_login_sends_explicit_connect_confirmation(self) -> None:
        transport = FakeTransport({"ok": True, "connected": True, "status": "CONNECTED"})
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        client.login(timeout_sec=12)

        self.assertEqual(transport.requests[0]["action"], "connect")
        self.assertTrue(transport.requests[0]["confirm_connect"])
        self.assertEqual(transport.requests[0]["timeout_sec"], 12)

    def test_gateway_client_delegates_account_snapshot_methods(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "accounts": ["0000009999"]},
                {
                    "ok": True,
                    "snapshot": {"account_no": "0000009999", "deposit": 1000},
                    "holdings": [{"code": "005930", "qty": 1}],
                    "open_orders": [{"code": "005930", "order_no": "1"}],
                    "order_history": [{"code": "005930", "order_no": "1"}],
                },
                {
                    "ok": True,
                    "snapshot": {"account_no": "0000009999", "deposit": 1000},
                    "holdings": [{"code": "005930", "qty": 1}],
                    "open_orders": [{"code": "005930", "order_no": "1"}],
                    "order_history": [{"code": "005930", "order_no": "1"}],
                },
                {
                    "ok": True,
                    "snapshot": {"account_no": "0000009999", "deposit": 1000},
                    "holdings": [{"code": "005930", "qty": 1}],
                    "open_orders": [{"code": "005930", "order_no": "1"}],
                    "order_history": [{"code": "005930", "order_no": "1"}],
                },
                {
                    "ok": True,
                    "snapshot": {"account_no": "0000009999", "deposit": 1000},
                    "holdings": [{"code": "005930", "qty": 1}],
                    "open_orders": [{"code": "005930", "order_no": "1"}],
                    "order_history": [{"code": "005930", "order_no": "1"}],
                },
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        self.assertEqual(client.get_account_numbers(), ["0000009999"])
        self.assertEqual(client.get_account_overview(account_no="0000009999")["deposit"], 1000)
        self.assertEqual(client.get_account_holdings(account_no="0000009999")[0]["code"], "005930")
        self.assertEqual(client.get_open_orders(account_no="0000009999")[0]["order_no"], "1")
        self.assertEqual(client.get_recent_order_history(account_no="0000009999")[0]["order_no"], "1")

        self.assertEqual(transport.requests[1]["action"], "account_snapshot")

    def test_gateway_client_does_not_collapse_unavailable_holdings_to_empty_list(self) -> None:
        transport = FakeTransport({"ok": False, "error": "gateway_disconnected"})
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        with self.assertRaisesRegex(RuntimeError, "gateway_disconnected"):
            client.get_account_holdings(account_no="0000009999")

    def test_gateway_client_requires_holdings_field_before_returning_empty_list(self) -> None:
        transport = FakeTransport({"ok": True, "snapshot": {"account_no": "0000009999"}})
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        with self.assertRaisesRegex(RuntimeError, "holdings unavailable"):
            client.get_account_holdings(account_no="0000009999")

    def test_account_service_preserves_external_gateway_holdings_errors(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "accounts": ["0000009999"]},
                {"ok": False, "error": "gateway_disconnected"},
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)
        service = AccountService(client, account_no="0000009999")

        with self.assertRaisesRegex(RuntimeError, "gateway_disconnected"):
            service.get_holdings()

    def test_gateway_client_quotes_and_submit_stock_order_stays_blocked_before_phase_5(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "quotes": [{"code": "005930", "price": 71000, "source": "live"}]},
                {"ok": False, "status": "NOT_IMPLEMENTED", "accepted": False, "submitted": False},
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        self.assertEqual(client.get_current_price("005930"), 71000)
        result = client.submit_stock_order(account_no="1", code="005930", side="buy", qty=1)

        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertEqual(transport.requests[-1]["action"], "order_submit")


if __name__ == "__main__":
    unittest.main()
