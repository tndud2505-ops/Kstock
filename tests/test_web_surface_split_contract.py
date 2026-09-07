from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OPERATOR_WEB = ROOT / "KIWOMWEB"
PUBLIC_WEB = ROOT / "public-web"
HARNESS = ROOT / ".workbench"


class WebSurfaceSplitContractTest(unittest.TestCase):
    def test_operator_web_is_autotrade_only(self) -> None:
        expected_files = [
            OPERATOR_WEB / "src" / "pages" / "operator" / "AutoTradePage.tsx",
            OPERATOR_WEB / "src" / "pages" / "operator" / "LongTermEnginePanel.tsx",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing operator page file: {path}")

        app_content = (OPERATOR_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        self.assertIn("../pages/operator/AutoTradePage", app_content)
        self.assertIn('path="/autotrade"', app_content)
        self.assertIn('path="*"', app_content)
        self.assertIn('to="/autotrade"', app_content)
        self.assertFalse((OPERATOR_WEB / "src" / "pages" / "public-safe").exists())
        for route in ("/scanner", "/anomaly", "/rs", "/simulation", "/longterm", "/stocks"):
            self.assertNotIn(route, app_content)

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

        split_validator = (
            HARNESS / "validators" / "validate_web_surface_split.ps1"
        ).read_text(encoding="utf-8")
        self.assertIn("$LASTEXITCODE -ne 0", split_validator)

    def test_local_web_validator_tracks_autotrade_only_surface(self) -> None:
        validator = (
            HARNESS / "sites" / "kiwom-local-web" / "validators" / "validate_local_web_service.ps1"
        ).read_text(encoding="utf-8")
        local_readme = (HARNESS / "sites" / "kiwom-local-web" / "README.md").read_text(encoding="utf-8")

        for token in (
            "AutoTradePage.tsx",
            "LongTermEnginePanel.tsx",
            "/autotrade",
            '"start_url": "/autotrade"',
        ):
            self.assertIn(token, validator)

        for token in ("/autotrade", "AutoTradePage.tsx", "LongTermEnginePanel.tsx"):
            self.assertIn(token, local_readme)
        for route in ("/scanner", "/anomaly", "/rs", "/simulation", "/longterm", "/stocks"):
            self.assertNotIn(route, local_readme)

    def test_public_web_validator_delegates_to_python_data_quality_owner(self) -> None:
        content = (HARNESS / "sites" / "kiwom-public-web" / "validators" / "validate_public_web_service.ps1").read_text(
            encoding="utf-8"
        )

        for token in (
            "scripts\\verify_public_data_quality.py",
            '"--data-root"',
            '"--release-profile"',
            '"--minimum-stock-coverage-ratio"',
            "intentionally owns no validation rules",
        ):
            self.assertIn(token, content)


if __name__ == "__main__":
    unittest.main()
