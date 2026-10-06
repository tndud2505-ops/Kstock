from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pytest

import domains.recommendation.shortterm_feature_tape_set as feature_tape_set_module
from domains.recommendation.shortterm_feature_tape import (
    LEGACY_SCHEMA_VERSION,
    SCHEMA_VERSION as FEATURE_TAPE_SCHEMA_VERSION,
    iter_feature_tape_rows,
    read_feature_tape_manifest,
    write_feature_tape,
)
from domains.recommendation.shortterm_feature_tape_set import (
    iter_feature_tape_set_rows,
    read_feature_tape_set_manifest,
    write_feature_tape_set_manifest,
)


def _fingerprint(codes: list[str]) -> str:
    return hashlib.sha256("\n".join(codes).encode("utf-8")).hexdigest()


def _identity(codes: list[str]) -> dict:
    return {
        "base_id": "a" * 64,
        "canonical_payload_sha256": "b" * 64,
        "membership_fingerprint": _fingerprint(codes),
        "universe_count": len(codes),
        "schema_version": 5,
        "simulation_logic_version": "shortterm-public-simulation-v3",
        "rs_scoring_version": "rs-v1",
        "universe_id": "common-tradable-core",
    }


def _simulation_meta(codes: list[str], sessions: list[str]) -> dict:
    identity = _identity(codes)
    row_count = len(codes) * len(sessions)
    return {
        "base_id": identity["base_id"],
        "simulation_logic_version": identity["simulation_logic_version"],
        "rs_scoring_version": identity["rs_scoring_version"],
        "universe_id": identity["universe_id"],
        "universe_count": len(codes),
        "membership_fingerprint": identity["membership_fingerprint"],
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
        "anomaly_history_row_count": row_count,
        "replay_row_count": row_count,
        "rs_component_row_count": 0,
        "rs_component_coverage_ratio": 0.0,
        "extra_exact_meta": {"tiny": 1e-7, "negative_zero": -0.0},
    }


def _meta(codes: list[str]) -> list[dict]:
    return [
        {
            "code": code,
            "name": f"stock-{code}",
            "group_key": "other",
            "rs_score": 60,
        }
        for code in codes
    ]


def _row(*, session: str, code: str, rs_gap=None) -> dict:
    return {
        "session": session,
        "code": code,
        "open": 100.123456,
        "high": 101.987654,
        "low": 99.111149,
        "close": 100.55555,
        "total_score": 65.43219,
        "pattern_score": 40.12345,
        "rs_score": 70.98765,
        "rs_gap": rs_gap,
        "similarity": 80,
        "quality_score": 60,
        "atr": 1.23456,
        "gap20": 2.34567,
        "gap60": 3.45678,
        "vol_ratio": 1.45678,
        "stop_loss": None,
        "target_1": 110,
        "short_trade_ratio": 0,
        "short_trade_ratio_5d": 0,
        "short_trade_ratio_20d": 0,
        "short_trade_value_ratio": 0,
        "short_trade_value_40d_multiple": 0,
        "loan_change_5d_pct": 0,
        "trade_setup": "pullback",
        "trade_side": "long",
        "anomaly_availability_status": "point_in_time_verified",
        "lead_lag_status": "relationship_unconfirmed",
    }


