from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"


class PublicGuideRemovalContractTest(unittest.TestCase):
    def test_standalone_guide_route_navigation_and_alias_are_removed(self) -> None:
        app = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        route_shells = (PUBLIC_WEB / "scripts" / "generate-route-shells.mjs").read_text(encoding="utf-8")
        redirects = (PUBLIC_WEB / "public" / "_redirects").read_text(encoding="utf-8")
        sitemap = (PUBLIC_WEB / "public" / "sitemap.xml").read_text(encoding="utf-8")
        not_found = (PUBLIC_WEB / "src" / "pages" / "public" / "NotFoundPage.tsx").read_text(encoding="utf-8")

        for source in (app, layout, route_shells, sitemap, not_found):
            self.assertNotIn("/methodology", source)
        self.assertNotIn("/manual", redirects)
        self.assertNotIn("이용안내", layout)
        self.assertEqual(
            [line.strip() for line in redirects.splitlines() if line.strip()],
            ["/scanner / 301"],
        )

    def test_retired_guide_components_are_deleted(self) -> None:
        for path in (
            PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "ManualPage.tsx",
            UI_SHARED / "components" / "ManualOverview.tsx",
            UI_SHARED / "components" / "PageGuidePanel.tsx",
        ):
            self.assertFalse(path.exists(), f"retired guide source still exists: {path}")

    def test_metric_explanations_remain_on_active_surfaces(self) -> None:
        lead_lag = (UI_SHARED / "components" / "DailyLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        anomaly = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")

        for token in (
            "업종조정 수익률 = 종목 일별 수익률 - 같은 업종의 일별 중간 수익률",
            "선행점수 = 현재 강도 × 50% + 과거 선행관계 × 50%",
            "후행점수 = 과거 관계 × 70% + 현재 반응 × 30%",
        ):
            self.assertIn(token, lead_lag)
        for token in (
            "최근 5거래일의 일별 공매도 비중 합계 ÷ 5",
            "당일 공매도 거래대금 ÷ 당일 전체 거래대금 × 100",
            "추천 감점 = 위험점수 × 최대 감점",
        ):
            self.assertIn(token, anomaly)


if __name__ == "__main__":
    unittest.main()
