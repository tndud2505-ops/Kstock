from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
OPERATOR_WEB = ROOT / "KIWOMWEB"


class PublicCopyAlignmentContractTest(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_public_news_page_is_single_preparing_message(self) -> None:
        content = self.read(PUBLIC_WEB / "src" / "pages" / "public" / "NewsPage.tsx")
        self.assertIn('title="뉴스 | K Stock"', content)
        self.assertIn('description="준비중입니다."', content)
        self.assertIn(">준비중입니다.<", content)
        self.assertNotIn("시장 메모", content)

    def test_longterm_methodology_visual_uses_live_state_label(self) -> None:
        methodology = self.read(PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx")
        shared_states = self.read(ROOT / "ui-shared" / "utils" / "longTermIndustryStates.ts")

        self.assertIn("<strong>{step.label}</strong>", methodology)
        self.assertNotIn("{step.visualTitle}", methodology)
        self.assertNotIn('visualTitle: "하락 후 회복 초입"', shared_states)

    def test_rebound_trade_setup_label_is_consistent_across_local_ui(self) -> None:
        scan = self.read(OPERATOR_WEB / "src" / "pages" / "public-safe" / "ScanPage.tsx")
        stock = self.read(OPERATOR_WEB / "src" / "pages" / "public-safe" / "StockDetailPage.tsx")
        autotrade = self.read(OPERATOR_WEB / "src" / "pages" / "operator" / "AutoTradePage.tsx")

        self.assertIn('rebound: "반등"', scan)
        self.assertIn('rebound: "반등"', stock)
        self.assertIn('<option value="rebound">반등</option>', scan)
        self.assertIn('case "rebound":', autotrade)
        self.assertIn('return "반등";', autotrade)
        self.assertNotIn('rebound: "초기 반전"', scan)
        self.assertNotIn('rebound: "초기 반전"', stock)


if __name__ == "__main__":
    unittest.main()
