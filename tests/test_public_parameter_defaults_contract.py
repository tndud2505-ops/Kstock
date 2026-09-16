from __future__ import annotations

import hashlib
import json
import subprocess
import pytest
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from domains.risk.premarket_parameter_policy import (
    build_public_parameter_defaults,
    load_premarket_parameter_config,
)
from domains.strategy_parameters.profile_search import (
    build_default_longterm_profile,
    build_default_shortterm_profile,
)
from domains.strategy_parameters.runtime_profile import (
    KST,
    build_shared_promotion_metadata,
    build_runtime_profile_from_harness,
    config_fingerprint,
    profile_fingerprint,
    write_runtime_profile_atomic,
)

from scripts.export_trading_parameter_defaults import (
    export_parameter_defaults,
    validate_public_parameter_defaults,
)
from domains.strategy_parameters.selection_artifact import current_scheduler_inputs
from scripts.verify_autotrade_score_basis_harness import verify_profile_parity


ROOT = Path(__file__).resolve().parents[1]
CHECKED_IN_ARTIFACT = (
    ROOT / "public-web" / "public" / "data" / "parameter-defaults.json"
)


def _all_keys(value: object) -> list[str]:
    keys: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            keys.append(str(key))
            keys.extend(_all_keys(child))
    elif isinstance(value, list):
        for child in value:
            keys.extend(_all_keys(child))
    return keys


def test_export_matches_canonical_builder_and_fingerprint(tmp_path: Path) -> None:
    output_path = tmp_path / "parameter-defaults.json"
    exported = export_parameter_defaults(output_path)
    persisted = json.loads(output_path.read_text(encoding="utf-8"))
    expected = build_public_parameter_defaults()

    assert exported == expected
    assert persisted == expected
    assert persisted["schema_version"] == 2
    assert persisted["config_fingerprint"] == expected["config_fingerprint"]
    validate_public_parameter_defaults(persisted)
    assert persisted["anomaly"]["max_penalty"] == 0
    assert persisted["shortterm"]["score"]["anomaly_max_penalty"] == 0



def _deployment_fixture(tmp_path: Path, monkeypatch, weights=None):
    from scripts import generate_candidate_score_deployment_profile as generator
    from domains.strategy_parameters.deployment_profile import build_deployment_runtime_profile, write_sealed_deployment_score_profile
    from scripts.market_data_lifecycle import latest_completed_session_date
    now = datetime.now(KST)
    selected = weights or {"lead_lag": 45, "chart_type": 10, "trend_structure": 30, "quality": 15}
    monkeypatch.setenv("KSTOCK_SOURCE_COMMIT", "a" * 40)
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context: {
        "schema_version": 1, "score_model_version": "candidate-four-factor-v1", "weights": selected,
        "rationale": ["Fixture"], "uses_account_state": False, "orders_authorized": False, "generator_model": "gpt-test",
    })
    scan = json.dumps({"scanned_at": now.isoformat(), "as_of_date": latest_completed_session_date(now),
                       "items": [{"code": "000001", "gap20": 2}]}).encode()
    seal = generator.generate_deployment_profile(scan, source_commit="a" * 40, now=now)
    path = tmp_path / "deployment.json"
    write_sealed_deployment_score_profile(seal, path)
    return path, build_deployment_runtime_profile(seal, session_date=now.date(), generated_at=now)


def test_valid_automatic_runtime_profile_becomes_public_effective_defaults(tmp_path: Path, monkeypatch) -> None:
    seal_path, runtime = _deployment_fixture(tmp_path, monkeypatch)
    output = export_parameter_defaults(tmp_path / "defaults.json", deployment_profile_path=seal_path)
    assert output["selection"]["status"] == "deployment_gpt_profile_applied"
    assert output["shortterm"]["score"]["outer"] == runtime["lanes"]["shortterm"]["profile"]["outer_weights"]
    assert output["selection"]["effective_profile_id"] == runtime["profile_fingerprint"]
    assert output["anomaly"]["max_penalty"] == 0
    assert output["shortterm"]["score"]["anomaly_max_penalty"] == 0
    validate_public_parameter_defaults(output)


def test_public_export_does_not_materialize_private_scheduler_state(tmp_path: Path, monkeypatch) -> None:
    seal_path, runtime = _deployment_fixture(tmp_path, monkeypatch)
    active = tmp_path / "active.json"
    exported = export_parameter_defaults(tmp_path / "defaults.json", runtime_profile_path=active, deployment_profile_path=seal_path)
    assert not active.exists()
    assert exported["selection"]["effective_profile_id"] == runtime["profile_fingerprint"]


