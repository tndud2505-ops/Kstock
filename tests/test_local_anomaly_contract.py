from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOCAL_WEB = ROOT / "KIWOMWEB"
UI_SHARED = ROOT / "ui-shared"


class LocalAnomalyContractTest(unittest.TestCase):
    def test_local_anomaly_scaffold_exists(self) -> None:
        expected_files = [
          UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx",
          LOCAL_WEB / "src" / "api" / "anomalyApi.ts",
          LOCAL_WEB / "src" / "pages" / "public-safe" / "AnomalyPage.tsx",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing local anomaly scaffold file: {path}")

    def test_local_anomaly_route_and_nav_are_wired(self) -> None:
        app_content = (LOCAL_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        layout_content = (LOCAL_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        side_nav_content = (LOCAL_WEB / "src" / "components" / "layout" / "SideNav.tsx").read_text(encoding="utf-8")

        self.assertIn('path="/anomaly"', app_content)
        self.assertIn("AnomalyPage", app_content)
        self.assertIn('to="/anomaly"', layout_content)
        self.assertIn('to: "/anomaly"', side_nav_content)
        self.assertIn('label: "공매도"', side_nav_content)
        self.assertIn('detail: "대차잔고와 공매도 거래 흐름"', side_nav_content)
        self.assertNotIn("뉴스 이상징후", side_nav_content)

    def test_local_anomaly_page_uses_shared_workspace(self) -> None:
        page_content = (LOCAL_WEB / "src" / "pages" / "public-safe" / "AnomalyPage.tsx").read_text(encoding="utf-8")

        self.assertIn("PublicAnomalyWorkspace", page_content)
        self.assertIn("@shared/components/PublicAnomalyWorkspace", page_content)


if __name__ == "__main__":
    unittest.main()
