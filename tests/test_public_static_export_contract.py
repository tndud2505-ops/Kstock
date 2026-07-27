from __future__ import annotations

import json
import importlib.util
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
EXPORT_SCRIPT = ROOT / "scripts" / "export_public_pages_static_snapshots.ps1"
REFRESH_SCRIPT = ROOT / "scripts" / "refresh_public_web_static_data.ps1"
BUILD_SCRIPT = ROOT / "scripts" / "build_public_pages_bundle.ps1"
DEPLOY_SCRIPT = ROOT / "scripts" / "deploy_public_pages_bundle.ps1"
ENV_DEPLOY_SCRIPT = ROOT / "scripts" / "deploy_public_pages_from_env.ps1"
DAILY_DEPLOY_SCRIPT = ROOT / "scripts" / "daily_public_pages_deploy.ps1"
PYTHON_EXPORT_SCRIPT = ROOT / "scripts" / "export_public_pages_static_snapshots.py"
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


def _anomaly_fixture(*, collected_age_hours: int = 0, as_of_age_days: int = 0) -> dict[str, object]:
    now = datetime.now(timezone.utc).astimezone()
    collected_at = (now - timedelta(hours=collected_age_hours)).isoformat()
    as_of_date = (now - timedelta(days=as_of_age_days)).date().isoformat()
    return {
        "snapshot": {
            "as_of_date": as_of_date,
            "collected_at": collected_at,
            "source_note": "Kiwoom REST previous-close snapshot",
            "source": "kiwoom_rest",
            "source_api_ids": ["ka90012", "ka20068", "ka10014"],
            "freshness_status": "fresh",
            "universe_count": 2000,
            "collected_count": 2000,
            "excluded_count": 0,
            "calculation_version": "kiwoom-rest-anomaly-v1",
        },
        "loan_pressure": [
            {
                "code": "000001",
                "name": "Stock 1",
                "loan_balance": 1000,
                "loan_change_5d_pct": 4.2,
                "loan_repayment_qty": 50,
                "price_change_5d_pct": 1.3,
                "status": "loan balance increased",
                "summary_line": "verified lending snapshot",
            }
        ],
        "short_pressure": [
            {
                "code": "000002",
                "name": "Stock 2",
                "short_trade_qty": 300,
                "short_trade_ratio": 7.5,
                "volume_ratio": 1.4,
                "price_change_5d_pct": -0.8,
                "status": "short trading share observed",
                "summary_line": "verified short-sale snapshot",
            }
        ],
    }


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
    simulation_meta = {
        "snapshot_scanned_at": scanner_as_of,
        "simulation_filter_version": 3,
        "raw_row_count": 2,
        "raw_bullish_count": 2,
        "included_row_count": 2,
        "included_bullish_count": 2,
        "excluded_row_count": 0,
        "excluded_bullish_count": 0,
    }
    _write_json(data_root / "shortterm-simulation-summary.json", {"meta": simulation_meta})
    simulation_replay = {
        "schema_version": 2,
        "max_window": "1y",
        "meta": simulation_meta,
        "symbol_meta": [
            {"code": code, "name": f"Stock {index}", "group_key": "group", "rs_score": 70.0}
            for index, code in enumerate(codes, start=1)
        ],
        "replays": [
            {
                "code": code,
                "name": f"Stock {index}",
                "rows": [
                    {
                        "date": now.date().strftime("%Y%m%d"),
                        "open": 100.0,
                        "high": 102.0,
                        "low": 99.0,
                        "close": 101.0,
                        "trade_setup": "none",
                        "trade_side": "avoid",
                        "total_score": 50.0,
                        "pattern_score": 40.0,
                        "rs_score": 70.0,
                        "quality_score": 60.0,
                        "gap20": 1.5,
                        "gap60": 2.0,
                        "atr": 1.0,
                        "vol_ratio": 1.2,
                        "stop_loss": None,
                        "target_1": None,
                    }
                ],
            }
            for index, code in enumerate(codes, start=1)
        ],
    }
    simulation_replay_path = data_root / "simulation" / "shortterm-replay-fixture.json"
    _write_json(simulation_replay_path, simulation_replay)
    _write_json(data_root / "anomaly-summary.json", _anomaly_fixture())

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
    anomaly_collected_at = json.loads((data_root / "anomaly-summary.json").read_text(encoding="utf-8"))["snapshot"][
        "collected_at"
    ]
    data_as_of = {"scanner": scanner_as_of, "longterm": longterm_as_of, "anomaly": anomaly_collected_at}
    deployment_contract = {
        "version": 1,
        "expected_stock_count": 2,
        "min_scan_rows": 2,
        "stock_detail_limit": 2000,
        "allow_partial_stock_details": False,
        "scanner_max_age_hours": 72,
        "longterm_max_age_days": 7,
        "anomaly_max_age_hours": 96,
        "anomaly_max_as_of_age_days": 10,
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
            "simulation_replay": {
                "path": "data/simulation/shortterm-replay-fixture.json",
                "bytes": simulation_replay_path.stat().st_size,
                "schema_version": 2,
                "snapshot_scanned_at": scanner_as_of,
                "simulation_filter_version": 3,
                "included_bullish_count": 2,
                "symbol_count": 2,
                "replay_count": 2,
                "replay_row_count": 2,
            },
            "stock_exports": stock_exports,
            "warnings": [],
            "preserved_files": [],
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
    assert 'Save-JsonEndpoint -Path "/api/anomaly/summary"' in export_script
    assert '$preservedStaticFiles = @("anomaly-summary.json")' not in export_script
    assert "Assert-AnomalySummaryPayload" in export_script
    assert "$anomalyExpectedUniverseCount = 2000" in export_script
    assert "$anomalyMinShortCoverageRatio = 0.90" in export_script
    assert "universe_count must equal" in export_script
    assert "short-sale coverage below threshold" in export_script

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
    assert "-CommitDirty permits only generated public-web/public/data changes" in deploy_script
    assert "($output | Out-String).TrimEnd()" in deploy_script
    assert "StockDetailLimit = 2000" in build_script
    assert "validate_public_web_service.ps1" in build_script
    assert build_script.index("& powershell -NoProfile") < build_script.index("npm run build")
    assert build_script.index("npm run build") < build_script.index("npm run verify:adsense:google")
    assert "scanner_max_age_hours = 72" in export_script
    assert "longterm_max_age_days = 7" in export_script
    assert "anomaly_max_age_hours = 96" in export_script
    assert "anomaly_max_as_of_age_days = 10" in export_script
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


def test_successful_export_replaces_old_anomaly_with_validated_rest_snapshot(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc).astimezone()
    scanned_at = now.isoformat()
    codes = ("000001", "000002")
    rows = [
        {
            "code": code,
            "name": f"Stock {index}",
            "group_key": "group",
            "signal_state": "NEUTRAL",
            "pattern_name": "WEAK_MIXED",
            "primary_chart_state": "WEAK_MIXED",
            "scanned_at": scanned_at,
            "total_score": 50 + index,
            "rs_score": 40 + index,
            "quality_score": 30 + index,
            "pattern_score": 20 + index,
            "signal_reasons": ["validated fixture reason"],
        }
        for index, code in enumerate(codes, start=1)
    ]
    charts = {
        code: {
            "code": code,
            "name": row["name"],
            "period": 120,
            "candles": [
                {
                    "date": (now.date() - timedelta(days=19 - offset)).isoformat(),
                    "open": 100,
                    "high": 102,
                    "low": 99,
                    "close": 101,
                    "volume": 1000,
                }
                for offset in range(20)
            ],
        }
        for code, row in zip(codes, rows, strict=True)
    }
    simulation_meta = {
        "snapshot_scanned_at": scanned_at,
        "simulation_filter_version": 3,
        "raw_row_count": 2,
        "raw_bullish_count": 2,
        "included_row_count": 2,
        "included_bullish_count": 2,
        "excluded_row_count": 0,
        "excluded_bullish_count": 0,
    }
    simulation_base = {
        "schema_version": 2,
        "max_window": "1y",
        "meta": simulation_meta,
        "symbol_meta": [
            {"code": code, "name": row["name"], "group_key": "group", "rs_score": 70.0}
            for code, row in zip(codes, rows, strict=True)
        ],
        "replays": [
            {
                "code": code,
                "name": row["name"],
                "rows": [
                    {
                        "date": now.date().strftime("%Y%m%d"),
                        "open": 100.0,
                        "high": 102.0,
                        "low": 99.0,
                        "close": 101.0,
                        "trade_setup": "none",
                        "trade_side": "avoid",
                        "total_score": 50.0,
                        "pattern_score": 40.0,
                        "rs_score": 70.0,
                        "quality_score": 60.0,
                        "gap20": 1.5,
                        "gap60": 2.0,
                        "atr": 1.0,
                        "vol_ratio": 1.2,
                        "stop_loss": None,
                        "target_1": None,
                    }
                ],
            }
            for code, row in zip(codes, rows, strict=True)
        ],
    }
    payloads: dict[str, object] = {
        "/api/scan/snapshot": {
            "snapshot": {"scanned_at": scanned_at, "total_scanned": 2, "snapshot_is_stale": False},
            "filters": {},
            "rows": rows,
        },
        "/api/anomaly/summary": _anomaly_fixture(),
        "/api/simulation/shortterm/summary": {"meta": simulation_meta},
        "/api/simulation/shortterm/replay-base": simulation_base,
        "/api/longterm/summary": {
            "snapshot_scanned_at": scanned_at,
            "freshness_status": "fresh",
            "candidates": [],
            "themes": [],
        },
        "/api/longterm/taxonomy": {},
        "/api/longterm/theme-map": {"themes": []},
        "/api/longterm/evidence": {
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
    }
    for row in rows:
        code = str(row["code"])
        payloads[f"/api/stocks/{code}"] = row
        payloads[f"/api/stocks/{code}/chart"] = charts[code]

    class FixtureHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            payload = payloads.get(path)
            if payload is None:
                self.send_error(404)
                return
            body = json.dumps({"ok": True, "data": payload}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    validator_target = tmp_path / ".workbench" / "sites" / "kiwom-public-web" / "validators" / VALIDATOR.name
    validator_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(VALIDATOR, validator_target)
    public_data = tmp_path / "public-web" / "public" / "data"
    _write_json(public_data / "anomaly-summary.json", {"state": "old-fixture"})
    _write_json(public_data / "sentinel.json", {"state": "keep"})
    for code in codes:
        cache_path = tmp_path / "cache" / "daily" / f"{code}.pkl"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(b"fixture")

    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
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
                f"http://127.0.0.1:{server.server_port}",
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
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert result.returncode == 0, result.stdout + result.stderr
    published_anomaly = json.loads((public_data / "anomaly-summary.json").read_text(encoding="utf-8"))
    assert published_anomaly["snapshot"]["source"] == "kiwoom_rest"
    assert "news" not in published_anomaly
    assert json.loads((public_data / "sentinel.json").read_text(encoding="utf-8")) == {"state": "keep"}
    manifest = json.loads((public_data / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["preserved_files"] == []
    assert manifest["data_as_of"]["anomaly"] == published_anomaly["snapshot"]["collected_at"]
    anomaly_exports = [item for item in manifest["exports"] if item["path"] == "/api/anomaly/summary"]
    assert anomaly_exports == [
        {
            "path": "/api/anomaly/summary",
            "output": "data/anomaly-summary.json",
            "bytes": (public_data / "anomaly-summary.json").stat().st_size,
        }
    ]


def test_linux_export_writes_versioned_public_simulation_replay_from_public_endpoint(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("public_static_export_contract", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at = "2025-07-03T18:00:00+09:00"
    simulation_meta = {
        "snapshot_scanned_at": scanned_at,
        "simulation_filter_version": 3,
        "raw_row_count": 2,
        "raw_bullish_count": 2,
        "included_row_count": 2,
        "included_bullish_count": 2,
        "excluded_row_count": 0,
        "excluded_bullish_count": 0,
    }
    simulation_base = {
        "schema_version": 2,
        "max_window": "1y",
        "meta": simulation_meta,
        "symbol_meta": [
            {"code": "000001", "name": "Stock 1", "group_key": "group", "rs_score": 70.0},
            {"code": "000002", "name": "Stock 2", "group_key": "group", "rs_score": 68.0},
        ],
        "replays": [
            {
                "code": code,
                "name": f"Stock {index}",
                "rows": [
                    {
                        "date": "20250703",
                        "open": 100.0,
                        "high": 102.0,
                        "low": 99.0,
                        "close": 101.0,
                        "trade_setup": "none",
                        "trade_side": "avoid",
                        "total_score": 50.0,
                        "pattern_score": 40.0,
                        "rs_score": 70.0,
                        "quality_score": 60.0,
                        "gap20": 1.5,
                        "gap60": 2.0,
                        "atr": 1.0,
                        "vol_ratio": 1.2,
                        "stop_loss": None,
                        "target_1": None,
                    }
                ],
            }
            for index, code in enumerate(("000001", "000002"), start=1)
        ],
    }
    scan_rows = [
        {"code": "000001", "name": "Stock 1", "group_key": "group"},
        {"code": "000002", "name": "Stock 2", "group_key": "group"},
    ]

    def fake_fetch(_base: str, endpoint: str, _timeout: int):
        if endpoint == "/health":
            return {"ok": True}
        if endpoint == "/api/scan/snapshot":
            return {"snapshot": {"scanned_at": scanned_at}, "rows": scan_rows}
        if endpoint == "/api/anomaly/summary":
            return {"snapshot": {"collected_at": scanned_at}}
        if endpoint == "/api/simulation/shortterm/summary":
            return {"meta": simulation_meta}
        if endpoint == "/api/simulation/shortterm/replay-base":
            return simulation_base
        if endpoint == "/api/longterm/summary":
            return {"snapshot_scanned_at": scanned_at, "candidates": [{"code": "000001"}]}
        if endpoint in {"/api/longterm/taxonomy", "/api/longterm/theme-map", "/api/longterm/evidence"}:
            return {}
        if endpoint.startswith("/api/stocks/") and "/chart" in endpoint:
            code = endpoint.split("/")[3]
            return {"code": code, "candles": []}
        if endpoint.startswith("/api/stocks/"):
            return {"code": endpoint.rsplit("/", 1)[-1]}
        raise AssertionError(f"unexpected endpoint: {endpoint}")

    original_fetch = module._fetch_json
    original_validate = module.validate_public_data
    module._fetch_json = fake_fetch
    module.validate_public_data = lambda *_args, **_kwargs: {"ok": True}
    try:
        result = module.export_bundle(
            project_root=tmp_path,
            api_base="http://public-api.test",
            deployment_mode="production",
            stock_detail_limit=2,
            chart_period=120,
            min_scan_rows=2,
            expected_stock_count=2,
            timeout=1,
            max_workers=1,
            progress_every=1,
            allow_in_place_fallback=False,
        )
    finally:
        module._fetch_json = original_fetch
        module.validate_public_data = original_validate

    replay = result["manifest"]["simulation_replay"]
    replay_path = tmp_path / "public-web" / "public" / replay["path"]
    assert replay_path.is_file()
    assert replay["schema_version"] == 2
    assert replay["snapshot_scanned_at"] == scanned_at
    assert replay["included_bullish_count"] == 2
    assert replay["symbol_count"] == 2
    assert replay["replay_row_count"] == 2
    assert json.loads(replay_path.read_text(encoding="utf-8"))["meta"] == simulation_meta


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


def test_cli_retries_once_when_scan_snapshot_changes_during_export(monkeypatch, capsys) -> None:
    spec = importlib.util.spec_from_file_location("public_static_export_retry_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    attempts: list[int] = []

    def fake_export_bundle(**_kwargs):
        attempts.append(len(attempts) + 1)
        if len(attempts) == 1:
            raise module.QualityError("stock detail mismatch code=017250 field=scanned_at")
        return {"ok": True, "attempt": len(attempts)}

    monkeypatch.setattr(module, "export_bundle", fake_export_bundle)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            str(PYTHON_EXPORT_SCRIPT),
            "--project-root",
            ".",
            "--snapshot-retries",
            "1",
        ],
    )

    assert module.main() == 0
    assert attempts == [1, 2]
    output = capsys.readouterr().out
    assert '"reason": "scan_snapshot_changed_during_export"' in output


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


def test_validator_blocks_stale_anomaly_collection(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    _write_json(data_root / "anomaly-summary.json", _anomaly_fixture(collected_age_hours=97))

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "anomaly snapshot is stale" in result.stdout + result.stderr


def test_validator_blocks_old_anomaly_market_date(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    _write_json(data_root / "anomaly-summary.json", _anomaly_fixture(as_of_age_days=11))

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "anomaly as_of_date is stale" in result.stdout + result.stderr


def test_validator_blocks_non_rest_anomaly_source(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    payload = _anomaly_fixture()
    payload["snapshot"]["source"] = "fixture"  # type: ignore[index]
    _write_json(data_root / "anomaly-summary.json", payload)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "source must be kiwoom_rest" in result.stdout + result.stderr


def test_validator_blocks_unsupported_anomaly_fields(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    payload = _anomaly_fixture()
    payload["news"] = []
    payload["short_pressure"][0]["short_balance_ratio"] = 3.2  # type: ignore[index]
    _write_json(data_root / "anomaly-summary.json", payload)

    result = _run_validator(data_root)

    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert "unsupported root field 'news'" in output
    assert "unsupported short_pressure field 'short_balance_ratio'" in output


def test_validator_blocks_anomaly_manifest_timestamp_mismatch(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["data_as_of"]["anomaly"] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    manifest["deployment_contract"]["data_as_of"]["anomaly"] = manifest["data_as_of"]["anomaly"]
    _write_json(manifest_path, manifest)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "data_as_of does not match exported anomaly timestamp" in result.stdout + result.stderr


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