def test_feature_tape_is_deterministic_and_preserves_nulls_and_source_floats(
    tmp_path: Path,
) -> None:
    codes = ["000001", "000002"]
    sessions = ["20260102", "20260105"]
    rows = [
        _row(session=session, code=code, rs_gap=(None if code == "000001" else 0))
        for session in sessions
        for code in codes
    ]
    first = tmp_path / "first"
    second = tmp_path / "second"

    first_manifest = write_feature_tape(
        first,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, sessions),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=sessions,
        rows=rows,
        block_session_count=1,
    )
    second_manifest = write_feature_tape(
        second,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, sessions),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=sessions,
        rows=rows,
        block_session_count=1,
    )

    assert first_manifest == second_manifest
    assert (first / "manifest.json").read_bytes() == (
        second / "manifest.json"
    ).read_bytes()
    assert [path.read_bytes() for path in sorted((first / "blocks").iterdir())] == [
        path.read_bytes() for path in sorted((second / "blocks").iterdir())
    ]
    restored = list(
        iter_feature_tape_rows(
            first,
            expected_base_identity=_identity(codes),
        )
    )
    assert [(row["session"], row["code"]) for row in restored] == [
        (session, code) for session in sessions for code in codes
    ]
    assert restored[0]["open"] == 100.123456
    assert restored[0]["close"] == 100.55555
    assert restored[0]["rs_gap"] is None
    assert restored[1]["rs_gap"] == 0.0
    assert restored[0]["trade_setup"] == "pullback"
    assert restored[0]["trade_side"] == "long"
    assert restored[0]["anomaly_availability_status"] == (
        "point_in_time_verified"
    )
    assert restored[0]["lead_lag_status"] == "relationship_unconfirmed"
    assert restored[0]["short_trade_value_ratio"] == 0.0
    assert restored[0]["short_trade_value_40d_multiple"] == 0.0
    assert first_manifest["schema_version"] == FEATURE_TAPE_SCHEMA_VERSION
    assert first_manifest["column_contract"]["block_layout"]["magic_hex"] == (
        "4b53544654423400"
    )
    assert first_manifest["research_only"] is True
    assert first_manifest["live_authority"] is False
    assert first_manifest["activation_allowed"] is False


def test_feature_tape_rejects_unsorted_or_duplicate_rows(tmp_path: Path) -> None:
    codes = ["000001", "000002"]
    sessions = ["20260102"]
    rows = [
        _row(session=sessions[0], code="000002"),
        _row(session=sessions[0], code="000001"),
    ]

    with pytest.raises(ValueError, match="ordered and unique"):
        write_feature_tape(
            tmp_path / "tape",
            base_identity=_identity(codes),
            simulation_meta=_simulation_meta(codes, sessions),
            codes=codes,
            symbol_meta=_meta(codes),
            sessions=sessions,
            rows=rows,
        )


def test_feature_tape_detects_block_corruption(tmp_path: Path) -> None:
    codes = ["000001"]
    sessions = ["20260102"]
    destination = tmp_path / "tape"
    manifest = write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, sessions),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=sessions,
        rows=[_row(session=sessions[0], code=codes[0])],
    )
    block = destination / manifest["blocks"][0]["path"]
    payload = bytearray(block.read_bytes())
    payload[-1] ^= 0x01
    block.write_bytes(payload)

    with pytest.raises(ValueError, match="compressed block mismatch"):
        list(iter_feature_tape_rows(destination))


def test_feature_tape_accepts_a_two_thousand_symbol_shadow_membership(
    tmp_path: Path,
) -> None:
    codes = [f"{index:06d}" for index in range(1, 2_001)]
    session = "20260102"
    destination = tmp_path / "tape"

    manifest = write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, [session]),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=[session],
        rows=(_row(session=session, code=code) for code in codes),
    )

    assert manifest["universe_count"] == 2_000
    assert sum(1 for _row_value in iter_feature_tape_rows(destination)) == 2_000


def test_feature_tape_handles_one_full_two_thousand_symbol_month_block(
    tmp_path: Path,
) -> None:
    codes = [f"{index:06d}" for index in range(1, 2_001)]
    sessions = [f"202601{day:02d}" for day in range(1, 22)]
    destination = tmp_path / "tape"

    manifest = write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, sessions),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=sessions,
        rows=(
            _row(session=session, code=code)
            for session in sessions
            for code in codes
        ),
    )

    assert manifest["block_session_count"] == 21
    assert manifest["blocks"][0]["row_count"] == 42_000
    assert sum(1 for _row_value in iter_feature_tape_rows(destination)) == 42_000


