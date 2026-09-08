from __future__ import annotations

from datetime import date
import hashlib

import pytest

from domains.anomaly.scoring_policy import (
    ANOMALY_RISK_SCORING_VERSION,
    build_anomaly_risk_by_code,
    compute_anomaly_risk_penalty,
    compute_anomaly_risk_score,
    normalize_anomaly_score_parameters,
    normalize_anomaly_risk_weights,
)
from domains.recommendation.recommendation_service_application import RecommendationService
from shared.models import MainRowData, RecommendationWeights


class _EmptyWatchlist:
    def get_watchlist(self, _user_id: str):
        return []


def _payload(*, universe_count: int = 2) -> dict:
    return {
        "snapshot": {
            "as_of_date": "2026-07-27",
            "freshness_status": "fresh",
            "universe_count": universe_count,
            "collected_count": universe_count,
        },
        "short_pressure": [
            {
                "code": "000001",
                "risk_policy_version": "short-flow-risk-score-v3",
                "short_trade_ratio": 40.0,
                "short_trade_ratio_5d": 40.0,
                "short_trade_ratio_20d": 40.0,
            },
        ],
        "loan_pressure": [
            {"code": "000001", "loan_change_5d_pct": 50.0},
        ],
    }


def _main_row(code: str) -> MainRowData:
    return MainRowData(
        code=code,
        name=f"Stock {code}",
        group_key="group",
        signal_state="BULLISH_CANDIDATE",
        ma_status="BULL",
        pattern_name="PULLBACK",
        pattern_score=80.0,
        rs_score=80.0,
        rs_scoring_version="industry-lead-lag-daily-role-max-v1",
        similarity=80.0,
        gap20=1.5,
        gap60=2.0,
        atr=1.0,
        vol_ratio=1.2,
        bullish_score=70.0,
    )


def test_anomaly_overlay_rejects_an_oversized_snapshot() -> None:
    result = build_anomaly_risk_by_code(
        _payload(universe_count=949),
        expected_codes={"000001", "000002"},
        today=date(2026, 7, 27),
    )

    assert result == {}


def test_anomaly_overlay_penalty_is_shared_with_recommendation_score() -> None:
    risk_by_code = build_anomaly_risk_by_code(
        _payload(),
        expected_codes={"000001", "000002"},
        today=date(2026, 7, 27),
    )
    risk = risk_by_code["000001"]
    assert risk["anomaly_risk_scoring_version"] == "short-loan-risk-overlay-v2"
    assert risk["anomaly_source_risk_policy_version"] == "short-flow-risk-score-v3"
    assert risk["anomaly_risk_penalty"] == 10.0
    assert risk["anomaly_component_weights"] == {
        "short_flow": 85.0,
        "loan_balance": 15.0,
    }
    assert risk["anomaly_short_window_weights"] == {
        "short_today": 50.0,
        "short_5d": 30.0,
        "short_20d": 20.0,
    }
    assert risk["anomaly_risk_flags"] == [
        "short_sale_pressure",
        "persistent_short_sale_pressure",
        "loan_balance_pressure",
    ]

    service = RecommendationService(watchlist_store=_EmptyWatchlist())
    weights = RecommendationWeights(rs=50, pattern=35, quality=15)
    baseline = service.build_recommendations([_main_row("000001")], weights=weights)[0]
    adjusted = service.build_recommendations(
        [_main_row("000001")],
        weights=weights,
        anomaly_risk_by_code=risk_by_code,
    )[0]

    assert adjusted.total_score == baseline.total_score - 10.0
    assert adjusted.anomaly_risk_penalty == 10.0
    assert adjusted.short_sale_risk_score == 100.0
    assert adjusted.loan_risk_score == 100.0


def test_metadata_less_summary_cannot_enable_value_or_net_short_evidence() -> None:
    payload = _payload(universe_count=1)
    payload["short_pressure"][0].update(
        {
            "risk_policy_version": ANOMALY_RISK_SCORING_VERSION,
            "short_trade_value_krw": 9_000_000_000,
            "short_trade_value_ratio": 80.0,
            "short_trade_value_40d_avg_krw": 1_000_000,
            "short_trade_value_40d_multiple": 9000.0,
            "short_avg_price_krw": 100_000,
            "net_short_balance_ratio": 12.5,
            "net_short_balance_change_5d_pct": 40.0,
            "net_short_as_of_date": "2026-07-27",
            "net_short_component_status": "observed",
        }
    )

    risk = build_anomaly_risk_by_code(
        payload,
        expected_codes={"000001"},
        today=date(2026, 7, 27),
    )["000001"]

    assert risk["anomaly_risk_scoring_version"] == "short-loan-risk-overlay-v2"
    assert risk["anomaly_short_evidence_weights"] == {
        "volume_ratio_flow": 100.0,
        "trade_value_ratio": 0.0,
        "trade_value_spike": 0.0,
    }
    assert "short_trade_value_ratio_pressure" not in risk["anomaly_risk_flags"]
    assert "short_trade_value_spike" not in risk["anomaly_risk_flags"]
    assert risk["short_trade_value_ratio"] is None
    assert risk["short_trade_value_40d_multiple"] is None
    assert risk["net_short_balance_ratio"] is None
    assert risk["net_short_balance_change_5d_pct"] is None
    assert risk["net_short_as_of_date"] is None
    assert risk["net_short_component_status"] == "not_collected"


