from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SIMULATION_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "SimulationPage.tsx"
RS_WORKSPACE = ROOT / "ui-shared" / "components" / "RsLeadLagWorkspace.tsx"
RS_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "RsLeaderboardPage.tsx"
METHODOLOGY_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "MethodologyPage.tsx"


class SimulationRsMobileUiContractTests(unittest.TestCase):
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

    def test_rs_lead_lag_uses_independent_leader_and_follower_tables(self) -> None:
        source = RS_WORKSPACE.read_text(encoding="utf-8")
        page = RS_PAGE.read_text(encoding="utf-8")
        terms = (ROOT / "ui-shared" / "utils" / "rsLeadLagTerms.ts").read_text(encoding="utf-8")
        for token in (
            "rs-lead-lag-table",
            "rs-lead-lag-follower-table",
            "rs-lead-lag-mobile-industries",
            "rs-lead-lag-mobile-followers",
            "buildRsLeadLagIndustryView",
            "FollowerRawDetail",
            "RsTermHint",
            "StatusHint",
            "aria-pressed=",
            "readRsLeadLagSettings",
            "rsLeadLagSettingsFromWireDefaults",
        ):
            self.assertIn(token, source)
        for token in (
            "선행 종목",
            "선행 점수",
            "현재 강도 점수",
            "선행 관계 점수",
            "후행 관계 수",
            "후행 후보",
            "후행 점수",
            "최대 상관 시차",
            "후행 관계 점수",
            "관계 상태",
        ):
            self.assertIn(token, terms)
        self.assertNotIn("rs-lead-lag-detail-row", source)
        self.assertNotIn("expandedIndustryKey", source)
        self.assertNotIn("펼치기", source)
        self.assertNotIn("선행주→후행주", source)
        self.assertIn(".slice(0, 3)", source)
        self.assertIn("fetchRsLeadLagManifest", page)
        self.assertIn("fetchRsLeadLagIndustry", page)
        self.assertIn('title="선후행주 분석 | K Stock"', page)
        self.assertIn(">선후행주 분석</h1>", page)
        self.assertIn("showSettings={false}", page)
        self.assertIn('detailHrefBuilder={(code) => `/stocks/${code}`}', page)

    def test_rs_methodology_examples_match_the_lead_lag_contract(self) -> None:
        source = METHODOLOGY_PAGE.read_text(encoding="utf-8")
        for token in (
            "120거래일 · 1~5일 시차 · 이벤트 후 3일 누적초과수익률(CAR)",
            "선택한 업종의 선행 관계 종목을 별도 목록에서 한 종목씩 고릅니다.",
            "같은 날 상관은 동시 상관 참고값일 뿐 점수에 넣지 않습니다.",
            "현재 강도 점수는 업종 대비 수익률 순위와 상대거래량으로",
            "관계 확인·미반응: 과거 관계는 확인됐지만 최근 반응 전",
            "선행·후행 관계 점수는 수익 예측값이 아닙니다.",
        ):
            self.assertIn(token, source)


if __name__ == "__main__":
    unittest.main()
