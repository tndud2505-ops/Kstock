"""Keep real indicator warmup separate from the visible/pattern candle window."""
from __future__ import annotations

INDICATOR_HISTORY_BARS = 300  # Maximum supported MACD slow (200) + signal (100).


def with_indicator_history(chart: dict, period: int) -> dict:
    candles = chart.get("candles")
    if not isinstance(candles, list):
        raise ValueError("chart candles must be a list")
    return {**chart, "period": period, "candles": candles[-period:],
            "indicator_history": candles[max(0, len(candles) - period - INDICATOR_HISTORY_BARS):max(0, len(candles) - period)]}
