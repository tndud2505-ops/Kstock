from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Mapping

from shared.analysis.price_features import compute_feature_bundle, compute_ma_status
from shared.analysis.signal_helpers import is_nan
from shared.models import AnalysisResult, CollectedSymbolData


@dataclass(frozen=True)
class PatternScoringParameters:
    """Numeric parameters used after a chart pattern has been classified."""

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
    atr_min: float = 0.0
    atr_max: float = 3.0
    atr_weight: float = 15.0
    volume_full_min: float = 0.9
    volume_full_max: float = 1.8
    volume_partial_low_min: float = 0.7
    volume_partial_high_max: float = 2.5
    volume_full_weight: float = 10.0
    volume_partial_weight: float = 6.0
    pattern_adjustments: Mapping[str, float] = field(
        default_factory=lambda: {
            "EARLY_TURN": 8.0,
            "TIGHT_BASE": 10.0,
            "UP_CHANNEL": 6.0,
            "BREAKOUT_READY": 8.0,
            "WEAK_MIXED": -10.0,
            "EXTENDED": -20.0,
            "NONE": -15.0,
        }
    )
    mixed_ma_adjustment: float = -3.0
    score_min: float = 0.0
    score_max: float = 100.0


DEFAULT_PATTERN_SCORING_PARAMETERS = PatternScoringParameters()


def _resolve_pattern_scoring_parameters(
    value: PatternScoringParameters | Mapping[str, Any] | None,
) -> PatternScoringParameters:
    if value is None:
        return DEFAULT_PATTERN_SCORING_PARAMETERS
    if isinstance(value, PatternScoringParameters):
        return value
    if not isinstance(value, Mapping):
        raise TypeError("pattern scoring parameters must be a mapping or PatternScoringParameters")

    payload = dict(value)
    valid_fields = {item.name for item in fields(PatternScoringParameters)}
    unknown = set(payload) - valid_fields
    if unknown:
        raise ValueError(f"unknown pattern scoring parameters: {sorted(unknown)}")
    supplied_adjustments = payload.pop("pattern_adjustments", None)
    adjustments = dict(DEFAULT_PATTERN_SCORING_PARAMETERS.pattern_adjustments)
    if supplied_adjustments is not None:
        if not isinstance(supplied_adjustments, Mapping):
            raise TypeError("pattern_adjustments must be a mapping")
        adjustments.update(
            {
                str(key): float(adjustment)
                for key, adjustment in supplied_adjustments.items()
            }
        )
    return PatternScoringParameters(
        **payload,
        pattern_adjustments=adjustments,
    )


def classify_pattern(
    *,
    ma_status: str,
    cur: float,
    ma5: float | None,
    ma20: float | None,
    ma60: float | None,
    slope20: float,
    slope60: float,
    gap_ma20_pct: float,
    gap_ma60_pct: float,
    atr: float,
    pullback_from_20d_high_pct: float,
    rebound_from_20d_low_pct: float,
    vol_ratio_5_20: float,
) -> str:
    vals = [
        cur,
        slope20,
        slope60,
        gap_ma20_pct,
        gap_ma60_pct,
        atr,
        pullback_from_20d_high_pct,
        rebound_from_20d_low_pct,
    ]
    if any(is_nan(v) for v in vals):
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
        slope20 >= 0.0
        and slope60 >= 0.0
        and 0.0 <= pullback_from_20d_high_pct <= 4.0
        and gap_ma20_pct >= -1.0
        and (not is_nan(vol_ratio_5_20) and vol_ratio_5_20 >= 0.9)
    ):
        return "BREAKOUT_READY"
    if slope20 > 0.03 and slope60 > 0.01 and -1.5 <= gap_ma20_pct <= 8.0 and atr < 3.8:
        return "UP_CHANNEL"
    if ma_status == "MIXED":
        return "WEAK_MIXED"
    return "NONE"


