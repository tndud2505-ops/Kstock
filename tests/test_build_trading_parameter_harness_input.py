from __future__ import annotations

import json
import pickle
from datetime import date, timedelta
from pathlib import Path

from scripts.build_trading_parameter_harness_input import (
    build_and_write_trading_parameter_harness_input,
    build_trading_parameter_harness_input,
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


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _shortterm_base(codes: tuple[str, ...] = ("000001", "000002")) -> dict:
    return {
        "schema_version": 1,
        "meta": {
            "universe_id": "fixture-universe",
            "membership_mode": "current_core_reference",
            "membership_fingerprint": "fixture-membership",
            "anomaly_history_mode": "unavailable",
        },
        "symbol_meta": [{"code": code} for code in codes],
        "anomaly_history": [],
        "replays": [
            {
                "code": code,
                "rows": [
                    {
                        "date": "20260102",
                        "open": 100,
                        "high": 101,
                        "low": 99,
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
                        "high": 111,
                        "low": 100,
                        "close": 109,
                        "trade_side": "avoid",
                    },
                ],
            }
            for code in codes
        ],
    }


def _write_price_cache(path: Path, code: str, closes: list[float]) -> None:
    path.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "date": (date(2026, 1, 2) + timedelta(days=index)).isoformat(),
            "close": close,
        }
        for index, close in enumerate(closes)
    ]
    with (path / f"{code}.pkl").open("wb") as target:
        pickle.dump(_Frame(rows), target)


def _longterm_review_log() -> dict:
    return {
        "schema_version": 1,
        "reviews": [
            {
                "created_at": "2026-01-02T16:00:00+09:00",
                "snapshot_scanned_at": "2026-01-02T15:45:00+09:00",
                "review_mode": "scheduled_daily_close_evidence",
                "evidence_session_date": "2026-01-02",
                "capture_policy": "all_dynamic_outcome_eligible_candidates",
                "board_candidate_count": 1,
                "eligible_candidate_count": 1,
                "candidate_count": 1,
                "captured_eligible_membership_count": 1,
                "position_engine_context_ready_count": 1,
                "position_engine_context_blocked_count": 0,
                "evidence_ready_candidate_count": 1,
                "evidence_blocked_candidate_count": 0,
                "provenance": {
                    "point_in_time_membership": True,
                    "point_in_time_features": True,
                    "point_in_time_price": True,
                    "lookahead_free": True,
                },
                "outcome_policy": {"benchmark_code": "KOSPI"},
                "candidates": [
                    {
                        "code": "000003",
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
                        "data_ready": True,
                        "score_input_ready": True,
                    }
                ],
            }
        ],
    }


def _source_paths(tmp_path: Path) -> dict[str, Path]:
    paths = {
        "shortterm_base_path": tmp_path / "public_shortterm_simulation_base.json",
        "longterm_review_log_path": tmp_path / "longterm_review_log.json",
        "daily_cache_dir": tmp_path / "daily",
        "orders_path": tmp_path / "orders.json",
        "positions_path": tmp_path / "positions.json",
    }
    _write_json(paths["shortterm_base_path"], _shortterm_base())
    _write_json(paths["longterm_review_log_path"], _longterm_review_log())
    _write_json(paths["orders_path"], {"orders": []})
    _write_json(paths["positions_path"], {"positions": {}})
    _write_price_cache(
        paths["daily_cache_dir"],
        "000003",
        [100.0 + index for index in range(127)],
    )
    _write_price_cache(
        paths["daily_cache_dir"],
        "KOSPI",
        [200.0 + index for index in range(127)],
    )
    return paths


