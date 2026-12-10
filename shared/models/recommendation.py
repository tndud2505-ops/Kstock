from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass
class TradePlan:
    trade_side: Literal["long", "short_like", "avoid"] = "avoid"
    trade_setup: Literal["breakout", "pullback", "rebound", "breakdown_follow", "none"] = "none"
    entry_min: float | None = None
    entry_max: float | None = None
    stop_loss: float | None = None
    target_1: float | None = None
    target_2: float | None = None
    risk_reward_1: float | None = None
    risk_reward_2: float | None = None
    suggested_position_pct: float = 5.0
    execution_status: Literal["now", "wait", "chase_forbidden"] = "wait"
    execution_reason: str = "조건 확인 후 대기"
    warning_text: str = "관망"


@dataclass(init=False)
class RecommendationWeights:
    lead_lag: float = 45.0
    chart_type: float = 10.0
    trend_structure: float = 30.0
    quality: float = 15.0

    def __init__(
        self,
        lead_lag: float = 45.0,
        chart_type: float = 10.0,
        trend_structure: float = 30.0,
        quality: float = 15.0,
        *,
        rs: float | None = None,
        pattern: float | None = None,
    ) -> None:
        """Create four-factor weights while accepting legacy snapshots.

        Legacy ``rs/pattern/quality`` payloads remain readable, but their
        combined pattern weight is assigned to trend structure with no chart
        type contribution.  Runtime deployment profiles are validated
        separately and must use the four explicit keys.
        """
        self._legacy_three_factor = rs is not None or pattern is not None
        if rs is not None or pattern is not None:
            self.lead_lag = float(50.0 if rs is None else rs)
            self.chart_type = 0.0
            self.trend_structure = float(35.0 if pattern is None else pattern)
            self.quality = float(quality)
            return
        self.lead_lag = float(lead_lag)
        self.chart_type = float(chart_type)
        self.trend_structure = float(trend_structure)
        self.quality = float(quality)

    @property
    def rs(self) -> float:
        return self.lead_lag

    @property
    def pattern(self) -> float:
        return self.chart_type + self.trend_structure

    def normalized(self) -> tuple[float, float, float, float]:
        total = self.lead_lag + self.chart_type + self.trend_structure + self.quality
        if total <= 0:
            return (0.25, 0.25, 0.25, 0.25)
        return (
            self.lead_lag / total,
            self.chart_type / total,
            self.trend_structure / total,
            self.quality / total,
        )


@dataclass
class RecommendationRowData:
    rank: int
    total_score: float | None
    signal_state: str
    code: str
    name: str
    group_key: str
    pattern_name: str
    pattern_score: float
    rs_score: float
    quality_score: float
    reason: str
    lead_lag_score: float = 0.0
    chart_type_score: float | None = None
    trend_structure_score: float | None = None
    score_model_version: str | None = None
    chart_factor_evidence: dict = field(default_factory=dict)
    rs_group_key: str | None = None
    primary_chart_state: str = "NONE"
    chart_conditions: list[str] = field(default_factory=list)
    is_watchlist: bool = False
    bullish_score: float = 0.0
    bearish_score: float = 0.0
    breakdown_score: float = 0.0
    similarity: float | None = None
    rs_scoring_version: str | None = None
    lead_lag_status: str | None = None
    lead_lag_days: int | None = None
    rs_gap: float | None = None
    gap20: float | None = None
    gap60: float | None = None
    slope20: float | None = None
    slope60: float | None = None
    ma20_slope: float | None = None
    ma60_slope: float | None = None
    ma120: float | None = None
    atr: float | None = None
    atr_definition: str | None = None
    pullback20: float | None = None
    rebound20: float | None = None
    vol_ratio: float | None = None
    foreign_avg_5: float | None = None
    foreign_avg_20: float | None = None
    foreign_avg_40: float | None = None
    foreign_avg_method: str | None = None
    group_leader_weakness_score: float = 0.0
    group_breadth_weakness_score: float = 0.0
    market_risk_off_score: float = 0.0
    context_weakening_score: float = 0.0
    short_sale_risk_score: float = 0.0
    loan_risk_score: float = 0.0
    anomaly_risk_score: float | None = None
    anomaly_risk_coverage_ratio: float | None = None
    anomaly_risk_confidence: str | None = None
    anomaly_risk_penalty: float = 0.0
    anomaly_risk_flags: list[str] = field(default_factory=list)
    short_trade_ratio: float | None = None
    short_trade_ratio_5d: float | None = None
    short_trade_ratio_20d: float | None = None
    short_trade_qty: int | None = None
    short_trade_qty_5d: int | None = None
    short_trade_qty_20d: int | None = None
    short_trade_value_krw: float | None = None
    short_trade_value_ratio: float | None = None
    short_trade_value_40d_avg_krw: float | None = None
    short_trade_value_40d_multiple: float | None = None
    short_avg_price_krw: float | None = None
    net_short_balance_ratio: float | None = None
    net_short_balance_change_5d_pct: float | None = None
    net_short_as_of_date: str | None = None
    loan_balance: int | None = None
    loan_change_5d_pct: float | None = None
    short_component_status: str | None = None
    net_short_component_status: str | None = None
    loan_component_status: str | None = None
    anomaly_as_of_date: str | None = None
    anomaly_risk_scoring_version: str | None = None
    preclose_entry_score: float = 0.0
    preclose_rank: int | None = None
    preclose_price: float | None = None
    preclose_price_at: str | None = None
    preclose_price_source: str | None = None
    trade_plan: TradePlan | None = None
    scanned_at: str | None = None
    rs_value: float | None = None
    leader_code: str | None = None
    leader_name: str | None = None
    leader_rs_value: float | None = None
    is_laggard_candidate: bool = False
    current_price: float | None = None
    ma5: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    gap5: float | None = None
    slope5: float | None = None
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
    lead_lag_evidence: dict[str, object] | None = None


@dataclass
class RecommendationSnapshot:
    scanned_at: str
    weights: RecommendationWeights
    items: list[RecommendationRowData] = field(default_factory=list)
    schema_version: int = 4
