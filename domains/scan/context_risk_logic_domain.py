from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from shared.models.scan import MainRowData


def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(value)))


def _ratio_score(ratio: float, *, calm_threshold: float, danger_threshold: float) -> float:
    if ratio <= calm_threshold:
        return 0.0
    if ratio >= danger_threshold:
        return 100.0
    span = danger_threshold - calm_threshold
    if span <= 0:
        return 100.0
    return round(((ratio - calm_threshold) / span) * 100.0, 2)


def _safe_float(value: float | None) -> float:
    return float(value or 0.0)


def _is_weak_row(row: MainRowData) -> bool:
    return bool(
        row.signal_state in {"BEARISH_WATCH", "BREAKDOWN"}
        or _safe_float(row.breakdown_score) >= 35.0
        or _safe_float(row.bearish_score) >= 50.0
        or _safe_float(row.gap20) <= -1.0
    )


def _leader_row(rows: list[MainRowData]) -> MainRowData:
    return max(
        rows,
        key=lambda row: (
            _safe_float(row.rs_score),
            _safe_float(row.bullish_score),
            -_safe_float(row.bearish_score),
            _safe_float(row.pattern_score),
        ),
    )


def _leader_weakness_score(row: MainRowData) -> float:
    score = max(_safe_float(row.bearish_score), _safe_float(row.breakdown_score))
    if row.signal_state == "BREAKDOWN":
        score += 18.0
    elif row.signal_state == "BEARISH_WATCH":
        score += 10.0
    if _safe_float(row.gap20) < 0:
        score += min(abs(_safe_float(row.gap20)) * 4.0, 14.0)
    if _safe_float(row.slope20) < 0:
        score += min(abs(_safe_float(row.slope20)) * 120.0, 10.0)
    return round(_clamp(score), 2)


def _self_weakness_score(row: MainRowData) -> float:
    score = max(_safe_float(row.bearish_score), _safe_float(row.breakdown_score))
    if row.signal_state != "BULLISH_CANDIDATE":
        score += 8.0
    if _safe_float(row.gap20) < 0:
        score += min(abs(_safe_float(row.gap20)) * 3.0, 12.0)
    if _safe_float(row.pullback20) >= 10.0 and _safe_float(row.rebound20) < 3.0:
        score += 8.0
    return round(_clamp(score), 2)


def apply_contextual_weakening_scores(rows: Iterable[MainRowData]) -> list[MainRowData]:
    items = list(rows)
    if not items:
        return items

    weak_count = sum(1 for row in items if _is_weak_row(row))
    breakdown_count = sum(1 for row in items if row.signal_state == "BREAKDOWN")
    total_count = len(items)
    weak_ratio = weak_count / total_count
    breakdown_ratio = breakdown_count / total_count
    market_score = _ratio_score(weak_ratio, calm_threshold=0.35, danger_threshold=0.75)
    if breakdown_ratio >= 0.2:
        market_score = _clamp(market_score + 10.0)
    market_score = round(market_score, 2)

    grouped: dict[str, list[MainRowData]] = defaultdict(list)
    for row in items:
        grouped[str(row.rs_group_key or row.group_key or "UNSET")].append(row)

    for row in items:
        group_rows = grouped.get(str(row.rs_group_key or row.group_key or "UNSET"), [])
        row.group_peer_count = len(group_rows)
        row.market_risk_off_score = market_score

        if len(group_rows) < 2:
            row.group_leader_weakness_score = 0.0
            row.group_breadth_weakness_score = 0.0
            self_score = _self_weakness_score(row)
            row.context_weakening_score = round(_clamp(self_score * 0.7 + market_score * 0.3), 2)
            continue

        leader = _leader_row(group_rows)
        leader_score = _leader_weakness_score(leader)
        weak_in_group = sum(1 for peer in group_rows if _is_weak_row(peer))
        breakdown_in_group = sum(1 for peer in group_rows if peer.signal_state == "BREAKDOWN")
        breadth_ratio = weak_in_group / len(group_rows)
        breadth_score = _ratio_score(breadth_ratio, calm_threshold=0.25, danger_threshold=0.75)
        if breakdown_in_group / len(group_rows) >= 0.3:
            breadth_score = _clamp(breadth_score + 10.0)
        self_score = _self_weakness_score(row)

        row.group_leader_weakness_score = round(leader_score, 2)
        row.group_breadth_weakness_score = round(breadth_score, 2)
        row.context_weakening_score = round(
            _clamp(leader_score * 0.32 + breadth_score * 0.28 + self_score * 0.25 + market_score * 0.15),
            2,
        )

    return items
