from __future__ import annotations

import base64
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
import domains.universe.active_universe as active_universe_module
import scripts.build_partitioned_shortterm_feature_tape as partitioned_builder_module
import scripts.package_public_feature_tape_set as public_tape_packager_module
import scripts.prepare_live_partitioned_feature_tape as live_tape_module
from domains.recommendation.simulation_service import (
    validate_shortterm_simulation_base_identity,
)
from domains.recommendation.shortterm_feature_tape_set import (
    iter_feature_tape_set_rows,
    read_feature_tape_set_manifest,
)
from domains.recommendation.shortterm_feature_tape import read_feature_tape_manifest
from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from domains.universe.active_universe import (
    build_active_universe_candidate,
    materialize_active_universe,
)
from domains.universe.shadow_universe import (
    EXCLUSION_FLAGS,
    OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
    build_shadow_universe,
)
from scripts.build_partitioned_shortterm_feature_tape import (
    DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
    RECEIPT_FILENAME,
    build_partitioned_shortterm_feature_tape,
    partition_symbol_metadata_by_group,
)
from scripts.package_public_feature_tape_set import (
    materialize_public_shortterm_simulation_base,
    package_public_feature_tape_set,
)
from scripts.export_public_pages_static_snapshots import (
    _summarize_partitioned_feature_tape,
)
from scripts.prepare_live_partitioned_feature_tape import (
    prepare_live_partitioned_feature_tape,
)
from scripts.verify_public_data_quality import _validate_simulation_feature_tape_set


def test_daily_lead_lag_partition_keeps_official_peers_not_display_groups() -> None:
    references = [
        {"code": "000001", "group_key": "display-a", "rs_group_key": "industry:chips"},
        {"code": "000002", "group_key": "display-b", "rs_group_key": "industry:chips"},
        {"code": "000003", "group_key": "display-a", "rs_group_key": "industry:banks"},
        {"code": "000004", "group_key": "display-b", "industry": "banks"},
    ]
    metadata, audit = partitioned_builder_module.resolve_shadow_symbol_metadata(
        references, metadata_references=[references],
    )
    assert audit["classified_count"] == 4
    partitions = partition_symbol_metadata_by_group(metadata, partition_limit=2)
    assert {frozenset(row["code"] for row in part) for part in partitions} == {
        frozenset({"000001", "000002"}), frozenset({"000003", "000004"}),
    }
    missing, audit = partitioned_builder_module.resolve_shadow_symbol_metadata(
        references, metadata_references=[[{"code": row["code"], "group_key": "same-display"} for row in references]],
    )
    assert len({row["rs_group_key"] for row in missing}) == 4
    assert audit["unclassified_count"] == 4


def test_corporate_action_history_rounding_is_proportional_and_hard_capped() -> None:
    matches = partitioned_builder_module._is_scaled_history_price_match

    assert matches(100.0, 102.9)
    assert not matches(100.0, 103.1)
    assert matches(39_100.96389705882, 39_106.0)
    assert matches(20_000.0, 20_004.9)
    assert not matches(20_000.0, 20_005.1)
    assert not matches(100_000.0, 100_005.1)


def test_history_validation_accepts_variable_row_counts_but_not_zero() -> None:
    missing = partitioned_builder_module._missing_history_validation_codes

    assert missing({"001": 180, "002": 79}) == []
    assert missing({"001": 180, "002": 0}) == ["002"]


def _canonical_hash(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()


def _source(provider: str, rows: list[dict], *, as_of: str) -> dict:
    normalized = sorted((dict(row) for row in rows), key=lambda row: row["code"])
    return {
        "schema_version": OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
        "provider": provider,
        "as_of": as_of,
        "raw_sha256": _canonical_hash(rows),
        "raw_row_count": len(rows),
        "normalized_rows_sha256": _canonical_hash(normalized),
        "fetched_at": "2026-08-10T10:00:00+09:00",
    }


def _shadow(selection_session: str = "20260807") -> dict:
    kiwoom: list[dict] = []
    krx: list[dict] = []
    history: list[dict] = []
    for index in range(1, 5):
        code = f"{index:06d}"
        market = "KOSPI" if index % 2 else "KOSDAQ"
        kiwoom.append({"code": code, "name": f"stock-{index}", "market": market})
        krx.append(
            {
                "code": code,
                "name": f"stock-{index}",
                "market": market,
                "security_type": "common_stock",
                **{field: False for field in EXCLUSION_FLAGS},
            }
        )
        history.append(
            {
                "code": code,
                "latest_session": selection_session,
                "completed_session_count": 252,
                "average_trading_value_20d": index * 100,
                "median_trading_value_20d": index * 90,
                "market_cap": index * 1_000,
            }
        )
    return build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=[],
        kiwoom_source=_source("kiwoom", kiwoom, as_of="20260810"),
        krx_source=_source("krx", krx, as_of="20260810"),
        history_source=_source("kiwoom_daily", history, as_of=selection_session),
        selection_session=selection_session,
        target_count=4,
    )


def _write_daily(cache_root: Path, code: str) -> None:
    sessions = pd.bdate_range(end="2026-08-07", periods=300)
    offset = int(code)
    close = [100.0 + offset * 0.01 + index * 0.05 for index in range(len(sessions))]
    pd.DataFrame(
        {
            "date": [value.strftime("%Y%m%d") for value in sessions],
            "open": close,
            "high": [value * 1.01 for value in close],
            "low": [value * 0.99 for value in close],
            "close": close,
            "volume": [100_000 + index for index in range(len(sessions))],
        }
    ).to_pickle(cache_root / f"{code}.pkl")


def _append_daily_session(cache_root: Path, code: str, session: str) -> None:
    path = cache_root / f"{code}.pkl"
    frame = pd.read_pickle(path)
    latest = frame.iloc[-1].copy()
    latest["date"] = session
    latest["open"] = float(latest["open"]) * 1.001
    latest["high"] = float(latest["high"]) * 1.001
    latest["low"] = float(latest["low"]) * 1.001
    latest["close"] = float(latest["close"]) * 1.001
    latest["volume"] = float(latest["volume"]) + 1.0
    pd.concat([frame, latest.to_frame().T], ignore_index=True).to_pickle(path)


def _write_latest_scan(cache_root: Path, codes: list[str]) -> str:
    scanned_at = "2026-08-10T16:20:00+09:00"
    (cache_root / "latest_scan.json").write_text(
        json.dumps(
            {
                "schema_version": 3,
                "scanned_at": scanned_at,
                "items": [{"code": code} for code in reversed(codes)],
            }
        ),
        encoding="utf-8",
    )
    return scanned_at


def _profile() -> dict:
    return build_default_shortterm_profile(load_premarket_parameter_config())


