from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
OPERATOR_WEB = ROOT / "KIWOMWEB"
UI_SHARED = ROOT / "ui-shared"
OPERATOR_APP = OPERATOR_WEB / "src" / "app"
OPERATOR_LAYOUT = OPERATOR_WEB / "src" / "components" / "layout"


def _number_value(value: float | None) -> float | None:
    return value if isinstance(value, (int, float)) else None


def _classify_industry_state(
    returns: list[float],
    confirmations: dict[str, float],
) -> str:
    r3, r6, r12, r1, r5 = returns
    persistence = _number_value(confirmations.get("persistenceScore"))
    turnaround = _number_value(confirmations.get("turnaroundScore"))
    leaders = _number_value(confirmations.get("leaderCount"))
    breadth = _number_value(confirmations.get("leaderRatio"))
    has_leader_confirmation = (leaders or 0) >= 3 or (breadth or 0) >= 20
    has_turnaround_confirmation = (turnaround or 0) >= 40
    has_recovery_confirmation = (persistence or 0) >= 1 or has_leader_confirmation
    has_short_weakness = r1 < 0 or r5 < 0

    if r3 > 0 and r6 > 0 and r12 > 0 and has_short_weakness:
        return "과열 후 둔화"
    if r3 > 0 and r6 > 0 and r12 > 0:
        return "상승 추세"
    if r3 > 0 and r6 <= 0 and r12 <= 0 and (has_turnaround_confirmation or has_leader_confirmation):
        return "전환 초입"
    if r3 <= 0 and r6 <= 0 and r12 <= 18 and r1 > 0 and r5 > 0 and (has_turnaround_confirmation or has_leader_confirmation):
        return "전환 초입"
    if r3 < 0 and r6 > 0 and r12 > 0:
        return "과열 후 둔화"
    if r3 < 0 and r6 < 0 and r12 < 0:
        return "약세 지속"
    if r3 > 0 and r6 > 0 and r12 <= 0 and has_recovery_confirmation:
        return "회복 진행"
    return "혼조 구간"


