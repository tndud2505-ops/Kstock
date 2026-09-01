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

    def test_gateway_client_account_snapshot_helpers_send_explicit_include_flags(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "snapshot": {"account_no": "0000009999", "deposit": 1000}},
                {"ok": True, "holdings": [{"code": "005930", "qty": 1}]},
                {"ok": True, "open_orders": [{"code": "005930", "order_no": "1"}]},
                {"ok": True, "order_history": [{"code": "005930", "order_no": "1"}]},
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        client.get_account_overview(account_no="0000009999")
        client.get_account_holdings(account_no="0000009999")
        client.get_open_orders(account_no="0000009999")
        client.get_recent_order_history(account_no="0000009999")

        overview_request, holdings_request, open_orders_request, history_request = transport.requests
        self.assertFalse(overview_request["include_holdings"])
        self.assertFalse(overview_request["include_open_orders"])
        self.assertFalse(overview_request["include_order_history"])
        self.assertTrue(holdings_request["include_holdings"])
        self.assertFalse(holdings_request["include_open_orders"])
        self.assertFalse(holdings_request["include_order_history"])
        self.assertFalse(open_orders_request["include_holdings"])
        self.assertTrue(open_orders_request["include_open_orders"])
        self.assertFalse(open_orders_request["include_order_history"])
        self.assertFalse(history_request["include_holdings"])
        self.assertFalse(history_request["include_open_orders"])
        self.assertTrue(history_request["include_order_history"])

    def test_gateway_client_recent_order_history_preserves_mismatched_cached_order_date_context(self) -> None:
        transport = FakeTransport(
            {
                "ok": False,
                "error": "gateway_snapshot_unavailable",
                "reason": "Cached gateway snapshot order history belongs to a different order_date; refresh the requested order date first.",
                "requested_order_date": "20260528",
                "cached_order_history_date": "20260527",
            }
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        with self.assertRaisesRegex(
            RuntimeError,
            "20260528.*20260527|20260527.*20260528",
        ):
            client.get_recent_order_history(account_no="0000009999", order_date="20260528")

        self.assertEqual(transport.requests[0]["action"], "account_snapshot")
        self.assertEqual(transport.requests[0]["order_date"], "20260528")
        self.assertTrue(transport.requests[0]["include_order_history"])

    def test_gateway_client_account_snapshot_preserves_mismatched_account_context(self) -> None:
        transport = FakeTransport(
            {
                "ok": False,
                "error": "gateway_snapshot_unavailable",
                "reason": "Cached gateway snapshot belongs to a different account; refresh the requested account first.",
                "requested_account_no": "0000002222",
                "cached_account_no": "0000001111",
            }
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        with self.assertRaisesRegex(
            RuntimeError,
            "0000002222.*0000001111|0000001111.*0000002222",
        ):
            client.get_account_overview(account_no="0000002222")

        self.assertEqual(transport.requests[0]["action"], "account_snapshot")
        self.assertEqual(transport.requests[0]["account_no"], "0000002222")
        self.assertFalse(transport.requests[0]["include_holdings"])
        self.assertFalse(transport.requests[0]["include_open_orders"])
        self.assertFalse(transport.requests[0]["include_order_history"])

    def test_gateway_client_requires_snapshot_field_before_returning_empty_overview(self) -> None:
        transport = FakeTransport({"ok": True, "resolved_account_no": "0000009999"})
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        with self.assertRaisesRegex(RuntimeError, "snapshot unavailable"):
            client.get_account_overview(account_no="0000009999")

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
                {"ok": True, "connected": True, "session_id": "gateway-session-1"},
                {"ok": False, "status": "NOT_IMPLEMENTED", "accepted": False, "submitted": False},
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        self.assertEqual(client.get_current_price("005930"), 71000)
        result = client.submit_stock_order(account_no="1", code="005930", side="buy", qty=1)

        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertEqual(transport.requests[-1]["action"], "order_submit")
        self.assertTrue(transport.requests[-1]["confirm_live"])
        self.assertEqual(transport.requests[-1]["gateway_session_id"], "gateway-session-1")
        self.assertTrue(transport.requests[-1]["idempotency_key"])

    def test_gateway_client_uses_explicit_request_name_as_order_idempotency_key(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "session_id": "gateway-session-1"},
                {"ok": False, "status": "NOT_IMPLEMENTED", "accepted": False, "submitted": False},
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        client.submit_stock_order(
            account_no="0000009999",
            code="005930",
            side="buy",
            qty=1,
            rqname="sequential-buy-20260828-005930-stage-1",
        )

        self.assertEqual(
            transport.requests[-1]["idempotency_key"],
            "sequential-buy-20260828-005930-stage-1",
        )

    def test_gateway_client_get_current_price_surfaces_gateway_request_errors(self) -> None:
        transport = FakeTransport({"ok": False, "error": "gateway_request_queue_full"})
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        with self.assertRaisesRegex(RuntimeError, "gateway_request_queue_full"):
            client.get_current_price("005930")

        self.assertEqual(transport.requests[0]["action"], "quotes")
        self.assertEqual(transport.requests[0]["codes"], ["005930"])

    def test_gateway_client_get_current_prices_uses_single_batch_quote_request(self) -> None:
        transport = FakeTransport(
            {
                "ok": True,
                "quotes": [
                    {"code": "005930", "price": 71000, "source": "live"},
                    {"code": "000660", "price": 121000, "source": "live"},
                ],
            }
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        payload = client.get_current_prices(["A005930", "000660"])

        self.assertEqual(payload["005930"], 71000.0)
        self.assertEqual(payload["000660"], 121000.0)
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(transport.requests[0]["action"], "quotes")
        self.assertEqual(transport.requests[0]["codes"], ["005930", "000660"])

    def test_gateway_client_get_daily_delegates_to_gateway_daily_bars(self) -> None:
        transport = FakeTransport(
            {
                "ok": True,
                "code": "005930",
                "daily": [
                    {"date": "20260521", "open": 70000, "high": 72000, "low": 69000, "close": 71000, "volume": 1000},
                    {"date": "20260522", "open": 71000, "high": 73000, "low": 70500, "close": 72500, "volume": 1200},
                ],
            }
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        df = client.get_daily("005930", end_yyyymmdd="20260524")

        self.assertEqual(transport.requests[0]["action"], "daily_bars")
        self.assertEqual(transport.requests[0]["code"], "005930")
        self.assertEqual(transport.requests[0]["end_yyyymmdd"], "20260524")
        self.assertEqual([row["close"] for row in df], [71000, 72500])

    def test_gateway_client_get_foreign_avg_prices_delegates_to_gateway_action(self) -> None:
        transport = FakeTransport(
            {
                "ok": True,
                "code": "005930",
                "foreign_avg": {"5": 71234.0, "20": 70111.0, "40": None},
            }
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        payload = client.get_foreign_avg_prices("005930", "20260524", windows=(5, 20, 40))

        self.assertEqual(transport.requests[0]["action"], "foreign_avg_prices")
        self.assertEqual(transport.requests[0]["code"], "005930")
        self.assertEqual(transport.requests[0]["end_yyyymmdd"], "20260524")
        self.assertEqual(transport.requests[0]["windows"], [5, 20, 40])
        self.assertEqual(payload, {"5": 71234.0, "20": 70111.0, "40": None})

    def test_gateway_client_get_foreign_avg_price_source_delegates_to_gateway_action(self) -> None:
        transport = FakeTransport(
            {
                "ok": True,
                "code": "005930",
                "foreign_source": [
                    {"date": "20260523", "foreign_net_qty": 1000, "foreign_net_amt": None},
                    {"date": "20260524", "foreign_net_qty": -500, "foreign_net_amt": None},
                ],
            }
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        payload = client.get_foreign_avg_price_source("005930", "20260524", count=200)

        self.assertEqual(transport.requests[0]["action"], "foreign_avg_price_source")
        self.assertEqual(transport.requests[0]["code"], "005930")
        self.assertEqual(transport.requests[0]["end_yyyymmdd"], "20260524")
        self.assertEqual(transport.requests[0]["count"], 200)
        self.assertEqual(payload[0]["foreign_net_qty"], 1000)

    def test_gateway_client_drain_chejan_events_surfaces_gateway_errors(self) -> None:
        transport = FakeTransport({"ok": False, "error": "gateway_request_queue_full"})
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        with self.assertRaisesRegex(RuntimeError, "gateway_request_queue_full"):
            client.drain_chejan_events(limit=200)

    def test_gateway_client_drain_chejan_events_returns_events_and_forwards_limit(self) -> None:
        transport = FakeTransport({"ok": True, "events": [{"event_type": "order", "order_no": "12345"}]})
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        events = client.drain_chejan_events(limit=37)

        self.assertEqual(events, [{"event_type": "order", "order_no": "12345"}])
        self.assertEqual(transport.requests[0], {"action": "chejan_events", "limit": 37})

    def test_gateway_client_requires_events_field_before_returning_empty_chejan_list(self) -> None:
        transport = FakeTransport({"ok": True})
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        with self.assertRaisesRegex(RuntimeError, "events unavailable"):
            client.drain_chejan_events(limit=200)

    def test_gateway_client_live_submit_maps_gateway_acceptance(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "session_id": "gateway-session-1"},
                {
                    "ok": True,
                    "accepted": True,
                    "submitted": True,
                    "status": "ACCEPTED",
                    "request_id": "request-1",
                    "broker_response": {"ret_code": 0, "request_name": "BUY-005930"},
                },
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        result = client.submit_stock_order(account_no="1", code="005930", side="buy", qty=1, price=71000)

        self.assertTrue(result["accepted"])
        self.assertTrue(result["submitted"])
        self.assertEqual(result["ret_code"], 0)
        self.assertEqual(result["request_name"], "BUY-005930")
        self.assertEqual(transport.requests[-1]["limit_price"], 71000)
        self.assertTrue(transport.requests[-1]["confirm_live"])

    def test_gateway_client_market_sell_uses_market_price_type_and_zero_limit_price(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "session_id": "gateway-session-1"},
                {
                    "ok": True,
                    "accepted": True,
                    "submitted": True,
                    "status": "ACCEPTED",
                    "request_id": "request-2",
                    "broker_response": {"ret_code": 0, "request_name": "SELL-473490"},
                },
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        result = client.submit_stock_order(account_no="1", code="473490", side="sell", qty=5, price=0, hoga="03")

        self.assertTrue(result["accepted"])
        self.assertEqual(transport.requests[-1]["price_type"], "market")
        self.assertEqual(transport.requests[-1]["limit_price"], 0)
        self.assertEqual(transport.requests[-1]["hoga"], "03")

    def test_gateway_client_maps_order_submit_timeout_to_reconciliation_required(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "session_id": "gateway-session-1"},
                {"ok": False, "error": "timed out", "error_type": "timeout"},
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        result = client.submit_stock_order(account_no="1", code="005930", side="buy", qty=1, price=71000)

        self.assertFalse(result["accepted"])
        self.assertTrue(result["submitted"])
        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
        self.assertIn("timed out", result["reason"])
        self.assertEqual(transport.requests[-1]["action"], "order_submit")

    def test_gateway_client_live_cancel_uses_cancel_action_and_session_guard(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "session_id": "gateway-session-1"},
                {
                    "ok": True,
                    "accepted": True,
                    "submitted": True,
                    "status": "ACCEPTED",
                    "request_id": "cancel-request-1",
                    "broker_response": {"ret_code": 0, "request_name": "cancel_buy-005930"},
                },
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        result = client.submit_stock_order(
            account_no="1",
            code="005930",
            side="cancel_buy",
            qty=3,
            order_no="12345",
        )

        self.assertTrue(result["accepted"])
        self.assertTrue(result["submitted"])
        self.assertEqual(result["ret_code"], 0)
        self.assertEqual(transport.requests[-1]["action"], "order_cancel")
        self.assertEqual(transport.requests[-1]["remaining_qty"], 3)
        self.assertEqual(transport.requests[-1]["order_no"], "12345")
        self.assertTrue(transport.requests[-1]["confirm_live"])
        self.assertEqual(transport.requests[-1]["gateway_session_id"], "gateway-session-1")
        self.assertTrue(transport.requests[-1]["idempotency_key"])

    def test_gateway_client_preserves_terminal_cancel_replay_without_marking_submitted(self) -> None:
        transport = FakeTransport(
            [
                {"ok": True, "connected": True, "session_id": "gateway-session-1"},
                {
                    "ok": False,
                    "accepted": False,
                    "submitted": False,
                    "status": "FILLED",
                    "request_id": "cancel-request-2",
                    "reason": "original order already filled before cancel completed",
                },
            ]
        )
        client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)

        result = client.submit_stock_order(
            account_no="1",
            code="005930",
            side="cancel_sell",
            qty=3,
            order_no="12345",
        )

        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertEqual(result["status"], "FILLED")
        self.assertEqual(result["request_name"], "cancel-request-2")
        self.assertEqual(transport.requests[-1]["action"], "order_cancel")


if __name__ == "__main__":
    unittest.main()
