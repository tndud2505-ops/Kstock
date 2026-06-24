from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AUTOTRADE_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "operator" / "AutoTradePage.tsx"
SIDENAV = ROOT / "KIWOMWEB" / "src" / "components" / "layout" / "SideNav.tsx"
LONGTERM_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "public-safe" / "LongTermPage.tsx"
LONGTERM_SHARED = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "LongTermSharedUi.tsx"
LONGTERM_LABELS = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "longtermLabels.ts"
CANDIDATE_TAB = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "CandidateTab.tsx"
SCAN_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "public-safe" / "ScanPage.tsx"
TOP_STATUS = ROOT / "KIWOMWEB" / "src" / "components" / "layout" / "TopStatusBar.tsx"
AUTOTRADE_OPERATOR_SUMMARY = ROOT / "KIWOMWEB" / "src" / "utils" / "autotradeOperatorSummary.ts"
AUTOTRADE_SCAN_STATUS = ROOT / "KIWOMWEB" / "src" / "utils" / "autotradeScanStatus.ts"
GATEWAY_API = ROOT / "KIWOMWEB" / "src" / "api" / "gatewayApi.ts"
API_SERVER = ROOT / "platform" / "api" / "api_server.py"
WEB_SHELL_SERVICE = ROOT / "platform" / "api" / "web_shell_service.py"


class OperatorUiCopyContractTests(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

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
            "hasQueryError ? refreshConsole",
            'to: "/autotrade"',
            'tone: "operator"',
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
            '"Gateway 콘솔 열기"',
            '"Gateway 콘솔 여는 중..."',
            "onClick={readinessBannerUsesStatusRefresh ? refreshConsole : disconnectedPrepareAction}",
        ):
            self.assertIn(token, content)

    def test_longterm_uses_operator_specific_modules(self) -> None:
        labels = self.read(LONGTERM_LABELS)
        shared = self.read(LONGTERM_SHARED)
        page = self.read(LONGTERM_PAGE)
        candidate = self.read(CANDIDATE_TAB)

        for token in (
            "LONGTERM_CANDIDATE_PAGE_SIZE",
            "portfolioWarningLabel",
            "themeStatusLabel",
        ):
            self.assertIn(token, labels)

        for token in (
            "reviewBucketTone",
            "scoreStateTone",
            "LongTermHeader",
            "SummaryStrip",
        ):
            self.assertIn(token, shared)

        for token in (
            "<LongTermPageShell",
            "<LongTermValidationTab",
            "<PortfolioReviewTab",
            "<ScenarioTab",
        ):
            self.assertIn(token, page)

        for token in (
            "pageSizeDefault: number;",
            "setPageSize(Number(event.target.value) || pageSizeDefault);",
            "reviewBucketTone(candidate.review_bucket)",
        ):
            self.assertIn(token, candidate)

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
            '"엔진 후보 보드"',
            '"엔진 통과"',
            '"감시"',
            '"차단"',
            '"가격"',
            '"LIVE"',
            '"SNAPSHOT"',
        ):
            self.assertIn(token, content)


if __name__ == "__main__":
    unittest.main()
