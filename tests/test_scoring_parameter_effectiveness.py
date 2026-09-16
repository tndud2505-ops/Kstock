from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest

from domains.recommendation.scoring_logic_domain import (
    DEFAULT_QUALITY_SCORING_PARAMETERS,
    QualityScoringParameters,
    compute_chart_type_score,
    compute_quality_score,
    compute_total_score,
    compute_trend_structure_score,
)
from domains.recommendation.recommendation_service_application import (
    RecommendationService,
)
from domains.rs.rs_logic_domain import (
    LaggardConfig,
    compute_rs_follow_score,
    compute_rs_groups,
)
from domains.scan.analysis_logic_domain import (
    DEFAULT_PATTERN_SCORING_PARAMETERS,
    PatternScoringParameters,
    analyze_collected,
    score_pattern,
)
from domains.scan.scan_service_application import ScanService
from domains.scan.stock_service_application import StockService
from shared.models import CollectedSymbolData, MainRowData, RecommendationWeights, RSComputedData, RSItem, SymbolMeta


PATTERN_INPUTS = {
    "pattern_name": "TIGHT_BASE",
    "ma_status": "BULLISH",
    "slope20": 0.10,
    "slope60": 0.06,
    "gap_ma20_pct": 1.5,
    "gap_ma60_pct": 2.0,
    "atr": 1.5,
    "pullback_from_20d_high_pct": 5.0,
    "rebound_from_20d_low_pct": 10.0,
    "vol_ratio_5_20": 1.2,
}

QUALITY_INPUTS = {
    "atr": 1.5,
    "gap20": 3.5,
    "gap60": 4.0,
    "vol_ratio": 1.5,
}


class _NoopClient:
    pass


class _EmptyWatchlist:
    def get_watchlist(self, _user_id: str):
        return []


def _service_collected_data() -> CollectedSymbolData:
    dates = pd.bdate_range("2026-01-01", periods=80)
    closes = [100.0 + index * 0.1 for index in range(80)]
    return CollectedSymbolData(
        code="000001",
        name="Parameter Test",
        meta=SymbolMeta(code="000001", name="Parameter Test", group_key="test"),
        daily_df=pd.DataFrame(
            {
                "date": dates,
                "open": closes,
                "high": [value * 1.01 for value in closes],
                "low": [value * 0.99 for value in closes],
                "close": closes,
                "volume": [100_000 for _ in closes],
            }
        ),
        ok=True,
    )


def test_default_parameters_preserve_pattern_and_use_split_quality_score() -> None:
    assert compute_rs_follow_score(
        rs_gap=10.0,
        similarity=0.8,
        trend_score=1.0,
    ) == 31.0
    assert score_pattern(**PATTERN_INPUTS) == 81.67
    assert compute_quality_score(
        atr=1.5,
        gap20=1.5,
        gap60=2.0,
        vol_ratio=1.2,
    ) == 72.5


def test_rs_weights_and_score_max_change_the_result() -> None:
    baseline = compute_rs_follow_score(rs_gap=10.0, similarity=0.8)
    gap_only = compute_rs_follow_score(
        rs_gap=10.0,
        similarity=0.8,
        gap_weight=100.0,
        similarity_weight=0.0,
    )
    similarity_only = compute_rs_follow_score(
        rs_gap=10.0,
        similarity=0.8,
        gap_weight=0.0,
        similarity_weight=100.0,
    )
    capped = compute_rs_follow_score(
        rs_gap=10.0,
        similarity=0.8,
        score_max=20.0,
    )

    assert baseline == 31.0
    assert gap_only == 10.0
    assert similarity_only == 80.0
    assert capped == 20.0


@pytest.mark.parametrize("score_max", [80.0, 90.0, 100.0])
def test_rs_score_max_profiles_cap_after_component_weighting(score_max: float) -> None:
    assert compute_rs_follow_score(
        rs_gap=100.0,
        similarity=1.0,
        gap_weight=70.0,
        similarity_weight=30.0,
        score_max=score_max,
    ) == score_max


def test_rs_score_components_are_clamped_before_weighting() -> None:
    assert compute_rs_follow_score(
        rs_gap=200.0,
        similarity=200.0,
        gap_weight=70.0,
        similarity_weight=30.0,
    ) == 100.0
    assert compute_rs_follow_score(
        rs_gap=-20.0,
        similarity=-200.0,
        gap_weight=70.0,
        similarity_weight=30.0,
    ) == 0.0


