from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any, Mapping

from shared.analysis.signal_helpers import is_nan
from shared.models import RecommendationRowData, RecommendationWeights


@dataclass(frozen=True)
class QualityScoringParameters:
    """Ranges and component weights for recommendation quality scoring."""

    atr_weight: float = 1.0
    atr_min: float = 0.0
    atr_max: float = 3.0
    gap20_weight: float = 1.0
    gap20_ideal: float = 1.5
    gap20_distance: float = 8.0
    gap60_weight: float = 1.0
    gap60_min: float = -3.0
    gap60_max: float = 10.0
    gap60_ideal: float = 2.0
    gap60_distance: float = 10.0
    volume_weight: float = 1.0
    volume_min: float = 0.5
    volume_max: float = 3.0
    volume_ideal: float = 1.2
    volume_distance: float = 1.2
    score_min: float = 0.0
    score_max: float = 100.0


DEFAULT_QUALITY_SCORING_PARAMETERS = QualityScoringParameters()


def _resolve_quality_scoring_parameters(
    value: QualityScoringParameters | Mapping[str, Any] | None,
) -> QualityScoringParameters:
    if value is None:
        return DEFAULT_QUALITY_SCORING_PARAMETERS
    if isinstance(value, QualityScoringParameters):
        return value
    if not isinstance(value, Mapping):
        raise TypeError("quality scoring parameters must be a mapping or QualityScoringParameters")
    payload = dict(value)
    valid_fields = {item.name for item in fields(QualityScoringParameters)}
    unknown = set(payload) - valid_fields
    if unknown:
        raise ValueError(f"unknown quality scoring parameters: {sorted(unknown)}")
    return QualityScoringParameters(**payload)


def compute_quality_score(
    *,
    atr: float | None,
    gap20: float | None,
    gap60: float | None,
    vol_ratio: float | None,
    similarity: float | None = None,
    parameters: QualityScoringParameters | Mapping[str, Any] | None = None,
) -> float:
    """Compute quality score using observed-component weighted averaging.

    Similarity is retained only for backward compatibility.  It belongs to the
    RS score and is deliberately excluded here.
    """
    del similarity
    config = _resolve_quality_scoring_parameters(parameters)
    score = 0.0
    observed_weight = 0.0

    if atr is not None and not is_nan(atr):
        component_weight = max(0.0, float(config.atr_weight))
        observed_weight += component_weight
        if config.atr_min < atr < config.atr_max and config.atr_max > 0.0:
            score += (
                max(0.0, 1.0 - atr / config.atr_max)
                * 100.0
                * component_weight
            )

    if gap20 is not None and not is_nan(gap20):
        component_weight = max(0.0, float(config.gap20_weight))
        observed_weight += component_weight
        dist = abs(gap20 - config.gap20_ideal)
        if dist < config.gap20_distance and config.gap20_distance > 0.0:
            score += (
                max(0.0, 1.0 - dist / config.gap20_distance)
                * 100.0
                * component_weight
            )

    if gap60 is not None and not is_nan(gap60):
        component_weight = max(0.0, float(config.gap60_weight))
        observed_weight += component_weight
        if config.gap60_min <= gap60 <= config.gap60_max:
            dist = abs(gap60 - config.gap60_ideal)
            if config.gap60_distance > 0.0:
                score += (
                    max(0.0, 1.0 - dist / config.gap60_distance)
                    * 100.0
                    * component_weight
                )

    if vol_ratio is not None and not is_nan(vol_ratio):
        component_weight = max(0.0, float(config.volume_weight))
        observed_weight += component_weight
        if config.volume_min <= vol_ratio <= config.volume_max:
            dist = abs(vol_ratio - config.volume_ideal)
            if config.volume_distance > 0.0:
                score += (
                    max(0.0, 1.0 - dist / config.volume_distance)
                    * 100.0
                    * component_weight
                )

    if observed_weight <= 0.0:
        return 0.0
    score_low = min(config.score_min, config.score_max)
    score_high = max(config.score_min, config.score_max)
    return round(min(score_high, max(score_low, score / observed_weight)), 2)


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
