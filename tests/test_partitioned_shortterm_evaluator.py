from __future__ import annotations

import hashlib
from copy import deepcopy
from pathlib import Path

import pytest

from domains.recommendation.shortterm_feature_tape import write_feature_tape
from domains.recommendation.shortterm_feature_tape_set import (
    iter_feature_tape_set_rows,
    write_feature_tape_set_manifest,
)
from domains.strategy_parameters.evaluation_harness import (
    evaluate_shortterm_public_base_profile,
)
from domains.strategy_parameters.partitioned_shortterm_evaluator import (
    evaluate_partitioned_shortterm_profile_batch,
)
from domains.strategy_parameters.profile_search import build_default_shortterm_profile


def _fingerprint(codes: list[str]) -> str:
    return hashlib.sha256("\n".join(codes).encode("ascii")).hexdigest()


def _identity(codes: list[str]) -> dict:
    return {
        "base_id": "a" * 64,
        "canonical_payload_sha256": "b" * 64,
        "membership_fingerprint": _fingerprint(codes),
        "universe_count": len(codes),
        "schema_version": 5,
        "simulation_logic_version": "shortterm-pit-chart-factors-v3",
        "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
        "universe_id": "common-tradable-core",
    }


def _meta(codes: list[str]) -> list[dict]:
    return [
        {
            "code": code,
            "name": f"stock-{code}",
            "group_key": "other",
            "rs_score": 60.0,
        }
        for code in codes
    ]


def _simulation_meta(codes: list[str], sessions: list[str]) -> dict:
    count = len(codes) * len(sessions)
    return {
        "base_id": "a" * 64,
        "simulation_logic_version": "shortterm-pit-chart-factors-v3",
        "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
        "universe_id": "common-tradable-core",
        "universe_count": len(codes),
        "membership_fingerprint": _fingerprint(codes),
        "snapshot_scanned_at": None,
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "execution_price_basis": "next_session_open",
        "anomaly_history_mode": "point_in_time_verified_scored",
        "simulation_filter_version": 5,
        "raw_row_count": len(codes),
        "raw_bullish_count": len(codes),
        "included_row_count": len(codes),
        "included_bullish_count": len(codes),
        "excluded_row_count": 0,
        "excluded_bullish_count": 0,
        "anomaly_history_row_count": count,
        "replay_row_count": count,
        "rs_component_row_count": 0,
        "rs_component_coverage_ratio": 0.0,
    }


def _row(session: str, code: str, day: int) -> dict:
    from tests.chart_factor_fixtures import factor_fields
    rank = int(code)
    rs_gap = {1: 95.0, 4: 94.0}.get(rank, 20.0 - rank)
    open_price = 100.0 + day + rank / 100.0
    return {
        "session": session,
        "code": code,
        "open": open_price,
        "high": open_price + 2.0,
        "low": open_price - 1.0,
        "close": open_price + 1.0,
        **factor_fields(60, 60, as_of=session),
        "lead_lag_score": rs_gap,
        "lead_lag_status": "waiting",
        "total_score": 70.0,
        "pattern_score": 60.0,
        "rs_score": rs_gap,
        "rs_gap": None,
        "similarity": None,
        "quality_score": 65.0,
        "atr": 1.0,
        "gap20": 1.5,
        "gap60": 2.0,
        "vol_ratio": 1.2,
        "stop_loss": open_price - 10.0,
        "target_1": open_price + 30.0,
        "short_trade_ratio": 35.0 if rank == 4 else 0.0,
        "short_trade_ratio_5d": 30.0 if rank == 4 else 0.0,
        "short_trade_ratio_20d": 25.0 if rank == 4 else 0.0,
        "loan_change_5d_pct": 20.0 if rank == 4 else 0.0,
        "trade_setup": "pullback",
        "trade_side": "long",
        "anomaly_availability_status": "point_in_time_verified",
    }


