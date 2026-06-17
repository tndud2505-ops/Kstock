from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RESEARCH_TABS = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "LongTermResearchTabs.tsx"
VALIDATION_TAB = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "ValidationTab.tsx"
REVIEW_PANELS = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "LongTermReviewPanels.tsx"
RSCTX_TAB = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "LongTermRsCtxTab.tsx"


class LongTermOperatorPanelCopyTest(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_research_tabs_keep_mapping_workflow_copy(self) -> None:
        content = self.read(RESEARCH_TABS)
        for token in (
            "OFFICIAL_BRIDGE_TOPIC_META",
            'to="/longterm?tab=taxonomy"',
            "diag_section=universe-audit",
            "officialBridgeTopics",
            "newsTopics",
        ):
            self.assertIn(token, content)

    def test_validation_tab_keeps_monthly_review_and_order_separation_copy(self) -> None:
        content = self.read(VALIDATION_TAB)
        for token in (
            "collect_monthly_baselines",
            "CaptureReadinessStatus",
            "ReviewDeltaPanel",
            "ReviewBenchmarkStatus",
            "주문 분리",
        ):
            self.assertIn(token, content)

    def test_review_panels_and_rsctx_tab_surface_operator_words(self) -> None:
        review_content = self.read(REVIEW_PANELS)
        rsctx_content = self.read(RSCTX_TAB)
        for token in (
            "DeltaCandidateList",
            "ReviewBenchmarkStatus",
            "PortfolioReviewTab",
            "ScenarioTab",
        ):
            self.assertIn(token, review_content)
        for token in (
            "공용 RS / CTX 그룹",
            "리서치 중심 섀도우",
            "실행 CTX(섀도우)",
            "이슈 매핑 편집",
            "대그룹 추가",
            "소그룹 추가",
            "종목 추가",
            "추천 그룹",
        ):
            self.assertIn(token, rsctx_content)


if __name__ == "__main__":
    unittest.main()
