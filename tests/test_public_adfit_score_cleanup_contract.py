from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"


class PublicAdFitScoreCleanupContractTest(unittest.TestCase):
    def test_desktop_adfit_uses_the_approved_right_rail_unit(self) -> None:
        banner = (PUBLIC_WEB / "src" / "app" / "KakaoAdFitBanner.tsx").read_text(encoding="utf-8")
        layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        stylesheet = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            'id: "DAN-nAlLQwAbcgXEhRnk"',
            'width: "160"',
            'height: "600"',
            '"https://t1.kakaocdn.net/kas/static/ba.min.js"',
            '"(min-width: 1360px)"',
            "useDesktopAdFitVisibility",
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

    def test_stock_chart_ad_is_above_the_header_and_requires_a_thin_unit(self) -> None:
        banner = (PUBLIC_WEB / "src" / "app" / "KakaoAdFitChartBanner.tsx").read_text(encoding="utf-8")
        inline = (PUBLIC_WEB / "src" / "app" / "KakaoAdFitInlineBanner.tsx").read_text(encoding="utf-8")
        devices = (PUBLIC_WEB / "src" / "app" / "adFitDevice.ts").read_text(encoding="utf-8")
        full_chart = (PUBLIC_WEB / "src" / "pages" / "public" / "PublicStockFullChartView.tsx").read_text(encoding="utf-8")
        stylesheet = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        self.assertIn('placement="chart"', banner)
        self.assertIn('HORIZONTAL_AD_UNITS[device]', inline)
        self.assertIn('data-ad-onfail={callbackName}', inline)
        self.assertIn('if (!fits || !unitId) return null;', inline)
        self.assertNotIn('VITE_PUBLIC_ADFIT_CHART_TOP_UNIT_ID', banner + inline)
        self.assertIn('desktop: { id: "DAN-Uv3alcRAev4IbHur", width: 728, height: 90 }', devices)
        self.assertIn('"mobile-tablet": { id: "DAN-BSqyibr7MQgFxk0p", width: 320, height: 50 }', devices)
        self.assertIn("KakaoAdFitChartBanner", full_chart)
        self.assertNotIn('DAN-GTqJvgn78A4iTE9E', banner)
        self.assertLess(full_chart.index('<KakaoAdFitChartBanner'), full_chart.index('<header className="stock-full-chart-header"'))
        self.assertNotIn('stock-full-chart-rail-ad', full_chart)
        self.assertIn(".public-chart-ad-container", stylesheet)
        self.assertIn(".public-chart-ad-container.is-empty", stylesheet)
        self.assertIn(".stock-full-chart-view:has(> .public-chart-ad-container:not(.is-empty))", stylesheet)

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
