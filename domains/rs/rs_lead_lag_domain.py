from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, replace
from typing import Any, Mapping

import numpy as np
import pandas as pd

from shared.models.rs_lead_lag import (
    DEFAULT_RS_LEAD_LAG_WEIGHTS,
    INDUSTRY_LEAD_LAG_MODEL_VERSION,
    RsLeadLagAnalysisResult,
    RsLeadLagConfig,
    RsLeadLagFollowerRow,
    RsLeadLagIndustryAnalysis,
    RsLeadLagIndustrySummary,
    RsLeadLagLeader,
    RsLeadLagPair,
    RsLeadLagPairStatus,
)


@dataclass
class _MemberData:
    code: str
    name: str
    close: pd.Series
    volume: pd.Series
    adjusted_return: pd.Series
    eligible: bool
    observation_ratio: float
    volume_observation_ratio: float
    adjusted_return_20d: float | None
    adjusted_return_60d: float | None
    volume_ratio_5_20: float | None


@dataclass
class _RawPair:
    industry: str
    leader_code: str
    leader_name: str
    follower_code: str
    follower_name: str
    optimal_lag: int | None
    lag_correlation: float | None
    reverse_lag_correlation: float | None
    same_day_correlation: float | None
    direction_asymmetry: float | None
    mean_car_3d: float | None
    positive_car_ratio: float | None
    valid_event_count: int
    sample_count: int
    spread_20d: float | None
    spread_zscore: float | None
    follower_volume_ratio_5_20: float | None
    stability_score: float | None
    short_term_response_delta: float | None
    lag_correlations: dict[int, float | None]
    reverse_lag_correlations: dict[int, float | None]
    correlation_60: float | None
    correlation_120: float | None
    event_cars_3d: tuple[float, ...]
    sample_sufficient: bool
    historical_criteria_met: bool
    stable: bool


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _rounded(value: float | None, digits: int = 6) -> float | None:
    number = _finite(value)
    return round(number, digits) if number is not None else None


def _clamp_score(value: float) -> float:
    return min(100.0, max(0.0, float(value)))


def _weighted_score(
    components: Mapping[str, float | None],
    weights: Mapping[str, float],
) -> float | None:
    observed = [
        (float(components[key]), max(0.0, float(weight)))
        for key, weight in weights.items()
        if _finite(components.get(key)) is not None and float(weight) > 0
    ]
    total_weight = sum(weight for _, weight in observed)
    if total_weight <= 0:
        return None
    score = sum(_clamp_score(value) * weight for value, weight in observed) / total_weight
    return round(_clamp_score(score), 2)


def _percentile_scores(values: Mapping[Any, float | None]) -> dict[Any, float | None]:
    valid = {key: value for key, raw in values.items() if (value := _finite(raw)) is not None}
    if not valid:
        return {key: None for key in values}
    ranked = pd.Series(valid, dtype=float).rank(method="average", pct=True) * 100.0
    return {
        key: (round(float(ranked.loc[key]), 4) if key in ranked.index else None)
        for key in values
    }


def _positive_percentile_scores(values: Mapping[Any, float | None]) -> dict[Any, float | None]:
    positive = {
        key: value
        for key, raw in values.items()
        if (value := _finite(raw)) is not None and value > 0
    }
    ranked = _percentile_scores(positive)
    return {
        key: (ranked.get(key) if key in positive else (0.0 if _finite(raw) is not None else None))
        for key, raw in values.items()
    }


def _volume_confirmation_score(ratio: float | None) -> float | None:
    value = _finite(ratio)
    if value is None:
        return None
    if value < 0.5 or value > 3.0:
        return 0.0
    ideal = 1.2
    distance = ideal - 0.5 if value <= ideal else 3.0 - ideal
    return round(_clamp_score((1.0 - abs(value - ideal) / distance) * 100.0), 4)


def _prepare_frame(frame: pd.DataFrame, as_of_date: object | None) -> pd.DataFrame:
    if not isinstance(frame, pd.DataFrame) or "date" not in frame or "close" not in frame:
        return pd.DataFrame(columns=["close", "volume"], index=pd.DatetimeIndex([]))
    prepared = frame.copy()
    prepared["date"] = pd.to_datetime(prepared["date"], errors="coerce")
    prepared["close"] = pd.to_numeric(prepared["close"], errors="coerce").abs()
    if "volume" in prepared:
        prepared["volume"] = pd.to_numeric(prepared["volume"], errors="coerce").abs()
    else:
        prepared["volume"] = np.nan
    prepared = prepared.dropna(subset=["date"])
    prepared.loc[prepared["close"] <= 0, "close"] = np.nan
    if as_of_date is not None:
        cutoff = pd.to_datetime(as_of_date, errors="coerce")
        if not pd.isna(cutoff):
            prepared = prepared[prepared["date"] <= cutoff]
    prepared = prepared.sort_values("date").drop_duplicates("date", keep="last")
    return prepared.set_index("date")[["close", "volume"]]


