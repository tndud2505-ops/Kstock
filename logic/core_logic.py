"""Compatibility facade for legacy logic imports.

New code should import from shared.analysis and domains.*.domain modules.
"""

from domains.recommendation.domain.scoring_logic import (
    build_reason,
    compute_quality_score,
    compute_total_score,
)
from domains.rs.domain.rs_logic import LaggardConfig, compute_rs_groups
from domains.scan.domain.analysis_logic import (
    analyze_collected,
    classify_pattern,
    score_pattern,
)
from domains.scan.domain.filter_logic import apply_main_filter
from domains.scan.domain.signal_logic import (
    build_signal_reasons,
    compute_bearish_score,
    compute_breakdown_score,
    compute_bullish_score,
    decide_scan_pass,
    decide_signal_state,
)
from shared.analysis.price_features import (
    _pct_gap,
    compute_box_levels,
    compute_feature_bundle,
    compute_foreign_avg_prices,
    compute_ma_status,
)
from shared.config.presets import FILTER_PRESETS, WEIGHT_PRESETS

__all__ = [
    "FILTER_PRESETS",
    "LaggardConfig",
    "WEIGHT_PRESETS",
    "_pct_gap",
    "analyze_collected",
    "apply_main_filter",
    "build_reason",
    "build_signal_reasons",
    "classify_pattern",
    "compute_bearish_score",
    "compute_box_levels",
    "compute_breakdown_score",
    "compute_bullish_score",
    "compute_feature_bundle",
    "compute_foreign_avg_prices",
    "compute_ma_status",
    "compute_quality_score",
    "compute_rs_groups",
    "compute_total_score",
    "decide_scan_pass",
    "decide_signal_state",
    "score_pattern",
]
