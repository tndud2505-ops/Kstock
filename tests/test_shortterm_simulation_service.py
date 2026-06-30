from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.recommendation.simulation_service import build_shortterm_simulation_summary
from shared.testing.strategy_fixture_utils import load_fixture_df


class ShorttermSimulationServiceTests(unittest.TestCase):
    def test_build_shortterm_simulation_summary_returns_actual_outcomes_and_replay_by_period(self) -> None:
        fixture_dir = ROOT / "tests" / "fixtures" / "strategy" / "daily"
        df = load_fixture_df(fixture_dir / "033780.pkl")

        summary = build_shortterm_simulation_summary(
            snapshot_rows=[
                {
                    "code": "033780",
                    "name": "KT&G",
                    "group_key": "semiconductor",
                    "signal_state": "BULLISH_CANDIDATE",
                    "rs_score": 72.0,
                }
            ],
            load_daily_df=lambda code: df.copy(),
        )

        self.assertIn("filters", summary)
        self.assertIn("actual_outcomes", summary)
        self.assertIn("rule_replay", summary)
        self.assertIn("default", summary["actual_outcomes"]["by_preset"])
        self.assertIn("20d", summary["actual_outcomes"]["by_preset"]["default"]["by_period"])
        self.assertIn("20d", summary["rule_replay"]["by_preset"]["default"]["by_period"])

        actual = summary["actual_outcomes"]["by_preset"]["default"]["by_period"]["20d"]
        replay = summary["rule_replay"]["by_preset"]["default"]["by_period"]["20d"]

        self.assertGreater(actual["recommendation_count"], 0)
        self.assertIsInstance(actual["trend"], list)
        self.assertIsInstance(actual["setup_rows"], list)
        self.assertGreaterEqual(replay["total_signals"], replay["total_trades"])
        self.assertIn("setup_rows", replay)

    def test_build_shortterm_simulation_summary_applies_preset_thresholds(self) -> None:
        dates = pd.date_range("2025-01-01", periods=95, freq="B")
        closes = [100.0 + (index * 0.12) for index in range(len(dates))]
        df = pd.DataFrame(
            {
                "date": [d.strftime("%Y%m%d") for d in dates],
                "open": closes,
                "high": [round(value * 1.01, 2) for value in closes],
                "low": [round(value * 0.995, 2) for value in closes],
                "close": closes,
                "volume": [160_000] * len(closes),
            }
        )

        summary = build_shortterm_simulation_summary(
            snapshot_rows=[
                {
                    "code": "SIM002",
                    "name": "Simulation Two",
                    "group_key": "software",
                    "signal_state": "BULLISH_CANDIDATE",
                    "rs_score": 60.0,
                }
            ],
            load_daily_df=lambda code: df.copy(),
        )

        default_count = summary["actual_outcomes"]["by_preset"]["default"]["by_period"]["20d"]["recommendation_count"]
        strict_count = summary["actual_outcomes"]["by_preset"]["strict"]["by_period"]["20d"]["recommendation_count"]
        focused_count = summary["actual_outcomes"]["by_preset"]["focused"]["by_period"]["20d"]["recommendation_count"]

        self.assertGreaterEqual(default_count, strict_count)
        self.assertGreaterEqual(strict_count, focused_count)


if __name__ == "__main__":
    unittest.main()
