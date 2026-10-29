import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from domains.analysis_gateway.view_models_domain import AutoTradeCandidateView
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import OrderResult
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService

KST = timezone(timedelta(hours=9))


class _ReconcilingBroker:
    def __init__(self) -> None:
        self.mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_buy(self, *, code: str, qty: int, price: float, **kwargs) -> OrderResult:
        return OrderResult(
            ok=False,
            order_id="buy-request-1",
            fill_price=0.0,
            filled_qty=0,
            reason="broker response timed out after submit",
            status="RECONCILIATION_REQUIRED",
            submitted_price=price,
            fill_pending=True,
            metadata={"status": "RECONCILIATION_REQUIRED", "submitted": True},
        )

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=False,
            order_id="sell-request-1",
            fill_price=0.0,
            filled_qty=0,
            reason="broker response timed out after submit",
            status="RECONCILIATION_REQUIRED",
            submitted_price=price,
            fill_pending=True,
            metadata={"status": "RECONCILIATION_REQUIRED", "submitted": True},
        )


class _RejectedBuyBroker:
    def __init__(self) -> None:
        self.mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_buy(self, *, code: str, qty: int, price: float, **kwargs) -> OrderResult:
        return OrderResult(
            ok=False,
            order_id="reject-buy-1",
            fill_price=0.0,
            filled_qty=0,
            reason="simulated broker rejection",
            status="REJECTED",
            submitted_price=price,
            fill_pending=False,
        )


def _service(root: Path) -> ExecutionService:
    return ExecutionService(
        position_service=PositionService(PositionStore(root / "positions.json")),
        risk_service=RiskService(),
        broker_client=_ReconcilingBroker(),
        order_store=OrderStore(root / "orders.json"),
        state_store=AutoTradeStateStore(root / "autotrade_state.json"),
    )


def _candidate() -> AutoTradeCandidateView:
    return AutoTradeCandidateView(
        code="005930",
        name="Samsung Electronics",
        group_key="semiconductor",
        signal_state="BULLISH_CANDIDATE",
        pattern_name="UP_CHANNEL",
        total_score=72.0,
        rs_score=70.0,
        quality_score=70.0,
        lead_lag_score=70.0,
        chart_type_score=70.0,
        trend_structure_score=70.0,
        trade_setup="pullback",
        execution_status="wait",
        entry_min=70000.0,
        entry_max=72000.0,
        stop_loss=68000.0,
        target_1=75000.0,
        target_2=79000.0,
        risk_reward_1=1.8,
        risk_reward_2=2.6,
        warning_text="",
        suggested_position_pct=25.0,  # Preserve the original post-multiplier notional.
        atr=1000.0,
        gap20=1.0,
        vol_ratio=1.0,
    )


class GatewayExecutionReconciliationTests(unittest.TestCase):
    def test_buy_timeout_after_submit_is_recorded_as_pending_exposure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = _service(Path(temp_dir))
            service.start("real")

            result = service.evaluate_and_buy(
                candidate=_candidate(),
                available_cash=5_000_000.0,
                account_equity=5_000_000.0,
                current_price=71000.0,
                current_group_count=0,
                snapshot_age_minutes=10.0,
                actionable_candidates_count=5,
                top_candidate_score=72.0,
                now=datetime(2026, 5, 18, 10, 0, tzinfo=KST),
            )

            orders = service.order_store.list_recent(10)
            self.assertFalse(result["ok"])
            self.assertTrue(result["fill_pending"])
            self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
            self.assertEqual(len(orders), 1)
            self.assertEqual(orders[0]["action"], "BUY")
            self.assertTrue(orders[0]["fill_pending"])
            self.assertEqual(orders[0]["status"], "RECONCILIATION_REQUIRED")
            self.assertIsNone(service.position_service.get_position("005930"))

    def test_existing_position_blocks_overlapping_buy_signal_before_broker_submit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            service = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                broker_client=_RejectedBuyBroker(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")
            service.position_service.upsert_buy(
                code="005930",
                name="Samsung Electronics",
                group_key="semiconductor",
                qty=2,
                price=71000.0,
                stop_loss=69000.0,
                target_1=75000.0,
                target_2=79000.0,
            )

            result = service.evaluate_and_buy(
                candidate=_candidate(),
                available_cash=5_000_000.0,
                account_equity=5_000_000.0,
                current_price=71000.0,
                current_group_count=0,
                snapshot_age_minutes=10.0,
                actionable_candidates_count=5,
                top_candidate_score=72.0,
                now=datetime(2026, 5, 18, 10, 0, tzinfo=KST),
            )

            orders = service.order_store.list_recent(10)
            self.assertFalse(result["ok"])
            self.assertEqual(result["reason"], "Position already exists for this symbol.")
            self.assertEqual(orders, [])

    def test_buy_rejection_is_recorded_without_opening_position(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            service = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                broker_client=_RejectedBuyBroker(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            result = service.evaluate_and_buy(
                candidate=_candidate(),
                available_cash=5_000_000.0,
                account_equity=5_000_000.0,
                current_price=71000.0,
                current_group_count=0,
                snapshot_age_minutes=10.0,
                actionable_candidates_count=5,
                top_candidate_score=72.0,
                now=datetime(2026, 5, 18, 10, 0, tzinfo=KST),
            )

            orders = service.order_store.list_recent(10)
            self.assertFalse(result["ok"])
            self.assertFalse(result.get("fill_pending", False))
            self.assertEqual(result["status"], "REJECTED")
            self.assertEqual(len(orders), 1)
            self.assertEqual(orders[0]["action"], "BUY")
            self.assertEqual(orders[0]["status"], "REJECTED")
            self.assertFalse(orders[0]["fill_pending"])
            self.assertIsNone(service.position_service.get_position("005930"))

    def test_sell_timeout_after_submit_keeps_position_and_records_pending_exposure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = _service(Path(temp_dir))
            service.start("real")
            service.position_service.upsert_buy(
                code="005930",
                name="Samsung Electronics",
                group_key="semiconductor",
                qty=2,
                price=71000.0,
                stop_loss=69000.0,
                target_1=75000.0,
                target_2=79000.0,
            )

            actions = service.monitor_and_sell(
                current_price_by_code={"005930": 68000.0},
                now=datetime(2026, 5, 18, 10, 30, tzinfo=KST),
            )

            orders = service.order_store.list_recent(10)
            self.assertEqual(len(actions), 1)
            self.assertFalse(actions[0]["ok"])
            self.assertTrue(actions[0]["fill_pending"])
            self.assertEqual(actions[0]["status"], "RECONCILIATION_REQUIRED")
            self.assertEqual(len(orders), 1)
            self.assertEqual(orders[0]["action"], "SELL")
            self.assertTrue(orders[0]["fill_pending"])
            self.assertEqual(orders[0]["status"], "RECONCILIATION_REQUIRED")
            self.assertIsNotNone(service.position_service.get_position("005930"))


if __name__ == "__main__":
    unittest.main()
