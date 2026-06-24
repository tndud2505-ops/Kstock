from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class WebSplitDocsContractTest(unittest.TestCase):
    def test_core_docs_describe_local_public_and_shared_boundary(self) -> None:
        ai_context = (ROOT / "AI_CONTEXT.md").read_text(encoding="utf-8")
        project_map = (ROOT / "docs" / "PROJECT_MAP.md").read_text(encoding="utf-8")
        harness_readme = (ROOT / ".workbench" / "README.md").read_text(encoding="utf-8")

        for content in (ai_context, project_map):
            self.assertIn("KIWOMWEB", content)
            self.assertIn("public-web", content)
            self.assertIn("ui-shared", content)
            self.assertIn("/autotrade", content)
            self.assertIn("research-lab", content)

        self.assertIn("kiwom-local-web", harness_readme)
        self.assertIn("kiwom-public-web", harness_readme)
        self.assertIn("validate_web_surface_split.ps1", harness_readme)

    def test_module_docs_point_to_split_page_folders(self) -> None:
        role = (ROOT / "docs" / "process" / "modules" / "web-frontend" / "ROLE.md").read_text(encoding="utf-8")
        implementation = (ROOT / "docs" / "process" / "modules" / "web-frontend" / "IMPLEMENTATION.md").read_text(encoding="utf-8")
        public_tasks = (ROOT / "docs" / "process" / "modules" / "public-web-service" / "TASKS.md").read_text(encoding="utf-8")

        for token in (
            "KIWOMWEB/src/pages/public-safe/*",
            "KIWOMWEB/src/pages/operator/*",
            ".workbench/sites/kiwom-local-web/*",
        ):
            self.assertIn(token, role)

        for token in (
            "KIWOMWEB/src/pages/public-safe/",
            "KIWOMWEB/src/pages/operator/",
            ".workbench/validators/validate_web_surface_split.ps1",
        ):
            self.assertIn(token, implementation)

        self.assertIn("public-web/src/pages/public/*", public_tasks)

    def test_reference_docs_point_to_active_split_paths(self) -> None:
        strategy_catalog = (ROOT / "docs" / "strategy_memory" / "STRATEGY_CATALOG.md").read_text(encoding="utf-8")
        collector_reference = (ROOT / "docs" / "reference" / "kiwoom" / "KIWOOM_OPENAPI_COLLECTOR_REFERENCE.md").read_text(encoding="utf-8")

        self.assertIn("KIWOMWEB/src/pages/public-safe/LongTermPage.tsx", strategy_catalog)
        for token in (
            "KIWOMWEB/src/pages/public-safe/ScanPage.tsx",
            "KIWOMWEB/src/pages/public-safe/StockDetailPage.tsx",
            "KIWOMWEB/src/pages/operator/AutoTradePage.tsx",
        ):
            self.assertIn(token, collector_reference)


if __name__ == "__main__":
    unittest.main()
