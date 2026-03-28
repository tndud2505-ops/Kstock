from __future__ import annotations

import json
import math
import os
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List

from services.models import (
    FilterCriteria,
    MainRowData,
    RecommendationRowData,
    RecommendationSnapshot,
    RecommendationWeights,
)

# ---------------------------------------------------------------------------
# 가중치 프리셋
# ---------------------------------------------------------------------------

WEIGHT_PRESETS: Dict[str, RecommendationWeights] = {
    "균형형": RecommendationWeights(rs=50, pattern=35, quality=15),
    "RS 우선형": RecommendationWeights(rs=65, pattern=25, quality=10),
    "패턴 우선형": RecommendationWeights(rs=35, pattern=50, quality=15),
    "안정형": RecommendationWeights(rs=40, pattern=30, quality=30),
}

# ---------------------------------------------------------------------------
# 필터 프리셋
# ---------------------------------------------------------------------------

FILTER_PRESETS: Dict[str, FilterCriteria] = {
    "초기반전형": FilterCriteria(
        patterns=["EARLY_TURN"],
        min_pattern_score=45,
        rebound20_min=5.0,
    ),
    "눌림베이스형": FilterCriteria(
        patterns=["TIGHT_BASE"],
        pullback20_min=3.0,
        pullback20_max=12.0,
        atr_max=1.8,
    ),
    "돌파대기형": FilterCriteria(
        patterns=["BREAKOUT_READY"],
        min_pattern_score=50,
        vol_ratio_min=0.9,
    ),
    "후발강세형": FilterCriteria(
        min_rs_score=40.0,
        min_similarity=0.5,
    ),
    "저변동성형": FilterCriteria(
        atr_max=1.5,
        gap20_min=-2.0,
        gap20_max=4.0,
    ),
}


# ---------------------------------------------------------------------------
# QualityScore — 순수 숫자 품질 평가 (패턴 이름별 보너스/페널티 없음)
# ---------------------------------------------------------------------------

def compute_quality_score(
    *,
    atr: float | None,
    gap20: float | None,
    gap60: float | None,
    vol_ratio: float | None,
    similarity: float | None = None,
) -> float:
    """0~100 범위. 숫자형 품질 요소만 반영. NaN/None 방어."""
    score = 0.0
    count = 0

    # ATR: 낮을수록 좋음 (tight). 0~3 범위에서 선형 반전
    if atr is not None and atr == atr:
        count += 1
        if 0 < atr < 3.0:
            score += max(0.0, 1.0 - atr / 3.0) * 100.0

    # gap20: MA20과의 괴리율. 1.5% 부근이 이상적
    if gap20 is not None and gap20 == gap20:
        count += 1
        dist = abs(gap20 - 1.5)
        if dist < 8.0:
            score += max(0.0, 1.0 - dist / 8.0) * 100.0

    # gap60: MA60과의 괴리율. 2.0% 부근이 이상적
    if gap60 is not None and gap60 == gap60:
        count += 1
        if -3.0 <= gap60 <= 10.0:
            dist = abs(gap60 - 2.0)
            score += max(0.0, 1.0 - dist / 10.0) * 100.0

    # vol_ratio: 거래량 비율. 1.2 부근이 이상적
    if vol_ratio is not None and vol_ratio == vol_ratio:
        count += 1
        if 0.5 <= vol_ratio <= 3.0:
            dist = abs(vol_ratio - 1.2)
            score += max(0.0, 1.0 - dist / 1.2) * 100.0

    # similarity: 리더 유사도. 높을수록 좋음
    if similarity is not None and similarity == similarity:
        count += 1
        score += max(0.0, min(1.0, similarity)) * 100.0

    if count == 0:
        return 0.0
    return round(min(100.0, max(0.0, score / count)), 2)


# ---------------------------------------------------------------------------
# TotalScore — 가중 합산
# ---------------------------------------------------------------------------

def compute_total_score(
    *,
    rs_score: float | None,
    pattern_score: float | None,
    quality_score: float | None,
    weights: RecommendationWeights,
) -> float:
    """가중치 자동 정규화. None → 0 처리. 0~100 범위 유지."""
    w_rs, w_pat, w_qual = weights.normalized()
    rs = float(rs_score or 0.0)
    pat = float(pattern_score or 0.0)
    qual = float(quality_score or 0.0)
    return round(w_rs * rs + w_pat * pat + w_qual * qual, 2)


# ---------------------------------------------------------------------------
# Reason 문자열 생성
# ---------------------------------------------------------------------------

