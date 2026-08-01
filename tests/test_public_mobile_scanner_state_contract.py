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


if __name__ == "__main__":
    unittest.main()
