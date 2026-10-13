from __future__ import annotations

import copy
import hashlib
import json
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

from domains.recommendation.scoring_logic_domain import compute_total_score
from shared.config.presets import WEIGHT_PRESETS
from shared.analysis.chart_factors import has_chart_factors
from shared.models import RecommendationRowData
from storage.snapshot_store import DEFAULT_SNAPSHOT_PATH, load_snapshot_json


_SNAPSHOT_META_CACHE_LOCK = threading.Lock()


def get_top_recommendations(
    n: int = 10,
    *,
    signal_filter: str = "all",
    preset: str | None = None,
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> list[RecommendationRowData]:
    snap = load_snapshot_json(path)
    if snap is None:
        return []
    items = [row for row in snap.items if has_chart_factors(row) and row.total_score is not None]
    if preset and preset in WEIGHT_PRESETS:
        weights = WEIGHT_PRESETS[preset]
        for row in items:
            row.total_score = compute_total_score(
                lead_lag_score=row.lead_lag_score,
                chart_type_score=row.chart_type_score,
                trend_structure_score=row.trend_structure_score,
                quality_score=row.quality_score,
                weights=weights,
                anomaly_risk_penalty=getattr(row, "anomaly_risk_penalty", 0.0),
                lead_lag_status=row.lead_lag_status,
            )
    if signal_filter == "bullish":
        items = [r for r in items if r.signal_state == "BULLISH_CANDIDATE"]
    elif signal_filter == "bearish":
        items = [r for r in items if r.signal_state in ("BEARISH_WATCH", "BREAKDOWN")]
    elif signal_filter == "breakdown":
        items = [r for r in items if r.signal_state == "BREAKDOWN"]

    items.sort(key=lambda r: r.total_score, reverse=True)
    for i, r in enumerate(items, 1):
        r.rank = i
    return items[:n]


def search_recommendations(
    *,
    keyword: str | None = None,
    group: str | None = None,
    pattern: str | None = None,
    min_total_score: float = 0.0,
    signal_filter: str = "all",
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> list[RecommendationRowData]:
    snap = load_snapshot_json(path)
    if snap is None:
        return []

    results: list[RecommendationRowData] = []
    kw = (keyword or "").strip().upper()
    for row in snap.items:
        if kw and kw not in row.code and kw not in row.name.upper():
            continue
        if group and row.group_key != group:
            continue
        if pattern and row.pattern_name != pattern:
            continue
        if not has_chart_factors(row) or row.total_score is None or row.total_score < min_total_score:
            continue
        if signal_filter == "bullish" and row.signal_state != "BULLISH_CANDIDATE":
            continue
        if signal_filter == "bearish" and row.signal_state not in ("BEARISH_WATCH", "BREAKDOWN"):
            continue
        if signal_filter == "breakdown" and row.signal_state != "BREAKDOWN":
            continue
        results.append(row)

    results.sort(key=lambda r: r.total_score, reverse=True)
    for i, r in enumerate(results, 1):
        r.rank = i
    return results


@lru_cache(maxsize=4)
def _load_stock_detail_index(
    path_text: str,
    device: int,
    inode: int,
    size: int,
    modified_ns: int,
) -> dict[str, RecommendationRowData]:
    del device, inode, size, modified_ns
    snap = load_snapshot_json(path_text)
    if snap is None:
        return {}
    return {str(row.code): row for row in snap.items}


def get_stock_detail(code: str, *, path: str | Path = DEFAULT_SNAPSHOT_PATH) -> RecommendationRowData | None:
    snapshot_path = Path(path).resolve()
    try:
        stat = snapshot_path.stat()
    except OSError:
        return None
    index = _load_stock_detail_index(
        str(snapshot_path),
        int(stat.st_dev),
        int(stat.st_ino),
        int(stat.st_size),
        int(stat.st_mtime_ns),
    )
    row = index.get(str(code))
    # Preserve the old fresh-load behavior for callers that may modify a row,
    # while avoiding an O(N) JSON parse and scan for every public chart.
    return copy.deepcopy(row) if row is not None else None


@lru_cache(maxsize=4)
def _load_snapshot_meta_cached(
    path_text: str,
    device: int,
    inode: int,
    size: int,
    modified_ns: int,
) -> dict[str, Any]:
    del device, inode, size, modified_ns
    snap = load_snapshot_json(path_text)
    return snapshot_metadata(snap)


def snapshot_metadata(snap) -> dict[str, Any]:
    """Describe one loaded generation, including an in-memory runtime overlay."""
    if snap is None:
        return {
            "scanned_at": None,
            "total_items": 0,
            "signal_counts": {},
            "universe_codes": [],
            "rows_match_scanned_at": False,
            "universe_fingerprint": None,
            "scan_fingerprint": None,
        }

    counts: dict[str, int] = {}
    for row in snap.items:
        counts[row.signal_state] = counts.get(row.signal_state, 0) + 1
    codes = sorted(str(row.code) for row in snap.items)
    universe_fingerprint = hashlib.sha256(
        "\n".join(codes).encode("ascii")
    ).hexdigest()
    scan_identity = {
        "scanned_at": snap.scanned_at,
        "total_items": len(snap.items),
        "signal_counts": counts,
        "universe_fingerprint": universe_fingerprint,
        "row_scores": [
            [row.code, row.scanned_at, row.score_model_version, row.lead_lag_score, row.chart_type_score,
             row.trend_structure_score, row.quality_score, row.ma20_slope, row.ma60_slope,
             row.chart_factor_evidence]
            for row in sorted(snap.items, key=lambda item: item.code)
        ],
    }
    return {
        "scanned_at": snap.scanned_at,
        "total_items": len(snap.items),
        "signal_counts": counts,
        "universe_codes": codes,
        "rows_match_scanned_at": bool(
            snap.items
            and snap.scanned_at
            and all(
                str(getattr(row, "scanned_at", "") or "") == str(snap.scanned_at)
                for row in snap.items
            )
        ),
        "universe_fingerprint": universe_fingerprint,
        "scan_fingerprint": hashlib.sha256(
            json.dumps(
                scan_identity,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest(),
    }


def get_snapshot_meta(path: str | Path = DEFAULT_SNAPSHOT_PATH) -> dict[str, Any]:
    snapshot_path = Path(path).resolve()
    try:
        stat = snapshot_path.stat()
    except OSError:
        return {
            "scanned_at": None,
            "total_items": 0,
            "signal_counts": {},
            "universe_codes": [],
            "rows_match_scanned_at": False,
            "universe_fingerprint": None,
            "scan_fingerprint": None,
        }
    with _SNAPSHOT_META_CACHE_LOCK:
        return copy.deepcopy(
            _load_snapshot_meta_cached(
                str(snapshot_path),
                int(stat.st_dev),
                int(stat.st_ino),
                int(stat.st_size),
                int(stat.st_mtime_ns),
            )
        )
