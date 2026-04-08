"""Compatibility wrapper for legacy import path.

Use domains.scan.infra.market_data_collector for new code.
"""

from domains.scan.infra.market_data_collector import MarketDataCollector

__all__ = ["MarketDataCollector"]