def _build_reason(row: RecommendationRowData) -> str:
    parts: list[str] = [row.pattern_name]
    if row.rs_score:
        parts.append(f"RS {row.rs_score:.0f}")
    if row.gap20 is not None:
        parts.append(f"gap20 {row.gap20:.1f}")
    if row.atr is not None:
        parts.append(f"ATR {row.atr:.1f}")
    if row.rebound20 is not None:
        parts.append(f"rebound20 {row.rebound20:.1f}")
    return " / ".join(parts)


# ---------------------------------------------------------------------------
# 필터 적용 (순수 함수)
# ---------------------------------------------------------------------------

def apply_filter(rows: List[MainRowData], criteria: FilterCriteria) -> List[MainRowData]:
    """FilterCriteria 에 맞는 MainRowData 만 반환."""
    result: list[MainRowData] = []
    for r in rows:
        if criteria.patterns and r.pattern_name not in criteria.patterns:
            continue
        if r.pattern_score < criteria.min_pattern_score:
            continue
        if criteria.min_rs_score > 0 and (r.rs_score is None or r.rs_score < criteria.min_rs_score):
            continue
        if criteria.min_similarity > 0 and (r.similarity is None or r.similarity < criteria.min_similarity):
            continue
        if criteria.group_keys and r.group_key not in criteria.group_keys:
            continue
        # basic quality
        if criteria.gap20_min is not None and (r.gap20 is None or r.gap20 < criteria.gap20_min):
            continue
        if criteria.gap20_max is not None and (r.gap20 is None or r.gap20 > criteria.gap20_max):
            continue
        if criteria.atr_max is not None and (r.atr is None or r.atr > criteria.atr_max):
            continue
        # advanced quality
        if criteria.gap60_min is not None and (r.gap60 is None or r.gap60 < criteria.gap60_min):
            continue
        if criteria.gap60_max is not None and (r.gap60 is None or r.gap60 > criteria.gap60_max):
            continue
        if criteria.pullback20_min is not None and (r.pullback20 is None or r.pullback20 < criteria.pullback20_min):
            continue
        if criteria.pullback20_max is not None and (r.pullback20 is None or r.pullback20 > criteria.pullback20_max):
            continue
        if criteria.rebound20_min is not None and (r.rebound20 is None or r.rebound20 < criteria.rebound20_min):
            continue
        if criteria.rebound20_max is not None and (r.rebound20 is None or r.rebound20 > criteria.rebound20_max):
            continue
        if criteria.vol_ratio_min is not None and (r.vol_ratio is None or r.vol_ratio < criteria.vol_ratio_min):
            continue
        if criteria.vol_ratio_max is not None and (r.vol_ratio is None or r.vol_ratio > criteria.vol_ratio_max):
            continue
        result.append(r)
    return result


# ---------------------------------------------------------------------------
# JSON 경로 기본값 / 상수
# ---------------------------------------------------------------------------
_DEFAULT_SNAPSHOT_PATH = Path("cache/latest_scan.json")

_KST = timezone(timedelta(hours=9))

_SCHEMA_VERSION = 1


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _safe_float(v: Any) -> float | None:
    """NaN / None → None. 유효한 숫자는 그대로."""
    if v is None:
        return None
    try:
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, 4)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# dict 변환
# ---------------------------------------------------------------------------

def _row_to_dict(row: RecommendationRowData, scanned_at: str) -> dict[str, Any]:
    return {
        "code": row.code,
        "name": row.name,
        "group": row.group_key,
        "pattern": row.pattern_name,
        "pattern_score": _safe_float(row.pattern_score),
        "rs_score": _safe_float(row.rs_score),
        "quality_score": _safe_float(row.quality_score),
        "total_score": _safe_float(row.total_score),
        "similarity": _safe_float(row.similarity),
        "gap20": _safe_float(row.gap20),
        "gap60": _safe_float(row.gap60),
        "pullback20": _safe_float(row.pullback20),
        "rebound20": _safe_float(row.rebound20),
        "vol_ratio": _safe_float(row.vol_ratio),
        "atr": _safe_float(row.atr),
        "grade": row.grade,
        "reason": row.reason,
        "scanned_at": scanned_at,
    }


def snapshot_to_dict(snap: RecommendationSnapshot) -> dict[str, Any]:
    return {
        "schema_version": snap.schema_version,
        "scanned_at": snap.scanned_at,
        "weights": {
            "rs": snap.weights.rs,
            "pattern": snap.weights.pattern,
            "quality": snap.weights.quality,
        },
        "items": [_row_to_dict(r, snap.scanned_at) for r in snap.items],
    }


