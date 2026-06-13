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
        for token in ("뉴스", "종목검색", "산업군", "사용법", "Privacy", "Terms", "유의사항", "Contact"):
            self.assertIn(token, layout_content)
        for token in ("QUICK_RAIL_LINKS", "Public quick navigation", "뉴스피드", "종목검색", "산업군", "N", "S", "I"):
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
            "NEWS_ITEMS",
            "뉴스피드",
            "종목검색",
            "산업군 흐름",
            "뉴스 모음",
            "오늘 볼 시장 뉴스",
            "종목명 또는 코드로 찾기",
            "코드/종목명 검색",
            "산업군 1년 흐름",
            "1년 산업군 흐름",
            "탐색 시작",
            "뉴스에서 검색으로 이어지는 흐름",
            'to="/methodology"',
            "fetchScannerSnapshot",
            "fetchLongTermBoard",
            "buildIndustryPulse",
            "searchableText",
            "sortSearchRows",
            "setQuery",
            "/stocks/${row.code}",
            "formatNumber(row.total_score",
            "encodeURIComponent(industry.industry)",
        ):
            self.assertIn(token, home_page)
        for token in (
            "home-main-page",
            "home-main-hero",
            "home-main-summary",
            "home-rabbit-layout",
            "home-left-windows",
            "home-window-link",
            "home-feed-stack",
            "home-news-feed",
            "home-news-card",
            "home-news-avatar",
            "home-search-panel",
            "home-search-box",
            "home-search-row",
            "home-industry-panel",
            "home-industry-row",
            "home-boundary-strip",
            "public-quick-rail",
        ):
            self.assertIn(token, home_page + global_css + layout_content)
        for token in ("flex-wrap: nowrap", "overflow-x: auto", "scrollbar-width: thin", "min-height: 2.5rem"):
            self.assertIn(token, global_css)
        for forbidden_token in ("order button", "autotrade/start", "accountApi", "Stock discovery tools", "Most used Top3", "TOP_TOOLS"):
            self.assertNotIn(forbidden_token, home_page)

        methodology_page = (PUBLIC_WEB / "src" / "pages" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        for token in (
            "사용법",
            "뉴스에서 종목, 종목에서 산업군",
            "METHOD_STEPS",
            "FIELD_GUIDE",
            "뉴스에서 시작",
            "종목을 찾기",
            "상세에서 비교",
            "산업군으로 확장",
            "점수",
            "상대강도",
            "패턴",
            "20일선",
            "검색 시작",
            "guide-field-grid",
            "guide-flow-end",
        ):
            self.assertIn(token, methodology_page + global_css)

        scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
        self.assertIn("fetchScannerSnapshot", scanner_page)
        self.assertNotIn("searchSignals(", scanner_page)
        for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt", "PreviewLimitBanner"):
            self.assertIn(token, scanner_page)
        for token in ("signalTabs", "activeFilterChips", "검색 결과", "모두 지우기", "setGroupKey", "setPatternName"):
            self.assertIn(token, scanner_page)
        for token in (
            "scanner-command",
            "scanner-search-field",
            "scanner-suggestion-list",
            "scanner-quick-searches",
            "SEARCH_SUGGESTION_LIMIT",
            "normalizeSearchToken",
            "rowMatchesSearch",
            "rankSearchMatch",
            "정확 일치",
            "상세 열기",
            "빠른 검색",
            "검색 결과 없음",
        ):
            self.assertIn(token, scanner_page + global_css)
        for token in ("QUICK_FILTERS", "quickFilterTabs", "Quick score filters", "점수 기준", "상대강도", "20일선 근처", "setQuickFilter"):
            self.assertIn(token, scanner_page)
        for token in ("REVIEW_LENSES", "reviewLensTabs", "Review lens", "흐름", "패턴 품질", "약세 신호", "setReviewLens"):
            self.assertIn(token, scanner_page)
        for token in ("renderNameCell", "renderTotalCell", "renderPatternCell", "cell-subtle", "table-emphasis"):
            self.assertIn(token, scanner_page)
        for token in ("groupPulses", "분류별 흐름", "현재 조건의 분류", "포함", "avgScore", "avgRs"):
            self.assertIn(token, scanner_page)
        for token in ("setupPulseRows", "setupPulses", "패턴별 흐름", "현재 조건의 패턴", "avgQuality", "setPatternName(patternName === pulse.patternName"):
            self.assertIn(token, scanner_page)
        for token in ("useSearchParams", 'searchParams.get("group")', "readGroupKey", "readSignalState", 'searchParams.get("lens")', 'searchParams.get("score")'):
            self.assertIn(token, scanner_page)
        for token in ("buildScannerViewHref", "currentViewHref", "현재 조건", "현재 검색 조건 링크", "열기", "share-view-strip"):
            self.assertIn(token, scanner_page + global_css)
        self.assertNotIn("disabled>", scanner_page)

        longterm_page = (PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
        for token in ("산업군 분류", "구간별 요약", "테마 지도", "fetchLongTermTaxonomy", "fetchLongTermThemeMap", "fetchLongTermEvidence"):
            self.assertIn(token, longterm_page)
        for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt", "LockedFeaturePanel"):
            self.assertIn(token, longterm_page)
        for token in ("bucketTabs", "reviewBucket", "themeFocusTabs", "selectedTheme", "테마 보기", "현재 종목", "Active long-term filters", "모두 지우기"):
            self.assertIn(token, longterm_page)
        for token in ("focusTheme", "focusTheme(theme.theme_id)", "focusTheme(theme)", 'setIndustryFocus("all")', 'setQuery("")'):
            self.assertIn(token, longterm_page)
        for token in ("useSearchParams", 'searchParams.get("symbol")', 'searchParams.get("q")', 'searchParams.get("bucket")', 'searchParams.get("theme")', 'searchParams.get("industry")'):
            self.assertIn(token, longterm_page)
        for token in ("buildLongTermViewHref", "currentLongTermViewHref", "현재 조건", "현재 산업군 조건 링크", "산업군 조건 링크", "share-view-strip"):
            self.assertIn(token, longterm_page + global_css)
        for token in ("종목 요약", "longterm-candidate-focus", "종목 상세", "종목검색에서 보기", "/scanner?q=", "encodeURIComponent(leadingCandidate.code)", "연결된 테마", "leadingCandidateThemes"):
            self.assertIn(token, longterm_page)
        self.assertIn("longterm-candidate-actions", longterm_page + global_css)
        for token in ("산업군 흐름", "industryPulses", "industryFocus", "setIndustryFocus", "현재 조건의 산업군"):
            self.assertIn(token, longterm_page)
        for token in ("산업군 보기", "setIndustryFocus(industry.industry)", 'setSelectedTheme("all")', 'setQuery("")'):
            self.assertIn(token, longterm_page)
        for token in (".page-split-grid .metrics-grid", ".page-split-grid .shared-preview-score", ".page-split-grid .shared-preview-card strong"):
            self.assertIn(token, global_css)

        stock_detail_page = (PUBLIC_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt"):
            self.assertIn(token, stock_detail_page)
        for token in ("normalizePublicSignalRows", "stockDetailFromScannerRow", "scannerFallbackRow", "detailUnavailable", "종목 정보를 찾을 수 없습니다"):
            self.assertIn(token, stock_detail_page)
        for token in ("종목 요약", "요약 근거", "같은 분류 데이터를 확인 중", "operator-compare-strip"):
            self.assertIn(token, stock_detail_page)
        for token in ("현재 상태", "가격 위치", "거래 구조", "detail-insight-grid", "describeGap", "describeVolume"):
            self.assertIn(token, stock_detail_page)
        for token in ("fetchScannerSnapshot", "같은 분류", "peerContext", "분류 평균", "비교 상단", "detail-peer-context"):
            self.assertIn(token, stock_detail_page)
        for token in ("분류 비교", "comparisonRows", "rankByCode", "평균 차이", "is-current"):
            self.assertIn(token, stock_detail_page)
        for token in ("분류 검색", "/scanner?group=", "encodeURIComponent(peerContext.groupKey)"):
            self.assertIn(token, stock_detail_page)
        for token in ("비슷한 패턴", "scannerSetupHref", "URLSearchParams", 'params.set("pattern"', 'params.set("signal"'):
            self.assertIn(token, stock_detail_page)
        self.assertIn("detail-peer-table", global_css)
        for token in ("fetchLongTermBoard", "산업군 흐름", "longTermCandidate", "산업군 흐름 기준", "detail-longterm-context"):
            self.assertIn(token, stock_detail_page)
        for token in ("longTermResearchHref", 'params.set("symbol"', 'params.set("bucket"', 'params.set("industry"', 'params.set("theme"', "산업군에서 보기"):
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
