import unittest

from domains.execution.kiwoom_session_port import InProcessKiwoomSessionAdapter, ensure_kiwoom_session_port
from domains.execution.broker_client_infra import BrokerClient


class _FakeKiwoomClient:
    def __init__(self) -> None:
        self.calls = []

    def is_connected(self) -> bool:
        return True

    def ensure_login(self) -> None:
        self.calls.append({"method": "ensure_login"})

    def login(self, timeout_sec: float = 60.0) -> None:
        self.calls.append({"method": "login", "timeout_sec": timeout_sec})

    def backend_status(self):
        return {"backend": "real", "connected": True}

    def get_account_numbers(self):
        return ["0000009999"]

    def get_server_gubun(self):
        return "1"

    def get_account_overview(self, *, account_no: str, password: str = ""):
        return {"account_no": account_no, "deposit": 1000}

    def get_account_holdings(self, *, account_no: str, password: str = ""):
        return [{"code": "005930", "qty": 1}]

    def get_open_orders(self, *, account_no: str):
        return [{"code": "005930", "order_no": "1"}]

    def get_recent_order_history(self, *, account_no: str, password: str = "", order_date=None):
        return [{"code": "005930", "order_no": "1", "order_date": order_date}]

    def get_current_price(self, code: str):
        return 71000

    def get_current_prices(self, codes):
        return {str(code or "").strip().upper()[-6:]: 71000 for code in codes if str(code or "").strip()}

    def get_daily(self, code: str, end_yyyymmdd: str | None = None):
        return [{"date": end_yyyymmdd, "close": 71000, "code": code}]

    def drain_chejan_events(self, *, limit: int = 200):
        return [{"event_type": "order", "limit": limit}]

    def submit_stock_order(self, **payload):
        self.calls.append({"method": "submit_stock_order", **payload})
        return {"accepted": True, "ret_code": 0, "request_name": "WEB_BUY_005930"}


class KiwoomSessionPortTests(unittest.TestCase):
    def test_adapter_delegates_session_account_quote_and_order_calls(self) -> None:
        fake = _FakeKiwoomClient()
        port = InProcessKiwoomSessionAdapter(fake)

        self.assertTrue(port.is_connected())
        self.assertEqual(port.backend_status()["backend"], "real")
        self.assertEqual(port.get_account_numbers(), ["0000009999"])
        self.assertEqual(port.get_account_overview(account_no="0000009999")["deposit"], 1000)
        self.assertEqual(port.get_account_holdings(account_no="0000009999")[0]["code"], "005930")
        self.assertEqual(port.get_open_orders(account_no="0000009999")[0]["order_no"], "1")
        self.assertEqual(port.get_recent_order_history(account_no="0000009999", order_date="20260521")[0]["order_date"], "20260521")
        self.assertEqual(port.get_current_price("005930"), 71000)
        self.assertEqual(port.get_current_prices(["A005930", "000660"])["005930"], 71000)
        self.assertEqual(port.get_daily("005930", end_yyyymmdd="20260524")[0]["close"], 71000)
        self.assertEqual(port.drain_chejan_events(limit=3)[0]["limit"], 3)

        result = port.submit_stock_order(
            account_no="0000009999",
            code="005930",
            side="buy",
            qty=1,
            price=71000,
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(fake.calls[-1]["method"], "submit_stock_order")

    def test_session_port_contract_includes_daily_bars_for_split_scan(self) -> None:
        self.assertIn("get_daily", InProcessKiwoomSessionAdapter.__dict__)

    def test_ensure_session_port_is_idempotent(self) -> None:
        fake = _FakeKiwoomClient()
        port = ensure_kiwoom_session_port(fake)

        self.assertIs(port, ensure_kiwoom_session_port(port))
        self.assertIs(port.raw_client, fake)

    def test_broker_client_uses_session_port_without_direct_kiwoom_dependency(self) -> None:
        fake = _FakeKiwoomClient()
        port = InProcessKiwoomSessionAdapter(fake)
        broker = BrokerClient(
            mode="real",
            client=port,
            account_context_provider=lambda side: {
                "account_no": "0000009999",
                "live_ready": True,
            },
        )

        result = broker.place_buy(code="005930", qty=1, price=71000)

        self.assertTrue(result.ok)
        self.assertTrue(result.fill_pending)
        self.assertEqual(fake.calls[-1]["side"], "buy")


if __name__ == "__main__":
    unittest.main()
