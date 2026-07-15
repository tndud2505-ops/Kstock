from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"


class PublicManualGuideContractTest(unittest.TestCase):
    def test_methodology_keeps_active_guides_and_normalizes_retired_anomaly_view(self) -> None:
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
            'SCREEN_GUIDES',
            'buildScreenGuideGroups("simulation")',
            'buildScreenGuideGroups("rs")',
            "필터 설정",
            "산업군 분석",
        ):
            self.assertIn(token, methodology_page)

        for token in (
            "MethodologyRoute",
            'searchParams.get("view") === "anomaly"',
            '<Navigate to="/methodology" replace />',
        ):
            self.assertIn(token, app_content)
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

    def test_methodology_page_guides_include_visual_walkthroughs(self) -> None:
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")

        for token in (
            "MethodologyScreenWalkthrough",
            "screenWalkthroughByView",
            'previewSrc: "/manual-previews/scanner.png"',
            'previewSrc: "/manual-previews/simulation.png"',
            'previewSrc: "/manual-previews/rs.png"',
            "검색/산업군 선택",
            "조건 변경",
            "수익/낙폭 비교",
            "리더 대비 갭",
            "후발 후보",
            "매수 확정 근거가 아닙니다",
        ):
            self.assertIn(token, methodology_page)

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

    def test_manual_preview_assets_include_active_core_images(self) -> None:
        preview_dir = PUBLIC_WEB / "public" / "manual-previews"
        expected_files = [
            preview_dir / "scanner.png",
            preview_dir / "simulation.png",
            preview_dir / "rs.png",
            preview_dir / "longterm.png",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing manual preview asset: {path}")


if __name__ == "__main__":
    unittest.main()
