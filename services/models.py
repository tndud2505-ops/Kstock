from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import pandas as pd


@dataclass
class SymbolMeta:
    code: str
    name: str
    market: str | None = None
    industry: str | None = None
    sub_industry: str | None = None
    is_etf: bool = False
    group_key: str | None = None


@dataclass
class CollectedSymbolData:
    code: str
    name: str
    meta: SymbolMeta
    daily_df: Any
    ok: bool
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    debug_info: dict[str, Any] = field(default_factory=dict)


@dataclass
class AnalysisResult:
    code: str
    name: str
    meta: SymbolMeta
    daily_df: Any
    ok: bool
    ma_status: str
    is_bullish_alignment: bool
    pattern_name: str = "NONE"
    feature_dict: Dict[str, Any] = field(default_factory=dict)
    pattern_score: float = 0.0
    current_price: Optional[int] = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    debug_info: dict[str, Any] = field(default_factory=dict)
    foreign_avg_5: Optional[float] = None
    foreign_avg_20: Optional[float] = None
    foreign_avg_40: Optional[float] = None
    foreign_gap_5: Optional[float] = None
    foreign_gap_20: Optional[float] = None
    foreign_gap_40: Optional[float] = None
    foreign_source_df: Any = None


@dataclass
class ScanItemResult:
    code: str
    name: str
    meta: SymbolMeta
    collected: CollectedSymbolData
    ok: bool
    ma_status: str
    pattern_name: str = "NONE"
    display_group: str = "UNSET"
    warnings_text: str = ""
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    debug_info: dict[str, Any] = field(default_factory=dict)
    feature_dict: Dict[str, Any] = field(default_factory=dict)
    pattern_score: float = 0.0


@dataclass
class ScanDecision:
    ok: bool
    reason: str | None = None


@dataclass
class MainRowData:
    code: str
    name: str
    group_key: str
    signal_state: str
    ma_status: str
    pattern_name: str
    pattern_score: float
    bullish_score: float = 0.0
    bearish_score: float = 0.0
    breakdown_score: float = 0.0
    signal_reasons: list[str] = field(default_factory=list)
    risk_reasons: list[str] = field(default_factory=list)
    action_hint: str = "관찰 유지"
    warnings: str = ""
    rs_score: float | None = None
    similarity: float | None = None
    rs_gap: float | None = None
    is_laggard_candidate: bool = False
    ma5: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    ma120: float | None = None
    gap5: float | None = None
    gap20: float | None = None
    gap60: float | None = None
    atr: float | None = None
    slope5: float | None = None
    slope20: float | None = None
    slope60: float | None = None
    pullback20: float | None = None
    rebound20: float | None = None
    vol_ratio: float | None = None
    box_upper: float | None = None
    box_lower: float | None = None
    box_width_pct: float | None = None
    breakout_proximity_pct: float | None = None
    days_since_bullish_alignment: int | None = None
    days_since_ma5_cross_ma20: int | None = None
    days_since_ma20_cross_ma60: int | None = None
    days_since_ma5_cross_down_ma20: int | None = None
    days_since_ma20_cross_down_ma60: int | None = None
    days_since_price_cross_above_ma5: int | None = None
    days_since_price_cross_above_ma20: int | None = None
    days_since_price_cross_below_ma5: int | None = None
    days_since_price_cross_below_ma20: int | None = None
    recent_large_drop_pct_20d: float | None = None
    recent_large_drop_pct_60d: float | None = None


@dataclass
class ChartPayload:
    code: str
    name: str
    title: str
    meta: Any
    daily_df: pd.DataFrame | None
    feature_dict: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    message: str = ""
    valid: bool = False
    row_count: int = 0
    last_date: str | None = None
    last_close: float | None = None


@dataclass
class RSItem:
    code: str
    name: str
    group_key: str
    leader_code: str | None
    leader_name: str | None
    rs_value: float | None
    rs_gap: float | None
    similarity: float | None
    trend_score: float | None
    total_score: float | None
    is_leader: bool = False
    is_laggard_candidate: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class RSGroupResult:
    group_key: str
    leader_code: str | None
    leader_name: str | None
    items: list[RSItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class RSComputedData:
    groups: list[RSGroupResult] = field(default_factory=list)
    by_code: dict[str, RSItem] = field(default_factory=dict)


@dataclass
class ComparisonRule:
    enabled: bool = False
    left: str = ""
    operator: str = ">"
    right_mode: str = "field"
    right: str = ""
    value: float | None = None
    within_days: int | None = None


@dataclass
class FilterCriteria:
    patterns: list[str] = field(default_factory=list)
    ma_states: list[str] = field(default_factory=list)
    min_pattern_score: float = 0.0
    min_rs_score: float = 0.0
    min_similarity: float = 0.0
    group_keys: list[str] = field(default_factory=list)
    gap20_min: float | None = None
    gap20_max: float | None = None
    atr_max: float | None = None
    gap60_min: float | None = None
    gap60_max: float | None = None
    pullback20_min: float | None = None
    pullback20_max: float | None = None
    rebound20_min: float | None = None
    rebound20_max: float | None = None
    vol_ratio_min: float | None = None
    vol_ratio_max: float | None = None
    recent_ma_event: str | None = None
    recent_drop_recovery_event: str | None = None
    comparison_rules: list[ComparisonRule] = field(default_factory=list)


@dataclass
class RecommendationWeights:
    rs: float = 50.0
    pattern: float = 35.0
    quality: float = 15.0

    def normalized(self) -> tuple[float, float, float]:
        total = self.rs + self.pattern + self.quality
        if total <= 0:
            return (1.0 / 3, 1.0 / 3, 1.0 / 3)
        return (self.rs / total, self.pattern / total, self.quality / total)


@dataclass
class RecommendationRowData:
    rank: int
    total_score: float
    signal_state: str
    code: str
    name: str
    group_key: str
    pattern_name: str
    pattern_score: float
    rs_score: float
    quality_score: float
    reason: str
    is_watchlist: bool = False
    bullish_score: float = 0.0
    bearish_score: float = 0.0
    breakdown_score: float = 0.0
    similarity: float | None = None
    gap20: float | None = None
    gap60: float | None = None
    atr: float | None = None
    pullback20: float | None = None
    rebound20: float | None = None
    vol_ratio: float | None = None


@dataclass
class RecommendationSnapshot:
    scanned_at: str
    weights: RecommendationWeights
    items: list[RecommendationRowData] = field(default_factory=list)
    schema_version: int = 2
