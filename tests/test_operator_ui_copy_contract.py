from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AUTOTRADE_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "operator" / "AutoTradePage.tsx"
AUTOTRADE_LONGTERM_PANEL = ROOT / "KIWOMWEB" / "src" / "pages" / "operator" / "LongTermEnginePanel.tsx"
SIDENAV = ROOT / "KIWOMWEB" / "src" / "components" / "layout" / "SideNav.tsx"
LONGTERM_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "public-safe" / "LongTermPage.tsx"
LONGTERM_INDUSTRY_EXPLORER = ROOT / "ui-shared" / "components" / "LongTermIndustryExplorer.tsx"
SCAN_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "public-safe" / "ScanPage.tsx"
TOP_STATUS = ROOT / "KIWOMWEB" / "src" / "components" / "layout" / "TopStatusBar.tsx"
AUTOTRADE_OPERATOR_SUMMARY = ROOT / "KIWOMWEB" / "src" / "utils" / "autotradeOperatorSummary.ts"
AUTOTRADE_SCAN_STATUS = ROOT / "KIWOMWEB" / "src" / "utils" / "autotradeScanStatus.ts"
AUTOTRADE_TYPES = ROOT / "KIWOMWEB" / "src" / "types" / "autotrade.ts"
GATEWAY_API = ROOT / "KIWOMWEB" / "src" / "api" / "gatewayApi.ts"
API_SERVER = ROOT / "platform" / "api" / "api_server.py"
WEB_SHELL_SERVICE = ROOT / "platform" / "api" / "web_shell_service.py"
AUTOTRADE_SCORE_BASIS_HARNESS = (
    ROOT / "scripts" / "verify_autotrade_score_basis_harness.py"
)
APP_LAYOUT = ROOT / "KIWOMWEB" / "src" / "app" / "AppLayout.tsx"
GLOBAL_CSS = ROOT / "KIWOMWEB" / "src" / "styles" / "global.css"
LONGTERM_WORKSPACE = ROOT / "ui-shared" / "components" / "LongTermStockWorkspace.tsx"


