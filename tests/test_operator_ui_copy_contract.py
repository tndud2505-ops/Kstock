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
            'contextBrakeVisualOn',
            'const [contextBrakePending, setContextBrakePending] = useState(false);',
            'const [pendingContextBrakeEnabled, setPendingContextBrakeEnabled] = useState<boolean | null>(null);',
            'checked={contextBrakeChecked}',
            'hasQueryError ? refreshConsole',
            'to: "/autotrade"',
            'tone: "operator"',
        ):
            self.assertIn(token, combined)

        self.assertNotIn('setActionBusy("ctx")', content)
        self.assertNotIn('engineActive && mode === "real" && contextBrakeEnabled', content)

    def test_autotrade_external_gateway_uses_gateway_open_cta(self) -> None:
        content = self.read(AUTOTRADE_PAGE)
        for token in (
            'const openGatewaySessionConsole = () => {',
            'const disconnectedConnectAction = externalGatewayMode ? openGatewaySessionConsole : () => runAccountAction("connect");',
            'const disconnectedPrepareAction = externalGatewayMode ? openGatewaySessionConsole : () => runAccountAction("prepare");',
            '"Gateway 콘솔 열기"',
            '"Gateway 콘솔 여는 중..."',
            'onClick={readinessBannerUsesStatusRefresh ? refreshConsole : disconnectedPrepareAction}',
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
        self.assertIn("ScannerPublicOverview", content)
        self.assertIn("ScannerResultsTable", content)
        self.assertNotIn("compareRule", content)


if __name__ == "__main__":
    unittest.main()
