from __future__ import annotations

from shared.models import FilterCriteria, RecommendationWeights

WEIGHT_PRESETS: dict[str, RecommendationWeights] = {
    "\uADE0\uD615\uD615": RecommendationWeights(lead_lag=45, chart_type=10, trend_structure=30, quality=15),
    "RS \uC6B0\uC120\uD615": RecommendationWeights(lead_lag=55, chart_type=10, trend_structure=25, quality=10),
    "\uD328\uD134 \uC6B0\uC120\uD615": RecommendationWeights(lead_lag=35, chart_type=20, trend_structure=30, quality=15),
    "\uC548\uC815\uD615": RecommendationWeights(lead_lag=35, chart_type=10, trend_structure=30, quality=25),
}

FILTER_PRESETS: dict[str, FilterCriteria] = {
    "\uCD08\uAE30\uBC18\uC804\uD615": FilterCriteria(patterns=["EARLY_TURN"], min_pattern_score=45, rebound20_min=5.0),
    "\uB20C\uB9BC\uBCA0\uC774\uC2A4\uD615": FilterCriteria(patterns=["TIGHT_BASE"], pullback20_min=3.0, pullback20_max=12.0, atr_max=1.8),
    "\uB3CC\uD30C\uB300\uAE30\uD615": FilterCriteria(patterns=["BREAKOUT_READY"], min_pattern_score=50, vol_ratio_min=0.9, recent_drop_recovery_event="\uBC15\uC2A4 \uC0C1\uB2E8 \uADFC\uC811"),
    "\uB9C9\uC815\uBC30\uC5F4\uD615": FilterCriteria(ma_states=["BULLISH"], recent_ma_event="\uC815\uBC30\uC5F4 \uCD5C\uADFC 10\uC77C"),
    "\uD070\uD558\uB77D\uD6C4\uD68C\uBCF5\uD615": FilterCriteria(recent_drop_recovery_event="\uCD5C\uADFC \uD070\uD558\uB77D \uD6C4 \uBC18\uB4F1", rebound20_min=5.0),
    "\uD6C4\uBC1C\uAC15\uC138\uD615": FilterCriteria(min_rs_score=40.0),
    "\uC800\uBCC0\uB3D9\uC131\uD615": FilterCriteria(atr_max=1.5, gap20_min=-2.0, gap20_max=4.0),
}
