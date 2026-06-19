from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LONGTERM_LABELS = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "longtermLabels.ts"
CANDIDATE_TAB = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "CandidateTab.tsx"


class LongTermOperatorLabelGuardTest(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_label_tables_use_operator_facing_korean_status_copy(self) -> None:
        labels = self.read(LONGTERM_LABELS)
        for token in (
            'watch_only: "관찰 전용"',
            'watch_review: "관찰 검토"',
            'early_turn: "전환 초입"',
            'confirmed_recovery: "회복 진행"',
            'extended_momentum: "상승 추세"',
            'rollover: "과열 후 둔화"',
            'laggard: "약세 지속"',
            'neutral: "혼조 구간"',
            'technology_hardware: "기술 하드웨어"',
            'current_universe: "현재 유니버스"',
        ):
            self.assertIn(token, labels)
        for stale_token in (
            'early_turn: "초기 반전"',
            'confirmed_recovery: "회복 확인"',
            'extended_momentum: "상승 과열"',
            'rollover: "상승 둔화"',
            'laggard: "후행"',
        ):
            self.assertNotIn(stale_token, labels)

    def test_candidate_tab_no_longer_falls_back_to_english_ui_labels(self) -> None:
        candidate = self.read(CANDIDATE_TAB)
        for token in (
            'Classification review passed',
            'Page ${formatInteger(safePage)}',
            '>Prev<',
            '>Next<',
            '>Last<',
        ):
            self.assertNotIn(token, candidate)

        for token in (
            "<th>사용자 점수</th>",
            "<th>종목 회복 / 산업 전환</th>",
            "<th>3M / 6M / 12M</th>",
            "<th>유동성·리스크</th>",
            "흐름 구간",
            "산업 전환",
            "종목 회복",
            "유동성·리스크",
            "colSpan={9}",
        ):
            self.assertIn(token, candidate)

        shared = (ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "LongTermSharedUi.tsx").read_text(encoding="utf-8")
        for token in (
            "산업 전환",
            "종목 회복",
            "공식 이벤트",
        ):
            self.assertIn(token, shared)
        for stale_token in (
            "Industry ${",
            "Stock ${",
            "Event ${",
            "<th>점수</th>",
            "<th>최근 흐름</th>",
            "<th>리스크</th>",
            "사이클 ${",
            "colSpan={8}",
        ):
            self.assertNotIn(stale_token, candidate + "\n" + shared)


if __name__ == "__main__":
    unittest.main()
