from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import refresh_public_scan_partitioned_via_rest as partitioned_scan
from storage.snapshot_store import load_snapshot_json, save_snapshot_json
from scripts.refresh_public_scan_partitioned_via_rest import (
    merge_partition_snapshots,
    partition_live_universe_rows,
)
from shared.models.recommendation import (
    RecommendationRowData,
    RecommendationSnapshot,
    RecommendationWeights,
)


def _row(code: str, score: float, group: str) -> RecommendationRowData:
    return RecommendationRowData(
        rank=1,
        total_score=score,
        signal_state="NEUTRAL",
        code=code,
        name=code,
        group_key=group,
        pattern_name="NONE",
        pattern_score=score,
        rs_score=score,
        quality_score=score,
        reason="test",
    )


def test_live_scan_partitions_keep_official_rs_industries_intact() -> None:
    rows = [
        {"code": "000006", "name": "6", "group_key": "z", "industry": None, "marker": 6},
        {"code": "000002", "name": "2", "group_key": "b", "industry": "소프트웨어 개발업"},
        {"code": "000001", "name": "1", "group_key": "a", "industry": "소프트웨어  개발업", "marker": 1},
        {"code": "000003", "name": "3", "group_key": "a", "industry": "전자부품 제조업"},
        {"code": "000005", "name": "5", "group_key": "c", "industry": None},
        {"code": "000004", "name": "4", "group_key": "c", "industry": "전자부품 제조업"},
    ]

    partitions = partition_live_universe_rows(rows, partition_limit=3)
    by_code = {
        str(row["code"]): index
        for index, partition in enumerate(partitions)
        for row in partition
    }

    assert [len(partition) for partition in partitions] == [3, 3]
    assert by_code["000001"] == by_code["000002"]
    assert by_code["000003"] == by_code["000004"]
    flattened = {
        str(row["code"]): row for partition in partitions for row in partition
    }
    assert flattened == {str(row["code"]): row for row in rows}


def test_live_scan_partitions_isolate_each_missing_industry_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {"code": "000002", "name": "2", "group_key": "legacy-a", "industry": None},
        {"code": "000001", "name": "1", "group_key": "legacy-b", "industry": ""},
    ]
    captured: list[dict[str, object]] = []

    def capture_planning_rows(
        symbol_meta: list[dict[str, object]], *, partition_limit: int
    ) -> list[list[dict[str, object]]]:
        assert partition_limit == 3
        captured.extend(symbol_meta)
        return [symbol_meta]

    monkeypatch.setattr(
        partitioned_scan,
        "partition_symbol_metadata_by_group",
        capture_planning_rows,
    )

    partitions = partition_live_universe_rows(rows, partition_limit=3)

    assert [row["code"] for row in captured] == ["000001", "000002"]
    assert [row["rs_group_key"] for row in captured] == [
        "unclassified_000001",
        "unclassified_000002",
    ]
    assert {str(row["code"]): row for row in partitions[0]} == {
        str(row["code"]): row for row in rows
    }


@pytest.mark.parametrize(
    "rows",
    [
        [
            {"code": "000001", "name": "1", "group_key": "a"},
            {"code": "000001", "name": "duplicate", "group_key": "b"},
        ],
        [{"code": "invalid", "name": "1", "group_key": "a"}],
    ],
)
def test_live_scan_partitions_reject_invalid_membership(
    rows: list[dict[str, object]],
) -> None:
    with pytest.raises(ValueError):
        partition_live_universe_rows(rows, partition_limit=3)


@pytest.mark.parametrize("partition_limit", [0, 1_001])
def test_live_scan_partitions_reject_invalid_limits(partition_limit: int) -> None:
    with pytest.raises(ValueError):
        partition_live_universe_rows(
            [{"code": "000001", "name": "1", "group_key": "a"}],
            partition_limit=partition_limit,
        )


def test_live_scan_partitions_reject_an_official_industry_over_one_partition() -> None:
    rows = [
        {
            "code": f"{index:06d}",
            "name": str(index),
            "group_key": f"legacy-{index % 11}",
            "industry": "동일 업종",
        }
        for index in range(1, 627)
    ]

    with pytest.raises(ValueError, match="group exceeds one partition"):
        partition_live_universe_rows(rows, partition_limit=625)


