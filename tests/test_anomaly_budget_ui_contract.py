from __future__ import annotations

import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_public_anomaly_research_settings_are_shared_but_never_touch_autotrade() -> None:
    content = _read("public-web/src/pages/public/ScannerPage.tsx")
    settings = _read("ui-shared/utils/anomalySimulationSettings.ts")
    simulation_api = _read("ui-shared/api/publicSimulationApi.ts")
    workspace = _read("ui-shared/components/PublicAnomalyWorkspace.tsx")

    assert "ANOMALY_MAX_PENALTY_STORAGE_KEY" in settings
    assert 'ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY = "kstock.public.anomalySimulationSettings.v3"' in settings
    assert 'LEGACY_V2_ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY = "kstock.public.anomalySimulationSettings.v2"' in settings
    assert "profileFingerprint" in settings
    assert "schemaVersion: 3" in settings
    assert "legacyPenaltyRaw === null" in settings
    assert "computePublicAnomalyRiskScore" in settings
    assert "shortTwentyDayWeight" in settings
    assert "updateAnomalyPeriodWeight" in settings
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


def test_anomaly_period_weights_stay_independently_selectable_and_total_100() -> None:
    settings_path = ROOT / "ui-shared" / "utils" / "anomalySimulationSettings.ts"
    typescript_path = ROOT / "public-web" / "node_modules" / "typescript"
    script = f"""
const fs = require("fs");
const ts = require({json.dumps(str(typescript_path))});
const source = fs.readFileSync({json.dumps(str(settings_path))}, "utf8");
const compiled = ts.transpileModule(source, {{
  compilerOptions: {{ module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 }},
}}).outputText;
const moduleValue = {{ exports: {{}} }};
new Function("exports", "module", "require", compiled)(moduleValue.exports, moduleValue, require);
const {{ DEFAULT_ANOMALY_SIMULATION_SETTINGS: defaults, updateAnomalyPeriodWeight: update }} = moduleValue.exports;
for (const [key, value] of [["shortTodayWeight", 70], ["shortFiveDayWeight", 50], ["shortTwentyDayWeight", 50]]) {{
  const next = update(defaults, key, value);
  const total = next.shortTodayWeight + next.shortFiveDayWeight + next.shortTwentyDayWeight;
  if (next[key] !== value) throw new Error(`${{key}} was not independently selected`);
  if (total !== 100) throw new Error(`${{key}} total was ${{total}}`);
  if (next.shortTodayWeight < 30 || next.shortTodayWeight > 70) throw new Error("today out of range");
  if (next.shortFiveDayWeight < 20 || next.shortFiveDayWeight > 50) throw new Error("5d out of range");
  if (next.shortTwentyDayWeight < 10 || next.shortTwentyDayWeight > 50) throw new Error("20d out of range");
}}
"""
    completed = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_static_only_simulation_uses_the_deployed_anomaly_profile_instead_of_failing_on_browser_settings() -> None:
    client = _read("public-web/src/api/client.ts")
    simulation = _read("public-web/src/pages/public/SimulationPage.tsx")

    assert "export const PUBLIC_API_IS_STATIC_ONLY = SHOULD_USE_STATIC_FIRST" in client
    assert "PUBLIC_API_IS_STATIC_ONLY" in simulation
    assert "? defaultAnomalySettings" in simulation
    assert ": committedAnomalySettings" in simulation
    assert "anomalySimulationRiskWeights(simulationAnomalySettings)" in simulation
    assert "anomalySimulationScoreParameters(simulationAnomalySettings)" in simulation
    assert "|| candidatePolicyQuery.isPending" in simulation
    assert "scoreRevision > 0" in simulation
    assert "&& !candidatePolicyQuery.isPending" in simulation
    assert "&& !parameterDefaultsQuery.isPending" in simulation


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
