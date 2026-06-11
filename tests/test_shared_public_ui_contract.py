from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
OPERATOR_WEB = ROOT / "KIWOMWEB"
UI_SHARED = ROOT / "ui-shared"
OPERATOR_APP = OPERATOR_WEB / "src" / "app"
OPERATOR_LAYOUT = OPERATOR_WEB / "src" / "components" / "layout"


class SharedPublicUiContractTest(unittest.TestCase):
    def test_shared_public_api_factories_exist(self) -> None:
        expected_files = [
            UI_SHARED / "api" / "request.ts",
            UI_SHARED / "api" / "publicSignalsApi.ts",
            UI_SHARED / "api" / "publicLongtermApi.ts",
            UI_SHARED / "api" / "publicStocksApi.ts",
            UI_SHARED / "adapters" / "publicReadModels.ts",
            UI_SHARED / "components" / "SignalSnapshotStrip.tsx",
            UI_SHARED / "components" / "LongTermSnapshotStrip.tsx",
            UI_SHARED / "components" / "ScannerResultsTable.tsx",
            UI_SHARED / "components" / "ScannerPublicOverview.tsx",
            UI_SHARED / "components" / "LongTermCandidatePreviewList.tsx",
            UI_SHARED / "components" / "LongTermThemeSummaryList.tsx",
            UI_SHARED / "components" / "LongTermPublicOverview.tsx",
            UI_SHARED / "components" / "StockDetailMetricsGrid.tsx",
            UI_SHARED / "components" / "StockDetailReasonList.tsx",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing shared public api file: {path}")

    def test_public_web_reads_public_api_through_shared_factories(self) -> None:
        expected_imports = {
            PUBLIC_WEB / "src" / "api" / "signalsApi.ts": "@shared/api/publicSignalsApi",
            PUBLIC_WEB / "src" / "api" / "longtermApi.ts": "@shared/api/publicLongtermApi",
            PUBLIC_WEB / "src" / "api" / "stocksApi.ts": "@shared/api/publicStocksApi",
        }
        for path, token in expected_imports.items():
            content = path.read_text(encoding="utf-8")
            self.assertIn(token, content, f"{path} must consume shared public api factory {token}")

        shared_page_imports = {
            PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx": "@shared/components/ScannerPublicOverview",
            PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx": "@shared/components/LongTermPublicOverview",
            PUBLIC_WEB / "src" / "pages" / "StockDetailPage.tsx": "@shared/components/StockDetailMetricsGrid",
        }
        for path, token in shared_page_imports.items():
            content = path.read_text(encoding="utf-8")
            self.assertIn(token, content, f"{path} must render shared summary component {token}")

        public_table_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/ScannerPublicOverview", public_table_page)
        public_longterm_page = (PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/LongTermPublicOverview", public_longterm_page)
        self.assertIn("@shared/adapters/publicReadModels", public_longterm_page)
        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/StockDetailMetricsGrid", public_stock_page)
        self.assertIn("@shared/components/StockDetailReasonList", public_stock_page)
        self.assertIn("@shared/adapters/publicReadModels", public_stock_page)

    def test_operator_web_reuses_shared_public_read_only_api_modules(self) -> None:
        tsconfig = json.loads((OPERATOR_WEB / "tsconfig.json").read_text(encoding="utf-8"))
        compiler_options = tsconfig.get("compilerOptions", {})
        self.assertEqual(compiler_options.get("baseUrl"), ".")
        self.assertEqual(compiler_options.get("paths", {}).get("@shared/*"), ["../ui-shared/*"])

        vite_config = (OPERATOR_WEB / "vite.config.ts").read_text(encoding="utf-8")
        self.assertIn('"@shared"', vite_config)
        self.assertIn("../ui-shared", vite_config)

        expected_imports = {
            OPERATOR_WEB / "src" / "api" / "scanApi.ts": "@shared/api/publicSignalsApi",
            OPERATOR_WEB / "src" / "api" / "longtermApi.ts": "@shared/api/publicLongtermApi",
            OPERATOR_WEB / "src" / "api" / "stockApi.ts": "@shared/api/publicStocksApi",
            OPERATOR_WEB / "src" / "api" / "client.ts": "@shared/types/apiEnvelope",
            OPERATOR_WEB / "src" / "pages" / "ScanPage.tsx": "@shared/components/ScannerPublicOverview",
            OPERATOR_WEB / "src" / "pages" / "LongTermPage.tsx": "@shared/components/LongTermPublicOverview",
            OPERATOR_WEB / "src" / "pages" / "StockDetailPage.tsx": "@shared/components/StockDetailMetricsGrid",
        }
        for path, token in expected_imports.items():
            content = path.read_text(encoding="utf-8")
            self.assertIn(token, content, f"{path} must reuse shared public-safe contract token {token}")

        operator_table_page = (OPERATOR_WEB / "src" / "pages" / "ScanPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/ScannerPublicOverview", operator_table_page)
        operator_longterm_page = (OPERATOR_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/LongTermPublicOverview", operator_longterm_page)
        operator_stock_page = (OPERATOR_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/StockDetailMetricsGrid", operator_stock_page)
        self.assertIn("@shared/components/StockDetailReasonList", operator_stock_page)
        self.assertIn("@shared/adapters/publicReadModels", operator_stock_page)

        scanner_overview_component = (UI_SHARED / "components" / "ScannerPublicOverview.tsx").read_text(encoding="utf-8")
        for token in (
            "./SignalSnapshotStrip",
            "./ScannerResultsTable",
        ):
            self.assertIn(token, scanner_overview_component, f"ScannerPublicOverview must compose shared token {token}")

        overview_component = (UI_SHARED / "components" / "LongTermPublicOverview.tsx").read_text(encoding="utf-8")
        for token in (
            "./LongTermSnapshotStrip",
            "./LongTermCandidatePreviewList",
            "./LongTermThemeSummaryList",
        ):
            self.assertIn(token, overview_component, f"LongTermPublicOverview must compose shared token {token}")

        side_nav = (OPERATOR_LAYOUT / "SideNav.tsx").read_text(encoding="utf-8")
        for token in (
            "Public-safe",
            "Operator-only",
            "side-nav-group-public",
            "side-nav-group-operator",
            'tone: "public"',
            'tone: "operator"',
        ):
            self.assertIn(token, side_nav, f"SideNav must keep operator/public visual grouping token {token}")

        app_layout = (OPERATOR_APP / "AppLayout.tsx").read_text(encoding="utf-8")
        for token in (
            "workspace-route-band",
            "Public-safe read-only workspace",
            "Operator-only workspace",
            "is-public-safe-route",
            "is-operator-route",
        ):
            self.assertIn(token, app_layout, f"AppLayout must expose route-boundary token {token}")


if __name__ == "__main__":
    unittest.main()