def test_weekly_selection_cannot_replace_deployment_profile_in_public_defaults(tmp_path: Path, monkeypatch) -> None:
    seal_path, runtime = _deployment_fixture(tmp_path, monkeypatch)
    weekly = tmp_path / "weekly.json"
    weekly.write_text(json.dumps({"selected_weights": {"rs": 10, "pattern": 10, "quality": 80}}), encoding="utf-8")
    output = export_parameter_defaults(tmp_path / "defaults.json", runtime_profile_path=weekly,
        harness_report_path=weekly, deployment_profile_path=seal_path)
    assert output["selection"]["effective_profile_id"] == runtime["profile_fingerprint"]
    assert json.loads(weekly.read_text(encoding="utf-8"))["selected_weights"]["quality"] == 80
    assert load_premarket_parameter_config()["daily_overlay"]["weekly_search_enabled"] is False

def test_existing_trading_harness_verifies_runtime_consumer_and_site_parity(tmp_path: Path, monkeypatch) -> None:
    seal_path, runtime = _deployment_fixture(tmp_path, monkeypatch)
    active = tmp_path / "active.json"
    write_runtime_profile_atomic(runtime, path=active)
    data_root = tmp_path / "data"
    defaults_path = data_root / "parameter-defaults.json"
    defaults = export_parameter_defaults(defaults_path, runtime_profile_path=active, deployment_profile_path=seal_path)
    manifest = {"deployment_contract": {"parameter_profile": {
        "effective_profile_id": defaults["selection"]["effective_profile_id"],
        "shortterm_profile_fingerprint": defaults["selection"]["shortterm_profile_fingerprint"],
        "public_artifact_sha256": hashlib.sha256(defaults_path.read_bytes()).hexdigest(),
    }}}
    (data_root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    state = {"runtime_parameter_consumer_profile_fingerprint": runtime["profile_fingerprint"],
             "candidate_score_weights": runtime["lanes"]["shortterm"]["profile"]["outer_weights"]}
    result = verify_profile_parity(api_state=state, active_profile_path=active, public_data_root=data_root)
    assert result["weights"] == state["candidate_score_weights"]
    assert result["orders_submitted"] == 0
    state["candidate_score_weights"] = {"lead_lag": 40, "chart_type": 10, "trend_structure": 35, "quality": 15}
    with pytest.raises(ValueError, match="outer weights mismatch"):
        verify_profile_parity(api_state=state, active_profile_path=active, public_data_root=data_root)
    state.pop("runtime_parameter_consumer_profile_fingerprint")
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        verify_profile_parity(api_state=state, active_profile_path=active, public_data_root=data_root)

def test_same_config_with_different_runtime_profiles_changes_public_version(tmp_path: Path, monkeypatch) -> None:
    first_path, first = _deployment_fixture(tmp_path / "first", monkeypatch)
    second_path, second = _deployment_fixture(tmp_path / "second", monkeypatch,
        weights={"lead_lag": 40, "chart_type": 15, "trend_structure": 30, "quality": 15})
    one = export_parameter_defaults(tmp_path / "one.json", deployment_profile_path=first_path)
    two = export_parameter_defaults(tmp_path / "two.json", deployment_profile_path=second_path)
    assert first["config_fingerprint"] == second["config_fingerprint"]
    assert one["selection"]["effective_profile_id"] != two["selection"]["effective_profile_id"]
    assert one["shortterm"]["score"]["outer"] != two["shortterm"]["score"]["outer"]


def test_public_defaults_exclude_account_and_live_order_values() -> None:
    payload = build_public_parameter_defaults()
    keys = {key.lower() for key in _all_keys(payload)}

    assert payload["public_scope"] == {
        "account_values_included": False,
        "live_order_controls_included": False,
    }
    assert not any(key.endswith("_krw") for key in keys)
    assert "account_equity_krw" not in keys
    assert "reference_equity_krw" not in keys
    assert "orders" not in keys
    assert "positions" not in keys
    validate_public_parameter_defaults(payload)


def test_exported_artifact_matches_safe_automatic_fallback_default(
    tmp_path: Path,
) -> None:
    expected = build_public_parameter_defaults()
    exported = export_parameter_defaults(tmp_path / "parameter-defaults.json")

    validate_public_parameter_defaults(exported)
    assert exported == expected
    assert exported["selection"]["effective_profile_id"] == expected["profile_id"]
    assert exported["selection"]["source"] == "config/premarket_parameter_policy.json"
    assert exported["selection"]["status"] == (
        "checked_in_fallback_automatically_applied"
    )
    assert exported["shortterm"]["score"]["outer"] == expected["shortterm"]["score"]["outer"]
    assert exported["shortterm"]["trade"]["wait_now_tolerance_pct"] == 0.0
    assert exported["longterm"]["score"]["industry_turnaround_weight"] == 60
    assert exported["longterm"]["score"]["stock_recovery_weight"] == 25
    assert exported["longterm"]["score"]["liquidity_stability_weight"] == 15
    assert exported["anomaly"]["score_parameters"] == {
        "short_today_weight": 50.0,
        "short_5d_weight": 30.0,
        "short_flow_weight": 85.0,
        "short_value_ratio_weight": 15.0,
        "short_value_spike_weight": 15.0,
        "risk_range_scale": 1.0,
    }


def test_static_export_paths_publish_the_same_parameter_profile() -> None:
    python_exporter = (
        ROOT / "scripts" / "export_public_pages_static_snapshots.py"
    ).read_text(encoding="utf-8")
    powershell_exporter = (
        ROOT / "scripts" / "export_public_pages_static_snapshots.ps1"
    ).read_text(encoding="utf-8")

    assert "runtime_profile_path=(" in python_exporter
    assert '"active_trading_parameter_profile.json"' in python_exporter
    assert '"public_artifact": "data/parameter-defaults.json"' in python_exporter
    assert "export_public_pages_static_snapshots.py" in powershell_exporter
    assert powershell_exporter.count("& $pythonPath @exportArgs") == 1
    assert "export_trading_parameter_defaults.py" not in powershell_exporter
    assert "--runtime-profile-path" not in powershell_exporter
    assert 'public_artifact = "data/parameter-defaults.json"' not in powershell_exporter
    assert "export_parameter_defaults(" in python_exporter
    assert "config_fingerprint" in python_exporter
    assert "config_fingerprint" not in powershell_exporter


def test_public_ui_consumes_profile_defaults_with_safe_fallbacks() -> None:
    static_fallback = (
        ROOT / "public-web" / "src" / "api" / "staticFallback.ts"
    ).read_text(encoding="utf-8")
    scanner = (
        ROOT / "public-web" / "src" / "pages" / "public" / "ScannerPage.tsx"
    ).read_text(encoding="utf-8")
    public_parameter_types = (
        ROOT / "ui-shared" / "types" / "publicParameters.ts"
    ).read_text(encoding="utf-8")
    rs_page = (
        ROOT / "public-web" / "src" / "pages" / "public" / "RsLeaderboardPage.tsx"
    ).read_text(encoding="utf-8")
    app_layout = (
        ROOT / "public-web" / "src" / "app" / "AppLayout.tsx"
    ).read_text(encoding="utf-8")
    common_settings = (
        ROOT / "ui-shared" / "components" / "PublicParameterSettings.tsx"
    ).read_text(encoding="utf-8")
    common_settings_store = (
        ROOT / "ui-shared" / "utils" / "publicParameterSettings.ts"
    ).read_text(encoding="utf-8")

    assert 'fetchStaticJson<PublicParameterDefaults>("/data/parameter-defaults.json")' in static_fallback
    assert not (ROOT / "public-web/src/pages/public/SimulationPage.tsx").exists()
    assert "parameterDefaults?.profile_id" in scanner
    assert "parameterDefaults?.config_fingerprint" in scanner
    assert "parameterDefaults?.selection.effective_profile_id" in scanner
    assert "parameterDefaults?.selection.status" in scanner
    assert "parameterDefaults?.shortterm.score.outer.lead_lag" in scanner
    assert "parameterDefaults?.shortterm.score.outer.chart_type" in scanner
    assert "parameterDefaults?.shortterm.score.outer.trend_structure" in scanner
    assert "validated_runtime_profile_automatically_applied" in public_parameter_types
    assert "gap_weight: number;" in public_parameter_types
    assert "similarity_weight: number;" in public_parameter_types
    assert "DailyLeadLagWorkspace" in rs_page
    assert "SCANNER_PARAMETER_PROFILE_STORAGE_KEY" not in scanner
    assert "?? snapshotMeta?.weights?.lead_lag ?? DEFAULT_MAIN_WEIGHTS.lead_lag" in scanner
    assert "loadStaticParameterDefaults" in app_layout
    assert "publicParameterSettingsFromDefaults(parameterDefaults)" in app_layout
    assert "defaults={deployedParameterSettings}" in app_layout
    assert "resetPublicParameterSettings(deployedDefaults, profileFingerprint)" in common_settings
    assert "readPublicParameterSettings(deployedDefaults, profileFingerprint)" in common_settings
    assert "publicParameterSettingsFromDefaults" in common_settings_store


def test_public_parameter_settings_follow_screen_order_and_explain_data_gates() -> None:
    common_settings = (
        ROOT / "ui-shared" / "components" / "PublicParameterSettings.tsx"
    ).read_text(encoding="utf-8")

    group_titles = [
        'title="후보 종합점수"',
        'title="차트 유형 점수표"',
        'title="품질 세부 기준"',
        'title="공매도·대차 감점"',
    ]
    positions = [common_settings.index(title) for title in group_titles]
    assert positions == sorted(positions)
    assert "const [isOpen, setIsOpen] = useState(false);" in common_settings
    assert '<details className="public-parameter-group">' in common_settings
    assert '<details className="public-parameter-group" open>' not in common_settings
    assert "네 항목 합계는 100%로 자동 조정" in common_settings

    for token in (
        "PublicInfoHint",
        "분류된 차트 유형 자체",
        "혼조·약세, 과열·이격, 해당 없음은 기본 가점 0점입니다.",
        "이동평균 기울기와 이격은 거래 품질이 아니라 추세·가격 위치에서만 반영합니다.",
        "이 브라우저에서 바꾼 값은 공개 비교점수에만 적용됩니다.",
    ):
        assert token in common_settings
    assert "PARAMETER_SCOPES" not in common_settings


def test_public_parameter_changes_reach_every_affected_screen_and_simulation_query() -> None:
    common_store = (
        ROOT / "ui-shared" / "utils" / "publicParameterSettings.ts"
    ).read_text(encoding="utf-8")
    scanner = (
        ROOT / "public-web" / "src" / "pages" / "public" / "ScannerPage.tsx"
    ).read_text(encoding="utf-8")
    anomaly_workspace = (
        ROOT / "ui-shared" / "components" / "PublicAnomalyWorkspace.tsx"
    ).read_text(encoding="utf-8")

    assert "PUBLIC_PARAMETER_SETTINGS_EVENT" in common_store
    assert "announcePublicParameterSettingsChange" in common_store
    assert "window.dispatchEvent(new Event(PUBLIC_PARAMETER_SETTINGS_EVENT))" in common_store

    for screen in (scanner, anomaly_workspace):
        assert "PUBLIC_PARAMETER_SETTINGS_EVENT" in screen
        assert "addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT" in screen
    assert not (ROOT / "public-web/src/pages/public/SimulationPage.tsx").exists()


def test_public_parameter_weight_groups_rebalance_to_one_hundred_percent() -> None:
    settings_path = ROOT / "ui-shared" / "utils" / "userScore.ts"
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
const {{ rebalanceWeightMap: rebalance }} = moduleValue.exports;
function assertGroup(group, expected, label) {{
  const total = Object.values(group).reduce((sum, value) => sum + value, 0);
  if (total !== 100) throw new Error(`${{label}} total was ${{total}}`);
  if (JSON.stringify(group) !== JSON.stringify(expected)) {{
    throw new Error(`${{label}} was ${{JSON.stringify(group)}}`);
  }}
}}
assertGroup(rebalance({{ rs: 50, chart: 35, quality: 15 }}, "rs", 70), {{ rs: 70, chart: 21, quality: 9 }}, "main");
assertGroup(rebalance({{ atr: 25, gap20: 25, gap60: 25, vol_ratio: 25 }}, "atr", 50), {{ atr: 50, gap20: 17, gap60: 17, vol_ratio: 16 }}, "quality");
assertGroup(rebalance({{ gapWeight: 70, similarityWeight: 30 }}, "gapWeight", 80), {{ gapWeight: 80, similarityWeight: 20 }}, "rs");
assertGroup(rebalance({{ shortTodayWeight: 50, shortFiveDayWeight: 30, shortTwentyDayWeight: 20 }}, "shortTodayWeight", 70), {{ shortTodayWeight: 70, shortFiveDayWeight: 18, shortTwentyDayWeight: 12 }}, "period");
assertGroup(rebalance({{ shortFlowWeight: 85, loanBalanceWeight: 15 }}, "shortFlowWeight", 60), {{ shortFlowWeight: 60, loanBalanceWeight: 40 }}, "composite");
"""
    completed = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_public_longterm_and_anomaly_use_authoritative_compact_scores() -> None:
    longterm = (
        ROOT / "ui-shared" / "components" / "LongTermStockWorkspace.tsx"
    ).read_text(encoding="utf-8")
    anomaly = (
        ROOT / "ui-shared" / "components" / "PublicAnomalyWorkspace.tsx"
    ).read_text(encoding="utf-8")
    common_settings = (
        ROOT / "ui-shared" / "components" / "PublicParameterSettings.tsx"
    ).read_text(encoding="utf-8")

    assert "numberValue(candidate.longterm_score)" in longterm
    assert "industryTurnaround: 60" in longterm
    assert "stockRecovery: 25" in longterm
    assert "liquidityStability: 15" in longterm
    assert "stockRecovery: 45" not in longterm
    assert "위험점수 / 추천 감점" in anomaly
    assert "수급 관찰점수" not in anomaly
    assert "점수 산정 가능" not in anomaly
    assert 'title="공매도·대차 감점"' in common_settings
    assert 'label="공개 비교 최대 감점"' in common_settings
    assert 'label="오늘"' not in anomaly
    assert 'label="대차잔고"' not in anomaly
