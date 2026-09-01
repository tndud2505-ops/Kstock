from __future__ import annotations

import hashlib
import json
import subprocess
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



def test_valid_automatic_runtime_profile_becomes_public_effective_defaults(
    tmp_path: Path,
) -> None:
    config = load_premarket_parameter_config()
    shortterm = build_default_shortterm_profile(config)
    longterm = build_default_longterm_profile(config)
    shortterm["profile_id"] = "test-shortterm-runtime"
    shortterm["outer_weights"] = {
        "rs": 60.0,
        "pattern": 30.0,
        "quality": 10.0,
    }
    shortterm["rs_parameters"]["gap_weight"] = 65
    shortterm["rs_parameters"]["similarity_weight"] = 35
    shortterm["quality_parameters"]["volume_weight"] = 40
    shortterm["minimum_total_score"] = 53
    shortterm["max_penalty"] = 7.0
    shortterm["anomaly_parameters"]["short_window_weights"] = {
        "today": 60,
        "five_day": 30,
        "twenty_day": 10,
    }
    shortterm["anomaly_parameters"]["composite_weights"] = {
        "short_flow": 90,
        "loan_balance": 10,
    }
    shortterm["anomaly_parameters"]["short_ratio_risk_start_pct"] = 10
    shortterm["anomaly_parameters"]["short_ratio_risk_full_pct"] = 46
    shortterm["anomaly_parameters"]["short_value_ratio_risk_start_pct"] = 10
    shortterm["anomaly_parameters"]["short_value_ratio_risk_full_pct"] = 46
    shortterm["anomaly_parameters"]["short_value_multiple_risk_start"] = 2
    shortterm["anomaly_parameters"]["short_value_multiple_risk_full"] = 6.8
    shortterm["anomaly_parameters"]["loan_change_risk_start_pct"] = 10
    shortterm["anomaly_parameters"]["loan_change_risk_full_pct"] = 58
    longterm["profile_id"] = "test-longterm-runtime"
    longterm["outer_weights"] = {
        "industry_turnaround": 55,
        "stock_recovery": 30,
        "liquidity_stability": 15,
    }
    longterm["watch_score"] = 56
    longterm["maximum_positions"] = 8
    longterm["max_penalty"] = shortterm["max_penalty"]
    longterm["anomaly_parameters"] = deepcopy(
        shortterm["anomaly_parameters"]
    )
    evidence_fingerprint = "e" * 64
    promotion = {
        "status": "accepted",
        "live_apply_allowed": True,
        "blockers": [],
        "config_fingerprint": config_fingerprint(config),
        "evidence_fingerprint": evidence_fingerprint,
        **build_shared_promotion_metadata(shortterm, longterm),
        "lanes": {
            "shortterm": {
                "eligible": True,
                "selected_profile": shortterm,
                "selected_profile_fingerprint": profile_fingerprint(shortterm),
                "blockers": [],
            },
            "longterm": {
                "eligible": True,
                "selected_profile": longterm,
                "selected_profile_fingerprint": profile_fingerprint(longterm),
                "blockers": [],
            },
        },
    }
    now = datetime.now(KST)
    runtime_profile = build_runtime_profile_from_harness(
        {"automatic_promotion": promotion},
        config=config,
        session_date=now.date(),
        generated_at=now,
    )
    runtime_path = tmp_path / "active-trading-parameter-profile.json"
    write_runtime_profile_atomic(runtime_profile, path=runtime_path, config=config)
    output_path = tmp_path / "parameter-defaults.json"

    exported = export_parameter_defaults(
        output_path,
        runtime_profile_path=runtime_path,
    )

    assert exported["selection"]["status"] == (
        "validated_runtime_profile_automatically_applied"
    )
    assert exported["selection"]["effective_profile_id"] == (
        runtime_profile["profile_fingerprint"]
    )
    assert exported["shortterm"]["score"]["outer"] == {
        "rs": 60.0,
        "pattern": 30.0,
        "quality": 10.0,
    }
    assert exported["shortterm"]["score"]["rs"]["gap_weight"] == 65
    assert (
        exported["shortterm"]["score"]["quality"]["component_weights"]["volume"]
        == 40
    )
    assert exported["shortterm"]["trade"]["minimum_total_score"] == 53
    assert exported["longterm"]["score"]["industry_turnaround_weight"] == 60
    assert exported["longterm"]["trade"]["watch_score"] == 56
    assert exported["longterm"]["trade"]["maximum_positions"] == 8
    assert exported["anomaly"]["max_penalty"] == 7.0
    assert exported["anomaly"]["score_parameters"] == {
        "short_today_weight": 60.0,
        "short_5d_weight": 30.0,
        "short_flow_weight": 90.0,
        "short_value_ratio_weight": 15.0,
        "short_value_spike_weight": 15.0,
        "risk_range_scale": 1.2,
    }
    assert set(exported["anomaly"]) == {
        "risk_scoring_version",
        "max_penalty",
        "score_parameters",
        "public_fields",
    }
    validate_public_parameter_defaults(exported)