def classify_chart_conditions(
    *,
    ma_status: str,
    slope20: float,
    slope60: float,
    gap_ma20_pct: float,
    gap_ma60_pct: float,
    atr: float,
    pullback_from_20d_high_pct: float,
    rebound_from_20d_low_pct: float,
    vol_ratio_5_20: float,
    breakout_proximity_pct: float | None = None,
    box_width_pct: float | None = None,
) -> list[str]:
    vals = [
        slope20,
        slope60,
        gap_ma20_pct,
        gap_ma60_pct,
        atr,
        pullback_from_20d_high_pct,
        rebound_from_20d_low_pct,
    ]
    if any(is_nan(v) for v in vals):
        return []

    conditions: list[str] = []
    if gap_ma20_pct > 10.0 or gap_ma60_pct > 18.0:
        conditions.append("EXTENDED")
    if not is_nan(vol_ratio_5_20) and vol_ratio_5_20 >= 1.5:
        conditions.append("VOLUME_EXPANSION")
    if atr >= 3.5:
        conditions.append("VOLATILITY_EXPANSION")
    if breakout_proximity_pct is not None and -1.0 <= breakout_proximity_pct <= 3.0:
        conditions.append("BOX_TOP_NEAR")
    elif box_width_pct is not None and box_width_pct <= 16.0 and 0.0 <= pullback_from_20d_high_pct <= 3.0:
        conditions.append("BOX_TOP_NEAR")

    return list(dict.fromkeys(conditions))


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
    parameters: PatternScoringParameters | Mapping[str, Any] | None = None,
) -> float:
    config = _resolve_pattern_scoring_parameters(parameters)
    score = 0.0
    if config.slope20_cap > 0.0:
        score += (
            max(0.0, min(slope20, config.slope20_cap))
            / config.slope20_cap
            * config.slope20_weight
        )
    if config.slope60_cap > 0.0:
        score += (
            max(0.0, min(slope60, config.slope60_cap))
            / config.slope60_cap
            * config.slope60_weight
        )
    if (
        not is_nan(gap_ma20_pct)
        and config.gap20_min <= gap_ma20_pct <= config.gap20_max
        and config.gap20_distance > 0.0
    ):
        ideal_gap = abs(gap_ma20_pct - config.gap20_ideal)
        score += (
            max(0.0, 1.0 - ideal_gap / config.gap20_distance)
            * config.gap20_weight
        )
    if not is_nan(gap_ma60_pct) and gap_ma60_pct >= config.gap60_min:
        score += config.gap60_weight
    if (
        not is_nan(pullback_from_20d_high_pct)
        and config.pullback_min
        <= pullback_from_20d_high_pct
        <= config.pullback_max
    ):
        score += config.pullback_weight
    if (
        not is_nan(rebound_from_20d_low_pct)
        and rebound_from_20d_low_pct >= config.rebound_min
        and config.rebound_cap > 0.0
    ):
        score += (
            min(rebound_from_20d_low_pct, config.rebound_cap)
            / config.rebound_cap
            * config.rebound_weight
        )
    if (
        not is_nan(atr)
        and config.atr_min < atr < config.atr_max
        and config.atr_max > 0.0
    ):
        score += max(0.0, 1.0 - atr / config.atr_max) * config.atr_weight
    if not is_nan(vol_ratio_5_20):
        if config.volume_full_min <= vol_ratio_5_20 <= config.volume_full_max:
            score += config.volume_full_weight
        elif (
            config.volume_partial_low_min
            <= vol_ratio_5_20
            < config.volume_full_min
        ):
            score += config.volume_partial_weight
        elif (
            config.volume_full_max
            < vol_ratio_5_20
            <= config.volume_partial_high_max
        ):
            score += config.volume_partial_weight
    score += float(config.pattern_adjustments.get(pattern_name, 0.0))
    if ma_status == "MIXED":
        score += config.mixed_ma_adjustment
    score_low = min(config.score_min, config.score_max)
    score_high = max(config.score_min, config.score_max)
    return round(min(score_high, max(score_low, score)), 2)


