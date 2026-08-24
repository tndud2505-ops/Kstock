"""Shared policy for resilient public stock-detail releases.

The public scanner remains the calculation universe.  A release may expose a
smaller, explicitly reported stock-detail universe when isolated detail/chart
artifacts are unusable.  This module contains no broker or trading authority.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Iterable, Mapping


DEFAULT_MINIMUM_COVERAGE_RATIO = 0.0
_CODE_RE = re.compile(r"^[0-9]{6}$")


class PartialReleaseBlocked(RuntimeError):
    """Raised only when a partial release crosses a hard safety boundary."""


@dataclass(frozen=True)
class MetadataComparison:
    compatible: bool
    warnings: tuple[str, ...]
    errors: tuple[str, ...]


@dataclass(frozen=True)
class PartialReleaseDecision:
    status: str
    source_codes: tuple[str, ...]
    accepted_codes: tuple[str, ...]
    rejected: tuple[dict[str, str], ...]
    coverage_ratio: float
    minimum_coverage_ratio: float

    @property
    def source_count(self) -> int:
        return len(self.source_codes)

    @property
    def accepted_count(self) -> int:
        return len(self.accepted_codes)

    @property
    def rejected_count(self) -> int:
        return len(self.rejected)

    def to_manifest(self, *, include_codes: bool = True) -> dict[str, Any]:
        payload = {
            "policy": "partial-stock-release-v1",
            "status": self.status,
            "source_count": self.source_count,
            "accepted_count": self.accepted_count,
            "rejected_count": self.rejected_count,
            "coverage_ratio": round(self.coverage_ratio, 8),
            "minimum_coverage_ratio": self.minimum_coverage_ratio,
            "rejected": [dict(item) for item in self.rejected],
        }
        if include_codes:
            payload["accepted_codes"] = list(self.accepted_codes)
        return payload


def _normalize_codes(values: Iterable[Any], *, label: str) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()
    for raw in values:
        code = str(raw or "").strip()
        if not _CODE_RE.fullmatch(code):
            raise PartialReleaseBlocked(f"invalid {label} code: {code or '(empty)'}")
        if code in seen:
            raise PartialReleaseBlocked(f"duplicate {label} code: {code}")
        seen.add(code)
        codes.append(code)
    return codes


def assess_partial_release(
    source_codes: Iterable[Any],
    accepted_codes: Iterable[Any],
    *,
    rejected: Iterable[Mapping[str, Any]] = (),
    minimum_coverage_ratio: float = DEFAULT_MINIMUM_COVERAGE_RATIO,
) -> PartialReleaseDecision:
    """Return a coherent accepted universe or raise on a true release blocker."""

    minimum = float(minimum_coverage_ratio)
    if not math.isfinite(minimum) or minimum < 0 or minimum > 1:
        raise ValueError("minimum_coverage_ratio must be within [0, 1]")
    source = _normalize_codes(source_codes, label="source")
    if not source:
        raise PartialReleaseBlocked("source universe is empty")
    accepted = _normalize_codes(accepted_codes, label="accepted")
    source_set = set(source)
    outside = [code for code in accepted if code not in source_set]
    if outside:
        raise PartialReleaseBlocked(f"accepted code is outside source universe: {outside[0]}")
    if not accepted:
        raise PartialReleaseBlocked("zero accepted stocks")

    accepted_set = set(accepted)
    rejected_by_code: dict[str, str] = {}
    for item in rejected:
        code = str(item.get("code") or "").strip()
        if code not in source_set or code in accepted_set:
            continue
        reason = str(item.get("reason") or "stock_artifact_rejected").strip()
        rejected_by_code.setdefault(code, reason[:500])
    for code in source:
        if code not in accepted_set:
            rejected_by_code.setdefault(code, "not_exported")

    coverage = len(accepted) / len(source)
    if minimum > 0 and coverage + 1e-12 < minimum:
        raise PartialReleaseBlocked(
            "accepted stock coverage is below minimum: "
            f"accepted={len(accepted)} source={len(source)} "
            f"coverage={coverage:.6f} minimum={minimum:.6f}"
        )
    normalized_rejected = tuple(
        {"code": code, "reason": rejected_by_code[code]}
        for code in source
        if code in rejected_by_code
    )
    return PartialReleaseDecision(
        status="complete" if len(accepted) == len(source) else "partial",
        source_codes=tuple(source),
        accepted_codes=tuple(accepted),
        rejected=normalized_rejected,
        coverage_ratio=coverage,
        minimum_coverage_ratio=minimum,
    )


def compare_compatible_metadata(
    actual: Any,
    expected: Any,
    *,
    required_fields: Mapping[str, type | tuple[type, ...]],
    advisory_fields: Iterable[str] = (),
    label: str = "metadata",
) -> MetadataComparison:
    """Check parse compatibility while treating identity/version drift as warning."""

    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(actual, Mapping):
        return MetadataComparison(False, (), (f"{label} must be an object",))
    expected_map = expected if isinstance(expected, Mapping) else {}
    for field, expected_type in required_fields.items():
        value = actual.get(field)
        if value is None or not isinstance(value, expected_type):
            type_name = getattr(expected_type, "__name__", str(expected_type))
            errors.append(f"{label}.{field} must be parse-compatible with {type_name}")
    for field in advisory_fields:
        if field in actual and field in expected_map and actual.get(field) != expected_map.get(field):
            warnings.append(
                f"{label}.{field} differs: actual={actual.get(field)} expected={expected_map.get(field)}"
            )
    return MetadataComparison(not errors, tuple(warnings), tuple(errors))
