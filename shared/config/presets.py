from __future__ import annotations

from shared.models import FilterCriteria, RecommendationWeights

WEIGHT_PRESETS: dict[str, RecommendationWeights] = {
    "균형형": RecommendationWeights(rs=50, pattern=35, quality=15),
    "RS 우선형": RecommendationWeights(rs=65, pattern=25, quality=10),
    "패턴 우선형": RecommendationWeights(rs=35, pattern=50, quality=15),
    "안정형": RecommendationWeights(rs=40, pattern=30, quality=30),
}

FILTER_PRESETS: dict[str, FilterCriteria] = {
    "초기반전형": FilterCriteria(patterns=["EARLY_TURN"], min_pattern_score=45, rebound20_min=5.0),
    "눌림베이스형": FilterCriteria(patterns=["TIGHT_BASE"], pullback20_min=3.0, pullback20_max=12.0, atr_max=1.8),
    "돌파대기형": FilterCriteria(patterns=["BREAKOUT_READY"], min_pattern_score=50, vol_ratio_min=0.9, recent_drop_recovery_event="박스 상단 근접"),
    "막정배열형": FilterCriteria(ma_states=["BULLISH"], recent_ma_event="정배열 최근 10일"),
    "큰하락후회복형": FilterCriteria(recent_drop_recovery_event="최근 큰하락 후 반등", rebound20_min=5.0),
    "후발강세형": FilterCriteria(min_rs_score=40.0, min_similarity=0.5),
    "저변동성형": FilterCriteria(atr_max=1.5, gap20_min=-2.0, gap20_max=4.0),
}