def test_missing_same_day_profile_is_materialized_once_for_site_and_trading(
    tmp_path: Path,
) -> None:
    runtime_path = tmp_path / "active_trading_parameter_profile.json"
    output_path = tmp_path / "parameter-defaults.json"

    exported = export_parameter_defaults(
        output_path,
        runtime_profile_path=runtime_path,
    )
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))

    assert runtime["session_date"] == datetime.now(KST).date().isoformat()
    assert runtime["parameter_refresh_mode"] == "premarket_safe_fallback"
    assert runtime["fallback_used"] is True
    assert exported["selection"]["effective_profile_id"] == runtime["profile_fingerprint"]
    assert exported["selection"]["shortterm_profile_fingerprint"] == (
        runtime["lanes"]["shortterm"]["profile_fingerprint"]
    )
    assert exported["shortterm"]["score"]["outer"] == (
        runtime["lanes"]["shortterm"]["profile"]["outer_weights"]
    )


def test_weekly_selection_artifact_drives_site_before_same_day_runtime_exists(
    tmp_path: Path,
) -> None:
    config = load_premarket_parameter_config()
    shortterm = build_default_shortterm_profile(config)
    longterm = build_default_longterm_profile(config)
    shortterm["profile_id"] = "weekly-shared-shortterm"
    shortterm["outer_weights"] = {
        "rs": 50.0,
        "pattern": 20.0,
        "quality": 30.0,
    }
    longterm["profile_id"] = "weekly-shared-longterm"
    promotion = {
        "status": "accepted",
        "live_apply_allowed": True,
        "blockers": [],
        "config_fingerprint": config_fingerprint(config),
        "evidence_fingerprint": "a" * 64,
        **build_shared_promotion_metadata(shortterm, longterm),
        "lanes": {
            "shortterm": {
                "eligible": True,
                "selected_profile": shortterm,
                "selected_profile_fingerprint": profile_fingerprint(shortterm),
                "blockers": [],
            },
            "longterm": {
                "eligible": True,
                "selected_profile": longterm,
                "selected_profile_fingerprint": profile_fingerprint(longterm),
                "blockers": [],
            },
        },
    }
    harness_input_path = tmp_path / "trading_parameter_harness_input.json"
    shortterm_base_path = tmp_path / "public_shortterm_simulation_base.json"
    harness_report_path = tmp_path / "trading_parameter_harness_latest.json"
    promotion_path = tmp_path / "trading_parameter_promotion_latest.json"
    harness_input_path.write_text(
        json.dumps({"generated_at": "ignored", "evidence": [1, 2, 3]}),
        encoding="utf-8",
    )
    shortterm_base_path.write_text('{"base": "fixture"}', encoding="utf-8")
    scheduler_inputs = current_scheduler_inputs(
        harness_input_path=harness_input_path,
        shortterm_base_path=shortterm_base_path,
    )
    sealed_promotion = {"schema_version": 1, "fingerprint": "b" * 64}
    now = datetime.now(KST)
    report = {
        "automatic_promotion": promotion,
        "promotion_artifact": sealed_promotion,
        "scheduler_inputs": scheduler_inputs,
        "scheduler_weekly_search_date": now.date().isoformat(),
    }
    harness_report_path.write_text(json.dumps(report), encoding="utf-8")
    promotion_path.write_text(json.dumps(sealed_promotion), encoding="utf-8")

    exported = export_parameter_defaults(
        tmp_path / "parameter-defaults.json",
        runtime_profile_path=tmp_path / "missing-runtime-profile.json",
        harness_report_path=harness_report_path,
        promotion_artifact_path=promotion_path,
        harness_input_path=harness_input_path,
        shortterm_base_path=shortterm_base_path,
    )
    expected_profile = build_runtime_profile_from_harness(
        report,
        config=config,
        session_date=now.date(),
        generated_at=now,
        source_report=str(harness_report_path),
    )

    assert exported["selection"]["effective_profile_id"] == expected_profile["profile_fingerprint"]
    assert exported["shortterm"]["score"]["outer"] == {
        "rs": 50.0,
        "pattern": 20.0,
        "quality": 30.0,
    }