def test_feature_tape_manifest_identity_is_fail_closed(tmp_path: Path) -> None:
    codes = ["000001"]
    destination = tmp_path / "tape"
    write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, ["20260102"]),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=["20260102"],
        rows=[_row(session="20260102", code=codes[0])],
    )
    manifest_path = destination / "manifest.json"
    payload = manifest_path.read_text(encoding="utf-8").replace(
        '"universe_count":1',
        '"universe_count":2',
    )
    manifest_path.write_text(payload, encoding="utf-8")

    with pytest.raises(ValueError, match="manifest identity mismatch"):
        read_feature_tape_manifest(destination)


def test_feature_tape_requires_the_external_expected_base_identity(
    tmp_path: Path,
) -> None:
    codes = ["000001"]
    destination = tmp_path / "tape"
    write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, ["20260102"]),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=["20260102"],
        rows=[_row(session="20260102", code=codes[0])],
    )
    wrong_identity = _identity(codes)
    wrong_identity["canonical_payload_sha256"] = "c" * 64

    with pytest.raises(ValueError, match="expected base identity mismatch"):
        list(
            iter_feature_tape_rows(
                destination,
                expected_base_identity=wrong_identity,
            )
        )


def test_feature_tape_can_be_pinned_to_an_external_tape_identity(
    tmp_path: Path,
) -> None:
    codes = ["000001"]
    destination = tmp_path / "tape"
    manifest = write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, ["20260102"]),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=["20260102"],
        rows=[_row(session="20260102", code=codes[0])],
    )

    assert len(
        list(
            iter_feature_tape_rows(
                destination,
                expected_base_identity=_identity(codes),
                expected_tape_id=manifest["tape_id"],
            )
        )
    ) == 1
    with pytest.raises(ValueError, match="expected tape identity mismatch"):
        list(
            iter_feature_tape_rows(
                destination,
                expected_tape_id="f" * 64,
            )
        )


@pytest.mark.parametrize("session", ["20261301", "20260230"])
def test_feature_tape_rejects_non_calendar_sessions(
    tmp_path: Path,
    session: str,
) -> None:
    codes = ["000001"]
    with pytest.raises(ValueError, match="calendar date"):
        write_feature_tape(
            tmp_path / session,
            base_identity=_identity(codes),
            simulation_meta=_simulation_meta(codes, [session]),
            codes=codes,
            symbol_meta=_meta(codes),
            sessions=[session],
            rows=[_row(session=session, code=codes[0])],
        )


def test_feature_tape_binds_anomaly_status_to_raw_component_coverage(
    tmp_path: Path,
) -> None:
    codes = ["000001"]
    incomplete_pit = _row(session="20260102", code=codes[0])
    incomplete_pit["loan_change_5d_pct"] = None
    with pytest.raises(ValueError, match="require every core raw value"):
        write_feature_tape(
            tmp_path / "incomplete-pit",
            base_identity=_identity(codes),
            simulation_meta=_simulation_meta(codes, ["20260102"]),
            codes=codes,
            symbol_meta=_meta(codes),
            sessions=["20260102"],
            rows=[incomplete_pit],
        )

    nullable_historical_metrics = _row(session="20260102", code=codes[0])
    nullable_historical_metrics["short_trade_value_ratio"] = None
    nullable_historical_metrics["short_trade_value_40d_multiple"] = None
    nullable_root = tmp_path / "nullable-historical-metrics"
    write_feature_tape(
        nullable_root,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, ["20260102"]),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=["20260102"],
        rows=[nullable_historical_metrics],
    )
    restored = list(iter_feature_tape_rows(nullable_root))
    assert restored[0]["short_trade_value_ratio"] is None
    assert restored[0]["short_trade_value_40d_multiple"] is None

    unavailable = _row(session="20260102", code=codes[0])
    unavailable["anomaly_availability_status"] = "unavailable"
    with pytest.raises(ValueError, match="must not carry raw values"):
        write_feature_tape(
            tmp_path / "unavailable-with-values",
            base_identity=_identity(codes),
            simulation_meta=_simulation_meta(codes, ["20260102"]),
            codes=codes,
            symbol_meta=_meta(codes),
            sessions=["20260102"],
            rows=[unavailable],
        )


