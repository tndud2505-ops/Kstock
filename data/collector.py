"""Compatibility wrapper for legacy import path.

Use domains.scan.infra.market_data_collector for new code.
"""

from domains.scan.market_data_collector_infra import MarketDataCollector

__all__ = ["MarketDataCollector"]