def test_laggard_config_score_max_is_consumed_by_group_scoring() -> None:
    dates = pd.date_range("2026-01-01", periods=30, freq="D")
    price_map = {
        "AAA": pd.DataFrame(
            {"date": dates, "close": [100.0 + index for index in range(30)]}
        ),
        "BBB": pd.DataFrame(
            {"date": dates, "close": [100.0 + index * 0.5 for index in range(30)]}
        ),
    }
    meta_map = {
        "AAA": SymbolMeta(
            code="AAA",
            name="Leader",
            industry="1차 철강 제조업",
            group_key="steel",
        ),
        "BBB": SymbolMeta(
            code="BBB",
            name="Follower",
            industry="1차 철강 제조업",
            group_key="steel",
        ),
    }

    [group] = compute_rs_groups(
        price_map,
        meta_map,
        config=LaggardConfig(score_max=10.0),
    )

    scores = [
        float(item.total_score)
        for item in group.items
        if item.total_score is not None
    ]
    assert scores
    assert max(scores) <= 10.0


def test_rs_trend_is_an_explicit_compatibility_no_op() -> None:
    assert not hasattr(LaggardConfig(), "w_trend")
    assert compute_rs_follow_score(
        rs_gap=10.0,
        similarity=0.8,
        trend_score=0.0,
    ) == compute_rs_follow_score(
        rs_gap=10.0,
        similarity=0.8,
        trend_score=1.0,
    )


@pytest.mark.parametrize(
    "field_name",
    [
        "slope20_weight",
        "slope60_weight",
        "gap20_weight",
        "gap60_weight",
        "pullback_weight",
        "rebound_weight",
        "atr_weight",
        "volume_full_weight",
    ],
)
def test_each_pattern_component_weight_changes_the_score(field_name: str) -> None:
    baseline = score_pattern(**PATTERN_INPUTS)
    mutated = score_pattern(
        **PATTERN_INPUTS,
        parameters=replace(
            DEFAULT_PATTERN_SCORING_PARAMETERS,
            **{field_name: 0.0},
        ),
    )

    assert mutated != baseline


def test_pattern_adjustments_and_mixed_adjustment_change_the_score() -> None:
    baseline = score_pattern(**PATTERN_INPUTS)
    without_pattern_bonus = score_pattern(
        **PATTERN_INPUTS,
        parameters=replace(
            DEFAULT_PATTERN_SCORING_PARAMETERS,
            pattern_adjustments={
                **DEFAULT_PATTERN_SCORING_PARAMETERS.pattern_adjustments,
                "TIGHT_BASE": 0.0,
            },
        ),
    )
    mixed_inputs = {**PATTERN_INPUTS, "ma_status": "MIXED"}
    mixed_baseline = score_pattern(**mixed_inputs)
    without_mixed_adjustment = score_pattern(
        **mixed_inputs,
        parameters=replace(
            DEFAULT_PATTERN_SCORING_PARAMETERS,
            mixed_ma_adjustment=0.0,
        ),
    )

    assert without_pattern_bonus == baseline - 10.0
    assert without_mixed_adjustment == mixed_baseline + 3.0


def test_pattern_parameter_mapping_is_accepted_and_validated() -> None:
    baseline = score_pattern(**PATTERN_INPUTS)
    mutated = score_pattern(
        **PATTERN_INPUTS,
        parameters={
            "slope20_weight": 0.0,
            "pattern_adjustments": {"TIGHT_BASE": 0.0},
        },
    )

    assert mutated < baseline
    with pytest.raises(ValueError, match="unknown pattern scoring parameters"):
        score_pattern(**PATTERN_INPUTS, parameters={"unused_weight": 1.0})


