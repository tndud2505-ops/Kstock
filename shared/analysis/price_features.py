from __future__ import annotations

import math
from typing import Any

import pandas as pd


ATR_DEFINITION = "wilder_true_range_14_v1"
FOREIGN_AVG_METHOD = "gross_foreign_buy_vwap_v1"


def _close_series_with_intraday_override(
    df: pd.DataFrame,
    *,
    current_price: float | None = None,
) -> pd.Series | None:
    if df is None or "close" not in df.columns:
        return None
    try:
        close = pd.to_numeric(df["close"], errors="coerce").ffill().copy()
        if current_price is not None:
            try:
                normalized = float(current_price)
            except Exception:
                normalized = None
            if normalized is not None and normalized > 0 and len(close) > 0:
                close.iloc[-1] = normalized
        return close
    except Exception:
        return None


def compute_ma_status(df: pd.DataFrame, *, current_price: float | None = None) -> str:
    if df is None or len(df) < 120 or "close" not in df.columns:
        return "INSUFFICIENT"
    try:
        close = _close_series_with_intraday_override(df, current_price=current_price)
        if close is None:
            return "ERROR"
        ma5 = close.rolling(5).mean().iloc[-1]
        ma20 = close.rolling(20).mean().iloc[-1]
        ma60 = close.rolling(60).mean().iloc[-1]
        ma120 = close.rolling(120).mean().iloc[-1]
        if any(pd.isna(v) for v in (ma5, ma20, ma60, ma120)):
            return "INSUFFICIENT"
        if float(ma5) > float(ma20) > float(ma60) > float(ma120):
            return "BULLISH"
        return "MIXED"
    except Exception:
        return "ERROR"


def _is_nan(v: float) -> bool:
    return v != v


def _linreg_slope_pct(arr: list[float], window: int) -> float:
    if len(arr) < window:
        return float("nan")
    y = arr[-window:]
    x_mean = (window - 1) / 2.0
    y_mean = sum(y) / window
    num = sum((i - x_mean) * (y[i] - y_mean) for i in range(window))
    denom = sum((i - x_mean) ** 2 for i in range(window))
    if denom == 0 or abs(y_mean) < 1e-9:
        return 0.0
    return (num / denom) / abs(y_mean) * 100.0


def _legacy_close_move_pct(arr: list[float], window: int = 14) -> float:
    if len(arr) < window + 1:
        return float("nan")
    ranges = [abs(arr[-(window - i)] - arr[-(window - i) - 1]) for i in range(window)]
    mean_close = sum(arr[-window:]) / window
    if mean_close < 1e-9:
        return float("nan")
    return (sum(ranges) / window) / mean_close * 100.0


def _wilder_atr_pct(
    df: pd.DataFrame,
    *,
    window: int = 14,
) -> float:
    """Return Wilder ATR as a percentage of the latest close.

    ATR uses daily True Range, so daily high, low, and the previous close are
    required.  The former close-to-close measure remains available separately
    as ``close_move_pct_14`` for comparison and rollback.
    """
    if df is None or window < 1 or not {"high", "low", "close"}.issubset(df.columns):
        return float("nan")
    try:
        source = df.copy()
        if "date" in source.columns:
            source = source.assign(_atr_date=pd.to_datetime(source["date"], errors="coerce"))
            source = source.sort_values("_atr_date", kind="stable")
        bars = pd.DataFrame(
            {
                "high": pd.to_numeric(source["high"], errors="coerce").abs(),
                "low": pd.to_numeric(source["low"], errors="coerce").abs(),
                "close": pd.to_numeric(source["close"], errors="coerce").abs(),
            }
        ).dropna()
        if len(bars) < window:
            return float("nan")

        previous_close = bars["close"].shift(1)
        true_range = pd.concat(
            [
                bars["high"] - bars["low"],
                (bars["high"] - previous_close).abs(),
                (bars["low"] - previous_close).abs(),
            ],
            axis=1,
        ).max(axis=1)
        if len(true_range) < window:
            return float("nan")

        atr = float(true_range.iloc[:window].mean())
        for value in true_range.iloc[window:]:
            atr = ((window - 1) * atr + float(value)) / window

        latest_close = float(bars["close"].iloc[-1])
        if latest_close <= 0:
            return float("nan")
        return atr / latest_close * 100.0
    except Exception:
        return float("nan")


