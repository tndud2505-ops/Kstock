from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"


class PublicManualGuideContractTest(unittest.TestCase):
    def test_methodology_page_covers_five_public_guide_tabs(self) -> None:
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")

        for token in (
            'type MethodologyView = "scanner" | "simulation" | "rs" | "anomaly" | "industry"',
            'label: "종목검색"',
            'label: "시뮬레이션"',
            'label: "RS"',
            'label: "공매도"',
            'label: "산업군"',
            'to: "/methodology"',
            'to: "/methodology?view=simulation"',
            'to: "/methodology?view=rs"',
            'to: "/methodology?view=anomaly"',
            'to: "/methodology?view=industry"',
            'SCREEN_GUIDES',
            'buildScreenGuideGroups("simulation")',
            'buildScreenGuideGroups("rs")',
            'buildScreenGuideGroups("anomaly")',
            "필터 설정",
            "산업군 분석",
        ):
            self.assertIn(token, methodology_page)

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
            'previewSrc: "/manual-previews/anomaly.png"',
            "검색/산업군 선택",
            "조건 변경",
            "수익/낙폭 비교",
            "리더 대비 갭",
            "후발 후보",
            "대차 증가",
            "공매도 압력",
            "뉴스 반복",
            "종목검색 재확인",
            "매수 확정 근거가 아닙니다",
        ):
            self.assertIn(token, methodology_page)

    def test_manual_overview_covers_five_public_core_pages(self) -> None:
        manual_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ManualPage.tsx").read_text(encoding="utf-8")
        manual_overview = (UI_SHARED / "components" / "ManualOverview.tsx").read_text(encoding="utf-8")

        for token in (
            'id: "scan"',
            'id: "simulation"',
            'id: "rs"',
            'id: "longterm"',
            'id: "anomaly"',
            'label: "종목검색"',
            'label: "시뮬레이션"',
            'label: "RS"',
            'label: "산업군"',
            'label: "공매도"',
            'to: "/scanner"',
            'to: "/simulation"',
            'to: "/rs"',
            'to: "/longterm"',
            'to: "/anomaly"',
            'previewSrc: "/manual-previews/scanner.png"',
            'previewSrc: "/manual-previews/simulation.png"',
            'previewSrc: "/manual-previews/rs.png"',
            'previewSrc: "/manual-previews/longterm.png"',
            'previewSrc: "/manual-previews/anomaly.png"',
        ):
            self.assertIn(token, manual_page + "\n" + manual_overview)

        for removed_token in (
            'label: "검색 필터"',
            'id: "stock"',
            'id: "manual"',
            'to: "/stocks/005930"',
            'previewSrc: "/manual-previews/stock-detail.png"',
        ):
            self.assertNotIn(removed_token, manual_overview)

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

    def test_manual_preview_assets_include_five_core_images(self) -> None:
        preview_dir = PUBLIC_WEB / "public" / "manual-previews"
        expected_files = [
            preview_dir / "scanner.png",
            preview_dir / "simulation.png",
            preview_dir / "rs.png",
            preview_dir / "longterm.png",
            preview_dir / "anomaly.png",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing manual preview asset: {path}")


if __name__ == "__main__":
    unittest.main()
