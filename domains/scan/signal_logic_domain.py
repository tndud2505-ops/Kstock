from __future__ import annotations

from typing import Any

import pandas as pd

from shared.analysis.price_features import compute_box_levels
from shared.analysis.signal_helpers import safe_float
from shared.models import AnalysisResult, ScanDecision

_BULLISH_THRESHOLD = 45.0
_BEARISH_THRESHOLD = 40.0
_BREAKDOWN_THRESHOLD = 35.0


def compute_bearish_score(feature: dict[str, Any], ma_status: str) -> float:
    score = 0.0
    s20 = safe_float(feature.get("slope_ma20_pct"))
    s60 = safe_float(feature.get("slope_ma60_pct"))
    gap20 = safe_float(feature.get("gap_ma20_pct"))
    gap60 = safe_float(feature.get("gap_ma60_pct"))
    atr = safe_float(feature.get("atr_pct"))
    pb20 = safe_float(feature.get("pullback_from_20d_high_pct"))
    rb20 = safe_float(feature.get("rebound_from_20d_low_pct"))
    vol_r = safe_float(feature.get("vol_ratio_5_20"))

    if s20 is not None and s20 < 0:
        score += min(abs(s20), 0.20) / 0.20 * 20.0
    if s60 is not None and s60 < 0:
        score += min(abs(s60), 0.12) / 0.12 * 12.0
    if gap20 is not None and gap20 < 0:
        score += min(abs(gap20), 15.0) / 15.0 * 15.0
    if gap60 is not None and gap60 < 0:
        score += min(abs(gap60), 15.0) / 15.0 * 10.0
    if pb20 is not None and pb20 > 10.0:
        score += min((pb20 - 10.0), 20.0) / 20.0 * 12.0
    if rb20 is not None and rb20 < 3.0:
        score += max(0.0, (3.0 - rb20) / 3.0) * 8.0
    if atr is not None and atr > 3.0:
        score += min((atr - 3.0), 5.0) / 5.0 * 10.0
    if vol_r is not None and vol_r < 0.6:
        score += max(0.0, (0.6 - vol_r) / 0.6) * 8.0
    if vol_r is not None and vol_r > 2.5 and gap20 is not None and gap20 < -2.0:
        score += 5.0

    if ma_status == "BULLISH":
        score -= 10.0
    return round(min(100.0, max(0.0, score)), 2)


def compute_bullish_score(feature: dict[str, Any], ma_status: str, pattern_score: float) -> float:
    base = float(pattern_score or 0.0)
    bonus = 0.0
    if ma_status == "BULLISH":
        bonus += 10.0
    s20 = safe_float(feature.get("slope_ma20_pct"))
    s60 = safe_float(feature.get("slope_ma60_pct"))
    if s20 is not None and s20 > 0.05:
        bonus += 5.0
    if s60 is not None and s60 > 0.03:
        bonus += 3.0
    return round(min(100.0, max(0.0, base + bonus)), 2)


def compute_breakdown_score(feature: dict[str, Any], df: pd.DataFrame | None) -> float:
    score = 0.0
    if df is None or len(df) < 40:
        return 0.0
    try:
        close_arr = pd.to_numeric(df["close"], errors="coerce").dropna()
        if len(close_arr) < 40:
            return 0.0
        cur = float(close_arr.iloc[-1])
        box_upper, box_lower = compute_box_levels(df, 40)
        if box_lower is not None and cur < box_lower:
            depth = (box_lower - cur) / box_lower * 100.0
            score += min(depth, 10.0) / 10.0 * 30.0
        ma20_ser = close_arr.rolling(20).mean()
        if len(ma20_ser) >= 2:
            ma20_today = float(ma20_ser.iloc[-1])
            ma20_yest = float(ma20_ser.iloc[-2])
            prev_close = float(close_arr.iloc[-2])
            if not pd.isna(ma20_today) and not pd.isna(ma20_yest):
                if prev_close >= ma20_yest and cur < ma20_today:
                    score += 25.0
        if len(close_arr) >= 60:
            ma60_ser = close_arr.rolling(60).mean()
            if len(ma60_ser) >= 2:
                ma60_today = float(ma60_ser.iloc[-1])
                ma60_yest = float(ma60_ser.iloc[-2])
                prev_close = float(close_arr.iloc[-2])
                if not pd.isna(ma60_today) and not pd.isna(ma60_yest):
                    if prev_close >= ma60_yest and cur < ma60_today:
                        score += 20.0
        gap20 = safe_float(feature.get("gap_ma20_pct"))
        vol_r = safe_float(feature.get("vol_ratio_5_20"))
        if vol_r is not None and vol_r > 1.5 and gap20 is not None and gap20 < -1.0:
            score += 15.0
        pb20 = safe_float(feature.get("pullback_from_20d_high_pct"))
        rb20 = safe_float(feature.get("rebound_from_20d_low_pct"))
        if pb20 is not None and pb20 > 15.0 and rb20 is not None and rb20 < 2.0:
            score += 10.0
    except Exception:
        pass
    return round(min(100.0, max(0.0, score)), 2)


def decide_signal_state(bullish_score: float, bearish_score: float, breakdown_score: float) -> str:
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
    feature: dict[str, Any],
    rs_score: float | None = None,
) -> list[str]:
    reasons: list[str] = []
    if signal_state == "BULLISH_CANDIDATE":
        reasons.append(f"상승후보 (bullish {bullish_score:.0f})")
        if pattern_name not in ("NONE", "WEAK_MIXED", "EXTENDED"):
            reasons.append(f"패턴 {pattern_name}")
        if rs_score is not None and rs_score >= 40:
            reasons.append(f"RS 점수 {rs_score:.0f}")
    elif signal_state == "BEARISH_WATCH":
        reasons.append(f"하락주의 (bearish {bearish_score:.0f})")
        s20 = safe_float(feature.get("slope_ma20_pct"))
        if s20 is not None and s20 < -0.03:
            reasons.append("MA20 하향")
        gap20 = safe_float(feature.get("gap_ma20_pct"))
        if gap20 is not None and gap20 < -3.0:
            reasons.append(f"gap20 {gap20:.1f}%")
    elif signal_state == "BREAKDOWN":
        reasons.append(f"이탈발생 (breakdown {breakdown_score:.0f})")
        gap20 = safe_float(feature.get("gap_ma20_pct"))
        if gap20 is not None and gap20 < -2.0:
            reasons.append(f"gap20 {gap20:.1f}%")
    else:
        reasons.append("중립/관망")
        if bullish_score > 0:
            reasons.append(f"bullish {bullish_score:.0f}")
        if bearish_score > 0:
            reasons.append(f"bearish {bearish_score:.0f}")
    return reasons


def decide_scan_pass(analysis: AnalysisResult) -> ScanDecision:
    pattern_name = str(analysis.pattern_name or "NONE")
    feature = analysis.feature_dict or {}

    meaningful_mixed = (
        analysis.ma_status == "MIXED"
        and analysis.pattern_score >= 55.0
        and pattern_name in {"EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL"}
    )
    bullish_pass = bool(analysis.is_bullish_alignment or meaningful_mixed)

    slope20 = feature.get("slope_ma20_pct")
    slope60 = feature.get("slope_ma60_pct")
    gap20 = feature.get("gap_ma20_pct")
    bearish_pass = False
    if slope20 is not None and slope60 is not None and gap20 is not None:
        bearish_pass = slope20 < -0.02 and slope60 < 0.0 and gap20 < -2.0

    if bullish_pass or bearish_pass:
        return ScanDecision(ok=True, reason=None)
    return ScanDecision(ok=False, reason=analysis.error or "no_signal")