def analyze_collected(
    collected: CollectedSymbolData,
    *,
    current_price: int | None = None,
    pattern_scoring_parameters: (
        PatternScoringParameters | Mapping[str, Any] | None
    ) = None,
) -> AnalysisResult:
    df = collected.daily_df
    feature_dict: dict[str, object] = {}
    pattern_score = 0.0
    warnings = list(collected.warnings)
    ma_status = compute_ma_status(df, current_price=current_price)
    ok = bool(collected.ok)
    error = collected.error

    if ok and df is not None and len(df) >= 20 and "close" in df.columns:
        try:
            bundle = compute_feature_bundle(df, current_price=current_price)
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
            box_width_pct = bundle.get("box_width_pct")
            breakout_proximity_pct = bundle.get("breakout_proximity_pct")

            if all(v is not None for v in (cur, slope20, slope60, atr, gap_ma20, gap_ma60, pullback, rebound)):
                vol_r = float(vol_ratio) if vol_ratio is not None else float("nan")
                pattern_name = classify_pattern(
                    ma_status=ma_status,
                    cur=float(cur),
                    ma5=bundle.get("ma5"),
                    ma20=bundle.get("ma20"),
                    ma60=bundle.get("ma60"),
                    slope20=float(slope20),
                    slope60=float(slope60),
                    gap_ma20_pct=float(gap_ma20),
                    gap_ma60_pct=float(gap_ma60),
                    atr=float(atr),
                    pullback_from_20d_high_pct=float(pullback),
                    rebound_from_20d_low_pct=float(rebound),
                    vol_ratio_5_20=vol_r,
                )
                pattern_score = score_pattern(
                    pattern_name=pattern_name,
                    ma_status=ma_status,
                    slope20=float(slope20),
                    slope60=float(slope60),
                    gap_ma20_pct=float(gap_ma20),
                    gap_ma60_pct=float(gap_ma60),
                    atr=float(atr),
                    pullback_from_20d_high_pct=float(pullback),
                    rebound_from_20d_low_pct=float(rebound),
                    vol_ratio_5_20=vol_r,
                    parameters=pattern_scoring_parameters,
                )
                feature_dict["pattern_name"] = pattern_name
                feature_dict["primary_chart_state"] = pattern_name
                feature_dict["chart_conditions"] = classify_chart_conditions(
                    ma_status=ma_status,
                    slope20=float(slope20),
                    slope60=float(slope60),
                    gap_ma20_pct=float(gap_ma20),
                    gap_ma60_pct=float(gap_ma60),
                    atr=float(atr),
                    pullback_from_20d_high_pct=float(pullback),
                    rebound_from_20d_low_pct=float(rebound),
                    vol_ratio_5_20=vol_r,
                    breakout_proximity_pct=float(breakout_proximity_pct) if breakout_proximity_pct is not None else None,
                    box_width_pct=float(box_width_pct) if box_width_pct is not None else None,
                )
                feature_dict["pattern_score"] = pattern_score
            else:
                feature_dict.setdefault("pattern_name", "NONE")
                feature_dict.setdefault("primary_chart_state", "NONE")
                feature_dict.setdefault("chart_conditions", [])
                feature_dict.setdefault("pattern_score", 0.0)
        except Exception as exc:
            warnings.append(f"pattern_analysis_failed:{exc}")
            feature_dict.setdefault("pattern_name", "NONE")
            feature_dict.setdefault("primary_chart_state", "NONE")
            feature_dict.setdefault("chart_conditions", [])
            feature_dict.setdefault("pattern_score", 0.0)
    else:
        feature_dict.setdefault("pattern_name", "NONE")
        feature_dict.setdefault("primary_chart_state", "NONE")
        feature_dict.setdefault("chart_conditions", [])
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
        primary_chart_state=str(feature_dict.get("primary_chart_state") or feature_dict.get("pattern_name") or "NONE"),
        chart_conditions=[str(item) for item in (feature_dict.get("chart_conditions") or [])],
        feature_dict=dict(feature_dict),
        pattern_score=pattern_score,
        current_price=current_price,
        error=error,
        warnings=warnings,
        debug_info=dict(collected.debug_info),
    )
