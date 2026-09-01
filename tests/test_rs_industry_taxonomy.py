from __future__ import annotations

from domains.rs.rs_industry_taxonomy import (
    audit_rs_industry_coverage,
    resolve_rs_industry,
)
from domains.universe.tradable_core import load_tradable_core_reference_universe
from shared.models.market import SymbolMeta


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
