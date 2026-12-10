from __future__ import annotations

import json
import pickle
from datetime import date, timedelta
from pathlib import Path

from domains.rs.daily_lead_lag_score import DAILY_LEAD_LAG_SCORE_VERSION
from domains.strategy_parameters.evidence_adapters import (
    build_longterm_point_in_time_evidence,
    load_longterm_point_in_time_observations,
    load_shortterm_public_base_observations,
    resolve_shortterm_public_base_sessions,
)


class _Column:
    def __init__(self, values: list[object]) -> None:
        self._values = values

    def tolist(self) -> list[object]:
        return list(self._values)


class _Frame:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.columns = ["date", "close"]
        self._rows = rows

    def __getitem__(self, key: str) -> _Column:
        return _Column([row[key] for row in self._rows])


def _write_prices(
    directory: Path,
    code: str,
    closes: list[float],
    *,
    start: date = date(2026, 1, 2),
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "date": (start + timedelta(days=index)).isoformat(),
            "close": close,
        }
        for index, close in enumerate(closes)
    ]
    with (directory / f"{code}.pkl").open("wb") as target:
        pickle.dump(_Frame(rows), target)


def _longterm_candidate(**overrides: object) -> dict[str, object]:
    candidate: dict[str, object] = {
        "code": "000001",
        "sector": "semiconductor",
        "price_as_of_date": "2026-01-02",
        "base_close": 100.0,
        "industry_return_3m": 4.0,
        "industry_return_6m": 7.0,
        "industry_return_12m": 10.0,
        "industry_breadth_positive": 60.0,
        "industry_long_ma_above": 55.0,
        "industry_rs_score": 65.0,
        "stock_return_3m": 5.0,
        "stock_return_6m": 8.0,
        "stock_return_12m": 12.0,
        "above_ma120": True,
        "cycle_phase": "early_recovery",
        "stock_rs_score": 62.0,
        "gap20": 2.0,
        "gap60": 4.0,
        "vol_ratio": 1.2,
        "atr": 2.5,
        "has_average_trading_value": True,
        "position_engine_context_ready": True,
        "held": False,
        "holding_sessions": 0,
        "price_exit_confirmed": False,
        "price_trim_confirmed": False,
        "rebalance_due": False,
        "sessions_since_rebalance": 5,
    }
    candidate.update(overrides)
    return candidate


def _longterm_review_log(candidate: dict[str, object]) -> dict[str, object]:
    return {
        "schema_version": 1,
        "reviews": [
            {
                "created_at": "2026-01-02T16:00:00+09:00",
                "snapshot_scanned_at": "2026-01-02T15:45:00+09:00",
                "provenance": {
                    "point_in_time_membership": True,
                    "point_in_time_features": True,
                    "point_in_time_price": True,
                    "lookahead_free": True,
                },
                "outcome_policy": {"benchmark_code": "KOSPI"},
                "candidates": [candidate],
            }
        ],
    }


