from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCANNER_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "ScannerPage.tsx"
SCANNER_RESULTS = ROOT / "ui-shared" / "components" / "ScannerResultsTable.tsx"
SCANNER_OVERVIEW = ROOT / "ui-shared" / "components" / "ScannerPublicOverview.tsx"
STOCK_DETAIL_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "StockDetailPage.tsx"
APP_LAYOUT = ROOT / "public-web" / "src" / "app" / "AppLayout.tsx"
STOCK_PRICE_CHART = ROOT / "ui-shared" / "components" / "StockPriceChart.tsx"
STOCK_TYPES = ROOT / "ui-shared" / "types" / "publicStocks.ts"
STATIC_FALLBACK = ROOT / "public-web" / "src" / "api" / "staticFallback.ts"
METHODOLOGY_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "MethodologyPage.tsx"
PUBLIC_CONTROL_SHELL = ROOT / "ui-shared" / "components" / "PublicControlShell.tsx"
GLOBAL_CSS = ROOT / "public-web" / "src" / "styles" / "global.css"


class PublicMobileScannerStateContractTest(unittest.TestCase):
    def test_scanner_filters_and_page_are_restored_from_the_url(self) -> None:
        content = SCANNER_PAGE.read_text(encoding="utf-8")

        for token in (
            "useSearchParams",
            "readScannerRouteState",
            "writeScannerRouteState",
            'searchParams.get("q")',
            'searchParams.get("industry")',
            'searchParams.get("pattern")',
            'searchParams.getAll("condition")',
            'searchParams.getAll("rule")',
            'searchParams.get("sort")',
            'searchParams.get("page")',
        ):
            self.assertIn(token, content)

    def test_initial_restored_page_is_not_immediately_reset(self) -> None:
        content = SCANNER_PAGE.read_text(encoding="utf-8")

        self.assertIn("previousPaginationResetKeyRef", content)
        self.assertIn("previousPaginationResetKeyRef.current === null", content)

    def test_navigation_detail_mobile_uses_router_history_and_restores_scroll(self) -> None:
        scanner_page = SCANNER_PAGE.read_text(encoding="utf-8")
        scanner_results = SCANNER_RESULTS.read_text(encoding="utf-8")
        stock_detail = STOCK_DETAIL_PAGE.read_text(encoding="utf-8")
        app_layout = APP_LAYOUT.read_text(encoding="utf-8")

        self.assertIn("renderMobileDetailLink", scanner_results)
        self.assertIn("renderMobileDetailLink={(href)", scanner_page)
        self.assertIn('const stockDetailReturnLocation = `${location.pathname}${location.search}${location.hash}`;', scanner_page)
        self.assertGreaterEqual(scanner_page.count("state={{ from: stockDetailReturnLocation }}"), 4)
        for token in ("hasReturnLocation", "navigate(-1)", "목록으로"):
            self.assertIn(token, stock_detail)
        for token in (
            "useNavigationType",
            'navigationType === "POP"',
            "scrollPositionsByLocationKey",
            "restoreScrollPositionWhenReady",
            "new ResizeObserver(attempt)",
            "window.setInterval(attempt, 100)",
            "savedPosition <= maxScrollTop + 1",
            'window.history.scrollRestoration = "manual"',
            "pathnameChanged",
        ):
            self.assertIn(token, app_layout)

    def test_navigation_detail_mobile_limits_chart_windows_only_for_static_fallback(self) -> None:
        chart = STOCK_PRICE_CHART.read_text(encoding="utf-8")
        stock_types = STOCK_TYPES.read_text(encoding="utf-8")
        static_fallback = STATIC_FALLBACK.read_text(encoding="utf-8")

        for token in (
            "supportedWindows",
            "!chart?.static_fallback || period <= totalCandles",
            "!chart?.static_fallback || supportedWindows.includes(activePeriod)",
            "supportedWindows.map",
            "aria-selected={period === activePeriod}",
        ):
            self.assertIn(token, chart)
        self.assertIn("static_fallback?: boolean;", stock_types)
        stock_fallback = static_fallback[static_fallback.index("async function loadStockFallback") :]
        self.assertIn("{ ...chart, static_fallback: true }", stock_fallback)
        self.assertIn("static_fallback: true,", stock_fallback)

    def test_chart_does_not_claim_application_role_without_keyboard_controls(self) -> None:
        chart = STOCK_PRICE_CHART.read_text(encoding="utf-8")

        self.assertNotIn('role="application"', chart)
        self.assertIn('className="chart-svg" role="img"', chart)

    def test_navigation_detail_mobile_reveals_selected_methodology_content(self) -> None:
        methodology = METHODOLOGY_PAGE.read_text(encoding="utf-8")

        for token in (
            "detailPanelRef",
            "revealDetail: true",
            'window.matchMedia("(max-width: 720px)")',
            "panel.focus({ preventScroll: true })",
            "panel.scrollIntoView",
        ):
            self.assertIn(token, methodology)

    def test_mobile_scanner_sort_and_compact_decision_rows_preserve_url_contract(self) -> None:
        scanner = SCANNER_PAGE.read_text(encoding="utf-8")
        results = SCANNER_RESULTS.read_text(encoding="utf-8")
        overview = SCANNER_OVERVIEW.read_text(encoding="utf-8")
        control_shell = PUBLIC_CONTROL_SHELL.read_text(encoding="utf-8")

        for token in (
            "mobileSort?: ReactNode",
            'className="public-control-mobile-sort"',
        ):
            self.assertIn(token, control_shell)
        for token in (
            'mobileSort={mobileSortControls}',
            'total_score: "비교점수"',
            'user_score: "사용자 점수"',
            'rs_score: "후발연동"',
            'quality_score: "가격·거래 안정성"',
            'pattern_score: "차트 유형"',
            'anomaly_penalty: "공매도 감점"',
            'userScore.customActive ? key !== "total_score" : key !== "user_score"',
            'mobileVariant="decision"',
            "mobileRankOffset={pageStart}",
            "summaryRows={filteredRows}",
            'mobileSecondaryLabel="구성 점수"',
            '{ label: "차트 유형", value: row.pattern_score }',
            '{ label: "가격·거래 안정성", value: userScore.customActive ? computeUserQualityScore(row, activeQualityWeights) : row.quality_score }',
            'mobileBoundary="후보 비교용 · 추천이나 주문 신호 아님"',
            "renderMobileTitleLink",
            'state={{ from: stockDetailReturnLocation }}',
        ):
            self.assertIn(token, scanner)
        self.assertNotIn("현재 스냅샷의 비교·정렬값입니다.", scanner)
        for token in (
            'mobileVariant?: "standard" | "decision"',
            "mobileRankOffset?: number",
            "mobile-result-decision-head",
            "점수 구성",
        ):
            self.assertIn(token, results)
        for token in ("mobileBoundary?: ReactNode", 'className="scanner-mobile-boundary"'):
            self.assertIn(token, overview)

    def test_mobile_hides_score_workbench_and_keeps_row_composition(self) -> None:
        scanner = SCANNER_PAGE.read_text(encoding="utf-8")
        css = GLOBAL_CSS.read_text(encoding="utf-8")

        self.assertIn(
            'className={`scanner-advanced-panel${activeWorkbenchTab === "score" ? " is-score-tab" : ""}`}',
            scanner,
        )
        self.assertIn(
            ".public-shell .scanner-public-control-shell .scanner-advanced-panel.is-score-tab",
            css,
        )
        self.assertIn(
            ".public-shell .scanner-public-control-shell .scanner-workbench-tabs",
            css,
        )
        self.assertIn("display: none !important;", css)

    def test_mobile_bottom_navigation_has_safe_area_and_dismissible_more_menu(self) -> None:
        layout = APP_LAYOUT.read_text(encoding="utf-8")
        css = GLOBAL_CSS.read_text(encoding="utf-8")

        for label in ("검색", "RS", "공매도", "시뮬", "산업", "더보기"):
            self.assertIn(label, layout)
        for token in (
            "isMobileMoreOpen",
            "closeOnOutsidePointer",
            'event.key === "Escape"',
            "mobileMoreButtonRef.current?.focus()",
            'aria-expanded={isMobileMoreOpen}',
            'aria-controls="public-mobile-more-menu"',
            "const isRouteActive",
            'aria-current={isMobileActive ? "page" : undefined}',
        ):
            self.assertIn(token, layout)
        self.assertLess(
            layout.index('<nav className="public-mobile-nav"'),
            layout.index('id="public-mobile-more-menu"'),
        )
        for token in (
            "@media (max-width: 720px)",
            "position: fixed",
            "safe-area-inset-bottom",
            "grid-template-columns: repeat(6, minmax(0, 1fr))",
            "min-height: 44px",
            "position: fixed",
            ".public-shell .public-parameter-settings-panel",
            "top: 0.75rem",
            "right: 0.8rem",
            "left: 0.8rem",
            "width: auto",
            "max-height: calc(100dvh - 5.8rem - env(safe-area-inset-bottom))",
        ):
            self.assertIn(token, css)

    def test_mobile_stock_detail_keeps_collapsed_score_formula_and_boundary(self) -> None:
        workspace = (ROOT / "ui-shared" / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")
        css = GLOBAL_CSS.read_text(encoding="utf-8")
        for token in (
            'label: "후발연동 점수"',
            'label: "차트 유형 점수"',
            'label: "가격·거래 품질"',
            'className="stock-detail-score-basis"',
            'className="stock-detail-mobile-boundary"',
            'className="stock-detail-mobile-evidence"',
            '<summary>{mobileEvidenceLabel}</summary>',
            'className="stock-detail-score-disclosure"',
            'className="stock-detail-score-summary"',
            "선정·계산 근거",
            'title="추가 선정 근거"',
            "scoreCalculationRows",
            "hasScoreFormula",
            "publicControls && (totalScore !== null || fallbackScoreRows.length || publicReasons.length)",
        ):
            self.assertIn(token, workspace)
        for token in (".stock-detail-mobile-boundary", ".stock-detail-mobile-evidence", ".stock-detail-score-table-row", "min-height: 44px;", ".stock-detail-desktop-extra"):
            self.assertIn(token, css)


if __name__ == "__main__":
    unittest.main()
