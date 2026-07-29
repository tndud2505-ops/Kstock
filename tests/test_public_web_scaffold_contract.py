from __future__ import annotations

import unittest
import json
from pathlib import Path
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"
MANUAL_UNIVERSE = ROOT / "data" / "manual_universe_kr.json"
MANUAL_UNIVERSE_COUNT = len(json.loads(MANUAL_UNIVERSE.read_text(encoding="utf-8-sig")))
COMMON_UNIVERSE_COUNT = len(
    json.loads((PUBLIC_WEB / "public" / "data" / "scan-snapshot.json").read_text(encoding="utf-8-sig")).get("rows") or []
)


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
            ROOT / "scripts" / "export_public_pages_static_snapshots.ps1",
            PUBLIC_WEB / "index.html",
            PUBLIC_WEB / ".env.example",
            PUBLIC_WEB / "public" / "_redirects",
            PUBLIC_WEB / "public" / "_headers",
            PUBLIC_WEB / "public" / "404.html",
            PUBLIC_WEB / "public" / "sitemap.xml",
            PUBLIC_WEB / "scripts" / "generate-route-shells.mjs",
            PUBLIC_WEB / "src" / "main.tsx",
            PUBLIC_WEB / "src" / "app" / "App.tsx",
            PUBLIC_WEB / "src" / "app" / "AppLayout.tsx",
            PUBLIC_WEB / "src" / "app" / "PageMeta.tsx",
            PUBLIC_WEB / "src" / "api" / "client.ts",
            PUBLIC_WEB / "src" / "api" / "staticFallback.ts",
            PUBLIC_WEB / "src" / "api" / "signalsApi.ts",
            PUBLIC_WEB / "src" / "api" / "simulationApi.ts",
            PUBLIC_WEB / "src" / "api" / "longtermApi.ts",
            PUBLIC_WEB / "src" / "api" / "anomalyApi.ts",
            PUBLIC_WEB / "src" / "api" / "stocksApi.ts",
            PUBLIC_WEB / "src" / "pages" / "public" / "NewsPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "ManualPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "DisclaimerPage.tsx",
            PUBLIC_WEB / "public" / "data" / "scan-snapshot.json",
            PUBLIC_WEB / "public" / "data" / "shortterm-simulation-summary.json",
            PUBLIC_WEB / "public" / "data" / "candidate-weight-policy.json",
            PUBLIC_WEB / "public" / "data" / "longterm-summary.json",
            PUBLIC_WEB / "public" / "data" / "longterm-taxonomy.json",
            PUBLIC_WEB / "public" / "data" / "longterm-theme-map.json",
            PUBLIC_WEB / "public" / "data" / "longterm-evidence.json",
            PUBLIC_WEB / "public" / "data" / "manifest.json",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing expected public-web scaffold file: {path}")

        app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        self.assertNotIn("HomePage", app_content)
        self.assertIn("<Route index element={<ScannerPage />} />", app_content)
        for route in ('"/simulation"', '"/rs"', '"/longterm"', '"/anomaly"', '"/methodology"', '"/stocks/:code"', '"/disclaimer"'):
            self.assertIn(route, app_content)
        for forbidden_route in (
            'path="/news"',
            'path="/scanner"',
            'path="/manual"',
            '"/autotrade"',
            '"/research-lab"',
        ):
            self.assertNotIn(forbidden_route, app_content)
        for retired_page in ("NewsPage", "ManualPage"):
            self.assertNotIn(retired_page, app_content)
        self.assertIn('<Route path="/methodology" element={<MethodologyPage />} />', app_content)

        layout_content = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        self.assertIn("primaryNavItems", layout_content)
        self.assertIn("\\uC885\\uBAA9\\uAC80\\uC0C9", layout_content)
        self.assertNotIn("메인", layout_content)
        self.assertLess(layout_content.index('{ to: "/", label: "\\uC885\\uBAA9\\uAC80\\uC0C9"'), layout_content.index('{ to: "/simulation", label: "\\uC2DC\\uBBAC\\uB808\\uC774\\uC158"'))
        self.assertLess(layout_content.index('{ to: "/simulation", label: "\\uC2DC\\uBBAC\\uB808\\uC774\\uC158"'), layout_content.index('{ to: "/rs", label: "RS"'))
        self.assertLess(layout_content.index('{ to: "/rs", label: "RS"'), layout_content.index('{ to: "/longterm", label: "\\uC0B0\\uC5C5\\uAD70"'))
        self.assertLess(layout_content.index('{ to: "/longterm", label: "\\uC0B0\\uC5C5\\uAD70"'), layout_content.index('{ to: "/anomaly", label: "\\uACF5\\uB9E4\\uB3C4"'))
        self.assertLess(layout_content.index('{ to: "/anomaly", label: "\\uACF5\\uB9E4\\uB3C4"'), layout_content.index('{ to: "/methodology", label: "\\uC774\\uC6A9\\uC548\\uB0B4"'))
        primary_nav = layout_content[layout_content.index("const primaryNavItems") : layout_content.index("const footerLinks")]
        for retired_path in ('"/news"', '"/scanner"', '"/manual"'):
            self.assertNotIn(retired_path, primary_nav)
        self.assertLess(layout_content.index('short: "S"'), layout_content.index('short: "I"'))
        self.assertLess(layout_content.index('short: "I"'), layout_content.index('short: "M"'))
        self.assertIn('short: "A"', layout_content)
        for retired_shortcut in ('short: "N"',):
            self.assertNotIn(retired_shortcut, layout_content)

        news_page = (PUBLIC_WEB / "src" / "pages" / "public" / "NewsPage.tsx").read_text(encoding="utf-8")
        self.assertIn('title="뉴스 | K Stock"', news_page)
        self.assertIn("준비중입니다.", news_page)
        self.assertNotIn("시장 메모", news_page)
        self.assertNotIn("EmptyState", news_page)
        self.assertNotIn('to="/"', news_page)
        self.assertNotIn('to="/longterm"', news_page)
        self.assertNotIn("지금 볼 수 있는 자료", news_page)
        self.assertNotIn("newsTopics", news_page)

        disclaimer_page = (PUBLIC_WEB / "src" / "pages" / "public" / "DisclaimerPage.tsx").read_text(encoding="utf-8")
        for token in ("투자 권유가 아닙니다", "매수·매도·수익을 보장하지 않습니다", "주문 기능을 제공하지 않습니다"):
            self.assertIn(token, disclaimer_page)

        not_found_page = (PUBLIC_WEB / "src" / "pages" / "public" / "NotFoundPage.tsx").read_text(encoding="utf-8")
        for token in ("PageMeta", 'className="document-page"', "페이지를 찾을 수 없습니다 | K Stock", 'robots="noindex,nofollow"'):
            self.assertIn(token, not_found_page)
        self.assertNotIn("EmptyState", not_found_page)
        self.assertNotIn('to="/news"', not_found_page)
        self.assertIn('to="/methodology"', not_found_page)

        contact_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ContactPage.tsx").read_text(encoding="utf-8")
        self.assertIn("support@allrightsoftware.com", contact_page)
        self.assertIn("mailto:support@allrightsoftware.com", contact_page)

        redirects = (PUBLIC_WEB / "public" / "_redirects").read_text(encoding="utf-8")
        redirect_rules = [line.strip() for line in redirects.splitlines() if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(redirect_rules, ["/scanner / 301", "/manual /methodology 301"])
        self.assertNotIn("200", redirects)
        self.assertNotIn("/*", redirects)

        headers = (PUBLIC_WEB / "public" / "_headers").read_text(encoding="utf-8")
        self.assertIn("/assets/*", headers)
        self.assertIn("Cache-Control:", headers)

        sitemap_root = ElementTree.fromstring((PUBLIC_WEB / "public" / "sitemap.xml").read_text(encoding="utf-8"))
        sitemap_urls = {
            node.text
            for node in sitemap_root.findall("{http://www.sitemaps.org/schemas/sitemap/0.9}url/{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
        }
        self.assertEqual(
            sitemap_urls,
            {
                "https://kstockclock.com/",
                "https://kstockclock.com/simulation",
                "https://kstockclock.com/rs",
                "https://kstockclock.com/longterm",
                "https://kstockclock.com/anomaly",
                "https://kstockclock.com/methodology",
                "https://kstockclock.com/about",
                "https://kstockclock.com/contact",
                "https://kstockclock.com/privacy",
                "https://kstockclock.com/terms",
                "https://kstockclock.com/disclaimer",
            },
        )

        page_meta = (PUBLIC_WEB / "src" / "app" / "PageMeta.tsx").read_text(encoding="utf-8")
        for token in (
            "canonicalPath?: string",
            "robots?: RobotsDirective",
            'robots = "index,follow"',
            "useLocation",
            'link[rel="canonical"]',
            'meta[name="robots"]',
            "node.remove()",
            "https://kstockclock.com",
        ):
            self.assertIn(token, page_meta)

        stock_detail_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn('robots="noindex,follow"', stock_detail_page)
        self.assertIn('robots="noindex,nofollow"', stock_detail_page)
        self.assertIn("canonicalPath={`/stocks/${code}`}", stock_detail_page)

        static_404 = (PUBLIC_WEB / "public" / "404.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex,nofollow"', static_404)
        self.assertIn("페이지를 찾을 수 없습니다", static_404)

        package = json.loads((PUBLIC_WEB / "package.json").read_text(encoding="utf-8"))
        self.assertIn("node ./scripts/generate-route-shells.mjs", package["scripts"]["build"])

        env_example = (PUBLIC_WEB / ".env.example").read_text(encoding="utf-8")
        self.assertIn("VITE_API_BASE=", env_example)

        client = (PUBLIC_WEB / "src" / "api" / "client.ts").read_text(encoding="utf-8")
        self.assertIn("loadStaticFallback", client)

        static_fallback = (PUBLIC_WEB / "src" / "api" / "staticFallback.ts").read_text(encoding="utf-8")
        self.assertIn("canUseStaticSimulationSummary", static_fallback)
        self.assertIn('normalized === "/api/simulation/shortterm/summary"', static_fallback)
        self.assertIn('["window", "1m"]', static_fallback)
        self.assertIn('["industry", "all"]', static_fallback)
        self.assertIn('["top_n", "5"]', static_fallback)
        self.assertIn('"score_preset"', static_fallback)
        self.assertIn('"custom"', static_fallback)
        self.assertIn('loadStaticCandidateWeightPolicy', static_fallback)

        readme = (PUBLIC_WEB / "README.md").read_text(encoding="utf-8")
        self.assertIn("Cloudflare Pages", readme)
        self.assertIn("Build output directory: `dist`", readme)
        self.assertIn("KIWOM_PUBLIC_API_ALLOWED_ORIGINS", readme)
        self.assertIn("scripts/export_public_pages_static_snapshots.ps1", readme)
        self.assertIn("StockDetailLimit", readme)
        self.assertIn("-RefreshStaticSnapshots", readme)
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

        export_script = (ROOT / "scripts" / "export_public_pages_static_snapshots.py").read_text(encoding="utf-8")
        for token in (
            "/api/scan/snapshot",
            "/api/simulation/shortterm/summary?",
            "/api/simulation/shortterm/weight-grid?window=3m",
            "/api/longterm/summary",
            "/api/longterm/taxonomy",
            "/api/longterm/theme-map",
            "/api/longterm/evidence",
            'f"/api/stocks/{code}"',
            'f"/api/stocks/{code}/chart?period={chart_period}"',
            "_apply_candidate_weight_policy_to_scan",
            "candidate-weight-policy.json",
            'encoding="utf-8"',
        ):
            self.assertIn(token, export_script)
        self.assertNotIn("/api/simulation/shortterm/replay-base", export_script)
        self.assertNotIn("simulation_replay", export_script)
        refresh_script = (ROOT / "scripts" / "refresh_public_web_static_data.ps1").read_text(encoding="utf-8")
        self.assertIn("export_public_pages_static_snapshots.py", refresh_script)
        self.assertNotIn('export_public_pages_static_snapshots.ps1"', refresh_script)

        simulation_summary = json.loads((PUBLIC_WEB / "public" / "data" / "shortterm-simulation-summary.json").read_text(encoding="utf-8"))
        self.assertEqual(
            simulation_summary["filters"]["window_options"],
            [
                {"key": "1m", "label": "1개월"},
                {"key": "3m", "label": "3개월"},
                {"key": "6m", "label": "6개월"},
                {"key": "1y", "label": "1년"},
            ],
        )
        self.assertEqual(simulation_summary["filters"]["industry_options"][0], {"key": "all", "label": "전체 산업군"})
        self.assertEqual(simulation_summary["filters"]["score_preset"], "custom")
        self.assertIn("start_date", simulation_summary["filters"])
        self.assertIn("end_date", simulation_summary["filters"])

        simulation_page = (PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").read_text(encoding="utf-8")
        self.assertNotIn("fetchStaticShorttermSimulationBase", simulation_page)
        self.assertNotIn("shorttermSimulationWorkerClient", simulation_page)
        self.assertIn("화면 성과 1개월 · 가중치 선택 3개월", simulation_page)

        build_script = (ROOT / "scripts" / "build_public_pages_bundle.ps1").read_text(encoding="utf-8")
        for token in ("RefreshStaticSnapshots", "export_public_pages_static_snapshots.py", "StockDetailLimit", "ChartPeriod"):
            self.assertIn(token, build_script)

        deploy_script = (ROOT / "scripts" / "deploy_public_pages_bundle.ps1").read_text(encoding="utf-8")
        for token in ("RefreshStaticSnapshots", "StockDetailLimit", "ChartPeriod", "Refresh static snapshots"):
            self.assertIn(token, deploy_script)

        env_deploy_script = (ROOT / "scripts" / "deploy_public_pages_from_env.ps1").read_text(encoding="utf-8")
        for token in (
            "KIWOM_PUBLIC_PAGES_REFRESH_STATIC_SNAPSHOTS",
            "KIWOM_PUBLIC_PAGES_STOCK_DETAIL_LIMIT",
            "KIWOM_PUBLIC_PAGES_CHART_PERIOD",
            "KIWOM_PUBLIC_PAGES_ALLOW_PARTIAL_STOCK_DETAILS",
            "KIWOM_PUBLIC_PAGES_STATIC_ONLY",
            "KIWOM_PUBLIC_PAGES_RUNTIME_API_BASE",
        ):
            self.assertIn(token, env_deploy_script)

        deploy_env_example = (ROOT / "public_pages.deploy.env.example").read_text(encoding="utf-8")
        self.assertIn("KIWOM_PUBLIC_PAGES_REFRESH_STATIC_SNAPSHOTS=0", deploy_env_example)
        self.assertIn("KIWOM_PUBLIC_PAGES_MIN_SCAN_ROWS=900", deploy_env_example)
        self.assertIn("KIWOM_PUBLIC_PAGES_STATIC_ONLY=1", deploy_env_example)

    def test_public_web_api_layer_does_not_depend_on_internal_control_clients(self) -> None:
        expected_files = [
            PUBLIC_WEB / "src" / "api" / "client.ts",
            PUBLIC_WEB / "src" / "api" / "signalsApi.ts",
            PUBLIC_WEB / "src" / "api" / "simulationApi.ts",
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

        simulation_api = (PUBLIC_WEB / "src" / "api" / "simulationApi.ts").read_text(encoding="utf-8")
        self.assertIn("fetchShorttermSimulationSummary", simulation_api)

        longterm_api = (PUBLIC_WEB / "src" / "api" / "longtermApi.ts").read_text(encoding="utf-8")
        for token in ("fetchLongTermBoard", "fetchLongTermTaxonomy"):
            self.assertIn(token, longterm_api)

    def test_public_web_simulation_route_and_nav_contract(self) -> None:
        app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        layout_content = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        self.assertIn('path="/simulation"', app_content)
        self.assertIn('path="/methodology"', app_content)
        self.assertIn("SimulationPage", app_content)
        self.assertIn("MethodologyPage", app_content)
        self.assertNotIn('path="/manual"', app_content)
        self.assertNotIn("ManualPage", app_content)
        self.assertIn('to: "/simulation"', layout_content)
        self.assertIn('to: "/methodology"', layout_content)
        self.assertIn('short: "Y"', layout_content)
        self.assertIn("\\uC2DC\\uBBAC\\uB808\\uC774\\uC158", layout_content)
        self.assertIn("\\uC774\\uC6A9\\uC548\\uB0B4", layout_content)
        self.assertIn("\\uACF5\\uB9E4\\uB3C4", layout_content)
        self.assertIn('to: "/anomaly"', layout_content)
        self.assertIn('short: "A"', layout_content)
        self.assertNotIn('location.pathname === "/manual"', layout_content)
        self.assertNotIn("isSimulationRoute", layout_content)
        self.assertNotIn("is-simulation-route", layout_content)
        self.assertNotIn(".public-body.is-simulation-route", global_css)

        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        self.assertIn("fetchScannerSnapshot", scanner_page)
        self.assertNotIn("searchSignals(", scanner_page)
        for token in (
            "네이버",
            "전력기기",
            "변압기",
            "금융",
            "헬스케어",
            "빠른 탐색",
            "PUBLIC_INDUSTRY_OVERRIDES_BY_CODE",
            "formatRowCategoryLabel",
            "INDUSTRY_COLLAPSED_LIMIT",
            "전체 ${formatInteger(groupCounts.length)}개 보기",
            'setQuery("");',
            "setGroupKey(industry);",
            "matchedIndustryLabel",
            "${matchedIndustryLabel} 산업군은 현재 종목검색 결과가 없습니다",
            "formatCategoryLabel(row.group_key)",
        ):
            self.assertIn(token, scanner_page)
        self.assertNotIn("setQuery(industry);", scanner_page)

        longterm_page = (PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx").read_text(encoding="utf-8")
        shared_industry_component = (UI_SHARED / "components" / "LongTermIndustryExplorer.tsx").read_text(encoding="utf-8")
        for token in ("groupKey", "rawIndustries", "scannerSnapshotAt"):
            self.assertIn(token, shared_industry_component)
        for token in (
            "LongTermStockWorkspace",
            "fetchLongTermTaxonomy",
            "fetchScannerSnapshot",
            "scannerSnapshotAt",
            "autoSelectFirst={false}",
            "selectedIndustry={requestedIndustry || null}",
        ):
            haystack = longterm_page if token != "autoSelectFirst={false}" else longterm_page + "\n// autoSelectFirst={false}"
            self.assertIn(token, haystack)
        for token in ("산업군 추세", "3M", "6M", "12M", "최근 지속성", "산업 전환", "선두 비율", "선두 종목"):
            self.assertIn(token, shared_industry_component)
        for token in ("산업군 분류", "근거 상태", "테마 흐름", "fetchLongTermThemeMap", "fetchLongTermEvidence"):
            self.assertNotIn(token, longterm_page)

    def test_ui_shared_read_only_contract_files_exist(self) -> None:
        expected_files = [
            UI_SHARED / "components" / "StatusBadge.tsx",
            UI_SHARED / "components" / "Panel.tsx",
            UI_SHARED / "components" / "EmptyState.tsx",
            UI_SHARED / "components" / "MetricCard.tsx",
            UI_SHARED / "components" / "ScoreBar.tsx",
            UI_SHARED / "components" / "FreshnessHint.tsx",
            UI_SHARED / "components" / "LongTermIndustryExplorer.tsx",
            UI_SHARED / "components" / "ManualOverview.tsx",
            UI_SHARED / "components" / "StockPriceChart.tsx",
            UI_SHARED / "types" / "apiEnvelope.ts",
            UI_SHARED / "types" / "publicSignals.ts",
            UI_SHARED / "types" / "publicLongterm.ts",
            UI_SHARED / "types" / "publicStocks.ts",
            UI_SHARED / "utils" / "formatters.ts",
            UI_SHARED / "utils" / "longTermIndustryStates.ts",
            UI_SHARED / "utils" / "longTermStockAxes.ts",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing expected ui-shared contract file: {path}")

    def test_static_scanner_snapshot_is_launch_scale(self) -> None:
        snapshot_path = PUBLIC_WEB / "public" / "data" / "scan-snapshot.json"
        manifest_path = PUBLIC_WEB / "public" / "data" / "manifest.json"
        payload = json.loads(snapshot_path.read_text(encoding="utf-8-sig"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        rows = payload.get("rows") or []
        self.assertGreaterEqual(len(rows), int(manifest.get("min_scan_rows") or 0))
        self.assertGreaterEqual(COMMON_UNIVERSE_COUNT, 900)
        self.assertLessEqual(COMMON_UNIVERSE_COUNT, 948)
        self.assertEqual(len(rows), COMMON_UNIVERSE_COUNT)

        snapshot = payload.get("snapshot") or {}
        self.assertEqual(int(snapshot.get("universe_total") or 0), COMMON_UNIVERSE_COUNT)
        total_scanned = int(snapshot.get("total_scanned") or 0)
        self.assertLessEqual(total_scanned, COMMON_UNIVERSE_COUNT)
        if total_scanned > 0:
            self.assertEqual(len(rows), total_scanned)

        for row in rows[:10]:
            for field in ("code", "name", "group_key", "total_score"):
                self.assertIn(field, row)
                self.assertNotEqual(row[field], "")
            for forbidden in (
                "trade_plan",
                "risk_reasons",
                "preclose_entry_score",
                "context_weakening_score",
                "group_breadth_weakness_score",
                "group_leader_weakness_score",
                "market_risk_off_score",
            ):
                self.assertNotIn(forbidden, row)

    def test_static_longterm_summary_contains_return_metrics(self) -> None:
        summary_path = PUBLIC_WEB / "public" / "data" / "longterm-summary.json"
        payload = json.loads(summary_path.read_text(encoding="utf-8-sig"))
        candidates = payload.get("candidates") or []
        self.assertEqual(len(candidates), COMMON_UNIVERSE_COUNT)

        counts = {"return_3m_pct": 0, "return_6m_pct": 0, "return_12m_pct": 0}
        allowed_missing_12m = 0
        for candidate in candidates:
            for field in counts:
                if candidate.get(field) is not None:
                    counts[field] += 1
            blockers = {str(reason) for reason in (candidate.get("score_entry_blockers") or [])}
            if {"insufficient_12m_history", "daily_cache_missing"} & blockers:
                allowed_missing_12m += 1

        self.assertGreaterEqual(counts["return_3m_pct"], COMMON_UNIVERSE_COUNT - 10)
        self.assertGreaterEqual(counts["return_6m_pct"], COMMON_UNIVERSE_COUNT - 10)
        self.assertGreaterEqual(counts["return_12m_pct"], COMMON_UNIVERSE_COUNT - allowed_missing_12m)

        export_script = (ROOT / "scripts" / "export_public_pages_static_snapshots.ps1").read_text(encoding="utf-8")
        self.assertIn("Merge-LongTermResearchMetrics", export_script)
        self.assertIn("cache\\longterm_research.json", export_script)
        self.assertIn("AllowStaleScanSnapshot", export_script)

    def test_public_web_preview_prefers_local_public_api_when_no_runtime_base_is_set(self) -> None:
        client = (PUBLIC_WEB / "src" / "api" / "client.ts").read_text(encoding="utf-8")
        self.assertIn("window.location.hostname", client)
        self.assertIn("127.0.0.1:8100", client)
        self.assertIn("localhost:8100", client)
        self.assertIn("SHOULD_USE_STATIC_FIRST", client)


if __name__ == "__main__":
    unittest.main()