def test_analyze_collected_consumes_pattern_scoring_parameters() -> None:
    dates = pd.bdate_range("2026-01-01", periods=80)
    closes = [100.0 + index * 0.1 for index in range(80)]
    frame = pd.DataFrame(
        {
            "date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [100_000 for _ in closes],
        }
    )
    collected = CollectedSymbolData(
        code="000001",
        name="Parameter Test",
        meta=SymbolMeta(code="000001", name="Parameter Test", group_key="test"),
        daily_df=frame,
        ok=True,
    )
    zeroed = replace(
        DEFAULT_PATTERN_SCORING_PARAMETERS,
        slope20_weight=0.0,
        slope60_weight=0.0,
        gap20_weight=0.0,
        gap60_weight=0.0,
        pullback_weight=0.0,
        rebound_weight=0.0,
        atr_weight=0.0,
        volume_full_weight=0.0,
        volume_partial_weight=0.0,
        pattern_adjustments={
            key: 0.0
            for key in DEFAULT_PATTERN_SCORING_PARAMETERS.pattern_adjustments
        },
        mixed_ma_adjustment=0.0,
    )

    baseline = analyze_collected(collected)
    mutated = analyze_collected(
        collected,
        pattern_scoring_parameters=zeroed,
    )

    assert baseline.pattern_score > 0.0
    assert mutated.pattern_score == 0.0


@pytest.mark.parametrize(
    ("field_name", "mutated_value"),
    [
        ("atr_weight", 0.0),
        ("volume_weight", 0.0),
        ("atr_min", 2.0),
        ("atr_max", 6.0),
        ("volume_min", 2.0),
        ("volume_max", 1.4),
        ("volume_ideal", 1.5),
        ("volume_distance", 0.6),
        ("score_min", 80.0),
        ("score_max", 60.0),
    ],
)
def test_each_quality_weight_and_range_changes_the_score(
    field_name: str,
    mutated_value: float,
) -> None:
    baseline = compute_quality_score(**QUALITY_INPUTS)
    mutated = compute_quality_score(
        **QUALITY_INPUTS,
        parameters=replace(
            DEFAULT_QUALITY_SCORING_PARAMETERS,
            **{field_name: mutated_value},
        ),
    )

    assert mutated != baseline


def test_quality_parameter_mapping_changes_observed_component_weighting() -> None:
    baseline = compute_quality_score(**QUALITY_INPUTS)
    mutated = compute_quality_score(
        **QUALITY_INPUTS,
        parameters={
            "atr_weight": 10.0,
            "volume_weight": 1.0,
        },
    )

    assert mutated != baseline
    with pytest.raises(ValueError, match="unknown quality scoring parameters"):
        compute_quality_score(**QUALITY_INPUTS, parameters={"unused_weight": 1.0})


def test_zero_quality_weights_fail_closed_to_zero() -> None:
    parameters = QualityScoringParameters(
        atr_weight=0.0,
        volume_weight=0.0,
    )

    assert compute_quality_score(**QUALITY_INPUTS, parameters=parameters) == 0.0


def test_stock_service_forwards_pattern_scoring_parameters() -> None:
    collected = _service_collected_data()
    baseline = StockService(
        _NoopClient(),
        include_foreign_metrics=False,
    ).analyze_cached(collected)
    mutated = StockService(
        _NoopClient(),
        include_foreign_metrics=False,
        pattern_scoring_parameters={"score_max": 0.0},
    ).analyze_cached(collected)

    assert baseline.pattern_score > 0.0
    assert mutated.pattern_score == 0.0


def test_scan_service_forwards_pattern_parameters_to_all_analysis_paths() -> None:
    collected = _service_collected_data()
    baseline_service = ScanService(
        _NoopClient(),
        include_foreign_metrics=False,
    )
    mutated_service = ScanService(
        _NoopClient(),
        include_foreign_metrics=False,
        pattern_scoring_parameters={"score_max": 0.0},
    )

    baseline_item = baseline_service.build_scan_item_result(collected)
    mutated_item = mutated_service.build_scan_item_result(collected)
    mutated_intraday_row = mutated_service._build_row(
        baseline_item,
        rs_data=None,
        current_price=float(collected.daily_df["close"].iloc[-1]),
    )

    assert baseline_item.pattern_score > 0.0
    assert mutated_item.pattern_score == 0.0
    assert mutated_intraday_row.pattern_score == 0.0


