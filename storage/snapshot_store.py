"""storage.snapshot_store — Snapshot JSON persistence layer.

Handles atomic save/load of RecommendationSnapshot to/from JSON files.
Extracted from services.screener_service to separate persistence from orchestration.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from services.models import (
    RecommendationRowData,
    RecommendationSnapshot,
    RecommendationWeights,
)

DEFAULT_SNAPSHOT_PATH = Path("cache/latest_scan.json")
_SCHEMA_VERSION = 2


# ── JSON-safe helpers ────────────────────────────────────────

def _safe_float_json(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, 4)
    except (TypeError, ValueError):
        return None


# ── Row ↔ dict ───────────────────────────────────────────────

def _row_to_dict(row: RecommendationRowData, scanned_at: str) -> dict[str, Any]:
    return {
        "code": row.code, "name": row.name, "group": row.group_key,
        "pattern": row.pattern_name,
        "pattern_score": _safe_float_json(row.pattern_score),
        "rs_score": _safe_float_json(row.rs_score),
        "quality_score": _safe_float_json(row.quality_score),
        "total_score": _safe_float_json(row.total_score),
        "similarity": _safe_float_json(row.similarity),
        "gap20": _safe_float_json(row.gap20),
        "gap60": _safe_float_json(row.gap60),
        "pullback20": _safe_float_json(row.pullback20),
        "rebound20": _safe_float_json(row.rebound20),
        "vol_ratio": _safe_float_json(row.vol_ratio),
        "atr": _safe_float_json(row.atr),
        "signal_state": row.signal_state,
        "bullish_score": _safe_float_json(row.bullish_score),
        "bearish_score": _safe_float_json(row.bearish_score),
        "breakdown_score": _safe_float_json(row.breakdown_score),
        "reason": row.reason,
        "scanned_at": scanned_at,
    }


def _dict_to_row(d: dict[str, Any]) -> RecommendationRowData:
    return RecommendationRowData(
        rank=0, total_score=d.get("total_score") or 0.0,
        signal_state=d.get("signal_state", d.get("grade", "NEUTRAL")),
        code=d.get("code", ""),
        name=d.get("name", ""), group_key=d.get("group", ""),
        pattern_name=d.get("pattern", "NONE"),
        pattern_score=d.get("pattern_score") or 0.0,
        rs_score=d.get("rs_score") or 0.0,
        quality_score=d.get("quality_score") or 0.0,
        reason=d.get("reason", ""),
        bullish_score=d.get("bullish_score") or 0.0,
        bearish_score=d.get("bearish_score") or 0.0,
        breakdown_score=d.get("breakdown_score") or 0.0,
        similarity=d.get("similarity"), gap20=d.get("gap20"),
        gap60=d.get("gap60"), atr=d.get("atr"),
        pullback20=d.get("pullback20"), rebound20=d.get("rebound20"),
        vol_ratio=d.get("vol_ratio"))


# ── Snapshot ↔ dict ──────────────────────────────────────────

def snapshot_to_dict(snap: RecommendationSnapshot) -> dict[str, Any]:
    return {
        "schema_version": snap.schema_version,
        "scanned_at": snap.scanned_at,
        "weights": {"rs": snap.weights.rs, "pattern": snap.weights.pattern,
                     "quality": snap.weights.quality},
        "items": [_row_to_dict(r, snap.scanned_at) for r in snap.items],
    }


def dict_to_snapshot(data: dict[str, Any]) -> RecommendationSnapshot:
    w = data.get("weights", {})
    weights = RecommendationWeights(
        rs=w.get("rs", 50.0), pattern=w.get("pattern", 35.0),
        quality=w.get("quality", 15.0))
    items = [_dict_to_row(d) for d in data.get("items", [])]
    items.sort(key=lambda r: r.total_score, reverse=True)
    for i, r in enumerate(items, 1):
        r.rank = i
    return RecommendationSnapshot(
        scanned_at=data.get("scanned_at", ""), weights=weights,
        items=items, schema_version=data.get("schema_version", 1))


# ── Atomic save / load ───────────────────────────────────────

def save_snapshot_json(
    snapshot: RecommendationSnapshot,
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(snapshot_to_dict(snapshot), ensure_ascii=False, indent=2)
    fd, tmp_path = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp", prefix=".scan_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp_path, str(path))
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return path


def load_snapshot_json(
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> RecommendationSnapshot | None:
    path = Path(path)
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return dict_to_snapshot(data)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
