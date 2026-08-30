from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import run_rest_morning_pipeline as pipeline


ROOT = Path(__file__).resolve().parents[1]


class RestMorningPipelineTest(unittest.TestCase):
    def _config(self, root: Path, *, dry_run: bool = False, skip_deploy: bool = False) -> pipeline.PipelineConfig:
        env_file = root / "kiwoom.rest.env"
        env_file.write_text(
            "\n".join(
                [
                    "KIWOOM_MARKET_DATA_PROVIDER=rest",
                    "KIWOOM_REST_BASE_URL=https://api.kiwoom.com",
                    "KIWOOM_REST_APP_KEY=test-app-key",
                    "KIWOOM_REST_APP_SECRET=test-app-secret",
                    "KIWOOM_REST_LIVE_ORDERS=0",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        return pipeline.PipelineConfig(
            project_root=root,
            env_file=env_file,
            status_path=root / "tmp" / "rest_morning_pipeline.last.json",
            lock_path=root / "tmp" / "rest_morning_pipeline.lock",
            python_executable="python",
            powershell_executable="powershell",
            public_api_base="http://127.0.0.1:8100",
            pages_project_name="kiwom-public-web",
            pages_origin="https://kstockclock.com",
            expected_outbound_ip="203.0.113.10",
            allow_unverified_ip=False,
            dry_run=dry_run,
            skip_deploy=skip_deploy,
        )

    def test_stage_plan_is_rest_read_only_and_deploys_last(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            config = self._config(Path(raw_root))
            stages = pipeline.build_stage_plan(config)

        self.assertEqual(
            [stage.name for stage in stages],
            [
                "rest_daily_core",
                "rest_anomaly_core",
                "rest_scan_core",
                "rs_lead_lag_analysis",
                "longterm_research",
                "public_api_ready",
                "public_bundle",
                "public_smoke",
                "public_deploy",
            ],
        )
        commands = "\n".join(" ".join(stage.command) for stage in stages).lower()
        self.assertIn("refresh_public_longterm_daily_via_rest.py", commands)
        self.assertIn("refresh_public_scan_via_rest.py", commands)
        self.assertIn("refresh_public_anomaly_via_rest.py", commands)
        self.assertIn("ensure_public_api_server.ps1", commands)
        self.assertIn("invoke_sealed_dist_browser_smoke.ps1", commands)
        self.assertNotIn("--reuse-current-cache", commands)
        self.assertNotIn("submit_stock_order", commands)
        self.assertNotIn("account-snapshot", commands)
        self.assertNotIn("cancel", commands)

        child_env = pipeline.build_child_environment(
            config,
            {"KIWOOM_REST_APP_KEY": "key", "KIWOOM_REST_APP_SECRET": "secret"},
            base_environ={},
        )
        self.assertEqual(child_env["KIWOOM_MARKET_DATA_PROVIDER"], "rest")
        self.assertEqual(child_env["KIWOOM_REST_LIVE_ORDERS"], "0")
        self.assertEqual(child_env["KIWOOM_GATEWAY_ENABLE_LIVE_ORDERS"], "0")
        self.assertEqual(child_env["KIWOOM_RESEARCH_ONLY_API"], "1")
        self.assertEqual(child_env["KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"], "0")

    def test_public_api_ready_stage_uses_the_configured_loopback_port(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            config = pipeline.replace(self._config(Path(raw_root)), public_api_base="http://localhost:8123")
            stage = next(item for item in pipeline.build_stage_plan(config) if item.name == "public_api_ready")

        command = list(stage.command)
        self.assertEqual(command[command.index("-HostAddress") + 1], "localhost")
        self.assertEqual(command[command.index("-Port") + 1], "8123")

    def test_public_smoke_uses_a_bounded_independent_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            config = pipeline.replace(self._config(Path(raw_root)), stage_timeout_seconds=10800)
            environment = {"KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS": "601"}
            resolved = pipeline.resolve_runtime_config(config, environment)
            smoke = next(item for item in pipeline.build_stage_plan(resolved) if item.name == "public_smoke")

        self.assertEqual(smoke.timeout_seconds, 601)
        self.assertNotEqual(smoke.timeout_seconds, config.stage_timeout_seconds)
        for invalid in ("59", "1201", "not-an-int"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(pipeline.PipelineConfigurationError):
                    pipeline.resolve_runtime_config(
                        config,
                        {"KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS": invalid},
                    )

    def test_public_api_base_must_remain_loopback_http(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            config = pipeline.replace(self._config(Path(raw_root)), public_api_base="https://api.example.com")
            with self.assertRaisesRegex(pipeline.PipelineConfigurationError, "loopback HTTP origin"):
                pipeline.build_stage_plan(config)

    def test_failed_stage_stops_engine_export_and_deploy(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            config = self._config(root)
            calls: list[str] = []

            def runner(stage: pipeline.PipelineStage, _env):
                calls.append(stage.name)
                return subprocess.CompletedProcess(
                    list(stage.command),
                    7 if stage.name == "rest_anomaly_core" else 0,
                    stdout="test-app-key must be redacted",
                    stderr="test-app-secret must be redacted",
                )

            outcome = pipeline.execute_pipeline(
                config,
                runner=runner,
                ip_fetcher=lambda _url, _timeout: "203.0.113.10",
                base_environ={"CLOUDFLARE_API_TOKEN": "cloudflare-test-token"},
            )

            self.assertEqual(outcome.exit_code, 7)
            self.assertEqual(calls, ["rest_daily_core", "rest_anomaly_core"])
            payload = json.loads(config.status_path.read_text(encoding="utf-8"))
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["status"], "failed")
            self.assertEqual(payload["failed_stage"], "rest_anomaly_core")
            self.assertEqual(
                [item["status"] for item in payload["stages"]],
                ["ok", "failed", "pending", "pending", "pending", "pending", "pending", "pending", "pending"],
            )
            serialized = json.dumps(payload, ensure_ascii=False)
            self.assertNotIn("test-app-key", serialized)
            self.assertNotIn("test-app-secret", serialized)
            self.assertNotIn("cloudflare-test-token", serialized)
            self.assertFalse(list(config.status_path.parent.glob("*.tmp")))

    def test_only_collection_receives_broker_secrets_and_only_deploy_receives_cloudflare(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            config = self._config(root)
            observed: dict[str, dict[str, str]] = {}

            def runner(stage: pipeline.PipelineStage, environment):
                observed[stage.name] = dict(environment)
                return subprocess.CompletedProcess(list(stage.command), 0, stdout="", stderr="")

            outcome = pipeline.execute_pipeline(
                config,
                runner=runner,
                ip_fetcher=lambda _url, _timeout: "203.0.113.10",
                base_environ={
                    "KIWOOM_REST_APP_KEY": "broker-key",
                    "KIWOOM_REST_APP_SECRET": "broker-secret",
                    "KIWOOM_REST_ACCESS_TOKEN": "broker-token",
                    "CLOUDFLARE_API_TOKEN": "cloudflare-token",
                },
            )

        self.assertEqual(outcome.exit_code, 0)
        collection = {"rest_daily_core", "rest_anomaly_core", "rest_scan_core"}
        for name, environment in observed.items():
            with self.subTest(stage=name):
                self.assertEqual("KIWOOM_REST_APP_KEY" in environment, name in collection)
                self.assertEqual("KIWOOM_REST_APP_SECRET" in environment, name in collection)
                self.assertEqual("KIWOOM_REST_ACCESS_TOKEN" in environment, name in collection)
                self.assertEqual("CLOUDFLARE_API_TOKEN" in environment, name == "public_deploy")

    def test_dry_run_executes_no_subprocess_and_does_not_require_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            config = self._config(root, dry_run=True)
            config.env_file.unlink()

            def runner(_stage, _env):
                self.fail("dry-run must not execute subprocesses")

            outcome = pipeline.execute_pipeline(config, runner=runner, base_environ={})

            self.assertEqual(outcome.exit_code, 0)
            payload = json.loads(config.status_path.read_text(encoding="utf-8"))
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["status"], "dry_run")
            self.assertTrue(all(item["status"] == "planned" for item in payload["stages"]))

    def test_skip_deploy_keeps_collection_engine_and_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            config = self._config(Path(raw_root), skip_deploy=True)
            stages = pipeline.build_stage_plan(config)

        self.assertEqual(
            [stage.name for stage in stages],
            [
                "rest_daily_core",
                "rest_anomaly_core",
                "rest_scan_core",
                "rs_lead_lag_analysis",
                "longterm_research",
                "public_api_ready",
                "public_bundle",
            ],
        )

    def test_single_run_lock_blocks_a_second_owner(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            lock_path = Path(raw_root) / "pipeline.lock"
            with pipeline.SingleRunLock(lock_path, stale_after_seconds=3600):
                with self.assertRaises(pipeline.PipelineAlreadyRunning):
                    with pipeline.SingleRunLock(lock_path, stale_after_seconds=3600):
                        pass
            self.assertFalse(lock_path.exists())

    def test_preflight_rejects_any_live_order_enablement(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            config = self._config(Path(raw_root))
            config.env_file.write_text(
                "\n".join(
                    [
                        "KIWOOM_MARKET_DATA_PROVIDER=rest",
                        "KIWOOM_REST_BASE_URL=https://api.kiwoom.com",
                        "KIWOOM_REST_APP_KEY=unit-test-key",
                        "KIWOOM_REST_APP_SECRET=unit-test-secret",
                        "KIWOOM_REST_LIVE_ORDERS=1",
                    ]
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(pipeline.PipelineConfigurationError, "live orders"):
                pipeline.prepare_runtime_environment(
                    config,
                    base_environ={"CLOUDFLARE_API_TOKEN": "configured"},
                )

    def test_fixed_ip_mismatch_fails_before_any_stage(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            config = self._config(root)
            calls: list[str] = []

            def runner(stage, _env):
                calls.append(stage.name)
                return subprocess.CompletedProcess(list(stage.command), 0, stdout="", stderr="")

            outcome = pipeline.execute_pipeline(
                config,
                runner=runner,
                ip_fetcher=lambda _url, _timeout: "198.51.100.20",
                base_environ={"CLOUDFLARE_API_TOKEN": "configured"},
            )

            self.assertNotEqual(outcome.exit_code, 0)
            self.assertEqual(calls, [])
            payload = json.loads(config.status_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "blocked")
            self.assertEqual(payload["failed_stage"], "fixed_ip_preflight")

    def test_pipeline_env_file_supplies_expected_ip_before_any_stage(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            base = self._config(root)
            pipeline_env = root / "public_pipeline.env"
            pipeline_env.write_text(
                "KIWOOM_REST_EXPECTED_OUTBOUND_IP=203.0.113.44\n"
                "CLOUDFLARE_API_TOKEN=configured\n",
                encoding="utf-8",
            )
            config = pipeline.replace(base, pipeline_env_file=pipeline_env, expected_outbound_ip="")
            calls: list[str] = []

            def runner(stage, _env):
                calls.append(stage.name)
                return subprocess.CompletedProcess(list(stage.command), 0, stdout="", stderr="")

            outcome = pipeline.execute_pipeline(
                config,
                runner=runner,
                ip_fetcher=lambda _url, _timeout: "203.0.113.44",
                base_environ={},
            )

            self.assertEqual(outcome.exit_code, 0)
            self.assertEqual(outcome.payload["expected_outbound_ip"], "203.0.113.44")
            self.assertEqual(outcome.payload["observed_outbound_ip"], "203.0.113.44")
            self.assertEqual(calls[0], "rest_daily_core")

    def test_pipeline_env_file_can_skip_deploy_without_cloudflare_token(self) -> None:
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            base = self._config(root)
            pipeline_env = root / "public_pipeline.env"
            pipeline_env.write_text(
                "KIWOOM_REST_EXPECTED_OUTBOUND_IP=203.0.113.45\n"
                "KIWOOM_PIPELINE_SKIP_DEPLOY=1\n",
                encoding="utf-8",
            )
            config = pipeline.replace(base, pipeline_env_file=pipeline_env, expected_outbound_ip="")
            calls: list[str] = []

            def runner(stage, _env):
                calls.append(stage.name)
                return subprocess.CompletedProcess(list(stage.command), 0, stdout="", stderr="")

            outcome = pipeline.execute_pipeline(
                config,
                runner=runner,
                ip_fetcher=lambda _url, _timeout: "203.0.113.45",
                base_environ={},
            )

            self.assertEqual(outcome.exit_code, 0)
            self.assertFalse(outcome.payload["deployment_requested"])
            self.assertNotIn("public_deploy", calls)
            self.assertEqual(calls[-1], "public_bundle")

    def test_windows_server_template_keeps_orders_off_and_avoids_broker_packages(self) -> None:
        task = (ROOT / "scripts" / "register_rest_morning_task.ps1").read_text(encoding="utf-8")
        ensure = (ROOT / "scripts" / "ensure_public_api_server.ps1").read_text(encoding="utf-8")
        requirements = (ROOT / "requirements-server.txt").read_text(encoding="utf-8").lower()

        self.assertIn("New-ScheduledTaskPrincipal", task)
        self.assertIn('"NT AUTHORITY\\SYSTEM"', task)
        self.assertIn("MultipleInstances IgnoreNew", task)
        self.assertIn('"Korea Standard Time"', task)
        self.assertIn("Find-MachinePathCommand", task)
        self.assertIn("Assert-ProtectedPipelineEnv", task)
        self.assertIn('"node.exe", "npm.cmd", "npx.cmd", "git.exe", "powershell.exe"', task)
        self.assertNotIn("-StartWhenAvailable", task)
        self.assertIn('"set KIWOOM_REST_APP_KEY="', ensure)
        self.assertIn('"set KIWOOM_REST_APP_SECRET="', ensure)
        self.assertIn('"set CLOUDFLARE_API_TOKEN="', ensure)
        self.assertIn("refusing to stop non-workspace port listener", ensure)
        for forbidden in ("pyqt5", "pykiwoom", "pywin32"):
            self.assertNotIn(forbidden, requirements)


if __name__ == "__main__":
    unittest.main()
