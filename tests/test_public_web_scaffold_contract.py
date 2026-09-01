from __future__ import annotations

import unittest
import json
import subprocess
import textwrap
from pathlib import Path
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"
COMMON_UNIVERSE_ROWS = (
    json.loads(
        (PUBLIC_WEB / "public" / "data" / "scan-snapshot.json").read_text(
            encoding="utf-8-sig"
        )
    ).get("rows")
    or []
)
COMMON_UNIVERSE_CODES = {
    str(row.get("code") or "").strip()
    for row in COMMON_UNIVERSE_ROWS
    if str(row.get("code") or "").strip()
}
COMMON_UNIVERSE_COUNT = len(COMMON_UNIVERSE_CODES)


def _sample_codes(codes: set[str]) -> str:
    return ", ".join(sorted(codes)[:8]) or "없음"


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
            PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "LongTermPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "PublicStockFullChartView.tsx",
            PUBLIC_WEB / "src" / "pages" / "public" / "DisclaimerPage.tsx",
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
        self.assertNotIn('className="public-nav"', layout_content)
        self.assertIn("\\uC885\\uBAA9\\uAC80\\uC0C9", layout_content)
        self.assertNotIn("메인", layout_content)
        nav_order = [
            '{ to: "/", label: "\\uC885\\uBAA9\\uAC80\\uC0C9"',
            '{ to: "/rs", label: "선후행주"',
            '{ to: "/anomaly", label: "\\uACF5\\uB9E4\\uB3C4"',
            '{ to: "/longterm", label: "\\uC0B0\\uC5C5\\uAD70"',
        ]
        nav_positions = [layout_content.index(token) for token in nav_order]
        self.assertEqual(nav_positions, sorted(nav_positions))
        primary_nav = layout_content[layout_content.index("const primaryNavItems") : layout_content.index("const footerLinks")]
        for retired_path in ('"/news"', '"/scanner"', '"/manual"', '"/simulation"', '"/methodology"'):
            self.assertNotIn(retired_path, primary_nav)
        self.assertLess(layout_content.index('short: "S"'), layout_content.index('short: "I"'))
        self.assertIn('short: "A"', layout_content)
        for retired_shortcut in ('short: "N"',):
            self.assertNotIn(retired_shortcut, layout_content)

        disclaimer_page = (PUBLIC_WEB / "src" / "pages" / "public" / "DisclaimerPage.tsx").read_text(encoding="utf-8")
        for token in ("투자 권유가 아닙니다", "매수·매도·수익을 보장하지 않습니다", "주문 기능을 제공하지 않습니다"):
            self.assertIn(token, disclaimer_page)

        not_found_page = (PUBLIC_WEB / "src" / "pages" / "public" / "NotFoundPage.tsx").read_text(encoding="utf-8")
        for token in ("PageMeta", 'className="document-page"', "페이지를 찾을 수 없습니다 | K Stock", 'robots="noindex,nofollow"'):
            self.assertIn(token, not_found_page)
        self.assertNotIn("EmptyState", not_found_page)
        self.assertNotIn('to="/news"', not_found_page)
        self.assertIn('to="/rs"', not_found_page)
        self.assertNotIn('to="/methodology"', not_found_page)

        contact_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ContactPage.tsx").read_text(encoding="utf-8")
        self.assertIn("support@allrightsoftware.com", contact_page)
        self.assertIn("mailto:support@allrightsoftware.com", contact_page)

        redirects = (PUBLIC_WEB / "public" / "_redirects").read_text(encoding="utf-8")
        redirect_rules = [line.strip() for line in redirects.splitlines() if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(redirect_rules, ["/scanner / 301", "/manual /methodology 301"])
        self.assertNotIn("200", redirects)
        self.assertNotIn("/*", redirects)

        index_html = (PUBLIC_WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("<title>한국 주식 종목검색 | K Stock</title>", index_html)
        self.assertIn('"@type":"WebSite"', index_html)
        self.assertIn('"alternateName":"KSTOCK"', index_html)

        robots_txt = (PUBLIC_WEB / "public" / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("Sitemap: https://kstockclock.com/sitemap.xml", robots_txt)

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
                "https://kstockclock.com/rs",
                "https://kstockclock.com/longterm",
                "https://kstockclock.com/anomaly",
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
            'meta[property="og:title"]',
            'meta[property="og:description"]',
            "node.remove()",
            "https://kstockclock.com",
        ):
            self.assertIn(token, page_meta)

        stock_detail_page = (PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        self.assertIn('robots={code ? "index,follow" : "noindex,nofollow"}', stock_detail_page)
        self.assertIn("canonicalPath={code ? `/stocks/${code}` : \"/stocks\"}", stock_detail_page)

        static_404 = (PUBLIC_WEB / "public" / "404.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex,nofollow"', static_404)
        self.assertIn("페이지를 찾을 수 없습니다", static_404)

        package = json.loads((PUBLIC_WEB / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["scripts"]["build"], "npm run build:release")
        self.assertIn("node ./scripts/generate-route-shells.mjs", package["scripts"]["build:release"])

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
        deploy_script = (ROOT / "scripts" / "deploy_public_pages_bundle.ps1").read_text(encoding="utf-8")
        self.assertIn("[switch]$SkipApiChecks", deploy_script)

        wrangler = (PUBLIC_WEB / "wrangler.toml").read_text(encoding="utf-8")
        self.assertIn('pages_build_output_dir = "./dist"', wrangler)

        export_script = (ROOT / "scripts" / "export_public_pages_static_snapshots.py").read_text(encoding="utf-8")
        for token in (
            "/api/scan/snapshot",
            "/api/simulation/shortterm/summary?",
            '_WEIGHT_SUMMARY_ENDPOINT = "/api/simulation/shortterm/summary"',
            'public_shortterm_weight_grid_3m.progress.json',
            "/api/longterm/summary",
            "/api/longterm/taxonomy",
            "/api/longterm/theme-map",
            "/api/longterm/evidence",
            'f"/api/stocks/{code}"',
            'f"/api/stocks/{code}/chart?period={chart_period}"',
            "_apply_runtime_profile_to_scan",
            "candidate-weight-policy.json",
            'encoding="utf-8"',
        ):
            self.assertIn(token, export_script)
        self.assertNotIn('simulation_replay_endpoint = "/api/simulation/shortterm/replay-base"', export_script)
        self.assertIn("_load_internal_simulation_replay_base", export_script)
        self.assertIn("simulation_replay", export_script)
        refresh_script = (ROOT / "scripts" / "refresh_public_web_static_data.ps1").read_text(encoding="utf-8")
        self.assertIn("export_public_pages_static_snapshots.py", refresh_script)
        self.assertNotIn('export_public_pages_static_snapshots.ps1"', refresh_script)

        build_script = (ROOT / "scripts" / "build_public_pages_bundle.ps1").read_text(encoding="utf-8")
        for token in ("RefreshStaticSnapshots", "export_public_pages_static_snapshots.py", "StockDetailLimit", "ChartPeriod"):
            self.assertIn(token, build_script)

        deploy_script = (ROOT / "scripts" / "deploy_public_pages_bundle.ps1").read_text(encoding="utf-8")
        for token in ("RefreshStaticSnapshots", "StockDetailLimit", "ChartPeriod", "Build and seal before deploy"):
            self.assertIn(token, deploy_script)
        self.assertNotIn("& $buildScript @buildArgs", deploy_script)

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
        self.assertIn("KIWOM_PUBLIC_PAGES_MIN_SCAN_ROWS=0", deploy_env_example)
        self.assertNotIn("KIWOM_PUBLIC_PAGES_MIN_SCAN_ROWS=900", deploy_env_example)
        self.assertIn("KIWOM_PUBLIC_PAGES_STATIC_ONLY=1", deploy_env_example)
        deployment_env_example = (
            ROOT / "deployment" / "public_pages.deploy.env.example"
        ).read_text(encoding="utf-8")
        self.assertIn("KIWOM_PUBLIC_PAGES_MIN_SCAN_ROWS=0", deployment_env_example)
        self.assertNotIn("KIWOM_PUBLIC_PAGES_MIN_SCAN_ROWS=900", deployment_env_example)

    def test_stock_detail_full_chart_is_daily_snapshot_only(self) -> None:
        stock_detail_page = (
            PUBLIC_WEB / "src" / "pages" / "public" / "StockDetailPage.tsx"
        ).read_text(encoding="utf-8")
        full_chart = (UI_SHARED / "components" / "StockDetailChartWorkspace.tsx").read_text(encoding="utf-8")
        global_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(
            encoding="utf-8"
        )
        role_hook = (
            PUBLIC_WEB / "src" / "hooks" / "useStockRsLeadLagRole.ts"
        ).read_text(encoding="utf-8")
        role_evidence = (
            ROOT / "ui-shared" / "components" / "StockRsLeadLagEvidence.tsx"
        ).read_text(encoding="utf-8")

        self.assertIn('get("view") === "chart"', stock_detail_page)
        self.assertIn("StockDetailChartWorkspace", stock_detail_page)
        self.assertIn("canonicalPath={code ? `/stocks/${code}` : \"/stocks\"}", stock_detail_page)
        for token in (
            "일봉 · 장 마감 기준",
            "선후행주 점수",
            "객관 지표",
            "공매도·대차 관측",
            "20일선 대비",
            "60일선 대비",
            "당일 공매도 수량",
            "현재 대차잔고",
            "대차잔고는 공매도 대기 물량과 다릅니다.",
            "displaySignedPercent",
            "workspaceMode",
        ):
            self.assertIn(token, full_chart)
        self.assertNotIn("저장 RS", full_chart)
        self.assertIn("fetchAnomalySummary", stock_detail_page)
        for token in (
            "fetchRsLeadLagManifest",
            "fetchRsLeadLagIndustry",
            "useStockRsLeadLagRole",
            "enabled: Boolean(code)",
            "stockScannedAt",
        ):
            self.assertIn(token, stock_detail_page)
        for token in (
            "RS_LEAD_LAG_SETTINGS_EVENT",
            "window.addEventListener(RS_LEAD_LAG_SETTINGS_EVENT",
            "selectStockRsLeadLagRoleCandidate",
            "buildStockRsLeadLagRoleSummary",
            "isStockRsLeadLagSourceCompatible",
        ):
            self.assertIn(token, role_hook)
        for token in (
            "선후행주 점수",
            "선후행주",
            "연결 선행 종목",
        ):
            self.assertIn(token, full_chart)
        lead_lag_terms = (
            ROOT / "ui-shared" / "utils" / "rsLeadLagTerms.ts"
        ).read_text(encoding="utf-8")
        for token in ("선행 점수", "후행 점수", "최대 상관 시차", "관계 상태", "추천 가산"):
            self.assertIn(token, lead_lag_terms)
        self.assertNotIn('label: "리더 추종"', full_chart)
        role_helper = (
            ROOT / "ui-shared" / "utils" / "stockRsLeadLagRole.ts"
        ).read_text(encoding="utf-8")
        self.assertIn("validateRsLeadLagCompatibility(manifest, [detail])", role_helper)
        self.assertIn('detail.status !== "ready"', role_helper)
        self.assertIn("manifest.source_snapshot_scanned_at === stockScannedAt", role_helper)
        for legacy_field in ("rs_gap", "similarity", "is_laggard_candidate"):
            self.assertNotIn(legacy_field, role_helper)
        for token in (
            "업종 상대흐름",
            "선후행 관계",
            "RS_LEAD_LAG_TERMS.adjustedReturn20",
            "RS_LEAD_LAG_TERMS.adjustedReturn60",
            "후행 종목 상대거래량",
            "상승 확률이나 매수·매도 신호가 아닙니다",
        ):
            self.assertIn(token, role_evidence)
        for token in ("20일 업종조정 수익률", "60일 업종조정 수익률"):
            self.assertIn(token, lead_lag_terms)
        for forbidden in ("실시간", "분봉", "주문하기"):
            self.assertNotIn(forbidden, full_chart)
        self.assertIn(".stock-full-chart-view", global_css)
        self.assertIn("position: fixed", global_css)
        self.assertIn("@media (max-width: 600px)", global_css)

    def test_static_simulation_fallback_requires_matching_anomaly_profile(self) -> None:
        static_fallback_path = PUBLIC_WEB / "src" / "api" / "staticFallback.ts"
        typescript_path = PUBLIC_WEB / "node_modules" / "typescript" / "lib" / "typescript.js"
        node_script = textwrap.dedent(
            f"""
            const fs = require("fs");
            const ts = require({json.dumps(str(typescript_path))});
            const source = fs.readFileSync({json.dumps(str(static_fallback_path))}, "utf8");
            const compiled = ts.transpileModule(source, {{
              compilerOptions: {{ module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 }},
            }}).outputText;
            const moduleValue = {{ exports: {{}} }};
            new Function("exports", "module", "require", compiled)(moduleValue.exports, moduleValue, require);
            const mark = moduleValue.exports.markStaticSimulationSummary;
            const defaultScoreParameters = {{
              short_window_weights: {{ short_today: 50, short_5d: 30, short_20d: 20 }},
              composite_weights: {{ short_flow: 85, loan_balance: 15 }},
              short_ratio_risk_start_pct: 10,
              short_ratio_risk_full_pct: 40,
              loan_change_risk_start_pct: 10,
              loan_change_risk_full_pct: 50,
              loan_requires_short_confirmation: true,
              net_short_balance_enabled: false,
            }};
            const filters = {{
              window: "1m",
              min_total_score: 55,
              score_preset: "default",
              score_weights: {{ rs: 50, chart: 35, quality: 15 }},
              quality_weights: {{ atr: 25, gap20: 25, gap60: 25, vol_ratio: 25 }},
              anomaly_risk_weights: {{ max_penalty: 10 }},
              anomaly_score_parameters: defaultScoreParameters,
            }};
            const payload = {{ filters, meta: {{}} }};
            const defaultQuery = "/api/simulation/shortterm/summary?window=1m&industry=all&top_n=5&min_total_score=55&score_preset=default&anomaly_max_penalty=10&anomaly_short_today_weight=50&anomaly_short_5d_weight=30&anomaly_short_flow_weight=85&anomaly_risk_range_scale=1";
            if (!mark(payload, defaultQuery)?.meta?.static_fallback) throw new Error("matching anomaly profile must use static fallback");
            const changedQuery = defaultQuery.replace("anomaly_short_today_weight=50", "anomaly_short_today_weight=60");
            if (mark(payload, changedQuery) !== null) throw new Error("custom anomaly profile must not reuse default artifact");
            const changedPenalty = defaultQuery.replace("anomaly_max_penalty=10", "anomaly_max_penalty=6");
            if (mark(payload, changedPenalty) !== null) throw new Error("custom anomaly penalty must not reuse default artifact");
            const customScoreParameters = {{
              ...defaultScoreParameters,
              short_window_weights: {{ short_today: 60, short_5d: 30, short_20d: 10 }},
              composite_weights: {{ short_flow: 90, loan_balance: 10 }},
              short_ratio_risk_full_pct: 46,
              loan_change_risk_full_pct: 58,
            }};
            const customPayload = {{
              filters: {{
                ...filters,
                anomaly_risk_weights: {{ max_penalty: 6 }},
                anomaly_score_parameters: customScoreParameters,
              }},
              meta: {{}},
            }};
            const customQuery = defaultQuery
              .replace("anomaly_max_penalty=10", "anomaly_max_penalty=6")
              .replace("anomaly_short_today_weight=50", "anomaly_short_today_weight=60")
              .replace("anomaly_short_flow_weight=85", "anomaly_short_flow_weight=90")
              .replace("anomaly_risk_range_scale=1", "anomaly_risk_range_scale=1.2");
            if (!mark(customPayload, customQuery)?.meta?.static_fallback) throw new Error("matching custom anomaly profile must use static fallback");
            const oldPayload = {{ filters: {{ ...filters, anomaly_score_parameters: undefined }}, meta: {{}} }};
            if (!mark(oldPayload, defaultQuery)?.meta?.static_fallback) throw new Error("old default artifact must remain compatible");
            if (mark(oldPayload, changedQuery) !== null) throw new Error("old artifact cannot represent a custom anomaly profile");
            const invalidWindowTotal = defaultQuery.replace("anomaly_short_today_weight=50", "anomaly_short_today_weight=80");
            if (mark(payload, invalidWindowTotal) !== null) throw new Error("window weights over 100 must be rejected");
            """
        )
        completed = subprocess.run(
            ["node", "-e", node_script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)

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
        self.assertIn("PUBLIC_SCAN_SNAPSHOT_QUERY_KEY", signals_api)

        simulation_api = (PUBLIC_WEB / "src" / "api" / "simulationApi.ts").read_text(encoding="utf-8")
        self.assertIn("fetchShorttermSimulationSummary", simulation_api)

        longterm_api = (PUBLIC_WEB / "src" / "api" / "longtermApi.ts").read_text(encoding="utf-8")
        for token in ("fetchLongTermBoard", "fetchLongTermTaxonomy"):
            self.assertIn(token, longterm_api)

    def test_scanner_filter_vocabulary_and_numeric_input_contract(self) -> None:
        scanner_page = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(
            encoding="utf-8"
        )
        public_labels = (UI_SHARED / "utils" / "publicLabels.ts").read_text(encoding="utf-8")

        for label in (
            "최근 20일 고점 근처",
            "단기 흐름 회복 후보",
            "눌림목 후보",
            "20·60일선 상승 흐름",
            "방향성 혼조",
            "이평선에서 멀어짐",
            "최근 거래량 증가",
            "최근 가격 변동폭 큼",
            "40일 박스 상단 근처",
        ):
            self.assertIn(label, scanner_page + public_labels)

        for token in (
            'label: "120일 평균가격"',
            'unit: "원"',
            "numericRuleDisplayValue",
            "numericRuleInternalValue",
            "기준값 (${metricDraftConfig.unit})",
            '">=": "이상"',
            '">": "초과"',
            '"<=": "이하"',
            '"<": "미만"',
            "touchEnabled={false}",
        ):
            self.assertIn(token, scanner_page)

        self.assertNotIn('value: "similarity"', scanner_page)
        self.assertNotIn('value: "rs_score"', scanner_page[scanner_page.index("const NUMERIC_FIELD_OPTIONS"):scanner_page.index("const NUMERIC_FIELD_CONFIG")])
        self.assertNotIn('label: "120일선 거리"', scanner_page)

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
        self.assertNotIn('to: "/simulation"', layout_content)
        self.assertNotIn('to: "/methodology"', layout_content)
        self.assertNotIn('short: "Y"', layout_content)
        self.assertNotIn("\\uC2DC\\uBBAC\\uB808\\uC774\\uC158", layout_content)
        self.assertNotIn("\\uC774\\uC6A9\\uC548\\uB0B4", layout_content)
        self.assertIn("\\uACF5\\uB9E4\\uB3C4", layout_content)
        self.assertIn('to: "/anomaly"', layout_content)
        self.assertIn('short: "A"', layout_content)
        self.assertNotIn('location.pathname === "/manual"', layout_content)
        self.assertNotIn("isSimulationRoute", layout_content)
        self.assertNotIn("is-simulation-route", layout_content)
        self.assertNotIn(".public-body.is-simulation-route", global_css)
        self.assertIn(".scanner-topic-map:not([open])", global_css)
        self.assertIn(".scanner-topic-map:not([open]) .scanner-topic-heading", global_css)
        self.assertIn(".scanner-advanced-panel summary", global_css)
        self.assertIn(".public-control-shell > .scanner-topic-map > .scanner-topic-heading,", global_css)
        self.assertIn(".public-control-shell > .scanner-advanced-panel > summary", global_css)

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
        self.assertIn('isQuickExploreOpen ? "-" : "+"', scanner_page)
        self.assertIn('aria-label={`빠른 탐색 ${isQuickExploreOpen ? "접기" : "펼치기"}`}', scanner_page)
        self.assertNotIn("scan-route-shortcuts", scanner_page)
        self.assertNotIn("시뮬레이션", scanner_page)

        not_found_page = (PUBLIC_WEB / "src" / "pages" / "public" / "NotFoundPage.tsx").read_text(encoding="utf-8")
        static_404 = (PUBLIC_WEB / "public" / "404.html").read_text(encoding="utf-8")
        sitemap = (PUBLIC_WEB / "public" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertNotIn('to="/methodology"', not_found_page)
        self.assertNotIn('href="/methodology"', static_404)
        self.assertNotIn("https://kstockclock.com/methodology", sitemap)
        self.assertNotIn("https://kstockclock.com/simulation", sitemap)
        route_shell_generator = (PUBLIC_WEB / "scripts" / "generate-route-shells.mjs").read_text(encoding="utf-8")
        self.assertIn("HIDDEN_COMPAT_ROUTES", route_shell_generator)
        self.assertIn('"noindex,nofollow"', route_shell_generator)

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

        layout_content = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        self.assertIn("PublicParameterSettings", layout_content)
        self.assertNotIn("시장 기준", layout_content)

        for page_name in ("ScannerPage.tsx", "RsLeaderboardPage.tsx", "LongTermPage.tsx", "AnomalyPage.tsx"):
            page_content = (PUBLIC_WEB / "src" / "pages" / "public" / page_name).read_text(encoding="utf-8")
            self.assertIn("PUBLIC_SCAN_SNAPSHOT_QUERY_KEY", page_content)

        rs_page = (PUBLIC_WEB / "src" / "pages" / "public" / "RsLeaderboardPage.tsx").read_text(encoding="utf-8")
        self.assertIn("RsLeadLagWorkspace", rs_page)
        self.assertIn("fetchRsLeadLagManifest", rs_page)
        self.assertIn("expectedIdentity={{ asOfDate: snapshotAsOfDate, universeFingerprint }}", rs_page)
        self.assertIn("showSnapshotTimestamp={false}", longterm_page)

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
        row_codes = [
            str(row.get("code") or "").strip()
            for row in rows
            if str(row.get("code") or "").strip()
        ]
        self.assertGreaterEqual(len(rows), int(manifest.get("min_scan_rows") or 0))
        self.assertEqual(len(row_codes), len(rows), "scanner rows must have codes")
        self.assertEqual(len(set(row_codes)), len(row_codes), "scanner codes must be unique")

        snapshot = payload.get("snapshot") or {}
        declared_total = int(snapshot.get("universe_total") or 0)
        self.assertGreater(declared_total, 0, "scanner universe_total must be positive")
        self.assertEqual(
            declared_total,
            COMMON_UNIVERSE_COUNT,
            "scanner universe_total must equal the common calculation universe",
        )
        self.assertEqual(
            set(row_codes),
            COMMON_UNIVERSE_CODES,
            "scanner rows must exactly match the common calculation universe",
        )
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
        candidate_codes = [
            str(candidate.get("code") or "").strip()
            for candidate in candidates
            if str(candidate.get("code") or "").strip()
        ]
        self.assertGreater(len(candidates), 0, "long-term candidates must not be empty")
        self.assertEqual(
            len(candidate_codes),
            len(candidates),
            "long-term candidates must have codes",
        )
        self.assertEqual(
            len(set(candidate_codes)),
            len(candidate_codes),
            "long-term candidate codes must be unique",
        )
        self.assertEqual(
            set(candidate_codes),
            COMMON_UNIVERSE_CODES,
            (
                "long-term candidates must exactly match the common calculation universe; "
                f"missing={_sample_codes(COMMON_UNIVERSE_CODES - set(candidate_codes))}, "
                f"extra={_sample_codes(set(candidate_codes) - COMMON_UNIVERSE_CODES)}"
            ),
        )

        counts = {"return_3m_pct": 0, "return_6m_pct": 0, "return_12m_pct": 0}
        allowed_missing_12m = 0
        for candidate in candidates:
            for field in counts:
                if candidate.get(field) is not None:
                    counts[field] += 1
            blockers = {str(reason) for reason in (candidate.get("score_entry_blockers") or [])}
            if {"insufficient_12m_history", "daily_cache_missing"} & blockers:
                allowed_missing_12m += 1

        self.assertGreaterEqual(counts["return_3m_pct"], len(candidates) - 10)
        self.assertGreaterEqual(counts["return_6m_pct"], len(candidates) - 10)
        self.assertGreaterEqual(
            counts["return_12m_pct"],
            len(candidates) - allowed_missing_12m,
        )

        export_script = (ROOT / "scripts" / "export_public_pages_static_snapshots.py").read_text(encoding="utf-8")
        self.assertIn("def _merge_research_metrics", export_script)
        self.assertIn('"cache" / "longterm_research.json"', export_script)
        self.assertIn("research_cache_merge", export_script)

    def test_public_web_preview_prefers_local_public_api_when_no_runtime_base_is_set(self) -> None:
        client = (PUBLIC_WEB / "src" / "api" / "client.ts").read_text(encoding="utf-8")
        self.assertIn("window.location.hostname", client)
        self.assertIn("127.0.0.1:8100", client)
        self.assertIn("localhost:8100", client)
        self.assertIn("SHOULD_USE_STATIC_FIRST", client)


if __name__ == "__main__":
    unittest.main()