def test_feature_tape_accepts_a_streaming_source_identity_without_full_json(
    tmp_path: Path,
) -> None:
    codes = ["000001"]
    identity = _identity(codes)
    del identity["canonical_payload_sha256"]
    identity["source_identity_kind"] = "streaming_feature_source_v1"
    identity["source_identity_sha256"] = "d" * 64

    manifest = write_feature_tape(
        tmp_path / "tape",
        base_identity=identity,
        simulation_meta={
            **_simulation_meta(codes, ["20260102"]),
            "base_id": identity["base_id"],
        },
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=["20260102"],
        rows=[_row(session="20260102", code=codes[0])],
    )

    assert manifest["base_identity"]["source_identity_kind"] == (
        "streaming_feature_source_v1"
    )


def test_feature_tape_identity_and_binary_preserve_tiny_and_negative_zero_floats(
    tmp_path: Path,
) -> None:
    codes = ["000001"]
    row = _row(session="20260102", code=codes[0], rs_gap=1e-7)
    row["vol_ratio"] = -0.0
    meta = _meta(codes)
    meta[0]["rs_score"] = -0.0
    destination = tmp_path / "tape"

    manifest = write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, ["20260102"]),
        codes=codes,
        symbol_meta=meta,
        sessions=["20260102"],
        rows=[row],
    )

    payload = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    identity_payload = payload["manifest_identity_payload"]
    assert hashlib.sha256(identity_payload.encode("utf-8")).hexdigest() == manifest[
        "tape_id"
    ]
    assert json.loads(identity_payload)["symbol_meta"][0]["rs_score"] == -0.0
    restored = list(
        iter_feature_tape_rows(
            destination,
            expected_base_identity=_identity(codes),
            expected_tape_id=manifest["tape_id"],
        )
    )[0]
    assert restored["rs_gap"] == 1e-7
    assert restored["vol_ratio"] == 0.0
    assert math.copysign(1.0, restored["vol_ratio"]) == -1.0


def test_feature_tape_seals_full_simulation_meta_and_external_pin(tmp_path: Path) -> None:
    codes = ["000001"]
    sessions = ["20260102"]
    simulation_meta = _simulation_meta(codes, sessions)
    destination = tmp_path / "tape"

    manifest = write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=simulation_meta,
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=sessions,
        rows=[_row(session=sessions[0], code=codes[0])],
    )

    assert manifest["simulation_meta"] == simulation_meta
    assert json.loads(manifest["manifest_identity_payload"])[
        "simulation_meta"
    ] == simulation_meta
    assert read_feature_tape_manifest(
        destination,
        expected_base_identity=_identity(codes),
        expected_simulation_meta=simulation_meta,
        expected_tape_id=manifest["tape_id"],
    )["simulation_meta"] == simulation_meta

    wrong_meta = {**simulation_meta, "extra_exact_meta": {"tiny": 2e-7}}
    with pytest.raises(ValueError, match="expected simulation_meta mismatch"):
        read_feature_tape_manifest(
            destination,
            expected_base_identity=_identity(codes),
            expected_simulation_meta=wrong_meta,
            expected_tape_id=manifest["tape_id"],
        )


def test_feature_tape_rejects_simulation_meta_identity_and_count_mismatch(
    tmp_path: Path,
) -> None:
    codes = ["000001"]
    sessions = ["20260102"]
    wrong_identity_meta = {
        **_simulation_meta(codes, sessions),
        "membership_fingerprint": "f" * 64,
    }
    with pytest.raises(ValueError, match="does not match base identity"):
        write_feature_tape(
            tmp_path / "identity-mismatch",
            base_identity=_identity(codes),
            simulation_meta=wrong_identity_meta,
            codes=codes,
            symbol_meta=_meta(codes),
            sessions=sessions,
            rows=[_row(session=sessions[0], code=codes[0])],
        )

    wrong_count_meta = {
        **_simulation_meta(codes, sessions),
        "replay_row_count": 2,
    }
    with pytest.raises(ValueError, match="replay_row_count is inconsistent"):
        write_feature_tape(
            tmp_path / "count-mismatch",
            base_identity=_identity(codes),
            simulation_meta=wrong_count_meta,
            codes=codes,
            symbol_meta=_meta(codes),
            sessions=sessions,
            rows=[_row(session=sessions[0], code=codes[0])],
        )