def _safe_pct(a: float | None, b: float | None) -> float:
    if a is None or b is None:
        return float("nan")
    try:
        if abs(float(b)) < 1e-9:
            return float("nan")
        return (float(a) / float(b) - 1.0) * 100.0
    except Exception:
        return float("nan")


def _pct_gap(cur: float | None, ref: float | None) -> float | None:
    if cur is None or ref is None:
        return None
    try:
        if float(ref) == 0.0:
            return None
        return (float(cur) / float(ref) - 1.0) * 100.0
    except Exception:
        return None


def _rolling_max(arr: list[float], window: int) -> float | None:
    if len(arr) < window:
        return None
    return max(arr[-window:])


def _rolling_min(arr: list[float], window: int) -> float | None:
    if len(arr) < window:
        return None
    return min(arr[-window:])


def _avg_volume_ratio(df: pd.DataFrame, short: int = 5, base: int = 20) -> float:
    if df is None or "volume" not in df.columns or len(df) < max(short, base):
        return float("nan")
    try:
        vol = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0)
        short_avg = float(vol.tail(short).mean())
        base_avg = float(vol.tail(base).mean())
        if base_avg <= 0:
            return float("nan")
        return short_avg / base_avg
    except Exception:
        return float("nan")


def _cross_days_ago(left: list[float], right: list[float], *, direction: str, max_lookback: int = 60) -> int | None:
    n = min(len(left), len(right))
    if n < 2:
        return None
    start = max(1, n - max_lookback)
    last_match: int | None = None
    for i in range(start, n):
        a0, b0 = left[i - 1], right[i - 1]
        a1, b1 = left[i], right[i]
        if any(v != v for v in (a0, b0, a1, b1)):
            continue
        if direction == "up" and a0 <= b0 and a1 > b1:
            last_match = n - 1 - i
        elif direction == "down" and a0 >= b0 and a1 < b1:
            last_match = n - 1 - i
    return last_match


def _days_since_bool_transition(values: list[bool], max_lookback: int = 120) -> int | None:
    if len(values) < 2 or not values[-1]:
        return None
    start = max(1, len(values) - max_lookback)
    last_match: int | None = None
    for i in range(start, len(values)):
        if (not values[i - 1]) and values[i]:
            last_match = len(values) - 1 - i
    return last_match


def _recent_large_drop(close_arr: list[float], window: int) -> float | None:
    if len(close_arr) < window or window < 2:
        return None
    chunk = close_arr[-window:]
    peak = max(chunk)
    trough = min(chunk)
    if peak <= 0:
        return None
    return round((peak - trough) / peak * 100.0, 2)


def compute_box_levels(df: pd.DataFrame, window: int = 40) -> tuple[float | None, float | None]:
    upper, lower, _ = compute_box_observation(df, window)
    return upper, lower


