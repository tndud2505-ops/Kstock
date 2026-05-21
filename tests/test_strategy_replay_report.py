import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.testing.strategy_report import build_replay_report
from shared.testing.strategy_replay import ReplayResult, ReplayRow, replay_strategy_fixture


def _row(
    *,
    date: str,
    close: float,
    setup: str = "none",
    status: str = "wait",
    entry_min: float | None = None,
    entry_max: float | None = None,
    stop_loss: float | None = None,
    target_1: float | None = None,
    high: float | None = None,
    low: float | None = None,
) -> ReplayRow:
    return ReplayRow(
        date=date,
        open=close,
        high=high if high is not None else close,
        low=low if low is not None else close,
        close=close,
        signal_state="BULLISH_CANDIDATE" if setup != "none" else "NEUTRAL",
        pattern_name="UP_CHANNEL",
        trade_setup=setup,
        trade_side="long" if setup != "none" else "avoid",
        execution_status=status,
        total_score=65.0,
        pattern_score=60.0,
        bullish_score=65.0,
        bearish_score=0.0,
        breakdown_score=0.0,
        entry_min=entry_min,
        entry_max=entry_max,
        stop_loss=stop_loss,
        target_1=target_1,
        target_2=None,
    )


class StrategyReplayReportTests(unittest.TestCase):
    def test_replay_report_summarizes_win_rate_risk_and_setups(self) -> None:
        replay = ReplayResult(
            code="TST001",
            name="synthetic_report",
            rows=[
                _row(date="20250101", close=100.0, setup="pullback", status="now", entry_min=99.0, entry_max=101.0, stop_loss=95.0, target_1=107.5),
                _row(date="20250102", close=106.0, high=108.0, low=104.0),
                _row(date="20250103", close=100.0, setup="breakout", status="now", entry_min=99.0, entry_max=101.0, stop_loss=96.0, target_1=108.0),
                _row(date="20250104", close=97.0, high=102.0, low=95.0),
            ],
        )

        report = build_replay_report(replay, max_holding_bars=3)

        self.assertEqual(report.total_trades, 2)
        self.assertEqual(report.win_count, 1)
        self.assertEqual(report.loss_count, 1)
        self.assertEqual(report.win_rate_pct, 50.0)
        self.assertAlmostEqual(report.average_r, 0.25)
        self.assertEqual(report.max_loss_r, -1.0)
        self.assertEqual(report.setup_breakdown["pullback"]["wins"], 1)
        self.assertEqual(report.setup_breakdown["breakout"]["losses"], 1)

    def test_fixture_report_has_numeric_summary_shape(self) -> None:
        fixture_dir = ROOT / "tests" / "fixtures" / "strategy" / "daily"
        replay = replay_strategy_fixture(
            fixture_path=fixture_dir / "033780.pkl",
            code="033780",
            name="fixture_033780",
            group_key="test",
            rs_score=60.0,
        )

        report = build_replay_report(replay, max_holding_bars=20)

        self.assertGreaterEqual(report.total_signals, report.total_trades)
        self.assertIsInstance(report.win_rate_pct, float)
        self.assertIsInstance(report.average_r, float)
        self.assertIn("pullback", report.setup_breakdown)


if __name__ == "__main__":
    unittest.main()