def test_summary_consumer_rejects_cross_version_v3_policy_label() -> None:
    codes = {"000001"}
    payload = {
        "snapshot": {
            "as_of_date": "2026-07-27",
            "collected_at": "2026-07-27T18:00:00+09:00",
            "source_note": "test",
            "source": "kiwoom_rest",
            "source_api_ids": ["ka90012", "ka20068", "ka10014"],
            "freshness_status": "fresh",
            "universe_count": 1,
            "collected_count": 1,
            "excluded_count": 0,
            "calculation_version": "kiwoom-rest-anomaly-v2",
            "universe_fingerprint": hashlib.sha256(b"000001").hexdigest(),
        },
        "loan_pressure": [
            {
                "code": "000001",
                "name": "Test",
                "loan_balance": 1000,
                "loan_change_5d_pct": 50.0,
                "status": "observed",
                "summary_line": "test",
                "risk_policy_version": "short-value-loan-composite-risk-v3",
                "net_short_component_status": "not_collected",
            }
        ],
        "short_pressure": [
            {
                "code": "000001",
                "name": "Test",
                "short_trade_qty": 100,
                "short_trade_ratio": 40.0,
                "short_trade_value_ratio": 40.0,
                "short_trade_value_40d_multiple": 6.0,
                "status": "observed",
                "summary_line": "test",
                "risk_policy_version": "short-value-loan-composite-risk-v3",
                "net_short_component_status": "not_collected",
            }
        ],
        "risk_pressure": [
            {
                "code": "000001",
                "name": "Test",
                "anomaly_risk_score": 100.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "anomaly_risk_confidence": "high",
                "short_component_status": "observed",
                "short_trade_ratio": 40.0,
                "short_trade_ratio_5d": 40.0,
                "short_trade_ratio_20d": 40.0,
                "short_trade_qty": 100,
                "net_short_balance_ratio": None,
                "net_short_balance_change_5d_pct": None,
                "net_short_component_status": "not_collected",
                "loan_component_status": "observed",
                "loan_balance": 1000,
                "loan_change_5d_pct": 50.0,
                "risk_policy_version": "short-value-loan-composite-risk-v3",
                "status": "observed",
                "summary_line": "test",
            }
        ],
    }

    assert build_anomaly_risk_by_code(
        payload,
        expected_codes=codes,
        today=date(2026, 7, 27),
    ) == {}


def test_legacy_strength_is_rejected_instead_of_silently_changing_max_penalty() -> None:
    with pytest.raises(ValueError, match="supports only max_penalty"):
        normalize_anomaly_risk_weights(
            {
                "shortterm_strength": 0.5,
                "longterm_strength": 0.8,
                "max_penalty": 10,
            }
        )


def test_anomaly_control_contract_contains_only_max_penalty() -> None:
    assert normalize_anomaly_risk_weights({"max_penalty": 6}) == {"max_penalty": 6.0}
    with pytest.raises(ValueError, match="supports only max_penalty"):
        normalize_anomaly_risk_weights(
            {"max_penalty": 6, "short_today_weight": 100}
        )


def test_default_anomaly_control_is_a_ten_point_maximum() -> None:
    weights = normalize_anomaly_risk_weights(None)

    assert weights == {"max_penalty": 10.0}


def test_max_penalty_must_stay_between_zero_and_ten() -> None:
    try:
        normalize_anomaly_risk_weights({"max_penalty": 11})
    except ValueError as exc:
        assert "between 0 and 10" in str(exc)
    else:
        raise AssertionError("max penalty above 10 must be rejected")


