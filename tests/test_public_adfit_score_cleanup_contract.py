from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.verify_kstock_public_site_browser import _ad_probe_step, _observe_ad_layout, _verify_component_sort


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"


class PublicAdFitScoreCleanupContractTest(unittest.TestCase):
    def test_component_sort_waits_for_direction_and_data_without_accepting_bad_order(self) -> None:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_default_timeout(2000)
                page.route("https://sort.test/**", lambda route: route.fulfill(body="""
                    <table class="scanner-data-table"><tbody><tr>
                    <td data-label="score"><strong>90</strong></td>
                    <td data-label="score"><strong>10</strong></td>
                    <td data-label="score"><strong>—</strong></td>
                    </tr></tbody></table>""", content_type="text/html"))
                page.goto("https://sort.test/?sort=trend_structure_score&order=desc")
                page.evaluate("""() => {
                    const cells = document.querySelectorAll('strong');
                    setTimeout(() => {
                        history.replaceState(null, '', '?sort=trend_structure_score&order=asc');
                        cells.forEach(cell => cell.textContent = '—');
                    }, 100);
                    setTimeout(() => {
                        cells[0].textContent = '10'; cells[1].textContent = '90';
                        window.loaded = true;
                    }, 250);
                }""")
                _verify_component_sort(page, "trend_structure_score", "score", "asc")
                self.assertTrue(page.evaluate("window.loaded"))
                page.evaluate("document.querySelector('strong').textContent = '99'")
                with self.assertRaisesRegex(RuntimeError, "disagree with header sort"):
                    _verify_component_sort(page, "trend_structure_score", "score", "asc")
                page.evaluate("document.querySelector('strong').textContent = '—'")
                with self.assertRaisesRegex(RuntimeError, "mixed into numeric sort"):
                    _verify_component_sort(page, "trend_structure_score", "score", "asc")
                page.set_default_timeout(150)
                page.evaluate("document.querySelectorAll('strong').forEach(cell => cell.textContent = '—')")
                with self.assertRaises(PlaywrightTimeoutError):
                    _verify_component_sort(page, "trend_structure_score", "score", "asc")
            finally:
                browser.close()

    def test_optional_ad_steps_share_budget_without_hiding_browser_failures(self) -> None:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        page, action = Mock(), Mock(return_value="observed")
        with patch("scripts.verify_kstock_public_site_browser.time.monotonic", side_effect=[10, 29, 30]):
            self.assertEqual(_ad_probe_step(page, 30, action), "observed")
            _ad_probe_step(page, 30, action, timeout=2000)
            self.assertEqual(page.set_default_timeout.call_args.args, (1000,))
            action.assert_called_with(timeout=1000)
            with self.assertRaises(PlaywrightTimeoutError):
                _ad_probe_step(page, 30, action)
            self.assertEqual(action.call_count, 2)
        action.side_effect = RuntimeError("browser disconnected")
        with patch("scripts.verify_kstock_public_site_browser.time.monotonic", return_value=10):
            with self.assertRaisesRegex(RuntimeError, "browser disconnected"):
                _ad_probe_step(page, 30, action)

    def test_optional_ad_geometry_warns_but_browser_errors_propagate(self) -> None:
        page = Mock()
        expected = [["DAN-Uv3alcRAev4IbHur", "728", "90"]]
        page.evaluate.return_value = {
            "usable": 1440, "units": expected,
            "frame": [{"x": 356, "width": 728.5, "height": 90.5}],
        }
        self.assertEqual(_observe_ad_layout(page, expected)["warnings"], [])
        page.evaluate.return_value["frame"] = []
        result = _observe_ad_layout(page, expected)
        self.assertTrue(result["warnings"])
        page.evaluate.side_effect = RuntimeError("browser disconnected")
        with self.assertRaisesRegex(RuntimeError, "browser disconnected"):
            _observe_ad_layout(page, expected)

    def test_all_ad_placements_use_existing_native_adfit_units(self) -> None:
        devices = (PUBLIC_WEB / "src/app/adFitDevice.ts").read_text(encoding="utf-8")
        self.assertIn('desktop: { id: "DAN-Uv3alcRAev4IbHur", width: 728, height: 90 }', devices)
        self.assertIn('"mobile-tablet": { id: "DAN-BSqyibr7MQgFxk0p", width: 320, height: 50 }', devices)
        self.assertIn('id: "DAN-nAlLQwAbcgXEhRnk", width: 160, height: 600', devices)
        for name in ("DetailAdBanner.tsx", "KakaoAdFitInlineBanner.tsx"):
            banner = (PUBLIC_WEB / "src/app" / name).read_text(encoding="utf-8")
            self.assertIn("HORIZONTAL_AD_UNITS[device]", banner)
            self.assertIn("https://t1.kakaocdn.net/kas/static/ba.min.js", banner)
            self.assertIn("data-ad-onfail={callbackName}", banner)
        for source in (PUBLIC_WEB / "src").rglob("*.tsx"):
            content = source.read_text(encoding="utf-8")
            self.assertNotIn("bauval.org", content, str(source))
            self.assertNotIn("Adsterra", content, str(source))
        full_chart = (PUBLIC_WEB / "src/pages/public/PublicStockFullChartView.tsx").read_text(encoding="utf-8")
        self.assertEqual(full_chart.count("<DetailAdBanner"), 1)
        self.assertLess(full_chart.index("<DetailAdBanner"), full_chart.index('className={`stock-full-chart-layout'))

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
