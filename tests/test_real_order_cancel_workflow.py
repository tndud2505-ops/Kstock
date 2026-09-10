import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import BrokerClient, OrderResult
from domains.execution.execution_service_application import ExecutionService
from domains.execution.kiwoom_gateway_client import KiwoomGatewayClient
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_cancel_workflow", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class _MutableStateStore:
    def __init__(self, payload):
        self._payload = dict(payload)

    def load(self):
        return dict(self._payload)

    def save(self, payload):
        self._payload = dict(payload)


class _AcceptedClient:
    def __init__(self) -> None:
        self.calls = []

    def submit_stock_order(self, **payload):
        self.calls.append(payload)
        return {
            "accepted": True,
            "ret_code": 0,
            "request_name": f"WEB_{payload['side'].upper()}_{payload['code']}",
            "order_no": payload.get("order_no"),
        }


class _CancelBroker:
    mode = "real"

    def __init__(self) -> None:
        self.calls = []

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def cancel_order(self, *, code: str, qty: int, side: str, order_no: str) -> OrderResult:
        self.calls.append({"code": code, "qty": qty, "side": side, "order_no": order_no})
        return OrderResult(
            ok=True,
            order_id=f"WEB_CANCEL_{side.upper()}_{code}",
            fill_price=0.0,
            filled_qty=0,
            reason="real_cancel_submitted",
            status="CANCEL_SUBMITTED",
            broker_response_code=0,
            metadata={"order_no": order_no},
        )


class _TerminalReplayCancelBroker:
    mode = "real"

    def __init__(self) -> None:
        self.calls = []

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def cancel_order(self, *, code: str, qty: int, side: str, order_no: str) -> OrderResult:
        self.calls.append({"code": code, "qty": qty, "side": side, "order_no": order_no})
        return OrderResult(
            ok=False,
            order_id=f"WEB_CANCEL_{side.upper()}_{code}",
            fill_price=0.0,
            filled_qty=0,
            reason="original order already filled before cancel completed",
            status="FILLED",
            broker_response_code=0,
            metadata={
                "order_no": order_no,
                "source": "gateway_reconciliation",
                "reconciliation_source": "chejan_events",
            },
        )


class _CancelledTerminalReplayCancelBroker:
    mode = "real"

    def __init__(self) -> None:
        self.calls = []

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def cancel_order(self, *, code: str, qty: int, side: str, order_no: str) -> OrderResult:
        self.calls.append({"code": code, "qty": qty, "side": side, "order_no": order_no})
        return OrderResult(
            ok=False,
            order_id=f"WEB_CANCEL_{side.upper()}_{code}",
            fill_price=0.0,
            filled_qty=0,
            reason="original order already cancelled before cancel completed",
            status="CANCELLED",
            broker_response_code=0,
            metadata={
                "order_no": order_no,
                "source": "gateway_reconciliation",
                "reconciliation_source": "chejan_events",
            },
        )


class _CancelExecutionService:
    def __init__(self) -> None:
        self.calls = []

    def cancel_working_live_orders(self, **payload):
        self.calls.append(payload)
        return [
            {
                "code": "008060",
                "action": "CANCEL_SUBMITTED",
                "reason": payload.get("reason"),
                "order_no": "100001",
                "ok": True,
            }
        ]


class _GatewayTransport:
    def __init__(self, responses):
        self.responses = list(responses if isinstance(responses, list) else [responses])
        self.requests: list[dict] = []

    def __call__(self, payload: dict) -> dict:
        self.requests.append(dict(payload))
        if not self.responses:
            return {"ok": True}
        return dict(self.responses.pop(0))