def test_existing_trading_harness_verifies_runtime_consumer_and_site_parity(
    tmp_path: Path,
) -> None:
    config = load_premarket_parameter_config()
    shortterm = build_default_shortterm_profile(config)
    longterm = build_default_longterm_profile(config)
    shortterm["profile_id"] = "parity-shortterm"
    shortterm["outer_weights"] = {"rs": 50.0, "pattern": 20.0, "quality": 30.0}
    longterm["profile_id"] = "parity-longterm"
    promotion = {
        "status": "accepted",
        "live_apply_allowed": True,
        "blockers": [],
        "config_fingerprint": config_fingerprint(config),
        "evidence_fingerprint": "c" * 64,
        **build_shared_promotion_metadata(shortterm, longterm),
        "lanes": {
            "shortterm": {
                "eligible": True,
                "selected_profile": shortterm,
                "selected_profile_fingerprint": profile_fingerprint(shortterm),
                "blockers": [],
            },
            "longterm": {
                "eligible": True,
                "selected_profile": longterm,
                "selected_profile_fingerprint": profile_fingerprint(longterm),
                "blockers": [],
            },
        },
    }
    now = datetime.now(KST)
    runtime = build_runtime_profile_from_harness(
        {"automatic_promotion": promotion},
        config=config,
        session_date=now.date(),
        generated_at=now,
    )
    active_profile_path = tmp_path / "active_trading_parameter_profile.json"
    write_runtime_profile_atomic(runtime, path=active_profile_path, config=config)
    data_root = tmp_path / "data"
    data_root.mkdir()
    defaults_path = data_root / "parameter-defaults.json"
    defaults = export_parameter_defaults(
        defaults_path,
        runtime_profile_path=active_profile_path,
    )
    artifact_hash = hashlib.sha256(defaults_path.read_bytes()).hexdigest()
    manifest = {
        "deployment_contract": {
            "parameter_profile": {
                "effective_profile_id": defaults["selection"]["effective_profile_id"],
                "shortterm_profile_fingerprint": defaults["selection"]["shortterm_profile_fingerprint"],
                "public_artifact_sha256": artifact_hash,
            }
        }
    }
    (data_root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    api_state = {
        "data": {
            "candidate_score_weights": shortterm["outer_weights"],
            "premarket_parameter_policy": {
                "effective": {
                    "runtime_profile_fingerprint": runtime[
                        "profile_fingerprint"
                    ],
                }
            },
        }
    }

    parity = verify_profile_parity(
        api_state=api_state,
        active_profile_path=active_profile_path,
        public_data_root=data_root,
    )

    assert parity["profile_fingerprint"] == runtime["profile_fingerprint"]
    assert parity["weights"] == shortterm["outer_weights"]
    assert parity["orders_submitted"] == 0

def test_same_config_with_different_runtime_profiles_changes_public_version(
    tmp_path: Path,
) -> None:
    config = load_premarket_parameter_config()
    now = datetime.now(KST)

    def build_profile(*, suffix: str, rs: float, pattern: float) -> dict:
        shortterm = build_default_shortterm_profile(config)
        longterm = build_default_longterm_profile(config)
        shortterm["profile_id"] = f"shortterm-{suffix}"
        shortterm["outer_weights"] = {
            "rs": rs,
            "pattern": pattern,
            "quality": 10.0,
        }
        longterm["profile_id"] = f"longterm-{suffix}"
        promotion = {
            "status": "accepted",
            "live_apply_allowed": True,
            "blockers": [],
            "config_fingerprint": config_fingerprint(config),
            "evidence_fingerprint": "d" * 64,
            **build_shared_promotion_metadata(shortterm, longterm),
            "lanes": {
                "shortterm": {
                    "eligible": True,
                    "selected_profile": shortterm,
                    "selected_profile_fingerprint": profile_fingerprint(shortterm),
                    "blockers": [],
                },
                "longterm": {
                    "eligible": True,
                    "selected_profile": longterm,
                    "selected_profile_fingerprint": profile_fingerprint(longterm),
                    "blockers": [],
                },
            },
        }
        return build_runtime_profile_from_harness(
            {"automatic_promotion": promotion},
            config=config,
            session_date=now.date(),
            generated_at=now,
        )

    exported_profiles: list[dict] = []
    for suffix, rs, pattern in (
        ("alpha", 60.0, 30.0),
        ("beta", 50.0, 40.0),
    ):
        runtime_profile = build_profile(
            suffix=suffix,
            rs=rs,
            pattern=pattern,
        )
        runtime_path = tmp_path / f"runtime-{suffix}.json"
        output_path = tmp_path / f"parameter-defaults-{suffix}.json"
        write_runtime_profile_atomic(
            runtime_profile,
            path=runtime_path,
            config=config,
        )
        exported_profiles.append(
            export_parameter_defaults(
                output_path,
                runtime_profile_path=runtime_path,
            )
        )

    first, second = exported_profiles
    assert first["config_fingerprint"] == second["config_fingerprint"]
    assert (
        first["selection"]["effective_profile_id"]
        != second["selection"]["effective_profile_id"]
    )
    assert first["shortterm"]["score"]["outer"] != second["shortterm"]["score"]["outer"]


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
    simulation = (
        ROOT / "public-web" / "src" / "pages" / "public" / "SimulationPage.tsx"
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
    rs_workspace = (
        ROOT / "ui-shared" / "components" / "RsLeadLagWorkspace.tsx"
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
    assert "parameterDefaults.shortterm.score.outer.rs" in simulation
    assert "parameterDefaults.shortterm.score.quality.component_weights.volume" in simulation
    assert "readPublicParameterSettings" in simulation
    assert "setScoreCustomActive(sharedSettings.customActive.score)" in simulation
    assert "const fallbackMainWeights: PublicUserScoreWeights = parameterDefaults" in simulation
    assert ": DEFAULT_MAIN_WEIGHTS" in simulation
    assert "화면 성과 1개월 · 가중치 선택 3개월" not in simulation
    assert "parameterDefaults?.profile_id" in scanner
    assert "parameterDefaults?.config_fingerprint" in scanner
    assert "parameterDefaults?.selection.effective_profile_id" in scanner
    assert "parameterDefaults?.selection.status" in scanner
    assert "parameterDefaults?.shortterm.score.rs?.gap_weight" in scanner
    assert "parameterDefaults?.shortterm.score.rs?.similarity_weight" in scanner
    assert "rs: baselineRsSettings" in scanner
    assert "기본값은 갭 70%, 유사도 30%입니다." not in scanner
    assert "validated_runtime_profile_automatically_applied" in public_parameter_types
    assert "gap_weight: number;" in public_parameter_types
    assert "similarity_weight: number;" in public_parameter_types
    assert "fetchRsLeadLagManifest" in rs_page
    assert "fetchRsLeadLagIndustry" in rs_page
    assert "expectedIdentity={{ asOfDate: snapshotAsOfDate, universeFingerprint }}" in rs_page
    assert "showSettings={false}" in rs_page
    assert "loadStaticParameterDefaults" not in rs_page
    assert "rsLeadLagSettingsFromWireDefaults" in rs_workspace
    assert "readRsLeadLagSettings" in rs_workspace
    assert "RS_LEAD_LAG_SETTINGS_EVENT" in rs_workspace
    assert "WeightSettings" in rs_workspace
    assert "리더 대비 20일 수익률 격차" not in rs_workspace
    assert "일간수익률 상관" not in rs_workspace
    assert "SCANNER_PARAMETER_PROFILE_STORAGE_KEY" not in scanner
    assert "?? snapshotMeta?.weights?.rs ?? 50" in scanner
    assert "loadStaticParameterDefaults" in app_layout
    assert "publicParameterSettingsFromDefaults(parameterDefaults)" in app_layout
    assert "defaults={deployedParameterSettings}" in app_layout
    assert "showLegacyRsFormula={false}" in app_layout
    assert "rsLeadLagDefaults={deployedRsLeadLagSettings}" in app_layout
    assert "resetPublicParameterSettings(deployedDefaults, profileFingerprint)" in common_settings
    assert "readPublicParameterSettings(deployedDefaults, profileFingerprint)" in common_settings
    assert "writeRsLeadLagSettings" in common_settings
    assert "RS_LEAD_LAG_SETTINGS_EVENT" in common_settings
    assert "publicParameterSettingsFromDefaults" in common_settings_store


def test_public_parameter_settings_follow_screen_order_and_explain_data_gates() -> None:
    common_settings = (
        ROOT / "ui-shared" / "components" / "PublicParameterSettings.tsx"
    ).read_text(encoding="utf-8")

    group_titles = [
        'title="후보 종합점수"',
        'title="품질 세부 기준"',
        'title="구형 비교점수(호환용)"',
        'title="선행·후행 점수"',
        'title="구성 지표 비중"',
        'title="KSTOCK 연구용 위험 감점"',
    ]
    positions = [common_settings.index(title) for title in group_titles]
    assert positions == sorted(positions)
    assert "const [isOpen, setIsOpen] = useState(false);" in common_settings
    assert '<details className="public-parameter-group">' in common_settings
    assert '<details className="public-parameter-group" open>' not in common_settings
    assert "각 그룹 합계는 100%로 자동 조정됩니다." in common_settings

    for token in (
        "PublicInfoHint",
        "표준 상대강도(RS)가 아니며 선후행주 분석과도 별도입니다.",
        '<ParameterGroup title="구성 지표 비중"',
        "RS_LEAD_LAG_PRIMARY_WEIGHT_GROUP_KEYS",
        "선행·후행 점수는 즉시 재계산됩니다.",
        "가산 한도는 표 점수가 아니라 사용자 추천점수에만 적용됩니다.",
        "저장점수·자동매매·주문은 바뀌지 않습니다.",
        "미관측 값은 0으로 보지 않고 감점 범위를 줄입니다.",
        "순보유잔고 비중·과열종목 지정은 현재 미수집",
        "그룹 합계는 100%로 자동 조정됩니다.",
    ):
        assert token in common_settings
    assert "PARAMETER_SCOPES" not in common_settings


def test_public_recommendation_uses_lead_lag_score_and_keeps_legacy_rs_internal() -> None:
    scanner = (
        ROOT / "public-web" / "src" / "pages" / "public" / "ScannerPage.tsx"
    ).read_text(encoding="utf-8")
    local_scanner = (
        ROOT / "KIWOMWEB" / "src" / "pages" / "public-safe" / "ScanPage.tsx"
    ).read_text(encoding="utf-8")
    layout = (ROOT / "public-web" / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
    score_helper = (ROOT / "ui-shared" / "lib" / "rsLeadLag.ts").read_text(encoding="utf-8")
    user_score = (ROOT / "ui-shared" / "utils" / "userScore.ts").read_text(encoding="utf-8")

    for source in (scanner, local_scanner):
        assert "buildRsLeadLagDisplayScoreMap" in source
        assert "leadLagScoreByCode" in source
        assert '선후행주 점수' in source
        for retired_copy in ("저장 RS", "기존 RS 기준", "RS 점수"):
            assert retired_copy not in source
    assert "primaryScore" in scanner
    assert "showLegacyRsFormula={false}" in layout
    assert "buildRsLeadLagDisplayScoreMap" in score_helper
    assert "primaryScore" in user_score
    assert "excludeVolumeConfirmation" in user_score


def test_public_parameter_changes_reach_every_affected_screen_and_simulation_query() -> None:
    common_store = (
        ROOT / "ui-shared" / "utils" / "publicParameterSettings.ts"
    ).read_text(encoding="utf-8")
    scanner = (
        ROOT / "public-web" / "src" / "pages" / "public" / "ScannerPage.tsx"
    ).read_text(encoding="utf-8")
    rs_workspace = (
        ROOT / "ui-shared" / "components" / "RsLeaderboardWorkspace.tsx"
    ).read_text(encoding="utf-8")
    anomaly_workspace = (
        ROOT / "ui-shared" / "components" / "PublicAnomalyWorkspace.tsx"
    ).read_text(encoding="utf-8")
    simulation = (
        ROOT / "public-web" / "src" / "pages" / "public" / "SimulationPage.tsx"
    ).read_text(encoding="utf-8")

    assert "PUBLIC_PARAMETER_SETTINGS_EVENT" in common_store
    assert "announcePublicParameterSettingsChange" in common_store
    assert "window.dispatchEvent(new Event(PUBLIC_PARAMETER_SETTINGS_EVENT))" in common_store

    for screen in (scanner, rs_workspace, anomaly_workspace, simulation):
        assert "PUBLIC_PARAMETER_SETTINGS_EVENT" in screen
        assert "addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT" in screen

    for token in (
        "setCommittedRsSettings(sharedSettings.rs)",
        "setCommittedAnomalySettings(sharedSettings.anomaly)",
        "committedRsSettings",
        "committedAnomalySettings",
        "JSON.stringify(committedRsSettings)",
        "JSON.stringify(committedAnomalySettings)",
    ):
        assert token in simulation
    assert "공매도·대차 과거 이력 없음 · 감점 미적용" in simulation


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
    assert "KSTOCK 연구용 위험 감점" in anomaly
    assert "수급 관찰점수" not in anomaly
    assert "감점 적용" in anomaly
    assert 'title="KSTOCK 연구용 위험 감점"' in common_settings
    assert 'label="최대 감점"' in common_settings
    assert 'label="오늘"' not in anomaly
    assert 'label="대차잔고"' not in anomaly
