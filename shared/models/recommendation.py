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
    primary_chart_state: str = "NONE"
    chart_conditions: list[str] = field(default_factory=list)
    is_watchlist: bool = False
    bullish_score: float = 0.0
    bearish_score: float = 0.0
    breakdown_score: float = 0.0
    similarity: float | None = None
    rs_gap: float | None = None
    leader_code: str | None = None
    leader_name: str | None = None
    is_leader: bool = False
    rs_model_version: str | None = None
    shadow_rs_model_version: str | None = None
    legacy_rs_score: float | None = None
    shadow_rs_score: float | None = None
    rs_industry_key: str | None = None
    rs_industry_label: str | None = None
    industry_momentum_score: float | None = None
    stock_leadership_score: float | None = None
    industry_return_20d: float | None = None
    industry_return_60d: float | None = None
    stock_return_20d: float | None = None
    stock_return_60d: float | None = None
    industry_breadth_20d: float | None = None
    volume_confirmation_score: float | None = None
    leader_confidence: float | None = None
    gap20: float | None = None
    gap60: float | None = None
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
    net_short_balance_ratio: float | None = None
    net_short_balance_change_5d_pct: float | None = None
    net_short_as_of_date: str | None = None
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


@dataclass
class RecommendationSnapshot:
    scanned_at: str
    weights: RecommendationWeights
    items: list[RecommendationRowData] = field(default_factory=list)
    schema_version: int = 4
