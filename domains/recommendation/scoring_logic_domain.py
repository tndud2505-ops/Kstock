from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Mapping

from shared.analysis.signal_helpers import is_nan
from shared.models import RecommendationRowData, RecommendationWeights


@dataclass(frozen=True)
class QualityScoringParameters:
    """Ranges and component weights for recommendation quality scoring."""

    atr_weight: float = 55.0
    atr_min: float = 0.0
    atr_max: float = 3.0
    volume_weight: float = 45.0
    volume_min: float = 0.5
    volume_max: float = 3.0
    volume_ideal: float = 1.2
    volume_distance: float = 1.2
    score_min: float = 0.0
    score_max: float = 100.0


DEFAULT_QUALITY_SCORING_PARAMETERS = QualityScoringParameters()


@dataclass(frozen=True)
class ChartTypeScoringParameters:
    """Scores assigned only from the already-classified chart type."""

    type_scores: Mapping[str, float] = field(
        default_factory=lambda: {
            "TIGHT_BASE": 90.0,
            "BREAKOUT_READY": 85.0,
            "EARLY_TURN": 80.0,
            "UP_CHANNEL": 75.0,
            "WEAK_MIXED": 25.0,
            "EXTENDED": 5.0,
            "NONE": 0.0,
        }
    )
    score_min: float = 0.0
    score_max: float = 100.0


@dataclass(frozen=True)
class TrendStructureScoringParameters:
    """Moving-average trend and price-position scoring only."""

    slope20_cap: float = 0.20
    slope20_weight: float = 22.0
    slope60_cap: float = 0.12
    slope60_weight: float = 13.0
    gap20_min: float = -2.0
    gap20_max: float = 6.0
    gap20_ideal: float = 1.5
    gap20_distance: float = 6.0
    gap20_weight: float = 12.0
    gap60_min: float = -3.0
    gap60_weight: float = 8.0
    pullback_min: float = 3.0
    pullback_max: float = 15.0
    pullback_weight: float = 10.0
    rebound_min: float = 5.0
    rebound_cap: float = 15.0
    rebound_weight: float = 10.0
    score_min: float = 0.0
    score_max: float = 100.0


DEFAULT_CHART_TYPE_SCORING_PARAMETERS = ChartTypeScoringParameters()
DEFAULT_TREND_STRUCTURE_SCORING_PARAMETERS = TrendStructureScoringParameters()
NEUTRAL_LEAD_LAG_SCORE = 50.0
NEUTRAL_LEAD_LAG_STATUSES = frozenset(
    {"insufficient_sample", "relationship_unconfirmed"}
)


def resolve_lead_lag_score(
    score: float | None,
    status: str | None,
) -> float | None:
    """Keep missing relationship evidence neutral without hiding a real zero."""

    if str(status or "").strip() in NEUTRAL_LEAD_LAG_STATUSES:
        return NEUTRAL_LEAD_LAG_SCORE
    return None if score is None else float(score)


def _resolve_dataclass_parameters(
    value: Any,
    *,
    parameter_type: type[Any],
    default: Any,
    label: str,
) -> Any:
    if value is None:
        return default
    if isinstance(value, parameter_type):
        return value
    if not isinstance(value, Mapping):
        raise TypeError(f"{label} parameters must be a mapping or {parameter_type.__name__}")
    payload = dict(value)
    valid_fields = {item.name for item in fields(parameter_type)}
    unknown = set(payload) - valid_fields
    if unknown:
        raise ValueError(f"unknown {label} scoring parameters: {sorted(unknown)}")
    return parameter_type(**payload)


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

    # Kept in the call signature only so old replay records remain readable.
    # Moving-average distance belongs exclusively to trend_structure_score.
    del gap20, gap60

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


def compute_chart_type_score(
    pattern_name: str | None,
    *,
    parameters: ChartTypeScoringParameters | Mapping[str, Any] | None = None,
) -> float:
    config = _resolve_dataclass_parameters(
        parameters,
        parameter_type=ChartTypeScoringParameters,
        default=DEFAULT_CHART_TYPE_SCORING_PARAMETERS,
        label="chart type",
    )
    score = float(config.type_scores.get(str(pattern_name or "NONE").upper(), 0.0))
    return round(min(max(config.score_min, config.score_max), max(min(config.score_min, config.score_max), score)), 2)