def _assignment(
    code: str,
    meta_map: Mapping[str, Any],
    assignments: Mapping[str, Any] | None,
) -> tuple[str, str]:
    explicit = (assignments or {}).get(code)
    if isinstance(explicit, (tuple, list)) and len(explicit) >= 2:
        key, label = explicit[0], explicit[1]
        return str(key or "unclassified"), str(label or key or "미분류")
    if explicit is not None:
        key = getattr(explicit, "rs_industry_key", None) or getattr(explicit, "key", None)
        label = getattr(explicit, "rs_industry_label", None) or getattr(explicit, "label", None)
        if key:
            return str(key), str(label or key)
    meta = meta_map.get(code)
    industry = str(getattr(meta, "industry", "") or "").strip()
    return (industry or "unclassified", industry or "미분류")


def _name(code: str, meta_map: Mapping[str, Any], names: Mapping[str, str] | None) -> str:
    if names and str(names.get(code) or "").strip():
        return str(names[code]).strip()
    meta_name = str(getattr(meta_map.get(code), "name", "") or "").strip()
    return meta_name or code


def _window_sum_percent(series: pd.Series, window: int, ratio: float) -> float | None:
    values = series.tail(window)
    if len(values) < window or int(values.notna().sum()) < math.ceil(window * ratio):
        return None
    return _rounded(float(values.sum(skipna=True) * 100.0))


def _window_compound_percent(series: pd.Series, window: int, ratio: float) -> float | None:
    """Return a compounded return percentage for a complete PIT window.

    Industry flow is based on the daily median return series, so compounding
    that series keeps the displayed aggregate consistent with the same
    industry-adjustment benchmark used by the lead/lag calculation.  Missing
    observations use the existing 95% observation contract and never get
    silently filled with future data.
    """
    values = series.tail(window)
    if len(values) < window or int(values.notna().sum()) < math.ceil(window * ratio):
        return None
    observed = values.dropna().to_numpy(dtype=float, copy=False)
    if observed.size == 0 or not np.isfinite(observed).all():
        return None
    compounded = float(np.prod(1.0 + observed) - 1.0)
    return _rounded(compounded * 100.0)


def _relative_volume_ratio(
    volume: pd.Series,
    *,
    short_window: int,
    base_window: int,
    observation_ratio: float,
) -> float | None:
    base = volume.tail(base_window)
    short = volume.tail(short_window)
    if len(base) < base_window or len(short) < short_window:
        return None
    if int(base.notna().sum()) < math.ceil(base_window * observation_ratio):
        return None
    if int(short.notna().sum()) < math.ceil(short_window * observation_ratio):
        return None
    denominator = _finite(base.mean(skipna=True))
    numerator = _finite(short.mean(skipna=True))
    if denominator is None or numerator is None or denominator <= 0:
        return None
    return _rounded(numerator / denominator)


def _correlation(
    leader: pd.Series,
    follower: pd.Series,
    *,
    lag: int,
    lookback: int,
) -> tuple[float | None, int]:
    leader_values = leader.to_numpy(dtype=float, copy=False)
    follower_values = follower.to_numpy(dtype=float, copy=False)
    if lag:
        leader_values = leader_values[:-lag]
        follower_values = follower_values[lag:]
    valid = np.isfinite(leader_values) & np.isfinite(follower_values)
    leader_values = leader_values[valid][-lookback:]
    follower_values = follower_values[valid][-lookback:]
    count = int(leader_values.size)
    if count < 8:
        return None, count
    if float(np.std(leader_values)) == 0 or float(np.std(follower_values)) == 0:
        return None, count
    return _rounded(float(np.corrcoef(leader_values, follower_values)[0, 1])), count


def _best_positive_lag(
    correlations: Mapping[int, float | None],
) -> tuple[int | None, float | None]:
    candidates = [
        (lag, value)
        for lag, raw in correlations.items()
        if (value := _finite(raw)) is not None and value > 0
    ]
    if not candidates:
        return None, None
    lag, value = max(candidates, key=lambda item: (item[1], -item[0]))
    return int(lag), _rounded(value)


