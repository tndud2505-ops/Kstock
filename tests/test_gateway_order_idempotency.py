import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from domains.execution.order_intent_journal import OrderIntentJournal

KST = timezone(timedelta(hours=9))

ROOT = Path(__file__).resolve().parents[1]
_GATEWAY_PATH = ROOT / "platform" / "api" / "kiwoom_session_gateway.py"
_GATEWAY_SPEC = spec_from_file_location("kiwom_session_gateway_idempotency", _GATEWAY_PATH)
if _GATEWAY_SPEC is None or _GATEWAY_SPEC.loader is None:
    raise RuntimeError(f"Unable to load KiwoomSessionGateway from {_GATEWAY_PATH}")
_GATEWAY_MODULE = module_from_spec(_GATEWAY_SPEC)
_GATEWAY_SPEC.loader.exec_module(_GATEWAY_MODULE)
KiwoomSessionGateway = _GATEWAY_MODULE.KiwoomSessionGateway


class SubmittingFakeKiwoomClient:
    def __init__(self, *, timeout_after_submit: bool = False) -> None:
        self.submit_call_count = 0
        self.timeout_after_submit = timeout_after_submit

    def is_connected(self) -> bool:
        return True

    def backend_status(self) -> dict:
        return {"backend": "fake", "connected": True, "server_mode": "real"}

    def get_account_numbers(self) -> list[str]:
        return ["0000009999"]

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        return {
            "account_no": account_no,
            "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
            "financial_snapshot_ready": True,
            "orderable_cash": 1000000,
        }

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict]:
        return [{"code": "005930", "qty": 10, "sellable_qty": 10}]

    def get_open_orders(self, *, account_no: str) -> list[dict]:
        return []

    def get_recent_order_history(self, *, account_no: str, password: str = "", order_date: str | None = None) -> list[dict]:
        return []

    def submit_stock_order(self, **payload):
        self.submit_call_count += 1
        if self.timeout_after_submit:
            raise TimeoutError("broker response timed out after submit")
        return {"accepted": True, "ret_code": 0, "request_name": "WEB_BUY_005930", "broker_order_no": "12345"}


def order(idempotency_key: str = "key-1", *, session_id: str = "session-1", confirm_live: bool = True) -> dict:
    return {
        "account_no": "0000009999",
        "gateway_session_id": session_id,
        "confirm_live": confirm_live,
        "code": "005930",
        "side": "BUY",
        "qty": 1,
        "price_type": "limit",
        "limit_price": 71000,
        "idempotency_key": idempotency_key,
    }


class GatewayOrderIdempotencyTests(unittest.TestCase):
    def test_live_submit_requires_confirm_live_and_matching_gateway_session(self) -> None:
        client = SubmittingFakeKiwoomClient()
        gateway = KiwoomSessionGateway(client, session_id="session-1", live_orders_enabled=True)

        missing_confirm = gateway.submit_order(order("missing-confirm", confirm_live=False))
        wrong_session = gateway.submit_order(order("wrong-session", session_id="other-session"))

        self.assertFalse(missing_confirm["accepted"])
        self.assertEqual(missing_confirm["status"], "LIVE_SUBMIT_BLOCKED")
        self.assertIn("confirm_live=true is required before live gateway submit", missing_confirm["blockers"])
        self.assertFalse(wrong_session["accepted"])
        self.assertIn("gateway_session_id must match the active Gateway session", wrong_session["blockers"])
        self.assertEqual(client.submit_call_count, 0)

    def test_replaying_same_idempotency_key_does_not_call_submit_twice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient()
            gateway = KiwoomSessionGateway(
                client,
                session_id="session-1",
                intent_journal=OrderIntentJournal(Path(tmp) / "journal.json"),
                live_orders_enabled=True,
            )
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999"})

            first = gateway.submit_order(order("k1"))
            second = gateway.submit_order(order("k1"))

        self.assertTrue(first["accepted"])
        self.assertEqual(first["request_id"], second["request_id"])
        self.assertEqual(second["status"], "ACCEPTED")
        self.assertEqual(client.submit_call_count, 1)

    def test_timeout_after_submit_requires_reconciliation_before_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient(timeout_after_submit=True)
            gateway = KiwoomSessionGateway(
                client,
                session_id="session-1",
                intent_journal=OrderIntentJournal(Path(tmp) / "journal.json"),
                live_orders_enabled=True,
            )
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999"})

            result = gateway.submit_order(order("k2"))

            self.assertFalse(result["accepted"])
            self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
            self.assertFalse(gateway.retry_allowed("k2"))
            self.assertEqual(client.submit_call_count, 1)

    def test_cancel_requires_original_order_number_and_remaining_qty(self) -> None:
        gateway = KiwoomSessionGateway(SubmittingFakeKiwoomClient(), live_orders_enabled=True)

        missing_order_no = gateway.cancel_order({"account_no": "0000009999", "code": "005930", "remaining_qty": 1})
        missing_qty = gateway.cancel_order({"account_no": "0000009999", "code": "005930", "order_no": "12345"})

        self.assertFalse(missing_order_no["accepted"])
        self.assertIn("original order number is required", missing_order_no["blockers"])
        self.assertFalse(missing_qty["accepted"])
        self.assertIn("remaining quantity is required", missing_qty["blockers"])


if __name__ == "__main__":
    unittest.main()