def test_loan_balance_alone_never_creates_short_pressure() -> None:
    risk = compute_anomaly_risk_score(
        short_trade_ratio=None,
        short_trade_ratio_5d=None,
        short_trade_ratio_20d=None,
        loan_change_5d_pct=80.0,
    )

    assert risk["anomaly_risk_score"] is None
    assert risk["anomaly_risk_penalty_base"] == 0.0
    assert risk["anomaly_risk_confidence"] == "insufficient"
    assert "short_flow" in risk["anomaly_missing_components"]
    assert "short_today" in risk["anomaly_missing_short_windows"]


def test_low_short_flow_suppresses_lending_only_pressure() -> None:
    risk = compute_anomaly_risk_score(
        short_trade_ratio=5.0,
        short_trade_ratio_5d=5.0,
        short_trade_ratio_20d=5.0,
        loan_change_5d_pct=80.0,
    )

    assert risk["anomaly_risk_score"] == 0.0
    assert risk["anomaly_risk_penalty_base"] == 0.0


def test_one_day_short_spike_cannot_consume_the_full_penalty_budget() -> None:
    risk = compute_anomaly_risk_score(
        short_trade_ratio=40.0,
        short_trade_ratio_5d=None,
        short_trade_ratio_20d=None,
        loan_change_5d_pct=None,
    )

    assert risk["anomaly_risk_score"] == 29.75
    assert risk["anomaly_risk_penalty_base"] == 2.98
    assert risk["anomaly_risk_coverage_ratio"] == 0.2975


def test_loan_confirmation_uses_integrated_short_flow_not_single_window_max() -> None:
    risk = compute_anomaly_risk_score(
        short_trade_ratio=40.0,
        short_trade_ratio_5d=10.0,
        short_trade_ratio_20d=10.0,
        short_trade_value_ratio=25.0,
        short_trade_value_40d_multiple=4.0,
        loan_change_5d_pct=50.0,
    )

    assert risk["anomaly_component_scores"]["short_flow"] == 50.0
    assert risk["anomaly_component_scores"]["loan_balance"] == 50.0
    assert risk["anomaly_risk_score"] == 50.0


def test_internal_anomaly_parameters_are_simulatable_but_net_short_stays_disabled() -> None:
    base = compute_anomaly_risk_score(
        short_trade_ratio=40.0,
        short_trade_ratio_5d=10.0,
        short_trade_ratio_20d=10.0,
        loan_change_5d_pct=50.0,
    )
    changed = compute_anomaly_risk_score(
        short_trade_ratio=40.0,
        short_trade_ratio_5d=10.0,
        short_trade_ratio_20d=10.0,
        loan_change_5d_pct=50.0,
        parameters={
            "short_window_weights": {
                "short_today": 70,
                "short_5d": 20,
                "short_20d": 10,
            },
            "composite_weights": {
                "short_flow": 75,
                "loan_balance": 25,
            },
        },
    )

    assert changed["anomaly_risk_score"] != base["anomaly_risk_score"]
    try:
        normalize_anomaly_score_parameters({"net_short_balance_enabled": True})
    except ValueError as exc:
        assert "must remain disabled" in str(exc)
    else:
        raise AssertionError("net short scoring must remain disabled")


def test_persistent_short_flow_raises_final_risk_score_without_net_short_balance() -> None:
    transient = compute_anomaly_risk_score(
        short_trade_ratio=30.0,
        short_trade_ratio_5d=5.0,
        short_trade_ratio_20d=5.0,
        short_trade_value_ratio=10.0,
        short_trade_value_40d_multiple=2.0,
        loan_change_5d_pct=30.0,
    )
    persistent = compute_anomaly_risk_score(
        short_trade_ratio=30.0,
        short_trade_ratio_5d=28.0,
        short_trade_ratio_20d=25.0,
        short_trade_value_ratio=10.0,
        short_trade_value_40d_multiple=2.0,
        loan_change_5d_pct=30.0,
    )

    assert persistent["anomaly_risk_score"] > transient["anomaly_risk_score"]
    assert persistent["anomaly_risk_coverage_ratio"] == 1.0
    assert persistent["anomaly_risk_confidence"] == "high"
    assert set(persistent["anomaly_component_scores"]) == {"short_flow", "loan_balance"}


@pytest.mark.parametrize(
    "risk_policy_version",
    ["short-loan-composite-risk-v2", "", "unknown-policy"],
)
def test_legacy_or_unknown_policy_keeps_volume_only_evidence_weights(
    risk_policy_version: str,
) -> None:
    risk = compute_anomaly_risk_score(
        short_trade_ratio=40.0,
        short_trade_ratio_5d=10.0,
        short_trade_ratio_20d=10.0,
        short_trade_value_ratio=None,
        short_trade_value_40d_multiple=None,
        loan_change_5d_pct=50.0,
        risk_policy_version=risk_policy_version,
    )

    assert risk["anomaly_short_evidence_weights"] == {
        "volume_ratio_flow": 100.0,
        "trade_value_ratio": 0.0,
        "trade_value_spike": 0.0,
    }
    assert risk["anomaly_risk_score"] == 50.0
    assert risk["anomaly_risk_coverage_ratio"] == 1.0


