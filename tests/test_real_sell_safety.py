import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import BrokerClient, OrderResult
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService

_KST = timezone(timedelta(hours=9))
_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_sell_safety", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class _StateStore:
    def __init__(self, payload):
        self._payload = payload

    def load(self):
        return dict(self._payload)


class _AcceptedClient:
    def __init__(self):
        self.calls = []

    def submit_stock_order(self, **payload):
        self.calls.append(payload)
        return {
            "accepted": True,
            "ret_code": 0,
            "request_name": f"WEB_{payload['side'].upper()}_{payload['code']}",
        }


class _SubmittedSellBroker:
    mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=True,
            order_id=f"WEB_SELL_{code}",
            fill_price=0.0,
            filled_qty=0,
            reason="real_order_submitted",
            status="SUBMITTED",
            submitted_price=price,
            fill_pending=True,
        )


class _FilledSellBroker:
    mode = "paper"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=True,
            order_id=f"SELL-{code}",
            fill_price=price,
            filled_qty=qty,
            reason="paper_fill",
            status="FILLED",
            submitted_price=price,
            fill_pending=False,
        )


class _RejectedSellBroker:
    mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=False,
            order_id="reject-sell-1",
            fill_price=0.0,
            filled_qty=0,
            reason="simulated broker rejection",
            status="REJECTED",
            submitted_price=price,
            fill_pending=False,
        )


class _ActiveIntentBlockedSellBroker:
    mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=False,
            order_id="blocked-sell-1",
            fill_price=0.0,
            filled_qty=0,
            reason="active gateway order intent already exists",
            status="LIVE_SUBMIT_BLOCKED",
            submitted_price=price,
            fill_pending=False,
            metadata={
                "status": "LIVE_SUBMIT_BLOCKED",
                "blockers": ["active gateway order intent already exists"],
                "active_idempotency_key": "sell-intent-1",
                "active_status": "ACCEPTED",
                "request_id": "request-1",
            },
        )


class RealSellSafetyTests(unittest.TestCase):
    def test_stale_scan_blocks_real_buys_but_not_real_sells(self) -> None:
        old_scan = (datetime.now(_KST) - timedelta(hours=8)).isoformat(timespec="seconds")
        fresh_sync = datetime.now(_KST).isoformat(timespec="seconds")
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "mode": "real",
                "candidate_snapshot": {"scanned_at": old_scan},
                "last_live_sync_status": "OK",
                "last_live_sync_at": fresh_sync,
            }
        )
        account = {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        buy_readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            account_payload=account,
            order_side="buy",
            candidate_snapshot={"scanned_at": old_scan},
        )
        sell_readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            account_payload=account,
            order_side="sell",
        )

        self.assertFalse(buy_readiness["live_ready"])
        self.assertIn("Candidate scan is older than 180 minutes.", buy_readiness["live_blockers"])
        self.assertTrue(sell_readiness["live_ready"])
        self.assertNotIn("Candidate scan is older than 180 minutes.", sell_readiness["live_blockers"])

    def test_broker_passes_order_side_to_readiness_context(self) -> None:
        seen_sides = []

        def context_provider(*, side: str):
            seen_sides.append(side)
            return {
                "account_no": "0000009999",
                "live_ready": side == "sell",
                "reason": "Candidate scan is older than 180 minutes.",
            }

        client = _AcceptedClient()
        broker = BrokerClient(mode="real", client=client, account_context_provider=context_provider)

        buy = broker.place_buy(code="008060", qty=1, price=18_550.0)
        sell = broker.place_sell(code="008060", qty=1, price=20_500.0)

        self.assertFalse(buy.ok)
        self.assertTrue(sell.ok)
        self.assertEqual(seen_sides, ["buy", "sell"])
        self.assertEqual(client.calls[0]["side"], "sell")

    def test_live_sell_submission_records_position_cost_basis(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_SubmittedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 20_500.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(actions[0]["reason"], "target_1")
        self.assertEqual(rows[0]["action"], "SELL")
        self.assertEqual(rows[0]["position_avg_price"], 18_550.0)
        self.assertEqual(rows[0]["cost_basis_price"], 18_550.0)

    def test_missing_current_price_records_sell_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_SubmittedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={},
                price_source_by_code={},
                require_live_prices=True,
            )

        self.assertEqual(actions[0]["action"], "SELL_SKIPPED")
        self.assertEqual(actions[0]["reason"], "current_price_unavailable")

    def test_target_two_gap_exit_takes_precedence_over_target_one_partial(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_FilledSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("paper")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 21_500.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=False,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(actions[0]["action"], "SELL_ALL")
        self.assertEqual(actions[0]["reason"], "target_2")
        self.assertEqual(actions[0]["qty"], 39)
        self.assertIsNone(position_service.get_position("008060"))
        self.assertEqual(rows[0]["reason"], "target_2")

    def test_rejected_sell_is_recorded_and_position_stays_open(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_RejectedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 18_000.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)
            remaining_position = position_service.get_position("008060")

        self.assertEqual(actions[0]["action"], "SELL_REJECTED")
        self.assertEqual(actions[0]["reason"], "stop_loss")
        self.assertIsNotNone(remaining_position)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action"], "SELL")
        self.assertEqual(rows[0]["status"], "REJECTED")
        self.assertFalse(rows[0]["fill_pending"])

    def test_pending_sell_order_suppresses_duplicate_sell_signal(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "008060",
                    "qty": 39,
                    "price": 18_000.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "reason": "stop_loss",
                }
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_FilledSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 18_000.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(actions, [])
        self.assertEqual(len(rows), 1)

    def test_active_gateway_sell_intent_block_is_visible_and_suppresses_immediate_retry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_ActiveIntentBlockedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            first = service.monitor_and_sell(
                current_price_by_code={"008060": 18_000.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            second = service.monitor_and_sell(
                current_price_by_code={"008060": 17_950.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(first[0]["action"], "SELL_BLOCKED_ACTIVE_INTENT")
        self.assertEqual(first[0]["active_gateway_intent"]["active_status"], "ACCEPTED")
        self.assertEqual(second[0]["action"], "SELL_SKIPPED")
        self.assertEqual(second[0]["reason"], "active_gateway_intent_pending")
        self.assertEqual(len(rows), 1)
    def test_live_sell_fill_reconciles_realized_pnl_from_cost_basis(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "SELL",
                    "code": "020000",
                    "qty": 8,
                    "order_qty": 8,
                    "price": 26_100.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "position_avg_price": 26_900.0,
                    "cost_basis_price": 26_900.0,
                    "realized_pnl": 0.0,
                }
            )

            row = order_store.upsert_live_order(
                {
                    "source": "opt10076",
                    "code": "020000",
                    "action": "SELL",
                    "order_qty": 8,
                    "filled_qty_total": 8,
                    "remaining_qty": 0,
                    "fill_price": 26_100.0,
                    "order_status": "FILLED",
                }
            )
            realized_pnl_today = order_store.realized_pnl_today()

        self.assertEqual(row["status"], "FILLED")
        self.assertEqual(row["realized_pnl"], -6_400.0)
        self.assertEqual(realized_pnl_today, -6_400.0)


if __name__ == "__main__":
    unittest.main()
