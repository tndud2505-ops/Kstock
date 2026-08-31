from __future__ import annotations

from domains.rs.rs_industry_taxonomy import (
    audit_rs_industry_coverage,
    resolve_rs_industry,
)
from domains.rs.rs_lead_lag_service import _load_analysis_universe, _merge_daily_frames
from domains.universe.tradable_core import load_tradable_core_reference_universe
from shared.models.market import SymbolMeta
import pandas as pd
from pathlib import Path
import json


def test_resolver_uses_industry_and_preserves_group_key() -> None:
    meta = SymbolMeta(
        code="000001",
        name="테스트",
        industry="반도체 제조업",
        group_key="steel",
    )

    assignment = resolve_rs_industry(meta)

    assert assignment.rs_industry_key == "semiconductor_electronics"
    assert assignment.rs_industry_label == "반도체·전자"
    assert assignment.source_industry == "반도체 제조업"
    assert meta.group_key == "steel"


def test_active_universe_has_full_coverage_and_viable_buckets() -> None:
    universe = load_tradable_core_reference_universe()

    audit = audit_rs_industry_coverage(universe)

    assert audit["total_symbols"] == len(universe)
    assert audit["classified_symbols"] == len(universe)
    assert audit["coverage_ratio"] == 1.0
    assert audit["version"] == "rs_industry_taxonomy_v2"
    assert audit["missing_industry_codes"] == []
    assert audit["undersized_buckets"] == {}
    assert min(audit["bucket_counts"].values()) >= audit["minimum_bucket_size"]


def test_known_non_steel_regressions_follow_canonical_industry() -> None:
    universe = load_tradable_core_reference_universe()
    by_name = {meta.name: meta for meta in universe}
    expected = {
        "한성기업": "food_beverage",
        "신라섬유": "construction_real_estate",
        "코아스": "consumer_goods",
        "천일고속": "transport_logistics",
    }

    for name, expected_key in expected.items():
        meta = by_name[name]
        original_group_key = meta.group_key
        assignment = resolve_rs_industry(meta)
        assert original_group_key == "steel"
        assert assignment.rs_industry_key == expected_key
        assert assignment.rs_industry_key != "steel_metal"
        assert meta.group_key == original_group_key


def test_public_snapshot_official_industry_covers_current_universe() -> None:
    root = Path(__file__).resolve().parents[1]
    metas = _load_analysis_universe(
        root / "public-web" / "public" / "data" / "scan-snapshot.json",
        root / "data" / "rs_industry_reference_kr.json",
    )

    assert len(metas) == 1983
    assert all(meta.industry for meta in metas)
    audit = audit_rs_industry_coverage(metas)
    assert audit["coverage_ratio"] == 1.0
    assert audit["undersized_buckets"] == {}
    assert audit["minimum_bucket_size"] == 5
    assert min(audit["bucket_counts"].values()) >= 5
    assert len(audit["bucket_counts"]) <= 18
    assert "defense_aerospace" not in audit["bucket_counts"]

    reference = json.loads(
        (root / "data" / "rs_industry_reference_kr.json").read_text(encoding="utf-8")
    )
    sources = [row["industry_source"] for row in reference]
    assert sources.count("krx_kind_company_list") == 189
    assert sources.count("scanner_official_industry") == 1794

    by_name = {meta.name: meta for meta in metas}
    expected = {
        "한성기업": "food_beverage",
        "신라섬유": "construction_real_estate",
        "코아스": "consumer_goods",
        "천일고속": "transport_logistics",
    }
    for name, industry_key in expected.items():
        assert resolve_rs_industry(by_name[name]).rs_industry_key == industry_key


def test_daily_history_overlay_extends_and_replaces_same_session() -> None:
    base = pd.DataFrame(
        [
            {"date": "20260807", "close": 100, "volume": 10},
            {"date": "20260810", "close": 101, "volume": 11},
        ]
    )
    overlay = pd.DataFrame(
        [
            {"date": "20260810", "close": 102, "volume": 12},
            {"date": "20260811", "close": 103, "volume": 13},
        ]
    )

    merged = _merge_daily_frames(base, overlay)

    assert len(merged) == 3
    assert merged.iloc[-2]["close"] == 102
    assert merged.iloc[-1]["close"] == 103
