from __future__ import annotations

from shared.analysis.signal_helpers import is_nan
from shared.models import RecommendationRowData, RecommendationWeights


def compute_quality_score(
    *,
    atr: float | None,
    gap20: float | None,
    gap60: float | None,
    vol_ratio: float | None,
    similarity: float | None = None,
) -> float:
    del similarity
    score = 0.0
    count = 0

    if atr is not None and not is_nan(atr):
        count += 1
        if 0 < atr < 3.0:
            score += max(0.0, 1.0 - atr / 3.0) * 100.0

    if gap20 is not None and not is_nan(gap20):
        count += 1
        dist = abs(gap20 - 1.5)
        if dist < 8.0:
            score += max(0.0, 1.0 - dist / 8.0) * 100.0

    if gap60 is not None and not is_nan(gap60):
        count += 1
        if -3.0 <= gap60 <= 10.0:
            dist = abs(gap60 - 2.0)
            score += max(0.0, 1.0 - dist / 10.0) * 100.0

    if vol_ratio is not None and not is_nan(vol_ratio):
        count += 1
        if 0.5 <= vol_ratio <= 3.0:
            dist = abs(vol_ratio - 1.2)
            score += max(0.0, 1.0 - dist / 1.2) * 100.0

    if count == 0:
        return 0.0
    return round(min(100.0, max(0.0, score / count)), 2)


def compute_total_score(
    *,
    rs_score: float | None,
    pattern_score: float | None,
    quality_score: float | None,
    weights: RecommendationWeights,
    anomaly_risk_penalty: float | None = None,
) -> float:
    w_rs, w_pat, w_qual = weights.normalized()
    rs = float(rs_score or 0.0)
    pat = float(pattern_score or 0.0)
    qual = float(quality_score or 0.0)
    penalty = max(0.0, min(10.0, float(anomaly_risk_penalty or 0.0)))
    return round(max(0.0, min(100.0, w_rs * rs + w_pat * pat + w_qual * qual - penalty)), 2)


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
    if float(getattr(row, "anomaly_risk_penalty", 0.0) or 0.0) > 0:
        parts.append(f"short/loan risk -{row.anomaly_risk_penalty:.1f}")
    return " / ".join(parts)
