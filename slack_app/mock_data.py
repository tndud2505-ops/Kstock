"""
더미 데이터 & 데이터 접근 함수.
나중에 recommendation_service 의 JSON 쿼리 함수로 교체.
"""
from __future__ import annotations
from typing import Any

# ── 필터 설명 텍스트 ──────────────────────────────────────────
FILTER_DESCRIPTIONS: list[dict[str, str]] = [
    {
        "title": "PatternScore",
        "text": (
            "차트 모양 자체의 완성도를 점수화한 값입니다. "
            "높을수록 패턴이 더 잘 형성된 종목입니다."
        ),
    },
    {
        "title": "RS",
        "text": (
            "같은 그룹 내 리더 대비 후발 강도 점수입니다. "
            "높을수록 추천에 유리합니다."
        ),
    },
    {
        "title": "Similarity",
        "text": (
            "그룹 리더와 움직임이 얼마나 비슷한지 보여줍니다. "
            "높을수록 리더 흐름을 따라갈 가능성이 큽니다."
        ),
    },
    {
        "title": "gap20",
        "text": (
            "현재가가 20일선에서 얼마나 떨어져 있는지입니다. "
            "너무 높으면 과열, 너무 낮으면 약세일 수 있습니다. "
            "보통 적당히 20일선 근처가 유리합니다."
        ),
    },
    {
        "title": "ATR",
        "text": (
            "최근 변동성입니다. "
            "낮을수록 흔들림이 적고 차트가 깔끔합니다."
        ),
    },
    {
        "title": "gap60",
        "text": (
            "현재가가 60일선에서 얼마나 떨어져 있는지입니다. "
            "중기 추세 위치를 보는 데 사용합니다. "
            "너무 높거나 너무 낮은 값은 주의가 필요합니다."
        ),
    },
    {
        "title": "pullback20",
        "text": (
            "최근 20일 고점에서 얼마나 눌렸는지입니다. "
            "적당한 눌림은 건강한 조정으로 볼 수 있습니다."
        ),
    },
    {
        "title": "rebound20",
        "text": (
            "최근 20일 저점에서 얼마나 반등했는지입니다. "
            "높을수록 저점 반등 에너지가 있다고 볼 수 있습니다."
        ),
    },
    {
        "title": "vol_ratio",
        "text": (
            "최근 거래량이 평소보다 얼마나 붙었는지입니다. "
            "너무 적으면 힘이 약하고, 적당히 살아 있는 거래량이 유리합니다."
        ),
    },
]

# ── 패턴 목록 ────────────────────────────────────────────────
PATTERNS = [
    "EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY",
    "UP_CHANNEL", "EXTENDED", "WEAK_MIXED", "NONE",
]

# ── 그룹 목록 ────────────────────────────────────────────────
GROUPS = [
    "semiconductor", "auto", "battery", "bio", "shipbuilding",
    "internet", "defense", "bank", "insurance", "securities",
    "steel", "chemical", "energy", "utility", "retail",
]

# ── 추천 프리셋 ──────────────────────────────────────────────
WEIGHT_PRESETS: dict[str, dict[str, float]] = {
    "균형형":     {"rs": 50, "pattern": 35, "quality": 15},
    "RS 우선형":  {"rs": 65, "pattern": 25, "quality": 10},
    "패턴 우선형": {"rs": 35, "pattern": 50, "quality": 15},
    "안정형":     {"rs": 40, "pattern": 30, "quality": 30},
}

FILTER_PRESETS = ["초기반전형", "눌림베이스형", "돌파대기형", "후발강세형", "저변동성형"]

