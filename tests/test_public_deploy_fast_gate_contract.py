from __future__ import annotations

import json
import os
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import subprocess
import socket
import tempfile
import threading
import unittest
import argparse
from pathlib import Path
from urllib.request import urlopen

import pytest

from scripts.resolve_public_release_validation_profile import _is_sensitive, _sha256_tree, resolve_profile
from scripts.quarantine_public_pages_dist import quarantine_dist


ROOT = Path(__file__).resolve().parents[1]


class PublicDeployFastGateContractTest(unittest.TestCase):
    def _read(self, relative: str) -> str:
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_package_exposes_separate_ui_and_release_builds(self) -> None:
        package = json.loads(self._read("public-web/package.json"))
        scripts = package["scripts"]

        self.assertIn("tsc --noEmit", scripts["build:ui"])
        self.assertIn("vite.js build", scripts["build:ui"])
        self.assertNotIn("generate-route-shells", scripts["build:ui"])
        self.assertIn("generate-route-shells", scripts["build:release"])
        self.assertIn("verify-adsense-readiness", scripts["build:release"])
        self.assertEqual(scripts["build"], "npm run build:release")

    def test_vite_build_preserves_assets_without_publishing_recovery_copies(self) -> None:
        node = shutil.which("node")
        vite = ROOT / "public-web/node_modules/vite/bin/vite.js"
        if not node or not vite.is_file():
            self.skipTest("Node and public-web Vite dependencies are required")
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "index.html").write_text("<html><body>fixture</body></html>", encoding="utf-8")
            public = root / "public"
            assets = {
                "data/stocks/000001.json": '{"code":"000001"}',
                ".well-known/example.txt": "keep",
                "_headers": "headers",
                ".data-staging-old/stocks/000001.json": "checkpoint",
                ".data-backup-old/manifest.json": "backup",
                ".data-failed-old/manifest.json": "failed",
            }
            for name, content in assets.items():
                path = public / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            external_data = root / "verified-release-data"
            (external_data / "stocks").mkdir(parents=True)
            external_stock = '{"code":"000001","source":"external-verified-bundle"}'
            (external_data / "stocks/000001.json").write_text(external_stock, encoding="utf-8")
            result = subprocess.run(
                [node, str(vite), "build", str(root), "--config", str(ROOT / "public-web/vite.config.ts")],
                cwd=ROOT / "public-web", capture_output=True, text=True, encoding="utf-8", timeout=60,
                env={**os.environ, "KSTOCK_PUBLIC_DATA_ROOT": str(external_data)},
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for name, content in assets.items():
                self.assertEqual((public / name).read_text(encoding="utf-8"), content)
                published = root / "dist" / name
                if name.startswith((".data-staging-", ".data-backup-", ".data-failed-")):
                    self.assertFalse(published.exists())
                else:
                    self.assertEqual(published.read_text(encoding="utf-8"), external_stock if name.startswith("data/") else content)
            self.assertEqual((external_data / "stocks/000001.json").read_text(encoding="utf-8"), external_stock)
            self.assertTrue((root / "dist/index.html").is_file())

    def test_build_runs_one_profile_and_seals_the_dist(self) -> None:
        build = self._read("scripts/build_public_pages_bundle.ps1")

        self.assertIn('[ValidateSet("ui", "release")]', build)
        self.assertIn("npm run build:$BuildProfile", build)
        self.assertIn("seal_public_pages_dist.py", build)
        self.assertIn("quarantine_public_pages_dist.py", build)
        self.assertIn('"--report-path", $qualityReportPath', build)
        self.assertIn("KSTOCK_QUALITY_REPORT", build)
        self.assertNotIn("npm run verify:adsense:google", build)

    def test_deploy_uploads_a_verified_prebuilt_dist_without_rebuilding(self) -> None:
        deploy = self._read("scripts/deploy_public_pages_bundle.ps1")

        self.assertIn("seal_public_pages_dist.py", deploy)
        self.assertIn("--verify", deploy)
        self.assertIn('[ValidateSet("auto", "ui-fast", "full")]', deploy)
        self.assertNotIn("& $buildScript @buildArgs", deploy)
        self.assertIn("Public Pages deploy requires a sealed release build", deploy)
        self.assertIn("release-marker.json", deploy)
        self.assertIn("public_pages_last_deployed_release.json", deploy)
        self.assertIn("Deployed asset does not match sealed dist", deploy)
        self.assertIn("releaseReceipt.asset_files", deploy)
        self.assertIn("kstock_sealed_dist_smoke_receipt.json", deploy)
        self.assertIn("used_sealed_dist", deploy)
        self.assertIn("release_dist_sha256", deploy)
        self.assertIn('"public-web\\dist\\data\\scan-snapshot.json"', deploy)
        self.assertNotIn('"public-web\\public\\data\\scan-snapshot.json"', deploy)
        self.assertNotIn("resolve_public_release_validation_profile.py", deploy)

    def test_harness_profiles_browser_work_and_renames_window_switch(self) -> None:
        harness = self._read("scripts/run_kstock_site_harness.ps1")
        browser = self._read("scripts/verify_kstock_public_site_browser.py")

        self.assertIn('[ValidateSet("ui-fast", "full", "none")]', harness)
        self.assertIn("$BrowserProfile", harness)
        self.assertIn("$NoOpenBrowser", harness)
        self.assertNotIn("[switch]$NoBrowser", harness)
        self.assertIn('choices=("ui-fast", "full")', browser)
        self.assertIn("profile=args.profile", browser)
        self.assertNotIn("$priorValidation", harness)
        self.assertNotIn("$qualityScript", harness)
        self.assertIn('[Alias("SkipBuild")]', harness)
        self.assertIn("UseSealedDist", harness)
        self.assertIn("kstock_sealed_dist_smoke_receipt.json", harness)

    def test_dist_seal_detects_post_build_mutation(self) -> None:
        script = ROOT / "scripts" / "seal_public_pages_dist.py"
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            dist = root / "dist"
            data = root / "data"
            source_data = root / "source-data"
            dist.mkdir()
            data.mkdir()
            source_data.mkdir()
            (dist / "index.html").write_text("ok", encoding="utf-8")
            (data / "manifest.json").write_text("{}\n", encoding="utf-8")
            (data / "scan-snapshot.json").write_text('{"rows": []}\n', encoding="utf-8")
            (source_data / "manifest.json").write_text("{}\n", encoding="utf-8")
            (source_data / "scan-snapshot.json").write_text('{"rows": []}\n', encoding="utf-8")
            receipt = dist / ".kstock-release-receipt.json"

            created = subprocess.run(
                [
                    "python",
                    str(script),
                    "--dist-root",
                    str(dist),
                    "--data-root",
                    str(data),
                    "--source-data-root",
                    str(source_data),
                    "--receipt",
                    str(receipt),
                    "--git-commit",
                    "abc123",
                    "--git-branch",
                    "codex/test",
                    "--deployment-mode",
                    "preview",
                    "--static-only",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(created.returncode, 0, created.stderr)
            created_receipt = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(created_receipt["validation_profile"], "full")
            self.assertRegex(created_receipt["data_sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(created_receipt["source_data_sha256"], r"^[0-9a-f]{64}$")
            marker = json.loads((dist / "release-marker.json").read_text(encoding="utf-8"))
            self.assertEqual(marker["git_commit"], "abc123")
            self.assertEqual(marker["data_sha256"], created_receipt["data_sha256"])
            self.assertEqual(marker["asset_sha256"], created_receipt["asset_sha256"])
            self.assertEqual(marker["asset_files"], created_receipt["asset_files"])

            verified = subprocess.run(
                [
                    "python",
                    str(script),
                    "--verify",
                    "--dist-root",
                    str(dist),
                    "--data-root",
                    str(data),
                    "--receipt",
                    str(receipt),
                    "--git-commit",
                    "abc123",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(verified.returncode, 0, verified.stderr)

            # Authority is part of the sealed marker, never a receipt-only
            # baseline override added after the release has been sealed.
            from scripts.seal_public_pages_dist import verify_receipt
            created_receipt["approved_main_commit"] = "d" * 40
            receipt.write_text(json.dumps(created_receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "marker approved_main_commit mismatch"):
                verify_receipt(argparse.Namespace(receipt=receipt, dist_root=dist, data_root=data, git_commit="abc123"))
            created_receipt.pop("approved_main_commit")
            receipt.write_text(json.dumps(created_receipt), encoding="utf-8")

            (data / "manifest.json").write_text('{"changed": true}\n', encoding="utf-8")
            rejected_data = subprocess.run(
                [
                    "python",
                    str(script),
                    "--verify",
                    "--dist-root",
                    str(dist),
                    "--data-root",
                    str(data),
                    "--receipt",
                    str(receipt),
                    "--git-commit",
                    "abc123",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(rejected_data.returncode, 0)
            self.assertIn("data_sha256 mismatch", rejected_data.stderr)
            (data / "manifest.json").write_text("{}\n", encoding="utf-8")

            (dist / "index.html").write_text("mutated", encoding="utf-8")
            rejected = subprocess.run(
                [
                    "python",
                    str(script),
                    "--verify",
                    "--dist-root",
                    str(dist),
                    "--data-root",
                    str(data),
                    "--receipt",
                    str(receipt),
                    "--git-commit",
                    "abc123",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("dist_sha256 mismatch", rejected.stderr)

    def test_deploy_keeps_lineage_and_validation_profile_as_hard_gates(self) -> None:
        deploy = self._read("scripts/deploy_public_pages_bundle.ps1")

        self.assertIn("Public Pages deploy requires a clean worktree", deploy)
        self.assertIn("HEAD must exactly match origin/main after push", deploy)
        self.assertIn("git -C $ProjectRoot fetch --quiet origin main", deploy)
        self.assertIn("commit must equal the checked-out HEAD", deploy)
        self.assertIn('if ($DeploymentMode -eq "production") { "main" } else { $currentBranch }', deploy)
        self.assertIn('if ($ValidationProfile -eq "full" -and $sealedValidationProfile -ne "full")', deploy)
        self.assertNotIn("$requiredBrowserProfile", deploy)
        self.assertIn("rebuild with full validation before deploy", deploy)
        self.assertNotIn("& powershell -NoProfile -ExecutionPolicy Bypass -File $publicWebValidatorScript", deploy)

    def test_build_runs_exactly_one_quality_process(self) -> None:
        build = self._read("scripts/build_public_pages_bundle.ps1")

        self.assertEqual(build.count("& $pythonPath @qualityArgs"), 1)
        self.assertEqual(build.count("npm run build:$BuildProfile"), 1)

    def test_build_profile_promotes_for_current_data_formula_and_contract_paths(self) -> None:
        sensitive = (
            "public-web/public/data/manifest.json",
            "domains/rs/service.py",
            "domains/recommendation/simulation_service.py",
            "domains/scan/scan_service_application.py",
            "domains/strategy_parameters/runtime_profile.py",
            "platform/api/api_server.py",
            "platform/api/public_api.py",
            "platform/persistence/snapshot_store.py",
            "scripts/export_public_pages_static_snapshots.py",
            "scripts/verify_public_data_quality.py",
            "ui-shared/lib/rsLeaderboard.mjs",
            "ui-shared/adapters/publicReadModels.ts",
            "ui-shared/types/publicSignals.ts",
            "ui-shared/types/publicParameters.ts",
            "ui-shared/utils/anomalySimulationSettings.ts",
            "ui-shared/utils/publicParameterSettings.ts",
            "ui-shared/utils/userScore.ts",
            "ui-shared/utils/userScore.mjs",
            "scripts/precompute_public_chart_analysis.mjs",
        )
        for path in sensitive:
            with self.subTest(path=path):
                self.assertTrue(_is_sensitive(path))
        self.assertFalse(_is_sensitive("public-web/src/pages/public/AboutPage.tsx"))
        self.assertFalse(_is_sensitive("public-web/src/styles/global.css"))
        self.assertFalse(_is_sensitive("public-web/src/api/publicAnomalyApi.ts"))

        build = self._read("scripts/build_public_pages_bundle.ps1")
        deploy = self._read("scripts/deploy_public_pages_bundle.ps1")
        self.assertIn("resolve_public_release_validation_profile.py", build)
        self.assertNotIn("resolve_public_release_validation_profile.py", deploy)
        resolver = self._read("scripts/resolve_public_release_validation_profile.py")
        self.assertIn("public_pages_last_deployed_release.json", resolver)
        self.assertIn("data_identical", resolver)
        self.assertIn('receipt.get("source_data_sha256")', resolver)
        self.assertIn('"--source-data-root"', build)
        self.assertNotIn('"HEAD^"', resolver)

    def test_previous_partial_release_does_not_force_full_when_source_bytes_match(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            data_root = root / "public-web" / "public" / "data"
            data_root.mkdir(parents=True)
            (data_root / "manifest.json").write_text("{}\n", encoding="utf-8")
            subprocess.run(["git", "init", "-b", "main", str(root)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-m", "fixture"], check=True, capture_output=True)
            head = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            receipt = root / "last-release.json"
            receipt.write_text(
                json.dumps(
                    {
                        "git_commit": head,
                        "source_data_sha256": _sha256_tree(data_root),
                        "partial_release_status": "partial",
                        "partial_release_rejected_count": 1,
                    }
                ),
                encoding="utf-8",
            )

            result = resolve_profile(root, "ui-fast", receipt)

            self.assertTrue(result["data_identical"])
            self.assertTrue(result["previous_partial_release"])
            self.assertEqual(result["effective_profile"], "ui-fast")

    def test_quarantine_removes_rejected_stock_files_routes_and_manifest_refs(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            dist = root / "dist"
            stocks = dist / "data" / "stocks"
            route = dist / "stocks" / "000002"
            stocks.mkdir(parents=True)
            route.mkdir(parents=True)
            for code in ("000001", "000002"):
                (stocks / f"{code}.json").write_text("{}", encoding="utf-8")
                (stocks / f"{code}-chart.json").write_text("{}", encoding="utf-8")
            (route / "index.html").write_text("bad", encoding="utf-8")
            (dist / "data" / "manifest.json").write_text(
                json.dumps(
                    {
                        "stock_exports": [
                            {"code": "000001"},
                            {"code": "000002"},
                        ],
                        "warning_count": 0,
                        "warnings": [],
                        "deployment_contract": {"min_scan_rows": 2},
                    }
                ),
                encoding="utf-8",
            )
            (dist / "data" / "scan-snapshot.json").write_text(
                json.dumps(
                    {
                        "snapshot": {"total_scanned": 2, "universe_total": 2},
                        "rows": [{"code": "000001"}, {"code": "000002"}],
                    }
                ),
                encoding="utf-8",
            )
            report = root / "quality.json"
            report.write_text(
                json.dumps(
                    {
                        "ok": True,
                        "partial_release": {
                            "accepted_count": 1,
                            "accepted_codes": ["000001"],
                            "source_count": 2,
                        },
                        "quarantined_stocks": [{"code": "000002", "reason": "invalid JSON"}],
                    }
                ),
                encoding="utf-8",
            )

            result = quarantine_dist(dist, report)

            self.assertEqual(result["quarantined_codes"], ["000002"])
            self.assertFalse((stocks / "000002.json").exists())
            self.assertFalse((stocks / "000002-chart.json").exists())
            self.assertFalse(route.exists())
            manifest = json.loads((dist / "data" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual([item["code"] for item in manifest["stock_exports"]], ["000001"])
            self.assertEqual(manifest["successful_detail_count"], 1)
            self.assertEqual(manifest["total_stock_count"], 1)
            self.assertEqual(manifest["deployment_contract"]["accepted_stock_count"], 1)
            self.assertEqual(manifest["deployment_contract"]["rejected_stock_count"], 1)
            self.assertEqual(manifest["deployment_contract"]["chart_count"], 1)
            scan = json.loads((dist / "data" / "scan-snapshot.json").read_text(encoding="utf-8"))
            self.assertEqual([row["code"] for row in scan["rows"]], ["000001", "000002"])
            self.assertEqual(scan["snapshot"]["total_scanned"], 2)

    def test_route_shell_generation_does_not_repeat_freshness_or_stock_file_validation(self) -> None:
        route_shells = self._read("public-web/scripts/generate-route-shells.mjs")
        static_fallback = self._read("public-web/src/api/staticFallback.ts")

        self.assertNotIn("assertFreshTimestamp", route_shells)
        self.assertNotIn("validateStockExport", route_shells)
        self.assertNotIn("snapshot_is_stale", route_shells)
        self.assertIn("partial_release?.accepted_codes", route_shells)
        self.assertIn("quality_report_quarantine", route_shells)
        self.assertIn("publishableCodes", static_fallback)
        self.assertIn("manifest?.stock_exports", static_fallback)

    def test_static_manual_wrapper_builds_once_then_deploys_the_same_sealed_dist(self) -> None:
        wrapper = self._read("scripts/deploy_static_pages.ps1")

        self.assertEqual(wrapper.count("& $buildScript @buildArgs"), 1)
        self.assertEqual(wrapper.count("& $deployScript @deployArgs"), 1)
        self.assertIn('BuildProfile = "release"', wrapper)
        self.assertIn("ValidationProfile = $validationProfile", wrapper)
        self.assertIn("-CommitDirty is no longer supported", wrapper)
        self.assertNotIn("validate_public_web_service.ps1", wrapper)

    def test_secondary_deploy_wrappers_follow_single_build_and_clean_handoff(self) -> None:
        daily = self._read("scripts/daily_public_pages_deploy.ps1")
        tunnel = self._read("scripts/deploy_public_pages_quick_tunnel.ps1")
        morning = self._read("scripts/run_rest_morning_pipeline.py")

        self.assertEqual(daily.count("& $buildScript @buildArgs"), 1)
        self.assertEqual(daily.count("& $deployScript @deployArgs"), 1)
        self.assertNotIn("CommitDirty = $true", daily)
        self.assertEqual(tunnel.count("& $buildScript"), 1)
        self.assertEqual(tunnel.count("& $deployScript @deployArgs"), 1)
        self.assertIn("minimum_public_stock_coverage", morning)
        self.assertNotIn('"-CommitDirty"', morning)

    def test_canonical_windows_deploy_wrappers_smoke_the_sealed_dist_before_upload(self) -> None:
        helper_path = ROOT / "scripts" / "invoke_sealed_dist_browser_smoke.ps1"
        self.assertTrue(helper_path.is_file())
        helper = helper_path.read_text(encoding="utf-8")
        self.assertIn("run_kstock_site_harness.ps1", helper)
        self.assertIn("-UseSealedDist", helper)
        self.assertIn("-BrowserProfile $browserProfile", helper)
        self.assertIn("-NoOpenBrowser", helper)
        self.assertIn("[System.Net.Sockets.TcpListener]", helper)
        self.assertIn("Get-NetTCPConnection -LocalPort $previewPort", helper)
        self.assertIn("Stop-Process -Id", helper)
        self.assertIn("finally", helper)
        self.assertNotIn("build_public_pages_bundle.ps1", helper)

        for relative in (
            "scripts/daily_public_pages_deploy.ps1",
            "scripts/deploy_public_pages_from_env.ps1",
            "scripts/deploy_static_pages.ps1",
            "scripts/deploy_public_pages_quick_tunnel.ps1",
        ):
            with self.subTest(relative=relative):
                wrapper = self._read(relative)
                build_at = wrapper.index("& $buildScript")
                smoke_at = wrapper.index("& $smokeScript")
                deploy_at = wrapper.index("& $deployScript", build_at)
                self.assertLess(build_at, smoke_at)
                self.assertLess(smoke_at, deploy_at)
                self.assertEqual(wrapper.count("& $smokeScript"), 1)

    def test_sealed_preview_rejects_a_stale_existing_listener(self) -> None:
        from scripts.verify_sealed_public_preview import verify_preview

        stale_marker = {
            "version": 1,
            "git_commit": "old-commit",
            "deployment_mode": "production",
            "validation_profile": "full",
            "data_sha256": "1" * 64,
            "asset_sha256": "2" * 64,
            "asset_file_count": 1,
            "asset_files": [{"path": "index.html", "bytes": 3, "sha256": "3" * 64}],
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
                payload = json.dumps(stale_marker).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, _format: str, *_args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        receipt = {**stale_marker, "git_commit": "new-commit"}
        try:
            with self.assertRaisesRegex(RuntimeError, "served release marker git_commit mismatch"):
                verify_preview(
                    base_url=f"http://127.0.0.1:{server.server_port}",
                    receipt=receipt,
                    timeout_seconds=2,
                )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_site_harness_verifies_served_marker_before_writing_smoke_receipt(self) -> None:
        harness = self._read("scripts/run_kstock_site_harness.ps1")
        verify_at = harness.index("& $pythonPath $previewMarkerVerifyScript")
        receipt_at = harness.index("[System.IO.File]::WriteAllText($smokeReceiptPath")
        self.assertLess(verify_at, receipt_at)
        self.assertLess(harness.index("$verifiedReceipt ="), receipt_at)

    def test_browser_smoke_keeps_removed_route_boundary_in_both_profiles(self) -> None:
        browser_smoke = self._read("scripts/verify_kstock_public_site_browser.py")

        self.assertIn('name="시뮬레이션", exact=True', browser_smoke)
        self.assertNotIn(
            "title_meta.wait_for",
            browser_smoke,
        )
        self.assertIn('response.status != 404', browser_smoke)
        self.assertIn('"/api/simulation/"', browser_smoke)
        self.assertIn('"/data/simulation/"', browser_smoke)

    def test_cross_platform_browser_smoke_uses_isolated_port_cleans_up_and_strips_secrets(self) -> None:
        from scripts.run_sealed_dist_browser_smoke import run_smoke

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            dist = root / "dist"
            assets = dist / "assets"
            assets.mkdir(parents=True)
            index_bytes = b"<html><title>K Stock</title><div id='root'></div></html>"
            asset_bytes = b"console.log('sealed')"
            (dist / "index.html").write_bytes(index_bytes)
            (dist / "anomaly.html").write_bytes(b"<html><title>Anomaly route shell</title></html>")
            (assets / "main.js").write_bytes(asset_bytes)
            descriptors = [
                {
                    "path": "index.html",
                    "bytes": len(index_bytes),
                    "sha256": __import__("hashlib").sha256(index_bytes).hexdigest(),
                },
                {
                    "path": "assets/main.js",
                    "bytes": len(asset_bytes),
                    "sha256": __import__("hashlib").sha256(asset_bytes).hexdigest(),
                },
            ]
            receipt = {
                "version": 1,
                "git_commit": "sealed-commit",
                "deployment_mode": "production",
                "validation_profile": "full",
                "data_sha256": "1" * 64,
                "dist_sha256": "2" * 64,
                "asset_sha256": "3" * 64,
                "asset_file_count": len(descriptors),
                "asset_files": descriptors,
            }
            (dist / "release-marker.json").write_text(
                json.dumps({key: receipt[key] for key in (
                    "version",
                    "git_commit",
                    "deployment_mode",
                    "validation_profile",
                    "data_sha256",
                    "asset_sha256",
                    "asset_file_count",
                    "asset_files",
                )}),
                encoding="utf-8",
            )
            receipt_path = dist / ".kstock-release-receipt.json"
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            smoke_receipt_path = root / "smoke.json"
            observed: dict[str, object] = {}

            def browser_runner(*, base_url, data_root, profile, environment):
                with urlopen(f"{base_url}/anomaly", timeout=2) as response:
                    observed["route_shell"] = response.read().decode("utf-8")
                observed.update(
                    base_url=base_url,
                    data_root=data_root,
                    profile=profile,
                    environment=dict(environment),
                )
                return {"ok": True, "profile": profile}

            result = run_smoke(
                dist_root=dist,
                release_receipt_path=receipt_path,
                smoke_receipt_path=smoke_receipt_path,
                browser_profile="full",
                browser_runner=browser_runner,
                seal_verifier=lambda _dist, _receipt: receipt,
                base_environment={
                    "SAFE_VALUE": "kept",
                    "KIWOOM_REST_APP_KEY": "broker-key",
                    "KIWOOM_REST_APP_SECRET": "broker-secret",
                    "KIWOOM_REST_ACCESS_TOKEN": "broker-token",
                    "CLOUDFLARE_API_TOKEN": "cloudflare-token",
                },
            )

            environment = observed["environment"]
            self.assertEqual(environment, {"SAFE_VALUE": "kept"})
            self.assertIn("Anomaly route shell", str(observed["route_shell"]))
            self.assertTrue(result["used_sealed_dist"])
            self.assertEqual(result["release_dist_sha256"], receipt["dist_sha256"])
            self.assertEqual(json.loads(smoke_receipt_path.read_text(encoding="utf-8")), result)
            port = int(str(observed["base_url"]).rsplit(":", 1)[1])
            with socket.socket() as probe:
                probe.settimeout(1)
                self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)


@pytest.fixture
def sealed_publication(tmp_path):
    from scripts.seal_public_pages_dist import create_receipt
    from scripts.run_sealed_dist_browser_smoke import run_smoke
    dist = tmp_path / "dist"
    data = dist / "data"
    data.mkdir(parents=True)
    (dist / "index.html").write_text("<div id='root'>public</div>", encoding="utf-8")
    (data / "manifest.json").write_text('{}', encoding="utf-8")
    (data / "scan-snapshot.json").write_text('{"rows":[{"code":"000001"}]}', encoding="utf-8")
    receipt_path = dist / ".kstock-release-receipt.json"
    args = argparse.Namespace(dist_root=dist, data_root=data, source_data_root=data, quality_report=None,
                              receipt=receipt_path, git_commit="a" * 40, git_branch="main",
                              deployment_mode="production", validation_profile="full", static_only=True)
    receipt = create_receipt(args)
    smoke = tmp_path / "smoke.json"
    def run(runner, profile="ui-fast"):
        return run_smoke(dist_root=dist, release_receipt_path=receipt_path, smoke_receipt_path=smoke,
                         browser_profile=profile, browser_runner=runner, base_environment={})
    return args, receipt, smoke, run


@pytest.mark.parametrize("profile", ["ui-fast", "full"])
def test_browser_depth_is_independent_of_full_data_seal(sealed_publication, profile):
    args, receipt, smoke, run = sealed_publication
    result = run(lambda **kw: {"ok": True, "profile": kw["profile"]}, profile)
    assert receipt["validation_profile"] == "full"
    assert result["browser_profile"] == profile
    assert result["release_git_commit"] == receipt["git_commit"]
    assert result["release_dist_sha256"] == receipt["dist_sha256"]
    assert result["release_data_sha256"] == receipt["data_sha256"]
    assert json.loads(smoke.read_text()) == result


@pytest.mark.parametrize("failure", ["browser", "profile", "asset", "data", "reseal"])
def test_failed_or_tampered_fast_check_cannot_write_success(sealed_publication, failure):
    from scripts.seal_public_pages_dist import create_receipt
    args, receipt, smoke, run = sealed_publication
    smoke.write_text('{"old_success":true}')
    def runner(**kw):
        if failure == "asset":
            (args.dist_root / "index.html").write_text("tampered")
        elif failure == "data":
            (args.data_root / "scan-snapshot.json").write_text('{"rows":[]}')
        elif failure == "reseal":
            args.git_commit = "b" * 40
            create_receipt(args)
        return {"ok": failure != "browser", "profile": "full" if failure == "profile" else kw["profile"]}
    with pytest.raises((ValueError, RuntimeError), match="mismatch|changed during|did not succeed"):
        run(runner)
    assert not smoke.exists()


def test_windows_smoke_gate_binds_identity_success_and_browser_depth():
    import base64
    executable = shutil.which("pwsh") or shutil.which("powershell")
    if not executable:
        pytest.skip("PowerShell is required")
    source = (ROOT / "scripts/deploy_public_pages_bundle.ps1").read_text(encoding="utf-8")
    gate = source[source.index("# Data-validation depth"):source.index("$deployArgs = @(")]
    release = {"git_commit": "a" * 40, "dist_sha256": "b" * 64, "data_sha256": "c" * 64}
    good = {"used_sealed_dist": True, **{"release_" + k: v for k, v in release.items()},
            "browser_profile": "ui-fast", "browser_verification": {"ok": True, "profile": "ui-fast"}}
    cases = [(good, "ui-fast", True), (good, "full", False),
             ({**good, "browser_profile": "full", "browser_verification": {"ok": True, "profile": "full"}}, "ui-fast", True)]
    for field in ("release_git_commit", "release_dist_sha256", "release_data_sha256"):
        cases.append(({**good, field: "wrong"}, "ui-fast", False))
    for result in ({"ok": False, "profile": "ui-fast"}, {"ok": True, "profile": "full"}, None):
        cases.append(({**good, "browser_verification": result}, "ui-fast", False))
    encoded = base64.b64encode(json.dumps({"release": release, "cases": cases}).encode()).decode()
    script = f"""$ErrorActionPreference='Stop'
$inputData = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}')) | ConvertFrom-Json
$releaseReceipt=$inputData.release
foreach ($case in $inputData.cases) {{
  $smokeReceipt=$case[0]; $BrowserProfile=$case[1]; $expected=$case[2]; $accepted=$true
  try {{ {gate} }} catch {{ $accepted=$false }}
  if ($accepted -ne $expected) {{ throw 'smoke gate accepted/rejected the wrong receipt' }}
}}
"""
    completed = subprocess.run([executable, "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=30)
    assert completed.returncode == 0, completed.stdout + completed.stderr


if __name__ == "__main__":
    unittest.main()