def _spread_metrics(
    leader: pd.Series,
    follower: pd.Series,
    *,
    calendar_end: pd.Timestamp,
    return_window: int,
    history_count: int,
) -> tuple[float | None, float | None]:
    if leader.empty or leader.index[-1] != calendar_end:
        return None, None
    leader_values = leader.to_numpy(dtype=float, copy=False)
    follower_values = follower.to_numpy(dtype=float, copy=False)
    if leader_values.size < return_window or follower_values.size != leader_values.size:
        return None, None
    kernel = np.ones(return_window, dtype=float)
    leader_valid = np.convolve(np.isfinite(leader_values).astype(float), kernel, mode="valid") == return_window
    follower_valid = np.convolve(np.isfinite(follower_values).astype(float), kernel, mode="valid") == return_window
    leader_sum = np.convolve(np.nan_to_num(leader_values, nan=0.0), kernel, mode="valid")
    follower_sum = np.convolve(np.nan_to_num(follower_values, nan=0.0), kernel, mode="valid")
    spreads = (leader_sum - follower_sum) * 100.0
    valid_spreads = spreads[leader_valid & follower_valid]
    if valid_spreads.size < history_count + 1 or not (leader_valid[-1] and follower_valid[-1]):
        return None, None
    current = float(valid_spreads[-1])
    history = valid_spreads[-(history_count + 1):-1]
    if history.size != history_count:
        return _rounded(current), None
    deviation = float(np.std(history, ddof=0))
    if not math.isfinite(deviation) or deviation <= 0:
        return _rounded(current), None
    return _rounded(current), _rounded((current - float(np.mean(history))) / deviation)


def _short_term_response_delta(series: pd.Series, calendar_end: pd.Timestamp) -> float | None:
    recent = series.tail(4)
    if len(recent) < 4 or recent.isna().any() or recent.index[-1] != calendar_end:
        return None
    return _rounded((float(recent.iloc[-1]) - float(recent.iloc[:-1].mean())) * 100.0)


def _leader_event_positions(
    leader: _MemberData,
    *,
    config: RsLeadLagConfig,
) -> tuple[int, ...]:
    returns = leader.adjusted_return.to_numpy(dtype=float, copy=False)
    volumes = leader.volume.to_numpy(dtype=float, copy=False)
    start = max(config.event_volume_lookback, len(returns) - config.correlation_lookback)
    positions: list[int] = []
    for position in range(start, len(returns)):
        prior = volumes[position - config.event_volume_lookback:position]
        if not np.isfinite(returns[position]) or not np.isfinite(volumes[position]) or not np.isfinite(prior).all():
            continue
        prior_mean = float(np.mean(prior))
        if prior_mean <= 0:
            continue
        if (
            returns[position] >= config.event_return_threshold
            and volumes[position] / prior_mean >= config.event_volume_ratio_minimum
        ):
            positions.append(position)
    return tuple(positions)


def _event_cars(
    follower: _MemberData,
    *,
    event_positions: tuple[int, ...],
    config: RsLeadLagConfig,
) -> tuple[float, ...]:
    follower_returns = follower.adjusted_return.to_numpy(dtype=float, copy=False)
    cars: list[float] = []
    for position in event_positions:
        response = follower_returns[position + 1:position + 1 + config.event_car_sessions]
        if response.size != config.event_car_sessions or not np.isfinite(response).all():
            continue
        cars.append(float(np.sum(response) * 100.0))
    return tuple(round(value, 6) for value in cars)


def classify_pair_status(
    *,
    sample_sufficient: bool,
    historical_criteria_met: bool,
    stable: bool,
    spread_zscore: float | None,
    short_term_response_delta: float | None,
) -> RsLeadLagPairStatus:
    if not sample_sufficient:
        return "insufficient_sample"
    if not historical_criteria_met:
        return "relationship_unconfirmed"
    if not stable:
        return "relationship_departed"
    if (_finite(spread_zscore) or 0.0) > 0:
        if (_finite(short_term_response_delta) or 0.0) > 0:
            return "reaction_start"
        return "waiting"
    return "caught_up"


