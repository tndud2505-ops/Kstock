import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.testing.strategy_report_compare import (
    ReportRegressionThresholds,
    compare_report_sets,
)


class StrategyReportCompareTests(unittest.TestCase):
    def test_compare_report_sets_flags_material_regressions(self) -> None:
        baseline = [
            {
                "code": "AAA001",
                "total_signals": 100,
                "total_trades": 50,
                "win_rate_pct": 40.0,
                "average_r": 0.20,
                "max_loss_r": -1.0,
            }
        ]
        current = [
            {
                "code": "AAA001",
                "total_signals": 90,
                "total_trades": 20,
                "win_rate_pct": 31.0,
                "average_r": 0.08,
                "max_loss_r": -1.3,
            }
        ]

        comparison = compare_report_sets(
            current_reports=current,
            baseline_reports=baseline,
            thresholds=ReportRegressionThresholds(
                min_average_r_delta=-0.05,
                min_win_rate_delta_pct=-5.0,
                max_trade_count_drop_pct=40.0,
                min_max_loss_r_delta=-0.2,
            ),
        )

        self.assertFalse(comparison.ok)
        reasons = " ".join(item.reason for item in comparison.regressions)
        self.assertIn("average_r", reasons)
        self.assertIn("win_rate_pct", reasons)
        self.assertIn("trade_count", reasons)
        self.assertIn("max_loss_r", reasons)

    def test_compare_report_sets_allows_small_metric_noise(self) -> None:
        baseline = [
            {
                "code": "AAA001",
                "total_signals": 100,
                "total_trades": 50,
                "win_rate_pct": 40.0,
                "average_r": 0.20,
                "max_loss_r": -1.0,
            }
        ]
        current = [
            {
                "code": "AAA001",
                "total_signals": 98,
                "total_trades": 48,
                "win_rate_pct": 38.5,
                "average_r": 0.18,
                "max_loss_r": -1.0,
            }
        ]

        comparison = compare_report_sets(current_reports=current, baseline_reports=baseline)

        self.assertTrue(comparison.ok)
        self.assertEqual(comparison.regressions, [])
        self.assertAlmostEqual(comparison.deltas["AAA001"]["average_r_delta"], -0.02)


if __name__ == "__main__":
    unittest.main()
