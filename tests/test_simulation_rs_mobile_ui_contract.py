from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RS_WORKSPACE = ROOT / "ui-shared" / "components" / "DailyLeadLagWorkspace.tsx"
RS_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "RsLeaderboardPage.tsx"
METHODOLOGY_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "MethodologyPage.tsx"


class SimulationRsMobileUiContractTests(unittest.TestCase):
    def test_daily_lead_lag_display_keeps_score_slot_without_inner_sliders(self) -> None:
        surfaces = {
            "ui-shared/components/PublicParameterSettings.tsx": ('["lead_lag", "선행·후행"', "분류된 차트 유형 자체"),
            "public-web/src/pages/public/ScannerPage.tsx": ("선행·후행", "rs_score"),
            "ui-shared/components/PublicStockDetailWorkspace.tsx": ("선행·후행", "detail.rs_score"),
            "public-web/src/pages/public/PublicStockFullChartView.tsx": ("선행·후행", "detail?.rs_score"),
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

    def test_rs_methodology_explains_daily_role_score_and_point_in_time_replay(self) -> None:
        source = METHODOLOGY_PAGE.read_text(encoding="utf-8").split("function RsGuidePanel()", 1)[1].split("const shortSaleGuideSteps", 1)[0]
        for token in (
            "1~5거래일 시차",
            "이벤트 뒤 3거래일 반응",
            "관계가 확인된 대기·반응 시작 상태만",
            "유효한 선행·후행 점수 중 높은 하나",
            "기존 RS나 역할 보너스를 더하지 않습니다.",
            "내부 시차 산식은 고정",
            "실시간 신호·상승확률·수익 보장이 아닙니다",
        ):
            self.assertIn(token, source)


if __name__ == "__main__":
    unittest.main()