def test_v3_uses_value_ratio_and_forty_day_multiple_without_reallocating_missing_weight() -> None:
    complete = compute_anomaly_risk_score(
        short_trade_ratio=40.0,
        short_trade_ratio_5d=10.0,
        short_trade_ratio_20d=10.0,
        short_trade_value_ratio=40.0,
        short_trade_value_40d_multiple=6.0,
        loan_change_5d_pct=50.0,
        risk_policy_version=ANOMALY_RISK_SCORING_VERSION,
    )
    missing_value_evidence = compute_anomaly_risk_score(
        short_trade_ratio=40.0,
        short_trade_ratio_5d=10.0,
        short_trade_ratio_20d=10.0,
        short_trade_value_ratio=None,
        short_trade_value_40d_multiple=None,
        loan_change_5d_pct=50.0,
        risk_policy_version=ANOMALY_RISK_SCORING_VERSION,
    )

    assert complete["anomaly_short_evidence_weights"] == {
        "volume_ratio_flow": 70.0,
        "trade_value_ratio": 15.0,
        "trade_value_spike": 15.0,
    }
    assert complete["anomaly_risk_score"] == 65.0
    assert complete["anomaly_risk_coverage_ratio"] == 1.0
    assert missing_value_evidence["anomaly_risk_score"] == 35.0
    assert missing_value_evidence["anomaly_risk_coverage_ratio"] == 0.745


def test_private_full_universe_rows_score_a_stock_outside_public_top_lists() -> None:
    codes = {"000001", "000002"}
    payload = {
        "snapshot": {
            "as_of_date": "2026-07-27",
            "collected_at": "2026-07-27T18:00:00+09:00",
            "source": "kiwoom_rest",
            "source_api_ids": ["ka90012", "ka20068", "ka10014"],
            "freshness_status": "fresh",
            "universe_count": 2,
            "collected_count": 2,
            "excluded_count": 0,
            "calculation_version": "kiwoom-rest-anomaly-v1",
            "snapshot_id": "snapshot-test",
            "universe_fingerprint": hashlib.sha256(
                "\n".join(sorted(codes)).encode("ascii")
            ).hexdigest(),
            "scoring_row_count": 2,
            "loan_collected_count": 1,
        },
        "rows": [
            {
                "code": "000001",
                "short_trade_ratio": 8.0,
                "loan_change_5d_pct": None,
                "short_component_status": "observed",
                "loan_component_status": "not_collected",
            },
            {
                "code": "000002",
                "short_trade_ratio": 40.0,
                "loan_change_5d_pct": 50.0,
                "short_component_status": "observed",
                "loan_component_status": "observed",
            },
        ],
    }

    result = build_anomaly_risk_by_code(
        payload,
        expected_codes=codes,
        today=date(2026, 7, 27),
    )

    assert result["000002"]["anomaly_risk_penalty"] == 10.0
    assert result["000002"]["short_component_status"] == "observed"


def test_snapshot_consumer_accepts_lane_specific_anomaly_score_parameters() -> None:
    codes = {"000001"}
    payload = _payload(universe_count=1)
    payload["short_pressure"][0].update(
        {
            "short_trade_ratio": 25.0,
            "short_trade_ratio_5d": 10.0,
            "short_trade_ratio_20d": 10.0,
        }
    )
    payload["loan_pressure"][0]["loan_change_5d_pct"] = 30.0

    baseline = build_anomaly_risk_by_code(
        payload,
        expected_codes=codes,
        today=date(2026, 7, 27),
        score_parameters={
            "short_window_weights": {
                "today": 50,
                "five_day": 30,
                "twenty_day": 20,
            },
            "composite_weights": {"short_flow": 85, "loan_balance": 15},
        },
    )
    candidate = build_anomaly_risk_by_code(
        payload,
        expected_codes=codes,
        today=date(2026, 7, 27),
        score_parameters={
            "short_window_weights": {
                "today": 100,
                "five_day": 0,
                "twenty_day": 0,
            },
            "composite_weights": {"short_flow": 100, "loan_balance": 0},
        },
    )

    assert baseline["000001"]["anomaly_risk_score"] != candidate["000001"][
        "anomaly_risk_score"
    ]