def test_builder_uses_dynamic_membership_and_real_point_in_time_artifacts(
    tmp_path: Path,
) -> None:
    payload = build_trading_parameter_harness_input(**_source_paths(tmp_path))

    assert len(payload["shortterm_observations"]) == 2
    assert len(payload["longterm_observations"]) == 1
    assert payload["builder_evidence"]["universe"]["shortterm_code_count"] == 2
    assert payload["builder_evidence"]["universe"]["longterm_code_count"] == 1
    assert payload["builder_evidence"]["universe"]["code_count_fixed"] is False
    assert payload["provenance"]["shortterm"]["point_in_time_membership"] is False
    assert payload["provenance"]["longterm"]["point_in_time_membership"] is True
    for source in payload["builder_evidence"]["source_artifacts"].values():
        if source["exists"]:
            assert len(source["sha256"]) == 64


def test_builder_never_fabricates_candidate_specific_ledger_or_holdout_proof(
    tmp_path: Path,
) -> None:
    payload = build_trading_parameter_harness_input(**_source_paths(tmp_path))

    assert payload["status"] == "needs_evidence"
    for lane in ("shortterm", "longterm"):
        ledger = payload["account_replay_evidence"][lane]
        optimizer = payload["optimizer_coverage_evidence"][lane]
        assert ledger["completeness"] is False
        assert ledger["diagnostic_only"] is True
        assert ledger["candidate_specific"] is False
        assert "candidate_specific_account_replay_unavailable" in ledger["blockers"]
        assert optimizer["independent_holdout_passed"] is False
        assert optimizer["holdout_is_independent"] is False
        assert optimizer["evaluated_candidate_count"] == 0
    blocker_codes = {
        row["code"] for row in payload["builder_evidence"]["blockers"]
    }
    assert "candidate_specific_account_replay_unavailable" in blocker_codes
    assert "independent_optimizer_holdout_unavailable" in blocker_codes


def test_builder_can_reference_shortterm_base_without_embedding_rows(
    tmp_path: Path,
) -> None:
    payload = build_trading_parameter_harness_input(
        **_source_paths(tmp_path),
        embed_shortterm_observations=False,
    )

    assert payload["shortterm_observations"] == []
    evidence = payload["builder_evidence"]
    assert evidence["shortterm_observations_embedded"] is False
    assert evidence["observation_counts"]["shortterm"] == 2
    assert evidence["observation_counts"]["shortterm_embedded"] == 0


def test_builder_blocks_same_count_but_different_shortterm_membership(
    tmp_path: Path,
) -> None:
    paths = _source_paths(tmp_path)
    source = json.loads(paths["shortterm_base_path"].read_text(encoding="utf-8"))
    source["meta"]["membership_fingerprint"] = "wrong-membership"
    _write_json(paths["shortterm_base_path"], source)

    payload = build_trading_parameter_harness_input(**paths)

    universe = payload["builder_evidence"]["universe"]
    assert universe["shortterm_code_count"] == 2
    assert universe["shortterm_membership_valid"] is False
    assert universe["shortterm_declared_membership_fingerprint"] == "wrong-membership"
    blocker_codes = {
        row["code"] for row in payload["builder_evidence"]["blockers"]
    }
    assert "shortterm_membership_identity_mismatch" in blocker_codes


def test_builder_writes_atomic_fail_closed_json_even_when_sources_are_missing(
    tmp_path: Path,
) -> None:
    output = tmp_path / "cache" / "trading_parameter_harness_input.json"
    missing = tmp_path / "missing"

    payload = build_and_write_trading_parameter_harness_input(
        shortterm_base_path=missing / "short.json",
        longterm_review_log_path=missing / "long.json",
        daily_cache_dir=missing / "daily",
        orders_path=missing / "orders.json",
        positions_path=missing / "positions.json",
        output_path=output,
    )

    stored = json.loads(output.read_text(encoding="utf-8"))
    assert stored == payload
    assert stored["status"] == "needs_evidence"
    assert stored["shortterm_observations"] == []
    assert stored["longterm_observations"] == []
    assert not list(output.parent.glob(f".{output.name}.*.tmp"))
    blocker_codes = {
        row["code"] for row in stored["builder_evidence"]["blockers"]
    }
    assert "shortterm_source_unreadable" in blocker_codes
    assert "longterm_review_log_unreadable" in blocker_codes