def test_live_scan_partitions_exact_1984_geometry_without_splitting_industries() -> None:
    rows: list[dict[str, object]] = []
    for index in range(1_984, 0, -1):
        industry = f"industry-{index % 150:03d}" if index > 84 else None
        rows.append(
            {
                "code": f"{index:06d}",
                "name": str(index),
                "group_key": f"legacy-{index % 29}",
                "industry": industry,
                "marker": index,
            }
        )

    partitions = partition_live_universe_rows(rows, partition_limit=625)
    flattened = [row for partition in partitions for row in partition]
    by_industry: dict[str, set[int]] = {}
    for partition_index, partition in enumerate(partitions):
        for row in partition:
            industry = str(row.get("industry") or "").strip()
            if industry:
                by_industry.setdefault(industry, set()).add(partition_index)

    assert [len(partition) for partition in partitions] == [496, 496, 496, 496]
    assert len({str(row["code"]) for row in flattened}) == 1_984
    assert all(len(partition_indexes) == 1 for partition_indexes in by_industry.values())
    assert {str(row["code"]): row for row in flattened} == {
        str(row["code"]): row for row in rows
    }


def test_partitioned_scan_creates_daily_report_parent_before_children(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        {"code": "000001", "name": "1", "group_key": "a"},
        {"code": "000002", "name": "2", "group_key": "b"},
    ]
    monkeypatch.setattr(
        partitioned_scan,
        "load_tradable_core_reference_rows",
        lambda _path: rows,
    )

    child_paths: list[Path] = []

    def fake_run(command: list[str], **_kwargs: object) -> SimpleNamespace:
        child_path = Path(command[command.index("--output-snapshot") + 1])
        child_path.write_text("{}\n", encoding="utf-8")
        child_paths.append(child_path)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(partitioned_scan.subprocess, "run", fake_run)
    monkeypatch.setattr(
        partitioned_scan,
        "merge_partition_snapshots",
        lambda paths, **_kwargs: {"ok": True, "child_count": len(paths)},
    )

    report = tmp_path / "reports" / "daily.json"
    result = partitioned_scan.run_partitioned_scan(
        env_file=tmp_path / "market.env",
        universe_path=tmp_path / "universe.json",
        expected_count=2,
        partition_limit=1,
        output_path=tmp_path / "output" / "latest_scan.json",
        daily_refresh_report=report,
        progress_every=1,
    )

    assert report.parent.is_dir()
    assert len(child_paths) == 2
    assert result == {"ok": True, "child_count": 2}


def test_partition_snapshots_merge_to_one_global_ranking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(partitioned_scan, "ROOT", tmp_path)
    weights = RecommendationWeights(rs=45, pattern=40, quality=15)
    first = RecommendationSnapshot(
        scanned_at="2026-08-12T09:10:00+09:00",
        weights=weights,
        items=[_row("000001", 50, "a"), _row("000002", 80, "a")],
    )
    second = RecommendationSnapshot(
        scanned_at="2026-08-12T09:20:00+09:00",
        weights=weights,
        items=[_row("000003", 90, "b"), _row("000004", 60, "c")],
    )
    paths = [tmp_path / "part-0.json", tmp_path / "part-1.json"]
    save_snapshot_json(first, paths[0])
    save_snapshot_json(second, paths[1])
    cache = tmp_path / "daily"
    cache.mkdir()
    for code in ("000001", "000002", "000003", "000004"):
        (cache / f"{code}.pkl").write_bytes(b"sealed-test-cache")

    output = tmp_path / "cache" / "latest_scan.json"
    result = merge_partition_snapshots(
        paths,
        expected_codes=["000001", "000002", "000003", "000004"],
        output_path=output,
        cache_root=cache,
    )
    merged = load_snapshot_json(output)

    assert merged is not None
    assert [row.code for row in merged.items] == ["000003", "000002", "000004", "000001"]
    assert [row.rank for row in merged.items] == [1, 2, 3, 4]
    assert merged.scanned_at == second.scanned_at
    assert {row.scanned_at for row in merged.items} == {second.scanned_at}
    assert result["partition_summaries_combined"] is False
    assert result["global_ranking_recomputed"] is True
    pointer = tmp_path / "cache" / "public_scan_snapshot.release.json"
    assert pointer.is_file()
    pointer_payload = partitioned_scan.json.loads(pointer.read_text(encoding="utf-8"))
    assert pointer_payload["release_id"] == result["public_scan_release_id"]

    mismatched = RecommendationSnapshot(
        scanned_at=second.scanned_at,
        weights=RecommendationWeights(rs=50, pattern=35, quality=15),
        items=second.items,
    )
    save_snapshot_json(mismatched, paths[1])
    with pytest.raises(ValueError, match="scoring contract"):
        merge_partition_snapshots(
            paths,
            expected_codes=["000001", "000002", "000003", "000004"],
            output_path=tmp_path / "rejected.json",
            cache_root=cache,
        )


