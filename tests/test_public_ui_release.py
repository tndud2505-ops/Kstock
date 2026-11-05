from pathlib import Path
import tempfile
import unittest

from scripts.run_public_ui_release import assert_ui_paths, deployed_data, identity
from scripts.verify_kstock_public_site_browser import _public_industry_keys


class PublicUiReleaseTests(unittest.TestCase):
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

    def test_original_data_restored_after_build_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "public-web/public/data"
            target.mkdir(parents=True)
            (target / "original").touch()
            staged = root / "staged"
            staged.mkdir()
            (staged / "production").touch()
            with self.assertRaisesRegex(RuntimeError, "build failed"):
                with deployed_data(root, staged, root / "backup"):
                    self.assertTrue((target / "production").exists())
                    raise RuntimeError("build failed")
            self.assertTrue((target / "original").exists())
            self.assertTrue((staged / "production").exists())

    def test_outside_workspace_swap_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "root"
            root.mkdir()
            with self.assertRaises(RuntimeError):
                with deployed_data(root, Path(directory) / "outside", root / "backup"):
                    self.fail("unsafe swap admitted")


if __name__ == "__main__":
    unittest.main()