def _write_set(root: Path, *, groups: list[list[str]], sessions: list[str]) -> dict:
    codes = sorted(code for group in groups for code in group)
    partitions = root / "partitions"
    partitions.mkdir(parents=True)
    child_roots: list[Path] = []
    for index, group in enumerate(groups):
        child = partitions / f"part-{index:04d}"
        write_feature_tape(
            child,
            base_identity=_identity(group),
            simulation_meta=_simulation_meta(group, sessions),
            codes=group,
            symbol_meta=_meta(group),
            sessions=sessions,
            rows=(
                _row(session, code, day)
                for day, session in enumerate(sessions)
                for code in group
            ),
            block_session_count=7,
        )
        child_roots.append(child)
    return write_feature_tape_set_manifest(
        root / "manifest.json",
        partition_roots=child_roots,
        global_base_identity=_identity(codes),
        global_simulation_meta=_simulation_meta(codes, sessions),
        global_symbol_meta=_meta(codes),
    )


def _oracle_base(root: Path, manifest: dict) -> dict:
    rows_by_code: dict[str, list[dict]] = {
        code: [] for code in sorted(row["code"] for row in manifest["global_symbol_meta"])
    }
    anomaly_by_code: dict[str, list[dict]] = {code: [] for code in rows_by_code}
    for raw in iter_feature_tape_set_rows(root / "manifest.json"):
        row = dict(raw)
        code = str(row.pop("code"))
        date = str(row.pop("session"))
        status = str(row.pop("anomaly_availability_status"))
        anomaly = {
            "date": date,
            "availability_status": status,
            "short_trade_ratio": row.pop("short_trade_ratio"),
            "short_trade_ratio_5d": row.pop("short_trade_ratio_5d"),
            "short_trade_ratio_20d": row.pop("short_trade_ratio_20d"),
            "loan_change_5d_pct": row.pop("loan_change_5d_pct"),
        }
        rows_by_code[code].append({"date": date, **row})
        anomaly_by_code[code].append(anomaly)
    return {
        "schema_version": 5,
        "max_window": "1y",
        "base_id": manifest["global_base_identity"]["base_id"],
        "meta": manifest["global_simulation_meta"],
        "symbol_meta": manifest["global_symbol_meta"],
        "replays": [
            {
                "code": code,
                "name": f"stock-{code}",
                "group_key": "other",
                "rows": rows_by_code[code],
            }
            for code in sorted(rows_by_code)
        ],
        "anomaly_history": [
            {"code": code, "rows": anomaly_by_code[code]}
            for code in sorted(anomaly_by_code)
        ],
    }


def _profile(profile_id: str) -> dict:
    profile = build_default_shortterm_profile()
    profile["profile_id"] = profile_id
    profile["top_k"] = 2
    profile["minimum_total_score"] = 50.0
    profile["round_trip_cost_bps"] = 40.0
    return profile