def test_partitioned_scan_activates_release_after_mutable_output_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(partitioned_scan, "ROOT", tmp_path)
    scanned_at = "2026-08-19T10:04:58+09:00"
    weights = RecommendationWeights(rs=45, pattern=40, quality=15)
    child = RecommendationSnapshot(
        scanned_at=scanned_at,
        weights=weights,
        items=[_row("000001", 50, "a")],
    )
    child_path = tmp_path / "part-0.json"
    save_snapshot_json(child, child_path)
    cache = tmp_path / "daily"
    cache.mkdir()
    (cache / "000001.pkl").write_bytes(b"sealed-test-cache")
    output = tmp_path / "cache" / "latest_scan.json"
    output.parent.mkdir()
    output.write_text('{"old": true}\n', encoding="utf-8")
    pointer = tmp_path / "cache" / "public_scan_snapshot.release.json"
    real_replace = partitioned_scan.os.replace
    observed_pointer_before_publish = False

    def observed_replace(source: Path | str, target: Path | str) -> None:
        nonlocal observed_pointer_before_publish
        if Path(target) == output:
            observed_pointer_before_publish = pointer.is_file()
        real_replace(source, target)

    monkeypatch.setattr(partitioned_scan.os, "replace", observed_replace)
    result = merge_partition_snapshots(
        [child_path],
        expected_codes=["000001"],
        output_path=output,
        cache_root=cache,
    )

    assert observed_pointer_before_publish is False
    assert pointer.is_file()
    assert result["public_scan_release_id"]


def test_mutable_output_publish_failure_cannot_activate_public_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(partitioned_scan, "ROOT", tmp_path)
    scanned_at = "2026-08-19T10:04:58+09:00"
    child = RecommendationSnapshot(
        scanned_at=scanned_at,
        weights=RecommendationWeights(rs=45, pattern=40, quality=15),
        items=[_row("000001", 50, "a")],
    )
    child_path = tmp_path / "part-0.json"
    save_snapshot_json(child, child_path)
    cache = tmp_path / "daily"
    cache.mkdir()
    (cache / "000001.pkl").write_bytes(b"sealed-test-cache")
    output = tmp_path / "cache" / "latest_scan.json"
    pointer = tmp_path / "cache" / "public_scan_snapshot.release.json"
    real_replace = partitioned_scan.os.replace

    def rejected_publish(source: Path | str, target: Path | str) -> None:
        if Path(target) == output:
            raise OSError("simulated mutable publish failure")
        real_replace(source, target)

    monkeypatch.setattr(partitioned_scan.os, "replace", rejected_publish)
    with pytest.raises(OSError, match="simulated mutable publish failure"):
        merge_partition_snapshots(
            [child_path],
            expected_codes=["000001"],
            output_path=output,
            cache_root=cache,
        )

    assert not pointer.exists()


def test_noncanonical_scan_output_cannot_activate_public_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(partitioned_scan, "ROOT", tmp_path)
    scanned_at = "2026-08-19T10:04:58+09:00"
    child = RecommendationSnapshot(
        scanned_at=scanned_at,
        weights=RecommendationWeights(rs=45, pattern=40, quality=15),
        items=[_row("000001", 50, "a")],
    )
    child_path = tmp_path / "part-0.json"
    save_snapshot_json(child, child_path)
    cache = tmp_path / "daily"
    cache.mkdir()
    (cache / "000001.pkl").write_bytes(b"sealed-test-cache")

    result = merge_partition_snapshots(
        [child_path],
        expected_codes=["000001"],
        output_path=tmp_path / "cache" / "candidate.json",
        cache_root=cache,
    )

    assert result["public_scan_release_id"] is None
    assert not (tmp_path / "cache" / "public_scan_snapshot.release.json").exists()


def test_symlink_alias_of_canonical_scan_cannot_activate_public_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(partitioned_scan, "ROOT", tmp_path)
    child = RecommendationSnapshot(
        scanned_at="2026-08-19T10:04:58+09:00",
        weights=RecommendationWeights(rs=45, pattern=40, quality=15),
        items=[_row("000001", 50, "a")],
    )
    child_path = tmp_path / "part-0.json"
    save_snapshot_json(child, child_path)
    cache = tmp_path / "daily"
    cache.mkdir()
    (cache / "000001.pkl").write_bytes(b"sealed-test-cache")
    canonical = tmp_path / "cache" / "latest_scan.json"
    canonical.parent.mkdir()
    canonical.write_text('{"old": true}\n', encoding="utf-8")
    alias = tmp_path / "cache" / "latest_scan_alias.json"
    try:
        alias.symlink_to(canonical)
    except OSError as exc:
        pytest.skip(f"file symlink is unavailable: {exc}")

    result = merge_partition_snapshots(
        [child_path],
        expected_codes=["000001"],
        output_path=alias,
        cache_root=cache,
    )

    assert result["public_scan_release_id"] is None
    assert canonical.read_text(encoding="utf-8") == '{"old": true}\n'
    assert not (tmp_path / "cache" / "public_scan_snapshot.release.json").exists()
