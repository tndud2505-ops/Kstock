from __future__ import annotations

import hashlib
import json
import pickle
from datetime import date, timedelta
from pathlib import Path

import scripts.build_trading_parameter_harness_input as builder_module
from domains.strategy_parameters.promotion_policy import canonical_fingerprint
from scripts.build_trading_parameter_harness_input import (
    _shared_account_replay_evidence_from_path,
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
        "shared_account_evidence_path": tmp_path
        / "strategy_parameter_research_journal",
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
        assert optimizer == {
            "bounded_candidate_count": optimizer["bounded_candidate_count"]
        }
        assert optimizer["bounded_candidate_count"] > 0
    assert payload["account_replay_evidence"]["shared_allocation"][
        "completeness"
    ] is False
    blocker_codes = {
        row["code"] for row in payload["builder_evidence"]["blockers"]
    }
    assert "candidate_specific_account_replay_unavailable" in blocker_codes
    assert "shared_account_replay_exact_windows_unavailable" in blocker_codes


def test_builder_consumes_canonical_shared_account_journal_windows(
    tmp_path: Path,
) -> None:
    paths = _source_paths(tmp_path)
    journal_root = tmp_path / "strategy_parameter_research_journal"
    paths["shared_account_evidence_path"] = journal_root
    journal_file = journal_root / "2026-01-02" / "premarket.json"
    window = {
        "status": "complete",
        "prior_session_date": "2026-01-01",
        "initial_overlay_state": {"source": "fixture"},
        "replay_input": {
            "initial_cash": 1_000,
            "sessions": [
                {"date": "2026-01-02", "bars": [], "buy_orders": []}
            ],
        },
    }
    persisted_window = {
        **window,
        "window_fingerprint": canonical_fingerprint(window),
    }
    journal_entry = {
        "schema": "kiwom.shared-account-research-journal.v1",
        "status": "complete",
        "completeness": {"complete": True, "blockers": []},
        "session_date": "2026-01-02",
        "capture_phase": "premarket",
        "account_replay_window": persisted_window,
    }
    journal_entry["entry_fingerprint"] = canonical_fingerprint(journal_entry)
    _write_json(journal_file, journal_entry)

    payload = build_trading_parameter_harness_input(
        **paths,
    )

    shared = payload["account_replay_evidence"]["shared_allocation"]
    assert shared["windows"][0] == {
        **window,
        "source_window_fingerprint": persisted_window["window_fingerprint"],
        "source_entry_fingerprint": journal_entry["entry_fingerprint"],
    }
    diagnostic = payload["builder_evidence"]["source_artifacts"][
        "shared_account_research_journal"
    ]
    assert diagnostic["status"] == "usable"
    assert diagnostic["accepted_file_count"] == 1
    assert diagnostic["exact_window_count"] == 1


def test_builder_rejects_unfingerprinted_canonical_account_window(
    tmp_path: Path,
) -> None:
    paths = _source_paths(tmp_path)
    journal_root = tmp_path / "strategy_parameter_research_journal"
    paths["shared_account_evidence_path"] = journal_root
    journal_file = journal_root / "2026-01-02" / "premarket.json"
    entry = {
        "schema": "kiwom.shared-account-research-journal.v1",
        "status": "complete",
        "completeness": {"complete": True, "blockers": []},
        "session_date": "2026-01-02",
        "capture_phase": "premarket",
        "account_replay_window": {
            "status": "complete",
            "replay_input": {
                "initial_cash": 1_000,
                "sessions": [
                    {"date": "2026-01-02", "bars": [], "buy_orders": []}
                ],
            },
        },
    }
    entry["entry_fingerprint"] = canonical_fingerprint(entry)
    _write_json(journal_file, entry)

    payload = build_trading_parameter_harness_input(
        **paths,
    )

    assert payload["account_replay_evidence"]["shared_allocation"][
        "completeness"
    ] is False
    diagnostic = payload["builder_evidence"]["source_artifacts"][
        "shared_account_research_journal"
    ]
    assert diagnostic["accepted_file_count"] == 0
    assert diagnostic["status"] == "needs_evidence"


def test_builder_disallows_direct_account_evidence_without_test_only_opt_in(
    tmp_path: Path,
) -> None:
    direct = tmp_path / "direct-account-evidence.json"
    payload = {
        "windows": [
            {
                "status": "complete",
                "replay_input": {
                    "initial_cash": 1_000,
                    "sessions": [
                        {"date": "2026-01-02", "bars": [], "buy_orders": []}
                    ],
                },
            }
        ]
    }
    _write_json(direct, payload)

    evidence, diagnostic = _shared_account_replay_evidence_from_path(direct)
    assert evidence is None
    assert diagnostic["status"] == "needs_evidence"
    assert diagnostic["blockers"] == [
        "direct_shared_account_evidence_disallowed_in_production"
    ]

    test_evidence, test_diagnostic = _shared_account_replay_evidence_from_path(
        direct,
        test_only_allow_direct_file=True,
    )
    assert test_evidence is not None
    assert test_diagnostic["status"] == "usable"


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


def test_builder_reference_mode_skips_observation_adapter_and_preserves_evidence(
    tmp_path: Path,
    monkeypatch,
) -> None:
    paths = _source_paths(tmp_path)
    source = json.loads(paths["shortterm_base_path"].read_text(encoding="utf-8"))
    codes = {row["code"] for row in source["symbol_meta"]}
    membership_fingerprint = hashlib.sha256(
        "\n".join(sorted(codes)).encode("utf-8")
    ).hexdigest()
    source["meta"]["membership_mode"] = "point_in_time"
    source["meta"]["membership_fingerprint"] = membership_fingerprint
    _write_json(paths["shortterm_base_path"], source)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("reference mode must not build short-term observations")

    monkeypatch.setattr(
        builder_module,
        "load_shortterm_public_base_observations",
        fail_if_called,
    )

    payload = build_trading_parameter_harness_input(
        **paths,
        embed_shortterm_observations=False,
    )

    assert payload["shortterm_observations"] == []
    assert payload["builder_evidence"]["observation_counts"] == {
        "shortterm": 2,
        "shortterm_embedded": 0,
        "longterm": 1,
    }
    universe = payload["builder_evidence"]["universe"]
    assert universe["shortterm_code_count"] == 2
    assert universe["shortterm_observation_code_count"] == 2
    assert universe["shortterm_membership_valid"] is True
    assert universe["shortterm_declared_membership_fingerprint"] == (
        membership_fingerprint
    )
    assert universe["shortterm_computed_membership_fingerprint"] == (
        membership_fingerprint
    )
    assert payload["provenance"]["shortterm"]["point_in_time_membership"] is True
    assert len(
        payload["provenance"]["shortterm"]["source_artifact_fingerprint"]
    ) == 64


def test_builder_reference_mode_matches_embedded_observation_evidence_for_edge_rows(
    tmp_path: Path,
) -> None:
    paths = _source_paths(tmp_path)
    source = _shortterm_base(codes=("000001", "000002", "000003"))
    source["replays"] = [
        {
            "code": "000001",
            "rows": [
                {"date": "20260103", "close": 0},
                "not-a-row",
                {"date": "20260101", "close": 100},
                {"date": "20260103", "close": 105},
                {"date": "20260102", "close": float("nan")},
            ],
        },
        {
            "code": "000001",
            "rows": [
                {"date": "20260103", "close": 110},
                {"date": "20260101", "close": 90},
                {"date": "20260102", "close": 91},
            ],
        },
        {
            "code": "000002",
            "rows": [
                {"date": "20260102", "close": 0},
                {"date": "20260101", "close": float("nan")},
                {"date": "20260103", "close": 100},
            ],
        },
        {
            "code": "000003",
            "rows": [
                {"date": "20260102", "close": 103},
                {"date": "20260102", "close": 104},
                {"date": "20260101", "close": 102},
                17,
            ],
        },
        "not-a-replay",
        {"code": "000004", "rows": "not-a-list"},
    ]
    _write_json(paths["shortterm_base_path"], source)

    embedded = build_trading_parameter_harness_input(**paths)
    reference = build_trading_parameter_harness_input(
        **paths,
        embed_shortterm_observations=False,
    )
    embedded_codes = {
        str(row["code"]) for row in embedded["shortterm_observations"]
    }
    inspected_count, inspected_codes = builder_module._inspect_shortterm_observations(
        source
    )

    assert len(embedded["shortterm_observations"]) == 5
    assert embedded_codes == {"000001", "000003"}
    assert inspected_count == len(embedded["shortterm_observations"])
    assert inspected_codes == embedded_codes
    assert reference["builder_evidence"]["observation_counts"]["shortterm"] == (
        len(embedded["shortterm_observations"])
    )
    assert reference["builder_evidence"]["universe"][
        "shortterm_observation_code_count"
    ] == len(embedded_codes)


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
