from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PublicMobileListReleaseContractTests(unittest.TestCase):
    def test_rs_uses_open_inline_member_rows(self) -> None:
        source = (ROOT / "ui-shared/components/RsLeaderboardWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("selectedMembers.map", source)
        self.assertIn("rs-mobile-inline-member-line", source)
        self.assertIn("· 상관", source)
        self.assertIn("aria-label={`후행 연동 점수 ${formatNumber(member.rsScore, 1)}`}", source)

    def test_anomaly_uses_two_by_three_observation_grid(self) -> None:
        source = (ROOT / "ui-shared/components/PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("anomaly-mobile-observation-grid", source)
        self.assertNotIn("anomaly-mobile-observation-strip", source)
        for label in (
            "당일 거래량 비중",
            "5일 평균 거래량 비중",
            "20일 평균 거래량 비중",
            "거래대금 비중",
            "당일 공매도 거래대금",
            "40일 평균 대비",
            "대차잔고 5일",
        ):
            self.assertIn(f"<dt>{label}</dt>", source)
        self.assertIn("당일 체결 수량", source)
        self.assertIn("전체 거래대금 기준", source)

    def test_industry_rows_use_discrete_period_bars(self) -> None:
        source = (ROOT / "ui-shared/components/LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        self.assertIn("longterm-mobile-industry-chart", source)
        self.assertIn("기간별 수익률 비교", source)
        self.assertIn("<rect", source)
        self.assertNotIn("longterm-mobile-industry-sparkline", source)

    def test_public_candidates_are_compact_mobile_links(self) -> None:
        source = (ROOT / "ui-shared/components/LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("renderPublicMobileCandidateRow", source)
        self.assertIn("longterm-mobile-candidate-row is-compact", source)
        self.assertIn("longterm-mobile-compact-periods", source)

    def test_industry_page_has_no_duplicate_quick_navigation(self) -> None:
        page = (ROOT / "public-web/src/pages/public/LongTermPage.tsx").read_text(encoding="utf-8")
        css = (ROOT / "public-web/src/styles/global.css").read_text(encoding="utf-8")
        self.assertIn("longterm-mobile-page-title", page)
        self.assertNotIn("longterm-mobile-quick-nav", page)
        self.assertNotIn(".longterm-mobile-quick-nav", css)

    def test_mobile_release_styles_keep_open_rows(self) -> None:
        css = (ROOT / "public-web/src/styles/global.css").read_text(encoding="utf-8")
        for token in (
            "2026-08-13 mobile list release",
            ".rs-mobile-inline-member-line",
            ".anomaly-mobile-observation-grid",
            ".longterm-mobile-industry-chart",
            ".longterm-mobile-candidate-row.is-compact",
        ):
            self.assertIn(token, css)


if __name__ == "__main__":
    unittest.main()