class RealOrderCancelWorkflowTests(unittest.TestCase):
    def test_broker_submits_buy_cancel_with_original_order_number(self) -> None:
        seen_sides = []

        def context_provider(*, side: str):
            seen_sides.append(side)
            return {
                "account_no": "0000009999",
                "live_ready": True,
                "reason": "",
            }

        client = _AcceptedClient()
        broker = BrokerClient(mode="real", client=client, account_context_provider=context_provider)

        result = broker.cancel_order(code="008060", qty=3, side="BUY", order_no="1234567")

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "CANCEL_SUBMITTED")
        self.assertEqual(seen_sides, ["cancel_buy"])
        self.assertEqual(client.calls[0]["side"], "cancel_buy")
        self.assertEqual(client.calls[0]["order_no"], "1234567")
        self.assertEqual(client.calls[0]["price"], 0)

    def test_order_store_marks_cancel_requested_without_hiding_working_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = OrderStore(Path(temp_dir) / "orders.json")
            store.add(
                {
                    "action": "SELL",
                    "code": "008060",
                    "qty": 5,
                    "remaining_qty": 5,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "7654321",
                }
            )

            updated = store.mark_cancel_requested(
                order_no="7654321",
                code="008060",
                action="SELL",
                cancel_order_id="WEB_CANCEL_SELL_008060",
                reason="operator_cancel",
                metadata={"ret_code": 0},
            )
            row = store.list_recent(1)[0]
            pending = store.list_pending(10)

        self.assertTrue(updated)
        self.assertTrue(row["cancel_requested"])
        self.assertEqual(row["cancel_reason"], "operator_cancel")
        self.assertEqual(row["cancel_order_id"], "WEB_CANCEL_SELL_008060")
        self.assertEqual(len(pending), 1)

    def test_order_store_treats_cancel_confirmation_as_cancelled_not_filled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = OrderStore(Path(temp_dir) / "orders.json")

            row = store.upsert_live_order(
                {
                    "source": "opt10075",
                    "account_no": "0000009999",
                    "order_no": "0340819",
                    "original_order_no": "0339360",
                    "code": "120240",
                    "name": "Daejung",
                    "action": "BUY",
                    "order_status": "확인",
                    "order_qty": 13,
                    "remaining_qty": 0,
                    "filled_qty_total": 13,
                    "submitted_price": 0.0,
                    "fill_price": 0.0,
                    "last_fill_qty": 0.0,
                    "order_time": "102137",
                }
            )

        self.assertEqual(row["status"], "CANCELLED")
        self.assertEqual(row["normalized_status"], "CANCELLED")
        self.assertEqual(row["raw_order_status"], "확인")
        self.assertEqual(row["cancel_original_order_no"], "0339360")

    def test_strict_cancel_confirmation_reconciles_original_order_without_fake_fill(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = OrderStore(Path(temp_dir) / "orders.json")
            store.add(
                {
                    "action": "SELL",
                    "code": "120240",
                    "qty": 5,
                    "order_qty": 5,
                    "filled_qty": 2,
                    "remaining_qty": 3,
                    "status": "PARTIAL",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "account_no": "0000009999",
                    "order_no": "0339360",
                    "ts": "2026-09-10T10:20:00+09:00",
                }
            )

            reconciled = store.apply_order_history(
                [
                    {
                        "source": "ka10075",
                        "account_no": "0000009999",
                        "order_no": "0340819",
                        "original_order_no": "0339360",
                        "code": "120240",
                        "action": "SELL",
                        "order_status": "확인",
                        "order_qty": 5,
                        "remaining_qty": 0,
                        "filled_qty_total": 5,
                        "order_date": "2026-09-10",
                    }
                ]
            )[0]
            row = store.list_recent(1)[0]

        self.assertEqual(reconciled["status"], "CANCELLED")
        self.assertEqual(row["order_no"], "0339360")
        self.assertEqual(row["cancel_confirmation_order_no"], "0340819")
        self.assertEqual(row["filled_qty"], 2)
        self.assertEqual(row["remaining_qty"], 0)
        self.assertFalse(row["fill_pending"])

    def test_strict_cancel_confirmation_rejects_identity_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = OrderStore(Path(temp_dir) / "orders.json")
            store.add(
                {
                    "action": "SELL",
                    "code": "120240",
                    "qty": 5,
                    "order_qty": 5,
                    "remaining_qty": 5,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "account_no": "0000009999",
                    "order_no": "0339360",
                    "ts": "2026-09-10T10:20:00+09:00",
                }
            )

            reconciled = store.apply_order_history(
                [
                    {
                        "source": "ka10075",
                        "account_no": "0000001111",
                        "order_no": "0340819",
                        "original_order_no": "0339360",
                        "code": "120240",
                        "action": "SELL",
                        "order_status": "확인",
                        "order_qty": 5,
                        "remaining_qty": 0,
                        "filled_qty_total": 5,
                        "order_date": "2026-09-10",
                    }
                ]
            )[0]
            row = store.list_recent(1)[0]

        self.assertTrue(reconciled["reconciliation_ignored"])
        self.assertEqual(row["status"], "SUBMITTED")
        self.assertTrue(row["fill_pending"])

    def test_execution_service_cancels_only_live_working_orders_with_order_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "008060",
                    "qty": 5,
                    "remaining_qty": 5,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "100001",
                }
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "004150",
                    "qty": 2,
                    "remaining_qty": 2,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "",
                }
            )
            order_store.add(
                {
                    "action": "BUY",
                    "code": "010770",
                    "qty": 1,
                    "remaining_qty": 1,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "paper",
                    "order_no": "PAPER-1",
                }
            )
            broker = _CancelBroker()
            service = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.cancel_working_live_orders(reason="operator_cancel")
            rows = order_store.list_recent(10)

        self.assertEqual(len(broker.calls), 1)
        self.assertEqual(broker.calls[0]["side"], "BUY")
        self.assertEqual(broker.calls[0]["order_no"], "100001")
        self.assertEqual(actions[0]["action"], "CANCEL_SUBMITTED")
        self.assertEqual(actions[1]["action"], "CANCEL_SKIPPED")
        self.assertEqual(rows[0]["cancel_requested"], True)
        self.assertNotIn("cancel_requested", rows[1])
        self.assertNotIn("cancel_requested", rows[2])

    def test_execution_service_cancel_uses_external_gateway_order_cancel_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "008060",
                    "qty": 5,
                    "remaining_qty": 5,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "100001",
                }
            )
            transport = _GatewayTransport(
                [
                    {
                        "ok": True,
                        "session_id": "gateway-session-1",
                        "connected": True,
                        "backend": "external_gateway",
                    },
                    {
                        "ok": True,
                        "accepted": True,
                        "submitted": True,
                        "status": "ACCEPTED",
                        "request_id": "cancel-request-1",
                        "broker_response": {"ret_code": 0, "request_name": "cancel_buy-008060"},
                    },
                ]
            )
            broker = BrokerClient(
                mode="real",
                client=KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport),
                account_context_provider=lambda **_: {
                    "account_no": "0000009999",
                    "live_ready": True,
                    "reason": "",
                },
            )
            service = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.cancel_working_live_orders(reason="operator_cancel")
            rows = order_store.list_recent(10)

        self.assertEqual([request["action"] for request in transport.requests], ["status", "order_cancel"])
        self.assertEqual(transport.requests[1]["side"], "cancel_buy")
        self.assertEqual(transport.requests[1]["order_no"], "100001")
        self.assertEqual(transport.requests[1]["gateway_session_id"], "gateway-session-1")
        self.assertTrue(transport.requests[1]["confirm_live"])
        self.assertTrue(transport.requests[1]["idempotency_key"])
        self.assertEqual(actions[0]["action"], "CANCEL_SUBMITTED")
        self.assertEqual(rows[0]["cancel_requested"], True)

    def test_execution_service_surfaces_terminal_cancel_replay_without_marking_cancel_requested(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "008060",
                    "qty": 5,
                    "remaining_qty": 5,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "100001",
                }
            )
            broker = _TerminalReplayCancelBroker()
            service = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.cancel_working_live_orders(reason="operator_cancel")
            rows = order_store.list_recent(10)

        self.assertEqual(len(broker.calls), 1)
        self.assertEqual(actions[0]["action"], "CANCEL_TERMINAL")
        self.assertEqual(actions[0]["status"], "FILLED")
        self.assertEqual(actions[0]["reconciliation_source"], "chejan_events")
        self.assertTrue(actions[0]["ok"])
        self.assertNotIn("cancel_requested", rows[0])

    def test_execution_service_surfaces_terminal_cancelled_replay_without_marking_cancel_requested(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "008060",
                    "qty": 5,
                    "remaining_qty": 5,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "100001",
                }
            )
            broker = _CancelledTerminalReplayCancelBroker()
            service = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.cancel_working_live_orders(reason="operator_cancel")
            rows = order_store.list_recent(10)

        self.assertEqual(len(broker.calls), 1)
        self.assertEqual(actions[0]["action"], "CANCEL_TERMINAL")
        self.assertEqual(actions[0]["status"], "CANCELLED")
        self.assertEqual(actions[0]["reconciliation_source"], "chejan_events")
        self.assertTrue(actions[0]["ok"])
        self.assertNotIn("cancel_requested", rows[0])

    def test_web_shell_cancel_requires_confirmation_and_records_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "008060",
                    "qty": 3,
                    "remaining_qty": 3,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "100001",
                }
            )
            service = object.__new__(WebShellService)
            service.state_store = _MutableStateStore({"mode": "real"})
            service.order_store = order_store
            service.execution_service = _CancelExecutionService()

            with self.assertRaises(PermissionError):
                WebShellService.cancel_live_working_orders(service, confirm_live=False)

            payload = WebShellService.cancel_live_working_orders(
                service,
                confirm_live=True,
                reason="operator_cancel",
            )
            saved = service.state_store.load()

        self.assertEqual(payload["cancel_submitted_count"], 1)
        self.assertEqual(payload["actions"][0]["action"], "CANCEL_SUBMITTED")
        self.assertEqual(saved["last_cancel_workflow_actions"][0]["action"], "CANCEL_SUBMITTED")

    def test_web_shell_cancel_payload_counts_terminal_reconciliation_separately(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "008060",
                    "qty": 3,
                    "remaining_qty": 3,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "100001",
                }
            )
            service = object.__new__(WebShellService)
            service.state_store = _MutableStateStore({"mode": "real"})
            service.order_store = order_store
            service.execution_service = _CancelExecutionService()
            service.execution_service.cancel_working_live_orders = lambda **_: [
                {
                    "code": "008060",
                    "action": "CANCEL_TERMINAL",
                    "reason": "original order already filled before cancel completed",
                    "status": "FILLED",
                    "order_no": "100001",
                    "ok": True,
                }
            ]

            payload = WebShellService.cancel_live_working_orders(
                service,
                confirm_live=True,
                reason="operator_cancel",
            )

        self.assertEqual(payload["cancel_submitted_count"], 0)
        self.assertEqual(payload["cancel_rejected_count"], 0)
        self.assertEqual(payload["cancel_terminal_count"], 1)
        self.assertEqual(payload["actions"][0]["action"], "CANCEL_TERMINAL")

    def test_web_shell_cancel_payload_preserves_terminal_cancelled_reconciliation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "008060",
                    "qty": 3,
                    "remaining_qty": 3,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "100001",
                }
            )
            service = object.__new__(WebShellService)
            service.state_store = _MutableStateStore({"mode": "real"})
            service.order_store = order_store
            service.execution_service = _CancelExecutionService()
            service.execution_service.cancel_working_live_orders = lambda **_: [
                {
                    "code": "008060",
                    "action": "CANCEL_TERMINAL",
                    "reason": "original order already cancelled before cancel completed",
                    "status": "CANCELLED",
                    "reconciliation_source": "chejan_events",
                    "order_no": "100001",
                    "ok": True,
                }
            ]

            payload = WebShellService.cancel_live_working_orders(
                service,
                confirm_live=True,
                reason="operator_cancel",
            )

        self.assertEqual(payload["cancel_submitted_count"], 0)
        self.assertEqual(payload["cancel_rejected_count"], 0)
        self.assertEqual(payload["cancel_terminal_count"], 1)
        self.assertEqual(payload["actions"][0]["action"], "CANCEL_TERMINAL")
        self.assertEqual(payload["actions"][0]["status"], "CANCELLED")
        self.assertEqual(payload["actions"][0]["reconciliation_source"], "chejan_events")


if __name__ == "__main__":
    unittest.main()
