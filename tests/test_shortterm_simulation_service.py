from __future__ import annotations

from copy import deepcopy
import sys
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.recommendation.simulation_service import (
    _SymbolMeta,
    _point_in_time_rs_scores,
    _slice_daily_history,
    build_shortterm_simulation_base,
    build_shortterm_simulation_summary,
    summarize_shortterm_simulation_base,
)
from domains.rs.daily_lead_lag_score import compute_daily_lead_lag_groups as compute_rs_groups
from shared.models import SymbolMeta
from shared.testing.strategy_replay import ReplayResult, ReplayRow, replay_dataframe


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


def _price_history(closes: list[float]) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=len(closes))
    return pd.DataFrame(
        {
            "date": [value.strftime("%Y%m%d") for value in dates],
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [100_000 + index * 100 for index in range(len(closes))],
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
    open_price: float | None = None,
    high: float | None = None,
    low: float | None = None,
    target_1: float | None = None,
    stop_loss: float | None = None,
    rs_score: float = 60.0,
    rs_gap: float | None = None,
    similarity: float | None = None,
    pattern_score: float = 60.0,
    quality_score: float = 50.0,
    gap20: float | None = 1.5,
    gap60: float | None = 2.0,
    atr: float | None = 1.0,
    vol_ratio: float | None = 1.2,
) -> ReplayRow:
    from tests.chart_factor_fixtures import factor_fields
    return ReplayRow(
        **factor_fields(pattern_score, pattern_score, as_of=date),
        lead_lag_score=rs_score,
        lead_lag_status="waiting",
        date=date,
        close=close,
        open=open_price if open_price is not None else close,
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
        rs_gap=rs_gap,
        similarity=similarity,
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
    def test_one_month_replay_keeps_120_session_ma_warmup(self) -> None:
        history = _price_history([100.0 + index for index in range(500)])

        sliced = _slice_daily_history(history, bars=21)

        self.assertGreaterEqual(len(sliced), 21 + 120)

    def test_default_window_is_recent_one_month(self) -> None:
        replay = ReplayResult(
            code="SIM001",
            name="Simulation One",
            rows=[
                _row(
                    "20250101",
                    100.0,
                    signal_state="NEUTRAL",
                    setup="none",
                    total_score=30.0,
                    group_key="semiconductor",
                )
            ],
        )
        with patch("domains.recommendation.simulation_service.replay_dataframe", return_value=replay):
            summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {
                        "code": "SIM001",
                        "name": "Simulation One",
                        "group_key": "semiconductor",
                        "signal_state": "NEUTRAL",
                        "rs_score": 10.0,
                    }
                ],
                load_daily_df=lambda code: _df(),
            )

        self.assertEqual(summary["filters"]["window"], "1m")

    def test_point_in_time_rs_matches_production_rs_for_the_same_date(self) -> None:
        alpha = _price_history([100.0 + index * 0.4 for index in range(100)])
        beta = _price_history([100.0 + index * 0.25 + (index % 5) * 0.1 for index in range(100)])
        frames = {"SIM001": alpha, "SIM002": beta}
        metas = {
            "SIM001": _SymbolMeta("SIM001", "Alpha", "semiconductor", 99.0, "industry:반도체 제조업"),
            "SIM002": _SymbolMeta("SIM002", "Beta", "semiconductor", 1.0, "industry:반도체 제조업"),
        }
        target_date = str(alpha.iloc[-1]["date"])

        history = _point_in_time_rs_scores(daily_frames=frames, symbol_meta=metas)
        production = compute_rs_groups(
            price_map=frames,
            meta_map={
                code: SymbolMeta(code=code, name=meta.name, industry="반도체 제조업", group_key=meta.group_key)
                for code, meta in metas.items()
            },
        )
        production_scores = {
            item.code: item.total_score
            for group in production
            for item in group.items
        }

        self.assertEqual(history["SIM001"][target_date], production_scores["SIM001"])
        self.assertEqual(history["SIM002"][target_date], production_scores["SIM002"])

    def test_point_in_time_rs_constant_returns_do_not_emit_runtime_warnings(self) -> None:
        alpha = _price_history([100.0] * 150)
        beta = _price_history([200.0] * 150)
        metas = {
            "SIM001": _SymbolMeta("SIM001", "Alpha", "semiconductor", 60.0),
            "SIM002": _SymbolMeta("SIM002", "Beta", "semiconductor", 60.0),
        }

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            _point_in_time_rs_scores(
                daily_frames={"SIM001": alpha, "SIM002": beta},
                symbol_meta=metas,
            )

        runtime_warnings = [item for item in caught if issubclass(item.category, RuntimeWarning)]
        self.assertEqual(runtime_warnings, [])

    def test_future_listing_does_not_change_past_rs(self) -> None:
        alpha = _price_history([100.0 + index * 0.4 for index in range(100)])
        beta = _price_history([100.0 + index * 0.2 for index in range(100)])
        future = _price_history([200.0 + index for index in range(30)])
        future["date"] = pd.bdate_range("2025-01-01", periods=len(future)).strftime("%Y%m%d")
        target_date = str(alpha.iloc[-1]["date"])
        base_meta = {
            "SIM001": _SymbolMeta("SIM001", "Alpha", "semiconductor", 60.0),
            "SIM002": _SymbolMeta("SIM002", "Beta", "semiconductor", 60.0),
        }
        extended_meta = {
            **base_meta,
            "SIM003": _SymbolMeta("SIM003", "Future", "semiconductor", 60.0),
        }

        before = _point_in_time_rs_scores(
            daily_frames={"SIM001": alpha, "SIM002": beta},
            symbol_meta=base_meta,
        )
        after = _point_in_time_rs_scores(
            daily_frames={"SIM001": alpha, "SIM002": beta, "SIM003": future},
            symbol_meta=extended_meta,
        )

        self.assertEqual(before["SIM001"][target_date], after["SIM001"][target_date])
        self.assertEqual(before["SIM002"][target_date], after["SIM002"][target_date])

    def test_missing_point_in_time_rs_never_falls_back_to_latest_snapshot_score(self) -> None:
        replay = replay_dataframe(
            df=_price_history([100.0 + index for index in range(80)]),
            code="SIM001",
            name="Alpha",
            group_key="semiconductor",
            rs_score=99.0,
            rs_scores_by_date={},
        )
        self.assertTrue(replay.rows)
        self.assertTrue(all(row.rs_score == 0.0 for row in replay.rows))

    def test_current_non_bullish_symbol_is_still_replayed_and_can_win_on_a_historical_date(self) -> None:
        replay_by_code = {
            "SIM001": ReplayResult(
                code="SIM001",
                name="Current Bullish",
                rows=[
                    _row(
                        "20250101",
                        100.0,
                        signal_state="BULLISH_CANDIDATE",
                        setup="breakout",
                        total_score=65.0,
                        group_key="semiconductor",
                        rs_score=20.0,
                        pattern_score=40.0,
                        quality_score=40.0,
                    ),
                    _row(
                        "20250102",
                        101.0,
                        signal_state="NEUTRAL",
                        setup="none",
                        total_score=30.0,
                        group_key="semiconductor",
                    ),
                ],
            ),
            "SIM002": ReplayResult(
                code="SIM002",
                name="Current Neutral",
                rows=[
                    _row(
                        "20250101",
                        200.0,
                        signal_state="BULLISH_CANDIDATE",
                        setup="pullback",
                        total_score=85.0,
                        group_key="semiconductor",
                        rs_score=90.0,
                        pattern_score=80.0,
                        quality_score=80.0,
                    ),
                    _row(
                        "20250102",
                        202.0,
                        signal_state="NEUTRAL",
                        setup="none",
                        total_score=30.0,
                        group_key="semiconductor",
                    ),
                ],
            ),
        }

        with patch(
            "domains.recommendation.simulation_service.replay_dataframe",
            side_effect=lambda *args, **kwargs: replay_by_code[str(kwargs.get("code") or args[1])],
        ):
            summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {
                        "code": "SIM001",
                        "name": "Current Bullish",
                        "group_key": "semiconductor",
                        "signal_state": "BULLISH_CANDIDATE",
                        "rs_score": 90.0,
                    },
                    {
                        "code": "SIM002",
                        "name": "Current Neutral",
                        "group_key": "semiconductor",
                        "signal_state": "NEUTRAL",
                        "rs_score": 10.0,
                    },
                ],
                load_daily_df=lambda code: _df(),
                window="3m",
                industry="all",
                top_n=1,
            )

        self.assertEqual(summary["coverage"]["source_symbols"], 2)
        self.assertEqual(summary["coverage"]["simulated_symbols"], 2)
        self.assertEqual(summary["coverage"]["excluded_symbols"], 0)
        self.assertEqual(summary["trade_rows"][0]["code"], "SIM002")

    def test_replay_rs_ranking_uses_each_historical_date_not_current_snapshot_rs(self) -> None:
        alpha_closes = [
            100.0 + index * 0.5 if index < 140 else 170.0 - (index - 139) * 0.5
            for index in range(180)
        ]
        beta_closes = [
            170.0 - index * 0.5 if index < 140 else 100.0 + (index - 139) * 0.5
            for index in range(180)
        ]
        daily_by_code = {
            "SIM001": _price_history(alpha_closes),
            "SIM002": _price_history(beta_closes),
        }

        base_payload = build_shortterm_simulation_base(
            snapshot_rows=[
                {
                    "code": "SIM001",
                    "name": "Historical Early Leader",
                    "group_key": "semiconductor",
                    "signal_state": "BULLISH_CANDIDATE",
                    "rs_score": 5.0,
                },
                {
                    "code": "SIM002",
                    "name": "Historical Late Leader",
                    "group_key": "semiconductor",
                    "signal_state": "BULLISH_CANDIDATE",
                    "rs_score": 95.0,
                },
            ],
            load_daily_df=lambda code: daily_by_code[code],
            max_window="3m",
        )

        replay_by_code = {
            replay["code"]: {row["date"]: row["rs_score"] for row in replay["rows"]}
            for replay in base_payload["replays"]
        }
        shared_dates = sorted(set(replay_by_code["SIM001"]) & set(replay_by_code["SIM002"]))

        self.assertNotEqual(replay_by_code["SIM001"][shared_dates[0]], 5.0)
        self.assertNotEqual(replay_by_code["SIM002"][shared_dates[0]], 95.0)
        # Product group labels are not statistical peer evidence. Without an
        # official industry, these symbols cannot manufacture a relationship.
        self.assertEqual({replay_by_code["SIM001"][date] for date in shared_dates}, {0.0})
        self.assertEqual({replay_by_code["SIM002"][date] for date in shared_dates}, {0.0})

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

        self.assertEqual(len(base_payload["base_id"]), 64)
        self.assertEqual(base_payload["meta"]["membership_mode"], "current_core_replayed")
        self.assertEqual(base_payload["meta"]["execution_price_basis"], "next_session_open")

        with patch("domains.recommendation.simulation_service.replay_dataframe", side_effect=AssertionError("replay should not rerun")):
            summary = summarize_shortterm_simulation_base(
                base_payload,
                window="3m",
                industry="all",
                top_n=5,
            )

        self.assertEqual(summary["coverage"]["completed_trades"], 1)
        self.assertEqual(summary["trade_rows"][0]["signal_date"], "20250102")
        self.assertEqual(summary["trade_rows"][0]["entry_date"], "20250103")
        self.assertEqual(summary["trade_rows"][0]["exit_date"], "20250104")

    def test_equity_curve_uses_next_open_entry_and_exit_prices(self) -> None:
        replay = ReplayResult(
            code="SIM001",
            name="Simulation One",
            rows=[
                _row(
                    "20250101",
                    100.0,
                    signal_state="BULLISH_CANDIDATE",
                    setup="breakout",
                    total_score=70.0,
                    group_key="semiconductor",
                ),
                _row(
                    "20250102",
                    110.0,
                    open_price=100.0,
                    signal_state="NEUTRAL",
                    setup="none",
                    total_score=30.0,
                    group_key="semiconductor",
                ),
                _row(
                    "20250103",
                    121.0,
                    open_price=121.0,
                    signal_state="NEUTRAL",
                    setup="none",
                    total_score=30.0,
                    group_key="semiconductor",
                ),
            ],
        )
        with patch("domains.recommendation.simulation_service.replay_dataframe", return_value=replay):
            summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {
                        "code": "SIM001",
                        "name": "Simulation One",
                        "group_key": "semiconductor",
                        "signal_state": "NEUTRAL",
                        "rs_score": 10.0,
                    }
                ],
                load_daily_df=lambda code: _df(),
                window="3m",
                industry="all",
                top_n=5,
            )

        lifecycle = summary["models"]["recommendation_lifecycle"]
        self.assertEqual(lifecycle["trade_rows"][0]["entry_price"], 100.0)
        self.assertEqual(lifecycle["trade_rows"][0]["exit_price"], 121.0)
        self.assertEqual(lifecycle["trade_rows"][0]["return_pct"], 21.0)
        self.assertEqual(lifecycle["cumulative_return_pct"], 21.0)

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
        self.assertEqual(summary["trade_rows"][0]["signal_date"], "20250102")
        self.assertEqual(summary["trade_rows"][0]["entry_date"], "20250103")
        self.assertEqual(summary["trade_rows"][1]["signal_date"], "20250105")
        self.assertEqual(summary["trade_rows"][1]["entry_date"], "20250106")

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
            side_effect=lambda df, code, name, group_key, rs_score, **kwargs: replay_by_code[code],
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
            side_effect=lambda df, code, name, group_key, rs_score, **kwargs: replay_by_code[code],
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
        self.assertEqual(summary["trade_rows"][0]["signal_date"], "20250104")
        self.assertEqual(summary["trade_rows"][0]["entry_date"], "20250105")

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
                        rs_score=95.0,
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
            side_effect=lambda df, code, name, group_key, rs_score, **kwargs: replay_by_code[code],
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

    def test_legacy_rs_internal_weights_cannot_change_daily_role_score(self) -> None:
        replay_by_code = {
            "SIM001": ReplayResult(
                code="SIM001",
                name="Gap Candidate",
                rows=[
                    _row(
                        "20250101", 100.0,
                        signal_state="BULLISH_CANDIDATE", setup="breakout",
                        total_score=60.0, group_key="semiconductor",
                        rs_score=1.0, rs_gap=None, similarity=None,
                        pattern_score=60.0, quality_score=60.0,
                    ),
                    _row(
                        "20250102", 101.0, signal_state="NEUTRAL",
                        setup="none", total_score=30.0, group_key="semiconductor",
                    ),
                ],
            ),
            "SIM002": ReplayResult(
                code="SIM002",
                name="Similarity Candidate",
                rows=[
                    _row(
                        "20250101", 100.0,
                        signal_state="BULLISH_CANDIDATE", setup="breakout",
                        total_score=60.0, group_key="semiconductor",
                        rs_score=99.0, rs_gap=None, similarity=None,
                        pattern_score=60.0, quality_score=60.0,
                    ),
                    _row(
                        "20250102", 101.0, signal_state="NEUTRAL",
                        setup="none", total_score=30.0, group_key="semiconductor",
                    ),
                ],
            ),
        }
        with patch(
            "domains.recommendation.simulation_service.replay_dataframe",
            side_effect=lambda df, code, name, group_key, rs_score, **kwargs: replay_by_code[code],
        ):
            base = build_shortterm_simulation_base(
                snapshot_rows=[
                    {"code": "SIM001", "name": "Gap Candidate", "group_key": "semiconductor"},
                    {"code": "SIM002", "name": "Similarity Candidate", "group_key": "semiconductor"},
                ],
                load_daily_df=lambda code: _df(),
                max_window="3m",
            )
        baseline = summarize_shortterm_simulation_base(
            base, window="3m", top_n=1, min_total_score=50.0,
            score_preset="custom",
            score_weights={"rs": 100.0, "chart": 0.0, "quality": 0.0},
        )
        similarity_focus = summarize_shortterm_simulation_base(
            base, window="3m", top_n=1, min_total_score=50.0,
            score_preset="custom",
            score_weights={"rs": 100.0, "chart": 0.0, "quality": 0.0},
            rs_score_parameters={
                "gap_weight": 10.0, "similarity_weight": 90.0, "score_max": 100.0,
            },
        )

        first_rows = {item["code"]: item["rows"][0] for item in base["replays"]}
        self.assertEqual(base["schema_version"], 5)
        self.assertIsNone(first_rows["SIM001"]["rs_gap"])
        self.assertIsNone(first_rows["SIM002"]["similarity"])
        self.assertEqual(baseline["trade_rows"][0]["code"], "SIM002")
        self.assertEqual(similarity_focus["trade_rows"][0]["code"], "SIM002")
        self.assertEqual(
            similarity_focus["filters"]["rs_score_parameters"],
            {"gap_weight": 10.0, "similarity_weight": 90.0, "score_max": 100.0},
        )

    def test_min_total_score_can_be_varied_without_changing_score_weights(self) -> None:
        replay = ReplayResult(
            code="SIM001",
            name="Threshold Candidate",
            rows=[
                _row(
                    "20250101",
                    100.0,
                    signal_state="BULLISH_CANDIDATE",
                    setup="pullback",
                    total_score=54.0,
                    group_key="semiconductor",
                    rs_score=54.0,
                    pattern_score=54.0,
                    quality_score=54.0,
                ),
                _row(
                    "20250102",
                    102.0,
                    signal_state="NEUTRAL",
                    setup="none",
                    total_score=30.0,
                    group_key="semiconductor",
                ),
            ],
        )

        with patch("domains.recommendation.simulation_service.replay_dataframe", return_value=replay):
            default_summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {
                        "code": "SIM001",
                        "name": "Threshold Candidate",
                        "group_key": "semiconductor",
                        "signal_state": "BULLISH_CANDIDATE",
                    }
                ],
                load_daily_df=lambda code: _df(),
                window="3m",
                industry="all",
                top_n=5,
            )
            relaxed_summary = build_shortterm_simulation_summary(
                snapshot_rows=[
                    {
                        "code": "SIM001",
                        "name": "Threshold Candidate",
                        "group_key": "semiconductor",
                        "signal_state": "BULLISH_CANDIDATE",
                    }
                ],
                load_daily_df=lambda code: _df(),
                window="3m",
                industry="all",
                top_n=5,
                min_total_score=53.0,
            )

        self.assertEqual(default_summary["filters"]["min_total_score"], 55.0)
        self.assertEqual(default_summary["coverage"]["completed_trades"], 0)
        self.assertEqual(relaxed_summary["filters"]["min_total_score"], 53.0)
        self.assertEqual(relaxed_summary["coverage"]["completed_trades"], 1)

    def test_anomaly_history_is_scored_before_same_day_ranking(self) -> None:
        replay_by_code = {
            code: ReplayResult(
                code=code,
                name=code,
                rows=[
                    _row(
                        "20250101",
                        100.0,
                        signal_state="BULLISH_CANDIDATE",
                        setup="breakout",
                        total_score=60.0,
                        group_key="semiconductor",
                        rs_score=60.0,
                        pattern_score=60.0,
                        quality_score=60.0,
                    ),
                    _row(
                        "20250102",
                        101.0,
                        signal_state="NEUTRAL",
                        setup="none",
                        total_score=30.0,
                        group_key="semiconductor",
                    ),
                ],
            )
            for code in ("SIM001", "SIM002")
        }
        anomaly_history = {
            "SIM001": [
                {
                    "date": "2025-01-01",
                    "short_trade_ratio": 40.0,
                    "short_trade_ratio_5d": None,
                    "short_trade_ratio_20d": None,
                    "loan_change_5d_pct": None,
                    "availability_status": "derived_unverified",
                }
            ]
        }

        with patch(
            "domains.recommendation.simulation_service.replay_dataframe",
            side_effect=lambda df, code, name, group_key, rs_score, **kwargs: replay_by_code[code],
        ):
            base = build_shortterm_simulation_base(
                snapshot_rows=[
                    {"code": "SIM001", "name": "Risky", "group_key": "semiconductor"},
                    {"code": "SIM002", "name": "Control", "group_key": "semiconductor"},
                ],
                load_daily_df=lambda code: _df(),
                max_window="3m",
                anomaly_history_by_code=anomaly_history,
            )
            summary = summarize_shortterm_simulation_base(
                base,
                window="3m",
                industry="all",
                top_n=1,
            )
            custom_summary = summarize_shortterm_simulation_base(
                base,
                window="3m",
                industry="all",
                top_n=1,
                anomaly_score_parameters={
                    "short_window_weights": {"short_today": 60.0, "short_5d": 20.0, "short_20d": 20.0},
                    "composite_weights": {"short_flow": 90.0, "loan_balance": 10.0},
                    "short_ratio_risk_start_pct": 8.0,
                    "short_ratio_risk_full_pct": 32.0,
                    "loan_change_risk_start_pct": 8.0,
                    "loan_change_risk_full_pct": 40.0,
                    "loan_requires_short_confirmation": True,
                    "net_short_balance_enabled": False,
                },
            )

        self.assertEqual(base["schema_version"], 5)
        self.assertEqual(base["meta"]["anomaly_history_mode"], "derived_unverified_scored")
        self.assertEqual(summary["trade_rows"][0]["code"], "SIM002")
        self.assertEqual(
            summary["methodology"]["anomaly_history_mode"],
            "derived_unverified_scored",
        )
        self.assertEqual(summary["filters"]["anomaly_risk_weights"], {"max_penalty": 10.0})
        self.assertEqual(
            custom_summary["filters"]["anomaly_score_parameters"]["short_window_weights"],
            {"short_today": 60.0, "short_5d": 20.0, "short_20d": 20.0},
        )
        self.assertEqual(
            custom_summary["filters"]["anomaly_score_parameters"]["short_ratio_risk_full_pct"],
            32.0,
        )

    def test_v3_short_value_history_survives_base_and_changes_replay_penalty(self) -> None:
        replay = ReplayResult(
            code="SIM001",
            name="Value Evidence Candidate",
            rows=[
                _row(
                    "20250101",
                    100.0,
                    signal_state="BULLISH_CANDIDATE",
                    setup="breakout",
                    total_score=60.0,
                    group_key="semiconductor",
                    rs_score=60.0,
                    pattern_score=60.0,
                    quality_score=60.0,
                ),
                _row(
                    "20250102",
                    101.0,
                    signal_state="NEUTRAL",
                    setup="none",
                    total_score=30.0,
                    group_key="semiconductor",
                ),
            ],
        )
        anomaly_history = {
            "SIM001": [
                {
                    "date": "2025-01-01",
                    "short_trade_ratio": 0.0,
                    "short_trade_ratio_5d": 0.0,
                    "short_trade_ratio_20d": 0.0,
                    "short_trade_value_ratio": 40.0,
                    "short_trade_value_40d_multiple": 6.0,
                    "loan_change_5d_pct": None,
                    "availability_status": "derived_unverified",
                }
            ]
        }

        with patch("domains.recommendation.simulation_service.replay_dataframe", return_value=replay):
            base = build_shortterm_simulation_base(
                snapshot_rows=[
                    {
                        "code": "SIM001",
                        "name": "Value Evidence Candidate",
                        "group_key": "semiconductor",
                    }
                ],
                load_daily_df=lambda code: _df(),
                max_window="3m",
                anomaly_history_by_code=anomaly_history,
                anomaly_scoring_version="short-value-loan-composite-risk-v3",
            )

        history_row = base["anomaly_history"][0]["rows"][0]
        self.assertEqual(history_row["short_trade_value_ratio"], 40.0)
        self.assertEqual(history_row["short_trade_value_40d_multiple"], 6.0)
        v3_summary = summarize_shortterm_simulation_base(
            base,
            window="3m",
            top_n=1,
            min_total_score=0.0,
        )
        legacy_base = deepcopy(base)
        legacy_base["meta"]["anomaly_scoring_version"] = "short-loan-composite-risk-v2"
        legacy_summary = summarize_shortterm_simulation_base(
            legacy_base,
            window="3m",
            top_n=1,
            min_total_score=0.0,
        )

        self.assertTrue(v3_summary["trade_rows"])
        self.assertLess(
            v3_summary["trade_rows"][0]["entry_score"],
            legacy_summary["trade_rows"][0]["entry_score"],
        )


if __name__ == "__main__":
    unittest.main()