def test_partitioned_evaluator_matches_full_base_and_partition_plan(tmp_path: Path) -> None:
    codes = [f"{index:06d}" for index in range(1, 7)]
    sessions = [f"202601{day:02d}" for day in range(1, 22)]
    first_root = tmp_path / "two"
    second_root = tmp_path / "three"
    third_root = tmp_path / "one"
    first_manifest = _write_set(
        first_root, groups=[codes[:3], codes[3:]], sessions=sessions
    )
    second_manifest = _write_set(
        second_root, groups=[codes[:2], codes[2:4], codes[4:]], sessions=sessions
    )
    third_manifest = _write_set(third_root, groups=[codes], sessions=sessions)
    baseline = _profile("baseline")
    outer = deepcopy(baseline)
    outer["profile_id"] = "outer"
    outer["outer_weights"] = {"rs": 55.0, "pattern": 15.0, "quality": 30.0}
    rs = deepcopy(baseline)
    rs["profile_id"] = "rs"
    rs["rs_parameters"]["gap_weight"] = 80.0
    rs["rs_parameters"]["similarity_weight"] = 20.0
    quality = deepcopy(baseline)
    quality["profile_id"] = "quality"
    quality["quality_parameters"].update(
        {"atr_weight": 10.0, "gap20_weight": 20.0, "gap60_weight": 30.0, "volume_weight": 40.0}
    )
    anomaly = deepcopy(baseline)
    anomaly["profile_id"] = "anomaly"
    anomaly["anomaly_parameters"]["short_window_weights"] = {
        "short_today": 70.0,
        "short_5d": 20.0,
        "short_20d": 10.0,
    }

    first = evaluate_partitioned_shortterm_profile_batch(
        first_root / "manifest.json",
        baseline_profile=baseline,
        candidate_profiles=[outer, rs, quality, anomaly],
        window_sessions=21,
        expected_set_id=first_manifest["set_id"],
    )
    second = evaluate_partitioned_shortterm_profile_batch(
        second_root / "manifest.json",
        baseline_profile=baseline,
        candidate_profiles=[outer, rs, quality, anomaly],
        window_sessions=21,
        expected_set_id=second_manifest["set_id"],
    )
    oracle_base = _oracle_base(first_root, first_manifest)
    oracle = [
        evaluate_shortterm_public_base_profile(
            oracle_base, profile, window_sessions=21
        )
        for profile in (baseline, outer, rs, quality, anomaly)
    ]
    third = evaluate_partitioned_shortterm_profile_batch(
        third_root / "manifest.json",
        baseline_profile=baseline,
        candidate_profiles=[outer, rs, quality, anomaly],
        window_sessions=21,
        expected_set_id=third_manifest["set_id"],
    )

    assert first["results"] == oracle
    assert second["results"] == oracle
    assert third["results"] == oracle
    assert first["results"][0]["selected_codes"] == ["000001", "000004"]
    assert first["research_only"] is True
    assert first["orders_authorized"] is False
    instrumentation = dict(first["instrumentation"])
    scoring_count = instrumentation.pop("max_scoring_candidates_per_profile_session")
    assert 0 < scoring_count <= instrumentation["max_session_rows"]
    assert instrumentation == {
        "pass_count": 2,
        "max_session_rows": 6,
        "max_retained_top_n_candidates": 10,
        "full_horizon_row_graph_built": False,
        "partition_summaries_combined": False,
        "global_top_n_before_single_portfolio": True,
    }
    assert first["partition_count"] == 2
    assert second["partition_count"] == 3
    assert third["partition_count"] == 1


def test_partitioned_evaluator_rejects_pattern_learning_and_oversized_batch(
    tmp_path: Path,
) -> None:
    sessions = [f"202601{day:02d}" for day in range(1, 22)]
    root = tmp_path / "set"
    manifest = _write_set(root, groups=[["000001"]], sessions=sessions)
    baseline = _profile("baseline")
    mutated = deepcopy(baseline)
    mutated["profile_id"] = "pattern-mutated"
    mutated["pattern_parameters"]["slope20_weight"] += 5.0

    with pytest.raises(ValueError, match="cannot learn pattern parameters"):
        evaluate_partitioned_shortterm_profile_batch(
            root / "manifest.json",
            baseline_profile=baseline,
            expected_set_id=manifest["set_id"],
            candidate_profiles=[mutated],
            window_sessions=21,
        )
    with pytest.raises(ValueError, match="checked-in default pattern"):
        evaluate_partitioned_shortterm_profile_batch(
            root / "manifest.json",
            baseline_profile=mutated,
            expected_set_id=manifest["set_id"],
            window_sessions=21,
        )
    with pytest.raises(ValueError, match="session_dates are invalid"):
        evaluate_partitioned_shortterm_profile_batch(
            root / "manifest.json",
            baseline_profile=baseline,
            expected_set_id=manifest["set_id"],
            window_sessions=21,
            session_dates=[sessions[0], sessions[2]],
        )
    with pytest.raises(ValueError, match="1 to 7"):
        evaluate_partitioned_shortterm_profile_batch(
            root / "manifest.json",
            baseline_profile=baseline,
            expected_set_id=manifest["set_id"],
            candidate_profiles=[deepcopy(baseline) for _ in range(7)],
            window_sessions=21,
        )