def _raw_pair(
    industry: str,
    leader: _MemberData,
    follower: _MemberData,
    *,
    calendar_end: pd.Timestamp,
    leader_event_positions: tuple[int, ...],
    config: RsLeadLagConfig,
) -> _RawPair:
    lag_correlations: dict[int, float | None] = {}
    lag_sample_counts: dict[int, int] = {}
    reverse_correlations: dict[int, float | None] = {}
    for lag in config.lag_sessions:
        correlation, count = _correlation(
            leader.adjusted_return,
            follower.adjusted_return,
            lag=lag,
            lookback=config.correlation_lookback,
        )
        reverse, _ = _correlation(
            follower.adjusted_return,
            leader.adjusted_return,
            lag=lag,
            lookback=config.correlation_lookback,
        )
        lag_correlations[lag] = correlation
        lag_sample_counts[lag] = count
        reverse_correlations[lag] = reverse

    optimal_lag, lag_correlation = _best_positive_lag(lag_correlations)
    sample_count = lag_sample_counts.get(optimal_lag, 0) if optimal_lag is not None else max(lag_sample_counts.values(), default=0)
    reverse_values = [value for value in reverse_correlations.values() if _finite(value) is not None]
    reverse_max = max(reverse_values) if reverse_values else None
    direction_asymmetry = (
        _rounded(lag_correlation - reverse_max)
        if lag_correlation is not None and reverse_max is not None
        else None
    )
    same_day, _ = _correlation(
        leader.adjusted_return,
        follower.adjusted_return,
        lag=0,
        lookback=config.correlation_lookback,
    )
    correlation_60 = None
    if optimal_lag is not None:
        correlation_60, _ = _correlation(
            leader.adjusted_return,
            follower.adjusted_return,
            lag=optimal_lag,
            lookback=config.stability_lookback,
        )
    correlation_120 = lag_correlation
    stability_score = (
        float((int((_finite(correlation_60) or 0.0) > 0) + int((_finite(correlation_120) or 0.0) > 0)) * 50)
        if optimal_lag is not None
        else 0.0
    )

    cars = _event_cars(follower, event_positions=leader_event_positions, config=config)
    mean_car = _rounded(float(np.mean(cars))) if cars else None
    positive_car_ratio = _rounded(sum(value > 0 for value in cars) / len(cars)) if cars else None
    spread, spread_zscore = _spread_metrics(
        leader.adjusted_return,
        follower.adjusted_return,
        calendar_end=calendar_end,
        return_window=config.spread_return_window,
        history_count=config.spread_history_count,
    )
    short_delta = _short_term_response_delta(follower.adjusted_return, calendar_end)
    minimum_pair_count = math.ceil(config.correlation_lookback * config.minimum_observation_ratio)
    sample_sufficient = (
        leader.eligible
        and follower.eligible
        and sample_count >= minimum_pair_count
        and len(cars) >= config.minimum_event_count
    )
    historical_criteria_met = (
        sample_sufficient
        and lag_correlation is not None
        and lag_correlation >= config.minimum_lag_correlation
        and direction_asymmetry is not None
        and direction_asymmetry >= config.minimum_direction_asymmetry
        and mean_car is not None
        and mean_car > 0
        and positive_car_ratio is not None
        and positive_car_ratio >= config.minimum_positive_car_ratio
    )
    stable = (
        historical_criteria_met
        and correlation_60 is not None
        and correlation_60 > 0
        and correlation_120 is not None
        and correlation_120 > 0
    )
    return _RawPair(
        industry=industry,
        leader_code=leader.code,
        leader_name=leader.name,
        follower_code=follower.code,
        follower_name=follower.name,
        optimal_lag=optimal_lag,
        lag_correlation=lag_correlation,
        reverse_lag_correlation=_rounded(reverse_max),
        same_day_correlation=same_day,
        direction_asymmetry=direction_asymmetry,
        mean_car_3d=mean_car,
        positive_car_ratio=positive_car_ratio,
        valid_event_count=len(cars),
        sample_count=sample_count,
        spread_20d=spread,
        spread_zscore=spread_zscore,
        follower_volume_ratio_5_20=follower.volume_ratio_5_20,
        stability_score=stability_score,
        short_term_response_delta=short_delta,
        lag_correlations=lag_correlations,
        reverse_lag_correlations=reverse_correlations,
        correlation_60=correlation_60,
        correlation_120=correlation_120,
        event_cars_3d=cars,
        sample_sufficient=sample_sufficient,
        historical_criteria_met=historical_criteria_met,
        stable=bool(stable),
    )


