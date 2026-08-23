from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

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
        self.assertIn("validation profile was promoted from ui-fast to full", deploy)
        self.assertIn("rebuild with full validation before deploy", deploy)
        self.assertNotIn("& powershell -NoProfile -ExecutionPolicy Bypass -File $publicWebValidatorScript", deploy)

    def test_build_runs_exactly_one_quality_process(self) -> None:
        build = self._read("scripts/build_public_pages_bundle.ps1")

        self.assertEqual(build.count("& $pythonPath @qualityArgs"), 1)
        self.assertEqual(build.count("npm run build:$BuildProfile"), 1)

    def test_fast_profile_promotes_for_data_formula_and_simulation_paths(self) -> None:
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
            "ui-shared/utils/rsScoreSettings.mjs",
            "public-web/src/simulation/shorttermSimulationEngine.ts",
        )
        for path in sensitive:
            with self.subTest(path=path):
                self.assertTrue(_is_sensitive(path))
        self.assertFalse(_is_sensitive("public-web/src/pages/public/AboutPage.tsx"))
        self.assertFalse(_is_sensitive("public-web/src/styles/global.css"))

        build = self._read("scripts/build_public_pages_bundle.ps1")
        deploy = self._read("scripts/deploy_public_pages_bundle.ps1")
        self.assertIn("resolve_public_release_validation_profile.py", build)
        self.assertIn("resolve_public_release_validation_profile.py", deploy)
        resolver = self._read("scripts/resolve_public_release_validation_profile.py")
        self.assertIn("public_pages_last_deployed_release.json", resolver)
        self.assertIn("data_identical", resolver)
        self.assertIn('receipt.get("source_data_sha256")', resolver)
        self.assertIn('"--source-data-root"', build)
        self.assertNotIn('"HEAD^"', resolver)

    def test_previous_partial_release_forces_full_validation_even_when_source_bytes_match(self) -> None:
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
            self.assertEqual(result["effective_profile"], "full")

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


if __name__ == "__main__":
    unittest.main()
