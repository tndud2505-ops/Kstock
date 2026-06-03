import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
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

_KST = timezone(timedelta(hours=9))


class AdaptiveRiskAndExecutionTests(unittest.TestCase):
    def test_market_regime_turns_good_when_candidates_are_strong(self) -> None:
        service = RiskService()

        regime = service.assess_market_regime(
            actionable_candidates_count=5,
            top_candidate_score=67.5,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
        )

        self.assertEqual(regime.name, "good")
        self.assertGreaterEqual(regime.target_investment_ratio, 0.75)
        self.assertGreaterEqual(regime.target_position_count, 9)
        self.assertGreaterEqual(regime.max_new_buys_per_cycle, 4)

    def test_defensive_regime_keeps_single_intraday_buy_slot(self) -> None:
        service = RiskService()

        regime = service.assess_market_regime(
            actionable_candidates_count=1,
            top_candidate_score=57.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
        )

        self.assertEqual(regime.name, "defensive")
        self.assertLessEqual(regime.target_investment_ratio, 0.2)
        self.assertLessEqual(regime.target_position_count, 3)
        self.assertEqual(regime.max_new_buys_per_cycle, 1)

    def test_neutral_regime_stays_more_conservative_than_good(self) -> None:
        service = RiskService()

        good = service.assess_market_regime(
            actionable_candidates_count=6,
            top_candidate_score=69.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
        )
        neutral = service.assess_market_regime(
            actionable_candidates_count=3,
            top_candidate_score=64.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
        )

        self.assertEqual(neutral.name, "neutral")
        self.assertLess(neutral.target_investment_ratio, good.target_investment_ratio)
        self.assertLess(neutral.target_position_count, good.target_position_count)
        self.assertLess(neutral.max_new_buys_per_cycle, good.max_new_buys_per_cycle)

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

    def test_duplicate_legacy_stop_loss_sync_counts_as_one_streak_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            today = datetime.now(_KST).date().isoformat()
            order_store.add(
                {
                    "action": "SELL",
                    "code": "010770",
                    "qty": 14,
                    "price": 4350.0,
                    "reason": "target_1",
                    "status": "FILLED",
                    "broker_mode": "real",
                    "order_id": "WEB_SELL_010770",
                    "ts": f"{today}T10:11:43+09:00",
                }
            )
            for ts in (f"{today}T10:17:23+09:00", f"{today}T10:33:03+09:00"):
                order_store.add(
                    {
                        "action": "SELL",
                        "code": "015360",
                        "qty": 9,
                        "price": 16120.0,
                        "reason": "stop_loss",
                        "status": "FILLED",
                        "broker_mode": "real",
                        "order_id": "WEB_SELL_015360",
                        "sync_source": "legacy_mark_filled",
                        "ts": ts,
                    }
                )
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )

            count = execution._consecutive_stop_loss_count()

        self.assertEqual(count, 1)

    def test_consecutive_stop_loss_streak_ignores_previous_day_sell(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            today = datetime.now(_KST).date()
            yesterday = today - timedelta(days=1)
            order_store.add(
                {
                    "action": "SELL",
                    "code": "015360",
                    "qty": 9,
                    "price": 15990.0,
                    "reason": "stop_loss",
                    "status": "FILLED",
                    "broker_mode": "real",
                    "order_id": "WEB_SELL_015360",
                    "ts": f"{yesterday.isoformat()}T10:15:19+09:00",
                }
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "007070",
                    "qty": 27,
                    "price": 26350.0,
                    "reason": "stop_loss",
                    "status": "FILLED",
                    "broker_mode": "real",
                    "order_id": "WEB_SELL_007070",
                    "ts": f"{today.isoformat()}T13:00:24+09:00",
                }
            )
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )

            count = execution._consecutive_stop_loss_count()

        self.assertEqual(count, 1)

    def test_capital_profile_scales_limits_for_30m_seed(self) -> None:
        service = RiskService()

        profile = service.build_capital_profile(
            account_equity=30_000_000.0,
            available_cash=30_000_000.0,
            current_price=100_000.0,
        )

        self.assertEqual(profile.name, "seed_30m")
        self.assertGreaterEqual(profile.daily_loss_limit, 450_000.0)
        self.assertGreaterEqual(profile.max_group_positions, 3)
        self.assertGreaterEqual(profile.max_open_positions, 14)
        self.assertGreaterEqual(profile.max_daily_new_positions, 10)
        self.assertGreaterEqual(profile.position_pct_cap, 0.16)
        self.assertLessEqual(profile.per_trade_risk_pct, 0.005)

    def test_capital_profile_scales_limits_for_50m_seed(self) -> None:
        service = RiskService()

        profile = service.build_capital_profile(
            account_equity=50_000_000.0,
            available_cash=45_000_000.0,
            current_price=100_000.0,
        )

        self.assertEqual(profile.name, "seed_50m")
        self.assertGreaterEqual(profile.daily_loss_limit, 600_000.0)
        self.assertGreaterEqual(profile.max_group_positions, 3)
        self.assertGreaterEqual(profile.max_open_positions, 16)
        self.assertGreaterEqual(profile.max_daily_new_positions, 10)
        self.assertGreaterEqual(profile.position_pct_cap, 0.14)
        self.assertLessEqual(profile.per_trade_risk_pct, 0.0045)

    def test_small_seed_profile_relaxes_for_active_intraday_rotation(self) -> None:
        service = RiskService()

        profile = service.build_capital_profile(
            account_equity=8_800_000.0,
            available_cash=8_200_000.0,
            current_price=50_000.0,
        )

        self.assertEqual(profile.name, "small_seed_10m")
        self.assertGreaterEqual(profile.max_open_positions, 12)
        self.assertGreaterEqual(profile.max_daily_new_positions, 8)
        self.assertGreaterEqual(profile.position_pct_cap, 0.12)
        self.assertLessEqual(profile.cash_reserve_pct, 0.04)

    def test_30m_profile_does_not_risk_off_before_one_normal_stop(self) -> None:
        service = RiskService()

        preflight = service.build_buy_preflight(
            daily_realized_pnl=-150_000.0,
            current_group_count=0,
            current_open_positions=2,
            today_buy_count_total=2,
            today_trade_count_total=4,
            today_symbol_buy_count=0,
            max_buys_per_symbol_per_day=1,
            consecutive_stop_losses=0,
            actionable_candidates_count=7,
            top_candidate_score=69.5,
            current_price=100_000.0,
            available_cash=25_000_000.0,
            account_equity=30_000_000.0,
            stop_loss=96_000.0,
            target_1=108_000.0,
            risk_reward_1=2.0,
            suggested_position_pct=12.0,
            snapshot_age_minutes=15.0,
            has_position=False,
            has_pending_buy=False,
            now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
        )

        self.assertTrue(preflight["ok"], preflight["blockers"])
        self.assertEqual(preflight["capital_profile"]["name"], "seed_30m")
        self.assertNotEqual(preflight["market_regime"]["name"], "risk_off")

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

    def test_order_plan_target_floor_cannot_exceed_single_position_cap(self) -> None:
        plan = build_order_plan(
            available_cash=8_884_407.0,
            account_equity=8_884_407.0,
            suggested_position_pct=12.0,
            current_price=5_000.0,
            stop_loss=4_960.0,
            atr_pct=1.5,
            risk_reward_1=2.0,
            same_group_penalty=False,
            max_account_risk_pct=0.004,
            cash_reserve_pct=0.05,
            min_stop_width_pct=0.8,
            strategy_multiplier=1.0,
            volume_heat_penalty=1.0,
            drawdown_penalty=1.0,
            position_pct_multiplier=0.95,
            allocation_cap=0.10,
            current_investment_ratio=0.0,
            target_investment_ratio=0.60,
            target_position_count=6,
            current_open_positions=5,
        )

        spendable_cash = 8_884_407.0 * 0.95
        self.assertLessEqual(plan["allocation_budget"], spendable_cash * 0.10)
        self.assertGreater(plan["target_floor_budget"], plan["allocation_budget"])

    def test_evaluate_and_buy_blocks_new_entry_after_daily_trade_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            state_store = AutoTradeStateStore(root / "autotrade_state.json")
            risk_service = RiskService()

            for index in range(20):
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

    def test_evaluate_and_buy_blocks_new_entry_when_unrealized_drawdown_is_high(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            state_store = AutoTradeStateStore(root / "autotrade_state.json")
            risk_service = RiskService()
            position_service.upsert_buy(
                code="005930",
                name="Samsung",
                group_key="semiconductor",
                qty=100,
                price=50_000.0,
                stop_loss=48_000.0,
                target_1=55_000.0,
                target_2=58_000.0,
            )
            position_service.update_mark_price("005930", 43_000.0)
            execution = ExecutionService(
                position_service=position_service,
                risk_service=risk_service,
                order_store=order_store,
                state_store=state_store,
            )
            execution.start("paper")

            candidate = AutoTradeCandidateView(
                code="000660",
                name="SK Hynix",
                group_key="semiconductor",
                signal_state="BULLISH_CANDIDATE",
                pattern_name="UP_CHANNEL",
                total_score=70.0,
                rs_score=68.0,
                quality_score=67.0,
                trade_setup="pullback",
                execution_status="now",
                entry_min=99_000.0,
                entry_max=101_000.0,
                stop_loss=96_000.0,
                target_1=108_000.0,
                target_2=112_000.0,
                risk_reward_1=2.0,
                warning_text="",
                suggested_position_pct=10.0,
                atr=2.0,
                vol_ratio=1.0,
            )

            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=45_000_000.0,
                account_equity=50_000_000.0,
                current_price=100_000.0,
                current_group_count=1,
                actionable_candidates_count=7,
                top_candidate_score=70.0,
                snapshot_age_minutes=10.0,
                now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "Open-position drawdown is too high for new buys.")


if __name__ == "__main__":
    unittest.main()