# ── 더미 추천 데이터 ─────────────────────────────────────────
MOCK_RECOMMENDATIONS: list[dict[str, Any]] = [
    {
        "rank": 1, "code": "005930", "name": "삼성전자",
        "group": "semiconductor", "pattern": "TIGHT_BASE",
        "pattern_score": 78.0, "rs_score": 72.5, "quality_score": 81.2,
        "total_score": 76.8, "similarity": 0.88, "grade": "1등급",
        "gap20": 1.2, "gap60": 3.1, "pullback20": -4.5, "rebound20": 3.8,
        "vol_ratio": 1.35, "atr": 1.6,
        "reason": "TIGHT_BASE / RS 72.5 / gap20 1.2% / ATR 1.6% / rebound20 3.8%",
    },
    {
        "rank": 2, "code": "000660", "name": "SK하이닉스",
        "group": "semiconductor", "pattern": "EARLY_TURN",
        "pattern_score": 71.0, "rs_score": 68.3, "quality_score": 74.5,
        "total_score": 70.9, "similarity": 0.82, "grade": "1등급",
        "gap20": 0.8, "gap60": 2.4, "pullback20": -6.1, "rebound20": 4.2,
        "vol_ratio": 1.52, "atr": 2.1,
        "reason": "EARLY_TURN / RS 68.3 / gap20 0.8% / ATR 2.1% / rebound20 4.2%",
    },
    {
        "rank": 3, "code": "373220", "name": "LG에너지솔루션",
        "group": "battery", "pattern": "BREAKOUT_READY",
        "pattern_score": 82.0, "rs_score": 55.1, "quality_score": 69.8,
        "total_score": 65.4, "similarity": 0.71, "grade": "1등급",
        "gap20": 2.5, "gap60": 5.2, "pullback20": -3.2, "rebound20": 5.1,
        "vol_ratio": 1.80, "atr": 2.5,
        "reason": "BREAKOUT_READY / RS 55.1 / gap20 2.5% / ATR 2.5% / rebound20 5.1%",
    },
    {
        "rank": 4, "code": "035420", "name": "NAVER",
        "group": "internet", "pattern": "TIGHT_BASE",
        "pattern_score": 68.0, "rs_score": 61.7, "quality_score": 72.3,
        "total_score": 65.1, "similarity": 0.76, "grade": "1등급",
        "gap20": 0.5, "gap60": 1.8, "pullback20": -5.0, "rebound20": 2.9,
        "vol_ratio": 1.15, "atr": 1.8,
        "reason": "TIGHT_BASE / RS 61.7 / gap20 0.5% / ATR 1.8% / rebound20 2.9%",
    },
    {
        "rank": 5, "code": "051910", "name": "LG화학",
        "group": "chemical", "pattern": "EARLY_TURN",
        "pattern_score": 62.0, "rs_score": 58.4, "quality_score": 66.1,
        "total_score": 61.2, "similarity": 0.69, "grade": "2등급",
        "gap20": -0.3, "gap60": 1.1, "pullback20": -8.2, "rebound20": 6.3,
        "vol_ratio": 1.05, "atr": 2.3,
        "reason": "EARLY_TURN / RS 58.4 / gap20 -0.3% / ATR 2.3% / rebound20 6.3%",
    },
    {
        "rank": 6, "code": "006400", "name": "삼성SDI",
        "group": "battery", "pattern": "UP_CHANNEL",
        "pattern_score": 55.0, "rs_score": 52.0, "quality_score": 63.0,
        "total_score": 55.8, "similarity": 0.65, "grade": "2등급",
        "gap20": 1.8, "gap60": 4.0, "pullback20": -3.8, "rebound20": 2.5,
        "vol_ratio": 0.95, "atr": 2.0,
        "reason": "UP_CHANNEL / RS 52.0 / gap20 1.8% / ATR 2.0% / rebound20 2.5%",
    },
    {
        "rank": 7, "code": "105560", "name": "KB금융",
        "group": "bank", "pattern": "TIGHT_BASE",
        "pattern_score": 72.0, "rs_score": 48.5, "quality_score": 70.0,
        "total_score": 58.3, "similarity": 0.73, "grade": "2등급",
        "gap20": 0.2, "gap60": 0.9, "pullback20": -2.5, "rebound20": 1.8,
        "vol_ratio": 0.88, "atr": 1.2,
        "reason": "TIGHT_BASE / RS 48.5 / gap20 0.2% / ATR 1.2% / rebound20 1.8%",
    },
]


# ── 데이터 접근 함수 (나중에 JSON 쿼리 서비스로 교체) ────────

def get_top_recommendations(
    n: int = 5,
    preset: str | None = None,
    grade_filter: str = "all",
) -> list[dict[str, Any]]:
    """상위 N 추천. TODO: recommendation_service.get_top_recommendations 으로 교체."""
    rows = MOCK_RECOMMENDATIONS
    if grade_filter == "1":
        rows = [r for r in rows if r["grade"] == "1등급"]
    elif grade_filter == "1+2":
        rows = [r for r in rows if r["grade"] in ("1등급", "2등급")]
    return rows[:n]


def search_recommendations(
    *,
    pattern: str | None = None,
    min_pattern_score: float = 0,
    min_rs: float = 0,
    min_similarity: float = 0,
    group: str | None = None,
    gap20_min: float | None = None,
    gap20_max: float | None = None,
    atr_max: float | None = None,
) -> list[dict[str, Any]]:
    """조건 검색. TODO: recommendation_service.search_recommendations 으로 교체."""
    results = []
    for r in MOCK_RECOMMENDATIONS:
        if pattern and r["pattern"] != pattern:
            continue
        if r["pattern_score"] < min_pattern_score:
            continue
        if (r["rs_score"] or 0) < min_rs:
            continue
        if (r["similarity"] or 0) < min_similarity:
            continue
        if group and r["group"] != group:
            continue
        if gap20_min is not None and (r["gap20"] or 0) < gap20_min:
            continue
        if gap20_max is not None and (r["gap20"] or 0) > gap20_max:
            continue
        if atr_max is not None and (r["atr"] or 0) > atr_max:
            continue
        results.append(r)
    return results


def get_stock_detail(code: str) -> dict[str, Any] | None:
    """단건 상세. TODO: recommendation_service.get_stock_detail 으로 교체."""
    for r in MOCK_RECOMMENDATIONS:
        if r["code"] == code:
            return r
    return None


def get_snapshot_meta() -> dict[str, Any]:
    """스냅샷 메타. TODO: recommendation_service.get_snapshot_meta 으로 교체."""
    return {
        "scanned_at": "2026-03-29T09:30:00+09:00",
        "total_items": len(MOCK_RECOMMENDATIONS),
        "grade_counts": {"1등급": 4, "2등급": 3, "미분류": 0},
    }
