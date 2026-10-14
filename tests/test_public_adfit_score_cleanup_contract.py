from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import Mock

from scripts.verify_kstock_public_site_browser import _observe_ad_layout


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"


class PublicAdFitScoreCleanupContractTest(unittest.TestCase):
    def test_optional_ad_geometry_warns_but_browser_errors_propagate(self) -> None:
        page = Mock()
        page.evaluate.return_value = {
            "usable": 1440, "units": [], "detail": [], "frame": [],
            "rail": [{"x": 1280, "width": 159.5, "height": 600.5}],
        }
        self.assertEqual(_observe_ad_layout(page, [], rail=True, detail=False)["warnings"], [])
        page.evaluate.return_value["rail"] = []
        result = _observe_ad_layout(page, [], rail=True, detail=False)
        self.assertTrue(result["warnings"])
        self.assertEqual(result["observed"]["rail"], [])
        page.evaluate.side_effect = RuntimeError("browser disconnected")
        with self.assertRaisesRegex(RuntimeError, "browser disconnected"):
            _observe_ad_layout(page, [], rail=True, detail=False)

    def test_desktop_banner_uses_the_approved_right_rail_unit(self) -> None:
        banner = (PUBLIC_WEB / "src" / "app" / "AdsterraBanner.tsx").read_text(encoding="utf-8")
        layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        stylesheet = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            'id: "31574308"',
            'key: "4c008a283dbf9b9394d7a3307914761b"',
            'loaderSrc: "https://bauval.org/22/4c008a283dbf9b9394d7a3307914761b"',
            'width: 160',
            'height: 600',
            'sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"',
            '"(min-width: 1360px)"',
            "useDesktopAdVisibility",
        ):
            self.assertIn(token, banner)
        self.assertIn("showDesktopAd", layout)
        ad_route_helper = layout[layout.index("function isAdEligibleRoute") : layout.index("const primaryNavItems")]
        self.assertNotIn(r"/^\/stocks\/[0-9]{6}$/", ad_route_helper)
        self.assertIn("@media (min-width: 1360px)", stylesheet)
        self.assertIn("grid-template-columns: 4.7rem minmax(0, 1fr) 160px;", stylesheet)
        self.assertNotIn("DAN-NuCEQmwakaAKHv6p", banner)
        self.assertNotIn("DAN-BSqyibr7MQgFxk0p", banner)
        self.assertNotIn("public-adfit-banner.is-mobile", stylesheet)

    def test_stock_chart_ad_uses_adsterra_on_desktop_and_adfit_on_mobile(self) -> None:
        banner = (PUBLIC_WEB / "src/app/DetailAdBanner.tsx").read_text(encoding="utf-8")
        full_chart = (PUBLIC_WEB / "src/pages/public/PublicStockFullChartView.tsx").read_text(encoding="utf-8")
        adsterra = (PUBLIC_WEB / "src/app/AdsterraBanner.tsx").read_text(encoding="utf-8")
        self.assertIn('HORIZONTAL_AD_UNITS[device]', banner)
        devices = (PUBLIC_WEB / "src/app/adFitDevice.ts").read_text(encoding="utf-8")
        self.assertIn('ADSTERRA_DETAIL_RECTANGLE', banner)
        self.assertIn('<AdsterraDetailBanner />', banner)
        for token in (
            'id: "31644189"',
            'key: "d98cfb7ed985d3b34d75cf5952772e3e"',
            'loaderSrc: "https://bauval.org/22/d98cfb7ed985d3b34d75cf5952772e3e"',
            'width: 300',
            'height: 250',
        ):
            self.assertIn(token, adsterra)
        self.assertFalse((PUBLIC_WEB / "src/app/AdcashBanner.tsx").exists())
        self.assertFalse((PUBLIC_WEB / "public/ads/adcash-300x250.html").exists())
        self.assertNotIn("DAN-fXD8B0aG9OwvB1aY", devices)
        self.assertIn('data-ad-onfail={callbackName}', banner)
        self.assertIn('if (device === "desktop" || !fits || !unit.id) return;', banner)
        self.assertNotIn('DAN-GTqJvgn78A4iTE9E', banner)
        self.assertIn('className="mobile-chart-bottom-ad"', full_chart)
        self.assertGreater(full_chart.rindex('<DetailAdBanner'), full_chart.index('id="stock-full-chart-rail-body"'))


    def test_scanner_groups_filters_and_integrates_the_score_tab(self) -> None:
        scanner = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        stylesheet = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            'className="scanner-advanced-panel scanner-chart-filter-panel"',
            'className="scanner-advanced-panel scanner-condition-filter-panel"',
            'className="scanner-section-summary-title">차트 유형</span>',
            'className="scanner-section-summary-title">세부 조건</span>',
            'className="scanner-workbench-panel"',
            'aria-label="차트 유형"',
            'aria-label="조건 선택"',
            'role="tablist"',
            'aria-label="조건 종류"',
            'aria-controls="scanner-metric-builder"',
            'aria-controls="scanner-comparison-builder"',
            'aria-controls="scanner-score-builder"',
            '빠른 조건',
            '수치·위치',
            '선 관계·교차',
            '점수',
            'className="scanner-representative-presets" aria-label="빠른 조건"',
            'className="scanner-preset-row scanner-trade-filter-presets"',
            'origin: "score"',
            'origin: "quick"',
        ):
            self.assertIn(token, scanner)
        for removed_token in (
            'scanner-tab-quick',
            'scanner-quick-conditions',
            "activeWorkbenchTab",
            "scanner-workbench-tabs",
            "scanner-score-panel",
            'nextParams.set("tab"',
            'searchParams.get("tab")',
            'aria-label="빠른 차트 조건"',
            'aria-label="거래 특성"',
        ):
            self.assertNotIn(removed_token, scanner)
        self.assertNotIn(".scanner-workbench-tabs", stylesheet)
        self.assertIn('const CHART_TYPE_VALUES = ["BREAKOUT_READY", "EARLY_TURN", "TIGHT_BASE", "UP_CHANNEL"]', scanner)
        self.assertIn('searchParams.getAll("compare")', scanner)
        self.assertIn('label: "20일선 재돌파 후 근접"', scanner)
        self.assertIn('{ left: "current_price", operator: ">", right: "ma5", withinDays: null }', scanner)
        self.assertIn('{ left: "ma5", operator: ">", right: "ma20", withinDays: null }', scanner)
        self.assertIn('{ left: "ma60", operator: ">", right: "ma120", withinDays: null }', scanner)
        trend_pullback = scanner[scanner.index('key: "trend_pullback"') : scanner.index('key: "bullish_alignment"')]
        self.assertIn('patternName: ""', trend_pullback)
        self.assertIn('{ field: "slope20", operator: ">", value: 0 }', trend_pullback)
        self.assertIn('{ field: "slope60", operator: ">=", value: 0 }', trend_pullback)
        self.assertIn('detail={preset.detail}', scanner)
        self.assertIn('aria-label={`${preset.label}. ${preset.detail}`}', scanner)
        self.assertIn('setMetricRules((prev) => [', scanner)
        self.assertIn('setComparisonRules((prev) => [', scanner)
        # Quick selections already replace one another; independently authored
        # rules remain ANDed. The compact presentation must preserve that model.
        self.assertIn('setSelectedChartConditions(preset.chartConditions ?? [])', scanner)
        apply_preset = scanner[scanner.index('const applyChartPreset =') : scanner.index('const applyQuickChartCondition =')]
        self.assertEqual(apply_preset.count('...prev.filter((rule) => rule.origin !== "quick")'), 2)
        self.assertNotIn('setMetricRules(preset.metricRules)', scanner)
        self.assertNotIn('setComparisonRules(preset.comparisonRules)', scanner)
        self.assertNotIn('setSelectedChartConditions((prev) => uniqueValues([...prev, ...(preset.chartConditions ?? [])]))', scanner)
        self.assertIn('comparisonDraft.operator.startsWith("cross_") ? (', scanner)
        self.assertIn('const COMPARISON_OPERATOR_HELP', scanner)
        self.assertIn('aria-label={`교차 발생 시점.', scanner)
        self.assertNotIn('disabled={!comparisonDraft.operator.startsWith("cross_")}', scanner)


if __name__ == "__main__":
    unittest.main()
