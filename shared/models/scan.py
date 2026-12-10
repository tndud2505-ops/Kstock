from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .market import CollectedSymbolData, SymbolMeta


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
    primary_chart_state: str = "NONE"
    chart_conditions: list[str] = field(default_factory=list)
    feature_dict: dict[str, Any] = field(default_factory=dict)
    pattern_score: float = 0.0
    current_price: int | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    debug_info: dict[str, Any] = field(default_factory=dict)
    foreign_avg_5: float | None = None
    foreign_avg_20: float | None = None
    foreign_avg_40: float | None = None
    foreign_avg_method: str | None = None
    foreign_gap_5: float | None = None
    foreign_gap_20: float | None = None
    foreign_gap_40: float | None = None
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
    primary_chart_state: str = "NONE"
    chart_conditions: list[str] = field(default_factory=list)
    display_group: str = "UNSET"
    warnings_text: str = ""
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    debug_info: dict[str, Any] = field(default_factory=dict)
    feature_dict: dict[str, Any] = field(default_factory=dict)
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
    rs_group_key: str | None = None
    primary_chart_state: str = "NONE"
    chart_conditions: list[str] = field(default_factory=list)
    bullish_score: float = 0.0
    bearish_score: float = 0.0
    breakdown_score: float = 0.0
    signal_reasons: list[str] = field(default_factory=list)
    risk_reasons: list[str] = field(default_factory=list)
    action_hint: str = "관찰 유지"
    warnings: str = ""
    rs_score: float | None = None
    lead_lag_score: float | None = None
    chart_type_score: float | None = None
    trend_structure_score: float | None = None
    quality_score: float | None = None
    score_model_version: str | None = None
    chart_factor_evidence: dict = field(default_factory=dict)
    rs_scoring_version: str | None = None
    lead_lag_status: str | None = None
    lead_lag_days: int | None = None
    similarity: float | None = None
    rs_gap: float | None = None
    rs_value: float | None = None
    leader_code: str | None = None
    leader_name: str | None = None
    leader_rs_value: float | None = None
    is_laggard_candidate: bool = False
    current_price: float | None = None
    ma5: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    ma120: float | None = None
    gap5: float | None = None
    gap20: float | None = None
    gap60: float | None = None
    atr: float | None = None
    atr_definition: str | None = None
    slope5: float | None = None
    slope20: float | None = None
    slope60: float | None = None
    ma20_slope: float | None = None
    ma60_slope: float | None = None
    pullback20: float | None = None
    rebound20: float | None = None
    recent_high_20: float | None = None
    recent_high_60: float | None = None
    recent_high_120: float | None = None
    vol_ratio: float | None = None
    foreign_avg_5: float | None = None
    foreign_avg_20: float | None = None
    foreign_avg_40: float | None = None
    foreign_avg_method: str | None = None
    box_upper: float | None = None
    box_lower: float | None = None
    box_status: str | None = None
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
    group_leader_weakness_score: float = 0.0
    group_breadth_weakness_score: float = 0.0
    market_risk_off_score: float = 0.0
    context_weakening_score: float = 0.0
    group_peer_count: int = 0
    lead_lag_evidence: dict[str, Any] | None = None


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
