from __future__ import annotations

import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_common_settings_are_the_only_public_parameter_editor() -> None:
    common_settings = _read("ui-shared/components/PublicParameterSettings.tsx")
    anomaly_workspace = _read("ui-shared/components/PublicAnomalyWorkspace.tsx")
    control_shell = _read("ui-shared/components/PublicControlShell.tsx")

    for label in (
        "차트 점수 계산 원리",
        "추세·가격 위치 계산 원리",
        "ATR 점수 구간",
        "1. 거래량 기간",
        "2. 공매도 근거",
        "3. 최종 위험점수",
        "공개 비교 최대 감점",
    ):
        assert label in common_settings
    assert "차트 유형 점수표" not in common_settings
    assert 'value="current"' not in common_settings
    assert "riskRangeScale" not in common_settings
    assert "anomalySettingsPanel" not in anomaly_workspace
    assert "settings={" not in anomaly_workspace
    assert "settings?: ReactNode" not in control_shell
    assert "public-control-settings" not in control_shell
    assert not (ROOT / "ui-shared/components/AnomalySimulationSettingsEditor.tsx").exists()
    for stylesheet in (
        _read("public-web/src/styles/global.css"),
    ):
        assert "anomaly-score-settings" not in stylesheet
        assert "anomaly-formula-editor" not in stylesheet
        assert "anomaly-weight-controls" not in stylesheet


def test_public_pages_read_the_central_contract_without_mount_writes() -> None:
    scanner = _read("public-web/src/pages/public/ScannerPage.tsx")

    assert "readPublicParameterSettings" in scanner
    assert "writeSharedRsScoreSettings" not in scanner
    assert "writeAnomalySimulationSettings" not in scanner
    assert "SCANNER_PARAMETER_PROFILE_STORAGE_KEY" not in scanner
    assert "window.localStorage.setItem" not in scanner
    assert not (ROOT / "public-web/src/pages/public/SimulationPage.tsx").exists()
    assert not (ROOT / "ui-shared/components/RsLeaderboardWorkspace.tsx").exists()


