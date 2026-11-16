from __future__ import annotations

import unittest
from pathlib import Path

from scripts.verify_kstock_public_site_browser import _verify_component_sort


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

    # Scanner dialog/filter behavior is exercised by the existing rendered
    # _verify_compact_scanner_filters smoke. Do not pin its retired inline markup.


if __name__ == "__main__":
    unittest.main()
