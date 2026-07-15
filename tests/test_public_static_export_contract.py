from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPORT_SCRIPT = ROOT / "scripts" / "export_public_pages_static_snapshots.ps1"
REFRESH_SCRIPT = ROOT / "scripts" / "refresh_public_web_static_data.ps1"
BUILD_SCRIPT = ROOT / "scripts" / "build_public_pages_bundle.ps1"
DEPLOY_SCRIPT = ROOT / "scripts" / "deploy_public_pages_bundle.ps1"
ENV_DEPLOY_SCRIPT = ROOT / "scripts" / "deploy_public_pages_from_env.ps1"
DAILY_DEPLOY_SCRIPT = ROOT / "scripts" / "daily_public_pages_deploy.ps1"
QUICK_TUNNEL_DEPLOY_SCRIPT = ROOT / "scripts" / "deploy_public_pages_quick_tunnel.ps1"
ENV_EXAMPLE = ROOT / "public_pages.deploy.env.example"
PACKAGE_JSON = ROOT / "public-web" / "package.json"
ROUTE_GENERATOR = ROOT / "public-web" / "scripts" / "generate-route-shells.mjs"
ADSENSE_APPLY_SCRIPT = ROOT / "public-web" / "scripts" / "apply-adsense-artifacts.mjs"
ADSENSE_APPLY_WRAPPER = ROOT / "scripts" / "apply_public_pages_adsense_from_env.ps1"
VALIDATOR = ROOT / ".workbench" / "sites" / "kiwom-public-web" / "validators" / "validate_public_web_service.ps1"


def _iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat()


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _write_static_fixture(
    data_root: Path,
    *,
    candle_count: int = 20,
    scanner_age_hours: int = 0,
    longterm_age_days: int = 0,
    scanner_is_stale: bool = False,
    longterm_freshness_status: str = "fresh",
    chart_latest_age_days: int = 0,
) -> None:
    now = datetime.now(timezone.utc).astimezone()
    scanner_as_of = (now - timedelta(hours=scanner_age_hours)).isoformat()
    longterm_as_of = (now - timedelta(days=longterm_age_days)).isoformat()
    codes = ("000001", "000002")
    rows = [
        {
            "code": code,
            "name": f"Stock {index}",
            "group_key": "group",
            "signal_state": "NEUTRAL",
            "pattern_name": "WEAK_MIXED",
            "primary_chart_state": "WEAK_MIXED",
            "scanned_at": scanner_as_of,
            "total_score": 50 + index,
            "rs_score": 40 + index,
            "quality_score": 30 + index,
            "pattern_score": 20 + index,
            "signal_reasons": ["validated fixture reason"],
        }
        for index, code in enumerate(codes, start=1)
    ]
    _write_json(
        data_root / "scan-snapshot.json",
        {
            "snapshot": {
                "scanned_at": scanner_as_of,
                "total_scanned": len(rows),
                "snapshot_is_stale": scanner_is_stale,
            },
            "filters": {},
            "rows": rows,
        },
    )
    _write_json(
        data_root / "longterm-summary.json",
        {
            "snapshot_scanned_at": longterm_as_of,
            "updated_at": longterm_as_of,
            "freshness_status": longterm_freshness_status,
            "candidates": [],
            "themes": [],
        },
    )
    _write_json(
        data_root / "longterm-evidence.json",
        {
            "counts": {
                "candidates": 0,
                "core_review": 0,
                "watch_review": 0,
                "risk_review": 0,
                "data_check": 0,
                "score_input_ready": 0,
                "official_but_not_ready": 0,
                "watch_only": 0,
            }
        },
    )
    _write_json(data_root / "longterm-theme-map.json", {"themes": []})
    _write_json(data_root / "longterm-taxonomy.json", {})
    _write_json(data_root / "shortterm-simulation-summary.json", {})
    _write_json(data_root / "anomaly-summary.json", {"source_note": "normal--range"})

    stock_exports: list[dict[str, object]] = []
    for row in rows:
        code = str(row["code"])
        _write_json(data_root / "stocks" / f"{code}.json", row)
        candles = [
            {
                "date": (now.date() - timedelta(days=chart_latest_age_days + candle_count - day)).isoformat(),
                "open": 100,
                "high": 102,
                "low": 99,
                "close": 101,
                "volume": 1000,
            }
            for day in range(1, candle_count + 1)
        ]
        _write_json(
            data_root / "stocks" / f"{code}-chart.json",
            {"code": code, "name": row["name"], "period": 120, "candles": candles},
        )
        stock_exports.append(
            {
                "code": code,
                "detail": f"data/stocks/{code}.json",
                "chart": f"data/stocks/{code}-chart.json",
                "detail_bytes": (data_root / "stocks" / f"{code}.json").stat().st_size,
                "chart_bytes": (data_root / "stocks" / f"{code}-chart.json").stat().st_size,
            }
        )

    generated_at = _iso_now()
    data_as_of = {"scanner": scanner_as_of, "longterm": longterm_as_of}
    deployment_contract = {
        "version": 1,
        "expected_stock_count": 2,
        "min_scan_rows": 2,
        "stock_detail_limit": 2000,
        "allow_partial_stock_details": False,
        "scanner_max_age_hours": 72,
        "longterm_max_age_days": 7,
        "total_stock_count": 2,
        "successful_detail_count": 2,
        "chart_count": 2,
        "generated_at": generated_at,
        "data_as_of": data_as_of,
        "warning_count": 0,
    }
    _write_json(
        data_root / "manifest.json",
        {
            "schema_version": 2,
            "generated_at": generated_at,
            "data_as_of": data_as_of,
            "total_stock_count": 2,
            "successful_detail_count": 2,
            "chart_count": 2,
            "warning_count": 0,
            "scan_rows": 2,
            "min_scan_rows": 2,
            "stock_detail_limit": 2000,
            "chart_period": 120,
            "scan_snapshot_scanned_at": scanner_as_of,
            "longterm_snapshot_scanned_at": longterm_as_of,
            "stock_exports": stock_exports,
            "warnings": [],
            "preserved_files": ["data/anomaly-summary.json"],
            "deployment_contract": deployment_contract,
        },
    )