def test_anomaly_storage_reads_are_side_effect_free_and_explicit_overrides_survive_profiles() -> None:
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
const {{
  ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY: key,
  DEFAULT_ANOMALY_SIMULATION_SETTINGS: defaults,
  readAnomalySimulationSettings: read,
  writeAnomalySimulationSettings: write,
}} = moduleValue.exports;
const values = new Map();
let writes = 0;
global.window = {{
  localStorage: {{
    getItem: (name) => values.has(name) ? values.get(name) : null,
    setItem: (name, value) => {{ writes += 1; values.set(name, value); }},
  }},
}};
const fallback = {{ ...defaults, shortTodayWeight: 60, shortFiveDayWeight: 25, shortTwentyDayWeight: 15 }};
const first = read(fallback, "profile-a");
if (writes !== 0) throw new Error(`read wrote ${{writes}} storage values`);
if (first.shortTodayWeight !== 60) throw new Error("missing storage did not use deployed defaults");
values.set(key, JSON.stringify({{
  schemaVersion: 3,
  profileFingerprint: "old-profile",
  settings: {{ ...defaults, shortTodayWeight: 70 }},
}}));
const legacy = read(fallback, "profile-a");
if (writes !== 0) throw new Error("legacy migration wrote during read");
if (legacy.shortTodayWeight !== 60) throw new Error("implicit legacy value overrode deployed defaults");
write({{ ...defaults, shortTodayWeight: 70, riskRangeScale: 1.2 }}, "profile-a", true);
const explicit = read(fallback, "profile-b");
if (explicit.shortTodayWeight !== 70 || explicit.riskRangeScale !== 1.2) {{
  throw new Error("explicit override did not survive a deployment profile change");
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


def test_risk_range_scale_is_limited_to_reviewed_profiles() -> None:
    settings = _read("ui-shared/utils/anomalySimulationSettings.ts")

    assert "riskRangeScale: 0.8 | 1 | 1.2" in settings
    assert "30 * normalized.riskRangeScale" in settings
    assert "40 * normalized.riskRangeScale" in settings
    assert "[0.8, 1, 1.2]" in settings


def test_central_settings_ignore_legacy_rs_and_propagate_four_factor_overrides() -> None:
    settings = _read("ui-shared/utils/publicParameterSettings.ts")
    component = _read("ui-shared/components/PublicParameterSettings.tsx")
    assert "rsScoreSettings" not in settings
    assert "PublicRsScoreSettings" not in settings
    assert '"lead_lag"' in component
    assert '"chart_type"' in component
    assert '"trend_structure"' in component
    assert '"quality"' in component
    settings_path = ROOT / "ui-shared" / "utils" / "publicParameterSettings.ts"
    typescript_path = ROOT / "public-web" / "node_modules" / "typescript"
    script = f"""
const fs = require("fs");
const path = require("path");
const ts = require({json.dumps(str(typescript_path))});
const cache = new Map();
function loadTs(fileName) {{
  const resolved = path.resolve(fileName);
  if (cache.has(resolved)) return cache.get(resolved).exports;
  const source = fs.readFileSync(resolved, "utf8");
  const compiled = ts.transpileModule(source, {{
    compilerOptions: {{ module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 }},
  }}).outputText;
  const moduleValue = {{ exports: {{}} }};
  cache.set(resolved, moduleValue);
  const localRequire = (request) => {{
    if (!request.startsWith(".")) return require(request);
    const target = path.resolve(path.dirname(resolved), request);
    return loadTs(fs.existsSync(target) ? target : `${{target}}.ts`);
  }};
  new Function("exports", "module", "require", compiled)(
    moduleValue.exports,
    moduleValue,
    localRequire,
  );
  return moduleValue.exports;
}}
const values = new Map();
let writes = 0;
let events = 0;
global.Event = class Event {{ constructor(type) {{ this.type = type; }} }};
global.window = {{
  localStorage: {{
    getItem: (name) => values.has(name) ? values.get(name) : null,
    setItem: (name, value) => {{ writes += 1; values.set(name, value); }},
  }},
  dispatchEvent: (event) => {{
    if (event.type === "kiwom:public-parameter-settings-change") events += 1;
  }},
}};
const settingsModule = loadTs({json.dumps(str(settings_path))});
const {{
  DEFAULT_PUBLIC_PARAMETER_SETTINGS: base,
  publicParameterSettingsFromDefaults: fromDefaults,
  readPublicParameterSettings: read,
  commitPublicParameterSettings: commit,
  restorePublicParameterSettings: restore,
}} = settingsModule;
const legacyPayload = JSON.parse(fs.readFileSync(
  {json.dumps(str(ROOT / 'public-web/public/data/parameter-defaults.json'))},
  "utf8",
));
legacyPayload.shortterm.score.outer = {{ rs: 50, pattern: 35, quality: 15 }};
const legacyDefaults = fromDefaults(legacyPayload);
if (JSON.stringify(legacyDefaults.mainWeights) !== JSON.stringify({{ lead_lag: 50, chart_type: 0, trend_structure: 35, quality: 15 }})) {{
  throw new Error(`legacy deployed weights were not migrated: ${{JSON.stringify(legacyDefaults.mainWeights)}}`);
}}
const defaults = {{
  ...base,
  mainWeights: {{ lead_lag: 40, chart_type: 15, trend_structure: 25, quality: 20 }},
  anomaly: {{ ...base.anomaly, shortTodayWeight: 50, shortFiveDayWeight: 30, shortTwentyDayWeight: 20 }},
}};
values.set("kiwom.rsScoreSettings.v1", JSON.stringify({{
  panelOpen: false,
  gapWeight: 70,
  similarityWeight: 30,
  scoreMax: 100,
}}));
const initial = read(defaults, "profile-new");
if (writes !== 0) throw new Error(`mount read wrote ${{writes}} values`);
values.set("kstock.public.chartScoreBasis.v1", "current");
if (initial.scoreBasis !== "comparison" || read(defaults).scoreBasis !== "comparison") {{
  throw new Error("new visitors or old stored choices returned to the retired basis");
}}
if (JSON.stringify(initial.mainWeights) !== JSON.stringify(defaults.mainWeights)) {{
  throw new Error("implicit legacy RS values replaced deployed defaults");
}}
const changed = commit({{
  mainWeights: {{ lead_lag: 50, chart_type: 10, trend_structure: 25, quality: 15 }},
  chartTypeScores: {{ ...initial.chartTypeScores, WEAK_MIXED: 12, EXTENDED: 4 }},
  anomaly: {{ maxPenalty: 6 }},
}}, defaults, "profile-new");
if (events !== 1) throw new Error(`expected one change event, received ${{events}}`);
const explicit = read(defaults, "profile-later");
if (JSON.stringify(explicit.mainWeights) !== JSON.stringify({{ lead_lag: 50, chart_type: 10, trend_structure: 25, quality: 15 }}) || !changed.customActive.score) {{
  throw new Error("explicit four-factor override was not preserved");
}}
if (
  explicit.anomaly.shortTodayWeight !== defaults.anomaly.shortTodayWeight
  || explicit.anomaly.shortVolumeFlowWeight !== defaults.anomaly.shortVolumeFlowWeight
  || explicit.anomaly.maxPenalty !== 6
  || explicit.chartTypeScores.WEAK_MIXED !== 12
  || explicit.chartTypeScores.EXTENDED !== 4
  || !changed.customActive.anomaly
) {{
  throw new Error("fixed anomaly internals or adjustable overrides were not preserved");
}}
restore(initial, "profile-new");
if (events !== 2) throw new Error(`expected restore event, received ${{events}}`);
const restored = read(defaults, "profile-new");
if (JSON.stringify(restored.mainWeights) !== JSON.stringify(defaults.mainWeights) || restored.anomaly.shortTodayWeight !== 50) {{
  throw new Error("cancel restore did not recover the opening settings");
}}
if (restored.customActive.score || restored.customActive.anomaly) {{
  throw new Error("cancel restore retained explicit override flags");
}}
const resetBasis = settingsModule.resetPublicParameterSettings(defaults, "profile-new");
if (resetBasis.scoreBasis !== "comparison" || resetBasis.customActive.score) {{
  throw new Error("reset restored the retired basis or lost default weights");
}}
const row = {{
  code: "013580", name: "fixture", rs_score: 80, lead_lag_score: 80,
  pattern_name: "BREAKOUT_READY",
  chart_type_score: 85, trend_structure_score: 91.25, pattern_score: 64.2,
  score_model_version: "candidate-four-factor-v1", quality_score: 44.66,
  rs_scoring_version: "industry-lead-lag-daily-role-max-v1",
  atr: 1.5, atr_definition: "wilder_true_range_14_v1", vol_ratio: 1.209,
}};
const scoreSettings = {{ ...base,
  scoreBasis: "current", // Keep testing the archived calculator independently of the public UI.
  mainWeights: {{ lead_lag: 50, chart_type: 10, trend_structure: 25, quality: 15 }},
  anomaly: {{ ...base.anomaly, maxPenalty: 0 }},
}};
const score = settingsModule.effectivePublicScore(row, scoreSettings);
const custom = settingsModule.effectivePublicScore(row, {{ ...scoreSettings, customActive: {{ score: true, anomaly: false }} }});
if (score.totalScore !== 78.01 || custom.totalScore === score.totalScore || custom.qualityScore === 44.66) {{
  throw new Error("custom quality inputs did not recalculate the four-factor score");
}}
const leadOnly = settingsModule.effectivePublicScore(row, {{ ...scoreSettings,
  mainWeights: {{ lead_lag: 100, chart_type: 0, trend_structure: 0, quality: 0 }},
  customActive: {{ score: true, anomaly: false }},
}});
if (leadOnly.totalScore !== 80 || leadOnly.anomalyPenalty !== 0) {{
  throw new Error("outer weights changed quality or zero-penalty policy");
}}
const missingRelationship = settingsModule.effectivePublicScore({{
  ...row,
  lead_lag_score: 0,
  lead_lag_status: "relationship_unconfirmed",
}}, {{ ...scoreSettings,
  mainWeights: {{ lead_lag: 100, chart_type: 0, trend_structure: 0, quality: 0 }},
}});
const confirmedZero = settingsModule.effectivePublicScore({{
  ...row,
  lead_lag_score: 0,
  lead_lag_status: "caught_up",
}}, {{ ...scoreSettings,
  mainWeights: {{ lead_lag: 100, chart_type: 0, trend_structure: 0, quality: 0 }},
}});
if (missingRelationship.totalScore !== 50 || confirmedZero.totalScore !== 0) {{
  throw new Error("missing-evidence neutral score hid or changed a confirmed zero");
}}
const detailModule = loadTs({json.dumps(str(ROOT / 'ui-shared/adapters/publicReadModels.ts'))});
const detail = detailModule.normalizePublicStockDetail(row);
if (detail.chart_type_score !== 85 || detail.trend_structure_score !== 91.25 || detail.lead_lag_score !== 80) {{
  throw new Error("detail lost independent scoring factors");
}}
const identity = loadTs({json.dumps(str(ROOT / 'ui-shared/utils/dailyLeadLagScore.ts'))});
if (!identity.hasCurrentCandidateScoreModel(detail)
  || identity.hasCurrentCandidateScoreModel({{ ...detail, rs_scoring_version: "legacy-rs" }})
  || identity.hasCurrentCandidateScoreModel({{ ...detail, score_model_version: null }})) {{
  throw new Error("stale-model scores could be presented as current four-factor scores");
}}
const customSettings = {{ ...scoreSettings, customActive: {{ score: true, anomaly: false }} }};
const untrusted = settingsModule.effectivePublicScore({{ ...row, atr_definition: "legacy" }}, customSettings);
const missing = settingsModule.effectivePublicScore({{ ...row, atr: null, atr_definition: null }}, customSettings);
if (untrusted.qualityScore === missing.qualityScore) throw new Error("numeric ATR was not consumed consistently with live scoring");
const userModule = loadTs({json.dumps(str(ROOT / 'ui-shared/utils/userScore.ts'))});
values.set(userModule.SHARED_USER_SCORE_STORAGE_KEY, JSON.stringify({{
  preset: "custom", customActive: true, mainWeights: scoreSettings.mainWeights,
  qualityWeights: {{ atr: 15, vol_ratio: 15, gap20: 35, gap60: 35 }},
}}));
const migrated = userModule.readSharedUserScoreState(scoreSettings.mainWeights);
if (Object.keys(migrated.qualityWeights).sort().join(",") !== "atr,vol_ratio"
  || migrated.qualityWeights.atr + migrated.qualityWeights.vol_ratio !== 100) {{
  throw new Error("legacy hidden quality keys still affect current sliders");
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


def test_central_settings_cancel_restores_the_opening_snapshot() -> None:
    component = _read("ui-shared/components/PublicParameterSettings.tsx")

    assert "openingSettingsRef" in component
    assert "sessionChangedRef" in component
    assert "restorePublicParameterSettings(openingSettings" in component
    assert "if (!rootRef.current?.contains(event.target as Node)) acceptAndClose();" in component
    assert 'if (event.key === "Escape") discardDraft();' in component
    assert 'className="public-parameter-settings-close" onClick={acceptAndClose}' in component
    assert 'className="public-parameter-settings-close" onClick={discardDraft}' in component
