from __future__ import annotations

from dataclasses import dataclass, field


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
    rs_model_version: str | None = None
    shadow_rs_model_version: str | None = None
    legacy_total_score: float | None = None
    shadow_total_score: float | None = None
    rs_industry_key: str | None = None
    rs_industry_label: str | None = None
    industry_momentum_score: float | None = None
    stock_leadership_score: float | None = None
    industry_return_20d: float | None = None
    industry_return_60d: float | None = None
    stock_return_20d: float | None = None
    stock_return_60d: float | None = None
    industry_breadth_20d: float | None = None
    volume_ratio_5_20: float | None = None
    volume_confirmation_score: float | None = None
    leader_confidence: float | None = None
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
    active_model_version: str | None = None
    shadow_model_version: str | None = None
