from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from shared.models.market import SymbolMeta


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TAXONOMY_PATH = ROOT / "config" / "rs_industry_taxonomy.json"


@dataclass(frozen=True)
class RSIndustryAssignment:
    rs_industry_key: str
    rs_industry_label: str
    source_industry: str
    matched_pattern: str | None


@dataclass(frozen=True)
class _BucketRule:
    key: str
    label: str
    industry_contains: tuple[str, ...]


@dataclass(frozen=True)
class _Taxonomy:
    version: str
    minimum_bucket_size: int
    default_key: str
    default_label: str
    rules: tuple[_BucketRule, ...]


def _require_text(value: Any, *, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise RuntimeError(f"RS industry taxonomy field is empty: {field}")
    return text


@lru_cache(maxsize=4)
def _load_taxonomy(path_text: str) -> _Taxonomy:
    path = Path(path_text)
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError) as exc:
        raise RuntimeError(f"RS industry taxonomy is unreadable: {path}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("RS industry taxonomy root must be an object.")

    default = payload.get("default_bucket")
    raw_rules = payload.get("buckets")
    if not isinstance(default, dict) or not isinstance(raw_rules, list) or not raw_rules:
        raise RuntimeError("RS industry taxonomy requires default_bucket and buckets.")

    rules: list[_BucketRule] = []
    seen_keys: set[str] = set()
    for index, raw in enumerate(raw_rules):
        if not isinstance(raw, dict):
            raise RuntimeError(f"RS industry taxonomy bucket {index} must be an object.")
        key = _require_text(raw.get("key"), field=f"buckets[{index}].key")
        label = _require_text(raw.get("label"), field=f"buckets[{index}].label")
        raw_patterns = raw.get("industry_contains")
        if key in seen_keys:
            raise RuntimeError(f"RS industry taxonomy has a duplicate bucket key: {key}")
        if not isinstance(raw_patterns, list) or not raw_patterns:
            raise RuntimeError(f"RS industry taxonomy bucket has no patterns: {key}")
        patterns = tuple(
            _require_text(pattern, field=f"buckets[{index}].industry_contains")
            for pattern in raw_patterns
        )
        if len(patterns) != len(set(patterns)):
            raise RuntimeError(f"RS industry taxonomy bucket has duplicate patterns: {key}")
        seen_keys.add(key)
        rules.append(_BucketRule(key=key, label=label, industry_contains=patterns))

    minimum_bucket_size = int(payload.get("minimum_bucket_size") or 0)
    if minimum_bucket_size < 1:
        raise RuntimeError("RS industry taxonomy minimum_bucket_size must be positive.")
    default_key = _require_text(default.get("key"), field="default_bucket.key")
    if default_key in seen_keys:
        raise RuntimeError("RS industry taxonomy default key duplicates a rule key.")
    return _Taxonomy(
        version=_require_text(payload.get("version"), field="version"),
        minimum_bucket_size=minimum_bucket_size,
        default_key=default_key,
        default_label=_require_text(default.get("label"), field="default_bucket.label"),
        rules=tuple(rules),
    )


def _taxonomy(taxonomy_path: Path = DEFAULT_TAXONOMY_PATH) -> _Taxonomy:
    return _load_taxonomy(str(Path(taxonomy_path).resolve()))


def resolve_rs_industry(
    meta: SymbolMeta,
    *,
    taxonomy_path: Path = DEFAULT_TAXONOMY_PATH,
) -> RSIndustryAssignment:
    """Resolve an RS bucket from the canonical industry without mutating SymbolMeta."""
    taxonomy = _taxonomy(taxonomy_path)
    industry = str(meta.industry or "").strip()
    for rule in taxonomy.rules:
        for pattern in rule.industry_contains:
            if pattern in industry:
                return RSIndustryAssignment(
                    rs_industry_key=rule.key,
                    rs_industry_label=rule.label,
                    source_industry=industry,
                    matched_pattern=pattern,
                )
    return RSIndustryAssignment(
        rs_industry_key=taxonomy.default_key,
        rs_industry_label=taxonomy.default_label,
        source_industry=industry,
        matched_pattern=None,
    )


def audit_rs_industry_coverage(
    metas: Iterable[SymbolMeta],
    *,
    taxonomy_path: Path = DEFAULT_TAXONOMY_PATH,
) -> dict[str, Any]:
    """Return coverage and minimum-size evidence for an RS universe."""
    taxonomy = _taxonomy(taxonomy_path)
    symbols = list(metas)
    assignments = [
        (meta, resolve_rs_industry(meta, taxonomy_path=taxonomy_path))
        for meta in symbols
    ]
    bucket_counts = Counter(assignment.rs_industry_key for _, assignment in assignments)
    missing_industry_codes = [
        str(meta.code) for meta, assignment in assignments if not assignment.source_industry
    ]
    undersized_buckets = {
        key: count
        for key, count in sorted(bucket_counts.items())
        if count < taxonomy.minimum_bucket_size
    }
    classified_count = len(symbols) - len(missing_industry_codes)
    return {
        "version": taxonomy.version,
        "total_symbols": len(symbols),
        "classified_symbols": classified_count,
        "coverage_ratio": classified_count / len(symbols) if symbols else 0.0,
        "minimum_bucket_size": taxonomy.minimum_bucket_size,
        "bucket_counts": dict(sorted(bucket_counts.items())),
        "undersized_buckets": undersized_buckets,
        "missing_industry_codes": missing_industry_codes,
    }
