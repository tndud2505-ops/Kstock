from __future__ import annotations

import json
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
        "pattern": 25.0,
        "quality": 15.0,
    }
    shortterm["rs_parameters"]["gap_weight"] = 65
    shortterm["rs_parameters"]["similarity_weight"] = 35
    shortterm["quality_parameters"]["volume_weight"] = 40
    shortterm["minimum_total_score"] = 52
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
        "pattern": 25.0,
        "quality": 15.0,
    }
    assert exported["shortterm"]["score"]["rs"]["gap_weight"] == 65
    assert (
        exported["shortterm"]["score"]["quality"]["component_weights"]["volume"]
        == 40
    )
    assert exported["shortterm"]["trade"]["minimum_total_score"] == 52
    assert exported["longterm"]["score"]["industry_turnaround_weight"] == 60
    assert exported["longterm"]["trade"]["watch_score"] == 56
    assert exported["longterm"]["trade"]["maximum_positions"] == 8
    assert exported["anomaly"]["max_penalty"] == 7.0
    assert exported["anomaly"]["score_parameters"] == {
        "short_today_weight": 60.0,
        "short_5d_weight": 30.0,
        "short_flow_weight": 90.0,
        "risk_range_scale": 1.2,
    }
    assert set(exported["anomaly"]) == {
        "risk_scoring_version",
        "max_penalty",
        "score_parameters",
        "public_fields",
    }
    validate_public_parameter_defaults(exported)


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
            "quality": 15.0,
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
        ("alpha", 60.0, 25.0),
        ("beta", 45.0, 40.0),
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


def test_checked_in_artifact_matches_safe_automatic_fallback_default() -> None:
    persisted = json.loads(CHECKED_IN_ARTIFACT.read_text(encoding="utf-8-sig"))
    expected = build_public_parameter_defaults()

    validate_public_parameter_defaults(persisted)
    assert persisted == expected
    assert persisted["selection"]["effective_profile_id"] == expected["profile_id"]
    assert persisted["selection"]["source"] == "config/premarket_parameter_policy.json"
    assert persisted["selection"]["status"] == (
        "checked_in_fallback_automatically_applied"
    )
    assert persisted["shortterm"]["score"]["outer"] == expected["shortterm"]["score"]["outer"]
    assert persisted["shortterm"]["trade"]["wait_now_tolerance_pct"] == 0.0
    assert persisted["longterm"]["score"]["industry_turnaround_weight"] == 60
    assert persisted["longterm"]["score"]["stock_recovery_weight"] == 25
    assert persisted["longterm"]["score"]["liquidity_stability_weight"] == 15
    assert persisted["anomaly"]["score_parameters"] == {
        "short_today_weight": 50.0,
        "short_5d_weight": 30.0,
        "short_flow_weight": 85.0,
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
    assert "export_trading_parameter_defaults.py" in powershell_exporter
    assert "--runtime-profile-path" in powershell_exporter
    assert 'public_artifact = "data/parameter-defaults.json"' in powershell_exporter
    assert "config_fingerprint" in python_exporter
    assert "config_fingerprint" in powershell_exporter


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
        ROOT / "ui-shared" / "components" / "RsLeaderboardWorkspace.tsx"
    ).read_text(encoding="utf-8")

    assert 'fetchStaticJson<PublicParameterDefaults>("/data/parameter-defaults.json")' in static_fallback
    assert "parameterDefaults.shortterm.score.outer.rs" in simulation
    assert "parameterDefaults.shortterm.score.quality.component_weights.volume" in simulation
    assert "const appliedWeights: PublicUserScoreWeights = parameterDefaults" in simulation
    assert "const fallbackMainWeights: PublicUserScoreWeights = parameterDefaults" in simulation
    assert ": DEFAULT_MAIN_WEIGHTS" in simulation
    assert "화면 초기값 RS" in simulation
    assert "별도 3개월 연구값 · 실매매 미적용" in simulation
    assert "화면 성과 1개월 · 가중치 선택 3개월" not in simulation
    assert "parameterDefaults.profile_id" in scanner
    assert "parameterDefaults.config_fingerprint" in scanner
    assert "parameterDefaults.selection.effective_profile_id" in scanner
    assert "parameterDefaults.selection.status" in scanner
    assert "parameterDefaults?.shortterm.score.rs?.gap_weight" in scanner
    assert "parameterDefaults?.shortterm.score.rs?.similarity_weight" in scanner
    assert "...baselineRsSettings" in scanner
    assert "주간 검증값" in scanner
    assert "검증 기본값" in scanner
    assert "기본값은 갭 70%, 유사도 30%입니다." not in scanner
    assert "주간 검증값" in simulation
    assert "검증 기본값" in simulation
    assert "validated_runtime_profile_automatically_applied" in public_parameter_types
    assert "gap_weight: number;" in public_parameter_types
    assert "similarity_weight: number;" in public_parameter_types
    assert "loadStaticParameterDefaults" in rs_page
    assert "parameterDefaultsQuery.data?.shortterm.score.rs?.gap_weight" in rs_page
    assert "parameterDefaultsQuery.data?.shortterm.score.rs?.similarity_weight" in rs_page
    assert "defaultRsSettings={deployedRsDefaults}" in rs_page
    assert "...resolvedDefaultRsSettings" in rs_workspace
    assert "배포 기본값: 20일 수익률 격차" in rs_workspace
    assert "기본값은 갭 70%, 유사도 30%입니다." not in rs_workspace
    assert "SCANNER_PARAMETER_PROFILE_STORAGE_KEY" in scanner
    assert "?? snapshotMeta?.weights?.rs ?? 50" in scanner


def test_public_longterm_and_anomaly_use_authoritative_compact_scores() -> None:
    longterm = (
        ROOT / "ui-shared" / "components" / "LongTermStockWorkspace.tsx"
    ).read_text(encoding="utf-8")
    anomaly = (
        ROOT / "ui-shared" / "components" / "PublicAnomalyWorkspace.tsx"
    ).read_text(encoding="utf-8")
    anomaly_editor = (
        ROOT / "ui-shared" / "components" / "AnomalySimulationSettingsEditor.tsx"
    ).read_text(encoding="utf-8")

    assert "numberValue(candidate.longterm_score)" in longterm
    assert "industryTurnaround: 60" in longterm
    assert "stockRecovery: 25" in longterm
    assert "liquidityStability: 15" in longterm
    assert "stockRecovery: 45" not in longterm
    assert "수급 관찰점수" in anomaly
    assert "적용 감점" in anomaly
    assert "최대 감점" in anomaly_editor
    assert 'label="오늘"' not in anomaly
    assert 'label="대차잔고"' not in anomaly