def test_partitioned_builder_preserves_groups_and_verifies_global_rows(tmp_path: Path) -> None:
    shadow = _shadow()
    cache_root = tmp_path / "daily"
    cache_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(cache_root, code)
    metadata = [
        {"code": "000001", "name": "one", "group_key": "alpha", "industry": "alpha"},
        {"code": "000002", "name": "two", "group_key": "beta", "industry": "beta"},
        {"code": "000003", "name": "three", "group_key": "beta", "industry": "beta"},
        {"code": "000004", "name": "four", "group_key": "alpha", "industry": "alpha"},
    ]
    destination = tmp_path / "result"

    receipt = build_partitioned_shortterm_feature_tape(
        shadow_payload=shadow,
        metadata_references=[metadata],
        daily_cache_root=cache_root,
        destination=destination,
        selected_profile=_profile(),
        partition_limit=2,
        block_session_count=21,
    )

    manifest = read_feature_tape_set_manifest(
        destination / "manifest.json",
        expected_set_id=receipt["set_id"],
    )
    rows = list(iter_feature_tape_set_rows(destination / "manifest.json"))
    assert receipt["partition_counts"] == [2, 2]
    assert receipt["shadow_universe_artifact_fingerprint"] == shadow["artifact_fingerprint"]
    assert (
        manifest["global_base_identity"]["source_identity_sha256"]
        != ""
    )
    assert receipt["runtime_connected"] is False
    assert receipt["orders_authorized"] is False
    assert len(rows) == manifest["row_count"]
    assert sorted({row["code"] for row in rows}) == shadow["codes"]
    child_codes = [
        json.loads(
            (destination / partition["path"] / "manifest.json").read_text(
                encoding="utf-8"
            )
        )["codes"]
        for partition in manifest["partitions"]
    ]
    assert sorted(child_codes) == [["000001", "000004"], ["000002", "000003"]]
    child_symbol_meta = {
        row["code"]: row
        for partition in manifest["partitions"]
        for row in json.loads(
            (destination / partition["path"] / "manifest.json").read_text(
                encoding="utf-8"
            )
        )["symbol_meta"]
    }
    assert {
        row["code"]: row for row in manifest["global_symbol_meta"]
    } == child_symbol_meta
    assert (destination / RECEIPT_FILENAME).is_file()

    legacy_base_path = tmp_path / "public_shortterm_simulation_base.json"
    materialized = materialize_public_shortterm_simulation_base(
        source_root=destination,
        destination_path=legacy_base_path,
    )
    legacy_base = json.loads(legacy_base_path.read_text(encoding="utf-8"))
    legacy_identity = validate_shortterm_simulation_base_identity(legacy_base)
    assert legacy_base["meta"]["simulation_calculation_identity"] == manifest["global_simulation_meta"]["simulation_calculation_identity"]
    assert set(legacy_base["meta"]["replay_input_fingerprints"]) == set(shadow["codes"])
    assert legacy_base["meta"]["replay_input_fingerprints"] == {
        code: value
        for partition in manifest["partitions"]
        for code, value in json.loads((destination / partition["path"] / "manifest.json").read_text(encoding="utf-8"))["simulation_meta"]["replay_input_fingerprints"].items()
    }
    assert materialized["materialized"] is True
    assert legacy_identity["base_id"] == manifest["global_base_identity"]["base_id"]
    assert legacy_identity["canonical_payload_sha256"] == materialized[
        "canonical_payload_sha256"
    ]
    assert sum(len(row["rows"]) for row in legacy_base["replays"]) == manifest[
        "row_count"
    ]
    original_bytes = legacy_base_path.read_bytes()

    repeated = materialize_public_shortterm_simulation_base(
        source_root=destination,
        destination_path=legacy_base_path,
    )
    assert repeated["materialized"] is False
    assert legacy_base_path.read_bytes() == original_bytes

    def fail_rows(*_args, **_kwargs):
        raise ValueError("synthetic tape decode failure")
        yield {}

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(
            public_tape_packager_module,
            "iter_feature_tape_set_rows",
            fail_rows,
        )
        with pytest.raises(ValueError, match="synthetic tape decode failure"):
            materialize_public_shortterm_simulation_base(
                source_root=destination,
                destination_path=legacy_base_path,
            )
    assert legacy_base_path.read_bytes() == original_bytes


def test_partitioned_builder_is_create_only_and_requires_exact_daily_inventory(
    tmp_path: Path,
) -> None:
    shadow = _shadow()
    cache_root = tmp_path / "daily"
    cache_root.mkdir()
    for code in shadow["codes"][:-1]:
        _write_daily(cache_root, code)
    destination = tmp_path / "result"
    lock_path = destination.with_name(f".{destination.name}.create.lock")

    with pytest.raises(ValueError, match="inventory mismatch"):
        build_partitioned_shortterm_feature_tape(
            shadow_payload=shadow,
            metadata_references=[[]],
            daily_cache_root=cache_root,
            destination=destination,
            selected_profile=_profile(),
            partition_limit=2,
        )
    assert not lock_path.exists()
    _write_daily(cache_root, shadow["codes"][-1])
    destination.mkdir()
    with pytest.raises(ValueError, match="create-only"):
        build_partitioned_shortterm_feature_tape(
            shadow_payload=shadow,
            metadata_references=[[]],
            daily_cache_root=cache_root,
            destination=destination,
            selected_profile=_profile(),
            partition_limit=2,
        )
    assert not lock_path.exists()