def _write_tape_set_fixture(
    root: Path,
    *,
    codes: list[str],
    sessions: list[str],
    groups: list[list[str]],
) -> dict:
    partitions_root = root / "partitions"
    partitions_root.mkdir(parents=True)
    partition_roots: list[Path] = []
    for index, group in enumerate(groups):
        destination = partitions_root / f"part-{index:04d}"
        write_feature_tape(
            destination,
            base_identity=_identity(group),
            simulation_meta=_simulation_meta(group, sessions),
            codes=group,
            symbol_meta=_meta(group),
            sessions=sessions,
            rows=(
                _row(session=session, code=code)
                for session in sessions
                for code in group
            ),
            block_session_count=1,
        )
        partition_roots.append(destination)
    return write_feature_tape_set_manifest(
        root / "manifest.json",
        partition_roots=partition_roots,
        global_base_identity=_identity(codes),
        global_simulation_meta=_simulation_meta(codes, sessions),
        global_symbol_meta=_meta(codes),
    )


def test_feature_tape_set_merges_partitions_before_global_evaluation(
    tmp_path: Path,
) -> None:
    codes = [f"{index:06d}" for index in range(1, 7)]
    sessions = ["20260102", "20260105"]
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    first = _write_tape_set_fixture(
        first_root,
        codes=codes,
        sessions=sessions,
        groups=[codes[:3], codes[3:]],
    )
    second = _write_tape_set_fixture(
        second_root,
        codes=codes,
        sessions=sessions,
        groups=[codes[:2], codes[2:4], codes[4:]],
    )

    expected_keys = [(session, code) for session in sessions for code in codes]
    assert [
        (row["session"], row["code"])
        for row in iter_feature_tape_set_rows(first_root / "manifest.json")
    ] == expected_keys
    assert [
        (row["session"], row["code"])
        for row in iter_feature_tape_set_rows(second_root / "manifest.json")
    ] == expected_keys
    assert first["global_data_fingerprint"] == second["global_data_fingerprint"]
    assert first["set_id"] != second["set_id"]
    assert first["partition_semantics"] == (
        "storage_only_global_session_reducer_required"
    )
    assert first["research_only"] is True
    assert first["live_authority"] is False
    assert first["activation_allowed"] is False
    assert first["feature_tape_schema_version"] == FEATURE_TAPE_SCHEMA_VERSION
    assert read_feature_tape_set_manifest(
        first_root / "manifest.json",
        expected_set_id=first["set_id"],
    ) == first
    with pytest.raises(ValueError, match="expected identity mismatch"):
        read_feature_tape_set_manifest(
            first_root / "manifest.json",
            expected_set_id="f" * 64,
        )


def test_feature_tape_set_rejects_mixed_child_schema_versions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    codes = ["000001", "000002"]
    root = tmp_path / "mixed-schema"
    manifest = _write_tape_set_fixture(
        root,
        codes=codes,
        sessions=["20260102"],
        groups=[[codes[0]], [codes[1]]],
    )
    original_reader = feature_tape_set_module.read_feature_tape_manifest

    def mixed_reader(source: Path, **kwargs: object) -> dict:
        child = original_reader(source, **kwargs)
        if Path(source).name == "part-0001":
            child = {**child, "schema_version": LEGACY_SCHEMA_VERSION}
        return child

    monkeypatch.setattr(
        feature_tape_set_module,
        "read_feature_tape_manifest",
        mixed_reader,
    )
    with pytest.raises(ValueError, match="schema versions are mixed"):
        read_feature_tape_set_manifest(
            root / "manifest.json",
            expected_set_id=manifest["set_id"],
        )


