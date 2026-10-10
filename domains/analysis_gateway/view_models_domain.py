from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ScanCandidateView:
    code: str
    name: str
    group_key: str | None


@dataclass
class RecommendationView:
    code: str
    name: str
    group_key: str
    signal_state: str
    pattern_name: str
    total_score: float
    rs_score: float
    quality_score: float
    lead_lag_score: float
    chart_type_score: float
    trend_structure_score: float
    trade_setup: str
    execution_status: str
    entry_min: float | None
    entry_max: float | None
    stop_loss: float | None
    target_1: float | None
    target_2: float | None
    risk_reward_1: float | None
    warning_text: str
    raw: Any = None


@dataclass
class StockAnalysisView:
    code: str
    name: str
    group_key: str | None
    row: Any | None = None
    recommendation: Any | None = None
    chart_payload: Any | None = None
    events: dict[str, Any] | None = None


@dataclass
class WatchlistMonitorView:
    code: str
    name: str
    signal_state: str | None
    risk_reasons: list[str] = field(default_factory=list)
    event_summary: str = ""
    event_severity: int | None = None
    action_hint: str = "관찰 유지"


@dataclass
class AutoTradeCandidateView:
    code: str
    name: str
    group_key: str
    signal_state: str
    pattern_name: str
    total_score: float
    rs_score: float
    quality_score: float
    lead_lag_score: float
    chart_type_score: float
    trend_structure_score: float
    trade_setup: str
    execution_status: str
    entry_min: float | None
    entry_max: float | None
    stop_loss: float | None
    target_1: float | None
    target_2: float | None
    risk_reward_1: float | None
    warning_text: str
    risk_reward_2: float | None = None
    suggested_position_pct: float | None = None
    pattern_score: float | None = None
    bullish_score: float | None = None
    bearish_score: float | None = None
    breakdown_score: float | None = None
    atr: float | None = None
    gap20: float | None = None
    gap60: float | None = None
    vol_ratio: float | None = None
    box_upper: float | None = None
    box_lower: float | None = None
    box_status: str | None = None
    pullback20: float | None = None
    rebound20: float | None = None
    group_leader_weakness_score: float | None = None
    group_breadth_weakness_score: float | None = None
    market_risk_off_score: float | None = None
    context_weakening_score: float | None = None
    short_sale_risk_score: float | None = None
    loan_risk_score: float | None = None
    anomaly_risk_score: float | None = None
    anomaly_risk_coverage_ratio: float | None = None
    anomaly_risk_confidence: str | None = None
    anomaly_risk_penalty: float | None = None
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
    preclose_entry_score: float | None = None
    preclose_entry_ready: bool = False
    block_reason: str | None = None
    snapshot_price: float | None = None
    current_price: float | None = None
    latest_price: float | None = None
    latest_price_time: str | None = None
    distance_to_entry_pct: float | None = None
    watch_level: str = "WATCH_NONE"
    watch_reason: str = ""
    watch_interval_sec: int | None = None
    last_checked_at: str | None = None
