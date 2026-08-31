from __future__ import annotations

import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_common_settings_are_the_only_public_parameter_editor() -> None:
    common_settings = _read("ui-shared/components/PublicParameterSettings.tsx")
    lead_lag_terms = _read("ui-shared/utils/rsLeadLagTerms.ts")
    anomaly_workspace = _read("ui-shared/components/PublicAnomalyWorkspace.tsx")
    control_shell = _read("ui-shared/components/PublicControlShell.tsx")

    for label in (
        "당일 거래량 비중",
        "5일 평균 거래량 비중",
        "20일 평균 거래량 비중",
        "공매도 거래량 흐름",
        "공매도 거래대금 비중",
        "거래대금 40일 대비",
        "공매도 근거",
        "대차잔고 변화",
        "최대 감점",
        "감점 민감도",
    ):
        assert label in common_settings
    assert "riskRangeScale" in common_settings

    for label in (
        "구형 비교점수(호환용)",
        "선행·후행 점수",
        "구성 지표 비중",
        "선행 가산 한도",
        "후행 가산 한도",
    ):
        assert label in common_settings
    for label in ("선행 점수", "후행 점수"):
        assert label in lead_lag_terms
    assert "RS_LEAD_LAG_SETTINGS_EVENT" in common_settings
    assert "writeRsLeadLagSettings" in common_settings
    assert "anomalySettingsPanel" not in anomaly_workspace
    assert "settings={" not in anomaly_workspace
    assert "settings?: ReactNode" not in control_shell
    assert "public-control-settings" not in control_shell
    assert not (ROOT / "ui-shared/components/AnomalySimulationSettingsEditor.tsx").exists()
    for stylesheet in (
        _read("public-web/src/styles/global.css"),
        _read("KIWOMWEB/src/styles/global.css"),
    ):
        assert "anomaly-score-settings" not in stylesheet
        assert "anomaly-formula-editor" not in stylesheet
        assert "anomaly-weight-controls" not in stylesheet


def test_rs_route_selects_the_lead_lag_editor_without_mounting_a_duplicate() -> None:
    layout = _read("public-web/src/app/AppLayout.tsx")
    page = _read("public-web/src/pages/public/RsLeaderboardPage.tsx")
    workspace = _read("ui-shared/components/RsLeadLagWorkspace.tsx")

    assert "showLegacyRsFormula={!isRsRoute}" in layout
    assert "rsLeadLagDefaults={deployedRsLeadLagSettings}" in layout
    assert "showSettings={false}" in page
    assert "showSettings = true" in workspace
    assert "showSettings ? <WeightSettings" in workspace


def test_public_pages_read_the_central_contract_without_mount_writes() -> None:
    scanner = _read("public-web/src/pages/public/ScannerPage.tsx")
    simulation = _read("public-web/src/pages/public/SimulationPage.tsx")
    local_scanner = _read("KIWOMWEB/src/pages/public-safe/ScanPage.tsx")
    rs_workspace = _read("ui-shared/components/RsLeaderboardWorkspace.tsx")

    for source in (scanner, simulation, local_scanner, rs_workspace):
        assert "readPublicParameterSettings" in source
    for source in (scanner, local_scanner):
        assert "writeSharedRsScoreSettings" not in source
    for source in (scanner, simulation):
        assert "writeAnomalySimulationSettings" not in source
    assert "SCANNER_PARAMETER_PROFILE_STORAGE_KEY" not in scanner
    assert "window.localStorage.setItem" not in scanner
    assert "readSharedRsScoreSettings" not in rs_workspace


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


def test_central_settings_migrate_implicit_rs_values_and_propagate_explicit_changes() -> None:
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
  readPublicParameterSettings: read,
  commitPublicParameterSettings: commit,
  restorePublicParameterSettings: restore,
}} = settingsModule;
const defaults = {{
  ...base,
  rs: {{ ...base.rs, gapWeight: 60, similarityWeight: 40, scoreMax: 80 }},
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
if (initial.rs.gapWeight !== 60 || initial.rs.similarityWeight !== 40 || initial.rs.scoreMax !== 80) {{
  throw new Error("implicit legacy RS values replaced deployed defaults");
}}
const changed = commit({{
  rs: {{ gapWeight: 70, similarityWeight: 30 }},
  anomaly: {{
    ...initial.anomaly,
    shortTodayWeight: 60,
    shortFiveDayWeight: 25,
    shortTwentyDayWeight: 15,
    shortVolumeFlowWeight: 60,
    shortValueRatioWeight: 20,
    shortValueSpikeWeight: 20,
  }},
}}, defaults, "profile-new");
if (events !== 1) throw new Error(`expected one change event, received ${{events}}`);
const explicit = read(defaults, "profile-later");
if (explicit.rs.gapWeight !== 70 || explicit.rs.similarityWeight !== 30 || explicit.rs.scoreMax !== 80) {{
  throw new Error("explicit RS override or deployed score_max was not preserved");
}}
if (
  explicit.anomaly.shortTodayWeight !== 60
  || explicit.anomaly.shortVolumeFlowWeight !== 60
  || explicit.anomaly.shortValueRatioWeight !== 20
  || explicit.anomaly.shortValueSpikeWeight !== 20
  || !changed.customActive.anomaly
) {{
  throw new Error("explicit anomaly override was not propagated");
}}
restore(initial, "profile-new");
if (events !== 2) throw new Error(`expected restore event, received ${{events}}`);
const restored = read(defaults, "profile-new");
if (restored.rs.gapWeight !== 60 || restored.anomaly.shortTodayWeight !== 50) {{
  throw new Error("cancel restore did not recover the opening settings");
}}
if (restored.customActive.rs || restored.customActive.anomaly) {{
  throw new Error("cancel restore retained explicit override flags");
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
