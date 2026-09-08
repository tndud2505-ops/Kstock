from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SIMULATION_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "SimulationPage.tsx"
RS_WORKSPACE = ROOT / "ui-shared" / "components" / "DailyLeadLagWorkspace.tsx"
RS_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "RsLeaderboardPage.tsx"
METHODOLOGY_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "MethodologyPage.tsx"


class SimulationRsMobileUiContractTests(unittest.TestCase):
    def test_daily_lead_lag_display_keeps_score_slot_without_inner_sliders(self) -> None:
        surfaces = {
            "ui-shared/components/PublicParameterSettings.tsx": ("선행·후행 판정 기준", '["rs", "선행·후행"'),
            "public-web/src/pages/public/ScannerPage.tsx": ("선행·후행", "rs_score"),
            "ui-shared/components/PublicStockDetailWorkspace.tsx": ("선행·후행", "detail.rs_score"),
            "public-web/src/pages/public/PublicStockFullChartView.tsx": ("선행·후행", "detail?.rs_score"),
            "ui-shared/utils/userScore.ts": ("후행 연동 우선", 'value: "rs_focus"'),
        }
        for relative_path, tokens in surfaces.items():
            with self.subTest(surface=relative_path):
                source = (ROOT / relative_path).read_text(encoding="utf-8")
                for token in tokens:
                    self.assertIn(token, source)
        settings = (ROOT / "ui-shared/components/PublicParameterSettings.tsx").read_text(encoding="utf-8")
        daily_reference = settings.split('className="public-parameter-reference"', 1)[1].split("</section>", 1)[0]
        self.assertIn("고정 산식", daily_reference)
        self.assertIn('href="/rs"', daily_reference)
        self.assertIn("이벤트 표본", daily_reference)
        self.assertNotIn("ParameterSlider", daily_reference)

    def test_simulation_trade_exploration_is_available_on_mobile(self) -> None:
        source = SIMULATION_PAGE.read_text(encoding="utf-8")
        for token in (
            "type TradeSortKey",
            "sortTradeRows(rows, sortKey)",
            "sortedRows.map",
            "simulation-v2-mobile-trade-detail",
            "simulation-v2-mobile-detail-link",
            "simulation-v2-static-notice",
            "to={`/stocks/${row.code}`}",
        ):
            self.assertIn(token, source)

    def test_legacy_static_simulation_cannot_present_inert_controls_as_active(self) -> None:
        source = SIMULATION_PAGE.read_text(encoding="utf-8")
        self.assertIn(
            "PUBLIC_API_IS_STATIC_ONLY && replayUnavailable && data !== undefined",
            source,
        )
        self.assertIn("(PUBLIC_API_IS_STATIC_ONLY && replayUnavailable)", source)
        self.assertIn("현재 배포본은 저장된 결과만 표시합니다.", source)
        self.assertIn("새 검증 번들이 배포되면", source)

    def test_simulation_uses_fixed_top_symbol_picker_and_plain_metrics(self) -> None:
        source = SIMULATION_PAGE.read_text(encoding="utf-8")
        for token in (
            "function SymbolSelector",
            "symbol_codes: selectedSymbolCodes.length",
            "top_n: DEFAULT_TOP_N",
            "과거 재생 · 현재 종목군 기준 · 비용 미반영",
            "누적 수익",
            "최대 낙폭",
            "승률",
            "평균 거래 손익",
        ):
            self.assertIn(token, source)
        self.assertNotIn("TOP N", source)
        self.assertNotIn("draftTopN", source)

    def test_daily_lead_lag_table_exposes_relation_and_mobile_detail(self) -> None:
        source = RS_WORKSPACE.read_text(encoding="utf-8")
        page = RS_PAGE.read_text(encoding="utf-8")
        for token in (
            "row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION",
            'type="search"',
            'aria-label="선행·후행 검색"',
            "selected.map",
            "row.lead_lag_status",
            "row.rs_score?.toFixed(1)",
            "row.lead_lag_days",
            "row.leader_code",
            "row.leader_name",
            "row.rs_group_key",
            "후행 대기",
            "후행 반응 시작",
            "관계 미확인",
            "선행 관계",
            "현재 단계",
            "관계점수",
            "관계 보기",
            "RelationFlow",
            "RelationshipDetail",
            'data-screen="lead-lag-desktop"',
            'data-screen="lead-lag-mobile"',
            "구형 RS 결과는 대신 표시하지 않습니다.",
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
            "각 날짜까지의 일봉으로 관계를 다시 계산",
        ):
            self.assertIn(token, source)


if __name__ == "__main__":
    unittest.main()
