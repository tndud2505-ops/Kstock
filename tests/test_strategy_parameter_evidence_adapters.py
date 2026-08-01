from __future__ import annotations

import json
from pathlib import Path

from domains.strategy_parameters.evidence_adapters import (
    load_shortterm_public_base_observations,
)


def test_public_shortterm_base_adapter_uses_next_open_and_intraday_target(
    tmp_path: Path,
) -> None:
    source = tmp_path / "base.json"
    source.write_text(
        json.dumps(
            {
                "replays": [
                    {
                        "code": "000001",
                        "rows": [
                            {
                                "date": "20260102",
                                "close": 100,
                                "trade_side": "long",
                                "rs_score": 70,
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
                "replays": [
                    {
                        "code": "000002",
                        "rows": [
                            {
                                "date": "20260102",
                                "close": 100,
                                "trade_side": "long",
                                "rs_score": 70,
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
                "replays": [
                    {
                        "code": "000003",
                        "rows": [
                            {
                                "date": "20260102",
                                "close": 100,
                                "trade_side": "long",
                                "rs_score": 70,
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


def test_public_shortterm_base_adapter_derives_pattern_and_quality_not_rs(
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
        json.dumps({"replays": [{"code": "000004", "rows": rows}]}),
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
    assert observation["rs_gap"] is None
    assert observation["similarity"] is None
    assert observation["anomaly_raw_components_available"] is False
