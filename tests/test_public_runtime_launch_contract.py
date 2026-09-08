from __future__ import annotations

import asyncio
import importlib.util
import os
import unittest
from pathlib import Path
from unittest import mock

from scripts.verify_kstock_public_site_browser import _classify_replay_requests, _trace


ROOT = Path(__file__).resolve().parents[1]


class PublicRuntimeLaunchContractTest(unittest.TestCase):
    def test_worker_failure_is_reported_instead_of_waiting_for_summary_timeout(self):
        page = mock.Mock()
        page.evaluate.return_value = [{"type": "error", "message": "incompatible scoring model", "ok": False}]
        with self.assertRaisesRegex(RuntimeError, "incompatible scoring model"):
            _trace(page)
        page.evaluate.return_value = [{"type": "summary", "ok": True}]
        self.assertEqual(_trace(page), [{"type": "summary", "ok": True}])

    def _read(self, path: Path) -> str:
        self.assertTrue(path.exists(), f"missing file: {path}")
        return path.read_text(encoding="utf-8")

    def _load_public_api_module(self):
        path = ROOT / "platform" / "api" / "public_api.py"
        spec = importlib.util.spec_from_file_location("test_kiwoom_platform_public_api", path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_public_api_wrapper_uses_workspace_runtime_signature_and_port_8100(self) -> None:
        content = self._read(ROOT / "public_api.py")

        self.assertIn('_SIGNATURE_OWNER = "kiwoom-workspace-public-api"', content)
        self.assertIn('_RUNTIME_MARKER = _PROJECT_ROOT / "tmp" / "runtime_public_api_server.json"', content)
        self.assertIn('if request.url.path == "/__workspace_signature":', content)
        self.assertIn('os.environ.get("KIWOM_PUBLIC_API_PORT", "8100")', content)
        self.assertIn('Use start_public_api_server.bat or run `.venv\\\\Scripts\\\\python.exe public_api.py`.', content)

    def test_public_api_platform_entry_supports_configurable_cors_origins(self) -> None:
        content = self._read(ROOT / "platform" / "api" / "public_api.py")

        self.assertIn('os.environ.get("KIWOM_PUBLIC_API_ALLOWED_ORIGINS", "*")', content)
        self.assertIn("def _cors_origins_from_env()", content)
        self.assertIn("allow_origins=_cors_origins_from_env()", content)
        self.assertIn("lifespan=_public_api_lifespan", content)
        self.assertNotIn('@app.on_event("startup")', content)

    def test_public_api_lifespan_blocks_operator_import_without_research_only_mode(self) -> None:
        public_api_module = self._load_public_api_module()

        async def enter_lifespan() -> None:
            async with public_api_module._public_api_lifespan(public_api_module.app):
                pass

        for value in (None, "0"):
            with self.subTest(value=value), mock.patch.dict(os.environ, {}, clear=False):
                if value is None:
                    os.environ.pop("KIWOM_RESEARCH_ONLY_API", None)
                else:
                    os.environ["KIWOM_RESEARCH_ONLY_API"] = value
                with mock.patch.object(public_api_module, "_load_operator_api") as load_operator_api:
                    with self.assertRaisesRegex(RuntimeError, "KIWOM_RESEARCH_ONLY_API=1"):
                        asyncio.run(enter_lifespan())
                    load_operator_api.assert_not_called()

    def test_public_api_lifespan_loads_operator_helpers_in_research_only_mode(self) -> None:
        public_api_module = self._load_public_api_module()

        async def enter_lifespan() -> None:
            async with public_api_module._public_api_lifespan(public_api_module.app):
                pass

        with mock.patch.dict(os.environ, {"KIWOM_RESEARCH_ONLY_API": "1"}), mock.patch.object(
            public_api_module,
            "_load_operator_api",
        ) as load_operator_api:
            asyncio.run(enter_lifespan())

        load_operator_api.assert_called_once_with()

    def test_public_api_env_and_foreground_runner_exist(self) -> None:
        env_example = self._read(ROOT / "public_api.env.example")
        deploy_env_example = self._read(ROOT / "public_pages.deploy.env.example")
        runner = self._read(ROOT / "scripts" / "run_public_api_server.ps1")
        cors_check = self._read(ROOT / "scripts" / "test_public_api_cors.ps1")
        preview_script = self._read(ROOT / "scripts" / "preview_public_pages_bundle.ps1")
        stack_verify = self._read(ROOT / "scripts" / "verify_public_stack_deploy_path.ps1")
        deploy_script = self._read(ROOT / "scripts" / "deploy_public_pages_bundle.ps1")
        preflight_script = self._read(ROOT / "scripts" / "check_public_pages_preflight.ps1")
        ensure_project_script = self._read(ROOT / "scripts" / "ensure_public_pages_project.ps1")
        deploy_from_env_script = self._read(ROOT / "scripts" / "deploy_public_pages_from_env.ps1")
        login_script = self._read(ROOT / "scripts" / "start_public_pages_login.ps1")
        ensure_cloudflared = self._read(ROOT / "scripts" / "ensure_cloudflared.ps1")
        quick_tunnel_script = self._read(ROOT / "scripts" / "start_public_api_quick_tunnel.ps1")
        quick_tunnel_deploy = self._read(ROOT / "scripts" / "deploy_public_pages_quick_tunnel.ps1")

        self.assertIn("KIWOM_PUBLIC_API_HOST=0.0.0.0", env_example)
        self.assertIn("KIWOM_PUBLIC_API_PORT=8100", env_example)
        self.assertIn("KIWOM_PUBLIC_API_ALLOWED_ORIGINS=", env_example)

        for token in (
            "KIWOM_PUBLIC_API_BASE=",
            "KIWOM_PUBLIC_PAGES_PROJECT_NAME=kiwom-public-web",
            "KIWOM_PUBLIC_PAGES_ORIGIN=",
            "KIWOM_PUBLIC_PAGES_CREATE_IF_MISSING=0",
            "KIWOM_PUBLIC_PAGES_STATIC_ONLY=1",
            "KIWOM_PUBLIC_PAGES_RUNTIME_API_BASE=",
            "CLOUDFLARE_API_TOKEN=",
        ):
            self.assertIn(token, deploy_env_example)

        for token in (
            'public_api.env',
            'KIWOM_PUBLIC_API_HOST',
            'KIWOM_PUBLIC_API_PORT',
            'KIWOM_PUBLIC_API_ALLOWED_ORIGINS',
            '.venv\\Scripts\\python.exe',
            'public_api.py',
        ):
            self.assertIn(token, runner)

        for token in (
            'Access-Control-Allow-Origin',
            'Access-Control-Allow-Methods',
            'Invoke-WebRequest',
            'Origin is required.',
        ):
            self.assertIn(token, cors_check)

        for token in (
            'npm run preview -- --host $HostAddress --port $Port',
            'public-web dist was not found:',
            'PreviewUrl',
            'ProcessId',
        ):
            self.assertIn(token, preview_script)

        for token in (
            'Resolve-FreePort',
            'No free port was found starting from $PreferredPort.',
            '"wrangler", "pages", "dev", "dist"',
            'preview_root_ready',
            'preview_longterm_served',
            'preview_anomaly_served',
            'preview_alias_statuses',
            'preview_missing_route_statuses',
            '"/scanner" -ExpectedStatus 301',
            '"/anomaly" -ExpectedStatus 200',
            '"/news", "/not-a-public-route", "/stocks/999999"',
            '/__workspace_signature',
            '/api/scan/snapshot',
            '/api/longterm/summary',
            '/api/anomaly/summary',
            '-RefreshStaticSnapshots',
            'resolved_port',
            'dist_api_base_embedded',
            'public API did not become healthy on $apiBase',
        ):
            self.assertIn(token, stack_verify)

        for token in (
            "check_public_pages_preflight.ps1",
            "ensure_public_pages_project.ps1",
            "seal_public_pages_dist.py",
            "Public Pages sealed release verification failed",
            "Public Pages deploy requires a clean worktree",
            "test_public_api_cors.ps1",
            "PublicApiBase is required.",
            "RuntimeApiBase",
            "StaticOnly",
            "PagesOrigin = \"\"",
            "SkipApiChecks",
            "Invoke-WebRequest -Uri $healthUrl",
            "https://{0}.pages.dev",
            "Derived branch:",
            "wrangler",
            "pages",
            "deploy",
            "--project-name",
            "CLOUDFLARE_API_TOKEN",
            "Dry run deploy command:",
            "Cloudflare Pages deploy submitted for project:",
        ):
            self.assertIn(token, deploy_script)

        for token in (
            "wrangler whoami --json",
            "wrangler pages project list --json",
            "Cloudflare Pages project was not found:",
            "authenticated",
            "project_exists",
            "cmd.exe /d /c",
        ):
            self.assertIn(token, preflight_script)

        for token in (
            "CreateIfMissing",
            "wrangler whoami --json",
            "wrangler pages project list --json",
            "wrangler pages project create",
            "Run npx wrangler login or pass -CloudflareApiToken.",
            "created",
            "production_branch",
            "cmd.exe /d /c",
        ):
            self.assertIn(token, ensure_project_script)

        for token in (
            "public_pages.deploy.env",
            "EnvFile is required.",
            "KIWOM_PUBLIC_API_BASE is required in the deploy env file.",
            "KIWOM_PUBLIC_PAGES_RUNTIME_API_BASE",
            "KIWOM_PUBLIC_PAGES_CREATE_IF_MISSING",
            "KIWOM_PUBLIC_PAGES_SKIP_API_CHECKS",
            "KIWOM_PUBLIC_PAGES_STATIC_ONLY",
            "KIWOM_PUBLIC_PAGES_VALIDATION_PROFILE",
            "build_public_pages_bundle.ps1",
            "deploy_public_pages_bundle.ps1",
        ):
            self.assertIn(token, deploy_from_env_script)

        for token in (
            "npx wrangler login",
            "Cloudflare Wrangler login window opened.",
            "cmd.exe",
            "/k",
            "public-web package.json was not found:",
        ):
            self.assertIn(token, login_script)

        for token in (
            "winget install --id Cloudflare.cloudflared",
            "cloudflared was not found.",
            "Cloudflare.cloudflared_Microsoft.Winget.Source_8wekyb3d8bbwe",
        ):
            self.assertIn(token, ensure_cloudflared)

        for token in (
            "ensure_cloudflared.ps1",
            "ensure_public_api_server.ps1",
            "trycloudflare.com",
            "public_api_quick_tunnel.json",
            "Quick tunnel URL was not discovered from cloudflared logs.",
            "Quick tunnel health check failed:",
            "allowed_origins",
        ):
            self.assertIn(token, quick_tunnel_script)

        for token in (
            "start_public_api_quick_tunnel.ps1",
            "deploy_public_pages_bundle.ps1",
            "Quick tunnel did not return a public API URL.",
            "web-service.kiwom-public-web.pages.dev",
            "quick_tunnel_health",
        ):
            self.assertIn(token, quick_tunnel_deploy)

    def test_public_api_ensure_and_launch_scripts_point_to_public_runtime(self) -> None:
        ensure_content = self._read(ROOT / "scripts" / "ensure_public_api_server.ps1")
        launch_content = self._read(ROOT / "scripts" / "launch_public_api_app.ps1")
        pages_login_launch = self._read(ROOT / "scripts" / "launch_public_pages_login_app.ps1")
        pages_deploy_launch = self._read(ROOT / "scripts" / "launch_public_pages_deploy_app.ps1")

        for token in (
            'public_api.py',
            '/__workspace_signature',
            '/health',
            'KIWOM_PUBLIC_API_HOST',
            'KIWOM_PUBLIC_API_PORT',
            'Public API ready on http://{0}:{1}',
            'kiwoom-workspace-public-api',
            '8100',
        ):
            self.assertIn(token, ensure_content)

        for token in (
            'ensure_public_api_server.ps1',
            'http://127.0.0.1:8100/docs',
            'Kiwoom Public API',
            'KiwoomPublicApi',
        ):
            self.assertIn(token, launch_content)

        for token in (
            'start_public_pages_login.ps1',
            'Kiwoom Public Pages Login',
            'ShowErrorDialog',
            'public_pages_login_launcher.log',
        ):
            self.assertIn(token, pages_login_launch)

        for token in (
            'deploy_public_pages_from_env.ps1',
            'public_pages.deploy.env was not found.',
            'Kiwoom Public Pages Deploy',
            'public_pages_deploy_launcher.log',
        ):
            self.assertIn(token, pages_deploy_launch)

    def test_public_web_launcher_targets_public_api_and_canonical_root(self) -> None:
        content = self._read(ROOT / "scripts" / "launch_public_web_app.ps1")

        for token in (
            'ensure_public_api_server.ps1',
            'ensure_public_web_dependencies.ps1',
            'http://127.0.0.1:8100',
            'http://127.0.0.1:5174/',
            "VITE_API_BASE",
            "npm run dev -- --host 127.0.0.1 --port 5174",
            "Public web dependencies are not ready. exit_code=",
            "Kiwoom Public Web",
            "KiwoomPublicWeb",
        ):
            self.assertIn(token, content)

    def test_kstock_site_harness_is_the_canonical_predeploy_public_web_entrypoint(self) -> None:
        harness = self._read(ROOT / "scripts" / "run_kstock_site_harness.ps1")
        launcher = self._read(ROOT / "start_kstock_site_harness.bat")
        agents = self._read(ROOT / "AGENTS.md")
        workbench = self._read(ROOT / ".workbench" / "sites" / "kiwom-public-web" / "README.md")

        for token in (
            '[int]$Port = 4275',
            '[string]$Route = "/methodology?view=loan"',
            'build_public_pages_bundle.ps1',
            'export_public_pages_static_snapshots.py',
            'sync_kstock_public_bundle.py',
            'verify_kstock_public_site_browser.py',
            'https://www.kstockclock.com',
            'verified_deployed_bundle',
            'prior_local_bundle_pending_single_build_validation',
            'site_initial_weights',
            'accepted_stock_count',
            'stock_coverage_ratio',
            'minimum_coverage_ratio',
            'ConvertTo-Json -Depth 8',
            'browser_profile',
            'ValidationProfile',
            'DeploymentMode = "preview"',
            'StaticOnly = $true',
            'preview_public_pages_bundle.ps1',
            '<title>[^<]*K Stock</title>',
            'KSTOCK_PREDEPLOY_SITE',
            'public-web',
            'deployed = $false',
            'tmp\\kstock_site_harness.json',
            'open_kiwoom_app_window.ps1',
        ):
            self.assertIn(token, harness)

        self.assertNotIn("/api/simulation/shortterm/weight-grid", harness)
        self.assertNotIn("candidate weight policy/simulation base_id mismatch", harness)
        self.assertNotIn('<title>K Stock</title>', harness)
        self.assertIn("run_kstock_site_harness.ps1", launcher)
        self.assertIn("KSTOCK pre-deploy site harness", agents)
        self.assertIn("run_kstock_site_harness.ps1", workbench)
        self.assertIn("http://127.0.0.1:4275/methodology?view=loan", workbench)

    def test_kstock_site_browser_harness_checks_real_search_rs_and_worker_recompute(self) -> None:
        content = self._read(ROOT / "scripts" / "verify_kstock_public_site_browser.py")

        for token in (
            'input[aria-label="종목명 또는 코드 검색"]',
            'rs_parameter_recompute',
            'replayCount',
            'simulation_worker_recompute',
            'stock_chart_interaction',
            'different_candle_replaced_detail',
            'background_close',
            '일봉 정보 닫기',
            'central_anomaly_settings',
            'kiwom:public-parameter-settings-change',
            'preserved_routes',
            '("rs", "", "anomaly", "simulation")',
            'static_replay_network_contract',
            '--require-r2-primary',
            '"/api/simulation/"',
        ):
            self.assertIn(token, content)

    def test_replay_network_contract_accepts_verified_r2_primary(self) -> None:
        object_keys = [
            "releases/release-id/simulation/shortterm-replay-0000-a.json.gz",
            "releases/release-id/simulation/shortterm-replay-0001-b.json.gz",
        ]
        replay = {
            "path": "data/simulation/shortterm-replay-pages.json.gz",
            "r2": {"shards": [{"object_key": key} for key in object_keys]},
        }
        requests = [f"https://data.kstockclock.com/{key}" for key in object_keys]

        result = _classify_replay_requests(
            replay=replay,
            requests=requests,
            require_r2_primary=True,
        )

        self.assertEqual(result["delivery"], "r2-sharded-v1")
        self.assertEqual(result["r2_request_count"], 2)
        self.assertIsNone(result["pages_replay_request"])

    def test_replay_network_contract_allows_preview_pages_fallback_only_when_not_required(self) -> None:
        object_key = "releases/release-id/simulation/shortterm-replay-0000-a.json.gz"
        replay = {
            "path": "data/simulation/shortterm-replay-pages.json.gz",
            "r2": {"shards": [{"object_key": object_key}]},
        }
        requests = [
            f"https://data.kstockclock.com/{object_key}",
            "https://preview.example/data/simulation/shortterm-replay-pages.json.gz",
        ]

        result = _classify_replay_requests(
            replay=replay,
            requests=requests,
            require_r2_primary=False,
        )
        self.assertEqual(result["delivery"], "pages-single-v1-fallback")

        with self.assertRaisesRegex(RuntimeError, "R2 primary delivery was required"):
            _classify_replay_requests(
                replay=replay,
                requests=requests,
                require_r2_primary=True,
            )
    def test_public_web_dependency_ensure_script_can_reuse_operator_install(self) -> None:
        content = self._read(ROOT / "scripts" / "ensure_public_web_dependencies.ps1")

        for token in (
            'public-web',
            'KIWOMWEB\\node_modules',
            "New-Item -ItemType Junction",
            "Public web dependencies linked to operator install",
            "Run `cd KIWOMWEB && npm install` or `cd public-web && npm install` first.",
        ):
            self.assertIn(token, content)

    def test_public_pages_build_script_exists(self) -> None:
        content = self._read(ROOT / "scripts" / "build_public_pages_bundle.ps1")

        for token in (
            "PublicApiBase is required.",
            "RuntimeApiBase",
            "StaticOnly",
            "VITE_API_BASE",
            "npm run build",
            "Public Pages bundle ready:",
        ):
            self.assertIn(token, content)

    def test_public_pages_deploy_script_exists(self) -> None:
        content = self._read(ROOT / "scripts" / "deploy_public_pages_bundle.ps1")

        for token in (
            "ProjectName = \"kiwom-public-web\"",
            "PagesOrigin = \"\"",
            "CloudflareApiToken",
            "SkipApiChecks",
            "DryRun",
            "build_public_pages_bundle.ps1",
            "check_public_pages_preflight.ps1",
            "ensure_public_pages_project.ps1",
            "CreateProjectIfMissing",
            "ProductionBranch = \"main\"",
            "Get-GitText",
            "npx",
            "wrangler",
            "pages",
            "deploy",
            "dist",
            "--project-name",
        ):
            self.assertIn(token, content)

    def test_public_pages_preflight_script_exists(self) -> None:
        content = self._read(ROOT / "scripts" / "check_public_pages_preflight.ps1")

        for token in (
            "ProjectName = \"kiwom-public-web\"",
            "CloudflareApiToken",
            "wrangler whoami --json",
            "wrangler pages project list --json",
            "ConvertFrom-Json",
            "project_exists",
        ):
            self.assertIn(token, content)

    def test_public_pages_project_ensure_script_exists(self) -> None:
        content = self._read(ROOT / "scripts" / "ensure_public_pages_project.ps1")

        for token in (
            "ProjectName = \"kiwom-public-web\"",
            "ProductionBranch = \"main\"",
            "CompatibilityDate",
            "CreateIfMissing",
            "wrangler pages project create",
            "Cloudflare Pages project was not found:",
        ):
            self.assertIn(token, content)

    def test_public_pages_deploy_env_and_login_helpers_exist(self) -> None:
        deploy_env = self._read(ROOT / "public_pages.deploy.env.example")
        deploy_from_env = self._read(ROOT / "scripts" / "deploy_public_pages_from_env.ps1")
        login_script = self._read(ROOT / "scripts" / "start_public_pages_login.ps1")

        for token in (
            "KIWOM_PUBLIC_API_BASE=",
            "KIWOM_PUBLIC_PAGES_PROJECT_NAME=kiwom-public-web",
            "KIWOM_PUBLIC_PAGES_PRODUCTION_BRANCH=main",
        ):
            self.assertIn(token, deploy_env)

        for token in (
            "public_pages.deploy.env",
            "KIWOM_PUBLIC_API_BASE is required in the deploy env file.",
            "CreateProjectIfMissing",
            "SkipApiChecks",
        ):
            self.assertIn(token, deploy_from_env)

        for token in (
            "npx wrangler login",
            "Cloudflare Wrangler login window opened.",
            "cmd.exe",
        ):
            self.assertIn(token, login_script)

    def test_public_bat_entrypoints_use_public_launch_wrappers(self) -> None:
        public_api_bat = self._read(ROOT / "start_public_api_server.bat")
        public_web_bat = self._read(ROOT / "start_public_web_app.bat")
        public_pages_login_bat = self._read(ROOT / "start_public_pages_login.bat")
        public_pages_deploy_bat = self._read(ROOT / "start_public_pages_deploy.bat")

        self.assertIn("launch_public_api_app.ps1", public_api_bat)
        self.assertIn("-ShowErrorDialog", public_api_bat)
        self.assertIn("launch_public_web_app.ps1", public_web_bat)
        self.assertIn("KIWOM_PUBLIC_API_URL=http://127.0.0.1:8100", public_web_bat)
        self.assertIn("-ShowErrorDialog", public_web_bat)
        self.assertIn("launch_public_pages_login_app.ps1", public_pages_login_bat)
        self.assertIn("-ShowErrorDialog", public_pages_login_bat)
        self.assertIn("launch_public_pages_deploy_app.ps1", public_pages_deploy_bat)
        self.assertIn("PUBLIC_PAGES_ENV_FILE", public_pages_deploy_bat)
        self.assertIn("-ShowErrorDialog", public_pages_deploy_bat)


if __name__ == "__main__":
    unittest.main()
