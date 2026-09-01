from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GLOBAL_CSS = ROOT / "public-web" / "src" / "styles" / "global.css"


class MobileTouchCssContractTest(unittest.TestCase):
    def test_mobile_touch_css_contract(self) -> None:
        content = GLOBAL_CSS.read_text(encoding="utf-8")
        marker = "/* Mobile interaction integration */"
        self.assertIn(marker, content)
        mobile = content[content.index(marker) :]

        for token in (
            ".simulation-v2-mobile-trade-detail,\n.rs-mobile-list {\n  display: none;",
            "grid-template-columns: repeat(3, minmax(0, 1fr));",
            ".scanner-topic-heading,",
            ".scanner-topic-map button,",
            ".scanner-workbench-tabs button,",
            ".scanner-condition-buttons button,",
            ".mobile-result-action,",
            ".stock-detail-panel .table-action-link,",
            ".chart-controls .segmented-control button,",
            ".stock-detail-panel .chart-reset-button,",
            ".chart-annotation-toolbar button,",
            ".filter-manual-buttons button,",
            ".methodology-page-tabs a,",
            ".scanner-page-number,",
            "min-height: 44px;",
            ".simulation-v2-inline-fields input,",
            ".simulation-v2-date-range input {",
            ".chart-controls button:disabled,",
            "cursor: not-allowed;",
            ".simulation-v2-static-notice {",
            "background: transparent;",
            ".simulation-v2-mobile-trade-detail dl {",
            "grid-template-columns: repeat(2, minmax(0, 1fr));",
            ".simulation-v2-mobile-detail-link {",
            ".rs-table-shell-top,",
            ".rs-mobile-list {\n    display: grid;",
            ".rs-section-label > strong,",
            "white-space: nowrap;",
            "min-width: 8.5rem;",
            ".rs-mobile-group-row,",
            "min-height: 52px;",
            "border-radius: 0;",
            "box-shadow: none;",
            ".rs-detail-section {",
            "scroll-margin-top: 5rem;",
            "overflow-wrap: anywhere;",
            ":focus-visible",
        ):
            with self.subTest(token=token):
                self.assertIn(token, mobile)

        for token in (
            "height: clamp(19rem, 94vw, 24rem);",
            ".stock-detail-panel .chart-summary-name",
            "grid-auto-flow: column;",
            "grid-auto-columns: 7rem;",
            "flex-direction: row;",
        ):
            with self.subTest(token=token):
                self.assertIn(token, content)


if __name__ == "__main__":
    unittest.main()
