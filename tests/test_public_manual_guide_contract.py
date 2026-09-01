from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"


class PublicManualGuideContractTest(unittest.TestCase):
    def test_methodology_keeps_active_guides_and_merges_short_sale_guides(self) -> None:
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        redirects = (PUBLIC_WEB / "public" / "_redirects").read_text(encoding="utf-8")

        for token in (
            'label: "종목검색"',
            'label: "시뮬레이션"',
            'label: "리더·후발"',
            'label: "산업군"',
            'to: "/methodology"',
            'to: "/methodology?view=simulation"',
            'to: "/methodology?view=rs"',
            'to: "/methodology?view=industry"',
            'methodologyScreenGuides',
            'buildScreenGuideGroups("simulation")',
            'buildScreenGuideGroups("rs")',
            'label: "공매도·대차"',
            'to: "/methodology?view=short-sale"',
            'buildScreenGuideGroups("loan")',
            'buildScreenGuideGroups("short-sale")',
            "필터 설정",
            "산업군 분석",
            "RsGuidePanel",
            "ShortSaleGuidePanel",
        ):
            self.assertIn(token, methodology_page)

        tabs_start = methodology_page.index("const methodologyTabs")
        tabs_end = methodology_page.index("function MethodologyTabs", tabs_start)
        methodology_tabs = methodology_page[tabs_start:tabs_end]
        tab_order = [
            '{ view: "scanner", label: "종목검색"',
            '{ view: "rs", label: "리더·후발"',
            '{ view: "short-sale", label: "공매도·대차"',
            '{ view: "simulation", label: "시뮬레이션"',
            '{ view: "industry", label: "산업군"',
        ]
        tab_positions = [methodology_tabs.index(token) for token in tab_order]
        self.assertEqual(tab_positions, sorted(tab_positions))

        self.assertNotIn('{ view: "loan", label: "대차잔고", to: "/methodology?view=loan" }', methodology_page)
        self.assertNotIn('{ view: "short-sale", label: "공매도 거래", to: "/methodology?view=short-sale" }', methodology_page)

        self.assertIn('<Route path="/methodology" element={<MethodologyPage />} />', app_content)
        self.assertIn('if (value === "anomaly" || value === "loan") return "short-sale";', methodology_page)
        self.assertNotIn('to: "/methodology?view=anomaly"', methodology_page)
        self.assertNotIn('path="/manual"', app_content)
        self.assertIn("/manual /methodology 301", redirects)

        for removed_token in (
            "검색 필터",
            "검색필터",
            'active: "filters"',
            'view: "filters"',
            'path="/methodology/filters"',
            'path="/methodology/industry"',
        ):
            self.assertNotIn(removed_token, methodology_page)

    def test_methodology_page_guides_use_item_tabs_and_code_built_visuals(self) -> None:
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "NativeGuideVisual",
            "GuideProcessVisual",
            "GuideMetricVisual",
            "GuideRankingVisual",
            "GuideWeightVisual",
            'role="tablist"',
            'role="tab"',
            'role="tabpanel"',
            "aria-selected",
            "aria-controls",
            "aria-current",
            "handleManualTabKeyDown",
            'case "ArrowRight"',
            'case "Home"',
            "NativeGuideVisual item={selectedItem}",
            'buildScreenGuideGroups("simulation")',
            'buildScreenGuideGroups("rs")',
            'buildScreenGuideGroups("loan")',
            'buildScreenGuideGroups("short-sale")',
            "매수 확정 근거가 아닙니다",
            "대차잔고 상위 200종목 중",
            "methodology-flow-step-nav",
            "methodology-flow-layout",
            "공매도 → 대차 → 감점",
        ):
            self.assertIn(token, methodology_page)

        for removed_token in (
            "MethodologyScreenWalkthrough",
            "screenWalkthroughByView",
            "previewSrc",
            "/manual-previews/",
            "<img",
            "shouldShowFilterVisual",
            "RsMethodologyGuide",
            "GuideBarsVisual",
        ):
            self.assertNotIn(removed_token, methodology_page)
        for token in (
            ".filter-native-visual",
            ".guide-process-visual",
            ".guide-ranking-visual",
            ".guide-weight-visual",
        ):
            self.assertIn(token, global_css)
        self.assertNotIn(".methodology-screen-", global_css)
        self.assertNotIn(".rs-methodology-", global_css)
        self.assertNotIn(".guide-bars-plot", global_css)
        self.assertIn('"score-rs-focus": [65, 25, 10]', methodology_page)
        self.assertIn('"score-stability": [40, 30, 30]', methodology_page)
        self.assertNotIn('"score-custom": [', methodology_page)
        self.assertIn('if (item.id === "score-custom") return <GuideProcessVisual item={item} />;', methodology_page)
        self.assertIn('setSearchParams(nextParams, { replace: true });', methodology_page)
        self.assertNotIn('item.id.endsWith("-first") return <GuideBarsVisual', methodology_page)
        self.assertIn("max-height: min(22rem, 45vh);", global_css)
        self.assertIn("scrollbar-gutter: stable;", global_css)

    def test_manual_overview_includes_page_by_page_user_guides(self) -> None:
        manual_overview = (UI_SHARED / "components" / "ManualOverview.tsx").read_text(encoding="utf-8")

        for token in (
            "페이지별 사용법",
            "manual-page-index",
            "manual-guide-grid",
            "manual-guide-section",
            "manual-page-section",
            'id={`${guide.id}-guide`}',
            "언제 보는지",
            "먼저 볼 것",
            "바로 할 일",
            "다음 화면",
            "사용자가 궁금한 것",
        ):
            self.assertIn(token, manual_overview)

    def test_active_page_guides_reference_existing_preview_assets(self) -> None:
        preview_dir = PUBLIC_WEB / "public" / "manual-previews"
        manual_overview = (UI_SHARED / "components" / "ManualOverview.tsx").read_text(encoding="utf-8")
        expected_files = [
            preview_dir / "scanner.png",
            preview_dir / "simulation.png",
            preview_dir / "rs.png",
            preview_dir / "longterm.png",
            preview_dir / "anomaly.png",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing manual preview asset: {path}")
            self.assertIn(f'/manual-previews/{path.name}', manual_overview)


if __name__ == "__main__":
    unittest.main()