def test_feature_tape_set_rejects_declared_child_schema_mismatch(
    tmp_path: Path,
) -> None:
    codes = ["000001"]
    root = tmp_path / "declared-schema-mismatch"
    manifest = _write_tape_set_fixture(
        root,
        codes=codes,
        sessions=["20260102"],
        groups=[codes],
    )
    manifest["feature_tape_schema_version"] = LEGACY_SCHEMA_VERSION
    body = {
        key: value
        for key, value in manifest.items()
        if key not in {"manifest_identity_payload", "set_id"}
    }
    identity_payload = json.dumps(
        body,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    manifest["manifest_identity_payload"] = identity_payload
    manifest["set_id"] = hashlib.sha256(identity_payload.encode("utf-8")).hexdigest()
    (root / "manifest.json").write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="child schema version mismatch"):
        read_feature_tape_set_manifest(root / "manifest.json")


def test_checked_in_v1_feature_tape_set_remains_readable_and_unchanged() -> None:
    set_id = "52b8849176938702d3a74ffaf86409599736aa4602cb0392dfe399bb01657b05"
    root = (
        Path(__file__).resolve().parents[1]
        / "public-web"
        / "public"
        / "data"
        / "simulation"
        / "feature-tape-sets"
        / set_id
    )
    set_manifest_path = root / "manifest.json"
    child_root = root / "partitions" / "part-0000"
    child_manifest_path = child_root / "manifest.json"
    if not set_manifest_path.exists() or not child_manifest_path.exists():
        pytest.skip("generated legacy feature-tape fixture is not present in this source checkout")
    set_bytes = set_manifest_path.read_bytes()
    child_bytes = child_manifest_path.read_bytes()

    set_manifest = read_feature_tape_set_manifest(
        set_manifest_path,
        expected_set_id=set_id,
    )
    child_manifest = read_feature_tape_manifest(
        child_root,
        expected_tape_id=(
            "92319dfff84c8eb467defa6428dd8fbf254cca89c19f62b2ca6604e525c46856"
        ),
    )
    rows = iter_feature_tape_rows(
        child_root,
        expected_tape_id=child_manifest["tape_id"],
    )
    first_row = next(rows)
    rows.close()

    assert set_manifest["global_data_fingerprint"] == (
        "df5591ea6a7b30a3a6196d376cf44b2329eba37ab584c56bf64ca9fe2ffe0995"
    )
    assert "feature_tape_schema_version" not in set_manifest
    assert child_manifest["schema_version"] == LEGACY_SCHEMA_VERSION
    assert child_manifest["column_contract"]["block_layout"]["magic_hex"] == (
        "4b53544654423100"
    )
    assert "short_trade_value_ratio" not in first_row
    assert "short_trade_value_40d_multiple" not in first_row
    assert hashlib.sha256(set_bytes).hexdigest() == (
        "903fa6f8aa125ac4f810d407bd4bf50d7682af4863895605545506b33888aab9"
    )
    assert hashlib.sha256(child_bytes).hexdigest() == (
        "1690e9a06df9d5109824b62882231e52ae33b2d3747c37ee05cd070922e30f1a"
    )
    assert set_manifest_path.read_bytes() == set_bytes
    assert child_manifest_path.read_bytes() == child_bytes


