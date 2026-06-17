import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.recommendation.trade_plan_logic_domain import build_trade_plan
from shared.models.scan import MainRowData


class TradePlanLogicTests(unittest.TestCase):
    def test_prefers_pullback_setup_when_pullback_and_breakout_overlap(self) -> None:
        row = MainRowData(
            code="005930",
            name="Samsung Electronics",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="UP_CHANNEL",
            pattern_score=61.0,
            bullish_score=66.0,
            rs_score=67.0,
            ma20=100.0,
            gap20=2.0,
            atr=2.4,
            pullback20=4.5,
            rebound20=5.5,
            vol_ratio=1.1,
            box_upper=102.0,
            box_lower=96.0,
            breakout_proximity_pct=1.8,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_setup, "pullback")
        self.assertEqual(plan.execution_status, "now")

    def test_context_weakening_blocks_late_long_execution(self) -> None:
        row = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="BREAKOUT_READY",
            pattern_score=64.0,
            bullish_score=68.0,
            bearish_score=29.0,
            breakdown_score=9.0,
            rs_score=71.0,
            ma20=100.0,
            gap20=2.1,
            atr=2.3,
            pullback20=4.5,
            rebound20=6.0,
            vol_ratio=1.2,
            box_upper=101.5,
            box_lower=96.0,
            breakout_proximity_pct=1.0,
            context_weakening_score=74.0,
            group_leader_weakness_score=81.0,
            group_breadth_weakness_score=68.0,
            market_risk_off_score=54.0,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_setup, "breakout")
        self.assertEqual(plan.execution_status, "wait")
        self.assertLessEqual(plan.suggested_position_pct, 6.0)
        self.assertIn("leader", plan.execution_reason.lower())

    def test_mid_context_weakening_no_longer_blocks_breakout_entry(self) -> None:
        row = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="BREAKOUT_READY",
            pattern_score=64.0,
            bullish_score=68.0,
            bearish_score=29.0,
            breakdown_score=9.0,
            rs_score=71.0,
            ma20=100.0,
            gap20=2.1,
            atr=2.3,
            pullback20=4.5,
            rebound20=6.0,
            vol_ratio=1.2,
            box_upper=101.5,
            box_lower=96.0,
            breakout_proximity_pct=1.0,
            context_weakening_score=55.0,
            group_leader_weakness_score=66.0,
            group_breadth_weakness_score=52.0,
            market_risk_off_score=54.0,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_setup, "breakout")
        self.assertEqual(plan.execution_status, "now")
        self.assertGreater(plan.suggested_position_pct, 8.0)

    def test_bullish_candidate_without_supported_setup_stays_watch_only(self) -> None:
        row = MainRowData(
            code="010780",
            name="IS Dongseo",
            group_key="construction",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="WEAK_MIXED",
            pattern_score=52.0,
            bullish_score=66.0,
            bearish_score=18.0,
            breakdown_score=4.0,
            rs_score=61.0,
            ma20=100.0,
            gap20=1.0,
            atr=2.5,
            pullback20=1.0,
            rebound20=2.0,
            vol_ratio=0.9,
            box_upper=110.0,
            box_lower=96.0,
            breakout_proximity_pct=8.0,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_side, "avoid")
        self.assertEqual(plan.trade_setup, "none")
        self.assertEqual(plan.execution_status, "wait")
        self.assertIsNone(plan.entry_min)
        self.assertIsNone(plan.stop_loss)

    def test_rebound_does_not_execute_now_when_volatility_or_extension_is_high(self) -> None:
        row = MainRowData(
            code="005930",
            name="Samsung Electronics",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="EARLY_TURN",
            pattern_score=70.0,
            bullish_score=76.0,
            bearish_score=10.0,
            breakdown_score=3.0,
            rs_score=67.0,
            ma20=100.0,
            gap20=7.2,
            atr=4.2,
            pullback20=3.0,
            rebound20=8.0,
            vol_ratio=1.4,
            box_upper=112.0,
            box_lower=96.0,
            breakout_proximity_pct=3.0,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_setup, "rebound")
        self.assertEqual(plan.execution_status, "chase_forbidden")
        self.assertLessEqual(plan.suggested_position_pct, 6.0)
        self.assertIn("rebound", plan.execution_reason.lower())

    def test_low_quality_rebound_without_early_turn_stays_watch_only(self) -> None:
        row = MainRowData(
            code="003550",
            name="LG",
            group_key="holding",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="WEAK_MIXED",
            pattern_score=47.0,
            bullish_score=58.0,
            bearish_score=16.0,
            breakdown_score=4.0,
            rs_score=61.0,
            ma20=100.0,
            gap20=2.8,
            atr=2.3,
            pullback20=1.6,
            rebound20=5.8,
            vol_ratio=0.95,
            box_upper=109.0,
            box_lower=97.0,
            breakout_proximity_pct=5.0,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_side, "avoid")
        self.assertEqual(plan.trade_setup, "none")
        self.assertEqual(plan.execution_status, "wait")


if __name__ == "__main__":
    unittest.main()
