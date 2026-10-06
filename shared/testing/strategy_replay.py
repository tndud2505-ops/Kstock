from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

import pandas as pd

from domains.recommendation.scoring_logic_domain import (
    compute_quality_score,
    compute_total_score,
)
from domains.recommendation.trade_plan_logic_domain import build_trade_plan
from domains.scan.analysis_logic_domain import analyze_collected
from domains.scan.signal_logic_domain import (
    compute_bearish_score,
    compute_breakdown_score,
    compute_bullish_score,
    decide_signal_state,
)
from shared.models import CollectedSymbolData, MainRowData, RecommendationWeights, SymbolMeta
from shared.analysis.chart_factors import compute_chart_factor_batch, SCORE_MODEL_VERSION, factor_metadata
from .strategy_fixture_utils import load_fixture_df, normalize_daily_df


@dataclass(frozen=True)
class ReplayRow:
    date: str
    close: float
    signal_state: str
    pattern_name: str
    trade_setup: str
    trade_side: str
    execution_status: str
    total_score: float | None
    pattern_score: float
    bullish_score: float
    bearish_score: float
    breakdown_score: float
    rs_score: float | None = None
    rs_gap: float | None = None
    similarity: float | None = None
    quality_score: float | None = None
    lead_lag_score: float | None = None
    lead_lag_status: str | None = None
    chart_type_score: float | None = None
    trend_structure_score: float | None = None
    score_model_version: str | None = None
    chart_factor_evidence: dict = field(default_factory=dict)
    gap20: float | None = None
    gap60: float | None = None
    slope20: float | None = None
    slope60: float | None = None
    ma20_slope: float | None = None
    ma60_slope: float | None = None
    pullback20: float | None = None
    rebound20: float | None = None
    atr: float | None = None
    vol_ratio: float | None = None
    entry_min: float | None = None
    entry_max: float | None = None
    stop_loss: float | None = None
    target_1: float | None = None
    target_2: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None


@dataclass(frozen=True)
class ReplayResult:
    code: str
    name: str
    rows: list[ReplayRow] = field(default_factory=list)


def _build_main_row(
    *,
    code: str,
    name: str,
    group_key: str,
    rs_score: float,
    rs_gap: float | None,
    similarity: float | None,
    analysis,
) -> MainRowData:
    feature = dict(analysis.feature_dict or {})
    daily_df = getattr(analysis, "daily_df", None)
    bullish_score = compute_bullish_score(feature, analysis.ma_status, analysis.pattern_score)
    bearish_score = compute_bearish_score(feature, analysis.ma_status)
    breakdown_score = compute_breakdown_score(feature, daily_df)
    signal_state = decide_signal_state(bullish_score, bearish_score, breakdown_score)

    return MainRowData(
        code=code,
        name=name,
        group_key=group_key,
        signal_state=signal_state,
        ma_status=analysis.ma_status,
        pattern_name=analysis.pattern_name,
        pattern_score=analysis.pattern_score,
        bullish_score=bullish_score,
        bearish_score=bearish_score,
        breakdown_score=breakdown_score,
        rs_score=rs_score,
        rs_gap=rs_gap,
        similarity=similarity,
        ma5=feature.get("ma5"),
        ma20=feature.get("ma20"),
        ma60=feature.get("ma60"),
        ma120=feature.get("ma120"),
        gap5=feature.get("gap_ma5_pct"),
        gap20=feature.get("gap_ma20_pct"),
        gap60=feature.get("gap_ma60_pct"),
        atr=feature.get("atr_pct"),
        slope5=feature.get("slope_ma5_pct"),
        slope20=feature.get("slope_ma20_pct"),
        slope60=feature.get("slope_ma60_pct"),
        ma20_slope=feature.get("ma20_slope_pct"),
        ma60_slope=feature.get("ma60_slope_pct"),
        pullback20=feature.get("pullback_from_20d_high_pct"),
        rebound20=feature.get("rebound_from_20d_low_pct"),
        recent_high_20=feature.get("recent_high_20"),
        recent_high_60=feature.get("recent_high_60"),
        recent_high_120=feature.get("recent_high_120"),
        vol_ratio=feature.get("vol_ratio_5_20"),
        box_upper=feature.get("box_upper"),
        box_lower=feature.get("box_lower"),
        box_width_pct=feature.get("box_width_pct"),
        breakout_proximity_pct=feature.get("breakout_proximity_pct"),
        days_since_bullish_alignment=feature.get("days_since_bullish_alignment"),
        days_since_ma5_cross_ma20=feature.get("days_since_ma5_cross_ma20"),
        days_since_ma20_cross_ma60=feature.get("days_since_ma20_cross_ma60"),
        days_since_ma5_cross_down_ma20=feature.get("days_since_ma5_cross_down_ma20"),
        days_since_ma20_cross_down_ma60=feature.get("days_since_ma20_cross_down_ma60"),
        days_since_price_cross_above_ma5=feature.get("days_since_price_cross_above_ma5"),
        days_since_price_cross_above_ma20=feature.get("days_since_price_cross_above_ma20"),
        days_since_price_cross_below_ma5=feature.get("days_since_price_cross_below_ma5"),
        days_since_price_cross_below_ma20=feature.get("days_since_price_cross_below_ma20"),
        recent_large_drop_pct_20d=feature.get("recent_large_drop_pct_20d"),
        recent_large_drop_pct_60d=feature.get("recent_large_drop_pct_60d"),
    )


