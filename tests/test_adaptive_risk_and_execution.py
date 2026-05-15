import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.analysis_gateway.view_models_domain import AutoTradeCandidateView
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_logic_domain import build_order_plan
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService


class AdaptiveRiskAndExecutionTests(unittest.TestCase):
    def test_market_regime_turns_good_when_candidates_are_strong(self) -> None:
        service = RiskService()

        regime = service.assess_market_regime(
            actionable_candidates_count=7,
            top_candidate_score=69.5,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
        )

        self.assertEqual(regime.name, "good")
        self.assertGreaterEqual(regime.target_investment_ratio, 0.5)
        self.assertGreaterEqual(regime.max_new_buys_per_cycle, 2)

    def test_market_regime_turns_risk_off_after_stop_loss_streak(self) -> None:
        service = RiskService()

        regime = service.assess_market_regime(
            actionable_candidates_count=8,
            top_candidate_score=70.0,
            consecutive_stop_losses=2,
            daily_realized_pnl=-10_000.0,
        )

        self.assertEqual(regime.name, "risk_off")
        self.assertFalse(regime.allow_new_buys)
        self.assertEqual(regime.max_new_buys_per_cycle, 0)

    def test_order_plan_uses_target_investment_floor_for_small_account(self) -> None:
        plan = build_order_plan(
            available_cash=1_996_431.0,
            account_equity=2_061_226.0,
            suggested_position_pct=12.0,
            current_price=61_200.0,
            stop_loss=59_306.4,
            atr_pct=3.09,
            risk_reward_1=1.5,
            same_group_penalty=False,
            max_account_risk_pct=0.004,
            cash_reserve_pct=0.05,
            min_stop_width_pct=0.8,
            strategy_multiplier=0.6,
            volume_heat_penalty=1.0,
            drawdown_penalty=1.0,
            position_pct_multiplier=0.95,
            allocation_cap=0.10,
            current_investment_ratio=0.0,
            target_investment_ratio=0.60,
            target_position_count=6,
            current_open_positions=0,
        )

        self.assertEqual(plan["qty"], 3)
        self.assertGreater(plan["target_floor_budget"], 0.0)
        self.assertGreater(plan["allocation_budget"], 180_000.0)
        self.assertEqual(plan["capped_by"], "cash")

    def test_evaluate_and_buy_blocks_new_entry_after_daily_trade_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            state_store = AutoTradeStateStore(root / "autotrade_state.json")
            risk_service = RiskService()

            for index in range(15):
                order_store.add(
                    {
                        "action": "BUY" if index % 2 == 0 else "SELL",
                        "code": f"{100000 + index}",
                        "qty": 1,
                        "price": 5_000.0,
                        "status": "FILLED",
                        "broker_mode": "paper",
                        "realized_pnl": 0.0,
                    }
                )

            execution = ExecutionService(
                position_service=position_service,
                risk_service=risk_service,
                order_store=order_store,
                state_store=state_store,
            )
            execution.start("paper")

            candidate = AutoTradeCandidateView(
                code="108320",
                name="LX세미콘",
                group_key="semiconductor",
                signal_state="BULLISH_CANDIDATE",
                pattern_name="UP_CHANNEL",
                total_score=69.5,
                rs_score=68.0,
                quality_score=67.0,
                trade_setup="pullback",
                execution_status="now",
                entry_min=60_500.0,
                entry_max=61_500.0,
                stop_loss=58_800.0,
                target_1=65_550.0,
                target_2=68_000.0,
                risk_reward_1=1.5,
                warning_text="",
                suggested_position_pct=12.0,
                atr=2.0,
                vol_ratio=1.0,
            )

            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=2_000_000.0,
                account_equity=2_000_000.0,
                current_price=61_000.0,
                current_group_count=0,
                actionable_candidates_count=7,
                top_candidate_score=69.5,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "Daily total trade limit has been reached.")


if __name__ == "__main__":
    unittest.main()
