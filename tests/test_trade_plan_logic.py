import json
import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.recommendation.trade_plan_logic_domain import build_trade_plan
from shared.analysis.price_features import compute_feature_bundle
from shared.models.scan import MainRowData


class TradePlanLogicTests(unittest.TestCase):
    def test_standard_atr_setup_ceilings_keep_bounded_entries_and_real_stops(self) -> None:
        for pattern, cap, setup in (("UP_CHANNEL", 6.0, "pullback"), ("BREAKOUT_READY", 5.6, "breakout")):
            for atr, expected in ((cap, setup), (cap + 0.01, "none")):
                with self.subTest(pattern=pattern, atr=atr):
                    row = MainRowData(
                        code="ATR", name="ATR boundary", group_key="test",
                        signal_state="BULLISH_CANDIDATE", ma_status="BULLISH",
                        pattern_name=pattern, pattern_score=60.0, bullish_score=68.0,
                        ma20=100.0, gap20=0.0, atr=atr,
                        pullback20=8.0 if setup == "pullback" else None,
                        rebound20=0.0, vol_ratio=1.2,
                        box_upper=120.0, box_lower=96.0, breakout_proximity_pct=20.0,
                    )
                    plan = build_trade_plan(row)
                    self.assertEqual(plan.trade_setup, expected)
                    if expected != "none":
                        # Calibration must not replace standard ATR in stop risk.
                        self.assertAlmostEqual(plan.stop_loss, 100.0 - atr * (1.1 if setup == "pullback" else 1.0), places=2)
                        self.assertLessEqual(plan.suggested_position_pct, 9.0)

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
            pullback20=8.0,
            rebound20=5.5,
            vol_ratio=1.1,
            box_upper=110.0,
            box_lower=96.0,
            breakout_proximity_pct=1.8,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_setup, "pullback")
        self.assertEqual(plan.execution_status, "now")

    def test_pullback_prefers_valid_box_upper_as_structural_target(self) -> None:
        row = MainRowData(
            code="005930",
            name="Samsung Electronics",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="TIGHT_BASE",
            pattern_score=66.0,
            bullish_score=70.0,
            rs_score=68.0,
            ma20=100.0,
            gap20=1.0,
            atr=2.0,
            pullback20=12.0,
            rebound20=4.0,
            recent_high_60=110.1,
            vol_ratio=1.0,
            box_upper=110.0,
            box_lower=96.0,
            breakout_proximity_pct=8.0,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_setup, "pullback")
        self.assertEqual(plan.target_1, 110.0)
        self.assertGreaterEqual(plan.risk_reward_1 or 0.0, 1.5)
        self.assertGreaterEqual(
            (plan.target_2 or 0.0) - (plan.target_1 or 0.0),
            (plan.entry_max or 0.0) - (plan.stop_loss or 0.0),
        )
        self.assertEqual(plan.execution_status, "now")

    def test_structural_target_below_one_point_five_r_blocks_entry(self) -> None:
        row = MainRowData(
            code="005930",
            name="Samsung Electronics",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="TIGHT_BASE",
            pattern_score=66.0,
            bullish_score=70.0,
            rs_score=68.0,
            ma20=100.0,
            gap20=1.0,
            atr=2.0,
            pullback20=12.0,
            rebound20=4.0,
            vol_ratio=1.0,
            box_upper=103.0,
            box_lower=96.0,
            breakout_proximity_pct=8.0,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.target_1, 103.0)
        self.assertLess(plan.risk_reward_1 or 99.0, 1.5)
        self.assertEqual(plan.execution_status, "wait")
        self.assertIn("1.5R", plan.execution_reason)

    def test_trade_plan_uses_r_multiple_targets_when_structure_is_unusable(self) -> None:
        row = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="BREAKOUT_READY",
            pattern_score=64.0,
            bullish_score=68.0,
            rs_score=71.0,
            ma20=100.0,
            gap20=1.0,
            atr=2.0,
            pullback20=None,
            rebound20=4.0,
            vol_ratio=1.2,
            box_upper=None,
            box_lower=96.0,
            breakout_proximity_pct=None,
        )

        plan = build_trade_plan(row)

        self.assertEqual(plan.trade_setup, "breakout")
        self.assertEqual(plan.risk_reward_1, 1.5)
        self.assertEqual(plan.risk_reward_2, 2.5)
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

        # The independent rebound ATR brake remains effective without extension.
        row.gap20 = 2.0
        row.atr = 4.0
        plan = build_trade_plan(row)
        self.assertEqual(plan.trade_setup, "rebound")
        self.assertEqual(plan.execution_status, "chase_forbidden")
        self.assertLessEqual(plan.suggested_position_pct, 6.0)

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

    def test_current_public_stock_scenarios_keep_structural_entry_invariants(self) -> None:
        stock_root = ROOT / "public-web" / "public" / "data" / "stocks"
        codes = (
            "013580",
            "007770",
            "025000",
            "017940",
            "014440",
            "002760",
            "072870",
            "032560",
            "004780",
            "007310",
            "003230",
            "082640",
            "096610",
        )
        plans = {}
        for code in codes:
            detail_path = stock_root / f"{code}.json"
            chart_path = stock_root / f"{code}-chart.json"
            if not detail_path.exists() or not chart_path.exists():
                continue
            detail = json.loads(detail_path.read_text(encoding="utf-8"))
            chart = json.loads(chart_path.read_text(encoding="utf-8"))
            features = compute_feature_bundle(pd.DataFrame(chart["candles"]))
            row = MainRowData(
                code=code,
                name=str(detail.get("name") or code),
                group_key=str(detail.get("group_key") or ""),
                signal_state=str(detail.get("signal_state") or ""),
                ma_status="BULLISH",
                pattern_name=str(detail.get("pattern_name") or ""),
                pattern_score=float(detail.get("pattern_score") or 0.0),
                bullish_score=float(detail.get("bullish_score") or 0.0),
                bearish_score=float(detail.get("bearish_score") or 0.0),
                breakdown_score=float(detail.get("breakdown_score") or 0.0),
                rs_score=detail.get("rs_score"),
                ma20=features.get("ma20"),
                gap20=features.get("gap_ma20_pct"),
                atr=features.get("atr_pct"),
                pullback20=features.get("pullback_from_20d_high_pct"),
                rebound20=features.get("rebound_from_20d_low_pct"),
                recent_high_20=features.get("recent_high_20"),
                recent_high_60=features.get("recent_high_60"),
                recent_high_120=features.get("recent_high_120"),
                vol_ratio=features.get("vol_ratio_5_20"),
                box_upper=features.get("box_upper"),
                box_lower=features.get("box_lower"),
                breakout_proximity_pct=features.get("breakout_proximity_pct"),
            )
            plan = build_trade_plan(row)
            plans[code] = plan
            if plan.target_1 is None:
                continue
            self.assertIsNotNone(plan.entry_max, code)
            self.assertIsNotNone(plan.stop_loss, code)
            self.assertGreater(plan.target_1, plan.entry_max, code)
            self.assertGreater(plan.target_2 or 0.0, plan.target_1, code)
            if plan.execution_status == "now":
                self.assertGreaterEqual(plan.risk_reward_1 or 0.0, 1.5, code)

        self.assertGreaterEqual(len(plans), 10)


if __name__ == "__main__":
    unittest.main()
