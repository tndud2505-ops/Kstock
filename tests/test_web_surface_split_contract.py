from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OPERATOR_WEB = ROOT / "KIWOMWEB"
PUBLIC_WEB = ROOT / "public-web"
HARNESS = ROOT / ".workbench"


class WebSurfaceSplitContractTest(unittest.TestCase):
    def test_operator_web_keeps_public_safe_and_operator_pages_in_separate_folders(self) -> None:
        expected_files = [
            OPERATOR_WEB / "src" / "pages" / "public-safe" / "ScanPage.tsx",
            OPERATOR_WEB / "src" / "pages" / "public-safe" / "SimulationPage.tsx",
            OPERATOR_WEB / "src" / "pages" / "public-safe" / "LongTermPage.tsx",
            OPERATOR_WEB / "src" / "pages" / "public-safe" / "StockDetailPage.tsx",
            OPERATOR_WEB / "src" / "pages" / "operator" / "AutoTradePage.tsx",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing split operator page file: {path}")

        app_content = (OPERATOR_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        self.assertIn("../pages/public-safe/ScanPage", app_content)
        self.assertIn("../pages/public-safe/SimulationPage", app_content)
        self.assertIn("../pages/public-safe/LongTermPage", app_content)
        self.assertIn("../pages/public-safe/StockDetailPage", app_content)
        self.assertIn("../pages/operator/AutoTradePage", app_content)
        self.assertIn('path="/simulation"', app_content)
        self.assertIn('path="/longterm/:industry"', app_content)

    def test_public_web_keeps_product_pages_under_public_folder(self) -> None:
        expected_files = [
            PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "NewsPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing split public page file: {path}")

        app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        self.assertIn("../pages/public/ScannerPage", app_content)
        self.assertIn("../pages/public/LongTermPage", app_content)
        self.assertIn("../pages/public/AnomalyPage", app_content)
        self.assertIn("../pages/public/StockDetailPage", app_content)
        self.assertIn("../pages/public/MethodologyPage", app_content)
        self.assertIn('path="/longterm/:industry"', app_content)
        self.assertIn('path="/anomaly"', app_content)
        self.assertNotIn("../pages/public/NewsPage", app_content)
        self.assertNotIn('path="/news"', app_content)

    def test_harness_exposes_local_public_and_split_validators(self) -> None:
        expected_files = [
            HARNESS / "sites" / "kiwom-public-web" / "validators" / "validate_public_web_service.ps1",
            HARNESS / "sites" / "kiwom-public-web" / "reviews" / "README.md",
            HARNESS / "sites" / "kiwom-public-web" / "results" / "README.md",
            HARNESS / "sites" / "kiwom-local-web" / "validators" / "validate_local_web_service.ps1",
            HARNESS / "sites" / "kiwom-local-web" / "reviews" / "README.md",
            HARNESS / "sites" / "kiwom-local-web" / "results" / "README.md",
            HARNESS / "validators" / "validate_web_surface_split.ps1",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing web split validator file: {path}")

    def test_local_web_validator_tracks_simulation_as_public_safe_surface(self) -> None:
        validator = (
            HARNESS / "sites" / "kiwom-local-web" / "validators" / "validate_local_web_service.ps1"
        ).read_text(encoding="utf-8")
        local_readme = (HARNESS / "sites" / "kiwom-local-web" / "README.md").read_text(encoding="utf-8")

        for token in (
            "KIWOMWEB\\src\\pages\\public-safe\\SimulationPage.tsx",
            "simulation",
            "public-safe",
        ):
            self.assertIn(token, validator)

        self.assertIn("SimulationPage.tsx", local_readme)

    def test_public_web_validator_enforces_adsense_ownership_contract(self) -> None:
        content = (HARNESS / "sites" / "kiwom-public-web" / "validators" / "validate_public_web_service.ps1").read_text(
            encoding="utf-8"
        )

        for token in (
            "public-web\\public\\ads.txt",
            "google-adsense-account",
            "pagead2.googlesyndication.com/pagead/js/adsbygoogle.js",
            "ca-pub-",
            "pub-",
            "AdSense meta tag is missing",
            "AdSense global script must be absent during review",
            "ads.txt must contain exactly one Google AdSense publisher line",
            "AdSense meta client id does not match ads.txt publisher id",
        ):
            self.assertIn(token, content)


if __name__ == "__main__":
    unittest.main()
