from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCANNER_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "ScannerPage.tsx"
SCANNER_RESULTS = ROOT / "ui-shared" / "components" / "ScannerResultsTable.tsx"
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

    def test_chart_candle_detail_opens_on_click_and_has_all_close_paths(self) -> None:
        chart = STOCK_PRICE_CHART.read_text(encoding="utf-8")

        for token in (
            "selectedCandleDate",
            "handlePointerUp",
            "dragged",
            "priceHit",
            "volumeHit",
            'event.key === "Escape"',
            'aria-label="선택한 봉 닫기"',
            'className={`candle-detail-popover',
            "시가",
            "종가",
            "고가",
            "저가",
            "거래량",
        ):
            self.assertIn(token, chart)

        self.assertIn("prev === target.date ? null : target.date", chart)
        self.assertIn("setSelectedCandleDate(null)", chart)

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
            'quality_score: "안정성"',
            'pattern_score: "차트 유형"',
            'anomaly_penalty: "공매도 감점"',
            'userScore.customActive ? key !== "total_score" : key !== "user_score"',
            'mobileVariant="decision"',
            "mobileRankOffset={pageStart}",
            "summaryRows={filteredRows}",
            'mobileSecondaryLabel="구성 점수"',
            '{ label: "차트", value: row.pattern_score }',
            "매수 신호·상승확률·수익 예측이 아닙니다.",
            "renderMobileTitleLink",
            'state={{ from: stockDetailReturnLocation }}',
        ):
            self.assertIn(token, scanner)
        for token in (
            'mobileVariant?: "standard" | "decision"',
            "mobileRankOffset?: number",
            "mobile-result-decision-head",
            "점수 구성",
        ):
            self.assertIn(token, results)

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


if __name__ == "__main__":
    unittest.main()