def test_partitioned_builder_failure_leaves_no_partial_destination(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shadow = _shadow()
    cache_root = tmp_path / "daily"
    cache_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(cache_root, code)
    destination = tmp_path / "result"
    orphan = tmp_path / ".t-deadbeef"
    orphan.mkdir()
    (orphan / "partial.bin").write_bytes(b"partial")

    def fail_child(**_kwargs):
        raise RuntimeError("synthetic child failure")

    monkeypatch.setattr(
        partitioned_builder_module,
        "_write_and_verify_child_tape",
        fail_child,
    )
    with pytest.raises(RuntimeError, match="synthetic child failure"):
        build_partitioned_shortterm_feature_tape(
            shadow_payload=shadow,
            metadata_references=[[]],
            daily_cache_root=cache_root,
            destination=destination,
            selected_profile=_profile(),
            partition_limit=2,
        )

    assert not destination.exists()
    assert not destination.with_name(f".{destination.name}.create.lock").exists()
    assert not list(tmp_path.glob(".t-*"))


def test_partitioned_builder_uses_the_shared_heavy_operation_lock(
    tmp_path: Path,
) -> None:
    shadow = _shadow()
    cache_root = tmp_path / "daily"
    cache_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(cache_root, code)
    lock_path = tmp_path / "partitioned_heavy_work.lock"
    held = partitioned_builder_module._acquire_heavy_operation_lock(lock_path)
    try:
        with pytest.raises(ValueError, match="heavy operation lock is already held"):
            build_partitioned_shortterm_feature_tape(
                shadow_payload=shadow,
                metadata_references=[[]],
                daily_cache_root=cache_root,
                destination=tmp_path / "result",
                selected_profile=_profile(),
                partition_limit=2,
                heavy_operation_lock_path=lock_path,
            )
    finally:
        partitioned_builder_module._release_heavy_operation_lock(held)


def test_default_aws_partition_geometry_bounds_1985_symbols() -> None:
    metadata = [
        {
            "code": f"{index:06d}",
            "name": f"stock-{index}",
            "group_key": f"group-{index % 23:02d}",
            "rs_group_key": f"industry:group-{index % 23:02d}",
            "rs_score": 0.0,
        }
        for index in range(1, 1_986)
    ]

    partitions = partition_symbol_metadata_by_group(metadata)

    assert len(partitions) == 4
    assert sum(map(len, partitions)) == 1_985
    assert max(map(len, partitions)) <= DEFAULT_AWS_PARTITION_UNIVERSE_COUNT
    group_to_partition: dict[str, int] = {}
    for partition_index, rows in enumerate(partitions):
        for row in rows:
            previous = group_to_partition.setdefault(row["group_key"], partition_index)
            assert previous == partition_index


def test_incremental_catchup_is_bounded_and_requires_identical_calendars(
    tmp_path: Path,
) -> None:
    assert live_tape_module._parse_price_scale_confirmation_args(
        ["210120=2.1408602150537632"]
    ) == {"210120": 2.1408602150537632}
    for invalid in (
        ["210120"],
        ["210120=2", "210120=2.1"],
        ["ABC120=2.1"],
        ["210120=nan"],
    ):
        with pytest.raises(ValueError):
            live_tape_module._parse_price_scale_confirmation_args(invalid)

    daily_root = tmp_path / "daily"
    daily_root.mkdir()
    pd.DataFrame(
        {"date": [f"202608{day:02d}" for day in range(10, 17)]}
    ).to_pickle(daily_root / "000001.pkl")

    with pytest.raises(ValueError, match="bounded session limit"):
        live_tape_module._incremental_catchup_sessions(
            daily_root,
            codes=["000001"],
            previous_session="20260810",
            expected_session="20260816",
        )

    pd.DataFrame({"date": ["20260810", "20260811", "20260812"]}).to_pickle(
        daily_root / "000001.pkl"
    )
    pd.DataFrame({"date": ["20260810", "20260812"]}).to_pickle(
        daily_root / "000002.pkl"
    )
    with pytest.raises(ValueError, match="daily calendars mismatch"):
        live_tape_module._incremental_catchup_sessions(
            daily_root,
            codes=["000001", "000002"],
            previous_session="20260810",
            expected_session="20260812",
        )


def test_explicit_rebase_repairs_noncanonical_history_without_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(active_universe_module, "MINIMUM_LIVE_UNIVERSE_COUNT", 1)
    root = tmp_path.parent / "rebase"
    root.mkdir(exist_ok=True)
    shadow = _shadow()
    metadata = [
        {
            "code": code,
            "name": f"stock-{int(code)}",
            "market": "KOSPI" if int(code) % 2 else "KOSDAQ",
            "group_key": f"group-{int(code) % 2}",
            "industry": f"test-{int(code) % 2}",
            "sub_industry": None,
            "is_etf": False,
        }
        for code in shadow["codes"]
    ]
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-explicit-feature-tape-rebase",
        approved_at=datetime(2026, 8, 10, 3, 0, tzinfo=timezone.utc),
    )
    active_root = root / "active"
    materialize_active_universe(candidate, active_root=active_root, source_shadow=shadow)
    _write_latest_scan(root, shadow["codes"])
    daily_root = root / "daily"
    daily_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(daily_root, code)
    descriptor_path = root / "descriptor.json"
    common = {
        "active_universe_path": active_root / "current.json",
        "daily_cache_root": daily_root,
        "release_root": root / "releases",
        "public_data_root": root / "public",
        "descriptor_path": descriptor_path,
        "partition_limit": 2,
    }
    prepare_live_partitioned_feature_tape(
        **common,
        build_policy="bootstrap",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260810")
    prepare_live_partitioned_feature_tape(**common)

    corrected_path = daily_root / f"{shadow['codes'][0]}.pkl"
    corrected = pd.read_pickle(corrected_path)
    correction_index = corrected.index[corrected["date"].astype(str) == "20260810"][0]
    for field in ("open", "high", "low", "close"):
        corrected.loc[correction_index, field] = (
            float(corrected.loc[correction_index, field]) * 2.14086022
        )
    corrected.to_pickle(corrected_path)
    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260811")

    with pytest.raises(ValueError, match="price scale is not allowed"):
        prepare_live_partitioned_feature_tape(**common)
    with pytest.raises(ValueError, match="rebase confirmation mismatch"):
        prepare_live_partitioned_feature_tape(
            **common,
            build_policy="rebase",
            confirmed_active_universe_artifact_id="wrong",
            confirmed_expensive_full_build=True,
        )
    with pytest.raises(ValueError, match="expensive full build is not confirmed"):
        prepare_live_partitioned_feature_tape(
            **common,
            build_policy="rebase",
            confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        )

    rebased = prepare_live_partitioned_feature_tape(
        **common,
        build_policy="rebase",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    expected_root = (
        root / "releases" / str(candidate["artifact_id"]) / "g-20260811"
    )
    assert Path(rebased["tape_root"]) == expected_root
    assert rebased["rebased"] is True
    assert rebased["orders_authorized"] is False
    receipt = json.loads((expected_root / RECEIPT_FILENAME).read_text(encoding="utf-8"))
    assert receipt["daily_cache_as_of"] == "20260811"
    assert receipt["source_selection_session"] == "20260807"

    reused = prepare_live_partitioned_feature_tape(**common)
    assert reused["incremented"] is False
    assert reused["set_id"] == rebased["set_id"]
    with pytest.raises(ValueError, match="destination already exists"):
        prepare_live_partitioned_feature_tape(
            **common,
            build_policy="rebase",
            confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
            confirmed_expensive_full_build=True,
        )


def test_live_preparation_packages_one_global_set_without_order_authority(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(active_universe_module, "MINIMUM_LIVE_UNIVERSE_COUNT", 1)
    shadow = _shadow()
    metadata = [
        {
            "code": code,
            "name": f"stock-{int(code)}",
            "market": "KOSPI" if int(code) % 2 else "KOSDAQ",
            "group_key": f"group-{int(code) % 2}",
            "industry": f"test-{int(code) % 2}",
            "sub_industry": None,
            "is_etf": False,
        }
        for code in shadow["codes"]
    ]
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-live-partitioned-simulation",
        approved_at=datetime(2026, 8, 10, 3, 0, tzinfo=timezone.utc),
    )
    active_root = tmp_path / "active-universe"
    materialize_active_universe(
        candidate,
        active_root=active_root,
        source_shadow=shadow,
    )
    expected_scan_timestamp = _write_latest_scan(tmp_path, shadow["codes"])
    daily_root = tmp_path / "daily"
    daily_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(daily_root, code)

    descriptor_path = tmp_path / "cache" / "descriptor.json"
    with pytest.raises(ValueError, match="incremental predecessor is unavailable"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=tmp_path / "r",
            public_data_root=tmp_path / "p",
            descriptor_path=descriptor_path,
            partition_limit=2,
        )
    with pytest.raises(ValueError, match="expensive full build is not confirmed"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=tmp_path / "r",
            public_data_root=tmp_path / "p",
            descriptor_path=descriptor_path,
            partition_limit=2,
            build_policy="bootstrap",
            confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        )
    with pytest.raises(ValueError, match="bootstrap confirmation mismatch"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=tmp_path / "r",
            public_data_root=tmp_path / "p",
            descriptor_path=descriptor_path,
            partition_limit=2,
            build_policy="bootstrap",
            confirmed_active_universe_artifact_id="wrong-artifact",
            confirmed_expensive_full_build=True,
        )
    result = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=tmp_path / "r",
        public_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        partition_limit=2,
        build_policy="bootstrap",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    legacy_base_path = descriptor_path.parent / "public_shortterm_simulation_base.json"

    assert result["universe_count"] == 4
    assert result["partition_count"] == 2
    assert result["orders_authorized"] is False
    assert (
        read_feature_tape_set_manifest(Path(result["tape_root"]) / "manifest.json")[
            "global_simulation_meta"
        ]["snapshot_scanned_at"]
        == expected_scan_timestamp
    )
    assert descriptor["universe_count"] == 4
    assert descriptor["membership_fingerprint"] == candidate["membership_fingerprint"]
    assert descriptor["source_shadow_artifact_fingerprint"] == shadow["artifact_fingerprint"]
    assert descriptor["partition_semantics"] == "storage_only_global_session_reducer_required"
    assert descriptor["orders_authorized"] is False
    assert len(descriptor["objects"]) > 2
    assert result["build_policy"] == "bootstrap"
    assert legacy_base_path.is_file()
    initial_legacy_base = json.loads(legacy_base_path.read_text(encoding="utf-8"))
    assert validate_shortterm_simulation_base_identity(initial_legacy_base)[
        "base_id"
    ] == read_feature_tape_set_manifest(
        Path(result["tape_root"]) / "manifest.json"
    )["global_base_identity"]["base_id"]
    first_public_path = Path(descriptor["objects"][0]["path"])
    assert first_public_path.parts[0] == "data"
    assert (tmp_path / "p" / Path(*first_public_path.parts[1:])).is_file()

    quality = _validate_simulation_feature_tape_set(
        tmp_path / "p",
        {"simulation_feature_tape_set": descriptor},
        {
            "meta": {
                "universe_count": 4,
                "membership_fingerprint": candidate["membership_fingerprint"],
            }
        },
        expected_codes=set(shadow["codes"]),
    )
    assert quality["symbol_count"] == 4
    assert quality["partition_count"] == 2

    repeated = package_public_feature_tape_set(
        source_root=Path(result["tape_root"]),
        public_data_root=tmp_path / "p",
        active_universe_path=active_root / "current.json",
        descriptor_path=descriptor_path,
    )
    assert repeated == descriptor

    # The shared cache may retain inactive historical symbols.  They are not
    # part of the sealed active membership and must be ignored; every active
    # symbol remains mandatory.
    _write_daily(daily_root, "999999")
    legacy_base_path.unlink()
    reused = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=tmp_path / "r",
        public_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert reused["built"] is False
    assert reused["build_policy"] == "incremental"
    assert reused["incremented"] is False
    assert legacy_base_path.is_file()
    assert validate_shortterm_simulation_base_identity(
        json.loads(legacy_base_path.read_text(encoding="utf-8"))
    )["base_id"] == initial_legacy_base["base_id"]
    missing_path = daily_root / f"{shadow['codes'][0]}.pkl"
    missing_backup = daily_root / f"{shadow['codes'][0]}.missing"
    missing_path.rename(missing_backup)
    with pytest.raises(ValueError, match="daily cache inventory mismatch"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=tmp_path / "r",
            public_data_root=tmp_path / "p",
            descriptor_path=descriptor_path,
            partition_limit=2,
        )
    missing_backup.rename(missing_path)

    # One old generation without the new source-prefix seal may be migrated
    # only when the operator confirms that exact predecessor set ID.  The
    # unattended morning command never carries this confirmation.
    previous_receipt_path = Path(result["tape_root"]) / RECEIPT_FILENAME
    previous_receipt = json.loads(previous_receipt_path.read_text(encoding="utf-8"))
    previous_receipt.pop("daily_partition_prefix_fingerprints")
    previous_receipt.pop("receipt_id")
    previous_receipt["receipt_id"] = _canonical_hash(previous_receipt)
    previous_receipt_path.write_text(
        json.dumps(
            previous_receipt,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260810")
    with pytest.raises(ValueError, match="exact set confirmation is required"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=tmp_path / "r",
            public_data_root=tmp_path / "p",
            descriptor_path=descriptor_path,
            partition_limit=2,
        )
    incremented = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=tmp_path / "r",
        public_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        partition_limit=2,
        confirmed_unsealed_previous_set_id=result["set_id"],
    )
    assert incremented["incremented"] is True
    assert incremented["built"] is False
    assert incremented["tape_as_of_session"] == "20260810"
    assert incremented["set_id"] != result["set_id"]
    incremental_receipt = json.loads(
        (Path(incremented["tape_root"]) / RECEIPT_FILENAME).read_text(
            encoding="utf-8"
        )
    )
    assert incremental_receipt["previous_source_lineage_verified"] is False
    assert incremental_receipt["operator_confirmed_unsealed_previous"] is True

    (daily_root / "999999.pkl").unlink()
    full_new_root = tmp_path / "full-new"
    new_shadow = _shadow("20260810")
    build_partitioned_shortterm_feature_tape(
        shadow_payload=new_shadow,
        metadata_references=[candidate["rows"]],
        daily_cache_root=daily_root,
        destination=full_new_root,
        selected_profile=_profile(),
        partition_limit=2,
    )
    incremental_rows = list(
        iter_feature_tape_set_rows(Path(incremented["tape_root"]) / "manifest.json")
    )
    full_rows = list(iter_feature_tape_set_rows(full_new_root / "manifest.json"))
    assert incremental_rows == full_rows

    repeated_increment = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=tmp_path / "r",
        public_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert repeated_increment["incremented"] is False
    assert repeated_increment["set_id"] == incremented["set_id"]

    reapproved = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-live-partitioned-simulation-reapproved",
        approved_at=datetime(2026, 8, 11, 3, 0, tzinfo=timezone.utc),
    )
    materialize_active_universe(
        reapproved,
        active_root=active_root,
        source_shadow=shadow,
    )
    reused_after_reapproval = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=tmp_path / "r",
        public_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert reused_after_reapproval["built"] is False
    assert reused_after_reapproval["active_universe_artifact_id"] == reapproved["artifact_id"]
    assert reused_after_reapproval["tape_source_active_universe_artifact_id"] == candidate["artifact_id"]

    changed_metadata = [dict(row) for row in metadata]
    changed_metadata[0]["group_key"] = "changed-group"
    changed = build_active_universe_candidate(
        shadow,
        metadata_references=[changed_metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-live-partitioned-simulation-metadata-change",
        approved_at=datetime(2026, 8, 11, 4, 0, tzinfo=timezone.utc),
    )
    materialize_active_universe(
        changed,
        active_root=active_root,
        source_shadow=shadow,
    )
    with pytest.raises(ValueError, match="incremental predecessor is unavailable"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=tmp_path / "r",
            public_data_root=tmp_path / "p",
            descriptor_path=descriptor_path,
            partition_limit=2,
        )

    # Restore the compatible active membership and prove that a valid but
    # non-uniform predecessor correction automatically rebases only the public
    # simulation lineage.
    materialize_active_universe(
        candidate,
        active_root=active_root,
        source_shadow=shadow,
    )
    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260811")
    changed_path = daily_root / f"{shadow['codes'][0]}.pkl"
    changed_frame = pd.read_pickle(changed_path)
    predecessor_index = changed_frame.index[
        changed_frame["date"].astype(str) == "20260810"
    ][0]
    changed_frame.loc[predecessor_index, "close"] = (
        float(changed_frame.loc[predecessor_index, "close"]) + 1.0
    )
    changed_frame.to_pickle(changed_path)
    automatically_rebased = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=tmp_path / "r",
        public_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert automatically_rebased["rebased"] is True
    assert automatically_rebased["orders_authorized"] is False

    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260812")
    resumed = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=tmp_path / "r",
        public_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert resumed["incremented_sessions"] == ["20260812"]
    assert resumed["rebased"] is False


def _build_live_preparation_fixture(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[dict, dict, Path, Path, Path, Path, Path]:
    monkeypatch.setattr(active_universe_module, "MINIMUM_LIVE_UNIVERSE_COUNT", 1)
    shadow = _shadow()
    metadata = [
        {
            "code": code,
            "name": f"stock-{int(code)}",
            "market": "KOSPI" if int(code) % 2 else "KOSDAQ",
            "group_key": f"group-{int(code) % 2}",
            "industry": f"test-{int(code) % 2}",
            "sub_industry": None,
            "is_etf": False,
        }
        for code in shadow["codes"]
    ]
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-live-auto-recovery",
        approved_at=datetime(2026, 8, 10, 3, 0, tzinfo=timezone.utc),
    )
    active_root = root / "active"
    materialize_active_universe(candidate, active_root=active_root, source_shadow=shadow)
    _write_latest_scan(root, shadow["codes"])
    daily_root = root / "daily"
    daily_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(daily_root, code)
    return (
        shadow,
        candidate,
        active_root,
        daily_root,
        root / "releases",
        root / "public",
        root / "descriptor.json",
    )


def test_same_session_correction_rebuilds_once_then_reuses(tmp_path, monkeypatch):
    root = tmp_path.parent / "same-day-score-cache"
    root.mkdir()
    shadow, candidate, active_root, daily_root, release_root, public_root, descriptor = _build_live_preparation_fixture(root, monkeypatch)
    common = dict(active_universe_path=active_root / "current.json", daily_cache_root=daily_root,
                  release_root=release_root, public_data_root=public_root, descriptor_path=descriptor, partition_limit=2)
    bootstrap = dict(build_policy="bootstrap", confirmed_active_universe_artifact_id=candidate["artifact_id"],
                     confirmed_expensive_full_build=True)
    initial = prepare_live_partitioned_feature_tape(**common, **bootstrap)
    with monkeypatch.context() as patched:
        patched.setattr(live_tape_module, "build_partitioned_shortterm_feature_tape", lambda **kwargs: pytest.fail("unchanged tape rebuilt"))
        assert prepare_live_partitioned_feature_tape(**common)["tape_root"] == initial["tape_root"]
    path = daily_root / f"{shadow['codes'][0]}.pkl"
    frame = pd.read_pickle(path)
    frame.loc[frame.index[-5], "volume"] *= 1.1
    frame.to_pickle(path)
    with pytest.raises(ValueError, match="bootstrap inputs changed"):
        prepare_live_partitioned_feature_tape(**common, **bootstrap)
    with pytest.raises(ValueError, match="reuse-only cannot rebuild"):
        prepare_live_partitioned_feature_tape(**common, build_policy="reuse-only")
    repaired = prepare_live_partitioned_feature_tape(**common)
    assert repaired["recovery_mode"] == "automatic_same_session_cached_rebase"
    assert repaired["rebased"] is True and repaired["orders_authorized"] is False
    assert Path(initial["tape_root"]).is_dir()
    with monkeypatch.context() as patched:
        patched.setattr(live_tape_module, "build_partitioned_shortterm_feature_tape", lambda **kwargs: pytest.fail("repaired tape rebuilt"))
        assert prepare_live_partitioned_feature_tape(**common)["tape_root"] == repaired["tape_root"]
    # The same-day cache repair must not bypass existing price-scale safety.
    frame.loc[:, ["open", "high", "low", "close"]] *= 0.6
    frame.to_pickle(path)
    with pytest.raises(ValueError, match="price scale is not allowed"):
        prepare_live_partitioned_feature_tape(**common)
    assert Path(repaired["tape_root"]).is_dir()
    frame.loc[:, ["open", "high", "low", "close"]] /= 0.6
    frame.loc[frame.index[-1], "close"] *= 0.7
    frame.to_pickle(path)
    with pytest.raises(ValueError, match="price scale is not uniform"):
        prepare_live_partitioned_feature_tape(**common)
    assert Path(repaired["tape_root"]).is_dir()


def test_live_preparation_catches_up_multiple_missing_sessions_in_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path.parent / "multi-catch-up"
    root.mkdir()
    (
        shadow,
        candidate,
        active_root,
        daily_root,
        release_root,
        public_root,
        descriptor_path,
    ) = _build_live_preparation_fixture(root, monkeypatch)
    initial = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
        build_policy="bootstrap",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    for session in ("20260810", "20260811"):
        for code in shadow["codes"]:
            _append_daily_session(daily_root, code, session)

    caught_up = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
    )

    assert caught_up["incremented"] is True
    assert caught_up["incremented_sessions"] == ["20260810", "20260811"]
    assert caught_up["rebased"] is False
    assert caught_up["orders_authorized"] is False
    assert Path(caught_up["tape_root"]).name == "g-20260811"
    assert (Path(caught_up["tape_root"]).parent / "g-20260810").is_dir()
    manifest = read_feature_tape_set_manifest(
        Path(caught_up["tape_root"]) / "manifest.json"
    )
    assert manifest["sessions"][-3:] == ["20260807", "20260810", "20260811"]
    assert caught_up["set_id"] != initial["set_id"]

    reused = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert reused["set_id"] == caught_up["set_id"]
    assert reused["incremented"] is False
    assert reused["incremented_sessions"] == []
    assert reused["rebased"] is False


def test_live_preparation_rebases_incompatible_public_lineage_automatically(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path.parent / "auto-rebase"
    root.mkdir()
    (
        shadow,
        candidate,
        active_root,
        daily_root,
        release_root,
        public_root,
        descriptor_path,
    ) = _build_live_preparation_fixture(root, monkeypatch)
    prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
        build_policy="bootstrap",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260810")
    prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
    )

    corrected_path = daily_root / f"{shadow['codes'][0]}.pkl"
    corrected = pd.read_pickle(corrected_path)
    corrected.loc[corrected.index[-1], "close"] = (
        float(corrected.loc[corrected.index[-1], "close"]) * 1.005
    )
    corrected.to_pickle(corrected_path)
    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260811")

    rebased = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    receipt = json.loads(
        (Path(rebased["tape_root"]) / RECEIPT_FILENAME).read_text(encoding="utf-8")
    )
    assert rebased["rebased"] is True
    assert rebased["incremented"] is False
    assert rebased["incremented_sessions"] == []
    assert rebased["recovery_mode"] == "automatic_public_lineage_rebase"
    assert rebased["public_simulation_only"] is True
    assert rebased["orders_authorized"] is False
    assert receipt["research_only"] is True
    assert receipt["runtime_connected"] is False
    assert receipt["orders_authorized"] is False
    assert receipt["daily_cache_as_of"] == "20260811"

    reused = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert reused["set_id"] == rebased["set_id"]
    assert reused["rebased"] is False
    assert reused["recovery_mode"] == "reuse"


def test_live_preparation_rejects_inconsistent_source_calendars(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path.parent / "calendar-mismatch"
    root.mkdir()
    (
        shadow,
        candidate,
        active_root,
        daily_root,
        release_root,
        public_root,
        descriptor_path,
    ) = _build_live_preparation_fixture(root, monkeypatch)
    prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
        build_policy="bootstrap",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    for code in shadow["codes"][:-1]:
        _append_daily_session(daily_root, code, "20260810")

    with pytest.raises(
        live_tape_module.DailyCacheCalendarMismatchError,
        match="daily cache calendars do not agree",
    ) as raised:
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=release_root,
            public_data_root=public_root,
            descriptor_path=descriptor_path,
            partition_limit=2,
        )
    assert raised.value.modal_session == "20260810"
    assert raised.value.modal_count == len(shadow["codes"]) - 1
    assert raised.value.mismatched_count == 1
    assert raised.value.mismatched_sample == [shadow["codes"][-1]]
    assert not list(release_root.rglob("g-20260810"))


def test_daily_increment_rebases_only_allowed_uniform_corporate_action_prices(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(active_universe_module, "MINIMUM_LIVE_UNIVERSE_COUNT", 1)
    # Keep nested tape temp paths below the Windows legacy MAX_PATH boundary.
    root = tmp_path.parent / "corp"
    root.mkdir(exist_ok=True)
    shadow = _shadow()
    metadata = [
        {
            "code": code,
            "name": f"stock-{int(code)}",
            "market": "KOSPI" if int(code) % 2 else "KOSDAQ",
            "group_key": f"group-{int(code) % 2}",
            "industry": f"test-{int(code) % 2}",
            "sub_industry": None,
            "is_etf": False,
        }
        for code in shadow["codes"]
    ]
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-corporate-action-increment",
        approved_at=datetime(2026, 8, 10, 3, 0, tzinfo=timezone.utc),
    )
    active_root = root / "active"
    materialize_active_universe(candidate, active_root=active_root, source_shadow=shadow)
    _write_latest_scan(root, shadow["codes"])
    daily_root = root / "daily"
    daily_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(daily_root, code)
    rights_code = shadow["codes"][1]
    rights_path = daily_root / f"{rights_code}.pkl"
    rights_frame = pd.read_pickle(rights_path)
    for field in ("open", "high", "low", "close"):
        rights_frame[field] = rights_frame[field].astype(float) * 100.0
    rights_frame.to_pickle(rights_path)
    descriptor_path = root / "descriptor.json"
    built = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=root / "releases",
        public_data_root=root / "public",
        descriptor_path=descriptor_path,
        partition_limit=2,
        build_policy="bootstrap",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260810")
    first_increment = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=root / "releases",
        public_data_root=root / "public",
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert first_increment["set_id"] != built["set_id"]
    prior_rows = {
        (str(row["session"]), str(row["code"])): row
        for row in iter_feature_tape_set_rows(
            Path(first_increment["tape_root"]) / "manifest.json"
        )
    }

    scaled_code = shadow["codes"][0]
    scaled_path = daily_root / f"{scaled_code}.pkl"
    scaled_frame = pd.read_pickle(scaled_path)
    for field in ("open", "high", "low", "close"):
        scaled_frame[field] = scaled_frame[field].astype(float) * 2.0
    rounded_history_index = scaled_frame.index[
        scaled_frame["date"].astype(str) == "20260807"
    ][0]
    exact_scaled_history_high = float(scaled_frame.loc[rounded_history_index, "high"])
    rounded_scaled_history_high = float(round(exact_scaled_history_high))
    scaled_frame.loc[rounded_history_index, "high"] = rounded_scaled_history_high + 3.1
    scaled_frame.to_pickle(scaled_path)
    rights_frame = pd.read_pickle(rights_path)
    for field in ("open", "high", "low", "close"):
        rights_frame[field] = rights_frame[field].astype(float) * (10.0 / 11.0)
    rights_frame.to_pickle(rights_path)
    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260811")

    with pytest.raises(ValueError, match="price scale history changed"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=root / "releases",
            public_data_root=root / "public",
            descriptor_path=descriptor_path,
            partition_limit=2,
        )
    scaled_frame = pd.read_pickle(scaled_path)
    scaled_frame.loc[rounded_history_index, "high"] = rounded_scaled_history_high + 2.9
    scaled_frame.to_pickle(scaled_path)

    rebased = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=root / "releases",
        public_data_root=root / "public",
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    receipt = json.loads(
        (Path(rebased["tape_root"]) / RECEIPT_FILENAME).read_text(encoding="utf-8")
    )
    audits = receipt["daily_prefix_drift_audits"]
    audit = next(
        item
        for item in audits
        if scaled_code in item["corporate_action_price_scales"]
    )
    assert receipt["build_mode"] == "append_one_session_reencode_v2"
    assert audit["corporate_action_price_scales"][scaled_code] == pytest.approx(2.0)
    rights_audit = next(
        item
        for item in audits
        if rights_code in item["corporate_action_price_scales"]
    )
    assert rights_audit["corporate_action_price_scales"][rights_code] == pytest.approx(
        10.0 / 11.0,
        rel=5e-4,
    )
    assert rights_audit["corporate_action_prices_rebased"] is True
    assert audit["corporate_action_prices_rebased"] is True
    assert audit["point_in_time_score_rows_preserved"] is True
    assert audit["validated_history_row_counts"][scaled_code] > 0
    assert rights_audit["validated_history_row_counts"][rights_code] > 0
    assert partitioned_builder_module._is_allowed_volume_pattern_drift(
        {"vol_ratio", "quality_score", "total_score", "pattern_score"}
    )
    assert not partitioned_builder_module._is_allowed_volume_pattern_drift(
        {"quality_score", "total_score", "pattern_score"}
    )
    assert not partitioned_builder_module._is_allowed_volume_pattern_drift(
        {"vol_ratio", "pattern_score", "trade_side"}
    )
    production_boundary_drift = {
        "atr",
        "close",
        "gap20",
        "high",
        "low",
        "open",
        "pattern_score",
        "quality_score",
        "rs_gap",
        "similarity",
        "total_score",
        "vol_ratio",
    }
    assert partitioned_builder_module._is_allowed_corporate_action_boundary_drift(
        production_boundary_drift
    )
    assert not partitioned_builder_module._is_allowed_corporate_action_boundary_drift(
        production_boundary_drift | {"trade_side"}
    )

    rebased_rows = {
        (str(row["session"]), str(row["code"])): row
        for row in iter_feature_tape_set_rows(
            Path(rebased["tape_root"]) / "manifest.json"
        )
    }
    common_sessions = sorted(
        session
        for session, code in prior_rows
        if code == scaled_code and (session, code) in rebased_rows
    )
    assert len(common_sessions) == sum(
        1 for _, code in prior_rows if code == scaled_code
    )
    for session in common_sessions:
        before = prior_rows[(session, scaled_code)]
        after = rebased_rows[(session, scaled_code)]
        for field in ("open", "high", "low", "close", "stop_loss", "target_1"):
            if before[field] is None:
                assert after[field] is None
            else:
                assert after[field] == pytest.approx(float(before[field]) * 2.0)
        for field in (
            "total_score",
            "pattern_score",
            "rs_score",
            "rs_gap",
            "similarity",
            "quality_score",
            "atr",
            "gap20",
            "gap60",
            "vol_ratio",
        ):
            assert after[field] == before[field]

    # A uniform but noncanonical consolidation scale still fails closed unless
    # the operator confirms that exact code/factor for this incremental repair.
    confirmed_factor = 2.1408602150537632
    scaled_frame = pd.read_pickle(scaled_path)
    scaled_frame.loc[rounded_history_index, "high"] = exact_scaled_history_high
    for field in ("open", "high", "low", "close"):
        scaled_frame[field] = scaled_frame[field].astype(float) * confirmed_factor
    scaled_frame.to_pickle(scaled_path)
    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260812")
    with pytest.raises(ValueError, match="confirmation does not match"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=root / "releases",
            public_data_root=root / "public",
            descriptor_path=descriptor_path,
            partition_limit=2,
            confirmed_price_scales={scaled_code: 2.0},
        )
    confirmed = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=root / "releases",
        public_data_root=root / "public",
        descriptor_path=descriptor_path,
        partition_limit=2,
        confirmed_price_scales={scaled_code: confirmed_factor},
    )
    confirmed_receipt = json.loads(
        (Path(confirmed["tape_root"]) / RECEIPT_FILENAME).read_text(encoding="utf-8")
    )
    assert confirmed_receipt["operator_confirmed_price_scales"] == {
        scaled_code: confirmed_factor
    }
    confirmed_audit = next(
        item
        for item in confirmed_receipt["daily_prefix_drift_audits"]
        if scaled_code in item["corporate_action_price_scales"]
    )
    assert confirmed_audit["operator_confirmed_price_scales"] == {
        scaled_code: confirmed_factor
    }
    assert confirmed_audit["corporate_action_price_scales"][scaled_code] == pytest.approx(
        confirmed_factor,
        rel=1e-6,
    )
    partition_index = int(confirmed_audit["partition_index"])
    previous_set_manifest = read_feature_tape_set_manifest(
        Path(rebased["tape_root"]) / "manifest.json"
    )
    confirmed_set_manifest = read_feature_tape_set_manifest(
        Path(confirmed["tape_root"]) / "manifest.json"
    )
    previous_partition = next(
        partition
        for partition in previous_set_manifest["partitions"]
        if scaled_code
        in read_feature_tape_manifest(
            Path(rebased["tape_root"]) / partition["path"]
        )["codes"]
    )
    confirmed_partition = next(
        partition
        for partition in confirmed_set_manifest["partitions"]
        if scaled_code
        in read_feature_tape_manifest(
            Path(confirmed["tape_root"]) / partition["path"]
        )["codes"]
    )
    confirmed_child = read_feature_tape_manifest(
        Path(confirmed["tape_root"]) / confirmed_partition["path"]
    )
    expected_source_identity = _canonical_hash(
        {
            "contract": "partitioned-feature-incremental-source-v1",
            "previous_tape_id": previous_partition["tape_id"],
            "previous_session": confirmed_receipt["previous_session"],
            "new_session": confirmed_receipt["daily_cache_as_of"],
            "daily_prefix_fingerprint": confirmed_receipt[
                "daily_partition_prefix_fingerprints"
            ][partition_index],
            "prefix_drift_audit": confirmed_audit,
        }
    )
    assert (
        confirmed_child["base_identity"]["source_identity_sha256"]
        == expected_source_identity
    )
    with pytest.raises(ValueError, match="confirmation was not used"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=root / "releases",
            public_data_root=root / "public",
            descriptor_path=descriptor_path,
            partition_limit=2,
            confirmed_price_scales={scaled_code: confirmed_factor},
        )


def test_unsealed_full_generation_is_adopted_once_then_increments_unattended(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Keep nested tape temp paths below the Windows legacy MAX_PATH boundary.
    root = tmp_path.parent / "adopt"
    root.mkdir()
    monkeypatch.setattr(active_universe_module, "MINIMUM_LIVE_UNIVERSE_COUNT", 1)
    shadow = _shadow()
    metadata = [
        {
            "code": code,
            "name": f"stock-{int(code)}",
            "market": "KOSPI" if int(code) % 2 else "KOSDAQ",
            "group_key": f"group-{int(code) % 2}",
            "industry": f"test-{int(code) % 2}",
            "sub_industry": None,
            "is_etf": False,
        }
        for code in shadow["codes"]
    ]
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-source-seal-adoption",
        approved_at=datetime(2026, 8, 10, 3, 0, tzinfo=timezone.utc),
    )
    active_root = root / "u"
    materialize_active_universe(candidate, active_root=active_root, source_shadow=shadow)
    _write_latest_scan(root, shadow["codes"])
    daily_root = root / "d"
    daily_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(daily_root, code)
    release_root = root / "r"
    public_root = root / "p"
    descriptor_path = root / "x.json"
    built = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
        build_policy="bootstrap",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    legacy_receipt_path = Path(built["tape_root"]) / RECEIPT_FILENAME
    legacy_receipt = json.loads(legacy_receipt_path.read_text(encoding="utf-8"))
    legacy_receipt.pop("daily_partition_prefix_fingerprints")
    legacy_receipt.pop("receipt_id")
    legacy_receipt["receipt_id"] = _canonical_hash(legacy_receipt)
    legacy_receipt_path.write_text(
        json.dumps(
            legacy_receipt,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="adoption predecessor is invalid"):
        prepare_live_partitioned_feature_tape(
            active_universe_path=active_root / "current.json",
            daily_cache_root=daily_root,
            release_root=release_root,
            public_data_root=public_root,
            descriptor_path=descriptor_path,
            partition_limit=2,
            build_policy="adopt-unsealed",
            confirmed_unsealed_previous_set_id="0" * 64,
        )
    adopted = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
        build_policy="adopt-unsealed",
        confirmed_unsealed_previous_set_id=built["set_id"],
    )
    adopted_root = Path(adopted["tape_root"])
    adopted_receipt = json.loads(
        (adopted_root / RECEIPT_FILENAME).read_text(encoding="utf-8")
    )
    assert adopted["source_seal_adopted"] is True
    assert adopted["set_id"] != built["set_id"]
    assert adopted_root.name == "g-20260807"
    assert adopted_receipt["build_mode"] == "seal_existing_generation_source_v1"
    assert len(adopted_receipt["daily_partition_prefix_fingerprints"]) == 2
    assert "daily_partition_prefix_fingerprints" not in json.loads(
        legacy_receipt_path.read_text(encoding="utf-8")
    )

    reused = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    assert reused["tape_root"] == str(adopted_root)
    assert reused["incremented"] is False

    for code in shadow["codes"]:
        _append_daily_session(daily_root, code, "20260810")
    incremented = prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=release_root,
        public_data_root=public_root,
        descriptor_path=descriptor_path,
        partition_limit=2,
    )
    incremental_receipt = json.loads(
        (Path(incremented["tape_root"]) / RECEIPT_FILENAME).read_text(
            encoding="utf-8"
        )
    )
    assert incremented["incremented"] is True
    assert incremental_receipt["previous_source_lineage_verified"] is True
    assert incremental_receipt["operator_confirmed_unsealed_previous"] is False


