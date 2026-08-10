from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from domains.recommendation.shortterm_feature_tape_set import (
    iter_feature_tape_set_rows,
    read_feature_tape_set_manifest,
)
from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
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


def _shadow() -> dict:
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
                "latest_session": "20260807",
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
        history_source=_source("kiwoom_daily", history, as_of="20260807"),
        selection_session="20260807",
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


def _profile() -> dict:
    return build_default_shortterm_profile(load_premarket_parameter_config())


def test_partitioned_builder_preserves_groups_and_verifies_global_rows(tmp_path: Path) -> None:
    shadow = _shadow()
    cache_root = tmp_path / "daily"
    cache_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(cache_root, code)
    metadata = [
        {"code": "000001", "name": "one", "group_key": "alpha"},
        {"code": "000002", "name": "two", "group_key": "beta"},
        {"code": "000003", "name": "three", "group_key": "beta"},
        {"code": "000004", "name": "four", "group_key": "alpha"},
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


def test_default_aws_partition_geometry_bounds_1985_symbols() -> None:
    metadata = [
        {
            "code": f"{index:06d}",
            "name": f"stock-{index}",
            "group_key": f"group-{index % 23:02d}",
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
