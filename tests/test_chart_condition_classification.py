from __future__ import annotations

from domains.scan.analysis_logic_domain import classify_chart_conditions


def test_chart_conditions_can_coexist() -> None:
    conditions = classify_chart_conditions(
        ma_status="BULLISH",
        slope20=0.05,
        slope60=0.02,
        gap_ma20_pct=12.5,
        gap_ma60_pct=20.0,
        atr=3.7,
        pullback_from_20d_high_pct=2.0,
        rebound_from_20d_low_pct=18.0,
        vol_ratio_5_20=1.7,
        breakout_proximity_pct=1.5,
        box_width_pct=12.0,
    )

    assert "EXTENDED" in conditions
    assert "VOLUME_EXPANSION" in conditions
    assert "VOLATILITY_EXPANSION" in conditions
    assert "BOX_TOP_NEAR" in conditions
    assert "BREAKOUT_READY" not in conditions
    assert "UP_CHANNEL" not in conditions
