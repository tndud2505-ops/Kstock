"""Compatibility facade for legacy imports.

New code should use vertical-slice modules under domains/*.
"""

from domains.chart.chart_service_application import ChartService
from domains.recommendation.query_service_application import (
    get_snapshot_meta,
    get_stock_detail,
    get_top_recommendations,
    search_recommendations,
)
from domains.recommendation.recommendation_service_application import RecommendationService
from domains.rs.rs_service_application import RSService
from domains.scan.scan_service_application import ScanService
from domains.scan.stock_service_application import StockService
from domains.rs.rs_logic_domain import LaggardConfig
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