def test_feature_tape_set_rejects_overlap_and_child_corruption(tmp_path: Path) -> None:
    codes = ["000001", "000002"]
    sessions = ["20260102"]
    overlap_root = tmp_path / "overlap"
    partitions_root = overlap_root / "partitions"
    partitions_root.mkdir(parents=True)
    partition_roots: list[Path] = []
    for index in range(2):
        destination = partitions_root / f"part-{index:04d}"
        write_feature_tape(
            destination,
            base_identity=_identity(codes),
            simulation_meta=_simulation_meta(codes, sessions),
            codes=codes,
            symbol_meta=_meta(codes),
            sessions=sessions,
            rows=(_row(session=sessions[0], code=code) for code in codes),
        )
        partition_roots.append(destination)
    with pytest.raises(ValueError, match="overlaps"):
        write_feature_tape_set_manifest(
            overlap_root / "manifest.json",
            partition_roots=partition_roots,
            global_base_identity=_identity(codes),
            global_simulation_meta=_simulation_meta(codes, sessions),
            global_symbol_meta=_meta(codes),
        )

    metadata_root = tmp_path / "metadata-mismatch"
    metadata_partitions = metadata_root / "partitions"
    metadata_partitions.mkdir(parents=True)
    metadata_child = metadata_partitions / "part-0000"
    write_feature_tape(
        metadata_child,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(codes, sessions),
        codes=codes,
        symbol_meta=_meta(codes),
        sessions=sessions,
        rows=(_row(session=sessions[0], code=code) for code in codes),
    )
    mismatched_meta = _meta(codes)
    mismatched_meta[0]["rs_score"] = 0
    with pytest.raises(ValueError, match="global symbol metadata mismatch"):
        write_feature_tape_set_manifest(
            metadata_root / "manifest.json",
            partition_roots=[metadata_child],
            global_base_identity=_identity(codes),
            global_simulation_meta=_simulation_meta(codes, sessions),
            global_symbol_meta=mismatched_meta,
        )

    valid_root = tmp_path / "valid"
    manifest = _write_tape_set_fixture(
        valid_root,
        codes=codes,
        sessions=sessions,
        groups=[[codes[0]], [codes[1]]],
    )
    child_block = valid_root / manifest["partitions"][0]["path"] / "blocks" / "block-0000.bin.gz"
    payload = bytearray(child_block.read_bytes())
    payload[-1] ^= 0x01
    child_block.write_bytes(payload)
    with pytest.raises(ValueError, match="compressed block mismatch"):
        list(iter_feature_tape_set_rows(valid_root / "manifest.json"))


def test_feature_tape_set_rejects_invalid_global_identity_and_meta(
    tmp_path: Path,
) -> None:
    codes = ["000001"]
    sessions = ["20260102"]

    def child(root: Path) -> Path:
        destination = root / "partitions" / "part-0000"
        destination.parent.mkdir(parents=True)
        write_feature_tape(
            destination,
            base_identity=_identity(codes),
            simulation_meta=_simulation_meta(codes, sessions),
            codes=codes,
            symbol_meta=_meta(codes),
            sessions=sessions,
            rows=[_row(session=sessions[0], code=codes[0])],
        )
        return destination

    identity_root = tmp_path / "invalid-identity"
    invalid_identity = _identity(codes)
    invalid_identity["base_id"] = "not-a-hash"
    with pytest.raises(ValueError, match="base identity base_id is invalid"):
        write_feature_tape_set_manifest(
            identity_root / "manifest.json",
            partition_roots=[child(identity_root)],
            global_base_identity=invalid_identity,
            global_simulation_meta=_simulation_meta(codes, sessions),
            global_symbol_meta=_meta(codes),
        )

    meta_root = tmp_path / "invalid-meta"
    invalid_meta = _simulation_meta(codes, sessions)
    invalid_meta["rs_component_coverage_ratio"] = 0.5
    with pytest.raises(ValueError, match="coverage ratio is inconsistent"):
        write_feature_tape_set_manifest(
            meta_root / "manifest.json",
            partition_roots=[child(meta_root)],
            global_base_identity=_identity(codes),
            global_simulation_meta=invalid_meta,
            global_symbol_meta=_meta(codes),
        )

    valid_root = tmp_path / "resigned-invalid"
    manifest = _write_tape_set_fixture(
        valid_root,
        codes=codes,
        sessions=sessions,
        groups=[codes],
    )
    manifest["global_base_identity"]["base_id"] = "not-a-hash"
    body = {
        key: value
        for key, value in manifest.items()
        if key not in {"manifest_identity_payload", "set_id"}
    }
    identity_payload = json.dumps(
        body,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    manifest["manifest_identity_payload"] = identity_payload
    manifest["set_id"] = hashlib.sha256(identity_payload.encode("utf-8")).hexdigest()
    (valid_root / "manifest.json").write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="global contract is invalid"):
        read_feature_tape_set_manifest(valid_root / "manifest.json")
