from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CSS_PATH = ROOT / "public-web" / "src" / "styles" / "global.css"
LONGTERM_WORKSPACE = ROOT / "ui-shared" / "components" / "LongTermStockWorkspace.tsx"
LONGTERM_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "LongTermPage.tsx"
LONGTERM_INDUSTRY = ROOT / "ui-shared" / "components" / "LongTermIndustryExplorer.tsx"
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
            "anomaly-mobile-penalty",
            "anomaly-pagination-controls",
            "anomaly-page-number-group",
        ):
            self.assertIn(token, anomaly)
        self.assertNotIn("anomaly-mobile-info-icon", anomaly)
        self.assertNotIn("PublicMobileObservationDetails", anomaly)

    def test_longterm_mobile_keeps_original_score_context_without_candidate_score_card(self) -> None:
        longterm = LONGTERM_WORKSPACE.read_text(encoding="utf-8")
        for token in (
            "장기점수 구성",
            "장기점수 산업 60 / 종목 25 / 안정성 15",
            "장기 연구 후보 정렬",
            "<option value=\"judgment\">검토 상태</option>",
            'renderSortHeader("judgment", "검토 상태"',
        ):
            self.assertIn(token, longterm)
        self.assertNotIn("후발연동 보기", longterm)

    def test_longterm_mobile_reference_structure_is_real_and_linked(self) -> None:
        page = LONGTERM_PAGE.read_text(encoding="utf-8")
        industry = LONGTERM_INDUSTRY.read_text(encoding="utf-8")
        stock = LONGTERM_WORKSPACE.read_text(encoding="utf-8")
        for token in (
            "longterm-mobile-page-title",
            "autoSelectFirstIndustry={!requestedIndustry}",
        ):
            self.assertIn(token, page)
        self.assertNotIn("longterm-mobile-quick-nav", page)
        self.assertNotIn("longterm-mobile-boundary", page)
        for token in (
            "longterm-mobile-industry-view",
            "longterm-mobile-industry-tabs",
            "longterm-mobile-industry-list",
            "longterm-mobile-industry-row",
            "longterm-mobile-industry-chart",
            "기간별 수익률 비교",
            "longterm-mobile-industry-return",
            "상승 추세",
            "전환 초입",
            "회복 진행",
            "혼조 구간",
            "과열 후 둔화",
            "약세 지속",
        ):
            self.assertIn(token, industry)
        self.assertNotIn("longterm-mobile-industry-sparkline", industry)
        for token in (
            "candidateCompositeScore",
            "renderPublicMobileCandidateRow",
            "longterm-mobile-candidate-row is-compact",
            "longterm-mobile-compact-periods",
        ):
            self.assertIn(token, stock)
        self.assertNotIn("longterm-mobile-candidate-score", stock)
        self.assertNotIn("longterm-mobile-candidate-score", self.css)
        self.assertNotIn("longterm-stock-industry-change", stock)
        self.assertNotIn("후발연동 보기", stock)
        for token in (
            ".longterm-mobile-industry-view",
            ".longterm-mobile-industry-chart",
            ".longterm-mobile-industry-return",
            ".longterm-stock-industry-change",
            ".longterm-mobile-candidate-row.is-compact",
        ):
            self.assertIn(token, self.css)
        self.assertNotIn(".longterm-mobile-quick-nav", self.css)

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
            ".anomaly-mobile-observation-strip {",
            "overflow-wrap: anywhere;",
            "word-break: break-word;",
        ):
            self.assertIn(token, css)
        self.assertNotIn(".anomaly-mobile-info-icon", css)
        self.assertNotIn(".anomaly-mobile-extra-observations", css)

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
