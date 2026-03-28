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
    grade: str
    ma_status: str
    pattern_name: str
    pattern_score: float
    warnings: str = ""
    rs_score: float | None = None
    similarity: float | None = None
    rs_gap: float | None = None
    is_laggard_candidate: bool = False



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
# ---------------------------------------------------------------------------
# RS (Relative Strength) result models
# ---------------------------------------------------------------------------

@dataclass
class RSItem:
    """Per-code RS result within a group."""
    code: str
    name: str
    group_key: str
    leader_code: str | None
    leader_name: str | None
    rs_value: float | None       # recent N-day return of this code
    rs_gap: float | None         # leader_rs_value - rs_value  (positive = lagging)
    similarity: float | None     # Pearson ρ of daily returns vs leader
    trend_score: float | None    # 0..1  (MA position + slope sign)
    total_score: float | None    # 0..100 composite laggard score
    is_leader: bool = False
    is_laggard_candidate: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class RSGroupResult:
    """RS results for a single group."""
    group_key: str
    leader_code: str | None
    leader_name: str | None
    items: list[RSItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class RSComputedData:
    groups: list[RSGroupResult] = field(default_factory=list)
    by_code: dict[str, RSItem] = field(default_factory=dict)
