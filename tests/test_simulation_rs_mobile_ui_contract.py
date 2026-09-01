from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SIMULATION_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "SimulationPage.tsx"
RS_WORKSPACE = ROOT / "ui-shared" / "components" / "RsLeaderboardWorkspace.tsx"
RS_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "RsLeaderboardPage.tsx"
METHODOLOGY_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "MethodologyPage.tsx"
APP_LAYOUT = ROOT / "public-web" / "src" / "app" / "AppLayout.tsx"
ROUTE_SHELL_GENERATOR = ROOT / "public-web" / "scripts" / "generate-route-shells.mjs"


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

    def test_simulation_mobile_boundary_and_plain_metric_labels_are_visible(self) -> None:
        source = SIMULATION_PAGE.read_text(encoding="utf-8")
        for token in (
            "과거 재생 · 현재 종목군 기준 · 비용 미반영",
            "종가 선별 조건",
            "누적 수익",
            "최대 낙폭",
            "승률",
            "평균 거래 손익",
            "수수료·슬리피지 미반영",
        ):
            self.assertIn(token, source)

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
            "rs-mobile-inline-member-line",
            "후발연동 점수",
            "rs-mobile-inline-members",
            "selectedMembers.map",
            "scannerHrefBuilder",
            "aria-expanded=",
            'aria-controls={selectedGroup?.groupKey === item.groupKey',
            "rs-table-shell-top",
            "rs-table-shell-bottom",
            "리더보다 뒤처진 폭이 클수록 점수가 커질 수 있습니다.",
            "시장 대비 상대강도·상승확률이 아닙니다.",
            "일간수익률로 계산한 피어슨 상관계수",
            "같은 거래일의 상승·하락 방향과 변화 흐름이 얼마나 일치했는지",
            "최근 최대 64개 일간수익률",
            "시차 선행성",
            "차트 모양 유사도가 아니며",
        ):
            self.assertIn(token, source)
        self.assertNotIn("강한 종목 순위가 아닌 업종 리더 후발연동 비교", source)

    def test_rs_public_name_uses_plain_leader_follower_language(self) -> None:
        page = RS_PAGE.read_text(encoding="utf-8")
        layout = APP_LAYOUT.read_text(encoding="utf-8")
        methodology = METHODOLOGY_PAGE.read_text(encoding="utf-8")
        route_shell = ROUTE_SHELL_GENERATOR.read_text(encoding="utf-8")

        for source in (page, route_shell):
            self.assertIn("업종 리더·후발 분석", source)
        self.assertIn('{ to: "/rs", label: "리더·후발"', layout)
        self.assertIn('{ view: "rs", label: "리더·후발"', methodology)
        self.assertIn("현재 리더 선정에는 거래량을 반영하지 않습니다.", methodology)
        self.assertIn('scannerHrefBuilder={(groupKey) => `/?industry=${encodeURIComponent(groupKey)}&sort=rs_score`}', page)

    def test_rs_public_mobile_copy_explains_laggard_linkage_without_rs_jargon(self) -> None:
        source = RS_WORKSPACE.read_text(encoding="utf-8")
        for token in (
            'aria-label="후발연동 업종 정렬"',
            'aria-label="후발연동 업종 정렬 기준"',
            '<option value="rs">후발연동 점수</option>',
            'aria-label="업종별 후발연동 요약"',
            '<small>후발연동 점수</small>',
            'aria-label={`${item.groupLabel} 후발연동 상위 종목`}',
            '`격차 ${formatGap(member.leaderGap) || "미관측"} · 일치 ${formatSimilarity(member.similarityToLeader) || "미관측"}`',
            'aria-label={`후발연동 ${formatNumber(member.rsScore, 1)}`}',
            '`종목검색에서 ${formatInteger(item.memberCount)}개 비교`',
        ):
            self.assertIn(token, source)
        self.assertNotIn("강한 종목 순위가 아닌 업종 리더 후발연동 비교", source)

    def test_rs_methodology_examples_match_the_actual_laggard_score_direction(self) -> None:
        source = METHODOLOGY_PAGE.read_text(encoding="utf-8")
        for token in (
            "업종별 최고 후발연동 점수 종목",
            "후발 종목은 리더보다 뒤처진 폭이 클수록 후발연동 점수가 높아질 수 있습니다.",
            "일치도는 최근 최대 64개 일간수익률의 피어슨 상관",
            "최근 최대 64개 일간수익률의 같은 거래일 움직임 일치도",
            "시차 선행성 분석이 아닙니다.",
            "현재 리더 선정에는 거래량을 반영하지 않습니다.",
            "거래량은 선정에 미반영됩니다. 상대 거래량은 별도로 확인합니다.",
            "높은 점수를 강한 종목으로 읽지 않습니다.",
            "가상 A · 005930 (리더)",
            "<b role=\"cell\">30.0</b><span role=\"cell\">0.0p</span><span role=\"cell\">100%</span>",
            "<b role=\"cell\">66.0</b><span role=\"cell\">72.0p</span><span role=\"cell\">52%</span>",
        ):
            self.assertIn(token, source)


if __name__ == "__main__":
    unittest.main()
