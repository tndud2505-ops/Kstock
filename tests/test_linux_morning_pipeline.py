from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from scripts import run_linux_morning_pipeline as pipeline


class LinuxMorningPipelineContractTest(unittest.TestCase):
    def test_public_scan_release_seals_one_full_snapshot_and_rejects_drift(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "latest_scan.json"
            release_root = root / "releases"
            pointer = root / "public_scan_snapshot.release.json"
            scanned_at = "2026-08-19T10:04:58+09:00"
            source.write_text(
                json.dumps(
                    {
                        "scanned_at": scanned_at,
                        "items": [
                            {"code": "000001", "scanned_at": scanned_at},
                            {"code": "000002", "scanned_at": scanned_at},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            sealed = pipeline.seal_public_scan_snapshot_release(
                source_path=source,
                release_root=release_root,
                pointer_path=pointer,
                expected_codes=["000001", "000002"],
            )
            verified = pipeline.verify_public_scan_snapshot_release(
                release_root=release_root,
                pointer_path=pointer,
                expected_codes=["000001", "000002"],
            )

            self.assertEqual(verified["release_id"], sealed["release_id"])
            self.assertEqual(verified["snapshot_sha256"], sealed["snapshot_sha256"])
            self.assertFalse(verified["orders_authorized"])
            self.assertEqual(verified["snapshot_scanned_at"], scanned_at)

            snapshot = Path(verified["snapshot_path"])
            payload = json.loads(snapshot.read_text(encoding="utf-8"))
            payload["items"][0]["scanned_at"] = "2026-08-19T13:06:24+09:00"
            snapshot.chmod(0o600)
            snapshot.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "row timestamp diverges"):
                pipeline.verify_public_scan_snapshot_release(
                    release_root=release_root,
                    pointer_path=pointer,
                    expected_codes=["000001", "000002"],
                )

    def test_production_source_guard_allows_only_uuid_scoped_export_staging(self) -> None:
        branch = subprocess.CompletedProcess(
            args=["git", "symbolic-ref"], returncode=0, stdout="main\n", stderr=""
        )
        status = subprocess.CompletedProcess(
            args=["git", "status"],
            returncode=0,
            stdout=(
                "?? public-web/public/.data-staging-0123456789abcdef0123456789abcdef/stocks/000001.json\n"
                "?? public-web/public/.data-backup-fedcba9876543210fedcba9876543210/manifest.json\n"
            ),
            stderr="",
        )
        with mock.patch.object(pipeline.subprocess, "run", side_effect=[branch, status]):
            pipeline._assert_production_source_ready(
                Path("/app"),
                {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
            )

    def test_production_source_guard_rejects_lookalike_export_staging(self) -> None:
        branch = subprocess.CompletedProcess(
            args=["git", "symbolic-ref"], returncode=0, stdout="main\n", stderr=""
        )
        status = subprocess.CompletedProcess(
            args=["git", "status"],
            returncode=0,
            stdout="?? public-web/public/.data-staging-manual/runtime.py\n",
            stderr="",
        )
        with mock.patch.object(pipeline.subprocess, "run", side_effect=[branch, status]):
            with self.assertRaisesRegex(RuntimeError, "source changes outside generated public data"):
                pipeline._assert_production_source_ready(
                    Path("/app"),
                    {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
                )

    def test_collection_resume_rebinds_all_downstream_universe_counts(self) -> None:
        source = Path(pipeline.__file__).read_text(encoding="utf-8")
        resume_block = source.split("    if resume_after_collection:\n", 1)[1].split(
            "    if args.dry_run:\n",
            1,
        )[0]
        expected = (
            '        expected_scan_count = int(active_identity["count"])\n'
            "        expected_longterm_count = expected_scan_count\n"
            "        minimum_scan_rows = expected_scan_count\n"
        )
        self.assertIn(expected, resume_block)

    def test_collection_resume_uses_bounded_age_across_kst_midnight(self) -> None:
        previous = pipeline._validate_collection_resume_started_at(
            "2026-08-12T21:52:08+09:00",
            now=datetime.fromisoformat("2026-08-13T00:09:12+09:00"),
        )
        self.assertEqual(previous.isoformat(), "2026-08-12T21:52:08+09:00")

        with self.assertRaisesRegex(RuntimeError, "evidence is stale"):
            pipeline._validate_collection_resume_started_at(
                "2026-08-12T11:00:00+09:00",
                now=datetime.fromisoformat("2026-08-13T00:09:12+09:00"),
            )
        with self.assertRaisesRegex(RuntimeError, "invalid start time"):
            pipeline._validate_collection_resume_started_at("not-a-time")

    def test_daily_partitioned_tape_stage_is_incremental_without_full_build_authority(self) -> None:
        command = pipeline._partitioned_feature_tape_command(
            python="python",
            project_root=Path("/app"),
            active_universe_path=Path("/app/cache/active-universe/current.json"),
            public_data_root=Path("/app/public-web/public/data"),
        )

        self.assertEqual(
            command[command.index("--build-policy") + 1],
            "incremental",
        )
        self.assertNotIn("--confirm-expensive-full-build", command)
        self.assertNotIn("--confirm-active-universe-artifact-id", command)
        self.assertNotIn("--confirm-unsealed-previous-set-id", command)
        self.assertEqual(
            pipeline.PARTITIONED_HEAVY_WORK_LOCK_NAME,
            "partitioned_heavy_work.lock",
        )
        self.assertEqual(
            pipeline.LINUX_MORNING_PIPELINE_LOCK_NAME,
            "linux_morning_pipeline.lock",
        )

    def test_pipeline_and_partitioned_work_use_distinct_reentrant_boundaries(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pipeline_lock = root / pipeline.LINUX_MORNING_PIPELINE_LOCK_NAME
            heavy_lock = root / pipeline.PARTITIONED_HEAVY_WORK_LOCK_NAME

            with pipeline._exclusive_process_lock(
                pipeline_lock,
                busy_error="pipeline busy",
            ):
                with pipeline._exclusive_process_lock(
                    heavy_lock,
                    busy_error="heavy busy",
                ):
                    self.assertTrue(pipeline_lock.is_file())
                    self.assertTrue(heavy_lock.is_file())

    def test_partitioned_latest_scan_membership_uses_items_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scan_path = Path(temp_dir) / "latest_scan.json"
            scan_path.write_text(
                json.dumps(
                    {
                        "schema_version": 3,
                        "items": [
                            {"code": "000002", "rank": 1},
                            {"code": "000001", "rank": 2},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            self.assertEqual(
                pipeline._load_latest_scan_codes(scan_path),
                ["000001", "000002"],
            )

            scan_path.write_text(
                json.dumps({"items": [{"code": "000001"}, {"code": "000001"}]}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "duplicate codes"):
                pipeline._load_latest_scan_codes(scan_path)

    def test_collection_resume_validates_actual_longterm_board_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "longterm_research.json"
            codes = ["000001", "000002"]
            identity = pipeline.tradable_core_membership_identity(codes)
            payload = {
                "generated_at": "2026-08-12T23:13:31+09:00",
                "freshness_status": "fresh",
                "candidates": [{"code": code} for code in codes],
                "diagnostics": {"input_rows": 2, "candidate_count": 2},
                "point_in_time_provenance": {
                    "membership_count": 2,
                    "membership_fingerprint": identity["fingerprint"],
                    "point_in_time_membership": True,
                    "point_in_time_features": True,
                    "point_in_time_price": True,
                    "lookahead_free": True,
                },
            }
            path.write_text(json.dumps(payload), encoding="utf-8")

            result = pipeline._validate_longterm_resume_evidence(
                path,
                expected_codes=codes,
            )

            self.assertEqual(result["count"], 2)
            self.assertEqual(result["fingerprint"], identity["fingerprint"])

            payload["point_in_time_provenance"]["lookahead_free"] = False
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "long-term evidence is invalid"):
                pipeline._validate_longterm_resume_evidence(path, expected_codes=codes)

    def test_production_source_guard_excludes_tests_omitted_from_release_image(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            runtime_path = root / "runtime.py"
            runtime_path.write_text("value = 1\n", encoding="utf-8")
            test_path = root / "tests" / "test_runtime.py"
            test_path.parent.mkdir()
            test_path.write_text(
                "def test_runtime():\n    assert True\n",
                encoding="utf-8",
            )
            public_data = (
                root / "public-web" / "public" / "data" / "manifest.json"
            )
            public_data.parent.mkdir(parents=True)
            public_data.write_text("{}\n", encoding="utf-8")
            (root / ".gitignore").write_text(
                ".artifacts/\n",
                encoding="utf-8",
            )
            subprocess.run(
                ["git", "init", "-q", "-b", "main"],
                cwd=root,
                check=True,
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=KSTOCK Test",
                    "-c",
                    "user.email=kstock-test@example.invalid",
                    "commit",
                    "-qm",
                    "fixture",
                ],
                cwd=root,
                check=True,
            )

            test_path.unlink()
            public_data.write_text('{"generated": true}\n', encoding="utf-8")
            build_artifact = root / ".artifacts" / "rabbitstock-js" / "chunk.js"
            build_artifact.parent.mkdir(parents=True)
            build_artifact.write_text("generated\n", encoding="utf-8")
            pipeline._assert_production_source_ready(
                root,
                {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
            )

            runtime_path.write_text("value = 2\n", encoding="utf-8")
            with self.assertRaisesRegex(
                RuntimeError,
                "source changes outside generated public data",
            ):
                pipeline._assert_production_source_ready(
                    root,
                    {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
                )

    def test_runtime_artifact_cache_is_untracked_and_excluded_from_docker_source(
        self,
    ) -> None:
        root = Path(__file__).resolve().parents[1]
        dockerignore = (root / ".dockerignore").read_text(encoding="utf-8")
        self.assertIn(".artifacts\n", dockerignore)

        tracked = subprocess.run(
            ["git", "ls-files", "--", ".artifacts"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        self.assertEqual("", tracked.stdout.strip())

    def test_collection_membership_comes_from_reference_not_prior_release(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "data").mkdir(parents=True)
            public_data = root / "public-web" / "public" / "data"
            public_data.mkdir(parents=True)
            (root / "data" / "tradable_core_reference_kr.json").write_text(
                json.dumps([{"code": "000001"}, {"code": "000002"}, {"code": "000003"}]),
                encoding="utf-8",
            )
            (public_data / "scan-snapshot.json").write_text(
                json.dumps({"rows": [{"code": "000001"}, {"code": "000002"}]}),
                encoding="utf-8",
            )

            self.assertEqual(
                pipeline._public_effective_counts(root, reuse_current_cache=False),
                (3, 3, 3),
            )
            self.assertEqual(
                pipeline._public_effective_counts(root, reuse_current_cache=True),
                (2, 2, 2),
            )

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
            self.assertGreaterEqual(payload["stages"]["test_stage"]["duration_seconds"], 0)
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

    def test_cache_only_runtime_does_not_require_market_data_credentials(self) -> None:
        environment = {
            "KIWOM_PIPELINE_STAGE_TIMEOUT_SECONDS": "120",
        }
        self.assertEqual(
            pipeline._validate_runtime_environment(
                environment,
                public_api_base="http://127.0.0.1:8100",
                skip_deploy=True,
                reuse_current_cache=True,
            ),
            120,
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
            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                pipeline,
                "_public_effective_counts",
                return_value=(3, 3, 3),
            ):
                self.assertEqual(pipeline.run_pipeline(args), 0)
            payload = pipeline.json.loads((root / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "dry_run")
            self.assertEqual(
                payload["planned_stages"],
                [
                    "rest_daily_core",
                    "rest_scan_core",
                    "rest_anomaly_core",
                    "longterm_research",
                    "public_simulation_replay_cache",
                    "public_static_export",
                    "public_source_quality",
                    "public_release_receipt_write",
                    "public_web_build",
                    "public_bundle_quality",
                    "public_release_receipt_dist_verify",
                ],
            )
            self.assertNotIn("public_deploy", payload["planned_stages"])

    def test_cache_only_dry_run_plans_no_collection_or_api_export(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pipeline_env = root / "public_pipeline.env"
            pipeline_env.write_text("KIWOM_PIPELINE_SKIP_DEPLOY=1\n", encoding="utf-8")
            args = argparse.Namespace(
                project_root=root,
                rest_env_file=root / "missing-kiwoom.rest.env",
                pipeline_env_file=pipeline_env,
                public_api_base="",
                deployment_mode="production",
                status_path=root / "status.json",
                reuse_current_cache=True,
                skip_deploy=False,
                dry_run=True,
            )
            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                pipeline,
                "_public_effective_counts",
                return_value=(3, 3, 3),
            ):
                self.assertEqual(pipeline.run_pipeline(args), 0)
            payload = json.loads(args.status_path.read_text(encoding="utf-8"))
            self.assertEqual(
                payload["planned_stages"],
                [
                    "public_release_receipt_source_verify",
                    "public_simulation_replay_packaging",
                    "public_source_quality",
                    "public_web_build",
                    "public_bundle_quality",
                    "public_release_receipt_dist_verify",
                ],
            )

    def test_cache_only_release_executes_no_collection_export_or_ip_probe(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pipeline_env = root / "public_pipeline.env"
            pipeline_env.write_text("KIWOM_PIPELINE_SKIP_DEPLOY=1\n", encoding="utf-8")
            args = argparse.Namespace(
                project_root=root,
                rest_env_file=root / "missing-kiwoom.rest.env",
                pipeline_env_file=pipeline_env,
                public_api_base="http://127.0.0.1:8100",
                deployment_mode="production",
                status_path=root / "status.json",
                reuse_current_cache=True,
                skip_deploy=False,
                dry_run=False,
            )
            receipt = {
                "as_of_date": "2026-07-17",
                "snapshot_id": "snapshot",
                "universe_count": 3,
                "universe_fingerprint": "fingerprint",
            }
            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                pipeline, "_validate_secret_file"
            ) as validate_secret, mock.patch.object(
                pipeline, "_fixed_ip_preflight"
            ) as fixed_ip, mock.patch.object(
                pipeline, "_public_effective_counts", return_value=(3, 3, 3)
            ), mock.patch.object(
                pipeline, "load_tradable_core_codes", return_value=["000001", "000002", "000003"]
            ), mock.patch.object(
                pipeline, "filter_public_codes", side_effect=lambda codes: list(codes)
            ), mock.patch.object(
                pipeline, "validate_anomaly_premarket_data", return_value=receipt
            ), mock.patch.object(
                pipeline,
                "verify_static_release_receipt",
                return_value={
                    "universe_count": 3,
                    "universe_fingerprint": "fingerprint",
                    "anomaly_snapshot_id": "snapshot",
                    "anomaly_as_of_date": "2026-07-17",
                    "tree_sha256": "tree",
                    "file_count": 17,
                },
            ), mock.patch.object(
                pipeline, "_run_stage"
            ) as run_stage:
                self.assertEqual(pipeline.run_pipeline(args), 0)

            validate_secret.assert_called_once_with(pipeline_env)
            fixed_ip.assert_not_called()
            called_stages = [call.args[0] for call in run_stage.call_args_list]
            self.assertEqual(
                called_stages,
                [
                    "public_release_receipt_source_verify",
                    "public_simulation_replay_packaging",
                    "public_source_quality",
                    "public_web_build",
                    "public_bundle_quality",
                    "public_release_receipt_dist_verify",
                ],
            )
            commands = [call.args[1] for call in run_stage.call_args_list]
            flattened = " ".join(part for command in commands for part in command)
            self.assertNotIn("refresh_public_", flattened)
            self.assertNotIn("export_public_pages_static_snapshots.py", flattened)
            payload = json.loads(args.status_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["cache_only_contract"]["external_market_data_calls"], 0)
            self.assertFalse(payload["cache_only_contract"]["public_api_export"])
            self.assertEqual(payload["cache_only_contract"]["universe_count"], 3)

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
                "load_tradable_core_reference_codes",
                return_value=[f"{index:06d}" for index in range(937)],
            ), mock.patch.object(
                pipeline,
                "filter_public_codes",
                side_effect=lambda codes: list(codes),
            ), mock.patch.object(
                pipeline,
                "_materialize_active_common_universe",
                return_value=(
                    root / "cache" / "active_common_universe.json",
                    {
                        "codes": [f"{index:06d}" for index in range(937)],
                        "count": 937,
                        "fingerprint": "fingerprint",
                        "reference_count": 937,
                        "excluded_count": 0,
                    },
                ),
            ), mock.patch.object(
                pipeline,
                "validate_anomaly_premarket_data",
                side_effect=RuntimeError("receipt missing"),
            ), mock.patch.object(
                pipeline,
                "write_anomaly_premarket_receipt",
                return_value={
                    "as_of_date": "2026-07-17",
                    "expected_as_of_date": "2026-07-17",
                    "session_lag": 0,
                    "trading_session_ready": True,
                    "snapshot_id": "snapshot",
                    "universe_count": 937,
                    "universe_fingerprint": "fingerprint",
                },
            ), mock.patch.object(
                pipeline,
                "_run_stage",
            ) as run_stage, mock.patch.object(
                pipeline,
                "seal_public_scan_snapshot_release",
                return_value={
                    "snapshot_sha256": "scan-sha",
                    "snapshot_scanned_at": "2026-07-17T15:30:00+09:00",
                    "universe_count": 937,
                    "membership_fingerprint": "fingerprint",
                    "orders_authorized": False,
                },
            ) as _seal_release, mock.patch.object(
                pipeline,
                "_directory_tree_sha256",
                return_value="bundle-tree",
            ), mock.patch.object(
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
                pipeline, "load_tradable_core_reference_codes", return_value=["000001"]
            ), mock.patch.object(
                pipeline, "filter_public_codes", side_effect=lambda codes: list(codes)
            ), mock.patch.object(
                pipeline,
                "_materialize_active_common_universe",
                return_value=(
                    root / "cache" / "active_common_universe.json",
                    {
                        "codes": ["000001"],
                        "count": 1,
                        "fingerprint": "fingerprint",
                        "reference_count": 1,
                        "excluded_count": 0,
                    },
                ),
            ), mock.patch.object(
                pipeline, "validate_anomaly_premarket_data", return_value=receipt
            ), mock.patch.object(
                pipeline, "_run_stage"
            ) as run_stage, mock.patch.object(
                pipeline,
                "seal_public_scan_snapshot_release",
                return_value={
                    "snapshot_sha256": "scan-sha",
                    "snapshot_scanned_at": "2026-07-17T15:30:00+09:00",
                    "universe_count": 1,
                    "membership_fingerprint": "fingerprint",
                    "orders_authorized": False,
                },
            ) as _seal_release:
                self.assertEqual(pipeline.run_pipeline(args), 0)

            called_stages = [call.args[0] for call in run_stage.call_args_list]
            self.assertNotIn("rest_anomaly_core", called_stages)
            self.assertIn("rest_daily_core", called_stages)
            self.assertIn("rest_scan_core", called_stages)
            payload = json.loads(args.status_path.read_text(encoding="utf-8"))
            self.assertTrue(payload["stages"]["rest_anomaly_core"]["reused"])
            self.assertEqual(payload["stages"]["rest_anomaly_core"]["universe_count"], 1)

    def test_scan_membership_shrink_is_shared_by_all_downstream_stages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "data").mkdir(parents=True)
            (root / "cache").mkdir(parents=True)
            (root / "public-web" / "public" / "data").mkdir(parents=True)
            (root / "data" / pipeline.TRADABLE_CORE_REFERENCE_PATH.name).write_text(
                json.dumps(
                    [
                        {"code": "000001", "name": "one"},
                        {"code": "000002", "name": "two"},
                        {"code": "000003", "name": "three"},
                    ]
                ),
                encoding="utf-8",
            )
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
                event="morning",
                status_path=root / "status.json",
                reuse_current_cache=False,
                skip_deploy=True,
                dry_run=False,
            )

            def stage_side_effect(name, command, **_kwargs):
                if name == "rest_scan_core":
                    scanned_at = "2026-07-17T15:30:00+09:00"
                    (root / "cache" / "latest_scan.json").write_text(
                        json.dumps(
                            {
                                "scanned_at": scanned_at,
                                "items": [
                                    {"code": "000001", "scanned_at": scanned_at},
                                    {"code": "000003", "scanned_at": scanned_at},
                                ]
                            }
                        ),
                        encoding="utf-8",
                    )

            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                pipeline, "_validate_runtime_environment", return_value=120
            ), mock.patch.object(
                pipeline, "_validate_secret_file"
            ), mock.patch.object(
                pipeline, "_fixed_ip_preflight", return_value="127.0.0.1"
            ), mock.patch.object(
                pipeline, "_public_effective_counts", return_value=(3, 3, 3)
            ), mock.patch.object(
                pipeline, "filter_public_codes", side_effect=lambda codes: list(codes)
            ), mock.patch.object(
                pipeline, "validate_anomaly_premarket_data", side_effect=RuntimeError("not reusable")
            ), mock.patch.object(
                pipeline,
                "write_anomaly_premarket_receipt",
                return_value={
                    "as_of_date": "2026-07-17",
                    "expected_as_of_date": "2026-07-17",
                    "session_lag": 0,
                    "trading_session_ready": True,
                    "snapshot_id": "snapshot",
                    "universe_count": 2,
                    "universe_fingerprint": "fingerprint",
                },
            ) as write_receipt, mock.patch.object(
                pipeline, "_run_stage", side_effect=stage_side_effect
            ) as run_stage:
                self.assertEqual(pipeline.run_pipeline(args), 0)

            self.assertEqual(write_receipt.call_args.kwargs["max_as_of_session_lag"], 1)

            source = Path(pipeline.__file__).read_text(encoding="utf-8")
            self.assertEqual(
                source.count("max_as_of_session_lag=anomaly_max_session_lag"),
                4,
            )

            commands = {call.args[0]: call.args[1] for call in run_stage.call_args_list}
            for stage in (
                "rest_anomaly_core",
                "longterm_research",
                "public_static_export",
                "public_source_quality",
                "public_bundle_quality",
            ):
                command = commands[stage]
                count_flag = "--expected-stock-count" if stage == "public_static_export" else "--expected-count"
                self.assertEqual(command[command.index(count_flag) + 1], "2")
            active_path = root / "cache" / "active_common_universe.json"
            active_rows = json.loads(active_path.read_text(encoding="utf-8"))
            self.assertEqual([row["code"] for row in active_rows], ["000001", "000003"])
            self.assertIn(str(active_path), commands["rest_anomaly_core"])
            self.assertIn(str(active_path), commands["longterm_research"])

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
