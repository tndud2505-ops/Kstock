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

    def test_research_tabs_use_korean_operator_copy(self) -> None:
        content = self.read(RESEARCH_TABS)
        for token in (
            "공식 주제 브리지 점검",
            "매핑 점검 열기",
            "1500 준비 열기",
            "내부 연결 대상",
            "세부 산업",
            "밸류체인 연결",
            "활성 테마",
        ):
            self.assertIn(token, content)

    def test_validation_tab_uses_korean_review_copy(self) -> None:
        content = self.read(VALIDATION_TAB)
        for token in (
            "성과 추적",
            "모의 검증 전용",
            "월간 검토 수집",
            "현재 게이트 기준 선행 성과",
            "검토 이력 불러오는 중",
            "검토 이력이 아직 없습니다",
            "실행 연결 확인 필요",
            "주문 분리",
        ):
            self.assertIn(token, content)

    def test_review_panels_and_rsctx_tab_use_korean_operator_copy(self) -> None:
        review_content = self.read(REVIEW_PANELS)
        rsctx_content = self.read(RSCTX_TAB)

        for token in (
            "새로 들어온 후보",
            "빠진 후보",
            "기준지표 준비됨",
            "포트폴리오 점검",
            "시나리오 점검",
            "포트폴리오 쏠림 경고가 없습니다.",
        ):
            self.assertIn(token, review_content)

        for token in (
            "RS / CTX 점검",
            "리서치 전용 지표",
            "장기 RS CTX 탭",
            "CTX 참고치",
            "상세 리더 보기",
            "상위 리더",
        ):
            self.assertIn(token, rsctx_content)


if __name__ == "__main__":
    unittest.main()
