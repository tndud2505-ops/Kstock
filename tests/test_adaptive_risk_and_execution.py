import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.analysis_gateway.view_models_domain import AutoTradeCandidateView
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import BrokerClient, OrderResult
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_logic_domain import build_order_plan
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.daily_buy_budget_policy import shared_buy_budget_limits
from domains.risk.risk_service_application import RiskService

_KST = timezone(timedelta(hours=9))


class AdaptiveRiskAndExecutionTests(unittest.TestCase):
    class _RecordingBroker:
        def __init__(self) -> None:
            self.mode = "paper"
            self.buy_calls: list[dict[str, float | int | str]] = []

        def set_mode(self, mode: str) -> None:
            self.mode = mode
            return None

        def place_buy(self, *, code: str, qty: int, price: float) -> OrderResult:
            self.buy_calls.append({"code": code, "qty": qty, "price": price})
            return OrderResult(ok=True, order_id=f"BUY-{code}", fill_price=price, filled_qty=qty)

    class _RestRecordingBroker(BrokerClient):
        def __init__(self) -> None:
            super().__init__(
                mode="real",
                client=SimpleNamespace(
                    kiwoom_rest_execution_adapter=True,
                    kiwoom_rest_pilot=False,
                ),
            )
            self.buy_calls: list[dict[str, object]] = []

        def place_buy(
            self,
            *,
            code: str,
            qty: int,
            price: float,
            idempotency_key: str | None = None,
            pilot_context: object | None = None,
        ) -> OrderResult:
            order_no = f"{len(self.buy_calls) + 1:07d}"
            self.buy_calls.append(
                {
                    "code": code,
                    "qty": qty,
                    "price": price,
                    "idempotency_key": idempotency_key,
                }
            )
            return OrderResult(
                ok=True,
                order_id=order_no,
                fill_price=price,
                filled_qty=qty,
                status="FILLED",
                metadata={
                    "account_no": "1234567890",
                    "order_qty": qty,
                    "order_no": order_no,
                },
            )

    @staticmethod
    def _fixed_capital_candidate() -> AutoTradeCandidateView:
        return AutoTradeCandidateView(
            code="003650",
            name="Michang Oil",
            group_key="energy",
            signal_state="BULLISH_CANDIDATE",
            pattern_name="UP_CHANNEL",
            total_score=69.5,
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
            suggested_position_pct=12.0,
            atr=2.0,
            vol_ratio=1.0,
        )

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

    def test_runtime_zero_buy_counts_reach_execution_and_submit_no_buy(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(
                    PositionStore(root / "positions.json")
                ),
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(
                    root / "autotrade_state.json"
                ),
                broker_client=broker,
            )
            applied = execution.apply_runtime_parameters(
                shortterm_profile={
                    "maximum_positions": 12,
                    "maximum_new_buys_per_day": 0,
                    "maximum_new_buys_per_cycle": 0,
                    "minimum_risk_reward": 1.5,
                },
                active_allocation_parameters=None,
            )
            execution.start("paper")
            candidate = AutoTradeCandidateView(
                code="005930",
                name="Samsung Electronics",
                group_key="semiconductor",
                signal_state="BULLISH_CANDIDATE",
                pattern_name="UP_CHANNEL",
                total_score=70.0,
                rs_score=70.0,
                quality_score=70.0,
                trade_setup="pullback",
                execution_status="now",
                entry_min=69_000.0,
                entry_max=71_000.0,
                stop_loss=67_000.0,
                target_1=76_000.0,
                target_2=80_000.0,
                risk_reward_1=2.0,
                warning_text="",
                suggested_position_pct=5.0,
                atr=2.0,
                vol_ratio=1.0,
            )
            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=20_000_000.0,
                account_equity=20_000_000.0,
                current_price=70_000.0,
                current_group_count=0,
                actionable_candidates_count=5,
                top_candidate_score=70.0,
                snapshot_age_minutes=1.0,
                now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
            )

        self.assertEqual(applied["risk"]["maximum_new_buys_per_day"], 0)
        self.assertEqual(applied["execution"]["maximum_new_buys_per_cycle"], 0)
        self.assertFalse(result["ok"])
        self.assertEqual(broker.buy_calls, [])

    def test_seed_15m_fast_defensive_targets_30_percent_combined_exposure(self) -> None:
        service = RiskService()

        profile = service.build_capital_profile(
            account_equity=15_000_000.0,
            available_cash=10_000_000.0,
            current_price=100_000.0,
        )
        regime = service.assess_market_regime(
            actionable_candidates_count=1,
            top_candidate_score=57.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
            daily_loss_limit=profile.daily_loss_limit,
            capital_deployment_profile="seed_15m_fast",
            capital_profile_name=profile.name,
        )

        self.assertEqual(profile.name, "seed_15m")
        self.assertEqual(regime.name, "defensive")
        self.assertEqual(regime.target_investment_ratio, 0.30)
        self.assertEqual(regime.target_position_count, 6)
        self.assertEqual(regime.max_new_buys_per_cycle, 1)

    def test_seed_15m_fast_small_seed_defensive_targets_30_percent_combined_exposure(self) -> None:
        service = RiskService()

        profile = service.build_capital_profile(
            account_equity=10_000_000.0,
            available_cash=10_000_000.0,
            current_price=100_000.0,
        )
        regime = service.assess_market_regime(
            actionable_candidates_count=1,
            top_candidate_score=57.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
            daily_loss_limit=profile.daily_loss_limit,
            capital_deployment_profile="seed_15m_fast",
            capital_profile_name=profile.name,
        )

        self.assertEqual(profile.name, "small_seed_10m")
        self.assertEqual(regime.name, "defensive")
        self.assertEqual(regime.target_investment_ratio, 0.30)
        self.assertEqual(regime.target_position_count, 6)
        self.assertEqual(regime.max_new_buys_per_cycle, 1)

    def test_seed_15m_fast_neutral_and_good_targets_match_profile(self) -> None:
        service = RiskService()
        profile = service.build_capital_profile(
            account_equity=15_000_000.0,
            available_cash=10_000_000.0,
            current_price=100_000.0,
        )

        neutral = service.assess_market_regime(
            actionable_candidates_count=3,
            top_candidate_score=64.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
            daily_loss_limit=profile.daily_loss_limit,
            capital_deployment_profile="seed_15m_fast",
            capital_profile_name=profile.name,
        )
        good = service.assess_market_regime(
            actionable_candidates_count=5,
            top_candidate_score=67.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
            daily_loss_limit=profile.daily_loss_limit,
            capital_deployment_profile="seed_15m_fast",
            capital_profile_name=profile.name,
        )

        self.assertEqual(neutral.name, "neutral")
        self.assertEqual(neutral.target_investment_ratio, 0.50)
        self.assertEqual(neutral.target_position_count, 9)
        self.assertEqual(neutral.max_new_buys_per_cycle, 2)
        self.assertEqual(good.name, "good")
        self.assertEqual(good.target_investment_ratio, 1.00)
        self.assertEqual(good.target_position_count, 12)
        self.assertEqual(good.max_new_buys_per_cycle, 3)

    def test_seed_15m_fast_remains_active_after_account_enters_30m_profile(self) -> None:
        service = RiskService()
        profile = service.build_capital_profile(
            account_equity=20_648_910.0,
            available_cash=20_000_000.0,
            current_price=100_000.0,
        )

        regime = service.assess_market_regime(
            actionable_candidates_count=1,
            top_candidate_score=57.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
            daily_loss_limit=profile.daily_loss_limit,
            capital_deployment_profile="seed_15m_fast",
            capital_profile_name=profile.name,
        )

        self.assertEqual(profile.name, "seed_30m")
        self.assertEqual(regime.name, "defensive")
        self.assertEqual(regime.target_investment_ratio, 0.30)
        self.assertEqual(regime.target_position_count, 6)

    def test_seed_15m_fast_preserves_defensive_six_position_target_at_fixed_50m(self) -> None:
        service = RiskService()
        profile = service.build_capital_profile(
            account_equity=50_000_000.0,
            available_cash=20_000_000.0,
            current_price=100_000.0,
        )

        regime = service.assess_market_regime(
            actionable_candidates_count=1,
            top_candidate_score=57.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
            daily_loss_limit=profile.daily_loss_limit,
            capital_deployment_profile="seed_15m_fast",
            capital_profile_name=profile.name,
        )

        self.assertEqual(profile.name, "seed_50m")
        self.assertEqual(regime.name, "defensive")
        self.assertEqual(regime.target_investment_ratio, 0.30)
        self.assertEqual(regime.target_position_count, 6)
        self.assertEqual(regime.max_new_buys_per_cycle, 1)

    def test_seed_15m_fast_does_not_bypass_non_seed_profile_limits(self) -> None:
        service = RiskService()
        profile = service.build_capital_profile(
            account_equity=80_000_000.0,
            available_cash=20_000_000.0,
            current_price=100_000.0,
        )

        regime = service.assess_market_regime(
            actionable_candidates_count=1,
            top_candidate_score=57.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
            daily_loss_limit=profile.daily_loss_limit,
            capital_deployment_profile="seed_15m_fast",
            capital_profile_name=profile.name,
        )

        self.assertEqual(profile.name, "default")
        self.assertEqual(regime.name, "defensive")
        self.assertEqual(regime.target_investment_ratio, 0.18)
        self.assertEqual(regime.target_position_count, 3)
        self.assertEqual(regime.max_new_buys_per_cycle, 1)

    def test_fast_seed_uses_hard_position_capacity_after_runtime_profile_sets_four(self) -> None:
        service = RiskService()
        service.apply_runtime_parameters(
            shortterm_profile={
                "maximum_positions": 4,
                "maximum_new_buys_per_day": 2,
                "maximum_new_buys_per_cycle": 1,
                "minimum_risk_reward": 1.5,
            },
            active_allocation_parameters=None,
        )

        fast = service.build_buy_preflight(
            daily_realized_pnl=0.0,
            current_group_count=0,
            current_open_positions=4,
            today_buy_count_total=0,
            today_symbol_buy_count=0,
            current_price=13_330.0,
            available_cash=20_000_000.0,
            account_equity=20_648_910.0,
            stop_loss=12_800.0,
            target_1=14_500.0,
            risk_reward_1=2.0,
            suggested_position_pct=5.0,
            snapshot_age_minutes=1.0,
            has_position=False,
            has_pending_buy=False,
            trade_setup="rebound",
            now=datetime(2026, 8, 24, 14, 0, tzinfo=_KST),
            capital_deployment_profile="seed_15m_fast",
        )
        safe = service.build_buy_preflight(
            daily_realized_pnl=0.0,
            current_group_count=0,
            current_open_positions=4,
            today_buy_count_total=0,
            today_symbol_buy_count=0,
            current_price=13_330.0,
            available_cash=20_000_000.0,
            account_equity=20_648_910.0,
            stop_loss=12_800.0,
            target_1=14_500.0,
            risk_reward_1=2.0,
            suggested_position_pct=5.0,
            snapshot_age_minutes=1.0,
            has_position=False,
            has_pending_buy=False,
            trade_setup="rebound",
            now=datetime(2026, 8, 24, 14, 0, tzinfo=_KST),
            capital_deployment_profile="current_safe",
        )

        self.assertEqual(fast["capital_profile"]["max_open_positions"], 12)
        self.assertNotIn("Maximum concurrent positions reached.", fast["blockers"])
        self.assertEqual(fast["market_regime"]["max_new_buys_per_cycle"], 1)
        self.assertEqual(safe["capital_profile"]["max_open_positions"], 4)
        self.assertIn("Maximum concurrent positions reached.", safe["blockers"])

    def test_fast_seed_neutral_restores_two_buy_cycle_but_keeps_daily_cap(self) -> None:
        service = RiskService()
        service.apply_runtime_parameters(
            shortterm_profile={
                "maximum_positions": 4,
                "maximum_new_buys_per_day": 2,
                "maximum_new_buys_per_cycle": 1,
            },
            active_allocation_parameters=None,
        )

        regime = service.assess_market_regime(
            actionable_candidates_count=3,
            top_candidate_score=65.0,
            capital_deployment_profile="seed_15m_fast",
            capital_profile_name="seed_30m",
        )

        self.assertEqual(regime.name, "neutral")
        self.assertEqual(regime.target_position_count, 9)
        self.assertEqual(regime.max_new_buys_per_cycle, 2)
        self.assertEqual(service.config.max_daily_new_positions, 2)

    def test_pending_new_buy_reserves_one_hard_position_slot(self) -> None:
        execution = object.__new__(ExecutionService)
        execution.order_store = SimpleNamespace(
            list_pending=lambda _limit: [
                {"code": "A900001", "action": "BUY"},
                {"code": "900001", "action": "BUY"},
                {"code": "000001", "action": "BUY"},
                {"code": "900002", "action": "SELL"},
            ]
        )
        positions = [{"code": f"{index:06d}"} for index in range(1, 12)]

        reserved = execution._reserved_new_position_buy_slots(
            positions=positions
        )

        self.assertEqual(reserved, 1)
        service = RiskService()
        preflight = service.build_buy_preflight(
            daily_realized_pnl=0.0,
            current_group_count=0,
            current_open_positions=len(positions) + reserved,
            today_buy_count_total=0,
            today_symbol_buy_count=0,
            current_price=13_330.0,
            available_cash=20_000_000.0,
            account_equity=20_648_910.0,
            stop_loss=12_800.0,
            target_1=14_500.0,
            risk_reward_1=2.0,
            suggested_position_pct=5.0,
            snapshot_age_minutes=1.0,
            has_position=False,
            has_pending_buy=False,
            trade_setup="pullback",
            now=datetime(2026, 8, 24, 14, 0, tzinfo=_KST),
            capital_deployment_profile="seed_15m_fast",
        )

        self.assertIn("Maximum concurrent positions reached.", preflight["blockers"])

    def test_current_safe_profile_preserves_existing_defensive_18_percent(self) -> None:
        service = RiskService()

        regime = service.assess_market_regime(
            actionable_candidates_count=1,
            top_candidate_score=57.0,
            consecutive_stop_losses=0,
            daily_realized_pnl=0.0,
            capital_deployment_profile="current_safe",
            capital_profile_name="seed_15m",
        )

        self.assertEqual(regime.name, "defensive")
        self.assertEqual(regime.target_investment_ratio, 0.18)
        self.assertEqual(regime.target_position_count, 3)
        self.assertEqual(regime.max_new_buys_per_cycle, 1)

    def test_duplicate_legacy_stop_loss_sync_counts_as_one_streak_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            now = datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0)
            today = now.date().isoformat()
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

    def test_capital_profile_scales_risk_but_keeps_30m_hard_count_limits(self) -> None:
        service = RiskService()

        profile = service.build_capital_profile(
            account_equity=30_000_000.0,
            available_cash=30_000_000.0,
            current_price=100_000.0,
        )

        self.assertEqual(profile.name, "seed_30m")
        self.assertGreaterEqual(profile.daily_loss_limit, 450_000.0)
        self.assertGreaterEqual(profile.max_group_positions, 3)
        self.assertEqual(profile.max_open_positions, 12)
        self.assertEqual(profile.max_daily_new_positions, 8)
        self.assertGreaterEqual(profile.position_pct_cap, 0.16)
        self.assertLessEqual(profile.per_trade_risk_pct, 0.005)

    def test_capital_profile_scales_risk_but_keeps_50m_hard_count_limits(self) -> None:
        service = RiskService()

        profile = service.build_capital_profile(
            account_equity=50_000_000.0,
            available_cash=45_000_000.0,
            current_price=100_000.0,
        )

        self.assertEqual(profile.name, "seed_50m")
        self.assertGreaterEqual(profile.daily_loss_limit, 600_000.0)
        self.assertGreaterEqual(profile.max_group_positions, 3)
        self.assertEqual(profile.max_open_positions, 12)
        self.assertEqual(profile.max_daily_new_positions, 8)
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

    def test_order_plan_blocks_new_buy_when_combined_exposure_target_is_filled(self) -> None:
        plan = build_order_plan(
            available_cash=5_000_000.0,
            account_equity=10_000_000.0,
            suggested_position_pct=12.0,
            current_price=70_000.0,
            stop_loss=68_000.0,
            atr_pct=2.0,
            risk_reward_1=2.0,
            same_group_penalty=False,
            max_account_risk_pct=0.004,
            cash_reserve_pct=0.04,
            position_pct_multiplier=1.0,
            allocation_cap=0.14,
            current_investment_ratio=0.50,
            target_investment_ratio=0.50,
            target_position_count=6,
            current_open_positions=2,
            minimum_order_notional=300_000.0,
        )

        self.assertEqual(plan["qty"], 0)
        self.assertEqual(plan["capped_by"], "target_investment_ratio")
        self.assertEqual(plan["target_remaining_value"], 0.0)

    def test_order_plan_blocks_minimum_notional_when_target_remaining_is_too_small(self) -> None:
        plan = build_order_plan(
            available_cash=7_600_000.0,
            account_equity=15_000_000.0,
            suggested_position_pct=2.0,
            current_price=3_440.0,
            stop_loss=3_300.0,
            atr_pct=2.0,
            risk_reward_1=2.0,
            same_group_penalty=False,
            max_account_risk_pct=0.0045,
            cash_reserve_pct=0.04,
            position_pct_multiplier=0.5,
            allocation_cap=0.14,
            current_investment_ratio=0.4933333333,
            target_investment_ratio=0.50,
            target_position_count=9,
            current_open_positions=0,
            minimum_order_notional=300_000.0,
        )

        self.assertEqual(plan["qty"], 0)
        self.assertEqual(plan["capped_by"], "target_investment_ratio_below_minimum_notional")
        self.assertLess(plan["target_remaining_value"], 300_000.0)

    def test_order_plan_uplifts_below_300k_notional_when_risk_allows(self) -> None:
        plan = build_order_plan(
            available_cash=2_000_000.0,
            account_equity=15_000_000.0,
            suggested_position_pct=12.0,
            current_price=61_000.0,
            stop_loss=59_000.0,
            atr_pct=2.0,
            risk_reward_1=2.0,
            same_group_penalty=False,
            max_account_risk_pct=0.004,
            cash_reserve_pct=0.04,
            position_pct_multiplier=1.0,
            allocation_cap=0.14,
            current_investment_ratio=0.0,
            target_investment_ratio=0.28,
            target_position_count=4,
            current_open_positions=0,
            minimum_order_notional=300_000.0,
        )

        self.assertEqual(plan["qty"], 5)
        self.assertEqual(plan["capped_by"], "minimum_notional_uplift")
        self.assertEqual(plan["minimum_order_notional"], 300_000.0)
        self.assertLess(plan["computed_notional_before_minimum"], 300_000.0)
        self.assertGreaterEqual(plan["notional"], 300_000.0)
        self.assertEqual(plan["minimum_notional_uplift_qty"], 5)

    def test_order_plan_caps_qty_by_gateway_max_order_value(self) -> None:
        plan = build_order_plan(
            available_cash=15_000_000.0,
            account_equity=15_000_000.0,
            suggested_position_pct=12.0,
            current_price=128_800.0,
            stop_loss=125_714.61,
            atr_pct=2.0,
            risk_reward_1=2.0,
            same_group_penalty=False,
            max_account_risk_pct=0.0045,
            cash_reserve_pct=0.04,
            position_pct_multiplier=1.0,
            allocation_cap=0.14,
            current_investment_ratio=0.0,
            target_investment_ratio=0.50,
            target_position_count=9,
            current_open_positions=0,
            minimum_order_notional=300_000.0,
            max_order_value=1_500_000.0,
        )

        self.assertEqual(plan["qty"], 11)
        self.assertEqual(plan["capped_by"], "gateway_max_value")
        self.assertLessEqual(plan["notional"], 1_500_000.0)
        self.assertEqual(plan["gateway_max_value_qty"], 11)
        self.assertGreater(plan["computed_notional_before_gateway_cap"], 1_500_000.0)

    def test_order_plan_blocks_minimum_notional_uplift_when_risk_is_too_high(self) -> None:
        plan = build_order_plan(
            available_cash=2_000_000.0,
            account_equity=15_000_000.0,
            suggested_position_pct=12.0,
            current_price=61_000.0,
            stop_loss=56_000.0,
            atr_pct=2.0,
            risk_reward_1=2.0,
            same_group_penalty=False,
            max_account_risk_pct=0.0004,
            cash_reserve_pct=0.04,
            position_pct_multiplier=1.0,
            allocation_cap=0.14,
            current_investment_ratio=0.0,
            target_investment_ratio=0.28,
            target_position_count=4,
            current_open_positions=0,
            minimum_order_notional=300_000.0,
        )

        self.assertEqual(plan["qty"], 0)
        self.assertEqual(plan["capped_by"], "minimum_notional_risk")
        self.assertLess(plan["risk_qty"], plan["minimum_notional_qty"])
        self.assertLess(plan["computed_notional_before_minimum"], 300_000.0)

    def test_order_plan_allows_one_high_price_share_above_minimum_notional(self) -> None:
        plan = build_order_plan(
            available_cash=3_000_000.0,
            account_equity=15_000_000.0,
            suggested_position_pct=12.0,
            current_price=350_000.0,
            stop_loss=330_000.0,
            atr_pct=2.0,
            risk_reward_1=2.0,
            same_group_penalty=False,
            max_account_risk_pct=0.0045,
            cash_reserve_pct=0.04,
            position_pct_multiplier=1.0,
            allocation_cap=0.14,
            current_investment_ratio=0.0,
            target_investment_ratio=0.28,
            target_position_count=4,
            current_open_positions=0,
            minimum_order_notional=300_000.0,
        )

        self.assertEqual(plan["qty"], 1)
        self.assertEqual(plan["notional"], 350_000.0)
        self.assertNotEqual(plan["capped_by"], "minimum_notional")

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

    def test_defensive_live_buy_does_not_weaken_explicit_300k_minimum(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            state_store = AutoTradeStateStore(root / "autotrade_state.json")
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=order_store,
                state_store=state_store,
                broker_client=broker,
            )
            execution.start("real")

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
                stop_loss=59_500.0,
                target_1=67_000.0,
                target_2=70_000.0,
                risk_reward_1=2.0,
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
                actionable_candidates_count=1,
                top_candidate_score=57.0,
                snapshot_age_minutes=10.0,
                now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=300_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(
            result["reason"],
            "Gateway max order value is below the minimum order notional.",
        )
        self.assertEqual(
            result["order_plan"]["effective_minimum_order_notional"],
            300_000.0,
        )
        self.assertEqual(broker.buy_calls, [])

    def test_live_buy_caps_order_value_before_gateway_submit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            state_store = AutoTradeStateStore(root / "autotrade_state.json")
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=order_store,
                state_store=state_store,
                broker_client=broker,
            )
            execution.start("real")

            candidate = AutoTradeCandidateView(
                code="003650",
                name="Michang Oil",
                group_key="energy",
                signal_state="BULLISH_CANDIDATE",
                pattern_name="UP_CHANNEL",
                total_score=69.5,
                rs_score=68.0,
                quality_score=67.0,
                trade_setup="pullback",
                execution_status="now",
                entry_min=128_000.0,
                entry_max=129_000.0,
                stop_loss=125_714.61,
                target_1=140_000.0,
                target_2=145_000.0,
                risk_reward_1=2.0,
                warning_text="",
                suggested_position_pct=12.0,
                atr=2.0,
                vol_ratio=1.0,
            )

            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=128_800.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=64.0,
                snapshot_age_minutes=10.0,
                now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=300_000.0,
                max_order_value=1_500_000.0,
            )

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["qty"], 3)
        self.assertEqual(result["order_plan"]["capped_by"], "gateway_max_value")
        self.assertLessEqual(result["order_plan"]["notional"], 500_000.0)
        self.assertEqual(result["order_plan"]["daily_buy_budget"]["cap_krw"], 500_000.0)
        self.assertEqual(broker.buy_calls[0]["qty"], 3)

    def test_live_buy_blocks_minimum_notional_uplift_when_stop_risk_is_too_wide(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("real")

            candidate = AutoTradeCandidateView(
                code="108320",
                name="LX International",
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
                stop_loss=48_000.0,
                target_1=67_000.0,
                target_2=70_000.0,
                risk_reward_1=2.0,
                warning_text="",
                suggested_position_pct=12.0,
                atr=2.0,
                vol_ratio=1.0,
            )

            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=2_000_000.0,
                account_equity=15_000_000.0,
                current_price=61_000.0,
                current_group_count=0,
                actionable_candidates_count=1,
                top_candidate_score=57.0,
                snapshot_age_minutes=10.0,
                now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=300_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "Stop width is too wide.")
        self.assertIn("Stop width is too wide.", result["blockers"])
        self.assertEqual(broker.buy_calls, [])

    def test_existing_under_minimum_position_can_top_up_to_300k_total_notional(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            broker = self._RecordingBroker()
            position_service.upsert_buy(
                code="108320",
                name="LX International",
                group_key="semiconductor",
                qty=3,
                price=61_000.0,
                stop_loss=59_000.0,
                target_1=67_000.0,
                target_2=70_000.0,
            )
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("real")

            candidate = AutoTradeCandidateView(
                code="108320",
                name="LX International",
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
                stop_loss=59_500.0,
                target_1=67_000.0,
                target_2=70_000.0,
                risk_reward_1=2.0,
                warning_text="",
                suggested_position_pct=12.0,
                atr=2.0,
                vol_ratio=1.0,
            )

            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=61_000.0,
                current_group_count=1,
                actionable_candidates_count=1,
                top_candidate_score=57.0,
                snapshot_age_minutes=10.0,
                now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=300_000.0,
            )
            position = position_service.get_position("108320")

        self.assertTrue(result["ok"])
        self.assertEqual(result["qty"], 2)
        self.assertEqual(result["order_plan"]["capped_by"], "minimum_position_notional_top_up")
        self.assertGreaterEqual(result["order_plan"]["target_position_notional_after_buy"], 300_000.0)
        self.assertEqual(broker.buy_calls[0]["qty"], 2)
        self.assertEqual(position["qty"], 5)

    def test_existing_under_minimum_partial_fill_cleanup_does_not_top_up(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            position_service = PositionService(PositionStore(root / "positions.json"))
            broker = self._RecordingBroker()
            position_service.replace_positions_from_account(
                [
                    {
                        "code": "108320",
                        "name": "LX International",
                        "group_key": "semiconductor",
                        "qty": 3,
                        "sellable_qty": 3,
                        "avg_price": 61_000.0,
                        "current_price": 61_000.0,
                        "partial_fill_below_minimum_notional": True,
                        "partial_fill_cleanup_required": True,
                        "partial_fill_guard_reason": "under_minimum_partial_fill",
                    }
                ]
            )
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("real")

            candidate = AutoTradeCandidateView(
                code="108320",
                name="LX International",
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
                stop_loss=59_000.0,
                target_1=67_000.0,
                target_2=70_000.0,
                risk_reward_1=2.0,
                warning_text="",
                suggested_position_pct=12.0,
                atr=2.0,
                vol_ratio=1.0,
            )

            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=2_000_000.0,
                account_equity=15_000_000.0,
                current_price=61_000.0,
                current_group_count=1,
                actionable_candidates_count=1,
                top_candidate_score=57.0,
                snapshot_age_minutes=10.0,
                now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=300_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "Under-minimum partial fill cleanup is required before adding.")
        self.assertEqual(broker.buy_calls, [])

    def test_loss_reassessment_keeps_rebound_watch_only_after_loss_pressure(self) -> None:
        service = RiskService()

        preflight = service.build_buy_preflight(
            daily_realized_pnl=-20_000.0,
            current_group_count=0,
            current_open_positions=2,
            today_buy_count_total=1,
            today_trade_count_total=3,
            today_symbol_buy_count=0,
            consecutive_stop_losses=0,
            daily_stop_loss_count=2,
            recent_stop_loss_count=2,
            stop_loss_symbol_count=2,
            stop_loss_group_count=1,
            daily_unrealized_pnl=-5_000.0,
            actionable_candidates_count=2,
            top_candidate_score=66.0,
            current_price=3_440.0,
            available_cash=2_000_000.0,
            account_equity=15_000_000.0,
            stop_loss=3_338.0,
            target_1=3_607.0,
            risk_reward_1=1.8,
            suggested_position_pct=7.0,
            snapshot_age_minutes=5.0,
            has_position=False,
            has_pending_buy=False,
            trade_setup="rebound",
            market_risk_off_score=45.0,
            group_breadth_weakness_score=45.0,
            context_weakening_score=45.0,
            now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
        )

        self.assertFalse(preflight["ok"])
        self.assertEqual(preflight["loss_reassessment"]["state"], "watch")
        self.assertEqual(preflight["loss_reassessment"]["classification"], "reversal_candidate_needs_confirmation")
        self.assertIn("Rebound setups stay watch-only", preflight["blockers"][0])

    def test_loss_reassessment_blocks_broad_market_or_sector_breakdown(self) -> None:
        service = RiskService()

        profile = service.assess_loss_reassessment(
            daily_stop_loss_count=2,
            recent_stop_loss_count=2,
            stop_loss_symbol_count=2,
            stop_loss_group_count=2,
            daily_realized_pnl=-20_000.0,
            daily_unrealized_pnl=-10_000.0,
            daily_loss_limit=300_000.0,
            market_risk_off_score=75.0,
            group_breadth_weakness_score=76.0,
            context_weakening_score=65.0,
            top_candidate_score=70.0,
            actionable_candidates_count=3,
            trade_setup="pullback",
        )

        self.assertEqual(profile.state, "blocked")
        self.assertEqual(profile.classification, "market_or_sector_breakdown")
        self.assertFalse(profile.allow_new_buys)
        self.assertEqual(profile.position_scale, 0.0)

    def test_loss_reassessment_cools_down_unclear_loss_pressure(self) -> None:
        service = RiskService()

        profile = service.assess_loss_reassessment(
            daily_stop_loss_count=2,
            recent_stop_loss_count=2,
            stop_loss_symbol_count=3,
            stop_loss_group_count=1,
            daily_realized_pnl=-20_000.0,
            daily_unrealized_pnl=-5_000.0,
            daily_loss_limit=300_000.0,
            market_risk_off_score=58.0,
            group_breadth_weakness_score=62.0,
            context_weakening_score=50.0,
            top_candidate_score=61.0,
            actionable_candidates_count=1,
            trade_setup="pullback",
        )

        self.assertEqual(profile.state, "cooldown")
        self.assertEqual(profile.classification, "unknown_wait")
        self.assertFalse(profile.allow_new_buys)

    def test_loss_reassessment_allows_reduced_pullback_after_isolated_failure(self) -> None:
        service = RiskService()

        preflight = service.build_buy_preflight(
            daily_realized_pnl=-20_000.0,
            current_group_count=0,
            current_open_positions=2,
            today_buy_count_total=1,
            today_trade_count_total=3,
            today_symbol_buy_count=0,
            consecutive_stop_losses=0,
            daily_stop_loss_count=2,
            recent_stop_loss_count=2,
            stop_loss_symbol_count=2,
            stop_loss_group_count=1,
            daily_unrealized_pnl=-5_000.0,
            actionable_candidates_count=2,
            top_candidate_score=66.0,
            current_price=61_000.0,
            available_cash=2_000_000.0,
            account_equity=15_000_000.0,
            stop_loss=59_000.0,
            target_1=67_000.0,
            risk_reward_1=2.0,
            suggested_position_pct=10.0,
            snapshot_age_minutes=5.0,
            has_position=False,
            has_pending_buy=False,
            trade_setup="pullback",
            market_risk_off_score=35.0,
            group_breadth_weakness_score=35.0,
            context_weakening_score=40.0,
            now=datetime(2026, 5, 15, 10, 0, tzinfo=_KST),
        )

        self.assertTrue(preflight["ok"], preflight["blockers"])
        self.assertEqual(preflight["loss_reassessment"]["state"], "actionable")
        self.assertEqual(preflight["loss_reassessment"]["classification"], "idiosyncratic_failure_rerank")
        self.assertEqual(preflight["loss_reassessment"]["position_scale"], 0.5)

    def test_loss_reassessment_blocks_minimum_notional_uplift(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            now = datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0)
            today = now.date().isoformat()
            order_store.add(
                {
                    "action": "SELL",
                    "code": "111111",
                    "qty": 1,
                    "price": 10_000.0,
                    "reason": "stop_loss",
                    "group_key": "old_group",
                    "realized_pnl": -10_000.0,
                    "status": "FILLED",
                    "ts": f"{today}T09:10:00+09:00",
                    "filled_at": f"{today}T09:10:00+09:00",
                    "order_id": "STOP-1",
                }
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "222222",
                    "qty": 1,
                    "price": 10_000.0,
                    "reason": "stop_loss",
                    "group_key": "old_group",
                    "realized_pnl": -10_000.0,
                    "status": "FILLED",
                    "ts": f"{today}T09:11:00+09:00",
                    "filled_at": f"{today}T09:11:00+09:00",
                    "order_id": "STOP-2",
                }
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "333333",
                    "qty": 1,
                    "price": 10_000.0,
                    "reason": "target_1",
                    "group_key": "old_group",
                    "realized_pnl": 1_000.0,
                    "status": "FILLED",
                    "ts": f"{today}T09:12:00+09:00",
                    "filled_at": f"{today}T09:12:00+09:00",
                    "order_id": "TARGET-1",
                }
            )
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=self._RecordingBroker(),
            )
            execution.start("real")
            candidate = AutoTradeCandidateView(
                code="033560",
                name="Bluecom",
                group_key="consumer",
                signal_state="BULLISH_CANDIDATE",
                pattern_name="UP_CHANNEL",
                total_score=66.0,
                rs_score=65.0,
                quality_score=65.0,
                trade_setup="pullback",
                execution_status="now",
                entry_min=3_400.0,
                entry_max=3_500.0,
                stop_loss=3_300.0,
                target_1=3_800.0,
                target_2=4_000.0,
                risk_reward_1=2.0,
                warning_text="",
                suggested_position_pct=2.0,
                atr=2.0,
                vol_ratio=1.0,
                market_risk_off_score=35.0,
                group_breadth_weakness_score=35.0,
                context_weakening_score=40.0,
            )

            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=7_850_000.0,
                account_equity=15_000_000.0,
                current_price=3_440.0,
                current_group_count=0,
                actionable_candidates_count=2,
                top_candidate_score=66.0,
                snapshot_age_minutes=5.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=300_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "Minimum order notional uplift is blocked during loss reassessment.")
        self.assertEqual(result["loss_reassessment"]["state"], "actionable")
        self.assertEqual(result["order_plan"]["capped_by"], "minimum_notional_uplift_loss_reassessment")

    def test_loss_reassessment_preflight_block_returns_stop_loss_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            now = datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0)
            today = now.date().isoformat()
            for idx, code in enumerate(("111111", "222222"), start=1):
                order_store.add(
                    {
                        "action": "SELL",
                        "code": code,
                        "qty": 1,
                        "price": 10_000.0,
                        "reason": "stop_loss",
                        "group_key": "old_group",
                        "realized_pnl": -10_000.0,
                        "status": "FILLED",
                        "ts": f"{today}T09:1{idx}:00+09:00",
                        "filled_at": f"{today}T09:1{idx}:00+09:00",
                        "order_id": f"STOP-{idx}",
                    }
                )
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=self._RecordingBroker(),
            )
            execution.start("real")
            candidate = AutoTradeCandidateView(
                code="033560",
                name="Bluecom",
                group_key="consumer",
                signal_state="BULLISH_CANDIDATE",
                pattern_name="REBOUND",
                total_score=66.0,
                rs_score=65.0,
                quality_score=65.0,
                trade_setup="rebound",
                execution_status="now",
                entry_min=3_400.0,
                entry_max=3_500.0,
                stop_loss=3_300.0,
                target_1=3_800.0,
                target_2=4_000.0,
                risk_reward_1=2.0,
                warning_text="",
                suggested_position_pct=7.0,
                atr=2.0,
                vol_ratio=1.0,
                market_risk_off_score=35.0,
                group_breadth_weakness_score=35.0,
                context_weakening_score=40.0,
            )

            result = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=2_000_000.0,
                account_equity=15_000_000.0,
                current_price=3_440.0,
                current_group_count=0,
                actionable_candidates_count=2,
                top_candidate_score=66.0,
                snapshot_age_minutes=5.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=300_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["loss_reassessment"]["state"], "watch")
        self.assertEqual(result["stop_loss_summary"]["daily_stop_loss_count"], 2)
        self.assertIn("negative_position_ratio", result)

    def test_fixed_strategy_capital_floor_blocks_new_buy_before_broker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("real")

            result = execution.evaluate_and_buy(
                candidate=self._fixed_capital_candidate(),
                available_cash=5_000_000.0,
                account_equity=50_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                snapshot_age_minutes=1.0,
                now=datetime(2026, 8, 26, 10, 0, tzinfo=_KST),
                strategy_planning_capital=50_000_000.0,
                strategy_deployed_capital=49_500_000.0,
                strategy_remaining_capital=500_000.0,
                strategy_remaining_stop_floor=500_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(
            result["blockers"],
            ["strategy_remaining_capital_at_or_below_stop_floor"],
        )
        self.assertEqual(broker.buy_calls, [])

    def test_fixed_strategy_capital_keeps_actual_broker_cash_as_order_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("real")

            result = execution.evaluate_and_buy(
                candidate=replace(
                    self._fixed_capital_candidate(),
                    entry_min=9_900.0,
                    entry_max=10_100.0,
                    stop_loss=9_600.0,
                    target_1=10_800.0,
                    target_2=11_200.0,
                ),
                available_cash=250_000.0,
                account_equity=50_000_000.0,
                current_price=10_000.0,
                current_group_count=0,
                actionable_candidates_count=5,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=datetime(2026, 8, 26, 10, 0, tzinfo=_KST),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=0.0,
                strategy_planning_capital=50_000_000.0,
                strategy_deployed_capital=10_000_000.0,
                strategy_remaining_capital=40_000_000.0,
                strategy_remaining_stop_floor=500_000.0,
            )

        self.assertTrue(result["ok"], result)
        self.assertLessEqual(result["order_plan"]["notional"], 250_000.0)
        self.assertEqual(result["order_plan"]["cash_qty"], 24)
        self.assertEqual(result["order_plan"]["target_floor_budget"], 242_500.0)
        self.assertEqual(len(broker.buy_calls), 1)
        self.assertLessEqual(
            float(broker.buy_calls[0]["qty"])
            * float(broker.buy_calls[0]["price"]),
            250_000.0,
        )
        self.assertEqual(
            result["order_plan"]["strategy_capital_policy"][
                "strategy_planning_capital_krw"
            ],
            50_000_000.0,
        )

    def test_invalid_fixed_strategy_capital_identity_blocks_before_broker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("real")

            result = execution.evaluate_and_buy(
                candidate=self._fixed_capital_candidate(),
                available_cash=2_000_000.0,
                account_equity=49_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                strategy_planning_capital=50_000_000.0,
                strategy_deployed_capital=10_000_000.0,
                strategy_remaining_capital=40_000_000.0,
                strategy_remaining_stop_floor=500_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "Fixed strategy capital policy is invalid.")
        self.assertIn("strategy equity must match fixed planning capital", result["blockers"])
        self.assertEqual(broker.buy_calls, [])

    def test_record_order_lifts_exact_broker_identity_for_same_session_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("real")
            execution._record_order(
                action="BUY",
                code="025530",
                name="SJM Holdings",
                qty=10,
                price=4_500.0,
                reason="rule_engine_buy",
                realized_pnl=0.0,
                order=OrderResult(
                    ok=True,
                    order_id="0162599",
                    fill_price=0.0,
                    filled_qty=0,
                    status="SUBMITTED",
                    submitted_price=4_500.0,
                    fill_pending=True,
                    metadata={
                        "account_no": "0000000000",
                        "order_qty": 10,
                    },
                ),
            )
            stored = order_store.list_all()[0]
            session_date = str(stored["ts"])[:10].replace("-", "")

            updated = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "FILLED",
                        "order_qty": 10,
                        "filled_qty_total": 10,
                        "remaining_qty": 0,
                        "order_date": session_date,
                    }
                ]
            )

        self.assertEqual(stored["account_no"], "0000000000")
        self.assertEqual(stored["order_qty"], 10)
        self.assertEqual(stored["order_no"], "0162599")
        self.assertEqual(stored["order_date"], str(stored["ts"])[:10])
        self.assertEqual(stored["strategy_scope"], "shortterm")
        self.assertEqual(updated[0]["normalized_status"], "FILLED")
        self.assertFalse(updated[0]["fill_pending"])
        self.assertEqual(updated[0]["strategy_scope"], "shortterm")
        limits = shared_buy_budget_limits(
            updated,
            daily_cap_krw=100_000.0,
            strategy_scope="shortterm",
            strategy_share_ratio=0.6,
            now=datetime.fromisoformat(str(updated[0]["ts"])),
        )
        self.assertEqual(limits["periods"]["daily"]["lane_committed_krw"], 45_000.0)
        self.assertEqual(limits["effective_remaining_krw"], 15_000.0)

    def test_record_order_marks_invalid_submitted_broker_identity_for_reconciliation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=self._RecordingBroker(),
            )
            execution.broker.set_mode("real")
            execution._record_order(
                action="BUY",
                code="025530",
                name=None,
                qty=10,
                price=4_500.0,
                reason="rule_engine_buy",
                realized_pnl=0.0,
                order=OrderResult(
                    ok=True,
                    order_id="0162599",
                    fill_price=0.0,
                    filled_qty=0,
                    status="SUBMITTED",
                    fill_pending=True,
                    metadata={"account_no": "bad-account", "order_qty": 11},
                ),
            )
            stored = order_store.list_all()[0]

        self.assertNotIn("account_no", stored)
        self.assertNotIn("order_qty", stored)
        self.assertEqual(stored["status"], "RECONCILIATION_REQUIRED")
        self.assertTrue(stored["fill_pending"])
        self.assertIn("exact account/quantity", stored["metadata"]["identity_error"])

    def test_sequential_entry_splits_first_buy_and_allows_one_filled_follow_up(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("paper")
            candidate = self._fixed_capital_candidate()
            now = datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0)

            first = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )

            self.assertTrue(first["ok"], first)
            self.assertEqual(first["order_plan"]["entry_stage"], 1)
            self.assertEqual(first["order_plan"]["entry_staging_policy"], "candidate-sequential-two-tranche-v1")
            self.assertGreater(first["order_plan"]["entry_target_qty"], first["qty"])
            first_position = position_service.get_position(candidate.code)
            self.assertEqual(first_position["entry_stage"], 1)
            self.assertEqual(first_position["entry_target_qty"], first["order_plan"]["entry_target_qty"])

            position_service.replace_positions_from_account(
                [
                    {
                        "code": candidate.code,
                        "name": candidate.name,
                        "qty": first["qty"],
                        "sellable_qty": first["qty"],
                        "avg_price": first["price"],
                        "current_price": 99_500.0,
                    }
                ]
            )
            restored = position_service.get_position(candidate.code)
            self.assertEqual(restored["entry_stage"], 1)
            self.assertEqual(restored["entry_staging_session"], now.date().isoformat())

            second = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=14_000_000.0,
                account_equity=15_000_000.0,
                current_price=99_500.0,
                current_group_count=1,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )

            self.assertTrue(second["ok"], second)
            self.assertEqual(second["order_plan"]["entry_stage"], 2)
            self.assertEqual(
                first["qty"] + second["qty"],
                first["order_plan"]["entry_target_qty"],
            )
            completed_position = position_service.get_position(candidate.code)
            self.assertEqual(completed_position["entry_stage"], 2)

            third = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=13_000_000.0,
                account_equity=15_000_000.0,
                current_price=99_500.0,
                current_group_count=1,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )

        self.assertFalse(third["ok"])
        self.assertEqual(third["reason"], "Position already exists for this symbol.")
        self.assertEqual(len(broker.buy_calls), 2)

    def test_account_wide_working_buy_blocks_direct_second_symbol_even_when_old(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "111111",
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "strategy_scope": "shortterm",
                }
            )
            for index in range(250):
                order_store.add(
                    {
                        "action": "SELL",
                        "code": f"{index:06d}",
                        "status": "FILLED",
                        "strategy_scope": "shortterm",
                    }
                )
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("paper")

            result = execution.evaluate_and_buy(
                candidate=self._fixed_capital_candidate(),
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "A submitted buy order is still working for the account.")
        self.assertEqual(broker.buy_calls, [])

    def test_broker_reported_working_buy_blocks_final_execution_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("paper")
            execution._broker_working_buy_orders_count = 1

            result = execution.evaluate_and_buy(
                candidate=self._fixed_capital_candidate(),
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "A submitted buy order is still working for the account.")
        self.assertEqual(broker.buy_calls, [])

    def test_terminal_staged_attempt_is_not_resubmitted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            now = datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0)
            order_store.add(
                {
                    "action": "BUY",
                    "code": "003650",
                    "status": "REJECTED",
                    "strategy_scope": "shortterm",
                    "entry_staging_policy": "candidate-sequential-two-tranche-v1",
                    "entry_staging_session": now.date().isoformat(),
                    "entry_stage": 1,
                }
            )
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("paper")

            result = execution.evaluate_and_buy(
                candidate=self._fixed_capital_candidate(),
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "This staged buy was already attempted for the session.")
        self.assertEqual(broker.buy_calls, [])

    def test_explicit_live_reconciliation_failure_clears_stage_two_authority(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            position_service = PositionService(PositionStore(root / "positions.json"))
            order_store = OrderStore(root / "orders.json")
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=self._RecordingBroker(),
            )
            now = datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0)
            position_service.upsert_buy(
                code="003650",
                name="Michang Oil",
                group_key="energy",
                qty=3,
                price=100_000.0,
                stop_loss=96_000.0,
                target_1=108_000.0,
                target_2=112_000.0,
                atr=2.0,
                trade_setup="pullback",
                strategy_scope="shortterm",
                entry_staging_policy="candidate-sequential-two-tranche-v1",
                entry_staging_session=now.date().isoformat(),
                entry_stage=1,
                entry_target_qty=5,
                entry_initial_qty=3,
                entry_target_notional_krw=500_000.0,
                entry_stage_confirmed=True,
                entry_stage_confirmed_qty=3,
                entry_stage_order_no="0000001",
            )
            position_service.replace_positions_from_account(
                [
                    {
                        "code": "003650",
                        "name": "Michang Oil",
                        "qty": 3,
                        "sellable_qty": 3,
                        "avg_price": 100_000.0,
                        "entry_stage_confirmed": False,
                        "entry_stage_confirmed_qty": 0,
                        "entry_stage_order_no": "",
                    }
                ]
            )
            position = position_service.get_position("003650")
            top_up = execution._existing_position_top_up_context(
                position=position,
                current_price=100_000.0,
                minimum_order_notional=100_000.0,
                now=now,
            )

        self.assertFalse(position["entry_stage_confirmed"])
        self.assertEqual(position["entry_stage_confirmed_qty"], 0)
        self.assertEqual(position["entry_stage_order_no"], "")
        self.assertFalse(top_up["allowed"])

    def test_sequential_follow_up_preserves_original_exit_context(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            position_service = PositionService(PositionStore(root / "positions.json"))
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=self._RecordingBroker(),
            )
            execution.start("paper")
            candidate = self._fixed_capital_candidate()
            now = datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0)
            first = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )
            self.assertTrue(first["ok"], first)
            changed_candidate = replace(
                candidate,
                atr=9.0,
                trade_setup="breakout",
                stop_loss=90_000.0,
                target_1=120_000.0,
                target_2=130_000.0,
            )

            second = execution.evaluate_and_buy(
                candidate=changed_candidate,
                available_cash=14_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_500.0,
                current_group_count=1,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )
            position = position_service.get_position(candidate.code)
            second_order = execution.order_store.list_all()[-1]

        self.assertTrue(second["ok"], second)
        self.assertEqual(position["entry_stage"], 2)
        self.assertEqual(position["atr"], 2.0)
        self.assertEqual(position["trade_setup"], "pullback")
        self.assertEqual(position["stop_loss"], 96_000.0)
        self.assertEqual(position["target_1"], 108_000.0)
        self.assertEqual(position["target_2"], 112_000.0)
        self.assertEqual(position["highest_price"], 100_000.0)
        self.assertEqual(second_order["atr"], 2.0)
        self.assertEqual(second_order["trade_setup"], "pullback")
        self.assertEqual(second_order["stop_loss"], 96_000.0)
        self.assertEqual(second_order["target_1"], 108_000.0)
        self.assertEqual(second_order["target_2"], 112_000.0)
        self.assertEqual(second_order["highest_price"], 100_000.0)

    def test_reduced_second_stage_seals_the_recomputed_final_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            position_service = PositionService(PositionStore(root / "positions.json"))
            execution = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=self._RecordingBroker(),
            )
            execution.start("paper")
            candidate = self._fixed_capital_candidate()
            now = datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0)
            first = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )
            original_target = int(first["order_plan"]["entry_target_qty"])
            remaining = original_target - int(first["qty"])
            self.assertGreater(remaining, 1)

            second = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=14_000_000.0,
                account_equity=15_000_000.0,
                current_price=99_500.0,
                current_group_count=1,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=90_000.0,
                max_order_qty=1,
            )
            position = position_service.get_position(candidate.code)

        self.assertTrue(second["ok"], second)
        self.assertEqual(second["qty"], 1)
        self.assertEqual(second["order_plan"]["entry_target_qty"], first["qty"] + 1)
        self.assertLess(second["order_plan"]["entry_target_qty"], original_target)
        self.assertEqual(position["qty"], second["order_plan"]["entry_target_qty"])
        self.assertEqual(position["entry_stage"], 2)

    def test_sequential_rest_orders_use_stable_stage_idempotency_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            broker = self._RestRecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("real")
            candidate = self._fixed_capital_candidate()
            now = datetime(2026, 8, 28, 10, 0, tzinfo=_KST)

            first = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )
            second = execution.evaluate_and_buy(
                candidate=candidate,
                available_cash=14_000_000.0,
                account_equity=15_000_000.0,
                current_price=99_500.0,
                current_group_count=1,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=now,
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=100_000.0,
            )

        self.assertTrue(first["ok"], first)
        self.assertTrue(second["ok"], second)
        self.assertEqual(
            [row["idempotency_key"] for row in broker.buy_calls],
            [
                "sequential-buy-20260828-003650-stage-1",
                "sequential-buy-20260828-003650-stage-2",
            ],
        )

    def test_sequential_entry_does_not_weaken_minimum_order_notional(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            broker = self._RecordingBroker()
            execution = ExecutionService(
                position_service=PositionService(PositionStore(root / "positions.json")),
                risk_service=RiskService(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
                broker_client=broker,
            )
            execution.start("paper")

            result = execution.evaluate_and_buy(
                candidate=self._fixed_capital_candidate(),
                available_cash=15_000_000.0,
                account_equity=15_000_000.0,
                current_price=100_000.0,
                current_group_count=0,
                actionable_candidates_count=3,
                top_candidate_score=69.5,
                snapshot_age_minutes=1.0,
                now=datetime.now(_KST).replace(hour=10, minute=0, second=0, microsecond=0),
                capital_deployment_profile="seed_15m_fast",
                minimum_order_notional=300_000.0,
            )

        self.assertTrue(result["ok"], result)
        self.assertNotIn("entry_stage", result["order_plan"])
        self.assertGreaterEqual(result["qty"] * result["price"], 300_000.0)
        self.assertEqual(broker.buy_calls[0]["qty"], result["qty"])


if __name__ == "__main__":
    unittest.main()