def _run_validator(data_root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(VALIDATOR),
            "-ProjectRoot",
            str(ROOT),
            "-DataRoot",
            str(data_root),
            "-StaticDataOnly",
            "-MinScanRows",
            "2",
            "-ExpectedStockCount",
            "2",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def test_scripts_define_atomic_full_export_and_production_defaults() -> None:
    export_script = EXPORT_SCRIPT.read_text(encoding="utf-8")
    refresh_script = REFRESH_SCRIPT.read_text(encoding="utf-8")
    build_script = BUILD_SCRIPT.read_text(encoding="utf-8")
    deploy_script = DEPLOY_SCRIPT.read_text(encoding="utf-8")
    env_deploy_script = ENV_DEPLOY_SCRIPT.read_text(encoding="utf-8")
    daily_deploy_script = DAILY_DEPLOY_SCRIPT.read_text(encoding="utf-8")
    quick_tunnel_deploy_script = QUICK_TUNNEL_DEPLOY_SCRIPT.read_text(encoding="utf-8")
    env_example = ENV_EXAMPLE.read_text(encoding="utf-8")
    package_json = PACKAGE_JSON.read_text(encoding="utf-8")
    route_generator = ROUTE_GENERATOR.read_text(encoding="utf-8")
    adsense_apply_script = ADSENSE_APPLY_SCRIPT.read_text(encoding="utf-8")
    adsense_apply_wrapper = ADSENSE_APPLY_WRAPPER.read_text(encoding="utf-8")
    validator = VALIDATOR.read_text(encoding="utf-8")

    assert "[int]$StockDetailLimit = 2000" in export_script
    assert "[int]$MinScanRows = 900" in export_script
    assert ".data-staging-" in export_script
    assert ".data-backup-" in export_script
    assert "Recover-PublicDataSwapState" in export_script
    assert "[System.IO.Directory]::Move" in export_script
    assert "Remove-Item -LiteralPath $publicDataRoot" not in export_script
    assert export_script.index("-DataRoot $stagingDataRoot") < export_script.index("\n    Publish-StagedData\n")
    assert "deployment_contract" in export_script
    assert "total_stock_count" in export_script
    assert "successful_detail_count" in export_script
    assert "chart_count" in export_script
    assert "warning_count" in export_script
    assert "data_as_of" in export_script
    assert "anomaly-summary.json" in export_script

    assert '[string]$DeploymentMode = "production"' in refresh_script
    assert "[int]$StockDetailLimit = 2000" in refresh_script
    assert "[int]$ExpectedStockCount = 948" in refresh_script
    assert "Production refreshes require AllowPartialStockDetails=0." in refresh_script
    assert "Freshness is a hard refresh gate." in refresh_script

    assert deploy_script.index("$buildScript @buildArgs") < deploy_script.index("& npx @deployArgs")
    assert "[ValidateSet(\"preview\", \"production\")]" in deploy_script
    assert 'Production deploys require Branch=main' in deploy_script
    assert 'Preview deploys require a non-main branch' in deploy_script
    assert "Requested deploy branch must match the current Git branch" in deploy_script
    assert "requires a clean worktree unless -CommitDirty" in deploy_script
    assert "StockDetailLimit = 2000" in build_script
    assert "validate_public_web_service.ps1" in build_script
    assert build_script.index("& powershell -NoProfile") < build_script.index("npm run build")
    assert build_script.index("npm run build") < build_script.index("npm run verify:adsense:google")
    assert "scanner_max_age_hours = 72" in export_script
    assert "longterm_max_age_days = 7" in export_script
    assert "PRODUCTION_EXPECTED_STOCK_COUNT = 948" in route_generator
    assert "manifest must disable partial stock details" in route_generator
    assert "longterm-summary.json must have freshness_status=fresh" in route_generator
    assert "verify-adsense-readiness.mjs --require-google-artifacts" in package_json

    assert 'KIWOM_PUBLIC_PAGES_DEPLOYMENT_MODE' in env_deploy_script
    assert 'KIWOM_PUBLIC_PAGES_BRANCH' in env_deploy_script
    assert "KIWOM_PUBLIC_PAGES_DEPLOYMENT_MODE=production" in env_example
    assert "KIWOM_PUBLIC_PAGES_BRANCH=main" in env_example
    assert "KIWOM_PUBLIC_PAGES_STOCK_DETAIL_LIMIT=2000" in env_example
    assert "KIWOM_PUBLIC_PAGES_ALLOW_PARTIAL_STOCK_DETAILS=0" in env_example
    assert "[int]$StockDetailLimit = 2000" in daily_deploy_script
    assert 'DeploymentMode = "production"' in daily_deploy_script
    assert 'DeploymentMode = "preview"' in quick_tunnel_deploy_script
    assert "upsertAdSenseMeta" in adsense_apply_script
    assert "upsertAdSenseScript" not in adsense_apply_script
    assert '"- global script: absent"' in adsense_apply_script
    assert "[System.IO.File]::WriteAllText($indexPath, $indexBefore" in adsense_apply_wrapper

    assert "[int]$ExpectedStockCount = 948" in validator
    assert "Get-ProhibitedJsonString" in validator
    assert "Get-ValidCandleCount" in validator


def test_failed_export_keeps_existing_data_and_removes_staging(tmp_path: Path) -> None:
    public_root = tmp_path / "public-web" / "public"
    data_root = public_root / "data"
    sentinel = data_root / "sentinel.json"
    _write_json(sentinel, {"state": "keep"})
    _write_json(data_root / "anomaly-summary.json", {"state": "keep"})

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(EXPORT_SCRIPT),
            "-ProjectRoot",
            str(tmp_path),
            "-ApiBase",
            "http://127.0.0.1:1",
            "-DeploymentMode",
            "preview",
            "-ExpectedStockCount",
            "2",
            "-MinScanRows",
            "2",
            "-StockDetailLimit",
            "2000",
            "-SkipApiEnsure",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode != 0
    assert json.loads(sentinel.read_text(encoding="utf-8")) == {"state": "keep"}
    assert not list(public_root.glob(".data-staging-*"))
    assert not list(public_root.glob(".data-backup-*"))


def test_interrupted_swap_backup_is_restored_before_export_attempt(tmp_path: Path) -> None:
    public_root = tmp_path / "public-web" / "public"
    backup_root = public_root / f".data-backup-{'a' * 32}"
    sentinel = backup_root / "sentinel.json"
    _write_json(sentinel, {"state": "recover"})

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(EXPORT_SCRIPT),
            "-ProjectRoot",
            str(tmp_path),
            "-ApiBase",
            "http://127.0.0.1:1",
            "-DeploymentMode",
            "preview",
            "-ExpectedStockCount",
            "2",
            "-MinScanRows",
            "2",
            "-StockDetailLimit",
            "2000",
            "-SkipApiEnsure",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode != 0
    recovered = public_root / "data" / "sentinel.json"
    assert json.loads(recovered.read_text(encoding="utf-8")) == {"state": "recover"}
    assert not list(public_root.glob(".data-staging-*"))


def test_validator_accepts_complete_fresh_contract_and_normal_double_hyphen(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)

    result = _run_validator(data_root)

    assert result.returncode == 0, result.stdout + result.stderr


def test_validator_blocks_manifest_count_mismatch(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["successful_detail_count"] = 1
    _write_json(manifest_path, manifest)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "successful_detail_count" in result.stdout + result.stderr


def test_validator_blocks_non_numeric_scanner_score(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    snapshot_path = data_root / "scan-snapshot.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot["rows"][0]["total_score"] = "not-a-number"
    _write_json(snapshot_path, snapshot)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "snapshot row field 'total_score' must be numeric" in result.stdout + result.stderr


def test_validator_blocks_non_numeric_stock_detail_score(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    detail_path = data_root / "stocks" / "000001.json"
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    detail["total_score"] = "not-a-number"
    _write_json(detail_path, detail)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "stock detail 000001 field 'total_score' must be numeric" in result.stdout + result.stderr


def test_validator_blocks_missing_stock_file_from_complete_set(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    (data_root / "stocks" / "000002.json").unlink()

    result = _run_validator(data_root)

    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert "detail files count must equal scan_rows" in output
    assert "stocks/000002.json" in output


def test_validator_blocks_fewer_than_twenty_valid_candles(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, candle_count=19)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "valid candles" in result.stdout + result.stderr


def test_validator_blocks_stale_chart_candles(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, chart_latest_age_days=8)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "latest candle is inconsistent" in result.stdout + result.stderr


def test_validator_blocks_detail_that_does_not_match_scanner_row(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    detail_path = data_root / "stocks" / "000001.json"
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    detail["total_score"] = 99
    _write_json(detail_path, detail)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "does not match scanner numeric field 'total_score'" in result.stdout + result.stderr


def test_validator_blocks_scanner_at_or_beyond_72_hours(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, scanner_age_hours=73)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "scanner data is stale" in result.stdout + result.stderr


def test_validator_blocks_scanner_marked_stale_by_api(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, scanner_is_stale=True)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "scanner snapshot is marked stale" in result.stdout + result.stderr


def test_validator_blocks_longterm_at_or_beyond_seven_days(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, longterm_age_days=8)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "longterm data is stale" in result.stdout + result.stderr


def test_validator_blocks_non_fresh_longterm_status(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, longterm_freshness_status="snapshot_stale")

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "longterm summary must have freshness_status=fresh" in result.stdout + result.stderr


def test_validator_blocks_exact_placeholder_value_without_raw_double_hyphen_false_positive(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    anomaly_path = data_root / "anomaly-summary.json"
    _write_json(anomaly_path, {"normal": "normal--range", "placeholder": "--"})

    result = _run_validator(data_root)

    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert "prohibited placeholder" in output
    assert "normal--range" not in output


def test_validator_blocks_embedded_korean_not_ready_phrase(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    not_ready = "".join(chr(codepoint) for codepoint in (0xC900, 0xBE44, 0x20, 0xC548, 0xB428))
    _write_json(data_root / "anomaly-summary.json", {"message": f"state: {not_ready}"})

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "prohibited placeholder" in result.stdout + result.stderr


def test_validator_allows_domain_readiness_label(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    evidence_path = data_root / "longterm-evidence.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["groups"] = [{"key": "official_but_not_ready", "label": "Official but not ready", "count": 0}]
    _write_json(evidence_path, evidence)

    result = _run_validator(data_root)

    assert result.returncode == 0, result.stdout + result.stderr
