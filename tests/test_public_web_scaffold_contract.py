from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"


class PublicWebScaffoldContractTest(unittest.TestCase):
    def test_public_web_scaffold_exists_with_public_routes_only(self) -> None:
        expected_files = [
            PUBLIC_WEB / "package.json",
            PUBLIC_WEB / "README.md",
            PUBLIC_WEB / "tsconfig.json",
            PUBLIC_WEB / "vite.config.ts",
            PUBLIC_WEB / "wrangler.toml",
            ROOT / "public_pages.deploy.env.example",
            ROOT / "start_public_pages_login.bat",
            ROOT / "start_public_pages_deploy.bat",
            PUBLIC_WEB / "index.html",
            PUBLIC_WEB / ".env.example",
            PUBLIC_WEB / "public" / "_redirects",
            PUBLIC_WEB / "public" / "_headers",
            PUBLIC_WEB / "public" / "robots.txt",
            PUBLIC_WEB / "public" / "sitemap.xml",
            PUBLIC_WEB / "src" / "main.tsx",
            PUBLIC_WEB / "src" / "app" / "App.tsx",
            PUBLIC_WEB / "src" / "app" / "AppLayout.tsx",
            PUBLIC_WEB / "src" / "api" / "client.ts",
            PUBLIC_WEB / "src" / "api" / "staticFallback.ts",
            PUBLIC_WEB / "src" / "api" / "signalsApi.ts",
            PUBLIC_WEB / "src" / "api" / "longtermApi.ts",
            PUBLIC_WEB / "src" / "api" / "stocksApi.ts",
            PUBLIC_WEB / "src" / "pages" / "HomePage.tsx",
            PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "StockDetailPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "PricingPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "InsightsPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "InsightPostPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "MethodologyPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "AboutPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "ContactPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "PrivacyPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "TermsPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "DisclaimerPage.tsx",
            PUBLIC_WEB / "src" / "content" / "researchPosts.ts",
            PUBLIC_WEB / "src" / "config" / "monetization.ts",
            PUBLIC_WEB / "src" / "components" / "UpgradePrompt.tsx",
            PUBLIC_WEB / "src" / "components" / "LockedFeaturePanel.tsx",
            PUBLIC_WEB / "src" / "components" / "PreviewLimitBanner.tsx",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing expected public-web scaffold file: {path}")

        app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        self.assertIn("<HomePage />", app_content)
        self.assertNotIn('<Route index element={<Navigate to="/scanner" replace />} />', app_content)
        for route in (
            '"/scanner"',
            '"/longterm"',
            '"/stocks/:code"',
            '"/pricing"',
            '"/insights"',
            '"/insights/:slug"',
            '"/methodology"',
            '"/about"',
            '"/contact"',
            '"/privacy"',
            '"/terms"',
            '"/disclaimer"',
        ):
            self.assertIn(route, app_content)
        for forbidden_route in ('"/autotrade"', '"/research-lab"'):
            self.assertNotIn(forbidden_route, app_content)

        layout_content = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        for token in ("Home", "Scanner", "Long-term", "Insights", "Methodology", "Pricing", "Upgrade", "Privacy", "Terms", "Disclaimer", "Contact"):
            self.assertIn(token, layout_content)
        for token in ("QUICK_RAIL_LINKS", "Public quick navigation", "HM", "SC", "LT", "IN", "MT", "PR"):
            self.assertIn(token, layout_content)

        redirects = (PUBLIC_WEB / "public" / "_redirects").read_text(encoding="utf-8")
        self.assertIn("/* /index.html 200", redirects)

        robots = (PUBLIC_WEB / "public" / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("User-agent: *", robots)
        self.assertIn("Sitemap:", robots)

        sitemap = (PUBLIC_WEB / "public" / "sitemap.xml").read_text(encoding="utf-8")
        for token in (
            "<urlset",
            "https://web-service.kiwom-public-web.pages.dev/",
            "https://web-service.kiwom-public-web.pages.dev/scanner",
            "https://web-service.kiwom-public-web.pages.dev/insights/scanner-score-quality",
            "https://web-service.kiwom-public-web.pages.dev/privacy",
        ):
            self.assertIn(token, sitemap)

        headers = (PUBLIC_WEB / "public" / "_headers").read_text(encoding="utf-8")
        self.assertIn("/assets/*", headers)
        self.assertIn("Cache-Control:", headers)

        env_example = (PUBLIC_WEB / ".env.example").read_text(encoding="utf-8")
        self.assertIn("VITE_API_BASE=", env_example)
        self.assertIn("VITE_STATIC_FALLBACK_ENABLED=1", env_example)
        self.assertIn("VITE_API_TIMEOUT_MS=", env_example)

        client_content = (PUBLIC_WEB / "src" / "api" / "client.ts").read_text(encoding="utf-8")
        static_fallback = (PUBLIC_WEB / "src" / "api" / "staticFallback.ts").read_text(encoding="utf-8")
        for token in ("fetchStaticFallback", "fallback", "VITE_STATIC_FALLBACK_ENABLED", "VITE_API_TIMEOUT_MS"):
            self.assertIn(token, client_content + static_fallback)
        for token in (
            '"/api/scan/snapshot"',
            '"/data/scan-snapshot.json"',
            '"/api/longterm/summary"',
            '"/data/longterm-summary.json"',
            '"/api/longterm/taxonomy"',
            '"/data/longterm-taxonomy.json"',
            '"/api/longterm/theme-map"',
            '"/data/longterm-theme-map.json"',
            '"/api/longterm/evidence"',
            '"/data/longterm-evidence.json"',
        ):
            self.assertIn(token, static_fallback)

        readme = (PUBLIC_WEB / "README.md").read_text(encoding="utf-8")
        self.assertIn("Cloudflare Pages", readme)
        self.assertIn("Build output directory: `dist`", readme)
        self.assertIn("KIWOM_PUBLIC_API_ALLOWED_ORIGINS", readme)
        self.assertIn("scripts/run_public_api_server.ps1", readme)
        self.assertIn("scripts/test_public_api_cors.ps1", readme)
        self.assertIn("scripts/preview_public_pages_bundle.ps1", readme)
        self.assertIn("scripts/verify_public_stack_deploy_path.ps1", readme)
        self.assertIn("scripts/deploy_public_pages_bundle.ps1", readme)
        self.assertIn("scripts/deploy_public_pages_from_env.ps1", readme)
        self.assertIn("scripts/check_public_pages_preflight.ps1", readme)
        self.assertIn("scripts/ensure_public_pages_project.ps1", readme)
        self.assertIn("scripts/start_public_pages_login.ps1", readme)
        self.assertIn("start_public_pages_login.bat", readme)
        self.assertIn("start_public_pages_deploy.bat", readme)
        self.assertIn("-DryRun", readme)
        self.assertIn("PagesOrigin", readme)
        self.assertIn("SkipApiChecks", readme)

        wrangler = (PUBLIC_WEB / "wrangler.toml").read_text(encoding="utf-8")
        self.assertIn('pages_build_output_dir = "./dist"', wrangler)

    def test_public_insights_have_deep_content_without_user_generated_posting(self) -> None:
        posts_content = (PUBLIC_WEB / "src" / "content" / "researchPosts.ts").read_text(encoding="utf-8")
        post_page = (PUBLIC_WEB / "src" / "pages" / "InsightPostPage.tsx").read_text(encoding="utf-8")
        insights_page = (PUBLIC_WEB / "src" / "pages" / "InsightsPage.tsx").read_text(encoding="utf-8")
        sitemap = (PUBLIC_WEB / "public" / "sitemap.xml").read_text(encoding="utf-8")

        for token in ("body", "reviewChecklist", "relatedRoutes"):
            self.assertIn(token, posts_content)
        for slug in ("scanner-score-quality", "longterm-theme-review", "public-readonly-boundary"):
            self.assertIn(slug, posts_content)
            self.assertIn(f"/insights/{slug}", sitemap)

        self.assertIn("/insights/${post.slug}", insights_page)
        for token in ("useParams", "RESEARCH_POSTS", "Related public routes", "Research only"):
            self.assertIn(token, post_page)
        for forbidden_token in ("textarea", "comment form", "user post", "submit post"):
            self.assertNotIn(forbidden_token, insights_page.lower())
            self.assertNotIn(forbidden_token, post_page.lower())

    def test_public_web_api_layer_does_not_depend_on_internal_control_clients(self) -> None:
        expected_files = [
            PUBLIC_WEB / "src" / "api" / "client.ts",
            PUBLIC_WEB / "src" / "api" / "signalsApi.ts",
            PUBLIC_WEB / "src" / "api" / "longtermApi.ts",
            PUBLIC_WEB / "src" / "api" / "stocksApi.ts",
        ]
        forbidden_tokens = (
            "accountApi",
            "autotradeApi",
            "researchLabApi",
            "/api/account/",
            "/api/autotrade/",
            "/api/gateway/",
            "/api/research-lab/",
        )

        for path in expected_files:
            content = path.read_text(encoding="utf-8")
            for token in forbidden_tokens:
                self.assertNotIn(token, content, f"{path} must not depend on internal token {token}")

        signals_api = (PUBLIC_WEB / "src" / "api" / "signalsApi.ts").read_text(encoding="utf-8")
        self.assertIn("fetchScannerSnapshot", signals_api)

        longterm_api = (PUBLIC_WEB / "src" / "api" / "longtermApi.ts").read_text(encoding="utf-8")
        for token in ("fetchLongTermBoard", "fetchLongTermTaxonomy", "fetchLongTermThemeMap", "fetchLongTermEvidence"):
            self.assertIn(token, longterm_api)

        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        home_page = (PUBLIC_WEB / "src" / "pages" / "HomePage.tsx").read_text(encoding="utf-8")
        layout_content = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        for token in (
            "TOP_TOOLS",
            "ALL_TOOLS",
            "HOME_RESEARCH_POSTS",
            "Most used tools",
            "Top 3 public workflows",
            "Research notes",
            "What to read before using the score",
            "All insights",
            "All tools",
            "Recommendation scanner",
            "Long-term analyzer",
            "Stock detail review",
            "Saved views",
            "Public watch views",
            "Coming soon",
            "Free preview",
            "Stock discovery tools",
            "Public discovery tools",
            "Most used Top3",
            "Open public scanner search",
            "Research and scoring only",
        ):
            self.assertIn(token, home_page)
        for token in (
            "fetchScannerSnapshot",
            "Public pulse",
            "Full scanner",
            "sortPulseRows",
            "PulseMode",
            "pulseMode",
            "setPulseMode",
            "Score rank",
            "pulseRows",
            "home-live-strip",
            "Live scanner overview",
            "Scanned",
            "Top avg score",
            "formatSignedPercent",
            "signalStateLabel",
            "pulseToneClass",
            "scoreSparklinePoints",
            "home-pulse-rank",
            "home-pulse-meter",
            "Gap20",
            "Top score curve",
            "Score-only scanner shape",
            "/stocks/${row.code}",
            "formatNumber(row.total_score",
        ):
            self.assertIn(token, home_page)
        for token in (
            "home-hero",
            "top-tool-grid",
            "all-tool-grid",
            "tool-card",
            "home-boundary-strip",
            "home-tool-launcher",
            "tool-launcher-grid",
            "tool-launcher-icon",
            "tool-launcher-section-label",
            "tool-launcher-search",
            "tool-launcher-item.is-preview",
            "tool-launcher-item.is-soon small",
            "home-hero-pulse",
            "home-hero-pulse-header",
            "home-pulse-tabs",
            "home-pulse-track",
            "home-pulse-item",
            "home-score-sparkline",
            "home-research-notes",
            "home-note-list",
            "home-note-row",
            "public-quick-rail",
        ):
            self.assertIn(token, home_page + global_css + layout_content)
        for token in ("flex-wrap: nowrap", "overflow-x: auto", "scrollbar-width: thin", "min-height: 2.5rem"):
            self.assertIn(token, global_css)
        for forbidden_token in ("order button", "autotrade/start", "accountApi"):
            self.assertNotIn(forbidden_token, home_page)

        scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
        self.assertIn("fetchScannerSnapshot", scanner_page)
        self.assertNotIn("searchSignals(", scanner_page)
        for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt", "PreviewLimitBanner"):
            self.assertIn(token, scanner_page)
        for token in ("signalTabs", "activeFilterChips", "Review queue", "Clear all", "setGroupKey", "setPatternName"):
            self.assertIn(token, scanner_page)
        for token in ("QUICK_FILTERS", "quickFilterTabs", "Quick score filters", "High score", "Strong RS", "Near 20D", "setQuickFilter"):
            self.assertIn(token, scanner_page)
        for token in ("REVIEW_LENSES", "reviewLensTabs", "Review lens", "Momentum", "Quality setup", "Risk pressure", "setReviewLens"):
            self.assertIn(token, scanner_page)
        for token in ("renderNameCell", "renderTotalCell", "renderPatternCell", "cell-subtle", "table-emphasis"):
            self.assertIn(token, scanner_page)
        for token in ("groupPulses", "Group pulse", "Current-view group leaders", "Leader", "avgScore", "avgRs"):
            self.assertIn(token, scanner_page)
        for token in ("setupPulseRows", "setupPulses", "Setup pulse", "Current-view setup leaders", "avgQuality", "setPatternName(patternName === pulse.patternName"):
            self.assertIn(token, scanner_page)
        for token in ("useSearchParams", 'searchParams.get("group")', "readGroupKey", "readSignalState", 'searchParams.get("lens")', 'searchParams.get("score")'):
            self.assertIn(token, scanner_page)
        for token in ("buildScannerViewHref", "currentViewHref", "Share view", "Current scanner view link", "Open link", "share-view-strip"):
            self.assertIn(token, scanner_page + global_css)
        self.assertNotIn("disabled>", scanner_page)

        longterm_page = (PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
        for token in ("Industry taxonomy", "Research evidence", "Theme map", "fetchLongTermTaxonomy", "fetchLongTermThemeMap", "fetchLongTermEvidence"):
            self.assertIn(token, longterm_page)
        for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt", "LockedFeaturePanel"):
            self.assertIn(token, longterm_page)
        for token in ("bucketTabs", "reviewBucket", "themeFocusTabs", "selectedTheme", "Theme focus", "Focus theme", "Research queue", "Active long-term filters", "Clear all"):
            self.assertIn(token, longterm_page)
        for token in ("focusTheme", "focusTheme(theme.theme_id)", "focusTheme(theme)", 'setIndustryFocus("all")', 'setQuery("")'):
            self.assertIn(token, longterm_page)
        for token in ("useSearchParams", 'searchParams.get("symbol")', 'searchParams.get("q")', 'searchParams.get("bucket")', 'searchParams.get("theme")', 'searchParams.get("industry")'):
            self.assertIn(token, longterm_page)
        for token in ("buildLongTermViewHref", "currentLongTermViewHref", "Share research view", "Current long-term view link", "Share long-term view", "share-view-strip"):
            self.assertIn(token, longterm_page + global_css)
        for token in ("Candidate focus", "longterm-candidate-focus", "Open stock detail", "Open scanner match", "/scanner?q=", "encodeURIComponent(leadingCandidate.code)", "Explore related themes", "leadingCandidateThemes"):
            self.assertIn(token, longterm_page)
        self.assertIn("longterm-candidate-actions", longterm_page + global_css)
        for token in ("Industry pulse", "industryPulses", "industryFocus", "setIndustryFocus", "Current-view industry leaders"):
            self.assertIn(token, longterm_page)
        for token in ("Focus industry", "setIndustryFocus(industry.industry)", 'setSelectedTheme("all")', 'setQuery("")'):
            self.assertIn(token, longterm_page)
        for token in (".page-split-grid .metrics-grid", ".page-split-grid .shared-preview-score", ".page-split-grid .shared-preview-card strong"):
            self.assertIn(token, global_css)

        stock_detail_page = (PUBLIC_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt"):
            self.assertIn(token, stock_detail_page)
        for token in ("Symbol review", "Reason depth", "Read-only", "operator-compare-strip"):
            self.assertIn(token, stock_detail_page)
        for token in ("Signal brief", "Price anatomy", "Structure checks", "detail-insight-grid", "describeGap", "describeVolume"):
            self.assertIn(token, stock_detail_page)
        for token in ("fetchScannerSnapshot", "Peer context", "peerContext", "Group average", "Group leader", "detail-peer-context"):
            self.assertIn(token, stock_detail_page)
        for token in ("Peer comparison", "comparisonRows", "rankByCode", "vs group", "is-current"):
            self.assertIn(token, stock_detail_page)
        for token in ("Open group scanner", "/scanner?group=", "encodeURIComponent(peerContext.groupKey)"):
            self.assertIn(token, stock_detail_page)
        for token in ("Open similar setup", "scannerSetupHref", "URLSearchParams", 'params.set("pattern"', 'params.set("signal"'):
            self.assertIn(token, stock_detail_page)
        self.assertIn("detail-peer-table", global_css)
        for token in ("fetchLongTermBoard", "Long-term research", "longTermCandidate", "Research-only, not an execution signal", "detail-longterm-context"):
            self.assertIn(token, stock_detail_page)
        for token in ("longTermResearchHref", 'params.set("symbol"', 'params.set("bucket"', 'params.set("industry"', 'params.set("theme"', "Open focused board"):
            self.assertIn(token, stock_detail_page)

        public_price_chart = (PUBLIC_WEB / "src" / "components" / "PublicPriceChart.tsx").read_text(encoding="utf-8")
        for token in ("Chart view", "Chart zoom", "Structure", "Close", "40 bars", "candle-body", "volume-bar", "ma-line", "chart-box-upper", "Recent bars", "closeMovePct"):
            self.assertIn(token, public_price_chart)

        scanner_overview = (UI_SHARED / "components" / "ScannerPublicOverview.tsx").read_text(encoding="utf-8")
        for token in ("renderNameCell", "renderTotalCell", "renderPatternCell"):
            self.assertIn(token, scanner_overview)

    def test_ui_shared_read_only_contract_files_exist(self) -> None:
        expected_files = [
            UI_SHARED / "components" / "StatusBadge.tsx",
            UI_SHARED / "components" / "Panel.tsx",
            UI_SHARED / "components" / "EmptyState.tsx",
            UI_SHARED / "components" / "MetricCard.tsx",
            UI_SHARED / "components" / "ScoreBar.tsx",
            UI_SHARED / "components" / "FreshnessHint.tsx",
            UI_SHARED / "types" / "apiEnvelope.ts",
            UI_SHARED / "types" / "publicSignals.ts",
            UI_SHARED / "types" / "publicLongterm.ts",
            UI_SHARED / "types" / "publicStocks.ts",
            UI_SHARED / "utils" / "formatters.ts",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing expected ui-shared contract file: {path}")


if __name__ == "__main__":
    unittest.main()