def compute_box_observation(df: pd.DataFrame, window: int = 40) -> tuple[float | None, float | None, str]:
    """Return the existing box levels plus a display-only absence reason."""
    if df is None or len(df) < max(20, window // 2):
        return None, None, "insufficient_data"
    try:
        if not {"high", "low", "close"}.issubset(df.columns):
            return None, None, "insufficient_data"
        high = pd.to_numeric(df["high"], errors="coerce").dropna().tail(window)
        low = pd.to_numeric(df["low"], errors="coerce").dropna().tail(window)
        close = pd.to_numeric(df["close"], errors="coerce").dropna().tail(window)
        if len(high) < max(20, window // 2) or len(low) < max(20, window // 2):
            return None, None, "insufficient_data"

        upper = float(high.quantile(0.82))
        lower = float(low.quantile(0.18))
        absence_status = "insufficient_data" if len(close) < max(20, window // 2) else "not_formed"
        if pd.isna(upper) or pd.isna(lower) or lower <= 0 or upper <= lower:
            return None, None, absence_status if upper == lower and lower > 0 else "unavailable"

        width_pct = (upper - lower) / lower * 100.0
        closes_in_band = ((close >= lower) & (close <= upper)).sum()
        if width_pct < 4.0 or width_pct > 35.0:
            return None, None, absence_status
        if closes_in_band < max(6, int(len(close) * 0.30)):
            return None, None, absence_status
        return round(upper, 2), round(lower, 2), "observed"
    except Exception:
        return None, None, "unavailable"


def compute_feature_bundle(df: pd.DataFrame, *, current_price: float | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if df is None or len(df) < 20 or "close" not in df.columns:
        return result

    close_ser = _close_series_with_intraday_override(df, current_price=current_price)
    if close_ser is None:
        return result
    arr: list[float] = [float(v) for v in close_ser.tolist() if not pd.isna(v)]
    n = len(arr)
    if n < 20:
        return result

    def _ma(w: int) -> float | None:
        return round(sum(arr[-w:]) / w, 2) if n >= w else None

    def _ma_series(window: int) -> list[float]:
        out = [float("nan")] * n
        rolling = close_ser.rolling(window).mean().tolist()
        for i, v in enumerate(rolling):
            try:
                out[i] = float(v)
            except Exception:
                out[i] = float("nan")
        return out

    ma5, ma20, ma60, ma120 = _ma(5), _ma(20), _ma(60), _ma(120)
    ma5_series = _ma_series(5)
    ma20_series = _ma_series(20)
    ma60_series = _ma_series(60)
    ma120_series = _ma_series(120)
    result.update({"ma5": ma5, "ma20": ma20, "ma60": ma60, "ma120": ma120})

    slope5 = _linreg_slope_pct(arr, 5)
    slope20 = _linreg_slope_pct(arr, 20)
    slope60 = _linreg_slope_pct(arr, 60)
    # Candidate trend uses the actual MA lines' one-session percentage change.
    # Keep the legacy close-regression fields unchanged for setup/SELL callers.
    ma20_slope = _safe_pct(ma20_series[-1], ma20_series[-2]) if n >= 21 else float("nan")
    ma60_slope = _safe_pct(ma60_series[-1], ma60_series[-2]) if n >= 61 else float("nan")
    # ATR remains based on the supplied daily OHLC bars.  A live quote alone
    # cannot replace the current session's complete high/low range.
    atr = _wilder_atr_pct(df, window=14)
    close_move = _legacy_close_move_pct(arr, 14)
    cur = arr[-1]
    recent_high_20 = _rolling_max(arr, 20)
    recent_low_20 = _rolling_min(arr, 20)
    high_ser = pd.to_numeric(df.get("high"), errors="coerce") if "high" in df.columns else None

    def _recent_price_high(window: int) -> float | None:
        if high_ser is None:
            return None
        values = high_ser.dropna().tail(window)
        if len(values) < window:
            return None
        value = float(values.max())
        return round(value, 2) if math.isfinite(value) and value > 0.0 else None

    recent_price_high_20 = _recent_price_high(20)
    recent_price_high_60 = _recent_price_high(60)
    recent_price_high_120 = _recent_price_high(120)
    gap_ma5 = _safe_pct(cur, ma5)
    gap_ma20 = _safe_pct(cur, ma20)
    gap_ma60 = _safe_pct(cur, ma60)
    pullback = (-1.0 * _safe_pct(cur, recent_high_20)) if recent_high_20 is not None else float("nan")
    rebound = _safe_pct(cur, recent_low_20) if recent_low_20 is not None else float("nan")
    vol_ratio = _avg_volume_ratio(df, 5, 20)

    box_upper, box_lower, box_status = compute_box_observation(df, 40)
    box_width_pct = None
    breakout_proximity_pct = None
    if box_upper is not None and box_lower is not None and box_lower > 0:
        box_width_pct = round((box_upper - box_lower) / box_lower * 100.0, 2)
        breakout_proximity_pct = round((box_upper - cur) / box_upper * 100.0, 2) if box_upper > 0 else None

    bullish_seq: list[bool] = []
    for a, b, c, d in zip(ma5_series, ma20_series, ma60_series, ma120_series):
        bullish_seq.append(not any(v != v for v in (a, b, c, d)) and a > b > c > d)

    result.update(
        {
            "slope_ma5_pct": round(slope5, 4) if not _is_nan(slope5) else None,
            "slope_ma20_pct": round(slope20, 4) if not _is_nan(slope20) else None,
            "slope_ma60_pct": round(slope60, 4) if not _is_nan(slope60) else None,
            "ma20_slope_pct": round(ma20_slope, 4) if not _is_nan(ma20_slope) else None,
            "ma60_slope_pct": round(ma60_slope, 4) if not _is_nan(ma60_slope) else None,
            "atr_pct": round(atr, 4) if not _is_nan(atr) else None,
            "atr_definition": ATR_DEFINITION,
            "close_move_pct_14": round(close_move, 4) if not _is_nan(close_move) else None,
            "gap_ma5_pct": round(gap_ma5, 2) if not _is_nan(gap_ma5) else None,
            "gap_ma20_pct": round(gap_ma20, 2) if not _is_nan(gap_ma20) else None,
            "gap_ma60_pct": round(gap_ma60, 2) if not _is_nan(gap_ma60) else None,
            "pullback_from_20d_high_pct": round(pullback, 2) if not _is_nan(pullback) else None,
            "rebound_from_20d_low_pct": round(rebound, 2) if not _is_nan(rebound) else None,
            "recent_high_20": recent_price_high_20,
            "recent_high_60": recent_price_high_60,
            "recent_high_120": recent_price_high_120,
            "vol_ratio_5_20": round(vol_ratio, 3) if not _is_nan(vol_ratio) else None,
            "box_upper": box_upper,
            "box_lower": box_lower,
            "box_status": box_status,
            "box_width_pct": box_width_pct,
            "breakout_proximity_pct": breakout_proximity_pct,
            "recent_large_drop_pct_20d": _recent_large_drop(arr, 20),
            "recent_large_drop_pct_60d": _recent_large_drop(arr, 60),
            "days_since_bullish_alignment": _days_since_bool_transition(bullish_seq, 120),
            "days_since_ma5_cross_ma20": _cross_days_ago(ma5_series, ma20_series, direction="up", max_lookback=60),
            "days_since_ma20_cross_ma60": _cross_days_ago(ma20_series, ma60_series, direction="up", max_lookback=90),
            "days_since_ma5_cross_down_ma20": _cross_days_ago(ma5_series, ma20_series, direction="down", max_lookback=60),
            "days_since_ma20_cross_down_ma60": _cross_days_ago(ma20_series, ma60_series, direction="down", max_lookback=90),
            "days_since_price_cross_above_ma5": _cross_days_ago(arr, ma5_series, direction="up", max_lookback=30),
            "days_since_price_cross_above_ma20": _cross_days_ago(arr, ma20_series, direction="up", max_lookback=45),
            "days_since_price_cross_below_ma5": _cross_days_ago(arr, ma5_series, direction="down", max_lookback=30),
            "days_since_price_cross_below_ma20": _cross_days_ago(arr, ma20_series, direction="down", max_lookback=45),
            "cur": cur,
        }
    )
    return result


def _rolling_buy_avg_price(qty: pd.Series, amt: pd.Series, window: int) -> float | None:
    try:
        q = pd.to_numeric(qty, errors="coerce").tail(window)
        a = pd.to_numeric(amt, errors="coerce").tail(window)
        if len(q) < window or q.isna().any() or a.isna().any():
            return None
        if bool((q < 0).any()) or bool((a < 0).any()):
            return None
        qsum = float(q.sum())
        asum = float(a.sum())
        if qsum <= 0 or asum <= 0:
            return None
        return asum / qsum
    except Exception:
        return None


def compute_foreign_avg_prices(
    foreign_df: pd.DataFrame,
    daily_df: pd.DataFrame,
    windows: tuple[int, int, int] = (5, 20, 40),
) -> tuple:
    if foreign_df is None or len(foreign_df) == 0 or daily_df is None or len(daily_df) == 0:
        return (None, None, None, None, None, None)
    if not {"date", "foreign_buy_qty", "foreign_buy_amt"}.issubset(foreign_df.columns):
        return (None, None, None, None, None, None)
    if "date" not in daily_df.columns or "close" not in daily_df.columns:
        return (None, None, None, None, None, None)

    d = daily_df.copy().sort_values("date")
    f = foreign_df.copy()
    f["date"] = f["date"].astype(str).str.strip()
    d["date"] = d["date"].astype(str).str.strip()
    m = pd.merge(
        d[["date", "close"]],
        f[["date", "foreign_buy_qty", "foreign_buy_amt"]],
        on="date",
        how="left",
    ).sort_values("date")
    if len(m) == 0:
        return (None, None, None, None, None, None)

    cur_price = float(d["close"].dropna().iloc[-1]) if not d["close"].dropna().empty else None
    qty = m["foreign_buy_qty"]
    amt = m["foreign_buy_amt"]

    avg_vals: list[float | None] = []
    gap_vals: list[float | None] = []
    for w in windows:
        avg = _rolling_buy_avg_price(qty, amt, w)
        avg_vals.append(avg)
        gap_vals.append(_pct_gap(cur_price, avg))
    return (*avg_vals, *gap_vals)
