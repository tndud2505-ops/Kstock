import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.testing.strategy_replay import replay_dataframe, replay_strategy_fixture


class StrategyReplayHarnessTests(unittest.TestCase):
    def test_real_fixture_replay_finds_expected_setup(self) -> None:
        fixture_dir = ROOT / "tests" / "fixtures" / "strategy" / "daily"
        expected = {
            "033780": "pullback",
            "024720": "rebound",
            "015360": "breakout",
        }

        for code, setup in expected.items():
            result = replay_strategy_fixture(
                fixture_path=fixture_dir / f"{code}.pkl",
                code=code,
                name=f"fixture_{code}",
                group_key="test",
                rs_score=60.0,
            )
            self.assertGreater(len(result.rows), 50)
            self.assertTrue(any(row.trade_setup == setup for row in result.rows), code)

    def test_breakdown_synthetic_series_never_emits_actionable_long_signal(self) -> None:
        closes = [120.0] * 80 + [118.0, 116.0, 113.0, 109.0, 104.0, 98.0, 93.0, 88.0, 84.0, 80.0]
        dates = pd.date_range("2025-01-01", periods=len(closes), freq="B")
        df = pd.DataFrame(
            {
                "date": [d.strftime("%Y%m%d") for d in dates],
                "open": closes,
                "high": [c * 1.01 for c in closes],
                "low": [c * 0.98 for c in closes],
                "close": closes,
                "volume": [100_000] * 70 + [140_000] * 20,
            }
        )

        result = replay_dataframe(
            df=df,
            code="SYN001",
            name="synthetic_breakdown",
            group_key="synthetic",
            rs_score=55.0,
        )

        tail = result.rows[-10:]
        self.assertTrue(tail)
        self.assertFalse(any(row.signal_state == "BULLISH_CANDIDATE" and row.execution_status == "now" for row in tail))

    def test_target_session_replay_matches_the_full_replay_last_row(self) -> None:
        closes = [100.0 + index * 0.2 for index in range(90)]
        dates = pd.date_range("2025-01-01", periods=len(closes), freq="B")
        frame = pd.DataFrame(
            {
                "date": [value.strftime("%Y%m%d") for value in dates],
                "open": closes,
                "high": [value * 1.01 for value in closes],
                "low": [value * 0.99 for value in closes],
                "close": closes,
                "volume": [100_000 + index for index in range(len(closes))],
            }
        )
        full = replay_dataframe(
            df=frame,
            code="SYN002",
            name="full",
            group_key="synthetic",
        )
        latest = replay_dataframe(
            df=frame,
            code="SYN002",
            name="full",
            group_key="synthetic",
            target_sessions={full.rows[-1].date},
        )

        self.assertEqual(latest.rows, [full.rows[-1]])


if __name__ == "__main__":
    unittest.main()