def _score_pairs(raw_pairs: list[_RawPair]) -> list[RsLeadLagPair]:
    eligible = {
        (pair.leader_code, pair.follower_code): pair
        for pair in raw_pairs
        if pair.sample_sufficient
    }
    correlation_scores = _percentile_scores({key: pair.lag_correlation for key, pair in eligible.items()})
    asymmetry_scores = _percentile_scores({key: pair.direction_asymmetry for key, pair in eligible.items()})
    car_scores = _percentile_scores({key: pair.mean_car_3d for key, pair in eligible.items()})
    positive_car_scores = _percentile_scores({key: pair.positive_car_ratio for key, pair in eligible.items()})
    spread_scores = _positive_percentile_scores({key: pair.spread_zscore for key, pair in eligible.items()})
    response_scores = _positive_percentile_scores(
        {key: pair.short_term_response_delta for key, pair in eligible.items()}
    )

    scored: list[RsLeadLagPair] = []
    for raw in raw_pairs:
        key = (raw.leader_code, raw.follower_code)
        if not raw.sample_sufficient:
            components = {
                "lag_correlation_score": None,
                "direction_asymmetry_score": None,
                "mean_car_3d_score": None,
                "positive_car_ratio_score": None,
                "stability_score": None,
                "positive_spread_opportunity_score": None,
                "volume_confirmation_score": None,
                "short_response_turn_score": None,
            }
        else:
            components = {
                "lag_correlation_score": correlation_scores.get(key),
                "direction_asymmetry_score": asymmetry_scores.get(key),
                "mean_car_3d_score": car_scores.get(key),
                "positive_car_ratio_score": positive_car_scores.get(key),
                "stability_score": raw.stability_score,
                "positive_spread_opportunity_score": spread_scores.get(key),
                "volume_confirmation_score": _volume_confirmation_score(raw.follower_volume_ratio_5_20),
                "short_response_turn_score": response_scores.get(key),
            }
        historical_score = (
            _weighted_score(components, DEFAULT_RS_LEAD_LAG_WEIGHTS["historical_relation"])
            if raw.historical_criteria_met
            else None
        )
        current_score = (
            _weighted_score(components, DEFAULT_RS_LEAD_LAG_WEIGHTS["current_response"])
            if raw.historical_criteria_met
            else None
        )
        follower_score = (
            _weighted_score(
                {
                    "historical_relation_score": historical_score,
                    "current_response_score": current_score,
                },
                DEFAULT_RS_LEAD_LAG_WEIGHTS["follower"],
            )
            if raw.historical_criteria_met
            else None
        )
        status = classify_pair_status(
            sample_sufficient=raw.sample_sufficient,
            historical_criteria_met=raw.historical_criteria_met,
            stable=raw.stable,
            spread_zscore=raw.spread_zscore,
            short_term_response_delta=raw.short_term_response_delta,
        )
        scored.append(
            RsLeadLagPair(
                industry=raw.industry,
                leader_code=raw.leader_code,
                leader_name=raw.leader_name,
                follower_code=raw.follower_code,
                follower_name=raw.follower_name,
                optimal_lag=raw.optimal_lag,
                lag_correlation=raw.lag_correlation,
                reverse_lag_correlation=raw.reverse_lag_correlation,
                same_day_correlation=raw.same_day_correlation,
                direction_asymmetry=raw.direction_asymmetry,
                mean_car_3d=raw.mean_car_3d,
                positive_car_ratio=raw.positive_car_ratio,
                valid_event_count=raw.valid_event_count,
                sample_count=raw.sample_count,
                spread_20d=raw.spread_20d,
                spread_zscore=raw.spread_zscore,
                follower_volume_ratio_5_20=raw.follower_volume_ratio_5_20,
                stability_score=raw.stability_score,
                short_term_response_delta=raw.short_term_response_delta,
                historical_relation_score=historical_score,
                current_response_score=current_score,
                follower_score=follower_score,
                relation_confirmed=raw.stable,
                status=status,
                components=components,
                lag_correlations=raw.lag_correlations,
                reverse_lag_correlations=raw.reverse_lag_correlations,
                correlation_60=raw.correlation_60,
                correlation_120=raw.correlation_120,
                event_cars_3d=raw.event_cars_3d,
            )
        )
    return scored


def _score_leaders(
    industry: str,
    members: list[_MemberData],
    pairs: list[RsLeadLagPair],
) -> list[RsLeadLagLeader]:
    member_by_code = {member.code: member for member in members}
    eligible_members = [member for member in members if member.eligible]
    return_20_scores = _percentile_scores(
        {member.code: member.adjusted_return_20d for member in eligible_members}
    )
    return_60_scores = _percentile_scores(
        {member.code: member.adjusted_return_60d for member in eligible_members}
    )
    confirmed_by_leader = {
        code: [pair for pair in pairs if pair.leader_code == code and pair.relation_confirmed]
        for code in member_by_code
    }
    historical_by_leader = {
        code: [
            pair
            for pair in pairs
            if pair.leader_code == code and pair.historical_relation_score is not None
        ]
        for code in member_by_code
    }
    eligible_follower_count = max(0, len(eligible_members) - 1)
    coverage = {
        code: (
            len(confirmed_by_leader[code]) / eligible_follower_count * 100.0
            if eligible_follower_count
            else 0.0
        )
        for code in member_by_code
    }

    def mean_metric(code: str, field: str) -> float | None:
        values = [
            value
            for pair in confirmed_by_leader[code]
            if (value := _finite(getattr(pair, field))) is not None
        ]
        return float(np.mean(values)) if values else None

    mean_lag = {code: mean_metric(code, "lag_correlation") for code in member_by_code}
    mean_asymmetry = {code: mean_metric(code, "direction_asymmetry") for code in member_by_code}
    mean_car = {code: mean_metric(code, "mean_car_3d") for code in member_by_code}
    mean_lag_scores = _percentile_scores(mean_lag)
    mean_asymmetry_scores = _percentile_scores(mean_asymmetry)
    mean_car_scores = _percentile_scores(mean_car)

    leaders: list[RsLeadLagLeader] = []
    for code in sorted(member_by_code):
        member = member_by_code[code]
        if not member.eligible:
            components = {
                "return_20d_rank_score": None,
                "return_60d_rank_score": None,
                "volume_confirmation_score": None,
                "relationship_coverage_score": None,
                "lag_correlation_score": None,
                "direction_asymmetry_score": None,
                "mean_car_3d_score": None,
                "stability_score": None,
            }
            current_strength = historical_lead = leader_score = None
        else:
            historical_pairs = historical_by_leader[code]
            stability = (
                float(np.mean([pair.stability_score or 0.0 for pair in historical_pairs]))
                if historical_pairs
                else 0.0
            )
            components = {
                "return_20d_rank_score": return_20_scores.get(code),
                "return_60d_rank_score": return_60_scores.get(code),
                "volume_confirmation_score": _volume_confirmation_score(member.volume_ratio_5_20),
                "relationship_coverage_score": round(coverage[code], 4),
                "lag_correlation_score": mean_lag_scores.get(code) or 0.0,
                "direction_asymmetry_score": mean_asymmetry_scores.get(code) or 0.0,
                "mean_car_3d_score": mean_car_scores.get(code) or 0.0,
                "stability_score": round(stability, 4),
            }
            current_strength = _weighted_score(
                components,
                DEFAULT_RS_LEAD_LAG_WEIGHTS["current_strength"],
            )
            historical_lead = _weighted_score(
                components,
                DEFAULT_RS_LEAD_LAG_WEIGHTS["historical_lead"],
            )
            leader_score = _weighted_score(
                {
                    "current_strength_score": current_strength,
                    "historical_lead_score": historical_lead,
                },
                DEFAULT_RS_LEAD_LAG_WEIGHTS["leader"],
            )
        leaders.append(
            RsLeadLagLeader(
                code=code,
                name=member.name,
                industry=industry,
                current_strength_score=current_strength,
                historical_lead_score=historical_lead,
                leader_score=leader_score,
                confirmed_follower_count=len(confirmed_by_leader[code]),
                coverage_pct=round(coverage[code], 4),
                volume_ratio_5_20=member.volume_ratio_5_20,
                adjusted_return_20d=member.adjusted_return_20d,
                adjusted_return_60d=member.adjusted_return_60d,
                components=components,
                is_valid=bool(confirmed_by_leader[code]),
            )
        )
    return leaders


