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
    assert "computePublicAnomalyPenalty" in settings
    assert "shortTwentyDayWeight" in settings
    assert "updateAnomalyPeriodWeight" in settings
    assert "displayAnomalyPenalty(row, anomalySettings)" in content
    assert "computePublicAnomalyPenalty(" in content
    assert "net_short_balance_weight" not in content
    assert "실매매에는 적용하지 않습니다." in workspace
    assert "/api/autotrade/" not in content
    for query_key in (
        "anomaly_short_today_weight",
        "anomaly_short_5d_weight",
        "anomaly_short_flow_weight",
        "anomaly_risk_range_scale",
    ):
        assert query_key in simulation_api


def test_public_simulation_api_serializes_the_selected_anomaly_risk_range() -> None:
    api_path = ROOT / "ui-shared" / "api" / "publicSimulationApi.ts"
    typescript_path = ROOT / "public-web" / "node_modules" / "typescript"
    script = f"""
const fs = require("fs");
const ts = require({json.dumps(str(typescript_path))});
const source = fs.readFileSync({json.dumps(str(api_path))}, "utf8");
const compiled = ts.transpileModule(source, {{
  compilerOptions: {{ module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 }},
}}).outputText;
const moduleValue = {{ exports: {{}} }};
new Function("exports", "module", "require", compiled)(moduleValue.exports, moduleValue, require);
let requestedPath = "";
const api = moduleValue.exports.createPublicSimulationApi((path) => {{ requestedPath = path; return Promise.resolve(null); }});
api.fetchShorttermSimulationSummary({{
  anomaly_score_parameters: {{
    short_window_weights: {{ short_today: 50, short_5d: 30, short_20d: 20 }},
    composite_weights: {{ short_flow: 85, loan_balance: 15 }},
    short_ratio_risk_start_pct: 10,
    short_ratio_risk_full_pct: 46,
    loan_change_risk_start_pct: 10,
    loan_change_risk_full_pct: 58,
    loan_requires_short_confirmation: true,
    net_short_balance_enabled: false,
  }},
}});
if (!requestedPath.includes("anomaly_risk_range_scale=1.2")) {{
  throw new Error(`risk range was not serialized: ${{requestedPath}}`);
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


def test_anomaly_weights_are_independent_and_normalized_only_for_calculation() -> None:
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
const {{ DEFAULT_ANOMALY_SIMULATION_SETTINGS: defaults, updateAnomalyPeriodWeight: update, anomalySimulationScoreParameters: toParameters, computePublicAnomalyPenalty: penalty }} = moduleValue.exports;
for (const [key, value] of [["shortTodayWeight", 70], ["shortFiveDayWeight", 50], ["shortTwentyDayWeight", 50]]) {{
  const next = update(defaults, key, value);
  if (next[key] !== value) throw new Error(`${{key}} was not independently selected`);
  if (next.shortTodayWeight < 0 || next.shortTodayWeight > 100) throw new Error("today out of range");
  if (next.shortFiveDayWeight < 0 || next.shortFiveDayWeight > 100) throw new Error("5d out of range");
  if (next.shortTwentyDayWeight < 0 || next.shortTwentyDayWeight > 100) throw new Error("20d out of range");
}}
const parameters = toParameters({{ ...defaults, shortTodayWeight: 60, shortFiveDayWeight: 60, shortTwentyDayWeight: 60, shortFlowWeight: 40, loanBalanceWeight: 60 }});
const periodTotal = Object.values(parameters.short_window_weights).reduce((sum, value) => sum + value, 0);
const compositeTotal = Object.values(parameters.composite_weights).reduce((sum, value) => sum + value, 0);
if (Math.abs(periodTotal - 100) > 0.001) throw new Error(`period total was ${{periodTotal}}`);
if (Math.abs(compositeTotal - 100) > 0.001) throw new Error(`composite total was ${{compositeTotal}}`);
const appliedPenalty = penalty({{ short_trade_ratio: 40, short_trade_ratio_5d: 40, short_trade_ratio_20d: 40, loan_change_5d_pct: 50 }}, {{ ...defaults, maxPenalty: 2 }});
if (appliedPenalty !== 2) throw new Error(`penalty was ${{appliedPenalty}}`);
const missingPenalty = penalty({{}}, {{ ...defaults, maxPenalty: 2 }});
if (missingPenalty !== null) throw new Error(`missing raw data must not apply a penalty: ${{missingPenalty}}`);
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
    assert "candidatePolicyQuery" not in simulation
    assert "scoreRevision > 0" in simulation
    assert "&& !parameterDefaultsQuery.isPending" in simulation


def test_local_scanner_preserves_the_backend_anomaly_penalty() -> None:
    scan_type = _read("KIWOMWEB/src/types/scan.ts")
    scan_page = _read("KIWOMWEB/src/pages/public-safe/ScanPage.tsx")

    assert "anomaly_risk_penalty?: number | null" in scan_type
    assert "baseScore - Math.max(0, row.anomaly_risk_penalty ?? 0)" in scan_page
    assert "공매도·대차 감점" in scan_page
    assert "/100" not in scan_page


def test_operator_surface_keeps_anomaly_risk_and_daily_cash_budget_separate() -> None:
    types = _read("KIWOMWEB/src/types/autotrade.ts")
    api = _read("KIWOMWEB/src/api/autotradeApi.ts")
    page = _read("KIWOMWEB/src/pages/operator/AutoTradePage.tsx")

    assert "AutoTradeAnomalyRiskWeights" in types
    assert "max_penalty: number" in types
    assert "AutoTradeDailyBuyBudget" in types
    assert "anomaly_risk_weights: options?.anomalyRiskWeights" in api
    assert "공매도·대차 감점 한도" in page
    assert "통합 위험점수" not in page
    assert "구성 비중" not in page
    assert "오늘 신규매수 예산 상한" in page
    assert "장세 강도와 계좌자산에 따라 자동 설정되는 집행 상한" in page
    assert "약한 장 30만원 이하" not in page
    assert "강한 장 70만원" not in page
