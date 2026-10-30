from __future__ import annotations

import math

import pandas as pd
import pytest

from scripts.public_search_history import build_search_history


def bars(count=270):
    return [{"date": day.strftime("%Y%m%d"), "open": 100 + i % 13,
             "close": 100 + i % 13, "high": 10000, "low": 1, "volume": 1000 + i}
            for i, day in enumerate(pd.bdate_range("2025-01-02", periods=count))]


def test_extrema_use_each_dated_close_window_and_keep_existing_periods():
    candles = bars()
    for i, close in ((0, 900), (1, 1), (30, 200), (40, 50), (269, 125)):
        candles[i]["close"] = close
    history = build_search_history({"candles": candles}, {})
    assert len(history["dates"]) == 22
    for position, day in enumerate(history["dates"]):
        end = next(i for i, bar in enumerate(candles) if bar["date"] == day)
        for period in (5, 20, 60, 250):
            sample = [bar["close"] for bar in candles[max(0, end - period + 1):end + 1]]
            expected = {"pullback": (max(sample) - sample[-1]) / max(sample) * 100,
                        "rebound": (sample[-1] - min(sample)) / min(sample) * 100}
            for metric, value in expected.items():
                observed = history["columns"][f"{metric}{period}"][position]
                if len(sample) < period:
                    assert observed is None
                else:
                    assert observed == pytest.approx(round(value, 2), abs=1e-9)
    assert history["columns"]["pullback250"][-1] == pytest.approx(37.5)
    assert history["columns"]["rebound250"][-1] == pytest.approx(150)
    assert "slope250" not in history["columns"] and "range250" not in history["columns"]
    future = {**candles[-1], "date": "20270104", "close": 99999}
    extended = build_search_history({"candles": [*candles, future]}, {})
    for metric in ("pullback250", "rebound250"):
        assert extended["columns"][metric][-2] == history["columns"][metric][-1]


@pytest.mark.parametrize("invalid", [None, 0, -1, float("nan"), float("inf"), -float("inf")])
def test_250_requires_a_full_finite_positive_close_window(invalid):
    short = bars(249)
    assert build_search_history({"candles": short}, {})["columns"]["pullback250"][-1] is None
    candles = bars(250)
    candles[0]["close"] = invalid
    # A scanner-shaped value cannot manufacture search-only warmup evidence.
    history = build_search_history({"candles": candles}, {
        "current_price": candles[-1]["close"], "pullback250": 0, "rebound250": 0,
    })
    assert history["columns"]["pullback250"][-1] is None
    assert history["columns"]["rebound250"][-1] is None
    constant = [{**bar, "close": 100} for bar in bars(250)]
    valid = build_search_history({"candles": constant}, {})
    assert valid["columns"]["pullback250"][-1] == 0
    assert valid["columns"]["rebound250"][-1] == 0


def test_250_can_use_verified_cache_warmup_without_reading_future(tmp_path):
    candles = bars()
    chart = {"indicator_history": candles[-180:-120], "candles": candles[-120:]}
    cache = tmp_path / "000001.pkl"
    full = [*candles, {**candles[-1], "date": "20270104", "close": 99999}]
    pd.DataFrame(full).to_pickle(cache)
    expected = build_search_history({"candles": candles}, {})
    actual = build_search_history(chart, {}, daily_cache=cache)
    for metric in ("pullback250", "rebound250"):
        assert actual["columns"][metric] == expected["columns"][metric]
        assert any(value is not None and math.isfinite(value) for value in actual["columns"][metric])
        assert all(value is None for value in build_search_history(chart, {})["columns"][metric])
    assert build_search_history({"candles": full}, {}, scanner_date=candles[-1]["date"])["dates"] == []
