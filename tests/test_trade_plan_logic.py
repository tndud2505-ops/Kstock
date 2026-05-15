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
            name="삼성전자",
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


if __name__ == "__main__":
    unittest.main()