def test_scan_service_forwards_explicit_rs_leader_contract() -> None:
    collected = _service_collected_data()
    service = ScanService(_NoopClient(), include_foreign_metrics=False)
    item = service.build_scan_item_result(collected)
    rs_item = RSItem(
        code=collected.code,
        name=collected.name,
        group_key="test",
        leader_code="000002",
        leader_name="Leader",
        rs_value=18.25,
        rs_gap=12.5,
        similarity=0.72,
        trend_score=1.0,
        total_score=30.35,
        leader_rs_value=30.75,
        is_laggard_candidate=True,
    )

    row = service._build_row(
        item,
        rs_data=RSComputedData(by_code={collected.code: rs_item}),
    )

    assert row.rs_value == 18.25
    assert row.leader_code == "000002"
    assert row.leader_name == "Leader"
    assert row.leader_rs_value == 30.75
    assert row.is_laggard_candidate is True


def test_recommendation_service_forwards_quality_scoring_parameters() -> None:
    row = MainRowData(
        code="000001",
        name="Parameter Test",
        group_key="test",
        signal_state="BULLISH_CANDIDATE",
        ma_status="BULLISH",
        pattern_name="TIGHT_BASE",
        pattern_score=80.0,
        rs_score=80.0,
        rs_scoring_version="industry-lead-lag-daily-role-max-v1",
        atr=1.5,
        gap20=1.5,
        gap60=2.0,
        vol_ratio=1.2,
    )
    baseline = RecommendationService(
        watchlist_store=_EmptyWatchlist(),
    ).build_recommendations([row])[0]
    mutated = RecommendationService(
        watchlist_store=_EmptyWatchlist(),
        quality_scoring_parameters={"score_max": 0.0},
    ).build_recommendations([row])[0]

    assert baseline.quality_score == compute_quality_score(
        atr=row.atr,
        gap20=row.gap20,
        gap60=row.gap60,
        vol_ratio=row.vol_ratio,
    )
    assert baseline.quality_score > 0.0
    assert mutated.quality_score == 0.0
    assert mutated.total_score < baseline.total_score


def test_quality_score_ignores_moving_average_values() -> None:
    baseline = compute_quality_score(atr=1.0, gap20=-50.0, gap60=-50.0, vol_ratio=1.2)
    changed_ma = compute_quality_score(atr=1.0, gap20=50.0, gap60=50.0, vol_ratio=1.2)
    assert baseline == changed_ma


def test_trend_structure_score_excludes_atr_and_volume_inputs() -> None:
    score = compute_trend_structure_score(
        slope20=0.1,
        slope60=0.06,
        gap20=1.5,
        gap60=2.0,
        pullback20=8.0,
        rebound20=10.0,
    )
    assert 0.0 < score <= 100.0


def test_chart_type_score_depends_only_on_the_type_label() -> None:
    assert compute_chart_type_score("TIGHT_BASE") == 90.0
    assert compute_chart_type_score("WEAK_MIXED") == 0.0
    assert compute_chart_type_score("EXTENDED") == 0.0
    assert compute_chart_type_score("UNKNOWN") == 0.0


def test_four_factor_total_and_separate_anomaly_penalty() -> None:
    weights = RecommendationWeights(lead_lag=45, chart_type=10, trend_structure=30, quality=15)
    baseline = compute_total_score(
        lead_lag_score=80,
        chart_type_score=90,
        trend_structure_score=70,
        quality_score=60,
        weights=weights,
    )
    adjusted = compute_total_score(
        lead_lag_score=80,
        chart_type_score=90,
        trend_structure_score=70,
        quality_score=60,
        weights=weights,
        anomaly_risk_penalty=7.5,
    )
    assert baseline == 75.0
    assert adjusted == 67.5


def test_missing_lead_lag_evidence_is_neutral_but_confirmed_zero_stays_zero() -> None:
    weights = RecommendationWeights(
        lead_lag=40,
        chart_type=5,
        trend_structure=35,
        quality=20,
    )
    shared = {
        "lead_lag_score": 0,
        "chart_type_score": 80,
        "trend_structure_score": 70,
        "quality_score": 40,
        "weights": weights,
    }

    assert compute_total_score(
        **shared,
        lead_lag_status="relationship_unconfirmed",
    ) == 56.5
    assert compute_total_score(
        **shared,
        lead_lag_status="insufficient_sample",
    ) == 56.5
    assert compute_total_score(
        **shared,
        lead_lag_status="caught_up",
    ) == 36.5
    assert compute_total_score(
        **shared,
        lead_lag_status="relationship_departed",
    ) == 36.5


