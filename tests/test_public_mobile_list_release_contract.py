from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PublicMobileListReleaseContractTests(unittest.TestCase):
    def test_lead_lag_uses_sortable_mobile_relationship_rows(self) -> None:
        source = (ROOT / "ui-shared/components/DailyLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn('data-screen="lead-lag-mobile"', source)
        self.assertIn('aria-label="선행·후행 정렬 기준"', source)
        self.assertIn("<MobileResearchRow", source)
        for label in ("선행주", "시차", "현재 단계"):
            self.assertIn(f'label="{label}"', source)
            self.assertIn(f">{label} ⓘ</PublicInfoHint>", source)
        self.assertIn('valueLabel="관계점수"', source)
        self.assertIn('scoreFor(row)?.toFixed(1)', source)

    def test_anomaly_preserves_observations_in_mobile_detail(self) -> None:
        source = (ROOT / "ui-shared/components/PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("anomaly-mobile-observation-grid", source)
        self.assertNotIn("anomaly-mobile-observation-strip", source)
        for label, mobile_label in (
            ("당일 공매도 거래량", "당일 비중"),
            ("5일 평균 공매도 거래량", "5일 평균"),
            ("20일 평균 공매도 거래량", "20일 평균"),
            ("공매도 거래대금 비중", "거래대금 비중"),
            ("당일 공매도 거래대금", "당일 거래대금"),
            ("공매도 거래대금 40일 대비", "40일 대비"),
            ("대차잔고 5일 변화", "대차잔고 5일"),
        ):
            self.assertIn(f'label="{label}"', source)
            self.assertIn(f">{mobile_label}</PublicInfoHint>", source)
        self.assertIn("당일 체결 수량", source)
        self.assertIn("당일 전체 거래대금", source)

    def test_industry_overview_keeps_return_and_detail_keeps_periods(self) -> None:
        source = (ROOT / "ui-shared/components/LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        self.assertIn("<IndustryMobileBars row={row} compact", source)
        self.assertIn("renderSelectedIndustryFlow", source)
        self.assertIn("3개월 평균", source)
        self.assertIn("compact ? horizon.rawKey : horizon.key", source)

    def test_public_candidates_keep_comparison_units_and_detail_link(self) -> None:
        source = (ROOT / "ui-shared/components/LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("renderPublicMobileCandidateRow", source)
        self.assertIn("<MobileResearchRow", source)
        self.assertIn("formatSignedPercentPoint", source)
        self.assertIn("sortEvidence", source)

    def test_industry_page_has_no_duplicate_quick_navigation(self) -> None:
        page = (ROOT / "public-web/src/pages/public/LongTermPage.tsx").read_text(encoding="utf-8")
        css = (ROOT / "public-web/src/styles/global.css").read_text(encoding="utf-8")
        self.assertIn("longterm-mobile-detail-heading", page)
        self.assertNotIn("longterm-mobile-quick-nav", page)
        self.assertNotIn(".longterm-mobile-quick-nav", css)

    def test_mobile_release_styles_keep_open_rows(self) -> None:
        css = (ROOT / "public-web/src/styles/global.css").read_text(encoding="utf-8")
        for token in (
            ".daily-lead-lag-mobile-grid",
            ".anomaly-mobile-observation-grid",
            ".longterm-mobile-industry-chart",
            ".longterm-mobile-candidate-row.is-compact",
        ):
            self.assertIn(token, css)


if __name__ == "__main__":
    unittest.main()
