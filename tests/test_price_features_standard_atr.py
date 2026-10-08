from __future__ import annotations

import pandas as pd

from shared.analysis.price_features import compute_feature_bundle, compute_foreign_avg_prices
from shared.analysis.price_features import compute_box_levels, compute_box_observation


def test_box_observation_distinguishes_absence_without_changing_levels() -> None:
    formed = pd.DataFrame({"high": [110.0] * 40, "low": [90.0] * 40, "close": [100.0] * 40})
    narrow = formed.assign(high=101.0, low=99.0)
    wide = formed.assign(high=150.0)
    outside = formed.assign(close=120.0)
    flat = formed.assign(high=100.0, low=100.0)
    cases = [
        (formed, (110.0, 90.0, "observed")),
        (narrow, (None, None, "not_formed")),
        (wide, (None, None, "not_formed")),
        (outside, (None, None, "not_formed")),
        (flat, (None, None, "not_formed")),
        (formed.iloc[:19], (None, None, "insufficient_data")),
        (formed.assign(high=float("nan")), (None, None, "insufficient_data")),
        (formed.assign(close=float("nan")), (None, None, "insufficient_data")),
        (formed.drop(columns="close"), (None, None, "insufficient_data")),
        (formed.assign(low=-1.0), (None, None, "unavailable")),
        (None, (None, None, "insufficient_data")),
    ]
    for frame, expected in cases:
        assert compute_box_observation(frame) == expected
        assert compute_box_levels(frame) == expected[:2]
    assert compute_feature_bundle(formed.iloc[:19]) == {}


def test_feature_bundle_uses_true_range_for_standard_atr_percent() -> None:
    frame = pd.DataFrame(
        {
            "date": [f"202601{day:02d}" for day in range(1, 21)],
            "open": [100.0] * 20,
            "high": [110.0] * 20,
            "low": [90.0] * 20,
            "close": [100.0] * 20,
            "volume": [1_000.0] * 20,
        }
    )

    features = compute_feature_bundle(frame)

    assert features["atr_pct"] == 20.0
    assert features["close_move_pct_14"] == 0.0


def test_feature_bundle_wilder_atr_includes_gap_against_previous_close() -> None:
    closes = [100.0] * 14 + [110.0] * 6
    frame = pd.DataFrame(
        {
            "date": [f"202602{day:02d}" for day in range(1, 21)],
            "open": closes,
            "high": [101.0] * 14 + [111.0] * 6,
            "low": [99.0] * 14 + [109.0] * 6,
            "close": closes,
            "volume": [1_000.0] * 20,
        }
    )

    features = compute_feature_bundle(frame)

    # The first gap day has TR 11, then Wilder smoothing decays toward TR 2.
    assert features["atr_pct"] > 2.0
    assert features["atr_pct"] < 3.0


def test_standard_atr_sorts_daily_bars_and_does_not_mix_in_a_live_quote() -> None:
    frame = pd.DataFrame(
        {
            "date": [f"202603{day:02d}" for day in range(20, 0, -1)],
            "open": [100.0] * 20,
            "high": [110.0] * 20,
            "low": [90.0] * 20,
            "close": [100.0] * 20,
            "volume": [1_000.0] * 20,
        }
    )

    features = compute_feature_bundle(frame, current_price=150.0)

    assert features["atr_pct"] == 20.0


def test_feature_bundle_exposes_recent_ohlc_resistance_highs() -> None:
    highs = [100.0] * 120
    highs[0] = 300.0
    highs[70] = 250.0
    highs[105] = 200.0
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-02", periods=120, freq="B").strftime("%Y%m%d"),
            "open": [90.0] * 120,
            "high": highs,
            "low": [80.0] * 120,
            "close": [90.0] * 120,
            "volume": [1_000.0] * 120,
        }
    )

    features = compute_feature_bundle(frame)

    assert features["recent_high_20"] == 200.0
    assert features["recent_high_60"] == 250.0
    assert features["recent_high_120"] == 300.0



def test_foreign_buy_average_uses_gross_buy_amount_and_quantity() -> None:
    foreign = pd.DataFrame(
        {
            "date": ["20260101", "20260102", "20260103"],
            "foreign_buy_qty": [100.0, 300.0, 100.0],
            "foreign_buy_amt": [1_000.0, 3_600.0, 1_500.0],
        }
    )
    daily = pd.DataFrame(
        {
            "date": ["20260101", "20260102", "20260103"],
            "close": [10.0, 12.0, 15.0],
        }
    )

    avg_2, avg_3, _, gap_2, gap_3, _ = compute_foreign_avg_prices(
        foreign,
        daily,
        windows=(2, 3, 4),
    )

    assert avg_2 == 12.75
    assert avg_3 == 12.2
    assert abs(gap_2 - (15.0 / 12.75 - 1.0) * 100.0) < 1e-10
    assert abs(gap_3 - (15.0 / 12.2 - 1.0) * 100.0) < 1e-10


def test_foreign_buy_average_rejects_legacy_signed_net_flow_rows() -> None:
    foreign = pd.DataFrame(
        {
            "date": ["20260101", "20260102"],
            "foreign_net_qty": [1_000.0, -900.0],
            "foreign_net_amt": [10_000.0, -10_800.0],
        }
    )
    daily = pd.DataFrame(
        {
            "date": ["20260101", "20260102"],
            "close": [10.0, 12.0],
        }
    )

    assert compute_foreign_avg_prices(foreign, daily, windows=(1, 2, 3)) == (
        None,
        None,
        None,
        None,
        None,
        None,
    )


def test_foreign_buy_average_requires_every_trading_date_in_the_window() -> None:
    foreign = pd.DataFrame(
        {
            "date": ["20260101", "20260103"],
            "foreign_buy_qty": [100.0, 100.0],
            "foreign_buy_amt": [1_000.0, 1_500.0],
        }
    )
    daily = pd.DataFrame(
        {
            "date": ["20260101", "20260102", "20260103"],
            "close": [10.0, 12.0, 15.0],
        }
    )

    assert compute_foreign_avg_prices(foreign, daily, windows=(1, 2, 3)) == (
        15.0,
        None,
        None,
        0.0,
        None,
        None,
    )