def test_legacy_three_factor_weights_are_read_only_compatible() -> None:
    legacy = RecommendationWeights(rs=50, pattern=35, quality=15)
    assert legacy.lead_lag == 50.0
    assert legacy.chart_type == 0.0
    assert legacy.trend_structure == 35.0
    assert legacy.normalized() == (0.5, 0.0, 0.35, 0.15)


def test_new_total_never_promotes_legacy_compound_pattern_score() -> None:
    assert compute_total_score(
        lead_lag_score=0, pattern_score=100, quality_score=0,
        weights=RecommendationWeights(),
    ) == 0


def test_four_factor_snapshot_roundtrip_preserves_trend_inputs() -> None:
    from storage.snapshot_store import dict_to_snapshot, snapshot_to_dict
    from shared.models import RecommendationSnapshot

    scan = ScanService(_NoopClient(), include_foreign_metrics=False)
    row = scan._build_row(scan.build_scan_item_result(_service_collected_data()), rs_data=RSComputedData())
    row.slope20, row.slope60 = 0.10, 0.06
    row.ma20_slope, row.ma60_slope = 0.08, 0.04
    row.days_since_bullish_alignment = 3
    row.days_since_ma5_cross_ma20 = 4
    row.days_since_ma20_cross_ma60 = 5
    row.days_since_ma5_cross_down_ma20 = 6
    row.days_since_ma20_cross_down_ma60 = 7
    row.days_since_price_cross_above_ma5 = 8
    row.days_since_price_cross_above_ma20 = 9
    row.days_since_price_cross_below_ma5 = 10
    row.days_since_price_cross_below_ma20 = 11
    row.rs_scoring_version = "industry-lead-lag-daily-role-max-v1"
    recommendation = RecommendationService(watchlist_store=_EmptyWatchlist()).build_recommendations([row])[0]
    saved = snapshot_to_dict(RecommendationSnapshot(
        scanned_at="2026-09-08T16:20:00+09:00", weights=RecommendationWeights(), items=[recommendation],
    ))
    restored = dict_to_snapshot(saved).items[0]
    assert (restored.slope20, restored.slope60) == (0.10, 0.06)
    assert (restored.ma20_slope, restored.ma60_slope) == (0.08, 0.04)
    for field_name in (
        "current_price",
        "ma5",
        "ma20",
        "ma60",
        "gap5",
        "slope5",
        "box_upper",
        "box_lower",
        "box_width_pct",
        "breakout_proximity_pct",
        "days_since_bullish_alignment",
        "days_since_ma5_cross_ma20",
        "days_since_ma20_cross_ma60",
        "days_since_ma5_cross_down_ma20",
        "days_since_ma20_cross_down_ma60",
        "days_since_price_cross_above_ma5",
        "days_since_price_cross_above_ma20",
        "days_since_price_cross_below_ma5",
        "days_since_price_cross_below_ma20",
        "recent_large_drop_pct_20d",
        "recent_large_drop_pct_60d",
    ):
        assert getattr(restored, field_name) == getattr(row, field_name)
    assert restored.score_model_version == "candidate-four-factor-v1"
    assert restored.trend_structure_score == compute_trend_structure_score(
        slope20=restored.ma20_slope, slope60=restored.ma60_slope,
        gap20=restored.gap20, gap60=restored.gap60,
        pullback20=restored.pullback20, rebound20=restored.rebound20,
    )
    assert row.score_model_version == restored.score_model_version
    assert row.chart_type_score == restored.chart_type_score


def test_actual_ma_slopes_are_separate_from_legacy_close_regression() -> None:
    import pandas as pd
    from shared.analysis.price_features import compute_feature_bundle

    closes = [100.0] * 80 + [120.0]
    bars = pd.DataFrame({"close": closes, "open": closes, "high": closes,
                         "low": closes, "volume": [1000.0] * len(closes)})
    features = compute_feature_bundle(bars)
    assert features["ma20_slope_pct"] == pytest.approx(1.0)
    assert features["ma60_slope_pct"] == pytest.approx(0.3333)
    assert features["slope_ma20_pct"] != features["ma20_slope_pct"]
    changed = compute_feature_bundle(bars.assign(high=bars.high * 1.4, volume=50000.0))
    assert changed["ma20_slope_pct"] == features["ma20_slope_pct"]
    assert changed["ma60_slope_pct"] == features["ma60_slope_pct"]
