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
            PUBLIC_WEB / "src" / "api" / "longtermApi.ts": "@shared/api/publicLongtermApi",
            PUBLIC_WEB / "src" / "api" / "stocksApi.ts": "@shared/api/publicStocksApi",
        }
        for path, token in expected_imports.items():
            content = path.read_text(encoding="utf-8")
            self.assertIn(token, content, f"{path} must consume shared public api factory {token}")

        shared_page_imports = {
            PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx": "@shared/components/ScannerPublicOverview",
            PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx": "@shared/components/LongTermStockWorkspace",
            PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx": "./PublicStockFullChartView",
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
        self.assertIn("./PublicStockFullChartView", public_stock_page)
        self.assertIn("@shared/adapters/publicReadModels", public_stock_page)

        shared_stock_workspace = (UI_SHARED / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("StockPriceChart", shared_stock_workspace)
        self.assertIn("StockDetailReasonList", shared_stock_workspace)
        self.assertIn("StockDetailMetricsGrid", shared_stock_workspace)
        self.assertIn("선택한 종목이 없습니다", shared_stock_workspace)

        self.assertFalse((PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").exists())
        self.assertFalse((PUBLIC_WEB / "src" / "api" / "simulationApi.ts").exists())
        self.assertFalse((UI_SHARED / "api" / "publicSimulationApi.ts").exists())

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
            "INDUSTRY_ROW_PAGE_SIZE = PUBLIC_LIST_PAGE_SIZE",
            "<PublicPagination",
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
            "CandidateTable",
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

    def test_public_longterm_page_prioritizes_145_dashboard_signals(self) -> None:
        public_longterm_page = (PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx").read_text(encoding="utf-8")
        shared_industry_component = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        shared_workspace_component = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        shared_longterm_types = (UI_SHARED / "types" / "publicLongterm.ts").read_text(encoding="utf-8")
        shared_read_model_adapter = (UI_SHARED / "adapters" / "publicReadModels.ts").read_text(encoding="utf-8")
        shared_industry_states = (UI_SHARED / "utils" / "longTermIndustryStates.ts").read_text(encoding="utf-8")
        shared_stock_axes = (UI_SHARED / "utils" / "longTermStockAxes.ts").read_text(encoding="utf-8")
        shared_industry_contract = shared_industry_component + "\n" + shared_industry_states
        shared_workspace_contract = shared_workspace_component + "\n" + shared_stock_axes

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
            "<PublicPagination",
            "selectedIndustryPageIndex",
            "INDUSTRY_STOCK_PAGE_SIZE = PUBLIC_LIST_PAGE_SIZE",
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
            "longterm-selected-flow-industry-line",
            "longterm-selected-flow-market-line",
            "시장 평균(전체 후보)",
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
            "산업 보기",
            "상승 추세",
            "전환 초입",
            "회복 진행",
            "혼조 구간",
            "과열 후 둔화",
            "약세 지속",
            "선두 종목",
        ):
            self.assertIn(token, shared_industry_contract)
        self.assertNotIn('renderGridHeader("action", "보기")', shared_workspace_component)
        self.assertNotIn('className="longterm-ranking-action"', shared_workspace_component)
        self.assertIn("LONGTERM_STOCK_COLUMNS.length - 1", shared_workspace_component)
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

    def test_public_contextual_help_replaces_the_removed_methodology_route(self) -> None:
        app = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        shared_help = (UI_SHARED / "utils" / "scannerFilterHelp.ts").read_text(encoding="utf-8")

        self.assertNotIn('path="/methodology"', app)
        self.assertNotIn('to: "/methodology"', layout)
        self.assertNotIn("이용안내", layout)
        self.assertFalse((PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").exists())
        self.assertIn("PublicInfoHint", scanner_page)
        for removed_token in (
            "scanner-workbench-tabs",
            "activeWorkbenchTab",
            "scanner-score-panel",
            "scanner-help-context-menu",
            "scanner-help-dialog",
        ):
            self.assertNotIn(removed_token, scanner_page)
        for token in ("pattern: {", "score: {"):
            self.assertIn(token, shared_help)
        # Result links may retain public observations before opening a native new tab.
        # This is not the removed custom help/context menu and must not suppress it.
        selection_handlers = scanner_page.split("const stockSelectionHandlers =", 1)[1].split("const renderEventEvidence", 1)[0]
        self.assertIn("onContextMenu: remember", selection_handlers)
        self.assertNotIn("preventDefault", selection_handlers)
        self.assertIn("rememberScannerMatchContext", selection_handlers)

        public_info_hint = (UI_SHARED / "components" / "PublicInfoHint.tsx").read_text(encoding="utf-8")
        self.assertIn("onMouseEnter", public_info_hint)
        self.assertIn("onMouseLeave", public_info_hint)
        self.assertIn('className={`public-info-tooltip${pinned ? " is-pinned" : ""}`}', public_info_hint)


    def test_operator_web_is_autotrade_only_and_reuses_shared_primitives(self) -> None:
        tsconfig = json.loads((OPERATOR_WEB / "tsconfig.json").read_text(encoding="utf-8"))
        compiler_options = tsconfig.get("compilerOptions", {})
        self.assertEqual(compiler_options.get("baseUrl"), ".")
        self.assertEqual(compiler_options.get("paths", {}).get("@shared/*"), ["../ui-shared/*"])

        vite_config = (OPERATOR_WEB / "vite.config.ts").read_text(encoding="utf-8")
        self.assertIn('"@shared"', vite_config)
        self.assertIn("../ui-shared", vite_config)

        expected_imports = [
            (OPERATOR_WEB / "src" / "api" / "client.ts", "@shared/types/apiEnvelope"),
            (OPERATOR_WEB / "src" / "pages" / "operator" / "AutoTradePage.tsx", "@shared/components/ScannerResultsTable"),
            (OPERATOR_WEB / "src" / "pages" / "operator" / "AutoTradePage.tsx", "@shared/components/WorkspaceMetaPanel"),
            (OPERATOR_WEB / "src" / "pages" / "operator" / "AutoTradePage.tsx", "@shared/components/WorkspaceSection"),
            (OPERATOR_WEB / "src" / "pages" / "operator" / "AutoTradePage.tsx", "@shared/components/WorkspaceSectionHeader"),
            (OPERATOR_WEB / "src" / "pages" / "operator" / "AutoTradePage.tsx", "@shared/components/WorkspaceTabBar"),
        ]
        for path, token in expected_imports:
            content = path.read_text(encoding="utf-8")
            self.assertIn(token, content, f"{path} must reuse shared operator primitive {token}")

        scanner_overview_component = (UI_SHARED / "components" / "ScannerPublicOverview.tsx").read_text(encoding="utf-8")
        for token in ("./SignalSnapshotStrip", "./ScannerResultsTable"):
            self.assertIn(token, scanner_overview_component, f"ScannerPublicOverview must compose shared token {token}")

        app = (OPERATOR_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        self.assertIn('path="/autotrade"', app)
        self.assertIn('<Navigate to="/autotrade" replace />', app)
        for removed_route in ('path="/scanner"', 'path="/anomaly"', 'path="/simulation"', 'path="/rs"', 'path="/stocks/:code"', 'path="/longterm"'):
            self.assertNotIn(removed_route, app)
        self.assertFalse((OPERATOR_WEB / "src" / "pages" / "public-safe").exists())
        for removed_name in ("anomalyApi.ts", "kiwoomApi.ts", "runtimeApi.ts", "scanApi.ts", "simulationApi.ts", "stockApi.ts"):
            self.assertFalse((OPERATOR_WEB / "src" / "api" / removed_name).exists())

    def test_public_scanner_and_chart_contracts_expose_ma120_and_foreign_avg(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        condition_definitions = (PUBLIC_WEB / "src" / "features" / "chartPatterns" / "searchConditionDefinitions.ts").read_text(encoding="utf-8")
        shared_price_chart = (UI_SHARED / "components" / "StockPriceChart.tsx").read_text(encoding="utf-8")
        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        shared_stock_workspace = (UI_SHARED / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")
        public_stock_types = (UI_SHARED / "types" / "publicStocks.ts").read_text(encoding="utf-8")
        public_signal_types = (UI_SHARED / "types" / "publicSignals.ts").read_text(encoding="utf-8")
        shared_read_models = (UI_SHARED / "adapters" / "publicReadModels.ts").read_text(encoding="utf-8")
        static_fallback = (PUBLIC_WEB / "src" / "api" / "staticFallback.ts").read_text(encoding="utf-8")

        for token in (
            '"ma120"',
            'ma120: "120일선"',
            'ma120: (row) => row.ma120',
            'current_price: "현재가"',
            'label: "20일선과 60일선 간격"',
        ):
            self.assertIn(token, scanner_page + "\n" + condition_definitions)

        self.assertIn("MA120", shared_price_chart)

        for token in (
            "foreign_avg_source",
            "foreignAvg",
            "MIN_RENDERABLE_CANDLES = 20",
            "totalCandles >= MIN_RENDERABLE_CANDLES",
            "chartDataReady",
            "외국인 기간 매수평균가",
        ):
            self.assertIn(token, shared_price_chart + "\n" + shared_stock_workspace)

        self.assertIn('replace(/^\\uFEFF/, "")', static_fallback)

        self.assertNotIn("close 평균 placeholder", shared_price_chart + "\n" + public_stock_page)

        self.assertIn("./PublicStockFullChartView", public_stock_page)
        self.assertIn("availableWindows = [60, 120, 240]", shared_stock_workspace)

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

    def test_public_stock_detail_has_mobile_compact_contract(self) -> None:
        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        shared_stock_workspace = (UI_SHARED / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")
        public_api_client = (PUBLIC_WEB / "src" / "api" / "client.ts").read_text(encoding="utf-8")
        metrics_grid = (UI_SHARED / "components" / "StockDetailMetricsGrid.tsx").read_text(encoding="utf-8")
        metric_card = (UI_SHARED / "components" / "MetricCard.tsx").read_text(encoding="utf-8")
        reason_list = (UI_SHARED / "components" / "StockDetailReasonList.tsx").read_text(encoding="utf-8")
        panel = (UI_SHARED / "components" / "Panel.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "./PublicStockFullChartView",
            "detailQuery.isError",
        ):
            self.assertIn(token, public_stock_page)
        for token in (
            'className="stock-detail-panel"',
            "stock-detail-toolbar",
            "stock-detail-subrail",
            "stock-detail-event-panel",
            "EventGroupSection",
            "labelForEventSignalLevel",
            "뉴스 / 공시 근거",
            "StockDetailMetricsGrid",
            "StockDetailReasonList",
            "chartDataReady",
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

    def test_public_stock_detail_hides_event_evidence_by_default(self) -> None:
        public_stock_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        shared_stock_workspace = (UI_SHARED / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")

        self.assertIn("showEventEvidence = false", shared_stock_workspace)
        self.assertIn("showEventEvidence && Boolean(", shared_stock_workspace)
        self.assertNotIn("showEventEvidence", public_stock_page)

    def test_public_scanner_uses_numbered_pagination_for_large_result_sets(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        operator_global_css = (OPERATOR_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "SCANNER_PAGE_SIZE",
            "PUBLIC_LIST_PAGE_SIZE",
            "setCurrentPage(1)",
            "Math.ceil(filteredRows.length / SCANNER_PAGE_SIZE)",
            "filteredRows.slice(pageStart, pageStart + SCANNER_PAGE_SIZE)",
            "<PublicPagination",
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
            'const PRIMARY_SORT_KEYS = ["total_score", "rs_score", "chart_type_score", "trend_structure_score", "quality_score"] as const;',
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
        self.assertIn('renderHeaderCell({ key: "code"', scanner_table)
        self.assertIn('renderHeaderCell({ key: "state"', scanner_table)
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
        self.assertIn('const stockFullChartPath = (code: string) => {', scanner_page)
        self.assertIn('writePatternOptions(new URLSearchParams(), classicPattern)', scanner_page)
        self.assertIn('return `/stocks/${code}${shapeQuery ? `?${shapeQuery}` : ""}`;', scanner_page)
        self.assertIn('renderMobileDetailHref={(row) => stockFullChartPath(row.code)}', scanner_page)
        self.assertIn('to={stockFullChartPath(row.code)}', scanner_page)
        self.assertNotIn('headerOpen=', scanner_page)
        self.assertIn('open={isCategoryFilterOpen}', scanner_page)
        self.assertIn('aria-label={`테마·산업군 ${isCategoryFilterOpen ? "접기" : "펼치기"}`}', scanner_page)
        self.assertIn('aria-label={`세부 조건 추가 ${isConditionFilterOpen ? "접기" : "펼치기"}`}', scanner_page)

    def test_pattern_scan_reads_saved_index_and_embeds_status(self) -> None:
        scanner = (PUBLIC_WEB / "src/pages/public/ScannerPage.tsx").read_text(encoding="utf-8")
        controls = (PUBLIC_WEB / "src/features/chartPatterns/PatternControls.tsx").read_text(encoding="utf-8")
        hook = (PUBLIC_WEB / "src/features/chartPatterns/usePatternScan.ts").read_text(encoding="utf-8")
        self.assertNotIn("snapshotQuery.dataUpdatedAt", scanner)
        # Event/general-history queries also depend on this saved index. Their
        # loading/missing-data status must remain visible with the picker shut.
        self.assertIn("chartSelectionActive && !snapshotQuery.isLoading ? <PatternProgress scan={patternScan} /> : null", scanner)
        self.assertIn("usePublishedChartIndex(enabled)", hook)
        self.assertIn("refreshScanner?.()", hook)
        self.assertIn("snapshotQuery.refetch()", scanner)
        self.assertNotIn("patternScanStore", hook)
        self.assertNotIn("analyzeClassicPatterns", hook)
        index_hook = (PUBLIC_WEB / "src/features/chartPatterns/usePublishedChartIndex.ts").read_text(encoding="utf-8")
        self.assertIn("descriptor.sha256", index_hook)
        self.assertIn("staleTime: Infinity", index_hook)
        self.assertIn('className="pattern-progress"', controls)
        self.assertIn('role="status" aria-live="polite"', controls)
        self.assertIn('data-ready={scan.ready} data-running={scan.running}', controls)
        for state in ("scan.insufficient", "scan.invalid", "scan.errors", "scan.stale"):
            self.assertIn(state, controls)
        self.assertEqual(scanner.count("<PatternProgress "), 1)
        picker = controls[controls.index("export function PatternFilterPanel"):controls.index("export function PatternProgress")]
        self.assertNotIn("<PatternProgress", picker)

    def test_scanner_disclosures_stay_compact_without_hiding_active_filters(self) -> None:
        scanner = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        css = (PUBLIC_WEB / "src" / "styles" / "scannerFilters.css").read_text(encoding="utf-8")
        main = (PUBLIC_WEB / "src" / "main.tsx").read_text(encoding="utf-8")

        for state in ("Category", "Condition"):
            self.assertIn(f"[is{state}FilterOpen, setIs{state}FilterOpen] = useState(false)", scanner)
        chart = (PUBLIC_WEB / "src/features/chartPatterns/PatternControls.tsx").read_text(encoding="utf-8")
        self.assertIn("const [open, setOpen] = useState(false)", chart)
        self.assertIn('role="tablist" aria-label="차트 분석 범주"', chart)
        self.assertIn("onClick={() => setTab(value)}", chart)
        self.assertNotIn('className="scanner-advanced-panel scanner-chart-filter-panel"', scanner)
        self.assertIn("[showAllIndustries, setShowAllIndustries] = useState(false)", scanner)
        self.assertNotIn("setShowAllIndustries(true)", scanner)
        self.assertEqual(scanner.count('aria-label="적용된 검색 조건"'), 1)
        self.assertLess(scanner.index('className="scanner-selection-summary"'), scanner.index('open={isCategoryFilterOpen}'))
        self.assertIn('aria-label={`${chip.sourceLabel} · ${chip.label} 해제`}', scanner)
        self.assertIn("index < INDUSTRY_COLLAPSED_LIMIT || group.value === groupKey", scanner)
        self.assertIn('aria-expanded={showAllIndustries}', scanner)
        for forbidden in ("프리셋 저장", "현재 전략", "좋은 종목을 쉽게", "MY 전략", "이 조건으로 검색하기"):
            self.assertNotIn(forbidden, scanner)
        for token in (".public-shell .scanner-public-control-shell", "min-height: 44px", "@media (max-width: 720px)", "prefers-reduced-motion", ":focus-visible"):
            self.assertIn(token, css)
        self.assertGreater(main.index('"./styles/scannerFilters.css"'), main.index('"./styles/global.css"'))
        for tab in ("general", "events", "score"):
            self.assertIn(f'key: "{tab}"', scanner)
            self.assertIn(f'aria-labelledby="scanner-tab-{tab}"', scanner)
        self.assertIn('id={`scanner-tab-${tab.key}`}', scanner)
        self.assertIn('aria-controls={`scanner-${tab.key}-builder`}', scanner)
        self.assertIn('["ArrowLeft", "ArrowRight", "Home", "End"]', scanner)

    def test_scanner_removes_repeated_copy_without_removing_pattern_controls(self) -> None:
        scanner = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        patterns_root = PUBLIC_WEB / "src" / "features" / "chartPatterns"
        controls = (patterns_root / "PatternControls.tsx").read_text(encoding="utf-8")
        inspector = (patterns_root / "PatternInspector.tsx").read_text(encoding="utf-8")
        picker = controls.split("export function PatternFilterPanel", 1)[1].split("export function PatternProgress", 1)[0]
        for text in ("테마를 고르면", "하나의 산업군으로 좁힙니다", "scanner-category-help"):
            self.assertNotIn(text, scanner)
        for text in ("6개 기본 모양", "기존 조건과 함께 적용(AND)", "W · 삼각수렴 · 머리어깨", "pattern-experimental", "pattern-description", "<PatternHelp"):
            self.assertNotIn(text, picker)
        self.assertNotIn("pattern-experimental", inspector)
        for token in ("PATTERN_GROUPS.map", "<PatternSchematic", "패턴 분석 범위", "패턴 최근 확인", "패턴 진행 상태", "패턴 구조만 해제", "scanner-section-value"):
            self.assertIn(token, picker)
        for token in ("봉 수 부족", "불러오기 실패", "scan.resume", "patternStageLabel(match)"):
            self.assertIn(token, controls)
        self.assertNotIn("<PatternHelp", inspector)
        self.assertIn("SearchConditionControls", inspector)
        self.assertNotIn("PATTERN_GROUPS.map", inspector)
        full_chart = (PUBLIC_WEB / "src" / "pages" / "public" / "PublicStockFullChartView.tsx").read_text(encoding="utf-8")
        self.assertIn("observedPatternOverlay(match)", full_chart)

    def test_scanner_unifies_quick_choices_and_groups_themes_with_industries(self) -> None:
        scanner = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        css = (PUBLIC_WEB / "src" / "styles" / "scannerFilters.css").read_text(encoding="utf-8")
        browser_check = (ROOT / "scripts" / "verify_kstock_public_site_browser.py").read_text(encoding="utf-8")
        search = scanner[scanner.index('search={('):scanner.index('meta={(')]
        quick = scanner[scanner.index('<section className="scanner-representative-presets"'):scanner.index('mobileSort={mobileSortControls}')]
        category = scanner[scanner.index('className="scanner-advanced-panel scanner-category-filter-panel"'):scanner.index('<PatternFilterPanel')]
        self.assertIn('id="scanner-search-input"', search)
        self.assertNotIn('TOPIC_QUICK_SEARCHES.map', search)
        for token in ('id="scanner-theme-options"', 'hidden={categoryTab !== "theme"}', 'TOPIC_QUICK_SEARCHES.map', 'categorySummaryRef.current?.focus()', 'id="scanner-industry-panel"', 'hidden={categoryTab !== "industry"}', 'visibleIndustryButtons.map', 'role="tablist"', 'role="tabpanel"'):
            self.assertIn(token, category)
        for tab in ("theme", "industry"):
            self.assertIn(f'id="scanner-category-tab-{tab}"', category)
            self.assertIn(f'aria-labelledby="scanner-category-tab-{tab}"', category)
        self.assertIn('setQuery(topic.query)', category)
        self.assertIn('setGroupKey((current) => current === industry ? "" : industry)', category)
        self.assertIn('setCategoryTab("theme")', category)
        self.assertIn('setCategoryTab("industry")', category)
        self.assertIn('테마: ${selectedTheme.label}', category)
        self.assertIn('산업군: ${formatCategoryLabel(groupKey)}', category)
        self.assertIn('aria-label="빠른 조건"', quick)
        for token in ('CHART_FILTER_PRESETS.map', 'chartConditionOptions.map', 'applyChartPreset(preset)', 'applyQuickChartCondition(condition)', 'aria-pressed={active}', 'disabled={disabled}'):
            self.assertIn(token, quick)
        self.assertEqual(scanner.count('chartConditionOptions.map'), 1)
        self.assertEqual(scanner.count('TOPIC_QUICK_SEARCHES.map'), 1)
        for retired in ('scanner-tab-quick', 'scanner-quick-conditions', 'scanner-theme-filter-panel', 'scanner-theme-toggle', 'scanner-industry-filter-panel'):
            self.assertNotIn(retired, scanner)
        self.assertIn('const conditionFilterCount = metricConditionCount + scoreConditionCount + comparisonConditionCount + eventRules.length;', scanner)
        self.assertIn('useState<ConditionBuilderTab>(initialDrafts.tab)', scanner)
        for tab in ("general", "events", "score"):
            self.assertIn(f'id="scanner-{tab}-builder"', scanner)
            self.assertIn(f'aria-labelledby="scanner-tab-{tab}"', scanner)
        self.assertNotIn('id="scanner-comparison-builder"', scanner)
        self.assertIn('grid-template-columns: repeat(3, minmax(0, 1fr))', css)
        self.assertIn('.scanner-category-options[hidden]', css)
        self.assertIn('page.evaluate("window.location.href")', browser_check)
        self.assertIn('parse_qs(urlsplit(current_url()).query)', browser_check)

    def test_public_scanner_merges_quality_and_volatility_into_stability_column(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")

        for token in (
            'header: renderSortHeader("quality_score", "거래 품질")',
            'dataLabel: "거래 품질"',
            'function formatMetricParts(',
            'function qualityDetailRows(',
            'qualityScoreBreakdown(row, weights).items.map',
            '`${qualityRawValueLabel(item.key, item.rawValue)} → ${formatNumber(item.componentScore, 1)}점 × ${formatNumber(item.weight, 0)}% = ${formatNumber(item.contribution, 1)}점`',
            '<ScannerScoreDetail',
            '{ label: "14일 ATR(%)", value: row.atr, digits: 2 }',
            '{ label: "거래량", value: row.vol_ratio, digits: 2 }',
            'stabilityMetrics ? <span className="cell-subtle scanner-single-line">{stabilityMetrics}</span> : null',
            'label="거래 품질 구성"',
        ):
            self.assertIn(token, scanner_page)

        self.assertNotIn('header: "변동성"', scanner_page)
        self.assertNotIn('dataLabel: "변동성"', scanner_page)
        self.assertNotIn("formatNumber(row.atr, 2)", scanner_page)
        self.assertNotIn("formatNumber(row.vol_ratio, 2)", scanner_page)
        self.assertNotIn("함께 본 연구용 안정성 지표", scanner_page)
        self.assertNotIn("차트 유형은 최근 가격 흐름을 요약한", scanner_page)

    def test_public_scanner_restores_filter_labels_help_and_display_units(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        public_labels = (UI_SHARED / "utils" / "publicLabels.ts").read_text(encoding="utf-8")
        condition_definitions = (PUBLIC_WEB / "src" / "features" / "chartPatterns" / "searchConditionDefinitions.ts").read_text(encoding="utf-8")
        builders = (PUBLIC_WEB / "src" / "features" / "chartPatterns" / "SearchConditionBuilders.tsx").read_text(encoding="utf-8")

        for token in (
            "20거래일 최고 종가 근처",
            "단기 흐름 회복 후보",
            "5일·20일 평균 거래량 비율 ≥ 1.5배",
            "40일 박스 상단 근처",
            "종합 비교점수",
            "120일 평균가격",
            "20거래일 최고 종가 대비 조정폭",
            '">=": "이상"',
            "기준값 (${config.unit})",
        ):
            self.assertIn(token, scanner_page + "\n" + public_labels + "\n" + condition_definitions + "\n" + builders)

        # The new shared controls store the documented display units directly.
        # Incomplete input must stay incomplete, never become a zero threshold.
        self.assertIn('step={config.inputStep}', builders)
        self.assertIn('Number.isFinite(value.value) ? value.value : ""', builders)
        self.assertIn('e.target.value === "" ? NaN : Number(e.target.value)', builders)
        self.assertIn('e.target.value === "" ? undefined : Number(e.target.value)', builders)
        self.assertIn('invalid={invalidThreshold(value)}', builders)
        self.assertNotIn('Number(event.target.value || 0)', scanner_page + "\n" + builders)

    def test_public_scanner_mobile_uses_tappable_numeric_score_detail(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        scanner_table = (UI_SHARED / "components" / "ScannerResultsTable.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        self.assertIn("<summary>점수 상세</summary>", scanner_table)
        self.assertIn('title={`비교점수 ${formatNumber(finalScore, 1)}`}', scanner_page)
        self.assertIn('title={`거래 품질 ${formatNumber(qualityScore, 1)}`}', scanner_page)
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
        lead_lag_workspace = (UI_SHARED / "components" / "DailyLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        public_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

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
        self.assertIn("관계점수", lead_lag_workspace)
        self.assertIn("daily-lead-lag-table", lead_lag_workspace)
        for removed_label in ("대표 후보", "장기 리서치", "갱신 기준 7일", "연구용 · 주문 없음"):
            self.assertNotIn(removed_label, signal_strip + longterm_workspace + anomaly_workspace)
        self.assertNotIn("StatusBadge", signal_strip)
        self.assertNotIn("StatusBadge", longterm_workspace)
        self.assertNotIn("shared-summary-strip", signal_strip + longterm_workspace)

        self.assertIn(".shared-info-rail", public_css)
        self.assertIn(".workspace-context-stamp", public_css)
        self.assertIn(".scanner-result-meta", public_css)
        self.assertNotIn(".anomaly-hub-meta-rail", public_css)
        self.assertFalse((PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").exists())

    def test_public_search_uses_control_shell_and_settings_have_one_global_owner(self) -> None:
        shell = (UI_SHARED / "components" / "PublicControlShell.tsx").read_text(encoding="utf-8")
        scanner = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        rs_page = (PUBLIC_WEB / "src" / "pages" / "public" / "RsLeaderboardPage.tsx").read_text(encoding="utf-8")
        anomaly_page = (PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx").read_text(encoding="utf-8")
        rs_workspace = (UI_SHARED / "components" / "DailyLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        anomaly_workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        public_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")

        for token in ("public-control-shell", "public-control-header", "public-control-notices"):
            self.assertIn(token, shell)
        self.assertNotIn("settings", shell)
        self.assertIn("PublicControlShell", scanner)
        self.assertIn('className="scanner-public-control-shell"', scanner)
        self.assertIn("anomaly-public-control-shell", anomaly_workspace)
        self.assertIn("<DailyLeadLagWorkspace", rs_page)
        self.assertIn("publicControls", anomaly_page)
        self.assertIn('aria-label="선행·후행 검색"', rs_workspace)
        self.assertIn("검색 조건에 맞는 종목이 없습니다.", rs_workspace)
        self.assertNotIn("const anomalyCollectionNotes", anomaly_workspace)
        self.assertNotIn("notices={anomalyCollectionNotes}", anomaly_workspace)
        for token in (".public-control-shell", ".public-control-header", ".public-control-notices"):
            self.assertIn(token, public_css)
        self.assertNotIn(".public-control-settings", public_css)
        self.assertEqual(layout.count("<PublicParameterSettings"), 1)
        self.assertNotIn("PublicParameterSettings", rs_workspace)
        self.assertNotIn("settings={", rs_workspace)
        self.assertNotIn("settings={", anomaly_workspace)

    def test_public_policy_copy_and_adsense_recheck_contract(self) -> None:
        about_page = (PUBLIC_WEB / "src" / "pages" / "public" / "AboutPage.tsx").read_text(encoding="utf-8")
        privacy_page = (PUBLIC_WEB / "src" / "pages" / "public" / "PrivacyPage.tsx").read_text(encoding="utf-8")
        index_html = (PUBLIC_WEB / "index.html").read_text(encoding="utf-8")
        verifier = (PUBLIC_WEB / "scripts" / "verify-adsense-readiness.mjs").read_text(encoding="utf-8")

        for token in ("범위", "72시간", "7일", "결측", "점수"):
            self.assertIn(token, about_page)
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
            "<PublicPagination",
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
            "riskScoreAvailableCount === 0",
            'if (penalty === null) return "미적용";',
            "ObservationList",
            "anomaly-mobile-list",
            "<PublicPagination",
            "penaltyLabel(penalty, normalizedMaxPenalty)",
        ):
            self.assertIn(token, anomaly_workspace)
        self.assertNotIn("anomaly-toolbar-meta", anomaly_workspace)
        self.assertNotIn("자료 상태:", anomaly_workspace)

    def test_public_scanner_recomputes_and_separates_anomaly_penalty(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")

        for token in (
            "effectivePublicScore",
            "anomalyPenaltyByCode",
            "score.anomalyPenalty",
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
        rs = (UI_SHARED / "components" / "DailyLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        anomaly = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")

        for token in (
            'title="후보 종합점수"',
            'title="품질 세부 기준"',
            '["lead_lag", "선행·후행"',
            '["chart_type", "차트 유형"',
            '["trend_structure", "추세·가격 위치"',
            'title="차트 유형 점수표"',
            'title="공매도·대차 감점"',
            'label="1. 거래량 기간"',
            'label="2. 공매도 근거"',
            'label="3. 최종 위험점수"',
            'label="공개 비교 최대 감점"',
            "이 브라우저에서 바꾼 값은 공개 비교점수에만 적용됩니다.",
        ):
            self.assertIn(token, settings)
        self.assertNotIn("public-parameter-scope-marks", settings)
        self.assertNotIn("public-parameter-scope-mark", settings)
        for content, tokens in (
            (rs, ("!compatibleRows.length", "row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION", "선행·후행 관계 자료를 준비 중입니다")),
            (anomaly, ("추천 감점", 'if (penalty === null) return "미적용";', "riskScoreAvailableCount")),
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

        for token in ("fetchPublicDataManifest", "latestPublicDataTimestamp", "최근 자료", "brand-recent-data"):
            self.assertIn(token, layout)
        self.assertIn("data_as_of", metadata)
        self.assertIn(".brand-recent-data", stylesheet)
        self.assertNotIn("collected_at", anomaly)
        self.assertNotIn("수집시각", anomaly)

    def test_public_data_tables_expose_help_and_resizable_columns(self) -> None:
        resizable = (UI_SHARED / "components" / "ResizableTableHeader.tsx").read_text(encoding="utf-8")
        scanner_table = (UI_SHARED / "components" / "ScannerResultsTable.tsx").read_text(encoding="utf-8")
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        daily_lead_lag = (UI_SHARED / "components" / "DailyLeadLagWorkspace.tsx").read_text(encoding="utf-8")
        industries = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        longterm_stocks = (UI_SHARED / "components" / "LongTermStockWorkspace.tsx").read_text(encoding="utf-8")
        stock_industry = (UI_SHARED / "components" / "StockIndustryPerformance.tsx").read_text(encoding="utf-8")
        anomaly = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "useResizableTableColumns",
            "ResizableTableHeader",
            "resizable-table-header-help",
            "resizable-table-column-handle",
            "showHelpIndicator = false",
            "ArrowLeft",
            "ArrowRight",
            "onDoubleClick={onResetWidth}",
        ):
            self.assertIn(token, resizable)

        for source in (scanner_table, daily_lead_lag, industries, anomaly):
            self.assertIn("is-resizable-data-table", source)
            self.assertIn("ResizableTableHeader", source)

        self.assertIn("enableColumnResize", scanner_page)
        self.assertIn("ResizableGridHeader", longterm_stocks)
        self.assertIn("is-resizable-grid", longterm_stocks)
        self.assertIn("ResizableGridHeader", stock_industry)
        self.assertIn("is-resizable-grid", stock_industry)
        self.assertIn("showHelpIndicator", stock_industry)
        self.assertNotIn('className="anomaly-mobile-score-help"', anomaly)
        for token in (
            "당일 공매도 5,000주",
            "공매도 거래대금 2억원",
            "5거래일 전 100만주",
            "최종 위험점수가 37점",
            "최근 5거래일의 일별 공매도 비중 합계 ÷ 5",
            "최근 20거래일의 일별 공매도 비중 합계 ÷ 20",
            "계산식",
        ):
            self.assertIn(token, anomaly)
        for token in (
            "업종조정 수익률 = 종목 일별 수익률 - 같은 업종의 일별 중간 수익률",
            "동률이면 더 짧은 시차",
            "선행점수 = 현재 강도 × 50% + 과거 선행관계 × 50%",
            "후행점수 = 과거 관계 × 70% + 현재 반응 × 30%",
            "관계점수 = 유효한 선행점수와 후행점수 중 큰 값",
        ):
            self.assertIn(token, daily_lead_lag)
        for token in (
            ".is-resizable-data-table",
            ".resizable-table-header",
            ".resizable-table-column-handle",
            ".is-resizable-grid .longterm-ranking-row",
            ".table-sort-button > span + span",
        ):
            self.assertIn(token, global_css)
        self.assertNotIn(".table-sort-button > span:last-child", global_css)

    def test_public_info_help_opens_on_click_with_stock_risk_examples(self) -> None:
        hint_source = (UI_SHARED / "components" / "PublicInfoHint.tsx").read_text(encoding="utf-8")
        stock_source = (PUBLIC_WEB / "src" / "pages" / "public" / "PublicStockFullChartView.tsx").read_text(encoding="utf-8")
        stylesheet = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        self.assertIn("onClick={handleClick}", hint_source)
        self.assertIn("if (!pinned) hide();", hint_source)
        self.assertIn("closeOnOutsidePointer", hint_source)
        self.assertIn("tooltipRef.current?.contains(target)", hint_source)
        self.assertIn('tabIndex={pinned ? 0 : undefined}', hint_source)
        self.assertIn("stock-full-chart-help-mark", stock_source)
        self.assertIn('type="button"', stock_source)
        self.assertIn(".public-info-tooltip.is-pinned", stylesheet)
        self.assertIn("pointer-events: auto", stylesheet)
        self.assertIn("z-index: 1200", stylesheet)
        self.assertIn("5,000÷10,000×100 = 50%", stock_source)
        self.assertIn("200÷20 = 10%", stock_source)
        self.assertIn("(120-100)÷100×100 = +20%", stock_source)
        self.assertIn("실제 공매도 잔고가 아니며", stock_source)


if __name__ == "__main__":
    unittest.main()
