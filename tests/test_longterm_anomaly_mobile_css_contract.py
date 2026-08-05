from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CSS_PATH = ROOT / "public-web" / "src" / "styles" / "global.css"
LONGTERM_WORKSPACE = ROOT / "ui-shared" / "components" / "LongTermStockWorkspace.tsx"
ANOMALY_WORKSPACE = ROOT / "ui-shared" / "components" / "PublicAnomalyWorkspace.tsx"
CSS_MARKER = "/* Long-term and anomaly mobile list controls */"


class LongtermAnomalyMobileCssContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        css = CSS_PATH.read_text(encoding="utf-8")
        cls.css = css
        cls.mobile_css = css[css.index(CSS_MARKER) :]

    def test_mobile_controls_and_lists_are_present_in_workspace_markup(self) -> None:
        longterm = LONGTERM_WORKSPACE.read_text(encoding="utf-8")
        anomaly = ANOMALY_WORKSPACE.read_text(encoding="utf-8")
        for token in (
            "longterm-stock-mobile-toolbar",
            "longterm-stock-search-field",
            "longterm-stock-mobile-sort-controls",
            "longterm-stock-result-count",
            "visibleListPageNumbers",
            "scanner-page-number-group",
            "scanner-page-number",
            "scanner-page-nav",
        ):
            self.assertIn(token, longterm)
        self.assertNotIn('aria-label="페이지 선택"', longterm)
        for token in (
            "anomaly-mobile-sort-controls",
            "anomaly-mobile-list",
            "anomaly-mobile-row",
            "anomaly-mobile-risk-summary",
            "anomaly-pagination-controls",
            "anomaly-page-number-group",
        ):
            self.assertIn(token, anomaly)

    def test_longterm_toolbar_uses_mobile_grid_and_44px_controls(self) -> None:
        css = self.mobile_css
        self.assertRegex(
            css,
            re.compile(
                r"@media \(max-width: 860px\).*?"
                r"\.longterm-stock-mobile-toolbar\s*\{.*?display:\s*grid;.*?"
                r"\.longterm-stock-mobile-sort-controls\s*\{.*?grid-template-columns:.*?"
                r"\.longterm-stock-search-field input,.*?min-height:\s*44px;",
                re.DOTALL,
            ),
        )
        self.assertIn(".scanner-page-number-group {", self.css)
        self.assertIn(".scanner-page-number,", self.css)
        self.assertIn(".scanner-page-gap {", self.css)

    def test_anomaly_table_switches_to_divider_list_below_720px(self) -> None:
        css = self.mobile_css
        self.assertIn(
            ".longterm-stock-mobile-toolbar,\n.anomaly-mobile-list,\n.anomaly-mobile-sort-controls {\n  display: none;",
            css,
        )
        self.assertRegex(
            css,
            re.compile(
                r"@media \(max-width: 720px\).*?"
                r"\.anomaly-hub-table-shell\s*\{\s*display:\s*none;.*?"
                r"\.anomaly-mobile-list\s*\{.*?display:\s*grid;.*?"
                r"\.anomaly-mobile-row\s*\{.*?border-bottom:\s*1px solid var\(--line\);",
                re.DOTALL,
            ),
        )
        for token in (
            ".anomaly-mobile-row-head {",
            ".anomaly-mobile-rank {",
            ".anomaly-mobile-data-status {",
            ".anomaly-mobile-risk-summary {",
            ".anomaly-observation-list {",
            "overflow-wrap: anywhere;",
            "word-break: break-word;",
        ):
            self.assertIn(token, css)

    def test_touch_focus_disabled_and_unavailable_states_are_explicit(self) -> None:
        css = self.mobile_css
        for token in (
            "min-height: 44px;",
            ":focus-visible",
            ":disabled",
            "opacity: 0.45;",
            ".anomaly-collection-status.is-unavailable {",
            "color: var(--warning);",
            "background: transparent;",
            "box-shadow: none;",
            ".anomaly-mobile-sort-button.is-active",
            ".anomaly-page-number.is-active",
        ):
            self.assertIn(token, css)


if __name__ == "__main__":
    unittest.main()