def _pair_sort_key(pair: RsLeadLagPair) -> tuple[float, float, float, str]:
    return (
        1.0 if pair.relation_confirmed else 0.0,
        _finite(pair.follower_score) or -1.0,
        _finite(pair.lag_correlation) or -1.0,
        pair.leader_code,
    )


def _follower_rows(
    members: list[_MemberData],
    selected_leaders: list[RsLeadLagLeader],
    pairs: list[RsLeadLagPair],
) -> tuple[RsLeadLagFollowerRow, ...]:
    selected_codes = {leader.code for leader in selected_leaders}
    rows: list[RsLeadLagFollowerRow] = []
    for member in sorted(members, key=lambda item: item.code):
        if member.code in selected_codes:
            continue
        candidates = sorted(
            (
                pair
                for pair in pairs
                if pair.leader_code in selected_codes and pair.follower_code == member.code
            ),
            key=_pair_sort_key,
            reverse=True,
        )
        if not candidates:
            rows.append(
                RsLeadLagFollowerRow(
                    code=member.code,
                    name=member.name,
                    primary_leader_code=None,
                    primary_leader_name=None,
                    follower_score=None,
                    optimal_lag=None,
                    relationship_strength=None,
                    status="insufficient_sample" if not member.eligible else "relationship_unconfirmed",
                    adjusted_return_20d=member.adjusted_return_20d,
                    adjusted_return_60d=member.adjusted_return_60d,
                    volume_ratio_5_20=member.volume_ratio_5_20,
                )
            )
            continue
        primary, *alternatives = candidates
        rows.append(
            RsLeadLagFollowerRow(
                code=member.code,
                name=member.name,
                primary_leader_code=primary.leader_code,
                primary_leader_name=primary.leader_name,
                follower_score=primary.follower_score,
                optimal_lag=primary.optimal_lag,
                relationship_strength=primary.historical_relation_score,
                status=primary.status,
                alternative_leader_codes=tuple(pair.leader_code for pair in alternatives),
                adjusted_return_20d=member.adjusted_return_20d,
                adjusted_return_60d=member.adjusted_return_60d,
                volume_ratio_5_20=member.volume_ratio_5_20,
            )
        )
    return tuple(rows)


def _industry_flow_metrics(
    returns: pd.DataFrame,
    industry_median: pd.Series,
    members: list[_MemberData],
    *,
    config: RsLeadLagConfig,
) -> tuple[float | None, float | None, float | None]:
    """Build the aggregate industry-flow observations for the read-only API.

    The aggregate return is the compounded daily median return of the
    industry members.  Breadth is the percentage of eligible members whose
    own compounded 20-session return is positive.  Both values are derived
    only from the already PIT-trimmed calendar and use the same observation
    threshold as the rest of this model.
    """
    eligible_codes = [member.code for member in members if member.eligible]
    if not eligible_codes:
        return None, None, None

    industry_return_20d = _window_compound_percent(
        industry_median,
        20,
        config.minimum_observation_ratio,
    )
    industry_return_60d = _window_compound_percent(
        industry_median,
        60,
        config.minimum_observation_ratio,
    )
    member_returns_20d = [
        _window_compound_percent(
            returns[code],
            20,
            config.minimum_observation_ratio,
        )
        for code in eligible_codes
    ]
    observed_returns = [value for value in member_returns_20d if value is not None]
    breadth = (
        round(sum(value > 0 for value in observed_returns) / len(observed_returns) * 100.0, 4)
        if observed_returns
        else None
    )
    return industry_return_20d, industry_return_60d, breadth


