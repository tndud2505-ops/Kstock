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


def test_live_scan_partitions_keep_groups_intact() -> None:
    rows = [
        {"code": "000001", "name": "1", "group_key": "a"},
        {"code": "000002", "name": "2", "group_key": "a"},
        {"code": "000003", "name": "3", "group_key": "b"},
        {"code": "000004", "name": "4", "group_key": "c"},
        {"code": "000005", "name": "5", "group_key": "c"},
    ]

    partitions = partition_live_universe_rows(rows, partition_limit=3)
    by_code = {
        str(row["code"]): index
        for index, partition in enumerate(partitions)
        for row in partition
    }

    assert [len(partition) for partition in partitions] == [3, 2]
    assert by_code["000001"] == by_code["000002"]
    assert by_code["000004"] == by_code["000005"]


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


def test_partition_snapshots_merge_to_one_global_ranking(tmp_path: Path) -> None:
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

    result = merge_partition_snapshots(
        paths,
        expected_codes=["000001", "000002", "000003", "000004"],
        output_path=tmp_path / "latest_scan.json",
        cache_root=cache,
    )
    merged = load_snapshot_json(tmp_path / "latest_scan.json")

    assert merged is not None
    assert [row.code for row in merged.items] == ["000003", "000002", "000004", "000001"]
    assert [row.rank for row in merged.items] == [1, 2, 3, 4]
    assert merged.scanned_at == second.scanned_at
    assert {row.scanned_at for row in merged.items} == {second.scanned_at}
    assert result["partition_summaries_combined"] is False
    assert result["global_ranking_recomputed"] is True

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