def test_typescript_loader_merges_packaged_partitions_before_simulation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    monkeypatch.setattr(active_universe_module, "MINIMUM_LIVE_UNIVERSE_COUNT", 1)
    shadow = _shadow()
    metadata = [
        {
            "code": code,
            "name": f"stock-{int(code)}",
            "market": "KOSPI" if int(code) % 2 else "KOSDAQ",
            "group_key": f"group-{int(code) % 2}",
            "industry": f"test-{int(code) % 2}",
            "sub_industry": None,
            "is_etf": False,
        }
        for code in shadow["codes"]
    ]
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-typescript-partitioned-simulation",
        approved_at=datetime(2026, 8, 10, 3, 0, tzinfo=timezone.utc),
    )
    active_root = tmp_path / "a"
    materialize_active_universe(
        candidate,
        active_root=active_root,
        source_shadow=shadow,
    )
    _write_latest_scan(tmp_path, shadow["codes"])
    daily_root = tmp_path / "d"
    daily_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(daily_root, code)
    descriptor_path = tmp_path / "c" / "descriptor.json"
    prepare_live_partitioned_feature_tape(
        active_universe_path=active_root / "current.json",
        daily_cache_root=daily_root,
        release_root=tmp_path / "r",
        public_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        partition_limit=2,
        build_policy="bootstrap",
        confirmed_active_universe_artifact_id=str(candidate["artifact_id"]),
        confirmed_expensive_full_build=True,
    )
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    payloads = {
        "/data/manifest.json": base64.b64encode(
            json.dumps({"simulation_feature_tape_set": descriptor}).encode("utf-8")
        ).decode("ascii")
    }
    for row in descriptor["objects"]:
        relative = Path(row["path"])
        source = tmp_path / "p" / Path(*relative.parts[1:])
        payloads[f"/{row['path']}"] = base64.b64encode(source.read_bytes()).decode("ascii")

    public_web = Path(__file__).resolve().parents[1] / "public-web"
    output = tmp_path / "compiled"
    compile_result = subprocess.run(
        [
            "node",
            str(public_web / "node_modules" / "typescript" / "bin" / "tsc"),
            "-p",
            str(public_web / "tsconfig.json"),
            "--noEmit",
            "false",
            "--outDir",
            str(output),
        ],
        cwd=public_web,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert compile_result.returncode == 0, compile_result.stdout + compile_result.stderr
    loader_path = next(output.rglob("staticFeatureTapeSet.js"))
    script = r"""
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const decode = (value) => Uint8Array.from(Buffer.from(value, 'base64'));
globalThis.fetch = async (request) => {
  const path = String(request);
  const payload = input.payloads[path];
  return payload
    ? new Response(decode(payload), { status: 200 })
    : new Response('missing', { status: 404 });
};
const api = await import(process.argv[1]);
const source = await api.fetchStaticShorttermFeatureTapeSet();
if (!source) throw new Error('source missing');
const block = await source.provider.readBlock(source.provider.metadata.blocks.length - 1);
process.stdout.write(JSON.stringify({
  identity: source.identity,
  runtimeConnected: source.runtimeConnected,
  partitionCount: source.provider.partitionCount,
  universeCount: source.provider.metadata.symbol_meta.length,
  rowCodes: [...new Set(block.rows.map((row) => row.code))].sort(),
}));
"""
    run = subprocess.run(
        ["node", "--input-type=module", "-e", script, loader_path.as_uri()],
        cwd=public_web,
        input=json.dumps({"payloads": payloads}),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert run.returncode == 0, run.stdout + run.stderr
    observed = json.loads(run.stdout)
    assert observed == {
        "identity": descriptor["set_id"],
        "runtimeConnected": False,
        "partitionCount": 2,
        "universeCount": 4,
        "rowCodes": shadow["codes"],
    }
    summary = _summarize_partitioned_feature_tape(
        project_root=Path(__file__).resolve().parents[1],
        staged_data_root=tmp_path / "p",
        descriptor_path=descriptor_path,
        query={
            "window": "1m",
            "industry": "all",
            "top_n": 2,
            "min_total_score": 50,
            "score_preset": "custom",
            "score_weights": {"rs": 45, "chart": 35, "quality": 20},
        },
        timeout=180,
    )
    assert summary["meta"]["universe_count"] == 4
    assert summary["coverage"]["excluded_symbols"] == 0
    assert set(summary["models"]) == {
        "recommendation_lifecycle",
        "recommendation_plan_guard",
    }
