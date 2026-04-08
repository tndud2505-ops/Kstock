"""Compatibility facade for legacy imports.

New code should use vertical-slice modules under domains/*.
"""

from domains.chart.application.chart_service import ChartService
from domains.recommendation.application.query_service import (
    get_snapshot_meta,
    get_stock_detail,
    get_top_recommendations,
    search_recommendations,
)
from domains.recommendation.application.recommendation_service import RecommendationService
from domains.rs.application.rs_service import RSService
from domains.scan.application.scan_service import ScanService
from domains.scan.application.stock_service import StockService
from domains.rs.domain.rs_logic import LaggardConfig
from shared.config.presets import FILTER_PRESETS, WEIGHT_PRESETS

__all__ = [
    "ChartService",
    "FILTER_PRESETS",
    "LaggardConfig",
    "RSService",
    "RecommendationService",
    "ScanService",
    "StockService",
    "WEIGHT_PRESETS",
    "get_snapshot_meta",
    "get_stock_detail",
    "get_top_recommendations",
    "search_recommendations",
]
