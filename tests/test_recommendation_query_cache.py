from __future__ import annotations

from pathlib import Path

from domains.recommendation import query_service_application as query_service
from shared.models.recommendation import (
    RecommendationRowData,
    RecommendationSnapshot,
    RecommendationWeights,
)
from storage.snapshot_store import save_snapshot_json


def _snapshot(*, name: str, scanned_at: str) -> RecommendationSnapshot:
    return RecommendationSnapshot(
        scanned_at=scanned_at,
        weights=RecommendationWeights(rs=45, pattern=40, quality=15),
        items=[
            RecommendationRowData(
                rank=1,
                total_score=80,
                signal_state="NEUTRAL",
                code="000001",
                name=name,
                group_key="group-a",
                pattern_name="NONE",
                pattern_score=70,
                rs_score=80,
                quality_score=75,
                reason="test",
            )
        ],
    )


def test_stock_detail_index_reuses_one_parse_and_invalidates_on_atomic_snapshot_change(
    tmp_path: Path,
    monkeypatch,
) -> None:
    path = tmp_path / "latest_scan.json"
    save_snapshot_json(
        _snapshot(name="first", scanned_at="2026-08-12T09:10:00+09:00"),
        path,
    )
    original_loader = query_service.load_snapshot_json
    load_count = 0

    def counted_loader(value: str | Path):
        nonlocal load_count
        load_count += 1
        return original_loader(value)

    query_service._load_stock_detail_index.cache_clear()
    monkeypatch.setattr(query_service, "load_snapshot_json", counted_loader)

    first = query_service.get_stock_detail("000001", path=path)
    second = query_service.get_stock_detail("000001", path=path)

    assert first is not None and second is not None
    assert first.name == second.name == "first"
    assert first is not second
    assert load_count == 1

    save_snapshot_json(
        _snapshot(name="second", scanned_at="2026-08-12T09:20:00+09:00"),
        path,
    )
    changed = query_service.get_stock_detail("000001", path=path)

    assert changed is not None
    assert changed.name == "second"
    assert load_count == 2
    query_service._load_stock_detail_index.cache_clear()


def test_snapshot_meta_reuses_one_parse_and_invalidates_on_atomic_snapshot_change(
    tmp_path: Path,
    monkeypatch,
) -> None:
    path = tmp_path / "latest_scan.json"
    save_snapshot_json(
        _snapshot(name="first", scanned_at="2026-08-12T09:10:00+09:00"),
        path,
    )
    original_loader = query_service.load_snapshot_json
    load_count = 0

    def counted_loader(value: str | Path):
        nonlocal load_count
        load_count += 1
        return original_loader(value)

    query_service._load_snapshot_meta_cached.cache_clear()
    monkeypatch.setattr(query_service, "load_snapshot_json", counted_loader)

    first = query_service.get_snapshot_meta(path)
    second = query_service.get_snapshot_meta(path)

    assert first == second
    assert first["universe_codes"] == ["000001"]
    assert first["rows_match_scanned_at"] is True
    assert load_count == 1

    save_snapshot_json(
        _snapshot(name="second", scanned_at="2026-08-12T09:20:00+09:00"),
        path,
    )
    changed = query_service.get_snapshot_meta(path)

    assert changed["scanned_at"] == "2026-08-12T09:20:00+09:00"
    assert load_count == 2
    query_service._load_snapshot_meta_cached.cache_clear()
