from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.recommendation.simulation_service import (
    build_shortterm_simulation_base,
    build_shortterm_simulation_summary,
    summarize_shortterm_simulation_base,
)
from shared.testing.strategy_replay import ReplayResult, ReplayRow


def _df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": [f"202501{index:02d}" for index in range(1, 9)],
            "open": [100.0] * 8,
            "high": [100.0] * 8,
            "low": [100.0] * 8,
            "close": [100.0] * 8,
            "volume": [100_000] * 8,
        }
    )


def _row(
    date: str,
    close: float,
    *,
    signal_state: str,
    setup: str,
    total_score: float,
    group_key: str,
    high: float | None = None,
    low: float | None = None,
    target_1: float | None = None,
    stop_loss: float | None = None,
    rs_score: float = 60.0,
    pattern_score: float = 60.0,
    quality_score: float = 50.0,
    gap20: float | None = 1.5,
    gap60: float | None = 2.0,
    atr: float | None = 1.0,
    vol_ratio: float | None = 1.2,
) -> ReplayRow:
    return ReplayRow(
        date=date,
        close=close,
        open=close,
        high=high if high is not None else close,
        low=low if low is not None else close,
        signal_state=signal_state,
        pattern_name="BREAKOUT_READY" if setup == "breakout" else "TIGHT_BASE",
        trade_setup=setup,
        trade_side="long" if setup != "none" else "avoid",
        execution_status="now" if setup != "none" else "wait",
        total_score=total_score,
        pattern_score=pattern_score,
        bullish_score=70.0,
        bearish_score=10.0,
        breakdown_score=5.0,
        rs_score=rs_score,
        quality_score=quality_score,
        gap20=gap20,
        gap60=gap60,
        atr=atr,
        vol_ratio=vol_ratio,
        entry_min=close - 1.0 if setup != "none" else None,
        entry_max=close + 1.0 if setup != "none" else None,
        stop_loss=stop_loss,
        target_1=target_1,
        target_2=None,
    )


