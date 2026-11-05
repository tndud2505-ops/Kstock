from pathlib import Path
from contextlib import nullcontext
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts import run_public_ui_release as release_module
from scripts.run_public_ui_release import assert_ui_paths, identity
from scripts.verify_kstock_public_site_browser import _public_industry_keys
from scripts import resolve_public_release_validation_profile as validation


class PublicUiReleaseTests(unittest.TestCase):
    def test_external_input_reuses_live_marker_only_when_data_and_calculation_match(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "verified-data"
            data.mkdir()
            (data / "manifest.json").write_text('{}')
            baseline = root / "previous-production.json"
            baseline.write_text(json.dumps(dict(git_commit="approved", data_sha256=validation._sha256_tree(data))))
            def git(_root, *args, **kwargs):
                if args[0] == "rev-parse": return "approved"
                return ""
            with patch.object(validation, "_git", side_effect=git):
                result = validation.resolve_profile(root, "ui-fast", baseline, data)
                self.assertEqual(result["effective_profile"], "ui-fast")
                self.assertEqual(validation.resolve_profile(root, "ui-fast", baseline)["effective_profile"], "full")
                (data / "manifest.json").write_text('{"changed":true}')
                self.assertEqual(validation.resolve_profile(root, "ui-fast", baseline, data)["effective_profile"], "full")
                (data / "manifest.json").write_text('{}')
                with patch.object(validation, "_git", side_effect=lambda _root, *args, **kw:
                                  "public-web/src/features/chartPatterns/comparisonScoring.ts" if args[0] == "diff" else git(_root, *args, **kw)):
                    self.assertEqual(validation.resolve_profile(root, "ui-fast", baseline, data)["effective_profile"], "full")

    def test_browser_industry_choices_follow_stored_public_identity(self):
        self.assertEqual(_public_industry_keys([
            {"group_key": "auto", "rs_group_key": "industry:보험업"},
            {"group_key": "software", "rs_group_key": "industry:소프트웨어 개발 및 공급업"},
            {"group_key": "legacy", "rs_group_key": "industry: "},
            {"group_key": "fallback", "rs_group_key": "group:unknown"},
            {},
        ]), {"industry:보험업", "industry:소프트웨어 개발 및 공급업", "legacy", "fallback"})
        self.assertEqual(_public_industry_keys([]), set())

    def test_scope_excludes_execution_data_and_scoring(self):
        for path in ("domains/execution/service.py", "public-web/public/data/manifest.json", ".agents/skills/x/run.py",
                     "ui-shared/utils/userScore.ts", "scripts/run_aws_release_handoff.py"):
            with self.subTest(path=path), self.assertRaises(RuntimeError):
                assert_ui_paths([path])
        assert_ui_paths(["public-web/src/styles/rankingTables.css",
                         ".agents/skills/kstock-feature-evolution/references/tradingview-aside-playbook.md",
                         "ui-shared/utils/publicChartScoreHelp.ts",
                         "ui-shared/utils/publicMetricHelp.ts",
                         "ui-shared/utils/publicScoreExplanation.ts",
                         "ui-shared/utils/stockIndustryPerformance.ts",
                         "ui-shared/types/publicStocks.ts",
                         "public-web/public/404.html",
                         "scripts/build_public_pages_bundle.ps1",
                         "ui-shared/components/DailyLeadLagWorkspace.tsx",
                         "tests/test_public_adfit_score_cleanup_contract.py",
                         "tests/test_public_web_scaffold_contract.py",
                         "tests/test_shared_public_ui_contract.py",
                         "public-web/scripts/check-chart-display.mjs",
                         "public-web/scripts/generate-route-shells.mjs",
                         "tests/test_public_route_shell_contract.py",
                         "public-web/scripts/verify-adsense-readiness.mjs",
                         "ui-shared/styles/chartSeries.css", "ui-shared/styles/stockDetailV2.css"])

    def test_publication_identity_includes_source_data_and_assets(self):
        base = dict(git_commit="source", data_sha256="data", asset_sha256="assets")
        for key in base:
            changed = {**base, key: "changed"}
            self.assertNotEqual(identity(base), identity(changed))

    def test_build_uses_verified_input_without_moving_checkout_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "public-web/public/data"
            target.mkdir(parents=True)
            (target / "original").write_text("checkout")
            cache = root / "cache"
            cache.mkdir()
            (cache / "production").write_text("verified production")
            before = dict(git_commit="old", asset_sha256="assets",
                          data_sha256=release_module._sha256_tree(cache, excluded=set())[0])
            def git(_root, *args):
                if args[0] == "rev-parse": return "new"
                if args[0] == "diff": return "public-web/src/App.tsx"
                return ""
            def build(_root, script, *args):
                self.assertEqual(script, "build_public_pages_bundle.ps1")
                staged = Path(args[args.index("-DataRoot") + 1])
                self.assertEqual(args[args.index("-ValidationProfile") + 1], "ui-fast")
                self.assertEqual(json.loads(Path(args[args.index("-ComparisonReceipt") + 1]).read_text()), before)
                self.assertEqual((staged / "production").read_text(), "verified production")
                self.assertEqual((target / "original").read_text(), "checkout")
                raise RuntimeError("build failed")
            with patch.object(release_module, "release_lock", return_value=nullcontext()), \
                 patch.object(release_module, "git", side_effect=git), \
                 patch.object(release_module, "marker", return_value=before), \
                 patch.object(release_module, "powershell", side_effect=build), \
                 patch.object(release_module.os, "replace", side_effect=PermissionError("directory in use")), \
                 self.assertRaisesRegex(RuntimeError, "build failed"):
                release_module.release(root, cache)
            self.assertEqual((target / "original").read_text(), "checkout")
            self.assertEqual((cache / "production").read_text(), "verified production")
            recovery = next((root / "tmp").glob("ui-release-*"))
            self.assertEqual(json.loads((recovery / "previous-production.json").read_text()), before)
            self.assertFalse((recovery / "source-data").exists())



if __name__ == "__main__":
    unittest.main()
