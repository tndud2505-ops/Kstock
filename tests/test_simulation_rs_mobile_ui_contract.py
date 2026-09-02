from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SIMULATION_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "SimulationPage.tsx"
RS_WORKSPACE = ROOT / "ui-shared" / "components" / "RsLeaderboardWorkspace.tsx"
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

    def test_rs_mobile_lists_sorting_and_keyboard_selection_are_wired(self) -> None:
        source = RS_WORKSPACE.read_text(encoding="utf-8")
        page = RS_PAGE.read_text(encoding="utf-8")
        for token in (
            "type RsGroupSortKey",
            "type RsMemberSortKey",
            "rs-mobile-group-list",
            "rs-mobile-member-list",
            "tabIndex={0}",
            "aria-selected=",
            "onKeyDown=",
            "scrollIntoView",
            "selectedMembers.map",
            "RsMetricHint",
            "rsScoreDetail",
            "rsGapDetail",
            "rsSimilarityDetail",
            "rs-mobile-group-select",
            "rs-mobile-member-link",
            "최고 추종 종목",
            "rs-mobile-inline-members",
            "selectedMembers.map",
            "rs-mobile-inline-member-line",
            "scannerHrefBuilder",
            "aria-expanded=",
            'aria-controls={selectedGroup?.groupKey === item.groupKey',
            "rs-table-shell-top",
            "rs-table-shell-bottom",
            "리더보다 뒤처진 폭이 클수록 점수가 커질 수 있습니다.",
            "시장 대비 상대강도·상승확률이 아닙니다.",
            "겹치는 일간수익률 최대 64개로 계산한 피어슨 상관계수",
            "차트 모양 유사도·상승확률이 아닙니다.",
        ):
            self.assertIn(token, source)
        self.assertIn('scannerHrefBuilder={(groupKey) => `/?industry=${encodeURIComponent(groupKey)}&sort=rs_score`}', page)

    def test_rs_methodology_examples_match_the_actual_laggard_score_direction(self) -> None:
        source = METHODOLOGY_PAGE.read_text(encoding="utf-8")
        for token in (
            "업종별 리더종목과 최고 추종 종목을 분리해 보여줍니다.",
            "격차: 리더 수익률 - 종목 수익률",
            "높은 점수를 강한 종목으로 읽지 않습니다.",
            "가상 A · 005930 (리더)",
            "<b role=\"cell\">30.0</b><span role=\"cell\">0.0p</span><span role=\"cell\">100%</span>",
            "<b role=\"cell\">66.0</b><span role=\"cell\">72.0p</span><span role=\"cell\">52%</span>",
        ):
            self.assertIn(token, source)


if __name__ == "__main__":
    unittest.main()
