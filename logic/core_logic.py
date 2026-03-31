"""logic.core_logic — Pure computation functions for Kiwoom Screener.

No UI, no PyQt, no Kiwoom API calls, no file I/O, no timers, no callbacks.

All functions are stateless and side-effect-free.
They receive plain data (numbers, DataFrames, dataclasses) and return results.

Sections
--------
1. MA / Feature computation
2. Pattern classification & scoring
3. Scan pass decision  (bidirectional — bullish OR bearish signals)
4. Bearish feature computation & scoring
5. Box range / support-breakdown detection
6. Signal state decision  (BULLISH_CANDIDATE / BEARISH_WATCH / BREAKDOWN / NEUTRAL)
7. Recommendation scoring (quality, total, reason, filter)
8. RS leader-laggard algorithm (merged from logic/rs_laggard.py)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from services.models import (
    AnalysisResult,
    CollectedSymbolData,
    FilterCriteria,
    MainRowData,
    RecommendationRowData,
    RecommendationWeights,
    ComparisonRule,
    RSGroupResult,
    RSItem,
    ScanDecision,
    ScanItemResult,
    SymbolMeta,
)


# ═══════════════════════════════════════════════════════════════════════════
# 1.  MA / Feature Computation
# ═══════════════════════════════════════════════════════════════════════════

def compute_ma_status(df: pd.DataFrame) -> str:
    """Return 'BULLISH' / 'MIXED' / 'INSUFFICIENT' / 'ERROR'."""
    if df is None or len(df) < 120 or "close" not in df.columns:
        return "INSUFFICIENT"
    try:
        close = pd.to_numeric(df["close"], errors="coerce")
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


# ---------- numeric helpers (private) ----------

def _linreg_slope_pct(arr: List[float], window: int) -> float:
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


def _atr_pct(arr: List[float], window: int = 14) -> float:
    if len(arr) < window + 1:
        return float("nan")
    ranges = [abs(arr[-(window - i)] - arr[-(window - i) - 1]) for i in range(window)]
    mean_close = sum(arr[-window:]) / window
    if mean_close < 1e-9:
        return float("nan")
    return (sum(ranges) / window) / mean_close * 100.0


def _safe_pct(a: Optional[float], b: Optional[float]) -> float:
    if a is None or b is None:
        return float("nan")
    try:
        if abs(float(b)) < 1e-9:
            return float("nan")
        return (float(a) / float(b) - 1.0) * 100.0
    except Exception:
        return float("nan")


def _pct_gap(cur: Optional[float], ref: Optional[float]) -> Optional[float]:
    if cur is None or ref is None:
        return None
    try:
        if float(ref) == 0.0:
            return None
        return (float(cur) / float(ref) - 1.0) * 100.0
    except Exception:
        return None


def _rolling_max(arr: List[float], window: int) -> Optional[float]:
    if len(arr) < window:
        return None
    return max(arr[-window:])


def _rolling_min(arr: List[float], window: int) -> Optional[float]:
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


def _is_nan(v: float) -> bool:
    return v != v


def _cross_days_ago(left: List[float], right: List[float], *, direction: str, max_lookback: int = 60) -> Optional[int]:
    n = min(len(left), len(right))
    if n < 2:
        return None
    start = max(1, n - max_lookback)
    last_match: Optional[int] = None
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


def _days_since_bool_transition(values: List[bool], max_lookback: int = 120) -> Optional[int]:
    if len(values) < 2 or not values[-1]:
        return None
    start = max(1, len(values) - max_lookback)
    last_match: Optional[int] = None
    for i in range(start, len(values)):
        if (not values[i - 1]) and values[i]:
            last_match = len(values) - 1 - i
    return last_match


def _recent_large_drop(close_arr: List[float], window: int) -> Optional[float]:
    if len(close_arr) < window or window < 2:
        return None
    chunk = close_arr[-window:]
    peak = max(chunk)
    trough = min(chunk)
    if peak <= 0:
        return None
    return round((peak - trough) / peak * 100.0, 2)


def compute_feature_bundle(df: pd.DataFrame) -> Dict[str, Any]:
    """Extract technical features and recent-event metrics from a daily DataFrame."""
    result: Dict[str, Any] = {}
    if df is None or len(df) < 20 or "close" not in df.columns:
        return result
    close_ser = pd.to_numeric(df["close"], errors="coerce").ffill()
    arr: List[float] = [float(v) for v in close_ser.tolist() if not pd.isna(v)]
    n = len(arr)
    if n < 20:
        return result

    def _ma(w: int) -> Optional[float]:
        return round(sum(arr[-w:]) / w, 2) if n >= w else None

    def _ma_series(window: int) -> List[float]:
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
    atr = _atr_pct(arr, 14)
    cur = arr[-1]
    recent_high_20 = _rolling_max(arr, 20)
    recent_low_20 = _rolling_min(arr, 20)
    gap_ma5 = _safe_pct(cur, ma5)
    gap_ma20 = _safe_pct(cur, ma20)
    gap_ma60 = _safe_pct(cur, ma60)
    pullback = (-1.0 * _safe_pct(cur, recent_high_20)) if recent_high_20 is not None else float("nan")
    rebound = _safe_pct(cur, recent_low_20) if recent_low_20 is not None else float("nan")
    vol_ratio = _avg_volume_ratio(df, 5, 20)

    box_upper, box_lower = compute_box_levels(df, 40)
    box_width_pct = None
    breakout_proximity_pct = None
    if box_upper is not None and box_lower is not None and box_lower > 0:
        box_width_pct = round((box_upper - box_lower) / box_lower * 100.0, 2)
        breakout_proximity_pct = round((box_upper - cur) / box_upper * 100.0, 2) if box_upper > 0 else None

    bullish_seq: List[bool] = []
    for a, b, c, d in zip(ma5_series, ma20_series, ma60_series, ma120_series):
        bullish_seq.append(not any(v != v for v in (a, b, c, d)) and a > b > c > d)

    result.update({
        "slope_ma5_pct": round(slope5, 4) if not _is_nan(slope5) else None,
        "slope_ma20_pct": round(slope20, 4) if not _is_nan(slope20) else None,
        "slope_ma60_pct": round(slope60, 4) if not _is_nan(slope60) else None,
        "atr_pct": round(atr, 4) if not _is_nan(atr) else None,
        "gap_ma5_pct": round(gap_ma5, 2) if not _is_nan(gap_ma5) else None,
        "gap_ma20_pct": round(gap_ma20, 2) if not _is_nan(gap_ma20) else None,
        "gap_ma60_pct": round(gap_ma60, 2) if not _is_nan(gap_ma60) else None,
        "pullback_from_20d_high_pct": round(pullback, 2) if not _is_nan(pullback) else None,
        "rebound_from_20d_low_pct": round(rebound, 2) if not _is_nan(rebound) else None,
        "vol_ratio_5_20": round(vol_ratio, 3) if not _is_nan(vol_ratio) else None,
        "box_upper": box_upper,
        "box_lower": box_lower,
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
    })
    return result


# ═══════════════════════════════════════════════════════════════════════════
# 2.  Pattern Classification & Scoring
# ═══════════════════════════════════════════════════════════════════════════

def classify_pattern(
    *,
    ma_status: str,
    cur: float,
    ma5: Optional[float],
    ma20: Optional[float],
    ma60: Optional[float],
    slope20: float,
    slope60: float,
    gap_ma20_pct: float,
    gap_ma60_pct: float,
    atr: float,
    pullback_from_20d_high_pct: float,
    rebound_from_20d_low_pct: float,
    vol_ratio_5_20: float,
) -> str:
    vals = [cur, slope20, slope60, gap_ma20_pct, gap_ma60_pct, atr,
            pullback_from_20d_high_pct, rebound_from_20d_low_pct]
    if any(_is_nan(v) for v in vals):
        return "NONE"

    if gap_ma20_pct > 12.0:
        return "EXTENDED"

    if (
        ma_status == "MIXED"
        and slope20 > 0.03
        and slope60 >= 0.0
        and -2.5 <= gap_ma20_pct <= 4.0
        and gap_ma60_pct >= -3.0
        and rebound_from_20d_low_pct >= 5.0
        and atr < 3.0
    ):
        return "EARLY_TURN"

    if (
        slope20 > 0.02
        and slope60 >= 0.0
        and -2.0 <= gap_ma20_pct <= 3.0
        and 3.0 <= pullback_from_20d_high_pct <= 12.0
        and atr < 1.8
    ):
        return "TIGHT_BASE"

    if (
        slope20 > 0.03
        and slope60 > 0.01
        and -1.5 <= gap_ma20_pct <= 8.0
        and atr < 3.8
    ):
        return "UP_CHANNEL"

    if (
        slope20 >= 0.0
        and slope60 >= 0.0
        and 0.0 <= pullback_from_20d_high_pct <= 4.0
        and gap_ma20_pct >= -1.0
        and (not _is_nan(vol_ratio_5_20) and vol_ratio_5_20 >= 0.9)
    ):
        return "BREAKOUT_READY"

    if ma_status == "MIXED":
        return "WEAK_MIXED"

    return "NONE"


def score_pattern(
    *,
    pattern_name: str,
    ma_status: str,
    slope20: float,
    slope60: float,
    gap_ma20_pct: float,
    gap_ma60_pct: float,
    atr: float,
    pullback_from_20d_high_pct: float,
    rebound_from_20d_low_pct: float,
    vol_ratio_5_20: float,
) -> float:
    score = 0.0
    score += max(0.0, min(slope20, 0.20)) / 0.20 * 22.0
    score += max(0.0, min(slope60, 0.12)) / 0.12 * 13.0

    if not _is_nan(gap_ma20_pct) and -2.0 <= gap_ma20_pct <= 6.0:
        ideal_gap = abs(gap_ma20_pct - 1.5)
        score += max(0.0, 1.0 - ideal_gap / 6.0) * 12.0
    if not _is_nan(gap_ma60_pct) and gap_ma60_pct >= -3.0:
        score += 8.0

    if not _is_nan(pullback_from_20d_high_pct) and 3.0 <= pullback_from_20d_high_pct <= 15.0:
        score += 10.0
    if not _is_nan(rebound_from_20d_low_pct) and rebound_from_20d_low_pct >= 5.0:
        score += min(rebound_from_20d_low_pct, 15.0) / 15.0 * 10.0

    if not _is_nan(atr) and 0.0 < atr < 3.0:
        score += max(0.0, 1.0 - atr / 3.0) * 15.0

    if not _is_nan(vol_ratio_5_20):
        if 0.9 <= vol_ratio_5_20 <= 1.8:
            score += 10.0
        elif 0.7 <= vol_ratio_5_20 < 0.9:
            score += 6.0
        elif 1.8 < vol_ratio_5_20 <= 2.5:
            score += 6.0

    bonus_map = {
        "EARLY_TURN": 8.0,
        "TIGHT_BASE": 10.0,
        "UP_CHANNEL": 6.0,
        "BREAKOUT_READY": 8.0,
        "WEAK_MIXED": -10.0,
        "EXTENDED": -20.0,
        "NONE": -15.0,
    }
    score += bonus_map.get(pattern_name, 0.0)

    if ma_status == "MIXED":
        score -= 3.0

    return round(min(100.0, max(0.0, score)), 2)


# ═══════════════════════════════════════════════════════════════════════════
# 3.  Scan Pass Decision  (bidirectional)
# ═══════════════════════════════════════════════════════════════════════════

def decide_scan_pass(analysis: AnalysisResult) -> ScanDecision:
    """양방향 스캔 패스:  상승 후보 OR 하락 주의 신호가 있으면 통과."""
    pattern_name = str(analysis.pattern_name or "NONE")
    feature = analysis.feature_dict or {}

    # 기존 상승 후보 로직 유지
    meaningful_mixed = (
        analysis.ma_status == "MIXED"
        and analysis.pattern_score >= 55.0
        and pattern_name in {"EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL"}
    )
    bullish_pass = bool(analysis.is_bullish_alignment or meaningful_mixed)

    # 하락 주의 로직 (새 기능)
    slope20 = feature.get("slope_ma20_pct")
    slope60 = feature.get("slope_ma60_pct")
    gap20 = feature.get("gap_ma20_pct")
    bearish_pass = False
    if slope20 is not None and slope60 is not None and gap20 is not None:
        bearish_pass = (
            slope20 < -0.02
            and slope60 < 0.0
            and gap20 < -2.0
        )

    pass_ok = bullish_pass or bearish_pass
    if pass_ok:
        return ScanDecision(ok=True, reason=None)
    return ScanDecision(ok=False, reason=analysis.error or "no_signal")


# ═══════════════════════════════════════════════════════════════════════════
# 4.  Full Single-Symbol Analysis  (pure: no API / file I/O)
# ═══════════════════════════════════════════════════════════════════════════

def analyze_collected(
    collected: CollectedSymbolData,
    *,
    current_price: Optional[int] = None,
) -> AnalysisResult:
    """Run full pattern analysis on already-collected data. Pure function."""
    df = collected.daily_df
    feature_dict: Dict[str, Any] = {}
    pattern_score = 0.0
    warnings = list(collected.warnings)
    ma_status = compute_ma_status(df)
    ok = bool(collected.ok)
    error = collected.error

    if ok and df is not None and len(df) >= 20 and "close" in df.columns:
        try:
            bundle = compute_feature_bundle(df)
            feature_dict.update(bundle)
            feature_dict["ma_status"] = ma_status

            cur = bundle.get("cur")
            slope20 = bundle.get("slope_ma20_pct")
            slope60 = bundle.get("slope_ma60_pct")
            atr = bundle.get("atr_pct")
            gap_ma20 = bundle.get("gap_ma20_pct")
            gap_ma60 = bundle.get("gap_ma60_pct")
            pullback = bundle.get("pullback_from_20d_high_pct")
            rebound = bundle.get("rebound_from_20d_low_pct")
            vol_ratio = bundle.get("vol_ratio_5_20")

            # Null-safe: proceed only when core values exist
            if all(v is not None for v in (cur, slope20, slope60, atr, gap_ma20, gap_ma60, pullback, rebound)):
                vol_r = vol_ratio if vol_ratio is not None else float("nan")
                pattern_name = classify_pattern(
                    ma_status=ma_status,
                    cur=cur,
                    ma5=bundle.get("ma5"),
                    ma20=bundle.get("ma20"),
                    ma60=bundle.get("ma60"),
                    slope20=slope20,
                    slope60=slope60,
                    gap_ma20_pct=gap_ma20,
                    gap_ma60_pct=gap_ma60,
                    atr=atr,
                    pullback_from_20d_high_pct=pullback,
                    rebound_from_20d_low_pct=rebound,
                    vol_ratio_5_20=vol_r,
                )
                pattern_score = score_pattern(
                    pattern_name=pattern_name,
                    ma_status=ma_status,
                    slope20=slope20,
                    slope60=slope60,
                    gap_ma20_pct=gap_ma20,
                    gap_ma60_pct=gap_ma60,
                    atr=atr,
                    pullback_from_20d_high_pct=pullback,
                    rebound_from_20d_low_pct=rebound,
                    vol_ratio_5_20=vol_r,
                )
                feature_dict["pattern_name"] = pattern_name
                feature_dict["pattern_score"] = pattern_score
            else:
                feature_dict.setdefault("pattern_name", "NONE")
                feature_dict.setdefault("pattern_score", 0.0)
        except Exception as exc:
            warnings.append(f"pattern_analysis_failed:{exc}")
            feature_dict.setdefault("pattern_name", "NONE")
            feature_dict.setdefault("pattern_score", 0.0)
    else:
        feature_dict.setdefault("pattern_name", "NONE")
        feature_dict.setdefault("pattern_score", 0.0)

    return AnalysisResult(
        code=collected.code,
        name=collected.name,
        meta=collected.meta,
        daily_df=collected.daily_df,
        ok=ok,
        ma_status=ma_status,
        is_bullish_alignment=(ma_status == "BULLISH"),
        pattern_name=str(feature_dict.get("pattern_name") or "NONE"),
        feature_dict=feature_dict,
        pattern_score=pattern_score,
        current_price=current_price,
        error=error,
        warnings=warnings,
        debug_info=dict(collected.debug_info),
    )


# ═══════════════════════════════════════════════════════════════════════════
# 4b. Safe-float helpers (used across sections)
# ═══════════════════════════════════════════════════════════════════════════

def _safe_float(v: Any) -> Optional[float]:
    """Return float or None; NaN→None."""
    if v is None:
        return None
    try:
        f = float(v)
        return None if _is_nan(f) else f
    except (TypeError, ValueError):
        return None


# ═══════════════════════════════════════════════════════════════════════════
# 5.  Bearish Feature Computation & Scoring  (NEW — 하락 신호 별도 채점)
# ═══════════════════════════════════════════════════════════════════════════

def compute_bearish_score(feature: Dict[str, Any], ma_status: str) -> float:
    """0~100.  하락 신호 강도를 독립적으로 채점 (상승 점수의 역이 아님)."""
    score = 0.0
    s20 = _safe_float(feature.get("slope_ma20_pct"))
    s60 = _safe_float(feature.get("slope_ma60_pct"))
    gap20 = _safe_float(feature.get("gap_ma20_pct"))
    gap60 = _safe_float(feature.get("gap_ma60_pct"))
    atr = _safe_float(feature.get("atr_pct"))
    pb20 = _safe_float(feature.get("pullback_from_20d_high_pct"))
    rb20 = _safe_float(feature.get("rebound_from_20d_low_pct"))
    vol_r = _safe_float(feature.get("vol_ratio_5_20"))

    # 1) 20일선 기울기가 음수일수록(최대 -0.20까지) 점수 ↑
    if s20 is not None and s20 < 0:
        score += min(abs(s20), 0.20) / 0.20 * 20.0

    # 2) 60일선 기울기 음수일수록
    if s60 is not None and s60 < 0:
        score += min(abs(s60), 0.12) / 0.12 * 12.0

    # 3) 현재가가 20일선 아래일수록 (gap20 < 0)
    if gap20 is not None and gap20 < 0:
        score += min(abs(gap20), 15.0) / 15.0 * 15.0

    # 4) 현재가가 60일선 아래일수록
    if gap60 is not None and gap60 < 0:
        score += min(abs(gap60), 15.0) / 15.0 * 10.0

    # 5) 고점 대비 하락폭이 클수록
    if pb20 is not None and pb20 > 10.0:
        score += min((pb20 - 10.0), 20.0) / 20.0 * 12.0

    # 6) 반등이 약할수록 (rebound < 3%)
    if rb20 is not None and rb20 < 3.0:
        score += max(0.0, (3.0 - rb20) / 3.0) * 8.0

    # 7) 변동성 급등 (ATR > 3%)
    if atr is not None and atr > 3.0:
        score += min((atr - 3.0), 5.0) / 5.0 * 10.0

    # 8) 거래량 위축 (vol_ratio < 0.6) — 매수세 소멸
    if vol_r is not None and vol_r < 0.6:
        score += max(0.0, (0.6 - vol_r) / 0.6) * 8.0
    # 거래량 급증 (vol_ratio > 2.5) + 하락 — 패닉 셀링
    if vol_r is not None and vol_r > 2.5 and gap20 is not None and gap20 < -2.0:
        score += 5.0

    # 9) MA 역배열 보너스
    if ma_status == "MIXED":
        score += 0.0  # MIXED는 중립
    elif ma_status == "BULLISH":
        score -= 10.0  # 정배열이면 하락 신호 약화

    return round(min(100.0, max(0.0, score)), 2)


def compute_bullish_score(feature: Dict[str, Any], ma_status: str, pattern_score: float) -> float:
    """0~100.  기존 pattern_score 기반으로 상승 점수 산정."""
    base = float(pattern_score or 0.0)
    bonus = 0.0
    if ma_status == "BULLISH":
        bonus += 10.0
    s20 = _safe_float(feature.get("slope_ma20_pct"))
    s60 = _safe_float(feature.get("slope_ma60_pct"))
    if s20 is not None and s20 > 0.05:
        bonus += 5.0
    if s60 is not None and s60 > 0.03:
        bonus += 3.0
    return round(min(100.0, max(0.0, base + bonus)), 2)


# ═══════════════════════════════════════════════════════════════════════════
# 5b. Box Range / Support Breakdown Detection
# ═══════════════════════════════════════════════════════════════════════════

def compute_box_levels(
    df: pd.DataFrame, window: int = 40,
) -> tuple[float | None, float | None]:
    """Return a trimmed, user-meaningful box range from recent candles.

    Uses quantile-trimmed high/low instead of raw extremes so that one-off spikes do not
    create unrealistically huge boxes. If the resulting range is still too wide, the box is
    treated as not meaningful and omitted.
    """
    if df is None or len(df) < max(20, window // 2):
        return None, None
    try:
        high = pd.to_numeric(df["high"], errors="coerce").dropna().tail(window)
        low = pd.to_numeric(df["low"], errors="coerce").dropna().tail(window)
        close = pd.to_numeric(df["close"], errors="coerce").dropna().tail(window)
        if len(high) < max(20, window // 2) or len(low) < max(20, window // 2):
            return None, None

        upper = float(high.quantile(0.82))
        lower = float(low.quantile(0.18))
        if pd.isna(upper) or pd.isna(lower) or lower <= 0 or upper <= lower:
            return None, None

        width_pct = (upper - lower) / lower * 100.0
        closes_in_band = ((close >= lower) & (close <= upper)).sum()
        if width_pct < 4.0 or width_pct > 35.0:
            return None, None
        if closes_in_band < max(6, int(len(close) * 0.30)):
            return None, None
        return round(upper, 2), round(lower, 2)
    except Exception:
        return None, None


def compute_breakdown_score(feature: Dict[str, Any], df: pd.DataFrame | None) -> float:
    """0~100.  지지선 이탈 이벤트 강도 점수."""
    score = 0.0
    if df is None or len(df) < 40:
        return 0.0
    try:
        close_arr = pd.to_numeric(df["close"], errors="coerce").dropna()
        if len(close_arr) < 40:
            return 0.0
        cur = float(close_arr.iloc[-1])

        # 박스 하단 이탈
        box_upper, box_lower = compute_box_levels(df, 40)
        if box_lower is not None and cur < box_lower:
            depth = (box_lower - cur) / box_lower * 100.0
            score += min(depth, 10.0) / 10.0 * 30.0

        # 20일 이평선 하향 돌파 (전일은 위, 오늘은 아래)
        ma20_ser = close_arr.rolling(20).mean()
        if len(ma20_ser) >= 2:
            ma20_today = float(ma20_ser.iloc[-1])
            ma20_yest = float(ma20_ser.iloc[-2])
            prev_close = float(close_arr.iloc[-2])
            if not pd.isna(ma20_today) and not pd.isna(ma20_yest):
                if prev_close >= ma20_yest and cur < ma20_today:
                    score += 25.0

        # 60일 이평선 하향 돌파
        if len(close_arr) >= 60:
            ma60_ser = close_arr.rolling(60).mean()
            if len(ma60_ser) >= 2:
                ma60_today = float(ma60_ser.iloc[-1])
                ma60_yest = float(ma60_ser.iloc[-2])
                prev_close = float(close_arr.iloc[-2])
                if not pd.isna(ma60_today) and not pd.isna(ma60_yest):
                    if prev_close >= ma60_yest and cur < ma60_today:
                        score += 20.0

        # 거래량 동반 하락 (vol_ratio > 1.5 + 이평선 아래)
        gap20 = _safe_float(feature.get("gap_ma20_pct"))
        vol_r = _safe_float(feature.get("vol_ratio_5_20"))
        if vol_r is not None and vol_r > 1.5 and gap20 is not None and gap20 < -1.0:
            score += 15.0

        # 반등 실패 (rebound < 2% after pullback > 15%)
        pb20 = _safe_float(feature.get("pullback_from_20d_high_pct"))
        rb20 = _safe_float(feature.get("rebound_from_20d_low_pct"))
        if pb20 is not None and pb20 > 15.0 and rb20 is not None and rb20 < 2.0:
            score += 10.0
    except Exception:
        pass

    return round(min(100.0, max(0.0, score)), 2)


# ═══════════════════════════════════════════════════════════════════════════
# 5c. Signal State Decision
# ═══════════════════════════════════════════════════════════════════════════

_SIGNAL_STATES = ("BULLISH_CANDIDATE", "BEARISH_WATCH", "BREAKDOWN", "NEUTRAL")

_BULLISH_THRESHOLD = 45.0
_BEARISH_THRESHOLD = 40.0
_BREAKDOWN_THRESHOLD = 35.0


def decide_signal_state(
    bullish_score: float, bearish_score: float, breakdown_score: float,
) -> str:
    """Return one of BULLISH_CANDIDATE / BEARISH_WATCH / BREAKDOWN / NEUTRAL."""
    if breakdown_score >= _BREAKDOWN_THRESHOLD:
        return "BREAKDOWN"
    if bullish_score >= _BULLISH_THRESHOLD and bearish_score < _BEARISH_THRESHOLD:
        return "BULLISH_CANDIDATE"
    if bearish_score >= _BEARISH_THRESHOLD and bullish_score < _BULLISH_THRESHOLD:
        return "BEARISH_WATCH"
    return "NEUTRAL"


def build_signal_reasons(
    *,
    signal_state: str,
    pattern_name: str,
    bullish_score: float,
    bearish_score: float,
    breakdown_score: float,
    feature: Dict[str, Any],
    rs_score: float | None = None,
) -> list[str]:
    """사람이 읽을 수 있는 시그널 근거 리스트."""
    reasons: list[str] = []
    if signal_state == "BULLISH_CANDIDATE":
        reasons.append(f"상승후보 (bullish {bullish_score:.0f})")
        if pattern_name not in ("NONE", "WEAK_MIXED", "EXTENDED"):
            reasons.append(f"패턴 {pattern_name}")
        if rs_score is not None and rs_score >= 40:
            reasons.append(f"RS 점수 {rs_score:.0f}")
    elif signal_state == "BEARISH_WATCH":
        reasons.append(f"하락주의 (bearish {bearish_score:.0f})")
        s20 = _safe_float(feature.get("slope_ma20_pct"))
        if s20 is not None and s20 < -0.03:
            reasons.append("MA20 하향")
        gap20 = _safe_float(feature.get("gap_ma20_pct"))
        if gap20 is not None and gap20 < -3.0:
            reasons.append(f"gap20 {gap20:.1f}%")
    elif signal_state == "BREAKDOWN":
        reasons.append(f"이탈발생 (breakdown {breakdown_score:.0f})")
        gap20 = _safe_float(feature.get("gap_ma20_pct"))
        if gap20 is not None and gap20 < -2.0:
            reasons.append(f"gap20 {gap20:.1f}%")
    else:
        reasons.append("중립/관망")
        if bullish_score > 0:
            reasons.append(f"bullish {bullish_score:.0f}")
        if bearish_score > 0:
            reasons.append(f"bearish {bearish_score:.0f}")
    return reasons


# ═══════════════════════════════════════════════════════════════════════════
# 7.  Recommendation Scoring
# ═══════════════════════════════════════════════════════════════════════════

def compute_quality_score(
    *,
    atr: float | None,
    gap20: float | None,
    gap60: float | None,
    vol_ratio: float | None,
    similarity: float | None = None,
) -> float:
    """0~100.  Numeric quality factors only. NaN/None safe."""
    score = 0.0
    count = 0

    if atr is not None and not _is_nan(atr):
        count += 1
        if 0 < atr < 3.0:
            score += max(0.0, 1.0 - atr / 3.0) * 100.0

    if gap20 is not None and not _is_nan(gap20):
        count += 1
        dist = abs(gap20 - 1.5)
        if dist < 8.0:
            score += max(0.0, 1.0 - dist / 8.0) * 100.0

    if gap60 is not None and not _is_nan(gap60):
        count += 1
        if -3.0 <= gap60 <= 10.0:
            dist = abs(gap60 - 2.0)
            score += max(0.0, 1.0 - dist / 10.0) * 100.0

    if vol_ratio is not None and not _is_nan(vol_ratio):
        count += 1
        if 0.5 <= vol_ratio <= 3.0:
            dist = abs(vol_ratio - 1.2)
            score += max(0.0, 1.0 - dist / 1.2) * 100.0

    if similarity is not None and not _is_nan(similarity):
        count += 1
        score += max(0.0, min(1.0, similarity)) * 100.0

    if count == 0:
        return 0.0
    return round(min(100.0, max(0.0, score / count)), 2)


def compute_total_score(
    *,
    rs_score: float | None,
    pattern_score: float | None,
    quality_score: float | None,
    weights: RecommendationWeights,
) -> float:
    w_rs, w_pat, w_qual = weights.normalized()
    rs = float(rs_score or 0.0)
    pat = float(pattern_score or 0.0)
    qual = float(quality_score or 0.0)
    return round(w_rs * rs + w_pat * pat + w_qual * qual, 2)


def build_reason(row: RecommendationRowData) -> str:
    parts: list[str] = [f"{row.signal_state}", row.pattern_name]
    if row.rs_score:
        parts.append(f"RS 점수 {row.rs_score:.0f}")
    if row.gap20 is not None:
        parts.append(f"gap20 {row.gap20:.1f}")
    if row.atr is not None:
        parts.append(f"ATR {row.atr:.1f}")
    if row.bullish_score > 0:
        parts.append(f"B{row.bullish_score:.0f}")
    if row.bearish_score > 0:
        parts.append(f"Be{row.bearish_score:.0f}")
    if row.breakdown_score > 0:
        parts.append(f"Bd{row.breakdown_score:.0f}")
    return " / ".join(parts)


_FIELD_ALIASES: dict[str, str] = {
    "현재가": "close",
    "close": "close",
    "MA5": "ma5",
    "MA20": "ma20",
    "MA60": "ma60",
    "MA120": "ma120",
    "5일선": "ma5",
    "20일선": "ma20",
    "60일선": "ma60",
    "120일선": "ma120",
    "5일선 이격": "gap5",
    "20일선 이격": "gap20",
    "60일선 이격": "gap60",
    "5일선 기울기": "slope5",
    "20일선 기울기": "slope20",
    "60일선 기울기": "slope60",
    "거래량 비율": "vol_ratio",
    "리더 유사도": "similarity",
    "박스폭": "box_width_pct",
    "박스 상단까지 거리": "breakout_proximity_pct",
    "최근 20일 최대 하락폭": "recent_large_drop_pct_20d",
    "최근 60일 최대 하락폭": "recent_large_drop_pct_60d",
    "gap5": "gap5",
    "gap20": "gap20",
    "gap60": "gap60",
    "slope5": "slope5",
    "slope20": "slope20",
    "slope60": "slope60",
    "vol_ratio": "vol_ratio",
    "similarity": "similarity",
    "box_width_pct": "box_width_pct",
    "breakout_proximity_pct": "breakout_proximity_pct",
    "recent_large_drop_pct_20d": "recent_large_drop_pct_20d",
    "recent_large_drop_pct_60d": "recent_large_drop_pct_60d",
}

_EVENT_ALIAS_MAP: dict[tuple[str, str, str], str] = {
    ("MA5", "MA20", "cross_up"): "days_since_ma5_cross_ma20",
    ("MA20", "MA60", "cross_up"): "days_since_ma20_cross_ma60",
    ("현재가", "MA5", "cross_up"): "days_since_price_cross_above_ma5",
    ("현재가", "MA20", "cross_up"): "days_since_price_cross_above_ma20",
    ("MA5", "MA20", "cross_down"): "days_since_ma5_cross_down_ma20",
    ("MA20", "MA60", "cross_down"): "days_since_ma20_cross_down_ma60",
    ("현재가", "MA5", "cross_down"): "days_since_price_cross_below_ma5",
    ("현재가", "MA20", "cross_down"): "days_since_price_cross_below_ma20",
}


_RELATION_EVENT_ATTRS: dict[tuple[str, str, str], str] = {
    ("MA5", "MA20", ">"): "days_since_ma5_cross_ma20",
    ("MA5", "MA20", ">="): "days_since_ma5_cross_ma20",
    ("MA20", "MA5", "<"): "days_since_ma5_cross_ma20",
    ("MA20", "MA5", "<="): "days_since_ma5_cross_ma20",
    ("MA20", "MA60", ">"): "days_since_ma20_cross_ma60",
    ("MA20", "MA60", ">="): "days_since_ma20_cross_ma60",
    ("MA60", "MA20", "<"): "days_since_ma20_cross_ma60",
    ("MA60", "MA20", "<="): "days_since_ma20_cross_ma60",
    ("현재가", "MA5", ">"): "days_since_price_cross_above_ma5",
    ("현재가", "MA5", ">="): "days_since_price_cross_above_ma5",
    ("MA5", "현재가", "<"): "days_since_price_cross_above_ma5",
    ("MA5", "현재가", "<="): "days_since_price_cross_above_ma5",
    ("현재가", "MA20", ">"): "days_since_price_cross_above_ma20",
    ("현재가", "MA20", ">="): "days_since_price_cross_above_ma20",
    ("MA20", "현재가", "<"): "days_since_price_cross_above_ma20",
    ("MA20", "현재가", "<="): "days_since_price_cross_above_ma20",
    ("MA5", "MA20", "<"): "days_since_ma5_cross_down_ma20",
    ("MA5", "MA20", "<="): "days_since_ma5_cross_down_ma20",
    ("MA20", "MA5", ">"): "days_since_ma5_cross_down_ma20",
    ("MA20", "MA5", ">="): "days_since_ma5_cross_down_ma20",
    ("MA20", "MA60", "<"): "days_since_ma20_cross_down_ma60",
    ("MA20", "MA60", "<="): "days_since_ma20_cross_down_ma60",
    ("MA60", "MA20", ">"): "days_since_ma20_cross_down_ma60",
    ("MA60", "MA20", ">="): "days_since_ma20_cross_down_ma60",
    ("현재가", "MA5", "<"): "days_since_price_cross_below_ma5",
    ("현재가", "MA5", "<="): "days_since_price_cross_below_ma5",
    ("MA5", "현재가", ">"): "days_since_price_cross_below_ma5",
    ("MA5", "현재가", ">="): "days_since_price_cross_below_ma5",
    ("현재가", "MA20", "<"): "days_since_price_cross_below_ma20",
    ("현재가", "MA20", "<="): "days_since_price_cross_below_ma20",
    ("MA20", "현재가", ">"): "days_since_price_cross_below_ma20",
    ("MA20", "현재가", ">="): "days_since_price_cross_below_ma20",
}


def _resolve_row_value(row: MainRowData, field_name: str) -> Optional[float]:
    key = _FIELD_ALIASES.get(str(field_name), str(field_name))
    if key == "close":
        if row.ma20 is not None and row.gap20 is not None:
            try:
                return float(row.ma20) * (1.0 + float(row.gap20) / 100.0)
            except Exception:
                return None
        return None
    return _safe_float(getattr(row, key, None))


def _match_recent_event(row: MainRowData, event_name: str | None) -> bool:
    if not event_name:
        return True
    mapping = {
        "정배열 최근 5일": lambda r: r.days_since_bullish_alignment is not None and r.days_since_bullish_alignment <= 5,
        "정배열 최근 10일": lambda r: r.days_since_bullish_alignment is not None and r.days_since_bullish_alignment <= 10,
        "5일선 상향돌파 최근 5일": lambda r: r.days_since_ma5_cross_ma20 is not None and r.days_since_ma5_cross_ma20 <= 5,
        "5일선 상향돌파 최근 10일": lambda r: r.days_since_ma5_cross_ma20 is not None and r.days_since_ma5_cross_ma20 <= 10,
    }
    fn = mapping.get(event_name)
    return True if fn is None else bool(fn(row))


def _match_drop_recovery_event(row: MainRowData, event_name: str | None) -> bool:
    if not event_name:
        return True
    mapping = {
        "최근 큰하락 후 반등": lambda r: (r.recent_large_drop_pct_20d or 0) >= 12.0 and (r.rebound20 or 0) >= 5.0,
        "최근 큰하락 후 정배열": lambda r: (r.recent_large_drop_pct_60d or 0) >= 18.0 and r.ma_status == "BULLISH",
        "박스 상단 근접": lambda r: (r.breakout_proximity_pct is not None) and r.breakout_proximity_pct <= 3.0,
    }
    fn = mapping.get(event_name)
    return True if fn is None else bool(fn(row))


def _evaluate_comparison_rule(row: MainRowData, rule: ComparisonRule) -> bool:
    if not rule.enabled or not rule.left or not rule.operator:
        return True
    op = rule.operator
    left_name = str(rule.left)
    right_name = str(rule.right)
    if op in {"cross_up", "cross_down"}:
        event_attr = _EVENT_ALIAS_MAP.get((left_name, right_name, op))
        if not event_attr:
            return False
        days = getattr(row, event_attr, None)
        if days is None:
            return False
        if rule.within_days is not None and rule.within_days > 0:
            return days <= rule.within_days
        return True

    left_val = _resolve_row_value(row, left_name)
    if left_val is None:
        return False
    right_val = _safe_float(rule.value) if rule.right_mode == "value" else _resolve_row_value(row, right_name)
    if right_val is None:
        return False
    if op == ">":
        matched = left_val > right_val
    elif op == ">=":
        matched = left_val >= right_val
    elif op == "<":
        matched = left_val < right_val
    elif op == "<=":
        matched = left_val <= right_val
    else:
        return False

    if not matched:
        return False
    if rule.within_days is not None and rule.within_days > 0 and rule.right_mode == "field":
        event_attr = _RELATION_EVENT_ATTRS.get((left_name, right_name, op))
        if event_attr:
            days = getattr(row, event_attr, None)
            if days is None:
                return False
            return days <= rule.within_days
    return True


def apply_main_filter(rows: List[MainRowData], criteria: FilterCriteria) -> List[MainRowData]:
    """FilterCriteria에 맞는 MainRowData만 반환."""
    result: list[MainRowData] = []
    for r in rows:
        if criteria.patterns and r.pattern_name not in criteria.patterns:
            continue
        if criteria.ma_states and r.ma_status not in criteria.ma_states:
            continue
        if r.pattern_score < criteria.min_pattern_score:
            continue
        if criteria.min_rs_score > 0 and (r.rs_score is None or r.rs_score < criteria.min_rs_score):
            continue
        if criteria.min_similarity > 0 and (r.similarity is None or r.similarity < criteria.min_similarity):
            continue
        if criteria.group_keys and r.group_key not in criteria.group_keys:
            continue
        if criteria.gap20_min is not None and (r.gap20 is None or r.gap20 < criteria.gap20_min):
            continue
        if criteria.gap20_max is not None and (r.gap20 is None or r.gap20 > criteria.gap20_max):
            continue
        if criteria.atr_max is not None and (r.atr is None or r.atr > criteria.atr_max):
            continue
        if criteria.gap60_min is not None and (r.gap60 is None or r.gap60 < criteria.gap60_min):
            continue
        if criteria.gap60_max is not None and (r.gap60 is None or r.gap60 > criteria.gap60_max):
            continue
        if criteria.pullback20_min is not None and (r.pullback20 is None or r.pullback20 < criteria.pullback20_min):
            continue
        if criteria.pullback20_max is not None and (r.pullback20 is None or r.pullback20 > criteria.pullback20_max):
            continue
        if criteria.rebound20_min is not None and (r.rebound20 is None or r.rebound20 < criteria.rebound20_min):
            continue
        if criteria.rebound20_max is not None and (r.rebound20 is None or r.rebound20 > criteria.rebound20_max):
            continue
        if criteria.vol_ratio_min is not None and (r.vol_ratio is None or r.vol_ratio < criteria.vol_ratio_min):
            continue
        if criteria.vol_ratio_max is not None and (r.vol_ratio is None or r.vol_ratio > criteria.vol_ratio_max):
            continue
        if not _match_recent_event(r, criteria.recent_ma_event):
            continue
        if not _match_drop_recovery_event(r, criteria.recent_drop_recovery_event):
            continue
        if any(not _evaluate_comparison_rule(r, rule) for rule in (criteria.comparison_rules or [])):
            continue
        result.append(r)
    return result


# ═══════════════════════════════════════════════════════════════════════════
# 8.  RS Leader-Laggard Algorithm  (from logic/rs_laggard.py)
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class LaggardConfig:
    corr_lookback: int = 60
    rs_window: int = 20
    ma_window: int = 20
    slope_window: int = 10
    min_corr: float = 0.30
    min_group_size: int = 2
    laggard_min_score: float = 30.0
    w_gap: float = 0.55
    w_sim: float = 0.25
    w_trend: float = 0.20
    score_max: float = 100.0


# ---------- RS math helpers ----------

def _prep_close(df: pd.DataFrame) -> pd.Series:
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d = d.dropna(subset=["date"]).sort_values("date")
    d["close"] = pd.to_numeric(d["close"], errors="coerce").abs()
    d = d[d["close"] > 0].drop_duplicates(subset=["date"], keep="last")
    return d.set_index("date")["close"]


def _align_closes(
    price_map: Dict[str, pd.DataFrame],
    codes: List[str],
    lookback: int,
) -> pd.DataFrame:
    merged: Optional[pd.DataFrame] = None
    included: List[str] = []
    for code in codes:
        if code not in price_map:
            continue
        try:
            s = _prep_close(price_map[code])
        except Exception:
            continue
        if len(s) == 0:
            continue
        df_col = s.rename(code).to_frame()
        if merged is None:
            merged = df_col
            included.append(code)
        else:
            candidate = merged.join(df_col, how="inner")
            if len(candidate) > 0:
                merged = candidate
                included.append(code)
    if merged is None or len(merged) == 0:
        return pd.DataFrame(columns=codes)
    merged = merged.sort_index().tail(lookback).reset_index(drop=True)
    return merged[included]


def _pct_returns(closes: pd.DataFrame) -> pd.DataFrame:
    r = closes.pct_change()
    return r.replace([np.inf, -np.inf], np.nan)


def _corr_with(a: np.ndarray, b: np.ndarray) -> float:
    mask = np.isfinite(a) & np.isfinite(b)
    if mask.sum() < 8:
        return float("nan")
    aa, bb = a[mask], b[mask]
    if np.std(aa) == 0 or np.std(bb) == 0:
        return float("nan")
    return float(np.corrcoef(aa, bb)[0, 1])


def _rs_ma(series: np.ndarray, window: int) -> float:
    if len(series) < window:
        return float("nan")
    return float(np.mean(series[-window:]))


def _rs_slope(series: np.ndarray, window: int) -> float:
    if len(series) < window:
        return float("nan")
    y = series[-window:].astype(float)
    x = np.arange(window, dtype=float)
    x -= x.mean()
    y -= y.mean()
    denom = float(np.dot(x, x))
    return float(np.dot(x, y) / denom) if denom > 0 else float("nan")


def _resolve_group_key(meta: SymbolMeta) -> str:
    if meta.group_key:
        return meta.group_key
    if meta.industry:
        return meta.industry
    return "UNGROUPED"


def _score_rs_group(
    group_key: str,
    codes: List[str],
    price_map: Dict[str, pd.DataFrame],
    meta_map: Dict[str, SymbolMeta],
    cfg: LaggardConfig,
) -> RSGroupResult:

    def _get_meta(code: str) -> SymbolMeta:
        return meta_map.get(code) or SymbolMeta(code=code, name=code)

    group_notes: List[str] = []

    # 1. Group size guard
    if len(codes) < cfg.min_group_size:
        msg = f"group_too_small({len(codes)}),min_required={cfg.min_group_size}"
        group_notes.append(msg)
        items = [
            RSItem(code=c, name=_get_meta(c).name, group_key=group_key,
                   leader_code=None, leader_name=None,
                   rs_value=None, rs_gap=None, similarity=None,
                   trend_score=None, total_score=None,
                   notes=[f"group_too_small({len(codes)})"])
            for c in codes
        ]
        return RSGroupResult(group_key=group_key, leader_code=None, leader_name=None,
                             items=items, notes=group_notes)

    # 2. Align closes
    needed = max(cfg.corr_lookback, cfg.ma_window, cfg.rs_window + 1, cfg.slope_window) + 5
    aligned = _align_closes(price_map, codes, lookback=needed)
    present = [c for c in codes if c in aligned.columns]
    missing = [c for c in codes if c not in aligned.columns]
    if missing:
        group_notes.append(f"no_data_for={missing}")

    if len(aligned) < cfg.rs_window + 2:
        group_notes.append(f"insufficient_rows({len(aligned)}),need>={cfg.rs_window + 2}")
        items = [
            RSItem(code=c, name=_get_meta(c).name, group_key=group_key,
                   leader_code=None, leader_name=None,
                   rs_value=None, rs_gap=None, similarity=None,
                   trend_score=None, total_score=None,
                   notes=["insufficient_rows"])
            for c in codes
        ]
        return RSGroupResult(group_key=group_key, leader_code=None, leader_name=None,
                             items=items, notes=group_notes)

    # 3. RS values
    rs_map: Dict[str, Optional[float]] = {}
    for code in present:
        try:
            s = aligned[code].to_numpy(dtype=float)
            base = s[-(cfg.rs_window + 1)]
            if np.isfinite(base) and base > 0 and np.isfinite(s[-1]):
                rs_map[code] = float(s[-1] / base - 1.0)
            else:
                rs_map[code] = None
        except Exception as exc:
            rs_map[code] = None
            group_notes.append(f"rs_error:{code}:{exc}")
    for code in missing:
        rs_map[code] = None

    # 4. Leader selection
    valid_rs: Dict[str, float] = {c: v for c, v in rs_map.items() if v is not None}
    if valid_rs:
        leader_code: str = max(valid_rs, key=lambda c: (valid_rs[c], c))
    elif present:
        leader_code = present[0]
        group_notes.append("leader_fallback_first_aligned_code")
    else:
        items = [
            RSItem(code=c, name=_get_meta(c).name, group_key=group_key,
                   leader_code=None, leader_name=None,
                   rs_value=None, rs_gap=None, similarity=None,
                   trend_score=None, total_score=None,
                   notes=["no_aligned_data"])
            for c in codes
        ]
        return RSGroupResult(group_key=group_key, leader_code=None, leader_name=None,
                             items=items, notes=group_notes)

    leader_meta = _get_meta(leader_code)
    leader_name = leader_meta.name
    leader_rs: Optional[float] = rs_map.get(leader_code)

    # 5. Trend scores
    trend_map: Dict[str, float] = {}
    for code in present:
        try:
            s = aligned[code].to_numpy(dtype=float)
            ts = 0.0
            ma_val = _rs_ma(s, cfg.ma_window)
            if np.isfinite(ma_val) and s[-1] > ma_val:
                ts += 0.5
            sl = _rs_slope(s, cfg.slope_window)
            if np.isfinite(sl) and sl > 0:
                ts += 0.5
            trend_map[code] = ts
        except Exception:
            trend_map[code] = 0.0
    for code in missing:
        trend_map[code] = 0.0

    # 6. Similarity to leader
    rets = _pct_returns(aligned[present])
    leader_ret = (
        rets[leader_code].to_numpy(dtype=float)
        if leader_code in rets.columns
        else np.array([], dtype=float)
    )
    sim_map: Dict[str, Optional[float]] = {}
    for code in present:
        if code == leader_code:
            sim_map[code] = 1.0
        elif code not in rets.columns or len(leader_ret) == 0:
            sim_map[code] = None
        else:
            try:
                sim_map[code] = _corr_with(rets[code].to_numpy(dtype=float), leader_ret)
            except Exception:
                sim_map[code] = None
    for code in missing:
        sim_map[code] = None

    # 7. RS span
    rs_list = list(valid_rs.values())
    rs_span = (max(rs_list) - min(rs_list)) if len(rs_list) >= 2 else 1.0
    if rs_span <= 1e-9:
        rs_span = 1.0

    # 8. Build RSItem list
    items: List[RSItem] = []
    for code in codes:
        meta = _get_meta(code)
        item_notes: List[str] = []

        if code in missing:
            item_notes.append("no_close_data")
            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=None, rs_gap=None, similarity=None,
                trend_score=None, total_score=None,
                is_leader=False, is_laggard_candidate=False,
                notes=item_notes))
            continue

        is_leader = (code == leader_code)
        rs_val = rs_map.get(code)
        sim = sim_map.get(code)
        trend = trend_map.get(code, 0.0)

        if is_leader:
            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=rs_val, rs_gap=0.0, similarity=1.0,
                trend_score=trend, total_score=None,
                is_leader=True, is_laggard_candidate=False,
                notes=["leader"]))
            continue

        if rs_val is None or leader_rs is None:
            item_notes.append("rs_nan")
            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=rs_val, rs_gap=None, similarity=_safe_float(sim),
                trend_score=trend, total_score=None,
                is_leader=False, is_laggard_candidate=False,
                notes=item_notes))
            continue

        try:
            rs_gap_val = float(leader_rs - rs_val)
            gap_pos = max(rs_gap_val, 0.0)
            gap_norm = float(min(gap_pos / rs_span, 1.0))
            if rs_gap_val <= 0:
                item_notes.append("not_laggard")

            sim_f = _safe_float(sim)
            if sim_f is None:
                sim_norm = 0.0
                item_notes.append("sim_nan")
            elif sim_f < cfg.min_corr:
                sim_norm = 0.0
                item_notes.append("sim_low")
            else:
                sim_norm = float(min(max((sim_f - cfg.min_corr) / (1.0 - cfg.min_corr), 0.0), 1.0))

            raw = cfg.w_gap * gap_norm + cfg.w_sim * sim_norm + cfg.w_trend * float(trend)
            total = float(min(max(raw * cfg.score_max, 0.0), cfg.score_max))
            is_laggard = rs_gap_val > 0 and total >= cfg.laggard_min_score

            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=rs_val, rs_gap=rs_gap_val, similarity=sim_f,
                trend_score=trend, total_score=total,
                is_leader=False, is_laggard_candidate=is_laggard,
                notes=item_notes))
        except Exception as exc:
            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=rs_val, rs_gap=None, similarity=_safe_float(sim),
                trend_score=trend, total_score=None,
                is_leader=False, is_laggard_candidate=False,
                notes=[f"score_error:{exc}"]))

    return RSGroupResult(
        group_key=group_key, leader_code=leader_code, leader_name=leader_name,
        items=items, notes=group_notes)


def compute_rs_groups(
    price_map: Dict[str, pd.DataFrame],
    meta_map: Dict[str, SymbolMeta],
    config: Optional[LaggardConfig] = None,
) -> List[RSGroupResult]:
    """Compute RS leader-laggard scores for all groups. Never raises."""
    cfg = config or LaggardConfig()

    groups: Dict[str, List[str]] = {}
    for code in price_map:
        meta = meta_map.get(code) or SymbolMeta(code=code, name=code)
        gk = _resolve_group_key(meta)
        groups.setdefault(gk, []).append(code)

    results: List[RSGroupResult] = []
    for gk, codes in groups.items():
        try:
            gr = _score_rs_group(gk, codes, price_map, meta_map, cfg)
        except Exception as exc:
            meta_lookup = {c: meta_map.get(c) or SymbolMeta(code=c, name=c) for c in codes}
            items = [
                RSItem(
                    code=c, name=meta_lookup[c].name, group_key=gk,
                    leader_code=None, leader_name=None,
                    rs_value=None, rs_gap=None, similarity=None,
                    trend_score=None, total_score=None,
                    is_leader=False, is_laggard_candidate=False,
                    notes=[f"group_error:{exc}"])
                for c in codes
            ]
            gr = RSGroupResult(group_key=gk, leader_code=None, leader_name=None,
                               items=items, notes=[f"group_error:{exc}"])
        results.append(gr)
    return results


# ═══════════════════════════════════════════════════════════════════════════
# 9.  Foreign Average Price Computation
# ═══════════════════════════════════════════════════════════════════════════

def _rolling_weighted_avg_price(
    qty: pd.Series, amt: Optional[pd.Series], close: pd.Series, window: int,
) -> Optional[float]:
    try:
        q = pd.to_numeric(qty, errors="coerce").fillna(0.0).tail(window)
        c = pd.to_numeric(close, errors="coerce").fillna(pd.NA).tail(window)
        if amt is not None:
            a = pd.to_numeric(amt, errors="coerce").fillna(0.0).tail(window)
            qsum = float(q.sum())
            return (float(a.sum()) / qsum) if qsum > 0 else None
        qsum = float(q.sum())
        num = (q * c).sum()
        return (float(num) / qsum) if qsum > 0 and not pd.isna(num) else None
    except Exception:
        return None


def compute_foreign_avg_prices(
    foreign_df: pd.DataFrame,
    daily_df: pd.DataFrame,
    windows: tuple[int, int, int] = (5, 20, 40),
) -> tuple:
    if foreign_df is None or len(foreign_df) == 0 or daily_df is None or len(daily_df) == 0:
        return (None, None, None, None, None, None)
    if "date" not in foreign_df.columns or "foreign_net_qty" not in foreign_df.columns \
       or "date" not in daily_df.columns or "close" not in daily_df.columns:
        return (None, None, None, None, None, None)
    d = daily_df.copy().sort_values("date")
    f = foreign_df.copy()
    f["date"] = f["date"].astype(str).str.strip()
    m = pd.merge(d[["date", "close"]], f[["date", "foreign_net_qty", "foreign_net_amt"]], on="date", how="inner")
    if len(m) == 0:
        return (None, None, None, None, None, None)
    cur_price = float(d["close"].dropna().iloc[-1]) if not d["close"].dropna().empty else None
    qty = m["foreign_net_qty"]
    amt = m["foreign_net_amt"] if "foreign_net_amt" in m.columns else None
    close = m["close"]
    avg_vals = []
    gap_vals = []
    for w in windows:
        avg = _rolling_weighted_avg_price(qty, amt, close, w)
        avg_vals.append(avg)
        gap_vals.append(_pct_gap(cur_price, avg))
    return (*avg_vals, *gap_vals)


# ═══════════════════════════════════════════════════════════════════════════
# 10. Preset Dictionaries  (pure data, no I/O)
# ═══════════════════════════════════════════════════════════════════════════

WEIGHT_PRESETS: Dict[str, RecommendationWeights] = {
    "균형형": RecommendationWeights(rs=50, pattern=35, quality=15),
    "RS 우선형": RecommendationWeights(rs=65, pattern=25, quality=10),
    "패턴 우선형": RecommendationWeights(rs=35, pattern=50, quality=15),
    "안정형": RecommendationWeights(rs=40, pattern=30, quality=30),
}

FILTER_PRESETS: Dict[str, FilterCriteria] = {
    "초기반전형": FilterCriteria(
        patterns=["EARLY_TURN"], min_pattern_score=45, rebound20_min=5.0,
    ),
    "눌림베이스형": FilterCriteria(
        patterns=["TIGHT_BASE"], pullback20_min=3.0, pullback20_max=12.0, atr_max=1.8,
    ),
    "돌파대기형": FilterCriteria(
        patterns=["BREAKOUT_READY"], min_pattern_score=50, vol_ratio_min=0.9, recent_drop_recovery_event="박스 상단 근접",
    ),
    "막정배열형": FilterCriteria(
        ma_states=["BULLISH"], recent_ma_event="정배열 최근 10일",
    ),
    "큰하락후회복형": FilterCriteria(
        recent_drop_recovery_event="최근 큰하락 후 반등", rebound20_min=5.0,
    ),
    "후발강세형": FilterCriteria(
        min_rs_score=40.0, min_similarity=0.5,
    ),
    "저변동성형": FilterCriteria(
        atr_max=1.5, gap20_min=-2.0, gap20_max=4.0,
    ),
}
