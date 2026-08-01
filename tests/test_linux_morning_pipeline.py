from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import run_linux_morning_pipeline as pipeline


class LinuxMorningPipelineContractTest(unittest.TestCase):
    def test_progress_lines_are_normalized_for_live_status(self) -> None:
        progress = pipeline._progress_from_line(
            json.dumps(
                {
                    "progress": True,
                    "stage": "daily_bars",
                    "processed": 100,
                    "total": 937,
                    "refreshed": 98,
                    "failed": 0,
                    "last_code": "005930",
                }
            ),
            "rest_daily_core",
        )
        self.assertIsNotNone(progress)
        assert progress is not None
        self.assertEqual(progress["processed"], 100)
        self.assertEqual(progress["total"], 937)
        self.assertEqual(progress["completed"], 98)
        self.assertEqual(pipeline._progress_display(progress), "[progress] daily_bars: 100/937 completed=98 failed=0 last=005930")

    def test_run_stage_streams_and_persists_progress_before_completion(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            status_path = root / "status.json"
            log_path = root / "stage.log"
            status = {"ok": False, "status": "running", "stages": {}}
            command = [
                sys.executable,
                "-c",
                "import json; print(json.dumps({'progress': True, 'stage': 'scan', 'processed': 100, 'total': 200, 'completed': 99, 'failed': 1, 'last_code': '005930'}), flush=True); print(json.dumps({'progress': True, 'stage': 'scan', 'processed': 200, 'total': 200, 'completed': 198, 'failed': 2, 'last_code': '000660'}), flush=True)",
            ]
            pipeline._run_stage(
                "test_stage",
                command,
                cwd=root,
                environment=dict(os.environ),
                status=status,
                status_path=status_path,
                timeout_seconds=30,
                log_path=log_path,
            )
            payload = json.loads(status_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["progress"]["processed"], 200)
            self.assertEqual(payload["progress"]["status"], "completed")
            self.assertIn('"processed": 100', log_path.read_text(encoding="utf-8"))

    def test_runtime_validation_requires_official_rest_origin_and_deploy_token(self) -> None:
        environment = {
            "KIWOM_MARKET_DATA_PROVIDER": "rest",
            "KIWOM_REST_APP_KEY": "app-key",
            "KIWOM_REST_APP_SECRET": "app-secret",
            "KIWOM_REST_BASE_URL": "https://api.kiwoom.com",
            "KIWOM_PIPELINE_STAGE_TIMEOUT_SECONDS": "120",
        }
        self.assertEqual(
            pipeline._validate_runtime_environment(
                environment,
                public_api_base="http://127.0.0.1:8100",
                skip_deploy=True,
            ),
            120,
        )
        with self.assertRaisesRegex(RuntimeError, "official Kiwoom HTTPS"):
            pipeline._validate_runtime_environment(
                {**environment, "KIWOM_REST_BASE_URL": "http://example.invalid"},
                public_api_base="http://127.0.0.1:8100",
                skip_deploy=True,
            )
        with self.assertRaisesRegex(RuntimeError, "CLOUDFLARE_API_TOKEN"):
            pipeline._validate_runtime_environment(
                environment,
                public_api_base="http://127.0.0.1:8100",
                skip_deploy=False,
            )

    def test_non_public_stages_do_not_receive_broker_or_cloudflare_secrets(self) -> None:
        environment = {
            "KIWOM_REST_APP_KEY": "app-key",
            "KIWOM_REST_APP_SECRET": "app-secret",
            "KIWOM_REST_ACCESS_TOKEN": "access-token",
            "CLOUDFLARE_API_TOKEN": "cloudflare-token",
            "SAFE_VALUE": "kept",
        }
        sanitized = pipeline._without_secrets(environment)
        self.assertEqual(sanitized, {"SAFE_VALUE": "kept"})
        deploy_environment = pipeline._without_secrets(environment, include_cloudflare=True)
        self.assertEqual(deploy_environment, {"CLOUDFLARE_API_TOKEN": "cloudflare-token", "SAFE_VALUE": "kept"})

    def test_dry_run_includes_build_quality_and_optional_deploy_stages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            rest_env = root / "kiwoom.rest.env"
            pipeline_env = root / "public_pipeline.env"
            rest_env.write_text("KIWOM_REST_APP_KEY=placeholder\nKIWOM_REST_APP_SECRET=placeholder\n", encoding="utf-8")
            pipeline_env.write_text("KIWOM_PIPELINE_SKIP_DEPLOY=1\n", encoding="utf-8")
            args = argparse.Namespace(
                project_root=root,
                rest_env_file=rest_env,
                pipeline_env_file=pipeline_env,
                public_api_base="",
                deployment_mode="production",
                status_path=root / "status.json",
                reuse_current_cache=False,
                skip_deploy=False,
                dry_run=True,
            )
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(pipeline.run_pipeline(args), 0)
            payload = pipeline.json.loads((root / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "dry_run")
            self.assertEqual(
                payload["planned_stages"],
                [
                    "rest_daily_core",
                    "rest_anomaly_core",
                    "rest_scan_core",
                    "longterm_research",
                    "public_static_export",
                    "public_web_build",
                    "public_bundle_quality",
                ],
            )
            self.assertNotIn("public_deploy", payload["planned_stages"])

    def test_production_source_guard_records_public_deploy_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            rest_env = root / "kiwoom.rest.env"
            pipeline_env = root / "public_pipeline.env"
            status_path = root / "status.json"
            rest_env.write_text("", encoding="utf-8")
            pipeline_env.write_text("", encoding="utf-8")
            argv = [
                "run_linux_morning_pipeline.py",
                "--project-root",
                str(root),
                "--rest-env-file",
                str(rest_env),
                "--pipeline-env-file",
                str(pipeline_env),
                "--public-api-base",
                "http://127.0.0.1:8100",
                "--status-path",
                str(status_path),
            ]
            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                sys,
                "argv",
                argv,
            ), mock.patch.object(
                pipeline,
                "_validate_runtime_environment",
                return_value=120,
            ), mock.patch.object(
                pipeline,
                "_validate_secret_file",
            ), mock.patch.object(
                pipeline,
                "_fixed_ip_preflight",
                return_value="127.0.0.1",
            ), mock.patch.object(
                pipeline,
                "_public_effective_counts",
                return_value=(937, 937, 937),
            ), mock.patch.object(
                pipeline,
                "load_tradable_core_codes",
                return_value=[f"{index:06d}" for index in range(937)],
            ), mock.patch.object(
                pipeline,
                "filter_public_codes",
                side_effect=lambda codes: list(codes),
            ), mock.patch.object(
                pipeline,
                "validate_anomaly_premarket_data",
                side_effect=RuntimeError("receipt missing"),
            ), mock.patch.object(
                pipeline,
                "write_anomaly_premarket_receipt",
                return_value={
                    "as_of_date": "2026-07-17",
                    "snapshot_id": "snapshot",
                    "universe_count": 937,
                    "universe_fingerprint": "fingerprint",
                },
            ), mock.patch.object(
                pipeline,
                "_run_stage",
            ) as run_stage, mock.patch.object(
                pipeline,
                "_assert_production_source_ready",
                side_effect=RuntimeError("production source changed during pipeline"),
            ):
                self.assertEqual(pipeline.main(), 1)

            payload = json.loads(status_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["failed_stage"], "public_deploy")
            self.assertNotIn("current_stage", payload)
            self.assertNotIn("current_stage_started_at", payload)
            commands_by_stage = {
                call.args[0]: call.args[1]
                for call in run_stage.call_args_list
            }
            for stage_name in ("public_static_export", "public_bundle_quality"):
                command = commands_by_stage[stage_name]
                minimum_index = command.index("--min-scan-rows")
                self.assertEqual(command[minimum_index + 1], "937")

    def test_valid_completed_session_receipt_skips_only_remote_anomaly_stage(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            rest_env = root / "kiwoom.rest.env"
            pipeline_env = root / "public_pipeline.env"
            rest_env.write_text("", encoding="utf-8")
            pipeline_env.write_text("", encoding="utf-8")
            args = argparse.Namespace(
                project_root=root,
                rest_env_file=rest_env,
                pipeline_env_file=pipeline_env,
                public_api_base="http://127.0.0.1:8100",
                deployment_mode="production",
                status_path=root / "status.json",
                reuse_current_cache=False,
                skip_deploy=True,
                dry_run=False,
            )
            receipt = {
                "as_of_date": "2026-07-17",
                "snapshot_id": "snapshot",
                "universe_count": 1,
                "universe_fingerprint": "fingerprint",
            }
            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                pipeline, "_validate_runtime_environment", return_value=120
            ), mock.patch.object(
                pipeline, "_validate_secret_file"
            ), mock.patch.object(
                pipeline, "_fixed_ip_preflight", return_value="127.0.0.1"
            ), mock.patch.object(
                pipeline, "_public_effective_counts", return_value=(1, 1, 1)
            ), mock.patch.object(
                pipeline, "load_tradable_core_codes", return_value=["000001"]
            ), mock.patch.object(
                pipeline, "filter_public_codes", side_effect=lambda codes: list(codes)
            ), mock.patch.object(
                pipeline, "validate_anomaly_premarket_data", return_value=receipt
            ), mock.patch.object(
                pipeline, "_run_stage"
            ) as run_stage:
                self.assertEqual(pipeline.run_pipeline(args), 0)

            called_stages = [call.args[0] for call in run_stage.call_args_list]
            self.assertNotIn("rest_anomaly_core", called_stages)
            self.assertIn("rest_daily_core", called_stages)
            self.assertIn("rest_scan_core", called_stages)
            payload = json.loads(args.status_path.read_text(encoding="utf-8"))
            self.assertTrue(payload["stages"]["rest_anomaly_core"]["reused"])
            self.assertEqual(payload["stages"]["rest_anomaly_core"]["universe_count"], 1)

    def test_pipeline_rejects_empty_dynamic_active_membership(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            rest_env = root / "kiwoom.rest.env"
            pipeline_env = root / "public_pipeline.env"
            rest_env.write_text("", encoding="utf-8")
            pipeline_env.write_text("", encoding="utf-8")
            args = argparse.Namespace(
                project_root=root,
                rest_env_file=rest_env,
                pipeline_env_file=pipeline_env,
                public_api_base="http://127.0.0.1:8100",
                deployment_mode="production",
                status_path=root / "status.json",
                reuse_current_cache=False,
                skip_deploy=True,
                dry_run=True,
            )

            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                pipeline,
                "_public_effective_counts",
                return_value=(0, 0, 0),
            ):
                with self.assertRaisesRegex(RuntimeError, "active public scan membership must be nonempty"):
                    pipeline.run_pipeline(args)


if __name__ == "__main__":
    unittest.main()
