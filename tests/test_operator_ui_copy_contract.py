from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AUTOTRADE_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "AutoTradePage.tsx"
LONGTERM_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "LongTermPage.tsx"
LONGTERM_SHARED = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "LongTermSharedUi.tsx"
LONGTERM_LABELS = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "longtermLabels.ts"
CANDIDATE_TAB = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "CandidateTab.tsx"
SCAN_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "ScanPage.tsx"


class OperatorUiCopyContractTests(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_autotrade_exposes_mode_switch_and_triage_tabs(self) -> None:
        content = self.read(AUTOTRADE_PAGE)
        for token in (
            '"buyReview"',
            '"blocked"',
            '운용 모드',
            '모의 운용',
            '실거래 운용',
            '즉시 검토',
            '차단 이유',
        ):
            self.assertIn(token, content)

    def test_longterm_uses_korean_operator_labels(self) -> None:
        labels = self.read(LONGTERM_LABELS)
        shared = self.read(LONGTERM_SHARED)
        page = self.read(LONGTERM_PAGE)
        candidate = self.read(CANDIDATE_TAB)

        for token in (
            '사이클 점검',
            '산업 분류',
            '테마 / 근거',
            '후보 보드',
            '검증 현황',
        ):
            self.assertIn(token, labels)

        for token in (
            '리서치 전용',
            '주문 분리',
            '요약 새로고침',
            '보드 다시 계산',
            '우선 검토 후보',
        ):
            self.assertIn(token, shared)

        for token in (
            '한 화면 검토',
            '핵심 근거부터 점검',
            '실행 흐름에는 반영되지 않습니다.',
        ):
            self.assertIn(token, page)

        for token in (
            '다음 확인',
            '매핑 확인 열기',
            '1500 준비 열기',
            '점수 입력 검토 가능',
            '관찰 전용',
        ):
            self.assertIn(token, candidate)

    def test_scan_reduces_internal_copy_and_raw_group_key_surface(self) -> None:
        content = self.read(SCAN_PAGE)
        self.assertNotIn('eyebrow="Signal Workbench"', content)
        self.assertNotIn('필요한 조건만 고른 뒤 적용하세요.', content)
        self.assertNotIn('{row.group_key || row.group || "--"}', content)
        self.assertIn('상태별 보기', content)


if __name__ == "__main__":
    unittest.main()