def replay_strategy_fixture(
    *,
    fixture_path: str | Path,
    code: str,
    name: str,
    group_key: str,
    rs_score: float = 60.0,
    warmup_bars: int = 60,
) -> ReplayResult:
    df = load_fixture_df(fixture_path)
    return replay_dataframe(
        df=df,
        code=code,
        name=name,
        group_key=group_key,
        rs_score=rs_score,
        warmup_bars=warmup_bars,
    )


def replay_dataframe(
    *,
    df: pd.DataFrame,
    code: str,
    name: str,
    group_key: str,
    rs_score: float = 60.0,
    rs_scores_by_date: Mapping[str, float | None] | None = None,
    rs_statuses_by_date: Mapping[str, str | None] | None = None,
    rs_gaps_by_date: Mapping[str, float | None] | None = None,
    rs_similarities_by_date: Mapping[str, float | None] | None = None,
    warmup_bars: int = 60,
    target_sessions: set[str] | None = None,
) -> ReplayResult:
    normalized = normalize_daily_df(df)
    rows: list[ReplayRow] = []
    if len(normalized) <= warmup_bars:
        return ReplayResult(code=code, name=name, rows=rows)

    weights = RecommendationWeights()
    windows = {str(normalized["date"].iloc[i]): normalized.iloc[:i + 1]
               for i in range(max(20, warmup_bars), len(normalized))
               if target_sessions is None or str(normalized["date"].iloc[i]) in target_sessions}
    factors = compute_chart_factor_batch(windows, as_of={day: day for day in windows})
    for index in range(max(20, warmup_bars), len(normalized)):
        replay_date = str(normalized["date"].iloc[index])
        if target_sessions is not None and replay_date not in target_sessions:
            continue
        window = normalized.iloc[: index + 1].copy()
        if rs_scores_by_date is None:
            point_in_time_rs_score = float(rs_score)
        else:
            point_in_time_value = rs_scores_by_date.get(replay_date)
            point_in_time_rs_score = (
                float(point_in_time_value)
                if point_in_time_value is not None and pd.notna(point_in_time_value)
                else 0.0
            )
        point_in_time_lead_lag_status = None
        if rs_statuses_by_date is not None:
            status_value = rs_statuses_by_date.get(replay_date)
            point_in_time_lead_lag_status = (
                str(status_value).strip() if status_value else None
            )
        point_in_time_rs_gap = None
        if rs_gaps_by_date is not None:
            point_in_time_gap_value = rs_gaps_by_date.get(replay_date)
            point_in_time_rs_gap = (
                float(point_in_time_gap_value)
                if point_in_time_gap_value is not None and pd.notna(point_in_time_gap_value)
                else None
            )
        point_in_time_similarity = None
        if rs_similarities_by_date is not None:
            point_in_time_similarity_value = rs_similarities_by_date.get(replay_date)
            point_in_time_similarity = (
                float(point_in_time_similarity_value)
                if point_in_time_similarity_value is not None and pd.notna(point_in_time_similarity_value)
                else None
            )
        meta = SymbolMeta(code=code, name=name, group_key=group_key)
        collected = CollectedSymbolData(code=code, name=name, meta=meta, daily_df=window, ok=True)
        analysis = analyze_collected(collected)
        row = _build_main_row(
            code=code,
            name=name,
            group_key=group_key,
            rs_score=point_in_time_rs_score,
            rs_gap=point_in_time_rs_gap,
            similarity=point_in_time_similarity,
            analysis=analysis,
        )
        trade_plan = build_trade_plan(row)
        quality_score = compute_quality_score(
            atr=row.atr,
            gap20=row.gap20,
            gap60=row.gap60,
            vol_ratio=row.vol_ratio,
            similarity=row.similarity,
        )
        daily_factors = factors[replay_date]
        chart_type_score = daily_factors["chartScore"]
        trend_structure_score = daily_factors["trendScore"]
        total_score = compute_total_score(
            lead_lag_score=point_in_time_rs_score,
            chart_type_score=chart_type_score,
            trend_structure_score=trend_structure_score,
            quality_score=quality_score,
            weights=weights,
            lead_lag_status=point_in_time_lead_lag_status,
        )
        close_value = float(window["close"].iloc[-1])
        rows.append(
            ReplayRow(
                date=str(window["date"].iloc[-1]),
                close=close_value,
                open=float(window["open"].iloc[-1]) if not pd.isna(window["open"].iloc[-1]) else close_value,
                high=float(window["high"].iloc[-1]) if not pd.isna(window["high"].iloc[-1]) else close_value,
                low=float(window["low"].iloc[-1]) if not pd.isna(window["low"].iloc[-1]) else close_value,
                signal_state=row.signal_state,
                pattern_name=row.pattern_name,
                trade_setup=trade_plan.trade_setup,
                trade_side=trade_plan.trade_side,
                execution_status=trade_plan.execution_status,
                total_score=total_score,
                pattern_score=row.pattern_score,
                bullish_score=row.bullish_score,
                bearish_score=row.bearish_score,
                breakdown_score=row.breakdown_score,
                rs_score=point_in_time_rs_score,
                rs_gap=point_in_time_rs_gap,
                similarity=point_in_time_similarity,
                quality_score=quality_score,
                lead_lag_score=point_in_time_rs_score,
                lead_lag_status=point_in_time_lead_lag_status,
                chart_type_score=chart_type_score,
                trend_structure_score=trend_structure_score,
                score_model_version=SCORE_MODEL_VERSION,
                chart_factor_evidence=factor_metadata(daily_factors),
                gap20=row.gap20,
                gap60=row.gap60,
                slope20=row.slope20,
                slope60=row.slope60,
                ma20_slope=row.ma20_slope,
                ma60_slope=row.ma60_slope,
                pullback20=row.pullback20,
                rebound20=row.rebound20,
                atr=row.atr,
                vol_ratio=row.vol_ratio,
                entry_min=trade_plan.entry_min,
                entry_max=trade_plan.entry_max,
                stop_loss=trade_plan.stop_loss,
                target_1=trade_plan.target_1,
                target_2=trade_plan.target_2,
            )
        )

    return ReplayResult(code=code, name=name, rows=rows)