def compute_trend_structure_score(
    *,
    slope20: float | None,
    slope60: float | None,
    gap20: float | None,
    gap60: float | None,
    pullback20: float | None,
    rebound20: float | None,
    parameters: TrendStructureScoringParameters | Mapping[str, Any] | None = None,
) -> float:
    config = _resolve_dataclass_parameters(
        parameters,
        parameter_type=TrendStructureScoringParameters,
        default=DEFAULT_TREND_STRUCTURE_SCORING_PARAMETERS,
        label="trend structure",
    )
    score = 0.0
    observed_weight = 0.0

    def observed(value: float | None) -> bool:
        return value is not None and not is_nan(value)

    if observed(slope20):
        weight = max(0.0, float(config.slope20_weight))
        observed_weight += weight
        if config.slope20_cap > 0.0:
            score += max(0.0, min(float(slope20), config.slope20_cap)) / config.slope20_cap * weight
    if observed(slope60):
        weight = max(0.0, float(config.slope60_weight))
        observed_weight += weight
        if config.slope60_cap > 0.0:
            score += max(0.0, min(float(slope60), config.slope60_cap)) / config.slope60_cap * weight
    if observed(gap20):
        weight = max(0.0, float(config.gap20_weight))
        observed_weight += weight
        if config.gap20_min <= float(gap20) <= config.gap20_max and config.gap20_distance > 0.0:
            score += max(0.0, 1.0 - abs(float(gap20) - config.gap20_ideal) / config.gap20_distance) * weight
    if observed(gap60):
        weight = max(0.0, float(config.gap60_weight))
        observed_weight += weight
        if float(gap60) >= config.gap60_min:
            score += weight
    if observed(pullback20):
        weight = max(0.0, float(config.pullback_weight))
        observed_weight += weight
        if config.pullback_min <= float(pullback20) <= config.pullback_max:
            score += weight
    if observed(rebound20):
        weight = max(0.0, float(config.rebound_weight))
        observed_weight += weight
        if float(rebound20) >= config.rebound_min and config.rebound_cap > 0.0:
            score += min(float(rebound20), config.rebound_cap) / config.rebound_cap * weight

    if observed_weight <= 0.0:
        return 0.0
    normalized = score / observed_weight * 100.0
    return round(min(max(config.score_min, config.score_max), max(min(config.score_min, config.score_max), normalized)), 2)


def compute_total_score(
    *,
    lead_lag_score: float | None = None,
    chart_type_score: float | None = None,
    trend_structure_score: float | None = None,
    quality_score: float | None,
    weights: RecommendationWeights,
    anomaly_risk_penalty: float | None = None,
    lead_lag_status: str | None = None,
    rs_score: float | None = None,
    pattern_score: float | None = None,
) -> float:
    w_lead_lag, w_chart_type, w_trend, w_quality = weights.normalized()
    lead_lag = float(
        resolve_lead_lag_score(
            lead_lag_score if lead_lag_score is not None else rs_score,
            lead_lag_status,
        )
        or 0.0
    )
    if (
        getattr(weights, "_legacy_three_factor", False)
        and chart_type_score is None
        and trend_structure_score is None
        and pattern_score is not None
    ):
        chart_type = 0.0
        trend = float(pattern_score)
    else:
        chart_type = float(chart_type_score or 0.0)
        trend = float(trend_structure_score or 0.0)
    qual = float(quality_score or 0.0)
    penalty = max(0.0, min(10.0, float(anomaly_risk_penalty or 0.0)))
    return round(
        max(
            0.0,
            min(
                100.0,
                w_lead_lag * lead_lag
                + w_chart_type * chart_type
                + w_trend * trend
                + w_quality * qual
                - penalty,
            ),
        ),
        2,
    )


def build_reason(row: RecommendationRowData) -> str:
    parts: list[str] = [f"{row.signal_state}", row.pattern_name]
    if row.lead_lag_score or row.rs_score:
        parts.append(f"선행·후행 {float(row.lead_lag_score or row.rs_score):.0f}")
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
