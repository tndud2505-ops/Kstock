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
            UI_SHARED / "components" / "LongTermIndustryExplorer.tsx",
            UI_SHARED / "components" / "LongTermPublicOverview.tsx",
            UI_SHARED / "components" / "StockPriceChart.tsx",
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

        public_longterm_page = (PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/adapters/publicReadModels", public_longterm_page)
        self.assertIn("showIndustryExplorer", public_longterm_page)

        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/StockDetailReasonList", public_stock_page)
        self.assertIn("@shared/adapters/publicReadModels", public_stock_page)

    def test_public_longterm_industry_flow_keeps_summary_and_detail_separate(self) -> None:
        public_longterm_page = (PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
        shared_industry_component = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        for token in (
            "industry-chart-scroll",
            "selectedIndustry",
            "selectedRow.samples",
            "industry-stock-list",
            "industry-detail-list",
            "formatSignedPercent(selectedRow.excess_return_3m_pct)",
            "formatSignedPercent(selectedRow.excess_return_6m_pct)",
            "formatSignedPercent(selectedRow.excess_return_12m_pct)",
        ):
            self.assertIn(token, shared_industry_component)

        self.assertIn("LongTermPublicOverview", public_longterm_page)
        self.assertIn("showIndustryExplorer", public_longterm_page)

        for removed_token in (
            "industry-flow-table",
            "industry-expanded-row",
            "is-selected-row",
            'key={`${row.industry}-expanded`}',
        ):
            self.assertNotIn(removed_token, public_longterm_page)

        for forbidden in ("fetchLongTermEvidence", "fetchLongTermThemeMap", "average score"):
            self.assertNotIn(forbidden, public_longterm_page)

    def test_public_longterm_page_emphasizes_multi_horizon_trend_and_focus_guidance(self) -> None:
        shared_industry_component = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "industry-search-inline",
            "industry-flow-grid",
            "industry-resize-handle",
            "industry-detail-panel",
            "3M",
            "6M",
            "12M",
        ):
            self.assertIn(token, shared_industry_component)

        for token in (
            ".industry-search-inline",
            ".industry-flow-grid",
            ".industry-resize-handle",
            ".industry-detail-panel",
            ".industry-detail-title-copy",
        ):
            self.assertIn(token, global_css)

    def test_public_longterm_page_prioritizes_145_dashboard_signals(self) -> None:
        public_longterm_page = (PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
        shared_industry_component = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "MethodologyPage.tsx").read_text(encoding="utf-8")

        for token in (
            "showCandidatePreview={false}",
            "showThemePreview={false}",
        ):
            self.assertIn(token, public_longterm_page)

        for token in (
            "industry_excess_return_3m_pct",
            "industry_persistence_3m_score",
            "industry_relative_rank",
            "업종 대비",
            "최근",
            "현재 순위",
        ):
            self.assertIn(token, shared_industry_component)

        for token in (
            "초과수익",
            "최근 흐름",
            "상대순위",
        ):
            self.assertIn(token, methodology_page)

    def test_public_industry_labels_match_longterm_top_industries(self) -> None:
        labels = (UI_SHARED / "utils" / "publicLabels.ts").read_text(encoding="utf-8")
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")

        self.assertIn("formatPublicTopIndustryLabel", labels)
        self.assertIn('semiconductor: "technology_hardware"', labels)
        self.assertIn('semicon_material: "technology_hardware"', labels)
        self.assertIn('display: "technology_hardware"', labels)
        self.assertIn('software: "digital_platform"', labels)
        self.assertIn('pharma: "healthcare"', labels)
        self.assertIn('steel: "materials"', labels)
        self.assertIn('auto: "mobility"', labels)
        self.assertIn("formatPublicTopIndustryLabel", scanner_page)

    def test_public_methodology_supports_filter_deep_links_and_industry_guide(self) -> None:
        app = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        shared_help = (UI_SHARED / "utils" / "scannerFilterHelp.ts").read_text(encoding="utf-8")

        for token in (
            "useSearchParams",
            "filterItemIdFromUrl",
            "selectedFilterParam",
            "selectManualItem",
            "setSearchParams({ filter: itemId }",
        ):
            self.assertIn(token, methodology_page)

        for token in (
            'path="/methodology/filters"',
            'path="/methodology/industry"',
        ):
            self.assertIn(token, app)

        for token in (
            "MethodologyTabs",
            "IndustryMethodologyGuide",
            "IndustryGuideVisual",
            "2. 산업군 안내",
            "산업군 탭 구조",
            "3M·6M·12M 초과수익 비교",
            "산업군 탭은 초과수익, 최근 흐름, 상대순위만 봅니다.",
            "업종 대비 초과수익과 현재 순위로 더 볼 종목을 좁힙니다.",
            "선택 산업군",
            "뉴스/공시/테마 근거판이 아닙니다.",
        ):
            self.assertIn(token, methodology_page)

        for token in (
            ".methodology-page-tabs",
            ".industry-guide-visual",
            ".industry-guide-browser",
            ".industry-guide-bar-row",
            ".industry-guide-grid",
            ".industry-guide-steps",
            ".industry-guide-rules",
        ):
            self.assertIn(token, global_css)

        for token in (
            'const [activeWorkbenchTab, setActiveWorkbenchTab] = useState<"filters" | "score">("filters");',
            "사용방법 보기",
            "scanner-workbench-tabs",
            "scanner-help-context-menu",
            "scanner-help-dialog",
            "이용안내에서 이어보기",
            "pattern: {",
            "score: {",
        ):
            self.assertIn(token, scanner_page + "\n" + shared_help)

        for removed_token in (
            "비교 조건",
            "compareRule",
            "filterGuideMenu",
            "filter-help-link",
            "filter-guide-context-menu",
            "이 필터 사용법 보기",
            "차트 모양은 하나만 선택합니다.",
            "보조 조건은 여러 개를 같이 선택할 수 있습니다.",
        ):
            self.assertNotIn(removed_token, scanner_page)

        self.assertNotIn('title: "비교 조건"', methodology_page)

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

        operator_stock_page = (OPERATOR_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/StockDetailReasonList", operator_stock_page)
        self.assertIn("@shared/adapters/publicReadModels", operator_stock_page)

        scanner_overview_component = (UI_SHARED / "components" / "ScannerPublicOverview.tsx").read_text(encoding="utf-8")
        for token in ("./SignalSnapshotStrip", "./ScannerResultsTable"):
            self.assertIn(token, scanner_overview_component, f"ScannerPublicOverview must compose shared token {token}")

        overview_component = (UI_SHARED / "components" / "LongTermPublicOverview.tsx").read_text(encoding="utf-8")
        for token in ("./LongTermSnapshotStrip", "./LongTermCandidatePreviewList", "./LongTermThemeSummaryList", "./LongTermIndustryExplorer"):
            self.assertIn(token, overview_component, f"LongTermPublicOverview must compose shared token {token}")

        operator_longterm_page = (OPERATOR_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
        self.assertIn("showIndustryExplorer", operator_longterm_page)

        side_nav = (OPERATOR_LAYOUT / "SideNav.tsx").read_text(encoding="utf-8")
        for token in (
            "종목검색",
            "산업군",
            "자동매매",
            'to: "/scanner"',
            'to: "/longterm"',
            'to: "/autotrade"',
            'tone: "public"',
            'tone: "operator"',
        ):
            self.assertIn(token, side_nav, f"SideNav must keep local/public split token {token}")
        for forbidden in ("AI Lab", "research-lab", "ResearchLab"):
            self.assertNotIn(forbidden, side_nav)

        app_layout = (OPERATOR_APP / "AppLayout.tsx").read_text(encoding="utf-8")
        for token in (
            "workspace-route-band",
            "is-public-safe-route",
            "is-operator-route",
        ):
            self.assertIn(token, app_layout, f"AppLayout must expose route-boundary token {token}")
        self.assertNotIn("research-lab", app_layout)

    def test_public_scanner_and_chart_contracts_expose_ma120_and_foreign_avg(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        shared_price_chart = (UI_SHARED / "components" / "StockPriceChart.tsx").read_text(encoding="utf-8")
        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        operator_stock_page = (OPERATOR_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        public_stock_types = (UI_SHARED / "types" / "publicStocks.ts").read_text(encoding="utf-8")
        static_fallback = (PUBLIC_WEB / "src" / "api" / "staticFallback.ts").read_text(encoding="utf-8")

        for token in (
            '"ma120"',
            'value: "ma120"',
            'ma120: (row) => row.ma120',
        ):
            self.assertIn(token, scanner_page)

        for token in (
            "120일선",
            "ma120",
        ):
            self.assertIn(token, methodology_page)

        for token in (
            "foreign_avg_source",
            "foreignAvg",
            "외국인 평균가",
        ):
            self.assertIn(token, shared_price_chart + "\n" + public_stock_page)

        self.assertIn("@shared/components/StockPriceChart", public_stock_page)
        self.assertIn("availableWindows={[60, 120, 240]}", public_stock_page)
        self.assertIn("localChartMaxWindow = 120", operator_stock_page)

        self.assertIn("Record<string, number | null>", public_stock_types)
        self.assertIn("longterm-summary.json", static_fallback)

    def test_public_scanner_uses_numbered_pagination_for_large_result_sets(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "SCANNER_PAGE_SIZE",
            "PAGE_NUMBER_WINDOW",
            "setCurrentPage(1)",
            "Math.ceil(filteredRows.length / SCANNER_PAGE_SIZE)",
            "filteredRows.slice(pageStart, pageStart + SCANNER_PAGE_SIZE)",
            'className="scanner-pagination"',
            'className="scanner-page-number-group"',
            'className={`scanner-page-number${page === safePage ? " active" : ""}`}',
        ):
            self.assertIn(token, scanner_page)

        self.assertNotIn("scanner-limit-note", scanner_page)

        for token in (
            ".scanner-pagination",
            ".scanner-page-number-group",
            ".scanner-page-number",
        ):
            self.assertIn(token, global_css)

    def test_public_scanner_top_area_stays_copy_light(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            'subtitle={scannedAt',
            'className="scanner-command-meta"',
            'className="subrail"',
            'className="scanner-pagination-status"',
            "가장 가까운 결과:",
            "적용된 상세 조건 없음",
            "종목명·코드·산업군으로 바로 찾기",
        ):
            self.assertNotIn(token, scanner_page)

        for token in (
            ".scanner-command-meta",
            ".subrail",
            ".scanner-pagination-status",
        ):
            self.assertNotIn(token, global_css)

    def test_public_scanner_keeps_only_primary_sorting_and_hides_state_ui(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
        scanner_overview = (UI_SHARED / "components" / "ScannerPublicOverview.tsx").read_text(encoding="utf-8")
        scanner_table = (UI_SHARED / "components" / "ScannerResultsTable.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            'const PRIMARY_SORT_KEYS = ["total_score", "scanned_at", "rs_score", "quality_score", "pattern_score"] as const;',
            "showStateColumn={false}",
            'PRIMARY_SORT_KEYS, ...(includeUserScore ? ["user_score"] : [])',
        ):
            self.assertIn(token, scanner_page)

        for token in (
            'const [signalState, setSignalState] = useState("all");',
            "<span>상태</span>",
            "<option value=\"all\">전체 상태</option>",
            "renderStateCell={(row) => (",
        ):
            self.assertNotIn(token, scanner_page)

        self.assertIn("showStateColumn?: boolean;", scanner_overview)
        self.assertIn("showStateColumn?: boolean;", scanner_table)
        self.assertIn("{showStateColumn ? <th>{labels.state}</th> : null}", scanner_table)
        self.assertIn(".scanner-filter-grid", global_css)


if __name__ == "__main__":
    unittest.main()