class SharedPublicUiContractTest(unittest.TestCase):
    def test_unclassified_audit_groups_share_the_other_bucket(self) -> None:
        paths = (
            PUBLIC_WEB / "src" / "api" / "staticFallback.ts",
            UI_SHARED / "lib" / "rsLeaderboard.ts",
            UI_SHARED / "components" / "LongTermIndustryExplorer.tsx",
            UI_SHARED / "components" / "LongTermStockWorkspace.tsx",
        )
        for path in paths:
            source = path.read_text(encoding="utf-8")
            self.assertIn("unclassified_\\d{6}", source, str(path))
            self.assertIn('? "other" : key', source, str(path))

    def test_shared_public_api_factories_exist(self) -> None:
        expected_files = [
            UI_SHARED / "api" / "request.ts",
            UI_SHARED / "api" / "publicSignalsApi.ts",
            UI_SHARED / "api" / "publicSimulationApi.ts",
            UI_SHARED / "api" / "publicLongtermApi.ts",
            UI_SHARED / "api" / "publicStocksApi.ts",
            UI_SHARED / "adapters" / "publicReadModels.ts",
            UI_SHARED / "components" / "InformationRail.tsx",
            UI_SHARED / "components" / "SignalSnapshotStrip.tsx",
            UI_SHARED / "components" / "ScannerResultsTable.tsx",
            UI_SHARED / "components" / "ScannerPublicOverview.tsx",
            UI_SHARED / "components" / "LongTermIndustryExplorer.tsx",
            UI_SHARED / "components" / "LongTermStockWorkspace.tsx",
            UI_SHARED / "components" / "StockPriceChart.tsx",
            UI_SHARED / "components" / "PublicStockDetailWorkspace.tsx",
            UI_SHARED / "components" / "StockDetailChartWorkspace.tsx",
            UI_SHARED / "components" / "StockDetailMetricsGrid.tsx",
            UI_SHARED / "components" / "StockDetailReasonList.tsx",
            UI_SHARED / "components" / "PublicInfoHint.tsx",
            UI_SHARED / "utils" / "longTermIndustryStates.ts",
            UI_SHARED / "utils" / "longTermStockAxes.ts",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing shared public api file: {path}")

    def test_public_web_reads_public_api_through_shared_factories(self) -> None:
        expected_imports = {
            PUBLIC_WEB / "src" / "api" / "signalsApi.ts": "@shared/api/publicSignalsApi",
            PUBLIC_WEB / "src" / "api" / "simulationApi.ts": "@shared/api/publicSimulationApi",
            PUBLIC_WEB / "src" / "api" / "longtermApi.ts": "@shared/api/publicLongtermApi",
            PUBLIC_WEB / "src" / "api" / "stocksApi.ts": "@shared/api/publicStocksApi",
        }
        for path, token in expected_imports.items():
            content = path.read_text(encoding="utf-8")
            self.assertIn(token, content, f"{path} must consume shared public api factory {token}")

        shared_page_imports = {
            PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx": "@shared/components/ScannerPublicOverview",
            PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx": "@shared/components/LongTermStockWorkspace",
            PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx": "@shared/components/StockDetailChartWorkspace",
        }
        for path, token in shared_page_imports.items():
            content = path.read_text(encoding="utf-8")
            self.assertIn(token, content, f"{path} must render shared summary component {token}")

        public_longterm_page = (PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/LongTermStockWorkspace", public_longterm_page)
        self.assertIn("useParams", public_longterm_page)
        self.assertIn("selectedIndustry={requestedIndustry || null}", public_longterm_page)
        shared_longterm_workspace = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn('url.pathname = `/longterm/${encodeURIComponent(selectedIndustry)}`', shared_longterm_workspace)
        self.assertIn('new PopStateEvent("popstate")', shared_longterm_workspace)
        self.assertNotIn('url.searchParams.set("industry"', shared_longterm_workspace)

        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/StockDetailChartWorkspace", public_stock_page)
        self.assertIn("@shared/adapters/publicReadModels", public_stock_page)

        operator_stock_page = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/StockDetailChartWorkspace", operator_stock_page)
        self.assertNotIn("chartWindow", operator_stock_page)
        self.assertNotIn("chartStartIndex", operator_stock_page)

        shared_stock_workspace = (UI_SHARED / "components" / "StockDetailChartWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("StockPriceChart", shared_stock_workspace)
        self.assertIn("최근 공시", shared_stock_workspace)
        self.assertIn("산업군 흐름", shared_stock_workspace)
        self.assertIn("선후행주", shared_stock_workspace)

        public_simulation_page = (PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").read_text(encoding="utf-8")
        self.assertIn("fetchShorttermSimulationSummary", public_simulation_page)
        for removed_tagline in ("추천 검증", "추천 후 실제 성과", "룰 기반 리플레이"):
            self.assertNotIn(removed_tagline, public_simulation_page)

    def test_simulation_pages_explain_metric_basis_and_public_uses_calendar_range(self) -> None:
        public_simulation_page = (PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").read_text(encoding="utf-8")
        operator_simulation_page = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "SimulationPage.tsx").read_text(encoding="utf-8")
        public_global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "동시 보유 포트폴리오",
            "종료 거래 단순 평균",
            "simulation-v2-date-range",
            'aria-label="기간 시작일"',
            'aria-label="기간 종료일"',
            "성과 산정 기준",
        ):
            self.assertIn(token, public_simulation_page)
        self.assertNotIn("기간 편집", public_simulation_page)
        self.assertNotIn("simulation-v2-range-presets", public_simulation_page)
        self.assertNotIn("simulation-v2-range-studio", public_simulation_page)
        self.assertNotIn("simulation-v2-range-selector", public_simulation_page)
        self.assertNotIn("RANGE_PRESET_CONFIG", public_simulation_page)
        self.assertEqual(public_simulation_page.count('type="date"'), 2)
        self.assertIn('const resolvedStartDate = data?.filters.start_date ?? startDate ?? "";', public_simulation_page)
        self.assertIn('const resolvedEndDate = data?.filters.end_date ?? endDate ?? "";', public_simulation_page)

        for token in (
            "동시 보유 포트폴리오",
            "종료 거래 단순 평균",
            "simulation-v2-range-summary",
            "simulation-v2-range-presets",
            "simulation-v2-range-studio",
            "기간 편집",
        ):
            self.assertIn(token, operator_simulation_page)
        self.assertNotIn("구간 편집", public_simulation_page + operator_simulation_page)

        for token in (
            ".simulation-v2-chart-shell",
            ".simulation-v2-date-range",
        ):
            self.assertIn(token, public_global_css)
        for token in (
            ".simulation-v2-chart-shell",
            ".simulation-v2-range-summary",
            ".simulation-v2-range-presets",
            ".simulation-v2-range-studio",
        ):
            self.assertIn(token, operator_global_css)
        self.assertIn(".simulation-v2-range-pill", operator_global_css)

    def test_public_simulation_supports_client_side_symbol_selection(self) -> None:
        simulation_page = (PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").read_text(encoding="utf-8")
        simulation_engine = (PUBLIC_WEB / "src" / "simulation" / "shorttermSimulationEngine.ts").read_text(encoding="utf-8")

        self.assertIn("function SymbolSelector", simulation_page)
        self.assertIn("symbol_codes: selectedSymbolCodes.length", simulation_page)
        self.assertIn("top_n: DEFAULT_TOP_N", simulation_page)
        self.assertIn("symbol_codes: symbolCodes", simulation_engine)
        self.assertIn("symbol_options: symbolOptions", simulation_engine)
        self.assertIn("group_key: item.group_key", simulation_engine)
        self.assertIn("scopedSymbolOptions", simulation_page)
        self.assertIn("changeDraftIndustry", simulation_page)
        self.assertIn('filtersBusy ? "계산 중" : filtersDirty ? "실행" : "적용됨"', simulation_page)
        self.assertNotIn("TOP N", simulation_page)

    def test_public_stock_detail_merges_and_collapses_public_evidence(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")
        public_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "stock-detail-public-evidence",
            "선정·계산 근거",
            'title="추가 선정 근거"',
            "isInternalScoreReason",
            "!publicControls && publicReasons.length",
        ):
            self.assertIn(token, workspace)
        self.assertIn(".stock-detail-public-page .stock-detail-panel .chart-stats", public_css)

    def test_simulation_score_weights_are_direct_only_and_use_the_rs_panel_rhythm(self) -> None:
        public_simulation_page = (PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").read_text(encoding="utf-8")
        operator_simulation_page = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "SimulationPage.tsx").read_text(encoding="utf-8")
        public_global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        self.assertIn('const DEFAULT_WINDOW = "1y";', public_simulation_page)
        self.assertIn(
            "const [window] = useState(DEFAULT_WINDOW);",
            public_simulation_page,
        )
        self.assertNotIn("WINDOW_OPTIONS", public_simulation_page)
        self.assertNotIn("setWindow(event.target.value);", public_simulation_page)
        self.assertIn("score_preset: activeScorePreset", public_simulation_page)
        self.assertIn('activeScorePreset === "custom"', public_simulation_page)
        self.assertIn('const DEFAULT_WINDOW = "1m";', operator_simulation_page)
        self.assertIn('const DIRECT_SCORE_PRESET: PublicUserScorePreset = "custom";', operator_simulation_page)
        self.assertIn("score_preset: DIRECT_SCORE_PRESET", operator_simulation_page)

        self.assertNotIn("simulation-v2-score-sliders", public_simulation_page)
        self.assertNotIn("simulation-v2-score-panel", public_simulation_page)
        self.assertIn("simulation-v2-score-sliders", operator_simulation_page)
        for page_content in (public_simulation_page, operator_simulation_page):
            for removed_token in (
                "USER_SCORE_PRESETS",
                "activatePreset",
                "scanner-preset-row",
                "simulation-v2-score-presets",
            ):
                self.assertNotIn(removed_token, page_content)

        for css_content in (public_global_css, operator_global_css):
            self.assertNotIn('content: "가중치 열기";', css_content)
            self.assertNotIn('content: "가중치 닫기";', css_content)
            self.assertIn(".scanner-user-score-panel > summary::after", css_content)
            self.assertIn(".scanner-user-score-panel[open] > summary::after", css_content)
            self.assertNotIn(".scanner-user-score-panel summary::after", css_content)
            self.assertNotIn(".scanner-user-score-panel[open] summary::after", css_content)

    def test_public_longterm_industry_flow_keeps_summary_and_detail_separate(self) -> None:
        public_longterm_page = (PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx").read_text(encoding="utf-8")
        shared_industry_component = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        shared_workspace_component = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        for token in (
            "industry-helper-grid",
            "selectedIndustry",
            "industry-helper-row",
            "industry-turnaround-summary",
            "industry-mini-horizons",
            "최근 지속성",
            "선두 비율",
            "선두 종목 수",
            "3M",
            "6M",
            "12M",
            "industry-state-readout",
            "industry-return-flow",
            "industry-return-flow-svg",
            "INDUSTRY_ROW_PAGE_SIZE = 5",
            "industry-list-page-footer",
            "산업군 목록 목차",
            "전체 후보 평균",
            "산업군 평균",
            "차이",
            "baselineReturn12m",
            "industryReturn12m",
            "중장기 체력",
            "최근 온도",
            "selectedIndustryFlowSummary",
            "longterm-selected-flow-copy-block",
            "longterm-selected-flow-trend",
        ):
            self.assertIn(token, shared_industry_component)
        for token in (
            "longterm-stock-workspace",
            "stock_recovery_score",
            "industry_turnaround_score",
            "liquidity_risk_score",
            "longterm-industry-stocks",
            "stockJudgment",
            "longterm-decision-badge",
            "renderComparisonCell",
            "longterm-comparison-cell",
            "longterm-flow-value",
            "selectedStockSortDirection",
            "applySortDirection",
            "handleStockSortChange",
            "data-sort-direction",
            "산업 평균 대비 수익률 차이",
            "강한 흐름 유지",
            "회복 흐름 동참",
            "상대 흐름",
            "안정성",
            "판단",
            "ATR",
            "거래량",
            "거래대금",
            "renderCandidateTable",
            "showSummary: true",
        ):
            self.assertIn(token, shared_workspace_component)
        for removed_token in (
            "STOCK_SORT_OPTIONS",
            "longterm-sort-strip",
            "longterm-sort-help",
            "longterm-comparison-period",
            "buildMarketReturns",
            "시장·산업·종목 비교",
            "시장 평균",
            "종목 실제",
            "위험",
            "검토 필요",
            "산업군 찾기",
            "상위",
            "selectedCandidateCode",
            "longterm-selected-stock-detail",
            "longterm-main-ranking",
            "종목 shortlist",
            "selectedWorkspaceMode",
            "longterm-mode-rail",
            "industry-selection-summary",
            "longterm-stock-linkage-guide",
            "<th>사용자 점수</th>",
            "<th>추세 회복</th>",
            "<th>산업 전환</th>",
            "<th>변동성 안정</th>",
            "<IndustryStateVisual label={activeTrendFilter}",
        ):
            self.assertNotIn(removed_token, shared_workspace_component)
        self.assertNotIn("<IndustryStateVisual label={activeTrendFilter}", shared_industry_component)

        self.assertIn("LongTermStockWorkspace", public_longterm_page)
        self.assertIn("국내 주식 업종 분석", public_longterm_page)
        self.assertIn("formatPublicIndustryLabel", public_longterm_page)
        self.assertIn("selectedIndustry={requestedIndustry || null}", public_longterm_page)
        self.assertIn("fetchScannerSnapshot", public_longterm_page)
        self.assertNotIn("LongTermIndustryDetailPage", public_longterm_page)
        self.assertNotIn("LongTermIndustryExplorer", public_longterm_page)
        self.assertNotIn("LONGTERM_BASE_PATH", public_longterm_page)
        self.assertNotIn("산업군 목록", public_longterm_page)
        self.assertNotIn("Long-Term", public_longterm_page)

        for removed_token in (
            "average score",
        ):
            self.assertNotIn(removed_token, public_longterm_page)

        for forbidden in ("fetchLongTermEvidence", "fetchLongTermThemeMap"):
            self.assertNotIn(forbidden, public_longterm_page)

    def test_public_longterm_page_emphasizes_multi_horizon_trend_and_focus_guidance(self) -> None:
        shared_industry_component = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        shared_workspace_component = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "industry-helper-grid",
            "industry-helper-row",
            "최근 지속성",
            "선두 비율",
            "선두 종목 수",
            "leaderCount",
            "3M",
            "6M",
            "12M",
        ):
            self.assertIn(token, shared_industry_component)
        for token in (
            "longterm-decision-cell",
            "longterm-evidence-cell",
            "longterm-decision-badge",
            "longterm-row-action",
            "longterm-ranking-shell",
            "longterm-mobile-candidate-list",
            "longterm-mobile-candidate-row",
            "longterm-mobile-candidate-action",
            "longterm-industry-stocks",
            "longterm-flow-values",
            "longterm-flow-value",
            "상대 흐름",
            "안정성",
            "거래대금",
        ):
            self.assertIn(token, shared_workspace_component)
        for removed_token in (
            "longterm-sort-strip",
            "longterm-sort-help",
            "longterm-comparison-period",
            "시장 평균",
            "종목 실제",
            "longterm-weight-panel",
            "longterm-weight-toggle",
            "longterm-weight-inline",
            "longterm-main-ranking",
            "industry-selection-summary",
            "longterm-stock-linkage-guide",
        ):
            self.assertNotIn(removed_token, shared_workspace_component)

        for token in (
            ".longterm-stock-workspace",
            ".longterm-ranking-table",
            ".longterm-ranking-shell",
            ".longterm-table-sort",
            ".longterm-flow-values",
            ".longterm-flow-value",
            ".longterm-mobile-candidate-list",
            ".longterm-mobile-candidate-row",
            ".longterm-mobile-candidate-action",
            ".industry-helper-grid",
            ".industry-helper-row",
            ".industry-horizon-strip",
            ".longterm-industry-stocks",
        ):
            self.assertIn(token, global_css)
        for removed_token in (
            ".longterm-weight-panel",
            ".longterm-weight-toggle",
            ".longterm-weight-inline",
            ".longterm-primary-grid",
            ".industry-selection-summary",
            ".longterm-mode-rail",
        ):
            self.assertNotIn(removed_token, global_css)

        for token in (
            ".industry-helper-grid",
            ".industry-helper-row",
            ".industry-helper-row-main",
            ".industry-helper-row-meta",
            ".industry-horizon-strip",
            ".industry-detail-list",
        ):
            self.assertIn(token, operator_global_css)

        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        self.assertIn(
            "industry-return-flow",
            methodology_page,
        )
        for token in (
            "industry-analysis-selected",
            "industry-analysis-reading-strip",
            "industry-analysis-next-steps",
            "산업군 분석",
            "개별 종목 비교",
            "먼저 확인",
            "다음 확인",
        ):
            self.assertIn(token, methodology_page)
        for removed_token in (
            "industry-analysis-table-shell",
            "industry-stock-preview-panel",
            "industry-stock-type-table",
            "개별 종목 유형",
            "설명용 예시",
            "상태 기준 예시 그래프",
            "시장 평균",
            "산업 평균",
            "종목 실제",
            "대표 종목 예시",
            "종목 화면 이동",
        ):
            self.assertNotIn(removed_token, methodology_page)

    def test_public_longterm_page_prioritizes_145_dashboard_signals(self) -> None:
        public_longterm_page = (PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx").read_text(encoding="utf-8")
        shared_industry_component = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        shared_workspace_component = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        operator_longterm_page = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "LongTermPage.tsx").read_text(encoding="utf-8")
        shared_longterm_types = (UI_SHARED / "types" / "publicLongterm.ts").read_text(encoding="utf-8")
        shared_read_model_adapter = (UI_SHARED / "adapters" / "publicReadModels.ts").read_text(encoding="utf-8")
        shared_industry_states = (UI_SHARED / "utils" / "longTermIndustryStates.ts").read_text(encoding="utf-8")
        shared_stock_axes = (UI_SHARED / "utils" / "longTermStockAxes.ts").read_text(encoding="utf-8")
        shared_industry_contract = shared_industry_component + "\n" + shared_industry_states
        shared_workspace_contract = shared_workspace_component + "\n" + shared_stock_axes
        methodology_industry_contract = methodology_page + "\n" + shared_industry_states + "\n" + shared_stock_axes

        for token in (
            "useSearchParams",
            "requestedIndustry",
            "LongTermStockWorkspace",
            "selectedIndustry={requestedIndustry || null}",
        ):
            self.assertIn(token, public_longterm_page)

        for token in (
            "industry_turnaround_score",
            "stock_recovery_score",
            "liquidity_risk_score",
            "renderListPageButtons",
            "longterm-stock-page-footer",
            "longterm-list-pages",
            "selectedIndustryPageIndex",
            "INDUSTRY_STOCK_PAGE_SIZE = 6",
            "상대 흐름",
            "안정성",
            "판단",
            "longterm-industry-stocks",
            "longterm-stock-comparison-shell",
        ):
            self.assertIn(token, shared_workspace_contract)
        for removed_token in (
            "longterm-stock-axis-tabs",
            "LIST_TAB_COUNT",
            "renderListTabs",
            "shortlistTabIndex",
            "selectedIndustryTabIndex",
            "longterm-list-tabs",
            "longterm-list-tab-group",
            "longterm-mode-rail",
            "selectedWorkspaceMode",
            "LONG_TERM_STOCK_AXIS_GUIDE",
            "STOCK_AXIS_GUIDE",
            "longterm-stock-linkage-guide",
            "stockGuideText",
            "longterm-stock-judge-guide",
            "shortlistPageIndex",
            "SHORTLIST_LIMIT = 6",
            "LIST_PAGE_COUNT = 4",
            "longterm-main-ranking",
            "longterm-weight-toggle",
            "longterm-weight-inline",
        ):
            self.assertNotIn(removed_token, shared_workspace_component)
        for token in (
            "industry-trend-tabs",
            "industry-state-visual",
            "industry-state-readout",
            "industry-return-flow",
            "industry-return-flow-svg",
            "industry-return-baseline-line",
            "industry-return-industry-line",
            "industry-return-note",
            "renderSelectedIndustryFlow",
            "longterm-selected-industry-flow",
            "longterm-selected-flow-chart",
            "longterm-selected-flow-area",
            "is-in-analysis",
            "전체 후보 평균",
            "산업군 평균",
            "차이",
            "formatSignedIndustryReturn",
            "buildHorizonPerformance",
            "baselineReturn5d",
            "industryReturn5d",
            "industryStateProfiles",
            "stateDecision",
            "stateFocus",
            "stateAvoid",
            "useState<IndustryTrendLabel | null>(null)",
            "firstPopulatedTrendFilter",
            "setTrendFilter(label)",
            "excessReturn3m",
            "excessReturn6m",
            "excessReturn12m",
            "excessReturn5d",
            "excessReturn1m",
            "is-uptrend",
            "is-turnaround",
            "is-recovery",
            "is-mixed",
            "is-cooling",
            "is-weak",
            "최근 지속성",
            "선두 비율",
            "이 산업 보기",
            "상승 추세",
            "전환 초입",
            "회복 진행",
            "혼조 구간",
            "과열 후 둔화",
            "약세 지속",
            "선두 종목",
        ):
            self.assertIn(token, shared_industry_contract)
        self.assertNotIn("시장지수 대비", shared_industry_contract)
        example_returns = re.findall(r"exampleReturns:\s*\[([^\]]+)\]", shared_industry_states)
        self.assertTrue(example_returns)
        for example in example_returns:
            self.assertEqual(5, len([value.strip() for value in example.split(",") if value.strip()]))
        state_blocks = re.findall(r'"([^"]+)":\s*\{(.*?)exampleConfirmations:\s*\{([^}]+)\}', shared_industry_states, re.S)
        self.assertTrue(state_blocks)
        for label, body, confirmation_source in state_blocks:
            returns_match = re.search(r"exampleReturns:\s*\[([^\]]+)\]", body)
            self.assertIsNotNone(returns_match, f"{label} must keep exampleReturns")
            assert returns_match is not None
            returns = [float(value.strip()) for value in returns_match.group(1).split(",")]
            confirmations = {
                key.strip(): float(value.strip())
                for key, value in (item.split(":") for item in confirmation_source.split(","))
            }
            self.assertEqual(label, _classify_industry_state(returns, confirmations))
        for token in (
            "LongTermStockWorkspace",
            "fetchLongTermTaxonomy",
            "fetchAllSignals",
            "scannerSnapshotAt",
            "page-main-wide",
            "public-safe-page-grid",
            "selectedIndustry={requestedIndustry || null}",
        ):
            self.assertIn(token, operator_longterm_page)
        self.assertNotIn("normalizePublicLongTermTaxonomy", operator_longterm_page)
        self.assertIn("industry_turnaround_score", shared_longterm_types)
        self.assertIn("avg_return_12m_pct?: number | null;", shared_longterm_types)
        self.assertIn("baseline_return_12m_pct?: number | null;", shared_longterm_types)
        self.assertIn("group_key?: string | null;", shared_longterm_types)
        self.assertIn("raw_industries", shared_longterm_types)
        self.assertIn("raw_sub_industries", shared_longterm_types)
        self.assertIn("industry_turnaround_score: industry.industry_turnaround_score ?? null", shared_read_model_adapter)
        self.assertIn("avg_return_12m_pct: industry.avg_return_12m_pct ?? null", shared_read_model_adapter)
        self.assertIn("baseline_return_12m_pct: industry.baseline_return_12m_pct ?? null", shared_read_model_adapter)
        self.assertIn("group_key: candidate.group_key ?? null", shared_read_model_adapter)
        self.assertIn("raw_industries: stringList(industry.raw_industries)", shared_read_model_adapter)
        self.assertIn('formatLabeledPercent("5D", row.excessReturn5d)', shared_industry_component)
        self.assertIn('formatLabeledPercent("1M", row.excessReturn1m)', shared_industry_component)
        self.assertIn("buildPersistenceProfile(row.excessReturn3m, row.excessReturn6m, row.excessReturn12m)", shared_industry_component)
        self.assertIn("return5d: row.excessReturn5d", shared_industry_component)
        self.assertIn("return1m: row.excessReturn1m", shared_industry_component)
        self.assertIn("scannerSnapshotAt", shared_industry_component)
        self.assertIn("groupKey", shared_industry_component)
        self.assertIn("rawIndustries", shared_industry_component)
        self.assertIn("상대 흐름", shared_industry_component)
        self.assertIn("실제 스냅샷", shared_industry_component)
        self.assertIn("산업군 내 종목 평균 수익률 - 전체 후보 평균 수익률(%p)", shared_industry_component)
        self.assertIn("플러스는 같은 기간 전체 후보보다 앞섰다는 뜻", shared_industry_component)
        for removed_token in (
            "3M·6M·12M 초과수익에 최근 지속성, 산업 전환, 선두 비율·종목 수를 같이 확인합니다.",
            "buildRawIndustrySummary(",
            "buildStockReviewStrategy",
            "종목 보는 법",
            "먼저 볼 종목",
            "뒤로 보낼 종목",
            "선두 유지 확인",
            "초과수익, 최근 흐름, 상대순위 흐름",
            'useState<IndustryTrendLabel>("상승 추세")',
            "industry-selection-summary",
        ):
            self.assertNotIn(removed_token, shared_industry_component)

        for token in (
            "IndustrySelectedStateGuide",
            "buildIndustryGuideDescriptor",
            "buildIndustryGuideReading",
            "industry-analysis-selected",
            "industry-analysis-reading-strip",
            "industry-analysis-next-steps",
            "상승 추세",
            "전환 초입",
            "회복 진행",
            "혼조 구간",
            "과열 후 둔화",
            "약세 지속",
            "상대 흐름",
            "안정성",
            "판단",
            "상태 · 12M · 6M · 3M · 1M · 5D",
            "상대 흐름 · 안정성 · 판단 · 상세/RS",
            "먼저 확인",
            "다음 확인",
        ):
            self.assertIn(token, methodology_industry_contract)
        for token in (
            "LONG_TERM_INDUSTRY_STATE_ORDER",
            "LONG_TERM_INDUSTRY_STATE_PROFILES",
            "@shared/utils/longTermIndustryStates",
        ):
            self.assertIn(token, methodology_page)
        for removed_token in (
            "설명용 예시",
            "상태 기준 예시 그래프",
            "metricStrength",
            "industryStockAxisSummaries",
            "LONG_TERM_STOCK_AXIS_GUIDE",
            "@shared/utils/longTermStockAxes",
            "industry-stock-sequence",
            "시장 평균",
            "산업 평균",
            "종목 실제",
        ):
            self.assertNotIn(removed_token, methodology_page)
        for token in (
            "LONG_TERM_INDUSTRY_STATE_ORDER",
            "LONG_TERM_INDUSTRY_STATE_PROFILES",
            "exampleConfirmations",
            "leaderCount",
            "manualId",
            "visualKind",
        ):
            self.assertIn(token, shared_industry_states)
        for token in (
            "LONG_TERM_STOCK_AXIS_GUIDE",
            "manualId",
            "manualHeadline",
            "manualDecision",
            "exampleMetrics",
        ):
            self.assertIn(token, shared_stock_axes)
        for removed_token in (
            "industryTrendStateRows",
            "IndustryTrendStateSummary",
            "최근 흐름",
            "상대순위",
            "단기 급등 뒤 낙폭·변동성 확대 제외",
            'id: "industry-uptrend"',
            'id: "stock-score"',
        ):
            self.assertNotIn(removed_token, methodology_page)
        self.assertNotIn("산업군 찾기", methodology_page)

    def test_public_industry_labels_match_longterm_top_industries(self) -> None:
        labels = (UI_SHARED / "utils" / "publicLabels.ts").read_text(encoding="utf-8")
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")

        self.assertIn("formatPublicTopIndustryLabel", labels)
        self.assertIn('semiconductor: "technology_hardware"', labels)
        self.assertIn('semicon_material: "technology_hardware"', labels)
        self.assertIn('display: "technology_hardware"', labels)
        self.assertIn('software: "digital_platform"', labels)
        self.assertIn('pharma: "healthcare"', labels)
        self.assertIn('steel: "materials"', labels)
        self.assertIn('auto: "mobility"', labels)
        self.assertIn("formatCategoryLabel(row.group_key)", scanner_page)
        self.assertNotIn("formatPublicTopIndustryLabel(row.group_key)", scanner_page)

    def test_longterm_workspace_keeps_stock_rows_industry_light(self) -> None:
        workspace = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("<small>{candidate.code}</small>", workspace)
        self.assertNotIn("<p>{trendLabel}</p>", workspace)
        self.assertNotIn("buildCandidateIndustryMeta", workspace)
        self.assertNotIn("extrasByKey", workspace)

    def test_public_methodology_supports_filter_deep_links_and_industry_guide(self) -> None:
        app = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        shared_help = (UI_SHARED / "utils" / "scannerFilterHelp.ts").read_text(encoding="utf-8")
        shared_industry_states = (UI_SHARED / "utils" / "longTermIndustryStates.ts").read_text(encoding="utf-8")
        shared_stock_axes = (UI_SHARED / "utils" / "longTermStockAxes.ts").read_text(encoding="utf-8")
        methodology_industry_contract = methodology_page + "\n" + shared_industry_states + "\n" + shared_stock_axes

        for token in (
            "useSearchParams",
            "filterItemIdFromUrl",
            "selectedFilterParam",
            "selectManualItem",
            "setSearchParams(nextParams",
            'nextParams.set("view", "industry")',
        ):
            self.assertIn(token, methodology_page)

        for token in (
            'path="/methodology"',
        ):
            self.assertIn(token, app)
        for removed_route in (
            'path="/methodology/filters"',
            'path="/methodology/industry"',
            'path="/methodology/terms"',
        ):
            self.assertNotIn(removed_route, app)

        for token in (
            "MethodologyTabs",
            "IndustryMethodologyGuide",
            "industryDecisionFlowSteps",
            "IndustrySelectedStateGuide",
            "buildIndustryGuideReading",
            "industry-analysis-panel",
            "industry-analysis-selected",
            "industry-analysis-reading-strip",
            "industry-analysis-next-steps",
            "industry-guide-picker",
            "산업군 분석",
            "3M",
            "6M",
            "12M",
            "상승 추세",
            "전환 초입",
            "회복 진행",
            "혼조 구간",
            "과열 후 둔화",
            "약세 지속",
            "상대 흐름",
            "안정성",
            "판단",
            "상태 · 12M · 6M · 3M · 1M · 5D",
            "상대 흐름 · 안정성 · 판단 · 상세/RS",
            "먼저 확인",
            "다음 확인",
        ):
            self.assertIn(token, methodology_industry_contract)
        for removed_token in (
            "IndustryStateSummaryTable",
            "industry-analysis-table-shell",
            "industry-stock-preview-panel",
            "industry-stock-type-table",
            "산업군 선택 후 개별 종목 유형",
            "개별 종목 유형",
            "industryManualStockTabs",
            "selectedStockManualId",
            "setSelectedStockManualId",
            "industryManualModes",
            "selectedIndustryManualMode",
            "industryTrendStateRows",
            "IndustryTrendStateSummary",
        ):
            self.assertNotIn(removed_token, methodology_page)
        for removed_token in (
            "IndustryStateSummaryTable",
            "buildIndustryGuideStockTypes",
            "industry-analysis-table-shell",
            "industry-stock-preview-panel",
            "industry-stock-type-table",
            "개별 종목 유형",
            "점수 탭",
            "산업군 탭 구조",
            "산업군 탭은",
            "산업 흐름 구간을 먼저 고르고 같은 구간 안에서 종목을 비교합니다.",
            "산업군 탭은 초과수익, 최근 흐름, 상대순위만 봅니다.",
            "업종 대비 초과수익과 현재 순위로 더 볼 종목을 좁힙니다.",
            "IndustryUxReadingGuide",
            "industryTrendReadingRows",
            "stockScoreReadingRows",
            "산업군 판단 흐름",
            "산업군 판단",
            "산업군을 먼저 보는 이유",
            "업종 흐름을 먼저",
            "1. 산업군에서 먼저 보기",
            "2. 개별 종목에서 다시 보기",
            "돈이 들어오는 업종인가",
            "이제 막 돌아서는 업종인가",
            "하루 반짝인지 이어지는 흐름인지",
            "한 종목만 튄 건지 업종 전체가 움직이는지",
            "이 업종 안에서 어떤 종목을 볼지",
            "2. 산업군 탭",
            "별도 탭으로 나누기보다",
            "산업군 탭 1/6",
            "산업군 탭 2/6",
            "산업군 탭 3/6",
            "산업군 탭 4/6",
            "산업군 탭 5/6",
            "산업군 탭 6/6",
            "빠른 필터",
        ):
            self.assertNotIn(removed_token, methodology_page)

        for token in (
            ".methodology-page-tabs",
            ".methodology-industry-guide",
            ".industry-analysis-selected",
            ".industry-analysis-reading-strip",
            ".industry-analysis-next-steps",
            ".industry-return-flow",
            ".industry-return-flow-svg",
            ".industry-return-industry-line",
            ".industry-analysis-panel",
            ".longterm-comparison-cell",
            ".longterm-flow-values",
            ".longterm-flow-value",
            ".longterm-table-sort.is-active::after",
            ".longterm-table-sort.is-active[data-sort-direction=\"asc\"]::after",
            ".industry-guide-picker",
            ".longterm-stock-page-footer",
        ):
            self.assertIn(token, global_css)
        self.assertNotIn("industry-flow-price-line", global_css)
        for removed_token in (
            ".industry-ux-reading-guide",
            ".industry-ux-flow-row",
            ".industry-flow-timeline",
            ".industry-flow-dot-row",
        ):
            self.assertNotIn(removed_token, global_css)

        self.assertIn("PublicInfoHint", scanner_page)
        for removed_token in (
            "scanner-workbench-tabs",
            "activeWorkbenchTab",
            "scanner-score-panel",
        ):
            self.assertNotIn(removed_token, scanner_page)

        for token in ("pattern: {", "score: {"):
            self.assertIn(token, shared_help)

        self.assertNotIn("onContextMenu", scanner_page)
        self.assertNotIn("scanner-help-context-menu", scanner_page)
        self.assertNotIn("scanner-help-dialog", scanner_page)

        public_info_hint = (UI_SHARED / "components" / "PublicInfoHint.tsx").read_text(encoding="utf-8")
        self.assertNotIn("ⓘ", public_info_hint)
        self.assertIn("onMouseEnter", public_info_hint)
        self.assertIn("onMouseLeave", public_info_hint)
        self.assertIn('className="public-info-tooltip"', public_info_hint)

        for removed_token in (
            "비교 조건",
            "compareRule",
            "filterGuideMenu",
            "filter-help-link",
            "filter-guide-context-menu",
            "이 필터 사용법 보기",
            "차트 모양은 하나만 선택합니다.",
            "보조 조건은 여러 개를 같이 선택할 수 있습니다.",
        ):
            self.assertNotIn(removed_token, scanner_page)

        self.assertNotIn('title: "비교 조건"', methodology_page)

    def test_operator_web_reuses_shared_public_read_only_api_modules(self) -> None:
        tsconfig = json.loads((OPERATOR_WEB / "tsconfig.json").read_text(encoding="utf-8"))
        compiler_options = tsconfig.get("compilerOptions", {})
        self.assertEqual(compiler_options.get("baseUrl"), ".")
        self.assertEqual(compiler_options.get("paths", {}).get("@shared/*"), ["../ui-shared/*"])

        vite_config = (OPERATOR_WEB / "vite.config.ts").read_text(encoding="utf-8")
        self.assertIn('"@shared"', vite_config)
        self.assertIn("../ui-shared", vite_config)

        expected_imports = [
            (OPERATOR_WEB / "src" / "api" / "scanApi.ts", "@shared/api/publicSignalsApi"),
            (OPERATOR_WEB / "src" / "api" / "simulationApi.ts", "@shared/api/publicSimulationApi"),
            (OPERATOR_WEB / "src" / "api" / "longtermApi.ts", "@shared/api/publicLongtermApi"),
            (OPERATOR_WEB / "src" / "api" / "stockApi.ts", "@shared/api/publicStocksApi"),
            (OPERATOR_WEB / "src" / "api" / "client.ts", "@shared/types/apiEnvelope"),
            (OPERATOR_WEB / "src" / "pages" / "public-safe" / "ScanPage.tsx", "@shared/components/ScannerResultsTable"),
            (OPERATOR_WEB / "src" / "pages" / "public-safe" / "ScanPage.tsx", "@shared/components/WorkspaceMetaPanel"),
            (OPERATOR_WEB / "src" / "pages" / "public-safe" / "ScanPage.tsx", "@shared/components/WorkspaceSection"),
            (OPERATOR_WEB / "src" / "pages" / "public-safe" / "ScanPage.tsx", "@shared/components/WorkspaceSectionHeader"),
            (OPERATOR_WEB / "src" / "pages" / "public-safe" / "ScanPage.tsx", "@shared/components/WorkspaceTabBar"),
            (OPERATOR_WEB / "src" / "pages" / "public-safe" / "SimulationPage.tsx", "../../api/simulationApi"),
            (OPERATOR_WEB / "src" / "pages" / "public-safe" / "LongTermPage.tsx", "@shared/components/LongTermStockWorkspace"),
            (OPERATOR_WEB / "src" / "pages" / "public-safe" / "StockDetailPage.tsx", "@shared/components/StockDetailChartWorkspace"),
        ]
        for path, token in expected_imports:
            content = path.read_text(encoding="utf-8")
            self.assertIn(token, content, f"{path} must reuse shared public-safe contract token {token}")

        operator_stock_page = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/StockDetailChartWorkspace", operator_stock_page)

        scanner_overview_component = (UI_SHARED / "components" / "ScannerPublicOverview.tsx").read_text(encoding="utf-8")
        for token in ("./SignalSnapshotStrip", "./ScannerResultsTable"):
            self.assertIn(token, scanner_overview_component, f"ScannerPublicOverview must compose shared token {token}")

        operator_longterm_page = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "LongTermPage.tsx").read_text(encoding="utf-8")
        self.assertIn("@shared/components/LongTermStockWorkspace", operator_longterm_page)
        self.assertIn("selectedIndustry={requestedIndustry || null}", operator_longterm_page)

        side_nav = (OPERATOR_LAYOUT / "SideNav.tsx").read_text(encoding="utf-8")
        for token in (
            "종목검색",
            'label: "선행·후행"',
            'label: "산업군"',
            "자동매매",
            'to: "/scanner"',
            'to: "/rs"',
            'to: "/longterm"',
            'to: "/autotrade"',
            'tone: "public"',
            'tone: "operator"',
        ):
            self.assertIn(token, side_nav, f"SideNav must keep local/public split token {token}")
        for forbidden in ("AI Lab", "research-lab", "ResearchLab"):
            self.assertNotIn(forbidden, side_nav)

        app_layout = (OPERATOR_APP / "AppLayout.tsx").read_text(encoding="utf-8")
        for token in (
            "workspace-route-band",
            "is-public-safe-route",
            "is-operator-route",
            "const showWorkspaceRouteBand = isOperatorOnlyRoute;",
        ):
            self.assertIn(token, app_layout, f"AppLayout must expose route-boundary token {token}")
        self.assertNotIn("research-lab", app_layout)

    def test_public_scanner_and_chart_contracts_expose_ma120_and_foreign_avg(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        shared_price_chart = (UI_SHARED / "components" / "StockPriceChart.tsx").read_text(encoding="utf-8")
        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        operator_stock_page = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        shared_stock_workspace = (UI_SHARED / "components" / "StockDetailChartWorkspace.tsx").read_text(encoding="utf-8")
        public_stock_types = (UI_SHARED / "types" / "publicStocks.ts").read_text(encoding="utf-8")
        public_signal_types = (UI_SHARED / "types" / "publicSignals.ts").read_text(encoding="utf-8")
        shared_read_models = (UI_SHARED / "adapters" / "publicReadModels.ts").read_text(encoding="utf-8")
        static_fallback = (PUBLIC_WEB / "src" / "api" / "staticFallback.ts").read_text(encoding="utf-8")

        for token in (
            '"ma120"',
            'value: "ma120"',
            'ma120: (row) => row.ma120',
        ):
            self.assertIn(token, scanner_page)

        for token in (
            "120일선",
            "ma120",
        ):
            self.assertIn(token, methodology_page)

        for token in (
            "foreign_avg_source",
            "foreignAvg",
            "MIN_RENDERABLE_CANDLES = 20",
            "totalCandles >= MIN_RENDERABLE_CANDLES",
            "chartReady",
            "외국인 기간 매수평균가",
        ):
            self.assertIn(token, shared_price_chart + "\n" + shared_stock_workspace)

        self.assertIn('replace(/^\\uFEFF/, "")', static_fallback)

        self.assertNotIn("close 평균 placeholder", shared_price_chart + "\n" + public_stock_page)

        self.assertIn("@shared/components/StockDetailChartWorkspace", public_stock_page)
        self.assertIn("@shared/components/StockDetailChartWorkspace", operator_stock_page)
        self.assertIn("availableWindows={[60, 120, 240]}", shared_stock_workspace)
        self.assertIn('label: "선후행주 점수"', shared_stock_workspace)
        self.assertNotIn('label: "저장 RS"', shared_stock_workspace)
        self.assertNotIn("localChartMaxWindow = 120", operator_stock_page)

        self.assertIn("Record<string, number | null>", public_stock_types)
        self.assertIn("event_payload?: PublicStockEventPayload | null;", public_stock_types)
        self.assertIn("event_signal_level?: string | null;", public_stock_types)
        self.assertIn("last_event_summary: detail.last_event_summary ?? null", shared_read_models)
        self.assertIn("event_signal_level: detail.event_signal_level ?? null", shared_read_models)
        self.assertIn("foreign_avg_20?: number | null;", public_signal_types)
        self.assertIn("foreign_avg_method?: string | null;", public_signal_types)
        self.assertIn("atr_definition?: string | null;", public_signal_types)
        self.assertIn("foreign_avg_20: row.foreign_avg_20 ?? null", shared_read_models)
        self.assertIn("enrichStockChartWithScannerSnapshot", static_fallback)
        self.assertIn("if (!chart) return null;", static_fallback)
        self.assertIn(
            'foreign_avg_source: hasLevels ? "scan_snapshot" : "unavailable"',
            static_fallback,
        )
        self.assertIn("longterm-summary.json", static_fallback)

    def test_public_chart_price_domain_uses_candles_not_overlay_values(self) -> None:
        shared_price_chart = (UI_SHARED / "components" / "StockPriceChart.tsx").read_text(encoding="utf-8")
        public_styles = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        price_domain_block = shared_price_chart.split(
            "const priceValues = shownCandles.flatMap", 1
        )[1].split("const priceRange", 1)[0]
        chart_svg_rule = public_styles.split(".chart-svg {", 1)[1].split("}", 1)[0]

        self.assertIn("candle.high", price_domain_block)
        self.assertIn("candle.low", price_domain_block)
        self.assertNotIn("maKeys.map", price_domain_block)
        self.assertNotIn("foreignAvgValues", price_domain_block)
        self.assertNotIn("boxUpper ??", price_domain_block)
        self.assertNotIn("boxLower ??", price_domain_block)
        self.assertIn("const highPrice = Math.max(...priceValues);", price_domain_block)
        self.assertIn("const lowPrice = Math.min(...priceValues);", price_domain_block)
        self.assertIn("const pricePadding = highPrice === lowPrice", price_domain_block)
        self.assertIn("const maxPrice = highPrice + pricePadding;", price_domain_block)
        self.assertIn("const minPrice = lowPrice - pricePadding;", price_domain_block)
        self.assertIn("formatNumber(chartView.highPrice, 0)", shared_price_chart)
        self.assertIn("formatNumber(chartView.lowPrice, 0)", shared_price_chart)
        self.assertIn("overflow: hidden", chart_svg_rule)

    def test_public_stock_detail_has_mobile_compact_contract(self) -> None:
        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        shared_stock_workspace = (UI_SHARED / "components" / "StockDetailChartWorkspace.tsx").read_text(encoding="utf-8")
        public_api_client = (PUBLIC_WEB / "src" / "api" / "client.ts").read_text(encoding="utf-8")
        metrics_grid = (UI_SHARED / "components" / "StockDetailMetricsGrid.tsx").read_text(encoding="utf-8")
        metric_card = (UI_SHARED / "components" / "MetricCard.tsx").read_text(encoding="utf-8")
        reason_list = (UI_SHARED / "components" / "StockDetailReasonList.tsx").read_text(encoding="utf-8")
        panel = (UI_SHARED / "components" / "Panel.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "@shared/components/StockDetailChartWorkspace",
            "detailQuery.isError",
        ):
            self.assertIn(token, public_stock_page)
        for token in (
            'className="stock-full-chart-view"',
            "stock-full-chart-header",
            "stock-full-chart-title-row",
            "stock-full-chart-quote",
            "stock-full-chart-rail",
            "stock-full-chart-disclosure-list",
            "최근 공시",
            "공매도·대차 관측",
            "StockPriceChart",
            "chartReady",
        ):
            self.assertIn(token, shared_stock_workspace)
        self.assertNotIn("종목 검색으로", public_stock_page)
        self.assertNotIn("stock-detail-mobile-disclosure", public_stock_page)

        for token in (
            "data-stock-detail-metrics-grid",
            "stock-detail-metrics-grid",
            "stock-detail-metric-card",
            "minmax(min(100%, 150px), 1fr)",
        ):
            self.assertIn(token, metrics_grid)

        for token in (
            "data-stock-detail-metric-card",
            "metric-card-value",
            "metric-card-head",
        ):
            self.assertIn(token, metric_card)

        for token in (
            "data-stock-detail-reason-list",
            "stock-detail-reason-list",
            "stock-detail-reason-row",
        ):
            self.assertIn(token, reason_list)

        self.assertIn("className?: string", panel)

        for token in (
            ".stock-detail-panel",
            ".stock-detail-toolbar",
            ".stock-detail-metrics-grid",
            ".stock-detail-metric-card",
            ".stock-detail-panel .chart-stats",
            ".stock-detail-panel .chart-stats > div",
            ".stock-detail-panel .chart-stats strong",
            ".stock-detail-subrail span",
            ".stock-detail-event-panel",
            ".stock-detail-event-grid",
            "grid-template-columns: repeat(2, minmax(0, 1fr))",
        ):
            self.assertIn(token, global_css)

        self.assertIn("overflow-wrap: anywhere", global_css)
        self.assertIn("import.meta.env.DEV ? detectLocalPreviewApiBase() : \"\"", public_api_client)
        self.assertIn("SHOULD_USE_STATIC_FIRST", public_api_client)

    def test_shared_tables_have_session_scoped_column_resize_contract(self) -> None:
        resizable_table = (UI_SHARED / "components" / "ResizableTable.tsx").read_text(encoding="utf-8")
        rs_workspace = (UI_SHARED / "components" / "RsLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        anomaly_workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        scanner_table = (UI_SHARED / "components" / "ScannerResultsTable.tsx").read_text(encoding="utf-8")
        rs_css = (UI_SHARED / "styles" / "rs-lead-lag.css").read_text(encoding="utf-8")

        for token in (
            "data-resizable-table",
            "data-resizable-columns",
            "table-column-resizer",
            "pointerdown",
            "ArrowLeft",
            "ArrowRight",
            "MIN_COLUMN_WIDTH",
        ):
            self.assertIn(token, resizable_table)
        for component in (rs_workspace, anomaly_workspace, scanner_table):
            self.assertIn("ResizableTable", component)
        for token in (".table-column-resizer", "cursor: col-resize", "touch-action: none"):
            self.assertIn(token, rs_css)

    def test_public_stock_detail_keeps_event_evidence_operator_only(self) -> None:
        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        operator_stock_page = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        shared_stock_workspace = (UI_SHARED / "components" / "StockDetailChartWorkspace.tsx").read_text(encoding="utf-8")

        self.assertNotIn("showEventEvidence", public_stock_page)
        self.assertNotIn("showEventEvidence", operator_stock_page)
        for page in (public_stock_page, operator_stock_page):
            self.assertIn("useStockRsLeadLagRole", page)
            self.assertIn("rsRoleSummary={rsRoleSummary}", page)
            self.assertIn("fetchStockDisclosures", page)
        self.assertIn("공매도·대차 관측", shared_stock_workspace)
        self.assertIn("최근 공시", shared_stock_workspace)

    def test_public_scanner_uses_numbered_pagination_for_large_result_sets(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "SCANNER_PAGE_SIZE",
            "PAGE_NUMBER_WINDOW",
            "setCurrentPage(1)",
            "Math.ceil(filteredRows.length / SCANNER_PAGE_SIZE)",
            "filteredRows.slice(pageStart, pageStart + SCANNER_PAGE_SIZE)",
            'className="scanner-pagination"',
            'className="scanner-page-number-group"',
            'className={`scanner-page-number${page === safePage ? " active" : ""}`}',
        ):
            self.assertIn(token, scanner_page)

        self.assertNotIn("scanner-limit-note", scanner_page)

        for token in (
            ".scanner-pagination",
            ".scanner-page-number-group",
            ".scanner-page-number",
        ):
            self.assertIn(token, global_css)

    def test_public_scanner_top_area_stays_copy_light(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            'subtitle={scannedAt',
            'className="scanner-command-meta"',
            'className="subrail"',
            'className="scanner-pagination-status"',
            "가장 가까운 결과:",
            "적용된 상세 조건 없음",
            "종목명·코드·산업군으로 바로 찾기",
        ):
            self.assertNotIn(token, scanner_page)

        for token in (
            ".scanner-command-meta",
            ".subrail",
            ".scanner-pagination-status",
        ):
            self.assertNotIn(token, global_css)

    def test_public_scanner_keeps_only_primary_sorting_and_hides_state_ui(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        scanner_overview = (UI_SHARED / "components" / "ScannerPublicOverview.tsx").read_text(encoding="utf-8")
        scanner_table = (UI_SHARED / "components" / "ScannerResultsTable.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        app_layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            'const PRIMARY_SORT_KEYS = ["total_score", "quality_score", "pattern_score"] as const;',
            "showStateColumn={false}",
            'PRIMARY_SORT_KEYS, ...(includeUserScore ? ["user_score"] : [])',
        ):
            self.assertIn(token, scanner_page)

        for token in (
            'const [signalState, setSignalState] = useState("all");',
            "<span>상태</span>",
            "<option value=\"all\">전체 상태</option>",
            "renderStateCell={(row) => (",
        ):
            self.assertNotIn(token, scanner_page)

        self.assertIn("showStateColumn?: boolean;", scanner_overview)
        self.assertIn("showStateColumn?: boolean;", scanner_table)
        self.assertIn("showCodeColumn?: boolean;", scanner_table)
        self.assertIn("showMobileList?: boolean;", scanner_table)
        self.assertIn("{showCodeColumn ? <th>{labels.code}</th> : null}", scanner_table)
        self.assertIn("{showStateColumn ? <th>{labels.state}</th> : null}", scanner_table)
        self.assertIn('{showMobileList ? <div className="mobile-result-list">', scanner_table)
        self.assertIn(".scanner-filter-grid", global_css)

    def test_public_scanner_has_mobile_first_result_and_navigation_contract(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        scanner_overview = (UI_SHARED / "components" / "ScannerPublicOverview.tsx").read_text(encoding="utf-8")
        scanner_table = (UI_SHARED / "components" / "ScannerResultsTable.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        app_layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")

        for token in (
            "renderMobileSummary",
            "renderMobilePrimaryMetric",
            "renderMobileSecondaryMetric",
            "renderMobileDetailHref",
            "scannerEmptyDescription",
            "데이터를 불러오는 중입니다.",
            'className="mobile-result-list"',
            'mobileVariant === "decision"',
            'mobileVariant="decision"',
            "mobileRankOffset={pageStart}",
            "renderMobileTitleLink",
            "점수 구성",
            'className="mobile-result-action"',
        ):
            self.assertIn(token, scanner_table + "\n" + scanner_overview + "\n" + scanner_page)

        for token in (
            ".mobile-result-list",
            ".mobile-result-row",
            ".mobile-result-metrics",
            ".mobile-result-action",
            ".scanner-data-table-shell",
            ".public-mobile-nav",
            ".public-mobile-more-menu",
            ".scanner-topic-content",
            ".scanner-topic-disclosure",
        ):
            self.assertIn(token, global_css)

        self.assertIn("  .public-shell {\n    width: 100%;", global_css)
        self.assertIn(".public-shell .public-body .public-side-rail {\n    display: none;", global_css)
        for token in (
            "mobilePrimaryNavItems",
            'mobileLabel: item.to === "/"',
            'aria-label="더보기"',
            "closeOnOutsidePointer",
            'event.key === "Escape"',
            "mobileMoreButtonRef.current?.focus()",
        ):
            self.assertIn(token, app_layout)
        self.assertNotIn(".public-nav", global_css)
        self.assertIn('tableShellClassName="scanner-data-table-shell"', scanner_page)
        self.assertIn('const [isQuickExploreOpen, setIsQuickExploreOpen] = useState(Boolean(initialRouteState.groupKey));', scanner_page)
        self.assertIn('open={isQuickExploreOpen}', scanner_page)
        self.assertIn('onToggle={(event) => setIsQuickExploreOpen(event.currentTarget.open)}', scanner_page)
        self.assertIn('{isQuickExploreOpen ? "접기" : "펼치기"}', scanner_page)

    def test_public_scanner_merges_quality_and_volatility_into_stability_column(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")

        for token in (
            'header: renderSortHeader("quality_score", "가격·거래 안정성")',
            'dataLabel: "가격·거래 안정성"',
            'function formatMetricParts(',
            'function qualityDetailRows(',
            'qualityScoreBreakdown(row, weights, { excludeVolumeConfirmation }).items.map',
            '`${qualityRawValueLabel(item.key, item.rawValue)} → ${formatNumber(item.componentScore, 1)}점 × ${formatNumber(item.weight, 0)}% = ${formatNumber(item.contribution, 1)}점`',
            '<ScannerScoreDetail',
            '{ label: "14일 ATR(%)", value: row.atr, digits: 2 }',
            '{ label: "거래량", value: row.vol_ratio, digits: 2 }',
            'stabilityMetrics ? <span className="cell-subtle scanner-single-line">{stabilityMetrics}</span> : null',
            'label="가격·거래 안정성 구성"',
        ):
            self.assertIn(token, scanner_page)

        self.assertNotIn('header: "변동성"', scanner_page)
        self.assertNotIn('dataLabel: "변동성"', scanner_page)
        self.assertNotIn("formatNumber(row.atr, 2)", scanner_page)
        self.assertNotIn("formatNumber(row.vol_ratio, 2)", scanner_page)
        self.assertNotIn("함께 본 연구용 안정성 지표", scanner_page)
        self.assertNotIn("차트 유형은 최근 가격 흐름을 요약한", scanner_page)

    def test_public_scanner_mobile_uses_tappable_numeric_score_detail(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        scanner_table = (UI_SHARED / "components" / "ScannerResultsTable.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        self.assertIn("<summary>점수 상세</summary>", scanner_table)
        self.assertIn('title={`비교점수 ${formatNumber(finalScore, 1)}`}', scanner_page)
        self.assertIn('title={`가격·거래 안정성 ${formatNumber(qualityScore, 1)}`}', scanner_page)
        self.assertIn("매수 신호·상승확률·수익 예측이 아닙니다.", scanner_page)
        self.assertIn(".mobile-result-explanation-body .scanner-score-detail", global_css)

    def test_public_ui_hides_untrusted_or_missing_display_values(self) -> None:
        stock_workspace = (UI_SHARED / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")
        longterm_workspace = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")

        for token in (
            'const TRUSTED_FOREIGN_AVG_SOURCES = new Set(["scan_snapshot"])',
            "TRUSTED_FOREIGN_AVG_SOURCES.has(foreignAvgSource)",
            "if (hasTrustedForeignAvg) subrailItems.push",
            "eventHeadline(item)",
            "meaningfulEventText",
            '"관련 이벤트 확인. 추가 확인 필요."',
            "publicReasons.length ? <StockDetailReasonList",
        ):
            self.assertIn(token, stock_workspace)

        for forbidden in (
            "외국인 평균가 준비 안됨",
            "최근 이벤트 요약이 아직 없습니다.",
            "분류된 이벤트 요약이 아직 없습니다.",
            "핵심 사유 준비 중",
            "ATR 확인중",
            "거래량 확인중",
            "거래대금 확인중",
        ):
            self.assertNotIn(forbidden, stock_workspace + longterm_workspace + scanner_page)

        self.assertNotIn('return "--"', longterm_workspace)
        self.assertIn("availableHorizons", longterm_workspace)
        self.assertIn("stability.keywords.length ?", longterm_workspace)

    def test_public_context_timestamps_keep_only_conditional_stale_warnings(self) -> None:
        signal_strip = (UI_SHARED / "components" / "SignalSnapshotStrip.tsx").read_text(encoding="utf-8")
        longterm_workspace = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")

        for token in (
            "snapshotMeta?.snapshot_is_stale",
            "scanIsStale ?",
            "지연 데이터",
            'className="scanner-result-meta"',
            'className="scanner-result-meta-status"',
        ):
            self.assertIn(token, signal_strip)
        for removed_timestamp in ("snapshotMeta?.scanned_at", "formatDateTime(scannedAt)", "스캔"):
            self.assertNotIn(removed_timestamp, signal_strip)
        for removed_claim in ("갱신 기준 72시간", "Date.now()"):
            self.assertNotIn(removed_claim, signal_strip)

        for token in (
            "const longTermUpdatedAt = normalizedBoard.updated_at || null",
            "const longTermDataAsOf = normalizedBoard.snapshot_scanned_at || longTermUpdatedAt",
            'normalizedBoard.freshness_status !== "fresh"',
            "longTermIsStale ?",
            "지연 데이터",
            "formatDateTime(longTermDataAsOf)",
            'className="workspace-context-stamp"',
        ):
            self.assertIn(token, longterm_workspace)
        for removed_claim in ("갱신 기준 7일", "연구용 · 주문 없음", "Date.now()"):
            self.assertNotIn(removed_claim, longterm_workspace)

    def test_public_summary_surfaces_keep_metadata_unboxed(self) -> None:
        information_rail = (UI_SHARED / "components" / "InformationRail.tsx").read_text(encoding="utf-8")
        signal_strip = (UI_SHARED / "components" / "SignalSnapshotStrip.tsx").read_text(encoding="utf-8")
        longterm_workspace = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        anomaly_workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        rs_workspace = (UI_SHARED / "components" / "RsLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        public_simulation = (PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").read_text(encoding="utf-8")
        local_simulation = (OPERATOR_WEB / "src" / "pages" / "public-safe" / "SimulationPage.tsx").read_text(encoding="utf-8")
        public_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        local_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in ("<dl", "<dt>", "<dd>", "shared-info-rail"):
            self.assertIn(token, information_rail)

        for component in (signal_strip, longterm_workspace, anomaly_workspace):
            self.assertNotIn("InformationRail", component)
        self.assertIn('className="scanner-result-meta"', signal_strip)
        self.assertIn("검색 결과", signal_strip)
        self.assertNotIn("스캔", signal_strip)
        self.assertIn('className="scanner-result-meta-status"', signal_strip)
        self.assertIn('className="workspace-context-stamp"', longterm_workspace)
        self.assertNotIn('className="workspace-context-stamp"', anomaly_workspace)
        self.assertIn('`기준일 ${manifest.as_of_date}`', rs_workspace)
        self.assertIn('`업종 ${industries.length}개`', rs_workspace)
        self.assertNotIn('toLocaleString("ko-KR")', rs_workspace)
        for removed_label in ("대표 후보", "장기 리서치", "갱신 기준 7일", "연구용 · 주문 없음"):
            self.assertNotIn(removed_label, signal_strip + longterm_workspace + anomaly_workspace)
        self.assertNotIn("StatusBadge", signal_strip)
        self.assertNotIn("StatusBadge", longterm_workspace)
        self.assertNotIn("shared-summary-strip", signal_strip + longterm_workspace)

        self.assertNotIn('@shared/components/InformationRail', public_simulation)
        self.assertNotIn('className="simulation-v2-kpi-rail"', public_simulation)
        self.assertNotIn('className="simulation-v2-kpi-note"', public_simulation)
        self.assertIn('className="simulation-v2-performance-summary"', public_simulation)
        self.assertIn('className="simulation-v2-performance-grid"', public_simulation)
        self.assertNotIn('className="simulation-v2-performance-primary"', public_simulation)
        self.assertNotIn('className="simulation-v2-performance-secondary"', public_simulation)
        self.assertIn('className="simulation-v2-performance-basis"', public_simulation)

        self.assertIn('@shared/components/InformationRail', local_simulation)
        self.assertIn('className="simulation-v2-kpi-rail"', local_simulation)
        self.assertIn('className="simulation-v2-kpi-note"', local_simulation)
        for simulation in (public_simulation, local_simulation):
            self.assertIn("simulation-v2-title-meta workspace-context-stamp", simulation)
            self.assertNotIn('className="simulation-v2-board-caption"', simulation)
            self.assertNotIn("<MetricRail", simulation)
        self.assertIn("actions={", local_simulation)
        self.assertNotIn('className="simulation-v2-header simulation-v2-inline-intro"', local_simulation)
        self.assertNotIn("추천 검증 · 추천 후 실제 성과 · 룰 기반 리플레이", public_simulation)
        self.assertNotIn("formatSnapshotStamp", public_simulation)
        self.assertNotIn("snapshot_scanned_at", public_simulation)

        for stylesheet in (public_css, local_css):
            self.assertIn(".shared-info-rail", stylesheet)
            self.assertIn(".workspace-context-stamp", stylesheet)
            self.assertIn(".scanner-result-meta", stylesheet)
            self.assertNotIn(".anomaly-hub-meta-rail", stylesheet)
        self.assertIn(".simulation-v2-performance-summary", public_css)
        self.assertNotIn(".simulation-v2-kpi-rail", public_css)
        self.assertIn(".simulation-v2-kpi-rail", local_css)

    def test_public_search_uses_control_shell_and_settings_have_one_global_owner(self) -> None:
        shell = (UI_SHARED / "components" / "PublicControlShell.tsx").read_text(encoding="utf-8")
        scanner = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        rs_page = (PUBLIC_WEB / "src" / "pages" / "public" / "RsLeaderboardPage.tsx").read_text(encoding="utf-8")
        anomaly_page = (PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx").read_text(encoding="utf-8")
        rs_workspace = (UI_SHARED / "components" / "RsLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        anomaly_workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        public_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")

        for token in ("public-control-shell", "public-control-header", "public-control-notices"):
            self.assertIn(token, shell)
        self.assertNotIn("settings", shell)
        self.assertIn("PublicControlShell", scanner)
        self.assertIn('className="scanner-public-control-shell"', scanner)
        self.assertIn('className="rs-page-panel rs-lead-lag-workspace"', rs_workspace)
        self.assertIn('className="anomaly-public-control-shell"', anomaly_workspace)
        self.assertIn("RsLeadLagWorkspace", rs_page)
        self.assertIn("fetchRsLeadLagManifest", rs_page)
        self.assertIn("publicControls", anomaly_page)
        self.assertIn("WeightSettings", rs_workspace)
        self.assertIn("readRsLeadLagSettings", rs_workspace)
        for token in (
            'term="industryMomentum"',
            'term="industryReturn20"',
            'term="industryReturn60"',
            'term="positiveBreadth"',
            "industry.industry_momentum_score",
            "industry.industry_return_20d_pct",
            "industry.industry_return_60d_pct",
            "industry.breadth_positive_20d_pct",
        ):
            self.assertIn(token, rs_workspace)
        self.assertNotIn("const anomalyCollectionNotes", anomaly_workspace)
        self.assertNotIn("notices={anomalyCollectionNotes}", anomaly_workspace)
        for token in (".public-control-shell", ".public-control-header", ".public-control-notices"):
            self.assertIn(token, public_css)
        self.assertNotIn(".public-control-settings", public_css)
        self.assertEqual(layout.count("<PublicParameterSettings"), 1)
        self.assertIn("settings={settings}", rs_workspace)
        self.assertNotIn("settings={", anomaly_workspace)

    def test_public_policy_copy_and_adsense_recheck_contract(self) -> None:
        about_page = (PUBLIC_WEB / "src" / "pages" / "public" / "AboutPage.tsx").read_text(encoding="utf-8")
        methodology_page = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        privacy_page = (PUBLIC_WEB / "src" / "pages" / "public" / "PrivacyPage.tsx").read_text(encoding="utf-8")
        index_html = (PUBLIC_WEB / "index.html").read_text(encoding="utf-8")
        verifier = (PUBLIC_WEB / "scripts" / "verify-adsense-readiness.mjs").read_text(encoding="utf-8")

        for token in ("범위", "72시간", "7일", "결측", "점수"):
            self.assertIn(token, about_page + methodology_page)
        self.assertNotIn('to: "/methodology?view=anomaly"', methodology_page)
        for token in (
            'buildScreenGuideGroups("loan")',
            'buildScreenGuideGroups("short-sale")',
            'to: "/methodology?view=short-sale"',
            'label: "공매도"',
            "ShortSaleGuidePanel",
        ):

            self.assertIn(token, methodology_page)
        for token in (
            "Google 및 제3자 광고 사업자",
            "개인 맞춤 광고",
            "쿠키",
            "IP 주소",
            "브라우저·기기 식별자",
            "https://adssettings.google.com/",
        ):
            self.assertIn(token, privacy_page)

        self.assertIn('name="google-adsense-account"', index_html)
        self.assertNotIn("pagead2.googlesyndication.com/pagead/js/adsbygoogle.js", index_html)
        for token in (
            "forbiddenSourceCopy",
            "forbiddenBuildCopy",
            "publicCopySourceFiles",
            'forbidText("index.html", adsenseScriptHost)',
            'requireFile("dist/index.html")',
            'requireFile("dist/ads.txt")',
            "adsenseClientFromHtml",
        ):
            self.assertIn(token, verifier)


    def test_longterm_anomaly_mobile_ui_contract(self) -> None:
        longterm_workspace = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        anomaly_workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")

        for token in (
            'search: "stock_q"',
            'sort: "stock_sort"',
            'page: "stock_page"',
            "candidateMatchesSearch",
            "longterm-stock-mobile-toolbar",
            "longterm-stock-mobile-sort-controls",
            "scanner-page-number-group",
            "totalItems: sortedFilteredCandidates.length",
            "window.history.pushState",
        ):
            self.assertIn(token, longterm_workspace)
        self.assertNotIn("MAX_INDUSTRY_STOCK_PAGES", longterm_workspace)

        industry_handler = longterm_workspace.split("function handleIndustrySelection", 1)[1].split("useEffect", 1)[0]
        self.assertIn(
            "url.searchParams.delete(LONGTERM_QUERY_KEYS.page);",
            industry_handler,
        )
        self.assertIn("if (isLoading && !hasCandidates) return;", longterm_workspace)
        for token in (
            'search: "anomaly_q"',
            'sort: "anomaly_sort"',
            'page: "anomaly_page"',
            "if (isLoading && !mergedRows.length) return;",
            'shortRatio: [left.row.short_trade_ratio',
            'loanChange: [left.row.loan_change_5d_pct',
            "penaltyAvailableCount === 0",
            "원자료 미관측",
            "감점 미적용",
            "ObservationList",
            "anomaly-mobile-list",
            "AnomalyPagination",
            "penaltyLabel(penalty)",
        ):
            self.assertIn(token, anomaly_workspace)

    def test_public_scanner_recomputes_and_separates_anomaly_penalty(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")

        for token in (
            "computePublicAnomalyPenalty",
            "computePublicAnomalyPenalty(row, settings)",
            'renderSortHeader("anomaly_penalty", "공매도·대차 감점")',
            'dataLabel: "공매도·대차 감점"',
            'sortBy === "anomaly_penalty"',
            '<strong>—</strong>',
            '<span className="cell-subtle">미관측</span>',
            '>공매도 미관측</StatusBadge>',
            "penaltySource != null && appliedDeduction > 0",
            'sortDirection !== "desc"',
            'setSortDirection("desc")',
        ):
            self.assertIn(token, scanner_page)

        self.assertNotIn("row.anomaly_risk_penalty * 10", scanner_page)
        self.assertNotIn("공매도·대차 ${formatNumber(riskScore", scanner_page)

    def test_public_data_tables_share_compact_visual_contract(self) -> None:
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "--public-table-body-size: 0.82rem;",
            "--public-table-header-size: 0.7rem;",
            "--public-table-cell-y: 0.58rem;",
            ".public-shell .table-shell,",
            ".public-shell .data-table thead th,",
            ".public-shell .industry-selection-table thead th {",
            ".public-shell .scanner-data-table th,",
            ".public-shell .rs-table th,",
            ".public-shell .anomaly-hub-table th,",
            ".public-shell .longterm-ranking-head,",
            ".public-shell .longterm-candidate-mockup-row.longterm-ranking-row",
            "@media (max-width: 720px)",
        ):
            self.assertIn(token, global_css)

        self.assertIn("position: sticky;", global_css)

    def test_public_parameter_application_states_are_visible_at_the_data_boundary(self) -> None:
        settings = (UI_SHARED / "components" / "PublicParameterSettings.tsx").read_text(encoding="utf-8")
        scanner = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        rs = (UI_SHARED / "components" / "RsLeaderboardWorkspace.tsx").read_text(encoding="utf-8")
        anomaly = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")

        for token in (
            'title="후보 종합점수"',
            'title="품질 세부 기준"',
            'title="구형 비교점수(호환용)"',
            'title="선행·후행 점수"',
            'title="구성 지표 비중"',
            'title="KSTOCK 연구용 위험 감점"',
            'label="당일 거래량 비중"',
            'label="5일 평균 거래량 비중"',
            'label="20일 평균 거래량 비중"',
            'label="최대 감점"',
            'label="감점 민감도"',
            "저장점수·자동매매·주문은 바뀌지 않습니다.",
        ):
            self.assertIn(token, settings)
        self.assertNotIn("public-parameter-scope-marks", settings)
        self.assertNotIn("public-parameter-scope-mark", settings)
        for content, tokens in (
            (rs, ("is-applied", "재계산 적용", "저장된 후발연동 점수를 표시합니다")),
            (anomaly, ("감점 적용", "원자료 미관측 · 감점 미적용", "penaltyAvailableCount")),
        ):
            for token in tokens:
                self.assertIn(token, content)
        for removed_token in (
            "scannerRsRawComponentCount",
            "scannerAnomalyAppliedCount",
            "RS 저장 점수 유지",
            "공매도·대차 감점 미적용",
        ):
            self.assertNotIn(removed_token, scanner)
        self.assertNotIn("anomalyCollectionNotes", anomaly)
        self.assertNotIn("재계산 적용", anomaly)

    def test_public_header_uses_one_manifest_freshness_label(self) -> None:
        layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        metadata = (PUBLIC_WEB / "src" / "api" / "publicDataMeta.ts").read_text(encoding="utf-8")
        stylesheet = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        anomaly = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")

        for token in ("fetchPublicDataManifest", "latestPublicDataTimestamp", "최근 데이터", "brand-recent-data"):
            self.assertIn(token, layout)
        self.assertIn("data_as_of", metadata)
        self.assertIn(".brand-recent-data", stylesheet)
        self.assertNotIn("collected_at", anomaly)
        self.assertNotIn("수집시각", anomaly)


if __name__ == "__main__":
    unittest.main()