class OperatorUiCopyContractTests(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_autotrade_connection_fallback_uses_kiwoom_not_api(self) -> None:
        for path in (TOP_STATUS, AUTOTRADE_PAGE, AUTOTRADE_OPERATOR_SUMMARY):
            content = self.read(path)
            self.assertNotIn("API 연결 확인", content)
            self.assertIn("키움 연결 확인", content)

    def test_autotrade_exposes_real_only_engine_and_triage_tabs(self) -> None:
        content = self.read(AUTOTRADE_PAGE)
        sidenav = self.read(SIDENAV)
        top_status = self.read(TOP_STATUS)
        operator_summary = self.read(AUTOTRADE_OPERATOR_SUMMARY)
        combined = content + sidenav + top_status + operator_summary

        for token in (
            '"buyReview"',
            '"blocked"',
            'useState<AutoTradeTab>("buyReview")',
            "contextBrakeVisualOn",
            'const [contextBrakePending, setContextBrakePending] = useState(false);',
            'const [pendingContextBrakeEnabled, setPendingContextBrakeEnabled] = useState<boolean | null>(null);',
            "checked={contextBrakeChecked}",
            "commandUtilityRefreshDetail",
            'to: "/autotrade"',
        ):
            self.assertIn(token, combined)

        self.assertNotIn('setActionBusy("ctx")', content)
        self.assertNotIn('engineActive && mode === "real" && contextBrakeEnabled', content)

    def test_autotrade_external_gateway_uses_gateway_open_cta(self) -> None:
        content = self.read(AUTOTRADE_PAGE)
        for token in (
            "const openGatewaySessionConsole = () => {",
            'const disconnectedConnectAction = externalGatewayMode ? openGatewaySessionConsole : () => runAccountAction("connect");',
            'const disconnectedPrepareAction = externalGatewayMode ? openGatewaySessionConsole : () => runAccountAction("prepare");',
            'title={connectionMatrixActionLabel}',
            'onClick={disconnectedPrepareAction}',
            'className="autotrade-section-meta-panel autotrade-command-utility-panel"',
        ):
            self.assertIn(token, content)

        self.assertNotIn("readinessBannerUsesStatusRefresh", content)

    def test_longterm_uses_shared_public_safe_workspace_only(self) -> None:
        page = self.read(LONGTERM_PAGE)
        workspace = self.read(LONGTERM_WORKSPACE)
        explorer = self.read(LONGTERM_INDUSTRY_EXPLORER)

        for token in (
            "<LongTermStockWorkspace",
            "candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}",
            "selectedIndustry={requestedIndustry || null}",
            'queryKey: ["local", "longterm", "summary"]',
            'queryKey: ["local", "longterm", "taxonomy"]',
        ):
            self.assertIn(token, page)

        for token in (
            "longterm-stock-workspace",
            "selectedIndustry",
        ):
            self.assertIn(token, workspace)

        self.assertIn("industry-turnaround-summary", explorer)

        for forbidden in (
            "pages/longterm",
            "LongTermSharedUi",
            "CandidateTab",
            "LongTermResearchTabs",
            "LongTermReviewPanels",
        ):
            self.assertNotIn(forbidden, page)

    def test_scan_reduces_internal_copy_and_raw_group_key_surface(self) -> None:
        content = self.read(SCAN_PAGE)
        self.assertNotIn('eyebrow="Signal Workbench"', content)
        self.assertNotIn('{row.group_key || row.group || "--"}', content)
        self.assertIn("openHelpContextMenu", content)
        self.assertIn("ScannerResultsTable", content)
        self.assertNotIn("ScannerPublicOverview", content)
        self.assertNotIn("compareRule", content)

    def test_autotrade_scan_status_separates_cache_due_from_real_stale(self) -> None:
        page = self.read(AUTOTRADE_PAGE)
        scan_status = self.read(AUTOTRADE_SCAN_STATUS)

        self.assertIn(
            'const usesStartReferenceSnapshot = state.start_reference_snapshot_ready === true;',
            scan_status,
        )
        self.assertIn(
            'const candidateSnapshotStale = Boolean(',
            scan_status,
        )
        self.assertIn(
            'const usesReferenceSnapshot =',
            scan_status,
        )
        self.assertIn('label: "기준 스냅샷"', scan_status)
        self.assertIn('const scanStatusMeta = getAutoTradeScanStatusMeta(currentState, { inProgress: scanRefreshInProgress });', page)
        self.assertNotIn(
            'const candidateSnapshotStale = Boolean(currentState.snapshot_refresh_due || currentState.real_scan_fresh === false || !currentState.snapshot_scanned_at);',
            page,
        )

    def test_autotrade_premarket_parameters_are_automatic_except_anomaly_penalty(self) -> None:
        page = self.read(AUTOTRADE_PAGE)
        types = self.read(AUTOTRADE_TYPES)
        harness = self.read(AUTOTRADE_SCORE_BASIS_HARNESS)

        for token in (
            "<small>선택 프로필</small>",
            "<small>주간 탐색·장전 적용</small>",
            "자동 검증 미통과 · 안전 기본값 적용",
            "자동 승격 상태 미제공 · 안전 기준 유지",
            "premarketFallbackReasonText",
            "최대 감점 저장",
            "장세 강도와 계좌자산에 따라 자동 설정되는 집행 상한입니다.",
            "목표치 강제 매수·강제 매도 없음",
            'status === "ready") return "장전 자동 설정 완료"',
            'status === "automatic_preview") return "장전 자동 설정 미리보기"',
            'source: options?.applyAnomalyDraft ? "autotrade_anomaly_penalty" : "autotrade_start_panel"',
            "updateAnomalyRiskWeight",
            "stopAutoTrade",
            "liveStartConfirmed",
            "contextBrakeChecked",
            "runGatewayLiveOrdersUpdate",
        ):
            self.assertIn(token, page)

        for token in (
            "profile_id?: string | null;",
            "requested?: AutoTradePremarketParameterSelection | null;",
            "effective?: AutoTradePremarketParameterSelection | null;",
            "fallback_used?: boolean;",
            "fallback_reasons?: string[];",
            "atomic_application?: AutoTradePremarketAtomicApplication | null;",
            "promotion_eligible?: boolean;",
        ):
            self.assertIn(token, types)

        for token in (
            '"anomaly_max_penalty_input_count"',
            "input_count == 1",
            'has_text="최대 감점 저장"',
            '"선택 프로필" in body_text',
            '"주간 탐색·장전 적용" in body_text',
            '"공매도·대차 통합 위험점수" in body_text',
            'inputs.nth(0).fill("11")',
            'inputs.nth(0).fill("8")',
        ):
            self.assertIn(token, harness)

        for forbidden in (
            "candidateScoreWeights",
            "updateCandidateScoreWeight",
            "resetCandidateScoreWeights",
            'aria-label="추천 가중치"',
            "미적용 변경 있음",
            "가중치 적용해 후보 갱신",
            "섀도 전용, 실매매 미적용",
            'status === "shadow_preview"',
        ):
            self.assertNotIn(forbidden, page)


    def test_autotrade_runtime_profile_status_uses_current_profile_truth(self) -> None:
        page = self.read(AUTOTRADE_PAGE)
        types = self.read(AUTOTRADE_TYPES)

        for token in (
            'status === "runtime_profile_applied"',
            '"런타임 프로필 적용 완료"',
            "premarketParameterPolicy?.parameter_application?.parameter_profile_applied",
            '"auto_validated_applied"',
            '"recent_window_best_applied"',
            '"자동 검증 프로필 적용"',
            '"안전 기본값 프로필 적용"',
            '"성과 지표는 장전 검증 보고서 기준"',
            "displayedOptimizationWeights",
            "runtimeProfileReference",
            '"자동 검증 통과 · 단기·장기 점수·진입 프로필 적용"',
            "주간 탐색: 점수·진입 기준 · 매일 조정: 장세·계좌 한도 · 배분곡선·ramp: 검증 기본값",
        ):
            self.assertIn(token, page)

        for token in (
            "parameter_application?: AutoTradePremarketParameterApplication | null;",
            "runtime_parameter_profile_status?: string | null;",
            "runtime_parameter_profile_fingerprint?: string | null;",
            "profile_fingerprint?: string | null;",
            "all_runtime_parameters_present?: boolean;",
            "partial_lane_profile_allowed?: boolean;",
        ):
            self.assertIn(token, types)

        runtime_branch = page[
            page.index("const automaticPromotionStatusText = runtimeProfileApplied"):
            page.index(": weightOptimizationResult?.promotion_eligible === true")
        ]
        self.assertNotIn("자동 승격 상태 미제공", runtime_branch)


    def test_autotrade_exposes_gateway_live_order_arming_ui(self) -> None:
        page = self.read(AUTOTRADE_PAGE)
        gateway_api = self.read(GATEWAY_API)

        for token in (
            '"/api/gateway/status"',
            '"/api/gateway/live-orders/configure"',
            "runGatewayLiveOrdersUpdate",
            "실주문 활성화",
            "실주문 비활성화",
            "주문 전송",
            "엔진 중지 후 활성화",
            "엔진 중지 후 비활성화",
            "실거래 주문 전송 가능 · 변경은 엔진 중지 후 가능합니다.",
        ):
            self.assertIn(token, gateway_api + page)

    def test_autotrade_candidates_api_uses_live_price_runtime_path(self) -> None:
        content = self.read(API_SERVER)
        self.assertIn(
            "rows = _get_web_shell_service().list_autotrade_candidates(limit=limit, allow_live_prices=True)",
            content,
        )

    def test_autotrade_summary_uses_live_price_runtime_path(self) -> None:
        content = self.read(WEB_SHELL_SERVICE)
        self.assertIn("allow_live_prices=True,", content)

    def test_autotrade_candidate_board_uses_engine_aligned_labels_and_source_badges(self) -> None:
        content = self.read(AUTOTRADE_PAGE)

        for token in (
            'candidatePriceSourceLabel(',
            'candidatePriceSourceTone(',
            'candidateGroupLiveLabel(',
            'candidateGroupExposureSummary(',
            '"엔진 통과"',
            '"감시"',
            '"차단"',
            '"가격"',
            '"LIVE"',
            '"SNAPSHOT"',
            '"그룹 붕괴"',
            '"그룹 약화"',
            '"그룹 강화"',
            '"그룹 급등"',
            '운영 외부',
        ):
            self.assertIn(token, content)

        for token in (
            "<h3>후보</h3>",
            "<h3>기록</h3>",
            "<h3>실거래</h3>",
        ):
            self.assertIn(token, content)

        self.assertNotIn(">엔진 후보 보드<", content)
        self.assertNotIn(">보유·주문 기록<", content)
        self.assertNotIn(">실거래 엔진<", content)

    def test_autotrade_hero_summary_uses_public_hero_stats_markup_without_ui_shared_runtime(self) -> None:
        content = self.read(AUTOTRADE_PAGE)
        layout = self.read(APP_LAYOUT)

        self.assertIn("const operatorHeroPrimaryCards = operatorHeroCards.slice(0, 4);", content)
        self.assertIn("const operatorHeadlineSummary = [", content)
        self.assertIn('className={`autotrade-hero-stat is-${item.tone}`}', content)
        self.assertIn('<section className="hero-stats autotrade-hero-stats"', content)
        self.assertIn('className="scan-headline-summary autotrade-headline-summary"', content)
        self.assertIn('import { ScannerResultsTable } from "@shared/components/ScannerResultsTable";', content)
        self.assertIn("<ScannerResultsTable", content)
        self.assertIn("signal_state: candidateSignalState(row)", content)
        self.assertIn("showCodeColumn={false}", content)
        self.assertNotIn("ui-shared", content)
        self.assertNotIn("MetricCard", content)
        self.assertNotIn('<table className="data-table insight-table autotrade-table autotrade-table-dense autotrade-candidate-table">', content)
        self.assertIn("공개 웹 쉘 기반 · 자동매매 전용 화면", layout)
        self.assertIn("공개 웹 쉘과 같은 바깥 구조를 쓰되 계좌, 주문, Gateway 상태와 실행 제어는 이 화면에만 둡니다.", layout)

    def test_autotrade_embeds_separate_longterm_engine_lane(self) -> None:
        page = self.read(AUTOTRADE_PAGE)
        longterm_panel = self.read(AUTOTRADE_LONGTERM_PANEL)

        for token in (
            'import { fetchLongTermBoard } from "../../api/longtermApi";',
            "fetchLongTermEngineState",
            "startLongTermEngine",
            "runLongTermCloseCycle",
            "runLongTermNextSessionOrders",
            "LongTermEnginePanel",
            'queryKey: ["autotrade", "longterm", "board"]',
            'queryKey: ["autotrade", "longterm", "engine"]',
            "autotrade-shared-status-strip",
            "operatorPolicyLine",
            "<h3>단기 엔진</h3>",
            "<h3>장기 엔진</h3>",
            "동일 계좌 사용 · 버킷 분리 · 포지션 공유 금지",
            "종가 재평가형",
            "장기 시작",
            "장기 중지",
            "종가 재평가 실행",
            "다음 세션 주문 실행",
            "장기 리밸런싱 대상",
            "종가 재평가 변화",
        ):
            self.assertIn(token, page + longterm_panel)


    def test_local_layout_uses_public_shell_tokens_and_autotrade_adopts_public_workspace_panel(self) -> None:
        layout = self.read(APP_LAYOUT)
        sidenav = self.read(SIDENAV)
        page = self.read(AUTOTRADE_PAGE)

        for token in (
            "public-shell",
            "public-header",
            "public-body",
            "public-content",
            "public-footer",
        ):
            self.assertIn(token, layout)

        for token in (
            "public-side-rail",
            "brand-mark",
        ):
            self.assertIn(token, sidenav)

        for token in (
            '<Panel',
            'title="자동매매"',
            'import { WorkspaceSection } from "@shared/components/WorkspaceSection";',
            'import { WorkspaceMetaPanel } from "@shared/components/WorkspaceMetaPanel";',
            'import { WorkspaceSectionHeader } from "@shared/components/WorkspaceSectionHeader";',
            'import { WorkspaceTabBar } from "@shared/components/WorkspaceTabBar";',
            'className="page-main page-main-wide detail-workspace workspace-shell-console autotrade-shell-panel"',
            'className="hero-stats autotrade-hero-stats"',
        ):
            self.assertIn(token, page)

        self.assertNotIn("autotrade-workspace", page)
        self.assertNotIn('className="page-intro page-intro-autotrade"', page)
        self.assertNotIn('eyebrow="자동매매"', page)
        self.assertNotIn("autotrade-shell-actions", page)

    def test_autotrade_inner_shell_uses_open_band_layout_tokens(self) -> None:
        css = self.read(GLOBAL_CSS)
        page = self.read(AUTOTRADE_PAGE)

        for token in (
            ".autotrade-command-surface",
            ".autotrade-command-layout",
            ".autotrade-command-status-strip",
            ".autotrade-command-grid",
            ".autotrade-command-utility-panel",
            ".autotrade-command-utility-row",
            ".autotrade-command-utility-actions",
            ".autotrade-engine-command-copy",
            ".autotrade-command-engine-panel",
            ".autotrade-shell-panel {",
            ".autotrade-shell-body {",
            ".autotrade-operator-shell {",
            ".autotrade-section-shell {",
            ".autotrade-open-section.toolbar-block {",
            ".autotrade-headline-summary",
            ".autotrade-section-head {",
            ".autotrade-section-copy {",
            ".autotrade-section-tabs {",
            ".autotrade-candidate-stale-action",
            ".autotrade-stale-panel",
            ".autotrade-stale-panel-copy",
            ".autotrade-stale-panel-actions",
            ".autotrade-stale-panel-summary",
            ".autotrade-section-meta-panel",
            ".autotrade-section-meta-line",
            ".autotrade-section-meta-support",
            ".autotrade-empty-shell",
            ".autotrade-subsection-stack",
            ".autotrade-subsection",
            ".autotrade-subsection-head",
            ".autotrade-subsection-copy",
            ".autotrade-subsection-copy-inline",
            ".autotrade-subsection-support",
            ".autotrade-engine-table",
            ".autotrade-engine-table-actions",
            ".autotrade-engine-detail-table",
            ".autotrade-control-item-action",
            ".autotrade-maintenance-row",
        ):
            self.assertIn(token, css)

        for token in (
            'className="page-main page-main-wide detail-workspace workspace-shell-console autotrade-shell-panel"',
            'className="workspace-content-console autotrade-shell-body"',
            '<WorkspaceSection',
            'variant="strong"',
            'className="autotrade-section-shell autotrade-command-surface"',
            'className={`autotrade-open-section autotrade-data-pane autotrade-section-shell autotrade-section-shell-main autotrade-data-pane-wide autotrade-data-pane-balanced${',
            'className="autotrade-open-section autotrade-section-shell autotrade-side-ledger has-section-tabs"',
            'className="autotrade-open-section autotrade-section-shell autotrade-side-engine autotrade-runtime-lane"',
            'className="autotrade-command-layout"',
            'className="autotrade-command-status-strip"',
            'className="autotrade-command-grid"',
            'className="autotrade-section-meta-panel autotrade-command-utility-panel"',
            'className="autotrade-section-meta-panel autotrade-command-engine-panel"',
            'className="autotrade-command-utility-actions"',
            'className="autotrade-engine-command-copy"',
            'className="autotrade-section-head"',
            'copyClassName="autotrade-section-copy"',
            'className="autotrade-section-meta-panel autotrade-stale-panel"',
            'className="autotrade-section-meta-panel"',
            'className="autotrade-stale-panel-summary"',
            'className="autotrade-section-meta-support"',
            'className="autotrade-empty-shell"',
            'className="autotrade-subsection-stack"',
            'className="autotrade-subsection is-primary"',
            'className="autotrade-subsection-head"',
            'copyClassName="autotrade-subsection-copy autotrade-subsection-copy-inline"',
            'className="autotrade-subsection-support is-danger"',
            "showMobileList={false}",
            'className="table-shell autotrade-table-shell autotrade-read-table-shell autotrade-engine-table-shell"',
            'className="data-table autotrade-engine-table"',
            'className="data-table autotrade-engine-table autotrade-engine-table-actions"',
            'className="data-table autotrade-engine-table autotrade-engine-detail-table"',
            "<WorkspaceMetaPanel",
            "<WorkspaceSection",
            "<WorkspaceSectionHeader",
            "<WorkspaceTabBar",
            "const maintenanceHeadingMeta = [",
            "const blockerHeadingMeta = showStartConclusionSummary",
            "const showDetailSafetyPanel =",
            "const realTradeSectionMeta = [",
        ):
            self.assertIn(token, page)

        self.assertIn("grid-template-columns: 1fr;", css)
        self.assertIn("border-width: 0 0 2px;", css)
        self.assertIn(".autotrade-shell-panel .autotrade-section-shell.toolbar-block {", css)
        self.assertIn(".autotrade-shell-panel .autotrade-section-shell.autotrade-command-surface.toolbar-block {", css)
        self.assertIn(
            ".autotrade-shell-panel .autotrade-section-shell.autotrade-command-surface.toolbar-block {\n"
            "  padding: 12px 14px 14px;\n"
            "  border: 1px solid var(--line);\n"
            "  border-radius: 8px;\n"
            "  background: var(--surface);\n"
            "  box-shadow: none;",
            css,
        )
        self.assertIn(".autotrade-shell-panel .autotrade-open-section.toolbar-block {", css)
        self.assertIn(
            ".autotrade-shell-panel .autotrade-open-section.toolbar-block {\n"
            "  padding: 12px 0 0;\n"
            "  border: 0;\n"
            "  border-top: 1px solid var(--line);\n"
            "  border-radius: 0;\n"
            "  background: transparent;\n"
            "  box-shadow: none;",
            css,
        )
        self.assertIn("grid-template-columns: minmax(0, 0.92fr) minmax(0, 1.08fr);", css)
        self.assertIn("padding-left: 1rem;", css)
        self.assertIn("border-left: 1px solid rgba(104, 124, 148, 0.12);", css)
        self.assertIn("max-height: none;", css)
        self.assertIn("padding: 0.56rem 0.58rem;", css)
        self.assertIn("padding: 14px 16px 16px;", css)
        self.assertNotIn(".autotrade-shell-panel .autotrade-data-pane.autotrade-open-section.toolbar-block,", css)
        self.assertNotIn(".autotrade-shell-panel .autotrade-side-ledger.autotrade-open-section.toolbar-block,", css)
        self.assertNotIn(".autotrade-shell-panel .autotrade-side-engine.autotrade-open-section.toolbar-block {", css)
        self.assertNotIn(".autotrade-shell-panel .autotrade-section-shell:not(.toolbar-block) {", css)
        self.assertNotIn("max-height: 280px;", css)
        self.assertNotIn(".autotrade-page-shell {", css)
        self.assertNotIn(".page-intro-autotrade {", css)
        self.assertNotIn(".autotrade-candidate-detail-grid", css)
        self.assertNotIn(".autotrade-candidate-disclosure", css)
        self.assertNotIn(".autotrade-detail-disclosure", css)
        self.assertNotIn(".autotrade-command-band-grid", css)
        self.assertNotIn(".autotrade-command-band", css)
        self.assertNotIn(".autotrade-command-utility-strip", css)
        self.assertNotIn(".autotrade-engine-command-zone", css)
        self.assertNotIn(".autotrade-engine-band-grid", css)
        self.assertNotIn(".autotrade-engine-block", css)
        self.assertNotIn(".autotrade-engine-block-head", css)
        self.assertNotIn(".autotrade-engine-block-copy", css)
        self.assertNotIn(".autotrade-engine-subband-head", css)
        self.assertNotIn(".autotrade-control-maintenance", css)
        self.assertNotIn(".autotrade-candidate-stale-actions", css)
        self.assertNotIn(".autotrade-control-matrix {", css)
        self.assertNotIn(".autotrade-console-actions {", css)
        self.assertNotIn(".autotrade-control-alert", css)
        self.assertNotIn(".autotrade-number-list-compact", css)
        self.assertNotIn(".autotrade-number-item", css)
        self.assertNotIn(".autotrade-side-login-secondary", css)
        self.assertNotIn(".autotrade-engine-block-meta", css)
        self.assertNotIn(".autotrade-engine-block-status", css)
        self.assertNotIn(".autotrade-engine-note-stack", css)
        self.assertNotIn(".autotrade-engine-inline-note", css)
        self.assertNotIn(".autotrade-detail-summary", css)
        self.assertNotIn(".autotrade-readonly-action", css)
        self.assertNotIn(".autotrade-resizable-pane", css)
        self.assertNotIn(".autotrade-pane-resize-handle", css)
        self.assertNotIn(".autotrade-inline-scan-note", css)
        self.assertNotIn(".autotrade-note-separator", css)
        self.assertNotIn(".panel-card.autotrade-workspace", css)
        self.assertNotIn(".autotrade-workspace .tab-button", css)
        self.assertNotIn("autotrade-workspace", css)
        self.assertNotIn("kiwoom.autotrade.candidatePaneHeight", page)
        self.assertNotIn("kiwoom.autotrade.ledgerPaneHeight", page)
        self.assertNotIn("autotrade-candidate-disclosure", page)
        self.assertNotIn("autotrade-candidate-stale-actions", page)
        self.assertNotIn("autotrade-detail-disclosure", page)
        self.assertNotIn("autotrade-control-maintenance", page)
        self.assertNotIn("autotrade-console-actions", page)
        self.assertNotIn("autotrade-control-alert", page)
        self.assertNotIn("autotrade-number-list-compact", page)
        self.assertNotIn("autotrade-number-item", page)
        self.assertNotIn("autotrade-side-login-secondary", page)
        self.assertNotIn("autotrade-engine-block-meta", page)
        self.assertNotIn("autotrade-engine-block-status", page)
        self.assertNotIn("autotrade-engine-note-stack", page)
        self.assertNotIn("autotrade-engine-inline-note", page)
        self.assertNotIn("autotrade-detail-summary", page)
        self.assertNotIn("autotrade-account-drawer-full", page)
        self.assertNotIn("autotrade-control-note autotrade-control-note-compact", page)
        self.assertNotIn("autotrade-readonly-action", page)
        self.assertNotIn("autotrade-resizable-pane", page)
        self.assertNotIn("autotrade-pane-resize-handle", page)
        self.assertNotIn("topAccountActionLabel", page)
        self.assertNotIn("topAccountActionDisabled", page)
        self.assertNotIn("refreshAutotradeStatus", page)
        self.assertNotIn("autotrade-shell-band", page)
        self.assertNotIn("autotrade-stream-head", page)
        self.assertNotIn("autotrade-side-login-saved", page)
        self.assertNotIn("autotrade-maintenance-hint", page)
        self.assertNotIn("autotrade-safety-list", page)
        self.assertNotIn('className="autotrade-command-utility-row is-toggle"', page)
        self.assertNotIn("autotrade-watch-caption-context", page)
        self.assertNotIn("autotrade-candidate-summary-note", page)
        self.assertNotIn("autotrade-command-action-strip", page)
        self.assertNotIn("autotrade-command-band-grid", page)
        self.assertNotIn("autotrade-command-band", page)
        self.assertNotIn("autotrade-command-utility-strip", page)
        self.assertNotIn("autotrade-engine-command-zone", page)
        self.assertNotIn("autotrade-engine-band-grid", page)
        self.assertNotIn("autotrade-engine-block", page)
        self.assertNotIn("autotrade-engine-block-head", page)
        self.assertNotIn("autotrade-engine-block-copy", page)
        self.assertNotIn("autotrade-engine-subband-head", page)
        self.assertNotIn("autotrade-inline-scan-note", page)
        self.assertNotIn("autotrade-note-separator", page)
        self.assertNotIn("toolbar-block-soft autotrade-open-section", page)
        self.assertNotIn('className="autotrade-shell-actions"', page)
        self.assertNotIn('className="autotrade-operator-main"', page)
        self.assertNotIn('className="autotrade-operator-side"', page)
        self.assertNotIn('className="autotrade-side-group', page)
        self.assertNotIn('className="autotrade-pane-body autotrade-pane-body-side"', page)
        self.assertNotIn('className="autotrade-side-subsection"', page)
        self.assertNotIn('setManualStatusBusy("status")', page)
        self.assertNotIn(".autotrade-command-action-strip", css)
        self.assertNotIn(".autotrade-side-group", css)
        self.assertNotIn(".autotrade-pane-body-side", css)
        self.assertNotIn(".autotrade-kv-row", css)
        self.assertNotIn(".autotrade-side-subsection", css)
        self.assertNotIn(".autotrade-engine-list-shell", css)
        self.assertNotIn(".autotrade-control-list", css)
        self.assertNotIn(".autotrade-detail-band", css)
        self.assertNotIn(".autotrade-detail-list", css)
        self.assertNotIn(".autotrade-maintenance-band", css)
        self.assertNotIn(".autotrade-maintenance-list", css)
        self.assertNotIn(".autotrade-candidate-stale-band", css)
        self.assertNotIn(".autotrade-candidate-stale-copy", css)
        self.assertNotIn(".autotrade-candidate-empty-row", css)
        self.assertNotIn('className="table-shell autotrade-table-shell autotrade-engine-list-shell"', page)
        self.assertNotIn('className="autotrade-control-list"', page)
        self.assertNotIn('className="autotrade-detail-list"', page)
        self.assertNotIn('className="autotrade-maintenance-list"', page)
        self.assertNotIn('className="autotrade-candidate-stale-band"', page)
        self.assertNotIn('className="autotrade-candidate-stale-copy"', page)
        self.assertNotIn('className="autotrade-candidate-empty-row"', page)
        self.assertNotIn('className={`toolbar-meta toolbar-meta-panel autotrade-section-meta-panel is-${startConclusionTone}`}', page)

    def test_autotrade_mobile_engine_tables_keep_public_table_shell_rhythm(self) -> None:
        css = self.read(GLOBAL_CSS)
        page = self.read(AUTOTRADE_PAGE)

        for token in (
            ".autotrade-engine-table-shell",
            "display: table-header-group;",
            "display: table-row-group;",
            "display: table-row;",
            "display: table-cell;",
            "content: none;",
            "overflow-x: auto;",
            "min-width: 30rem;",
            "min-width: 24rem;",
        ):
            self.assertIn(token, css)

        self.assertIn('className="table-shell autotrade-table-shell autotrade-read-table-shell autotrade-engine-table-shell"', page)

    def test_autotrade_dual_engine_mobile_override_is_declared_after_base_grid(self) -> None:
        css = self.read(GLOBAL_CSS)

        base_index = css.rfind(
            ".autotrade-engine-grid {\n"
            "  display: grid;\n"
            "  grid-template-columns: minmax(0, 1.25fr) minmax(320px, 0.95fr);\n"
            "  gap: 22px;\n"
            "  align-items: start;\n"
            "}"
        )
        mobile_index = css.rfind(
            "@media (max-width: 980px) {\n"
            "  .autotrade-shared-status-strip,\n"
            "  .autotrade-engine-summary-strip {\n"
            "    grid-template-columns: repeat(2, minmax(0, 1fr));\n"
            "  }\n"
            "\n"
            "  .autotrade-engine-grid {\n"
            "    grid-template-columns: minmax(0, 1fr);\n"
            "    gap: 18px;\n"
            "  }"
        )

        self.assertGreaterEqual(base_index, 0)
        self.assertGreaterEqual(mobile_index, 0)
        self.assertGreater(
            mobile_index,
            base_index,
            "The mobile single-column override must appear after the base dual-engine grid rule.",
        )

    def test_autotrade_localizes_new_buy_limit_reason_copy(self) -> None:
        localize = self.read(ROOT / "KIWOMWEB" / "src" / "utils" / "localizeSystemReason.ts")

        self.assertIn('"Daily new-buy limit reached.": "당일 신규매수 한도 도달"', localize)

    def test_autotrade_localizes_real_backend_runtime_copy(self) -> None:
        page = self.read(AUTOTRADE_PAGE)
        summary = self.read(ROOT / "KIWOMWEB" / "src" / "utils" / "autotradeOperatorSummary.ts")

        self.assertIn("Kiwoom real backend is unavailable in this runtime.", page)
        self.assertIn("실거래 백엔드 미연결", page)
        self.assertIn("실거래 백엔드 미연결", summary)

    def test_autotrade_hides_duplicate_running_engine_detail_copy(self) -> None:
        page = self.read(AUTOTRADE_PAGE)
        self.assertIn("!engineActive &&", page)

    def test_autotrade_mobile_candidate_and_ledger_tables_keep_public_table_shell_rhythm(self) -> None:
        css = self.read(GLOBAL_CSS)
        page = self.read(AUTOTRADE_PAGE)

        for token in (
            ".autotrade-read-table-shell",
            ".autotrade-candidate-table-shell .autotrade-table",
            "min-width: 36rem;",
            "min-width: 46rem;",
            ".autotrade-read-table-shell .autotrade-table thead",
            ".autotrade-read-table-shell .autotrade-table tbody",
            ".autotrade-read-table-shell .autotrade-table tr",
            ".autotrade-read-table-shell .autotrade-table td,",
            ".autotrade-read-table-shell .autotrade-table td::before",
        ):
            self.assertIn(token, css)

        for token in (
            'tableShellClassName="autotrade-table-shell autotrade-read-table-shell autotrade-candidate-table-shell"',
            'tableShellClassName="autotrade-table-shell autotrade-read-table-shell"',
        ):
            self.assertIn(token, page)

    def test_autotrade_shell_keeps_public_footer_structure_without_route_footer_variant(self) -> None:
        layout = self.read(APP_LAYOUT)
        sidenav = self.read(SIDENAV)
        css = self.read(GLOBAL_CSS)

        for token in (
            'const showRailBrand = !isAutotradeRoute;',
            '{showRailBrand ? (',
            'const surfaceLabel = isOperatorOnlyRoute ? "operator" : "public-safe";',
            'className="public-footer public-footer-local"',
            '<span>{surfaceLabel}</span>',
        ):
            self.assertIn(token, layout + sidenav + css)

        self.assertNotIn("is-autotrade-footer", layout + css)

        self.assertNotIn('queryKey: ["autotrade", "status"]', sidenav)
        self.assertNotIn('queryKey: ["account", "auth-status"]', sidenav)
        self.assertNotIn("getAutoTradeOperatorSummary", sidenav)
        self.assertNotIn("public-side-summary-row is-", sidenav)


if __name__ == "__main__":
    unittest.main()