def rs_lead_lag_formula_fingerprint(config: RsLeadLagConfig | None = None) -> str:
    resolved = config or RsLeadLagConfig()
    payload = {
        "analysis_model_version": INDUSTRY_LEAD_LAG_MODEL_VERSION,
        "config": asdict(resolved),
        "weights": DEFAULT_RS_LEAD_LAG_WEIGHTS,
        "contracts": {
            "industry_adjustment": "daily_return_minus_industry_median",
            "industry_return": "compounded_daily_industry_median_return",
            "industry_momentum": "industry_return_20d_rank_50_industry_return_60d_rank_30_breadth_20",
            "event_volume": "same_day_volume_over_prior_20_session_mean",
            "spread": "current_excluded_prior_120_population_zscore",
            "tie_break": "shortest_lag",
            "same_day_correlation_scored": False,
        },
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _validate_config(config: RsLeadLagConfig) -> None:
    if config.minimum_trading_days < 2:
        raise ValueError("minimum_trading_days must be at least two")
    if not 0 < config.minimum_observation_ratio <= 1:
        raise ValueError("minimum_observation_ratio must be in (0, 1]")
    if not config.lag_sessions or any(lag <= 0 for lag in config.lag_sessions):
        raise ValueError("lag_sessions must contain positive sessions")
    if config.maximum_leaders < 1:
        raise ValueError("maximum_leaders must be positive")


def compute_industry_lead_lag(
    price_map: Mapping[str, pd.DataFrame],
    meta_map: Mapping[str, Any] | None = None,
    *,
    names: Mapping[str, str] | None = None,
    assignments: Mapping[str, Any] | None = None,
    as_of_date: object | None = None,
    config: RsLeadLagConfig | None = None,
) -> RsLeadLagAnalysisResult:
    """Calculate deterministic, point-in-time lead/lag evidence by industry."""
    resolved = config or RsLeadLagConfig()
    _validate_config(resolved)
    metadata = meta_map or {}
    prepared = {
        str(code): _prepare_frame(frame, as_of_date)
        for code, frame in price_map.items()
    }
    latest_dates = [frame.index.max() for frame in prepared.values() if not frame.empty]
    if as_of_date is not None and not pd.isna(pd.to_datetime(as_of_date, errors="coerce")):
        resolved_as_of = pd.to_datetime(as_of_date).date().isoformat()
    elif latest_dates:
        resolved_as_of = max(latest_dates).date().isoformat()
    else:
        resolved_as_of = ""

    grouped: dict[str, list[str]] = {}
    labels: dict[str, str] = {}
    for code in sorted(prepared):
        key, label = _assignment(code, metadata, assignments)
        grouped.setdefault(key, []).append(code)
        labels[key] = label

    all_summaries: list[RsLeadLagIndustrySummary] = []
    all_leaders: list[RsLeadLagLeader] = []
    all_pairs: list[RsLeadLagPair] = []
    details: list[RsLeadLagIndustryAnalysis] = []
    for industry_key in sorted(grouped):
        codes = grouped[industry_key]
        industry_label = labels[industry_key]
        dates = sorted({date for code in codes for date in prepared[code].index})
        calendar = pd.DatetimeIndex(dates[-resolved.minimum_trading_days:])
        denominator = len(calendar)
        closes = pd.DataFrame(
            {code: prepared[code]["close"].reindex(calendar) for code in codes},
            index=calendar,
        )
        volumes = pd.DataFrame(
            {code: prepared[code]["volume"].reindex(calendar) for code in codes},
            index=calendar,
        )
        returns = closes.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
        industry_median = returns.median(axis=1, skipna=True)
        adjusted = returns.subtract(industry_median, axis=0)
        members: list[_MemberData] = []
        for code in codes:
            observation_ratio = (
                float(closes[code].notna().sum() / denominator) if denominator else 0.0
            )
            positive_volume = volumes[code].where(volumes[code] > 0)
            volume_ratio = (
                float(positive_volume.notna().sum() / denominator) if denominator else 0.0
            )
            eligible = (
                denominator >= resolved.minimum_trading_days
                and observation_ratio >= resolved.minimum_observation_ratio
                and volume_ratio >= resolved.minimum_observation_ratio
            )
            members.append(
                _MemberData(
                    code=code,
                    name=_name(code, metadata, names),
                    close=closes[code],
                    volume=positive_volume,
                    adjusted_return=adjusted[code],
                    eligible=eligible,
                    observation_ratio=observation_ratio,
                    volume_observation_ratio=volume_ratio,
                    adjusted_return_20d=_window_sum_percent(
                        adjusted[code], resolved.spread_return_window, resolved.minimum_observation_ratio
                    ),
                    adjusted_return_60d=_window_sum_percent(
                        adjusted[code], resolved.stability_lookback, resolved.minimum_observation_ratio
                    ),
                    volume_ratio_5_20=_relative_volume_ratio(
                        positive_volume,
                        short_window=resolved.volume_short_window,
                        base_window=resolved.volume_base_window,
                        observation_ratio=resolved.minimum_observation_ratio,
                    ),
                )
            )
        event_positions_by_leader = {
            member.code: _leader_event_positions(member, config=resolved)
            for member in members
        }
        raw_pairs = [
            _raw_pair(
                industry_label,
                leader,
                follower,
                calendar_end=calendar[-1] if len(calendar) else pd.Timestamp.min,
                leader_event_positions=event_positions_by_leader[leader.code],
                config=resolved,
            )
            for leader in members
            for follower in members
            if leader.code != follower.code
        ]
        pairs = _score_pairs(raw_pairs)
        leaders = _score_leaders(industry_label, members, pairs)
        selected = sorted(
            (leader for leader in leaders if leader.is_valid),
            key=lambda leader: (
                -(_finite(leader.leader_score) or 0.0),
                -(_finite(leader.current_strength_score) or 0.0),
                leader.code,
            ),
        )[:resolved.maximum_leaders]
        followers = _follower_rows(members, selected, pairs)
        confirmed_follower_codes = {
            pair.follower_code
            for pair in pairs
            if pair.leader_code in {leader.code for leader in selected} and pair.relation_confirmed
        }
        (
            industry_return_20d,
            industry_return_60d,
            breadth_positive_20d,
        ) = _industry_flow_metrics(
            returns,
            industry_median,
            members,
            config=resolved,
        )
        summary = RsLeadLagIndustrySummary(
            industry_key=industry_key,
            industry_label=industry_label,
            member_count=len(members),
            eligible_member_count=sum(member.eligible for member in members),
            leaders=tuple(selected),
            confirmed_follower_count=len(confirmed_follower_codes),
            industry_return_20d_pct=industry_return_20d,
            industry_return_60d_pct=industry_return_60d,
            breadth_positive_20d_pct=breadth_positive_20d,
        )
        detail = RsLeadLagIndustryAnalysis(
            industry_key=industry_key,
            industry_label=industry_label,
            members=tuple(member.code for member in members),
            leader_candidates=tuple(leaders),
            leaders=tuple(selected),
            followers=followers,
            pairs=tuple(pairs),
            industry_return_20d_pct=industry_return_20d,
            industry_return_60d_pct=industry_return_60d,
            breadth_positive_20d_pct=breadth_positive_20d,
        )
        all_summaries.append(summary)
        all_leaders.extend(leaders)
        all_pairs.extend(pairs)
        details.append(detail)

    # Industry momentum ranks are cross-industry values.  Build these only
    # after every PIT-trimmed industry has been evaluated so that one industry
    # cannot influence its own rank through a partial, future-looking sample.
    momentum_20_scores = _percentile_scores(
        {
            summary.industry_key: summary.industry_return_20d_pct
            for summary in all_summaries
        }
    )
    momentum_60_scores = _percentile_scores(
        {
            summary.industry_key: summary.industry_return_60d_pct
            for summary in all_summaries
        }
    )
    updated_summaries: list[RsLeadLagIndustrySummary] = []
    updated_details: list[RsLeadLagIndustryAnalysis] = []
    for summary, detail in zip(all_summaries, details):
        rank_20 = momentum_20_scores.get(summary.industry_key)
        rank_60 = momentum_60_scores.get(summary.industry_key)
        momentum_score = None
        if (
            rank_20 is not None
            and rank_60 is not None
            and summary.breadth_positive_20d_pct is not None
        ):
            # Fixed v1 formula: 20-session industry-return rank 50%,
            # 60-session rank 30%, and positive breadth 20%.
            momentum_score = _rounded(
                _clamp_score(
                    float(rank_20) * 0.50
                    + float(rank_60) * 0.30
                    + float(summary.breadth_positive_20d_pct) * 0.20
                ),
                2,
            )
        updated_summaries.append(
            replace(summary, industry_momentum_score=momentum_score)
        )
        updated_details.append(
            replace(detail, industry_momentum_score=momentum_score)
        )
    all_summaries = updated_summaries
    details = updated_details

    ready = any(summary.eligible_member_count >= 2 for summary in all_summaries)
    return RsLeadLagAnalysisResult(
        analysis_model_version=INDUSTRY_LEAD_LAG_MODEL_VERSION,
        as_of_date=resolved_as_of,
        formula_fingerprint=rs_lead_lag_formula_fingerprint(resolved),
        status="ready" if ready else "insufficient_data",
        industries=tuple(all_summaries),
        leaders=tuple(all_leaders),
        pairs=tuple(all_pairs),
        industry_details=tuple(details),
    )
