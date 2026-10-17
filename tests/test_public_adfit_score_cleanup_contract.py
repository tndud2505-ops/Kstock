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

    # Scanner dialog/filter behavior is exercised by the existing rendered
    # _verify_compact_scanner_filters smoke. Do not pin its retired inline markup.


if __name__ == "__main__":
    unittest.main()
