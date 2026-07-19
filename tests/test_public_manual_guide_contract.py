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
            'label: "RS"',
            'label: "산업군"',
            'to: "/methodology"',
            'to: "/methodology?view=simulation"',
            'to: "/methodology?view=rs"',
            'to: "/methodology?view=industry"',
            'methodologyScreenGuides',
            'buildScreenGuideGroups("simulation")',
            'buildScreenGuideGroups("rs")',
            'label: "공매도"',
            'to: "/methodology?view=short-sale"',
            'buildScreenGuideGroups("loan")',
            'buildScreenGuideGroups("short-sale")',
            "필터 설정",
            "산업군 분석",
            "RsGuidePanel",
            "ShortSaleGuidePanel",
        ):
            self.assertIn(token, methodology_page)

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
            "대차잔고와 공매도 거래 흐름",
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

    def test_methodology_uses_full_virtual_workspaces_for_simulation_rs_and_short_sale(self) -> None:
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "SimulationGuidePanel",
            "RsGuideWorkspace",
            "ShortSaleGuideWorkspace",
            "GuideCalloutList",
            "가상 시뮬레이션",
            "추천 유지형",
            "목표·손절형",
            "수수료와 슬리피지는 현재 결과에 포함되지 않습니다",
            "RS 비교 점수",
            "리더와의 RS 갭 70% · 차트 유사도 30%",
            "저장 RS 점수와 다른 화면용 비교 값",
            "공매도 거래비중",
            "공매도 거래량은 순보유잔고가 아닙니다",
            "설명용 가상 화면입니다",
            'className={isRichScreenGuide ? "filter-manual-grid is-rich-guide" : "filter-manual-grid"}',
        ):
            self.assertIn(token, methodology_page)

        for token in (
            ".guide-workspace",
            ".guide-workspace-callouts",
            ".filter-manual-grid.is-rich-guide",
            ".guide-short-sale-table",
            ".guide-rs-summary",
        ):
            self.assertIn(token, global_css)

    def test_simulation_methodology_uses_one_clickable_four_step_workspace(self) -> None:
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
              "SimulationGuidePanel",
              "simulation-guide-step-nav",
              "simulation-guide-mock-section is-top",
              "simulation-guide-mock-section is-weights",
              "simulation-guide-mock-section is-summary",
              "simulation-guide-mock-section is-trades",
              "simulation-guide-weight-heading",
              "simulation-guide-summary-grid",
              "simulation-guide-trade-table",
              "setActiveStep(step.id)",
              "activeStep === 1 ? \"is-active\" : \"\"",
              "activeStep === 2 ? \"is-active\" : \"\"",
              "activeStep === 3 ? \"is-active\" : \"\"",
              "activeStep === 4 ? \"is-active\" : \"\"",
              "산업군·TOP N",
              "가중치 3개",
              "요약·곡선",
              "거래 내역",
              "추천+목표손절형",
              "누적 수익",
              "최대 낙폭",
              "평균 거래 수익",
              "07/15 16:48 기준",
              "simulation-guide-curve",
              'activeView === "simulation" ?',
          ):
            self.assertIn(token, methodology_page)

        self.assertIn("simulation-guide-step-nav", global_css)
        self.assertIn("simulation-guide-explanation", global_css)
        self.assertIn(".simulation-guide-model-tabs {\n  display: flex;", global_css)
        self.assertNotIn("simulation-guide-static-note", methodology_page)
        self.assertIn("methodology-highlight-pulse", global_css)
        self.assertIn("border-color: var(--accent-strong);", global_css)
        self.assertIn("box-shadow: 0 0 0 2px rgba(180, 35, 61, 0.14)", global_css)
        self.assertIn("min-height: 1.35rem;", global_css)

    def test_legacy_manual_sources_remain_but_are_not_public_routes(self) -> None:
        manual_page = PUBLIC_WEB / "src" / "pages" / "public" / "ManualPage.tsx"
        manual_overview = UI_SHARED / "components" / "ManualOverview.tsx"
        app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")

        self.assertTrue(manual_page.is_file())
        self.assertTrue(manual_overview.is_file())
        self.assertNotIn('path="/manual"', app_content)
        self.assertNotIn("ManualPage", app_content)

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

    def test_legacy_manual_preview_assets_remain_outside_the_active_methodology_page(self) -> None:
        preview_dir = PUBLIC_WEB / "public" / "manual-previews"
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        expected_files = [
            preview_dir / "scanner.png",
            preview_dir / "simulation.png",
            preview_dir / "rs.png",
            preview_dir / "longterm.png",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing manual preview asset: {path}")
            self.assertNotIn(path.name, methodology_page)


if __name__ == "__main__":
    unittest.main()