class ShorttermSimulationServiceTests(unittest.TestCase):
    def test_precomputed_base_replays_can_be_reused_without_recomputing_strategy_rows(self) -> None:
        replay = ReplayResult(
            code="SIM001",
            name="Simulation One",
            rows=[
                _row("20250101", 100.0, signal_state="NEUTRAL", setup="none", total_score=40.0, group_key="semiconductor"),
                _row("20250102", 110.0, signal_state="BULLISH_CANDIDATE", setup="breakout", total_score=70.0, group_key="semiconductor"),
                _row("20250103", 112.0, signal_state="BULLISH_CANDIDATE", setup="breakout", total_score=71.0, group_key="semiconductor"),
                _row("20250104", 115.0, signal_state="NEUTRAL", setup="none", total_score=30.0, group_key="semiconductor"),
            ],
        )

        with patch("domains.recommendation.simulation_service.replay_dataframe", return_value=replay):
            base_payload = build_shortterm_simulation_base(
                snapshot_rows=[
                    {
                        "code": "SIM001",
                        "name": "Simulation One",
                        "group_key": "semiconductor",
                        "signal_state": "BULLISH_CANDIDATE",
                        "rs_score": 72.0,
                    }
                ],
                load_daily_df=lambda code: _df(),
                max_window="1y",
            )

        with patch("domains.recommendation.simulation_service.replay_dataframe", side_effect=AssertionError("replay should not rerun")):
            summary = summarize_shortterm_simulation_base(
                base_payload,
                window="3m",
                industry="all",
                top_n=5,
            )

        self.assertEqual(summary["coverage"]["completed_trades"], 1)
        self.assertEqual(summary["trade_rows"][0]["entry_date"], "20250102")
        self.assertEqual(summary["trade_rows"][0]["exit_date"], "20250104")

    def test_build_shortterm_simulation_summary_returns_recommendation_models_and_trade_rows(self) -> None:
        replay = ReplayResult(
            code="SIM001",
            name="Simulation One",
            rows=[
                _row("20250101", 100.0, signal_state="NEUTRAL", setup="none", total_score=40.0, group_key="semiconductor"),
                _row(
                    "20250102",
                    110.0,
                    signal_state="BULLISH_CANDIDATE",
                    setup="breakout",
                    total_score=70.0,
                    group_key="semiconductor",
                    target_1=118.0,
                    stop_loss=102.0,
                ),
                _row(
                    "20250103",
                    116.0,
                    signal_state="BULLISH_CANDIDATE",
                    setup="breakout",
                    total_score=71.0,
                    group_key="semiconductor",
                    high=119.0,
                    target_1=118.0,
                    stop_loss=102.0,
                ),
                _row("20250104", 115.0, signal_state="NEUTRAL", setup="none", total_score=38.0, group_key="semiconductor"),
                _row(
                    "20250105",
                    130.0,
                    signal_state="BULLISH_CANDIDATE",
                    setup="pullback",
                    total_score=72.0,
                    group_key="semiconductor",
                    target_1=145.0,
                    stop_loss=121.0,
                ),
                _row(
                    "20250106",
                    140.0,
                    signal_state="BULLISH_CANDIDATE",
                    setup="pullback",
                    total_score=73.0,
                    group_key="semiconductor",
                    target_1=145.0,
                    stop_loss=121.0,
                ),
                _row("20250107", 135.0, signal_state="NEUTRAL", setup="none", total_score=45.0, group_key="semiconductor"),
            ],
        )

        with patch("domains.recommendation.simulation_service.replay_dataframe", return_value=replay):
            summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {
                        "code": "SIM001",
                        "name": "Simulation One",
                        "group_key": "semiconductor",
                        "signal_state": "BULLISH_CANDIDATE",
                        "rs_score": 72.0,
                    }
                ],
                load_daily_df=lambda code: _df(),
                window="1y",
                industry="all",
                top_n=5,
            )

        self.assertEqual(summary["filters"]["window"], "1y")
        self.assertEqual(summary["filters"]["top_n"], 5)
        self.assertEqual(summary["coverage"]["recommendation_episodes"], 2)
        self.assertEqual(summary["coverage"]["completed_trades"], 2)
        self.assertIn("recommendation_lifecycle", summary["models"])
        self.assertIn("recommendation_plan_guard", summary["models"])
        self.assertEqual(len(summary["trade_rows"]), 2)

        lifecycle = summary["models"]["recommendation_lifecycle"]
        guard = summary["models"]["recommendation_plan_guard"]

        self.assertEqual(lifecycle["trade_count"], 2)
        self.assertEqual(guard["trade_count"], 2)
        self.assertGreater(lifecycle["cumulative_return_pct"], 0.0)
        self.assertNotEqual(guard["average_trade_return_pct"], lifecycle["average_trade_return_pct"])
        self.assertEqual(guard["trade_rows"][0]["exit_reason"], "target_1")
        self.assertEqual(guard["trade_rows"][0]["exit_date"], "20250103")
        self.assertEqual(summary["trade_rows"][0]["model"], "recommendation_lifecycle")
        self.assertEqual(summary["trade_rows"][0]["entry_date"], "20250102")
        self.assertEqual(summary["trade_rows"][1]["entry_date"], "20250105")

    def test_top_n_limit_blocks_lower_ranked_same_day_entries(self) -> None:
        replay_by_code = {
            "SIM001": ReplayResult(
                code="SIM001",
                name="Alpha",
                rows=[
                    _row("20250101", 100.0, signal_state="BULLISH_CANDIDATE", setup="breakout", total_score=81.0, group_key="semiconductor"),
                    _row("20250102", 104.0, signal_state="NEUTRAL", setup="none", total_score=30.0, group_key="semiconductor"),
                ],
            ),
            "SIM002": ReplayResult(
                code="SIM002",
                name="Beta",
                rows=[
                    _row("20250101", 200.0, signal_state="BULLISH_CANDIDATE", setup="pullback", total_score=77.0, group_key="semiconductor"),
                    _row("20250102", 210.0, signal_state="NEUTRAL", setup="none", total_score=30.0, group_key="semiconductor"),
                ],
            ),
            "SIM003": ReplayResult(
                code="SIM003",
                name="Gamma",
                rows=[
                    _row("20250101", 300.0, signal_state="BULLISH_CANDIDATE", setup="rebound", total_score=65.0, group_key="semiconductor"),
                    _row("20250102", 315.0, signal_state="NEUTRAL", setup="none", total_score=30.0, group_key="semiconductor"),
                ],
            ),
        }

        with patch(
            "domains.recommendation.simulation_service.replay_dataframe",
            side_effect=lambda df, code, name, group_key, rs_score: replay_by_code[code],
        ):
            summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {"code": "SIM001", "name": "Alpha", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"},
                    {"code": "SIM002", "name": "Beta", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"},
                    {"code": "SIM003", "name": "Gamma", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"},
                ],
                load_daily_df=lambda code: _df(),
                window="3m",
                industry="all",
                top_n=2,
            )

        self.assertEqual(summary["coverage"]["completed_trades"], 2)
        traded_codes = {row["code"] for row in summary["trade_rows"]}
        self.assertEqual(traded_codes, {"SIM001", "SIM002"})

    def test_industry_filter_uses_entry_group_key_and_supports_reentry(self) -> None:
        replay_by_code = {
            "SIM001": ReplayResult(
                code="SIM001",
                name="Alpha",
                rows=[
                    _row("20250101", 100.0, signal_state="BULLISH_CANDIDATE", setup="breakout", total_score=75.0, group_key="semiconductor"),
                    _row("20250102", 101.0, signal_state="NEUTRAL", setup="none", total_score=20.0, group_key="semiconductor"),
                    _row("20250103", 102.0, signal_state="BULLISH_CANDIDATE", setup="breakout", total_score=76.0, group_key="semiconductor"),
                    _row("20250104", 103.0, signal_state="NEUTRAL", setup="none", total_score=20.0, group_key="semiconductor"),
                ],
            ),
            "SIM002": ReplayResult(
                code="SIM002",
                name="Beta",
                rows=[
                    _row("20250101", 200.0, signal_state="BULLISH_CANDIDATE", setup="pullback", total_score=74.0, group_key="software"),
                    _row("20250102", 201.0, signal_state="NEUTRAL", setup="none", total_score=20.0, group_key="software"),
                ],
            ),
        }

        with patch(
            "domains.recommendation.simulation_service.replay_dataframe",
            side_effect=lambda df, code, name, group_key, rs_score: replay_by_code[code],
        ):
            summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {"code": "SIM001", "name": "Alpha", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"},
                    {"code": "SIM002", "name": "Beta", "group_key": "software", "signal_state": "BULLISH_CANDIDATE"},
                ],
                load_daily_df=lambda code: _df(),
                window="6m",
                industry="semiconductor",
                top_n=5,
            )

        self.assertEqual(summary["coverage"]["recommendation_episodes"], 2)
        self.assertEqual(summary["coverage"]["completed_trades"], 2)
        self.assertTrue(all(row["group_key"] == "semiconductor" for row in summary["trade_rows"]))

    def test_exact_date_range_limits_trades_to_selected_window(self) -> None:
        replay = ReplayResult(
            code="SIM001",
            name="Simulation One",
            rows=[
                _row("20250101", 100.0, signal_state="BULLISH_CANDIDATE", setup="breakout", total_score=70.0, group_key="semiconductor"),
                _row("20250102", 101.0, signal_state="BULLISH_CANDIDATE", setup="breakout", total_score=71.0, group_key="semiconductor"),
                _row("20250103", 102.0, signal_state="NEUTRAL", setup="none", total_score=40.0, group_key="semiconductor"),
                _row("20250104", 103.0, signal_state="BULLISH_CANDIDATE", setup="pullback", total_score=72.0, group_key="semiconductor"),
                _row("20250105", 104.0, signal_state="NEUTRAL", setup="none", total_score=41.0, group_key="semiconductor"),
            ],
        )

        with patch("domains.recommendation.simulation_service.replay_dataframe", return_value=replay):
            summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {"code": "SIM001", "name": "Simulation One", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"}
                ],
                load_daily_df=lambda code: _df(),
                window="1y",
                industry="all",
                top_n=5,
                start_date="20250103",
                end_date="20250105",
            )

        self.assertEqual(summary["filters"]["start_date"], "20250103")
        self.assertEqual(summary["filters"]["end_date"], "20250105")
        self.assertEqual(summary["coverage"]["completed_trades"], 1)
        self.assertEqual(summary["trade_rows"][0]["entry_date"], "20250104")

    def test_custom_score_weights_change_same_day_top_n_selection(self) -> None:
        replay_by_code = {
            "SIM001": ReplayResult(
                code="SIM001",
                name="RS Leader",
                rows=[
                    _row(
                        "20250101",
                        100.0,
                        signal_state="BULLISH_CANDIDATE",
                        setup="breakout",
                        total_score=70.0,
                        group_key="semiconductor",
                        rs_score=90.0,
                        pattern_score=40.0,
                        quality_score=40.0,
                    ),
                    _row("20250102", 101.0, signal_state="NEUTRAL", setup="none", total_score=30.0, group_key="semiconductor"),
                ],
            ),
            "SIM002": ReplayResult(
                code="SIM002",
                name="Chart Leader",
                rows=[
                    _row(
                        "20250101",
                        100.0,
                        signal_state="BULLISH_CANDIDATE",
                        setup="breakout",
                        total_score=70.0,
                        group_key="semiconductor",
                        rs_score=45.0,
                        pattern_score=92.0,
                        quality_score=45.0,
                    ),
                    _row("20250102", 101.0, signal_state="NEUTRAL", setup="none", total_score=30.0, group_key="semiconductor"),
                ],
            ),
        }

        with patch(
            "domains.recommendation.simulation_service.replay_dataframe",
            side_effect=lambda df, code, name, group_key, rs_score: replay_by_code[code],
        ):
            default_summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {"code": "SIM001", "name": "RS Leader", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"},
                    {"code": "SIM002", "name": "Chart Leader", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"},
                ],
                load_daily_df=lambda code: _df(),
                window="3m",
                industry="all",
                top_n=1,
            )
            chart_focus_summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {"code": "SIM001", "name": "RS Leader", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"},
                    {"code": "SIM002", "name": "Chart Leader", "group_key": "semiconductor", "signal_state": "BULLISH_CANDIDATE"},
                ],
                load_daily_df=lambda code: _df(),
                window="3m",
                industry="all",
                top_n=1,
                score_preset="chart_focus",
            )

        self.assertEqual(default_summary["trade_rows"][0]["code"], "SIM001")
        self.assertEqual(chart_focus_summary["trade_rows"][0]["code"], "SIM002")


if __name__ == "__main__":
    unittest.main()