def test_public_shortterm_base_adapter_uses_next_open_and_intraday_target(
    tmp_path: Path,
) -> None:
    source = tmp_path / "base.json"
    source.write_text(
        json.dumps(
            {
                "meta": {
                    "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
                },
                "replays": [
                    {
                        "code": "000001",
                        "rows": [
                            {
                                "date": "20260102",
                                "close": 100,
                                "trade_side": "long",
                                "rs_score": 70,
                                "rs_gap": None,
                                "similarity": None,
                                "pattern_score": 60,
                                "quality_score": 50,
                                "stop_loss": 95,
                                "target_1": 110,
                            },
                            {
                                "date": "20260105",
                                "open": 102,
                                "high": 111,
                                "low": 96,
                                "close": 105,
                                "trade_side": "avoid",
                            },
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    observations = load_shortterm_public_base_observations(source)

    assert len(observations) == 1
    row = observations[0]
    assert row["session"] == "2026-01-02"
    assert row["code"] == "000001"
    assert row["entry_price"] == 102.0
    assert row["exit_price"] == 110.0
    assert row["exit_reason"] == "target_1"
    assert row["holding_sessions"] == 1
    assert row["risk_reward"] == 1.142857
    assert row["future_return_pct"] == 7.843137
    assert row["fill_contract"] == "next_tradable_open_after_signal"
    assert row["outcome_contract"] == "bounded_stop_target_then_close"
    assert row["same_bar_collision_policy"] == "stop_first"
    assert row["portfolio_lifecycle_replayed"] is False
    assert row["rs_scoring_version"] == DAILY_LEAD_LAG_SCORE_VERSION
    assert row["rs_score"] == 70.0
    assert row["rs_gap"] is None
    assert row["similarity"] is None
    assert row["short_trade_ratio"] is None


def test_public_shortterm_base_adapter_uses_stop_first_on_same_bar_collision(
    tmp_path: Path,
) -> None:
    source = tmp_path / "collision.json"
    source.write_text(
        json.dumps(
            {
                "meta": {
                    "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
                },
                "replays": [
                    {
                        "code": "000002",
                        "rows": [
                            {
                                "date": "20260102",
                                "close": 100,
                                "trade_side": "long",
                                "rs_score": 70,
                                "rs_gap": None,
                                "similarity": None,
                                "pattern_score": 60,
                                "quality_score": 50,
                                "stop_loss": 95,
                                "target_1": 110,
                            },
                            {
                                "date": "20260105",
                                "open": 100,
                                "high": 112,
                                "low": 94,
                                "close": 108,
                            },
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    row = load_shortterm_public_base_observations(source)[0]

    assert row["exit_price"] == 95.0
    assert row["exit_reason"] == "same_bar_collision_stop_first"
    assert row["future_return_pct"] == -5.0


def test_public_shortterm_base_adapter_honors_bounded_holding_window(
    tmp_path: Path,
) -> None:
    source = tmp_path / "holding.json"
    source.write_text(
        json.dumps(
            {
                "meta": {
                    "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
                },
                "replays": [
                    {
                        "code": "000003",
                        "rows": [
                            {
                                "date": "20260102",
                                "close": 100,
                                "trade_side": "long",
                                "rs_score": 70,
                                "rs_gap": None,
                                "similarity": None,
                                "pattern_score": 60,
                                "quality_score": 50,
                                "stop_loss": 95,
                                "target_1": 110,
                            },
                            {
                                "date": "20260105",
                                "open": 101,
                                "high": 106,
                                "low": 99,
                                "close": 104,
                            },
                            {
                                "date": "20260106",
                                "open": 104,
                                "high": 111,
                                "low": 103,
                                "close": 109,
                            },
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    row = load_shortterm_public_base_observations(
        source,
        maximum_holding_sessions=2,
    )[0]

    assert row["entry_price"] == 101.0
    assert row["exit_price"] == 110.0
    assert row["exit_reason"] == "target_1"
    assert row["holding_sessions"] == 2
    assert row["maximum_holding_sessions"] == 2


def test_public_shortterm_base_adapter_limits_observations_to_latest_sessions(
    tmp_path: Path,
) -> None:
    def replay(code: str, final_day: int) -> dict:
        return {
            "code": code,
            "rows": [
                {
                    "date": f"202601{day:02d}",
                    "open": 100 + day,
                    "high": 102 + day,
                    "low": 99 + day,
                    "close": 101 + day,
                    "trade_side": "avoid",
                }
                for day in range(1, final_day + 1)
            ],
        }

    source = tmp_path / "latest-window.json"
    payload = {
        "meta": {
            "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
        },
        "replays": [replay("000001", 5), replay("000002", 4)],
    }
    source.write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    full = load_shortterm_public_base_observations(source)
    selected_sessions = resolve_shortterm_public_base_sessions(
        payload,
        window_sessions=2,
    )
    limited = load_shortterm_public_base_observations(
        source,
        window_sessions=2,
    )

    assert limited == [
        row for row in full if row["session"] in set(selected_sessions)
    ]
    assert {row["session"] for row in limited} == set(selected_sessions[:-1])


def test_public_shortterm_base_adapter_preserves_scalar_score_and_provenance(
    tmp_path: Path,
) -> None:
    rows = []
    for index in range(121):
        close = 100.0 + index * 0.5
        rows.append(
            {
                "date": f"2026{(index // 28) + 1:02d}{(index % 28) + 1:02d}",
                "open": close,
                "high": close + 2,
                "low": close - 2,
                "close": close,
                "trade_side": "long" if index == 119 else "avoid",
                "rs_score": 70,
                "pattern_score": 60,
                "quality_score": 50,
                "rs_gap": None,
                "similarity": None,
                "atr": 1.5,
                "gap20": 2.0,
                "gap60": 4.0,
                "vol_ratio": 1.2,
                "stop_loss": close - 5 if index == 119 else None,
                "target_1": close + 10 if index == 119 else None,
            }
        )
    source = tmp_path / "derived.json"
    source.write_text(
        json.dumps(
            {
                "meta": {
                    "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
                    "anomaly_history_mode": "derived_unverified_scored",
                },
                "replays": [{"code": "000004", "rows": rows}],
                "anomaly_history": [
                    {
                        "code": "000004",
                        "rows": [
                            {
                                "date": rows[119]["date"],
                                "short_trade_ratio": 22,
                                "short_trade_ratio_5d": 20,
                                "short_trade_ratio_20d": 18,
                                "loan_change_5d_pct": 7,
                                "availability_status": "derived_unverified",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    observation = next(
        row
        for row in load_shortterm_public_base_observations(source)
        if row["execution_status"] == "NOW"
    )

    assert observation["pattern_raw_components_derived"] is True
    assert observation["pattern_name"] is not None
    assert observation["ma_status"] in {"BULLISH", "MIXED"}
    assert observation["slope20"] is not None
    assert observation["slope60"] is not None
    assert observation["pullback_from_20d_high_pct"] is not None
    assert observation["rebound_from_20d_low_pct"] is not None
    assert observation["vol_ratio_5_20"] == 1.2
    assert observation["quality_raw_components_available"] is True
    assert observation["rs_score"] == 70.0
    assert observation["rs_gap"] is None
    assert observation["similarity"] is None
    assert observation["rs_raw_components_available"] is False
    assert observation["short_trade_ratio"] == 22
    assert observation["short_trade_ratio_5d"] == 20
    assert observation["short_trade_ratio_20d"] == 18
    assert observation["loan_change_5d_pct"] == 7
    assert observation["anomaly_raw_components_available"] is True
    assert observation["anomaly_raw_components_complete"] is True
    assert observation["anomaly_point_in_time_verified"] is False
    assert observation["anomaly_history_mode"] == "derived_unverified_scored"


def test_longterm_adapter_builds_exact_1m_3m_6m_and_benchmark_outcomes(
    tmp_path: Path,
) -> None:
    cache_dir = tmp_path / "daily"
    _write_prices(cache_dir, "000001", [100.0 + index for index in range(127)])
    _write_prices(cache_dir, "KOSPI", [200.0 + index for index in range(127)])
    source = tmp_path / "reviews.json"
    source.write_text(
        json.dumps(_longterm_review_log(_longterm_candidate())),
        encoding="utf-8",
    )

    artifact = build_longterm_point_in_time_evidence(
        source,
        daily_cache_dir=cache_dir,
    )

    assert artifact["status"] == "ready"
    assert artifact["observation_count"] == 1
    assert artifact["partial_horizon_counts"] == {"1m": 1, "3m": 1, "6m": 1}
    row = artifact["observations"][0]
    assert row["session"] == "2026-01-02"
    assert row["future_return_1m_pct"] == 21.0
    assert row["future_return_3m_pct"] == 63.0
    assert row["future_return_6m_pct"] == 126.0
    assert row["benchmark_return_1m_pct"] == 10.5
    assert row["benchmark_return_3m_pct"] == 31.5
    assert row["benchmark_return_6m_pct"] == 63.0
    assert row["outcome_contract"] == "exact_future_trading_session_close"
    assert row["lookahead_free"] is True
    assert row["held"] is False
    assert row["holding_sessions"] == 0
    assert row["price_exit_confirmed"] is False
    assert row["price_trim_confirmed"] is False
    assert row["rebalance_due"] is False
    assert row["sessions_since_rebalance"] == 5
    assert load_longterm_point_in_time_observations(
        source,
        daily_cache_dir=cache_dir,
    ) == artifact["observations"]

    assert {
        "industry_return_3m",
        "industry_return_6m",
        "industry_return_12m",
        "stock_return_3m",
        "stock_return_6m",
        "stock_return_12m",
        "future_return_1m_pct",
        "future_return_3m_pct",
        "future_return_6m_pct",
        "benchmark_return_1m_pct",
        "benchmark_return_3m_pct",
        "benchmark_return_6m_pct",
    }.issubset(row)


def test_longterm_adapter_never_accepts_unconfirmed_point_in_time_provenance(
    tmp_path: Path,
) -> None:
    cache_dir = tmp_path / "daily"
    _write_prices(cache_dir, "000001", [100.0 + index for index in range(127)])
    _write_prices(cache_dir, "KOSPI", [200.0 + index for index in range(127)])
    payload = _longterm_review_log(_longterm_candidate())
    payload["reviews"][0]["provenance"]["point_in_time_membership"] = False
    source = tmp_path / "reviews.json"
    source.write_text(json.dumps(payload), encoding="utf-8")

    artifact = build_longterm_point_in_time_evidence(
        source,
        daily_cache_dir=cache_dir,
    )

    assert artifact["status"] == "needs_evidence"
    assert artifact["observations"] == []
    blockers = {row["code"] for row in artifact["blockers"]}
    assert "provenance_not_confirmed:point_in_time_membership" in blockers


def test_longterm_adapter_blocks_missing_raw_parameter_input(
    tmp_path: Path,
) -> None:
    cache_dir = tmp_path / "daily"
    _write_prices(cache_dir, "000001", [100.0 + index for index in range(127)])
    _write_prices(cache_dir, "KOSPI", [200.0 + index for index in range(127)])
    source = tmp_path / "reviews.json"
    source.write_text(
        json.dumps(
            _longterm_review_log(
                _longterm_candidate(industry_breadth_positive=None)
            )
        ),
        encoding="utf-8",
    )

    artifact = build_longterm_point_in_time_evidence(
        source,
        daily_cache_dir=cache_dir,
    )

    assert artifact["observations"] == []
    blockers = {row["code"] for row in artifact["blockers"]}
    assert "raw_score_field_missing:industry_breadth_positive" in blockers
    assert "longterm_no_complete_1m_3m_6m_observations" in blockers


def test_longterm_adapter_blocks_missing_position_engine_context_without_defaults(
    tmp_path: Path,
) -> None:
    cache_dir = tmp_path / "daily"
    _write_prices(cache_dir, "000001", [100.0 + index for index in range(127)])
    _write_prices(cache_dir, "KOSPI", [200.0 + index for index in range(127)])
    source = tmp_path / "reviews.json"
    source.write_text(
        json.dumps(
            _longterm_review_log(
                _longterm_candidate(
                    position_engine_context_ready=False,
                    sessions_since_rebalance=None,
                )
            )
        ),
        encoding="utf-8",
    )

    artifact = build_longterm_point_in_time_evidence(
        source,
        daily_cache_dir=cache_dir,
    )

    assert artifact["observations"] == []
    blockers = {row["code"] for row in artifact["blockers"]}
    assert "position_engine_context_not_confirmed" in blockers


def test_longterm_adapter_reports_partial_maturity_without_zero_filling(
    tmp_path: Path,
) -> None:
    cache_dir = tmp_path / "daily"
    _write_prices(cache_dir, "000001", [100.0 + index for index in range(70)])
    _write_prices(cache_dir, "KOSPI", [200.0 + index for index in range(70)])
    source = tmp_path / "reviews.json"
    source.write_text(
        json.dumps(_longterm_review_log(_longterm_candidate())),
        encoding="utf-8",
    )

    artifact = build_longterm_point_in_time_evidence(
        source,
        daily_cache_dir=cache_dir,
    )

    assert artifact["observations"] == []
    assert artifact["partial_horizon_counts"] == {"1m": 1, "3m": 1, "6m": 0}
    blocker_counts = {
        row["code"]: row["count"]
        for row in artifact["blockers"]
    }
    assert blocker_counts[
        "future_horizon_unavailable_or_not_mature:6m"
    ] == 1


def test_longterm_adapter_uses_benchmark_calendar_not_stock_bar_count(
    tmp_path: Path,
) -> None:
    cache_dir = tmp_path / "daily"
    cache_dir.mkdir(parents=True)
    start = date(2026, 1, 2)
    stock_rows = [
        {
            "date": (start + timedelta(days=index)).isoformat(),
            "close": 100.0 + index,
        }
        for index in range(127)
        if index != 21
    ]
    with (cache_dir / "000001.pkl").open("wb") as target:
        pickle.dump(_Frame(stock_rows), target)
    _write_prices(cache_dir, "KOSPI", [200.0 + index for index in range(127)])
    source = tmp_path / "reviews.json"
    source.write_text(
        json.dumps(_longterm_review_log(_longterm_candidate())),
        encoding="utf-8",
    )

    artifact = build_longterm_point_in_time_evidence(
        source,
        daily_cache_dir=cache_dir,
    )

    assert artifact["observations"] == []
    blockers = {row["code"] for row in artifact["blockers"]}
    assert "candidate_horizon_price_missing:1m" in blockers


def test_longterm_adapter_rejects_rewritten_point_in_time_base_close(
    tmp_path: Path,
) -> None:
    cache_dir = tmp_path / "daily"
    _write_prices(cache_dir, "000001", [101.0 + index for index in range(127)])
    _write_prices(cache_dir, "KOSPI", [200.0 + index for index in range(127)])
    source = tmp_path / "reviews.json"
    source.write_text(
        json.dumps(_longterm_review_log(_longterm_candidate(base_close=100.0))),
        encoding="utf-8",
    )

    artifact = build_longterm_point_in_time_evidence(
        source,
        daily_cache_dir=cache_dir,
    )

    assert artifact["observations"] == []
    blockers = {row["code"] for row in artifact["blockers"]}
    assert "point_in_time_base_close_mismatch" in blockers


def test_longterm_adapter_exposes_empty_review_log_as_explicit_blocker(
    tmp_path: Path,
) -> None:
    source = tmp_path / "reviews.json"
    source.write_text(
        json.dumps({"schema_version": 1, "reviews": []}),
        encoding="utf-8",
    )

    artifact = build_longterm_point_in_time_evidence(
        source,
        daily_cache_dir=tmp_path / "daily",
    )

    assert artifact["status"] == "needs_evidence"
    assert artifact["observation_count"] == 0
    assert artifact["blockers"] == [
        {"code": "longterm_review_log_empty", "count": 1}
    ]
