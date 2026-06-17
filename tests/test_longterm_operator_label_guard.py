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
            'neutral: "중립"',
            'technology_hardware: "기술 하드웨어"',
            'current_universe: "현재 유니버스"',
        ):
            self.assertIn(token, labels)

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


if __name__ == "__main__":
    unittest.main()
