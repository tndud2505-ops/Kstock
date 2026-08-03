from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_public_anomaly_research_settings_are_shared_but_never_touch_autotrade() -> None:
    content = _read("public-web/src/pages/public/ScannerPage.tsx")
    settings = _read("ui-shared/utils/anomalySimulationSettings.ts")
    simulation_api = _read("ui-shared/api/publicSimulationApi.ts")
    workspace = _read("ui-shared/components/PublicAnomalyWorkspace.tsx")

    assert "ANOMALY_MAX_PENALTY_STORAGE_KEY" in settings
    assert 'ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY = "kstock.public.anomalySimulationSettings.v2"' in settings
    assert "profileFingerprint" in settings
    assert "schemaVersion: 2" in settings
    assert "legacyPenaltyRaw === null" in settings
    assert "computePublicAnomalyRiskScore" in settings
    assert "displayAnomalyRiskScore(row, anomalySettings)" in content
    assert "computePublicAnomalyRiskScore(" in content
    assert "net_short_balance_weight" not in content
    assert "실매매 미적용" in workspace
    assert "/api/autotrade/" not in content
    for query_key in (
        "anomaly_short_today_weight",
        "anomaly_short_5d_weight",
        "anomaly_short_flow_weight",
        "anomaly_risk_range_scale",
    ):
        assert query_key in simulation_api


def test_local_scanner_preserves_the_backend_anomaly_penalty() -> None:
    scan_type = _read("KIWOMWEB/src/types/scan.ts")
    scan_page = _read("KIWOMWEB/src/pages/public-safe/ScanPage.tsx")

    assert "anomaly_risk_penalty?: number | null" in scan_type
    assert "baseScore - Math.max(0, row.anomaly_risk_penalty ?? 0)" in scan_page
    assert "공매도·대차 위험" in scan_page


def test_operator_surface_keeps_anomaly_risk_and_daily_cash_budget_separate() -> None:
    types = _read("KIWOMWEB/src/types/autotrade.ts")
    api = _read("KIWOMWEB/src/api/autotradeApi.ts")
    page = _read("KIWOMWEB/src/pages/operator/AutoTradePage.tsx")

    assert "AutoTradeAnomalyRiskWeights" in types
    assert "max_penalty: number" in types
    assert "AutoTradeDailyBuyBudget" in types
    assert "anomaly_risk_weights: options?.anomalyRiskWeights" in api
    assert "공매도·대차 통합 위험점수" in page
    assert "구성 비중" not in page
    assert "오늘 신규매수 예산 상한" in page
    assert "장세 강도와 계좌자산에 따라 자동 설정되는 집행 상한" in page
    assert "약한 장 30만원 이하" not in page
    assert "강한 장 70만원" not in page