def _dict_to_row(d: dict[str, Any]) -> RecommendationRowData:
    return RecommendationRowData(
        rank=0,
        total_score=d.get("total_score") or 0.0,
        grade=d.get("grade", ""),
        code=d.get("code", ""),
        name=d.get("name", ""),
        group_key=d.get("group", ""),
        pattern_name=d.get("pattern", "NONE"),
        pattern_score=d.get("pattern_score") or 0.0,
        rs_score=d.get("rs_score") or 0.0,
        quality_score=d.get("quality_score") or 0.0,
        reason=d.get("reason", ""),
        similarity=d.get("similarity"),
        gap20=d.get("gap20"),
        gap60=d.get("gap60"),
        atr=d.get("atr"),
        pullback20=d.get("pullback20"),
        rebound20=d.get("rebound20"),
        vol_ratio=d.get("vol_ratio"),
    )


def dict_to_snapshot(data: dict[str, Any]) -> RecommendationSnapshot:
    w = data.get("weights", {})
    weights = RecommendationWeights(
        rs=w.get("rs", 50.0),
        pattern=w.get("pattern", 35.0),
        quality=w.get("quality", 15.0),
    )
    items = [_dict_to_row(d) for d in data.get("items", [])]
    # rank 재부여
    items.sort(key=lambda r: r.total_score, reverse=True)
    for i, r in enumerate(items, 1):
        r.rank = i
    return RecommendationSnapshot(
        scanned_at=data.get("scanned_at", ""),
        weights=weights,
        items=items,
        schema_version=data.get("schema_version", 1),
    )


# ---------------------------------------------------------------------------
# 원자적 JSON 저장 / 로드
# ---------------------------------------------------------------------------

