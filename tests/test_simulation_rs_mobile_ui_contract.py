from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RS_WORKSPACE = ROOT / "ui-shared" / "components" / "DailyLeadLagWorkspace.tsx"
RS_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "RsLeaderboardPage.tsx"


class SimulationRsMobileUiContractTests(unittest.TestCase):
    def test_daily_lead_lag_display_keeps_score_slot_without_inner_sliders(self) -> None:
        surfaces = {
            "ui-shared/components/PublicParameterSettings.tsx": ('["lead_lag", "선행·후행"', "분류된 차트 유형 자체"),
            "public-web/src/pages/public/ScannerPage.tsx": ("선행·후행", "rs_score"),
            "ui-shared/components/PublicStockDetailWorkspace.tsx": ("선행·후행", "detail.rs_score"),
            "public-web/src/pages/public/PublicStockFullChartView.tsx": ("선행·후행", "detail?.lead_lag_score"),
            "ui-shared/utils/userScore.ts": ("선행·후행 우선", 'value: "rs_focus"'),
        }
        for relative_path, tokens in surfaces.items():
            with self.subTest(surface=relative_path):
                source = (ROOT / relative_path).read_text(encoding="utf-8")
                for token in tokens:
                    self.assertIn(token, source)
        settings = (ROOT / "ui-shared/components/PublicParameterSettings.tsx").read_text(encoding="utf-8")
        self.assertNotIn("gapWeight", settings)
        self.assertNotIn("similarityWeight", settings)

    def test_public_simulation_surface_is_removed(self) -> None:
        for relative in (
            "public-web/src/pages/public/SimulationPage.tsx",
            "public-web/src/api/simulationApi.ts",
            "ui-shared/api/publicSimulationApi.ts",
        ):
            self.assertFalse((ROOT / relative).exists())

    def test_daily_lead_lag_table_exposes_relation_and_mobile_detail(self) -> None:
        source = RS_WORKSPACE.read_text(encoding="utf-8")
        page = RS_PAGE.read_text(encoding="utf-8")
        for token in (
            "row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION",
            'type="search"',
            'aria-label="선행·후행 검색"',
            "selected.map",
            "row.lead_lag_status",
            "scoreFor(row)?.toFixed(1)",
            "row.lead_lag_days",
            "row.leader_code",
            "row.leader_name",
            "row.rs_group_key",
            "후행 대기",
            "후행 반응 시작",
            "관계 미확인",
            "현재 단계",
            "관계점수",
            "SortHeader",
            "URLSearchParams",
            'data-screen="lead-lag-desktop"',
            'data-screen="lead-lag-mobile"',
            'href={`/stocks/${row.code}`}',
            'href={`/stocks/${row.leader_code}`}',
        ):
            self.assertIn(token, source)
        self.assertIn("<DailyLeadLagWorkspace", page)
        self.assertIn('initialSearch={params.get("q") ?? ""}', page)
        self.assertNotIn("RsLeaderboardWorkspace", page)
        self.assertNotIn("종목 · 일봉 기준", source)
        self.assertNotIn("daily-lead-lag-intro", source)
        self.assertNotIn("rsGapDetail", source)
        self.assertNotIn("rsSimilarityDetail", source)

    def test_rs_table_help_explains_daily_role_score(self) -> None:
        source = RS_WORKSPACE.read_text(encoding="utf-8")
        for token in (
            "1~5거래일 중 선행주와 후행주의 업종조정 수익률 양의 상관이 가장 큰 시차",
            "동률이면 더 짧은 시차",
            "선행점수 = 현재 강도 × 50% + 과거 선행관계 × 50%",
            "후행점수 = 과거 관계 × 70% + 현재 반응 × 30%",
            "관계점수 = 유효한 선행점수와 후행점수 중 큰 값",
            "상승 확률이나 자동 매수 신호가 아닙니다",
        ):
            self.assertIn(token, source)


if __name__ == "__main__":
    unittest.main()
