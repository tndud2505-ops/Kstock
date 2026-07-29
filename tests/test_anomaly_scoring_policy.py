from __future__ import annotations

from datetime import date

from domains.anomaly.scoring_policy import (
    ANOMALY_RISK_SCORING_VERSION,
    build_anomaly_risk_by_code,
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
            {"code": "000001", "short_trade_ratio": 40.0},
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
        similarity=80.0,
        gap20=1.5,
        gap60=2.0,
        atr=1.0,
        vol_ratio=1.2,
        bullish_score=70.0,
    )


def test_anomaly_overlay_rejects_a_legacy_2000_stock_snapshot() -> None:
    result = build_anomaly_risk_by_code(
        _payload(universe_count=2000),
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
    assert risk["anomaly_risk_scoring_version"] == ANOMALY_RISK_SCORING_VERSION
    assert risk["anomaly_risk_penalty"] == 10.0
    assert risk["anomaly_risk_flags"] == ["short_sale_pressure", "loan_balance_pressure"]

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