def save_snapshot_json(
    snapshot: RecommendationSnapshot,
    path: str | Path = _DEFAULT_SNAPSHOT_PATH,
) -> Path:
    """Snapshot → JSON. tmp 파일 작성 후 rename (원자적 교체)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(
        snapshot_to_dict(snapshot),
        ensure_ascii=False,
        indent=2,
    )

    fd, tmp_path = tempfile.mkstemp(
        dir=str(path.parent), suffix=".tmp", prefix=".scan_"
    )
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
    path: str | Path = _DEFAULT_SNAPSHOT_PATH,
) -> RecommendationSnapshot | None:
    """JSON 파일 → Snapshot. 파일 없거나 깨졌으면 None 반환."""
    path = Path(path)
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return dict_to_snapshot(data)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# RecommendationService
# ---------------------------------------------------------------------------

class RecommendationService:
    """scan_items 기반 → QualityScore · TotalScore 계산 → 추천 목록 생성."""

    def build_recommendations(
        self,
        all_rows: List[MainRowData],
        weights: RecommendationWeights | None = None,
        grade_filter: str = "all",
    ) -> List[RecommendationRowData]:
        if weights is None:
            weights = WEIGHT_PRESETS["균형형"]

        results: list[RecommendationRowData] = []
        for r in all_rows:
            quality = compute_quality_score(
                atr=r.atr,
                gap20=r.gap20,
                gap60=r.gap60,
                vol_ratio=r.vol_ratio,
                similarity=r.similarity,
            )
            total = compute_total_score(
                rs_score=r.rs_score,
                pattern_score=r.pattern_score,
                quality_score=quality,
                weights=weights,
            )
            row = RecommendationRowData(
                rank=0,
                total_score=total,
                grade=r.grade,
                code=r.code,
                name=r.name,
                group_key=r.group_key,
                pattern_name=r.pattern_name,
                pattern_score=r.pattern_score,
                rs_score=float(r.rs_score or 0),
                quality_score=quality,
                reason="",
                similarity=r.similarity,
                gap20=r.gap20,
                gap60=r.gap60,
                atr=r.atr,
                pullback20=r.pullback20,
                rebound20=r.rebound20,
                vol_ratio=r.vol_ratio,
            )
            row.reason = _build_reason(row)
            results.append(row)

        # 등급 필터
        if grade_filter == "1":
            results = [r for r in results if r.grade == "1등급"]
        elif grade_filter == "1+2":
            results = [r for r in results if r.grade in ("1등급", "2등급")]

        # TotalScore 내림차순 정렬
        results.sort(key=lambda r: r.total_score, reverse=True)
        for i, r in enumerate(results, 1):
            r.rank = i

        return results

    # ------------------------------------------------------------------
    # Snapshot 생성
    # ------------------------------------------------------------------
    def build_snapshot(
        self,
        rows: List[RecommendationRowData],
        weights: RecommendationWeights | None = None,
        scanned_at: str | None = None,
    ) -> RecommendationSnapshot:
        """추천 결과 → JSON 직렬화 가능한 Snapshot 객체."""
        if weights is None:
            weights = WEIGHT_PRESETS["균형형"]
        if scanned_at is None:
            scanned_at = _now_iso()
        return RecommendationSnapshot(
            scanned_at=scanned_at,
            weights=weights,
            items=list(rows),
            schema_version=_SCHEMA_VERSION,
        )

    # ------------------------------------------------------------------
    # JSON 저장 / 로드
    # ------------------------------------------------------------------
    def save_snapshot_json(
        self,
        snapshot: RecommendationSnapshot,
        path: str | Path = _DEFAULT_SNAPSHOT_PATH,
    ) -> Path:
        """Snapshot → JSON 파일. 원자적 저장(tmp+rename)."""
        return save_snapshot_json(snapshot, path)

    @staticmethod
    def load_snapshot_json(
        path: str | Path = _DEFAULT_SNAPSHOT_PATH,
    ) -> RecommendationSnapshot | None:
        """JSON 파일 → Snapshot. 파일 없거나 깨졌으면 None."""
        return load_snapshot_json(path)


# ---------------------------------------------------------------------------
# Slack / API 쿼리 함수 — JSON 기반 재사용 인터페이스
# ---------------------------------------------------------------------------

def get_top_recommendations(
    n: int = 10,
    *,
    grade_filter: str = "all",
    preset: str | None = None,
    path: str | Path = _DEFAULT_SNAPSHOT_PATH,
) -> list[RecommendationRowData]:
    """저장된 JSON에서 TotalScore 상위 N개를 반환.

    grade_filter: "all" | "1" | "1+2"
    preset: 가중치 프리셋 이름. None이면 저장된 가중치 그대로 사용.
    """
    snap = load_snapshot_json(path)
    if snap is None:
        return []

    items = list(snap.items)

    # 프리셋이 지정되면 TotalScore 재계산
    if preset and preset in WEIGHT_PRESETS:
        weights = WEIGHT_PRESETS[preset]
        for row in items:
            row.total_score = compute_total_score(
                rs_score=row.rs_score,
                pattern_score=row.pattern_score,
                quality_score=row.quality_score,
                weights=weights,
            )

    # 등급 필터
    if grade_filter == "1":
        items = [r for r in items if r.grade == "1등급"]
    elif grade_filter == "1+2":
        items = [r for r in items if r.grade in ("1등급", "2등급")]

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
    grade_filter: str = "all",
    path: str | Path = _DEFAULT_SNAPSHOT_PATH,
) -> list[RecommendationRowData]:
    """저장된 JSON에서 조건 검색.

    keyword: 종목명 또는 코드에 포함된 문자열 (부분 일치)
    group: group_key 정확 일치
    pattern: pattern_name 정확 일치
    """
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
        if row.total_score < min_total_score:
            continue
        if grade_filter == "1" and row.grade != "1등급":
            continue
        if grade_filter == "1+2" and row.grade not in ("1등급", "2등급"):
            continue
        results.append(row)

    results.sort(key=lambda r: r.total_score, reverse=True)
    for i, r in enumerate(results, 1):
        r.rank = i
    return results


def get_stock_detail(
    code: str,
    path: str | Path = _DEFAULT_SNAPSHOT_PATH,
) -> RecommendationRowData | None:
    """저장된 JSON에서 종목코드로 상세 조회."""
    snap = load_snapshot_json(path)
    if snap is None:
        return None
    for row in snap.items:
        if row.code == code:
            return row
    return None


def get_snapshot_meta(
    path: str | Path = _DEFAULT_SNAPSHOT_PATH,
) -> dict[str, Any] | None:
    """저장된 JSON의 메타 정보만 반환 (items 제외)."""
    snap = load_snapshot_json(path)
    if snap is None:
        return None
    return {
        "schema_version": snap.schema_version,
        "scanned_at": snap.scanned_at,
        "weights": {
            "rs": snap.weights.rs,
            "pattern": snap.weights.pattern,
            "quality": snap.weights.quality,
        },
        "total_items": len(snap.items),
        "grade_counts": {
            "1등급": sum(1 for r in snap.items if r.grade == "1등급"),
            "2등급": sum(1 for r in snap.items if r.grade == "2등급"),
            "미분류": sum(1 for r in snap.items if r.grade == "미분류"),
        },
    }
