from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from scripts import run_linux_morning_pipeline as pipeline


class LinuxMorningPipelineContractTest(unittest.TestCase):
    def setUp(self) -> None:
        probe = mock.patch.object(pipeline, '_public_anomaly_is_servable', return_value=True)
        self.public_anomaly_probe = probe.start()
        self.addCleanup(probe.stop)

    @staticmethod
    def _ip_response(value: str) -> mock.MagicMock:
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = value.encode("utf-8")
        return response

    def test_fixed_ip_preflight_retries_primary_transient_failure(self) -> None:
        response = self._ip_response("203.0.113.44\n")
        environment = {"KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44"}

        with mock.patch.object(
            pipeline.urllib.request,
            "urlopen",
            side_effect=[OSError("temporary DNS failure"), response],
        ) as urlopen, mock.patch.object(pipeline.time, "sleep") as sleep:
            observed = pipeline._fixed_ip_preflight(environment)

        self.assertEqual(observed, "203.0.113.44")
        self.assertEqual(
            [call.args[0] for call in urlopen.call_args_list],
            ["https://api.ipify.org", "https://api.ipify.org"],
        )
        sleep.assert_called_once_with(0.25)

    def test_fixed_ip_preflight_uses_allowlisted_fallback_after_primary_exhaustion(self) -> None:
        response = self._ip_response("203.0.113.44")
        environment = {"KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44"}

        with mock.patch.object(
            pipeline.urllib.request,
            "urlopen",
            side_effect=[
                OSError("temporary DNS failure"),
                TimeoutError("timed out"),
                ConnectionError("connection reset"),
                response,
            ],
        ) as urlopen, mock.patch.object(pipeline.time, "sleep"):
            observed = pipeline._fixed_ip_preflight(environment)

        self.assertEqual(observed, "203.0.113.44")
        self.assertEqual(
            [call.args[0] for call in urlopen.call_args_list],
            [
                "https://api.ipify.org",
                "https://api.ipify.org",
                "https://api.ipify.org",
                "https://checkip.amazonaws.com",
            ],
        )

    def test_fixed_ip_preflight_mismatch_never_tries_fallback(self) -> None:
        response = self._ip_response("198.51.100.20")
        environment = {"KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44"}

        with mock.patch.object(
            pipeline.urllib.request,
            "urlopen",
            return_value=response,
        ) as urlopen, mock.patch.object(pipeline.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "fixed outbound IP mismatch"):
                pipeline._fixed_ip_preflight(environment)

        urlopen.assert_called_once()
        sleep.assert_not_called()

    def test_fixed_ip_preflight_all_endpoints_fail_closed_without_endpoint_details(self) -> None:
        environment = {"KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44"}

        with mock.patch.object(
            pipeline.urllib.request,
            "urlopen",
            side_effect=OSError("secret resolver detail for api.ipify.org"),
        ) as urlopen, mock.patch.object(pipeline.time, "sleep"):
            with self.assertRaises(RuntimeError) as raised:
                pipeline._fixed_ip_preflight(environment)

        self.assertEqual(urlopen.call_count, 6)
        self.assertEqual(str(raised.exception), "fixed outbound IP check failed after bounded retries")

    def test_fixed_ip_preflight_allows_conservative_endpoint_and_retry_overrides(self) -> None:
        response = self._ip_response("203.0.113.44")
        environment = {
            "KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44",
            "KIWOM_REST_OUTBOUND_IP_CHECK_ENDPOINTS": (
                "https://checkip.amazonaws.com,https://api.ipify.org"
            ),
            "KIWOM_REST_OUTBOUND_IP_CHECK_RETRIES": "0",
        }

        with mock.patch.object(
            pipeline.urllib.request,
            "urlopen",
            side_effect=[OSError("temporary"), response],
        ) as urlopen, mock.patch.object(pipeline.time, "sleep") as sleep:
            observed = pipeline._fixed_ip_preflight(environment)

        self.assertEqual(observed, "203.0.113.44")
        self.assertEqual(
            [call.args[0] for call in urlopen.call_args_list],
            ["https://checkip.amazonaws.com", "https://api.ipify.org"],
        )
        sleep.assert_not_called()

    def test_fixed_ip_preflight_rejects_non_allowlisted_endpoint_override(self) -> None:
        environment = {
            "KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44",
            "KIWOM_REST_OUTBOUND_IP_CHECK_ENDPOINTS": "https://example.com/ip",
        }

        with mock.patch.object(pipeline.urllib.request, "urlopen") as urlopen:
            with self.assertRaisesRegex(RuntimeError, "unsupported endpoint"):
                pipeline._fixed_ip_preflight(environment)

        urlopen.assert_not_called()

    def test_fixed_ip_preflight_rejects_non_allowlisted_legacy_endpoint_before_request(self) -> None:
        environment = {
            "KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44",
            "KIWOM_REST_OUTBOUND_IP_CHECK_URL": "https://example.com/ip",
        }

        with mock.patch.object(pipeline.urllib.request, "urlopen") as urlopen:
            with self.assertRaisesRegex(RuntimeError, "unsupported endpoint"):
                pipeline._fixed_ip_preflight(environment)

        urlopen.assert_not_called()

    def test_fixed_ip_preflight_preserves_allowlisted_legacy_primary(self) -> None:
        response = self._ip_response("203.0.113.44")
        environment = {
            "KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44",
            "KIWOM_REST_OUTBOUND_IP_CHECK_URL": "https://api.ipify.org",
        }

        with mock.patch.object(
            pipeline.urllib.request,
            "urlopen",
            return_value=response,
        ) as urlopen:
            observed = pipeline._fixed_ip_preflight(environment)

        self.assertEqual(observed, "203.0.113.44")
        urlopen.assert_called_once_with(
            "https://api.ipify.org",
            timeout=pipeline.FIXED_IP_CHECK_TIMEOUT_SECONDS,
        )

    def test_fixed_ip_preflight_backoff_is_exponential_and_capped(self) -> None:
        environment = {
            "KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44",
            "KIWOM_REST_OUTBOUND_IP_CHECK_ENDPOINTS": "https://api.ipify.org",
            "KIWOM_REST_OUTBOUND_IP_CHECK_RETRIES": "4",
        }

        with mock.patch.object(
            pipeline.urllib.request,
            "urlopen",
            side_effect=OSError("temporary"),
        ) as urlopen, mock.patch.object(pipeline.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "failed after bounded retries"):
                pipeline._fixed_ip_preflight(environment)

        self.assertEqual(urlopen.call_count, 5)
        self.assertEqual(
            [call.args[0] for call in sleep.call_args_list],
            [0.25, 0.5, 1.0, 1.0],
        )

    def test_fixed_ip_preflight_reordered_first_mismatch_never_tries_second(self) -> None:
        response = self._ip_response("198.51.100.20")
        environment = {
            "KIWOM_REST_EXPECTED_OUTBOUND_IP": "203.0.113.44",
            "KIWOM_REST_OUTBOUND_IP_CHECK_ENDPOINTS": (
                "https://checkip.amazonaws.com,https://api.ipify.org"
            ),
            "KIWOM_REST_OUTBOUND_IP_CHECK_RETRIES": "0",
        }

        with mock.patch.object(
            pipeline.urllib.request,
            "urlopen",
            return_value=response,
        ) as urlopen:
            with self.assertRaisesRegex(RuntimeError, "fixed outbound IP mismatch"):
                pipeline._fixed_ip_preflight(environment)

        urlopen.assert_called_once_with(
            "https://checkip.amazonaws.com",
            timeout=pipeline.FIXED_IP_CHECK_TIMEOUT_SECONDS,
        )

    def test_fixed_ip_preflight_failure_status_identifies_stage_without_network_detail(self) -> None:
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
                "--status-path",
                str(status_path),
                "--skip-deploy",
            ]
            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                sys, "argv", argv
            ), mock.patch.object(
                pipeline, "_validate_runtime_environment", return_value=120
            ), mock.patch.object(
                pipeline, "_validate_secret_file"
            ), mock.patch.object(
                pipeline, "_public_effective_counts", return_value=(1, 1, 1)
            ), mock.patch.object(
                pipeline,
                "_fixed_ip_preflight",
                side_effect=RuntimeError("fixed outbound IP check failed after bounded retries"),
            ):
                self.assertEqual(pipeline.main(), 1)

            payload = json.loads(status_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["failed_stage"], "fixed_ip_preflight")
            self.assertEqual(payload["stages"]["fixed_ip_preflight"]["status"], "failed")
            self.assertEqual(
                payload["error"],
                "fixed outbound IP check failed after bounded retries",
            )
            self.assertNotIn("api.ipify.org", status_path.read_text(encoding="utf-8"))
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
        head = subprocess.CompletedProcess(
            args=["git", "rev-parse"], returncode=0, stdout=("a" * 40) + "\n", stderr=""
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
        remote = subprocess.CompletedProcess(
            args=["git", "ls-remote"], returncode=0,
            stdout=("a" * 40) + "\trefs/heads/main\n", stderr="",
        )
        with mock.patch.object(pipeline.subprocess, "run", side_effect=[branch, head, remote, status]):
            pipeline._assert_production_source_ready(
                Path("/app"),
                {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
            )

    def test_production_source_guard_rejects_lookalike_export_staging(self) -> None:
        branch = subprocess.CompletedProcess(
            args=["git", "symbolic-ref"], returncode=0, stdout="main\n", stderr=""
        )
        head = subprocess.CompletedProcess(
            args=["git", "rev-parse"], returncode=0, stdout=("a" * 40) + "\n", stderr=""
        )
        status = subprocess.CompletedProcess(
            args=["git", "status"],
            returncode=0,
            stdout="?? public-web/public/.data-staging-manual/runtime.py\n",
            stderr="",
        )
        remote = subprocess.CompletedProcess(
            args=["git", "ls-remote"], returncode=0,
            stdout=("a" * 40) + "\trefs/heads/main\n", stderr="",
        )
        with mock.patch.object(pipeline.subprocess, "run", side_effect=[branch, head, remote, status]):
            with self.assertRaisesRegex(RuntimeError, "source changes outside generated public data"):
                pipeline._assert_production_source_ready(
                    Path("/app"),
                    {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
                )

    def test_production_source_guard_rejects_stale_main_checkout(self) -> None:
        branch = subprocess.CompletedProcess(
            args=["git", "symbolic-ref"], returncode=0, stdout="main\n", stderr=""
        )
        head = subprocess.CompletedProcess(
            args=["git", "rev-parse"], returncode=0, stdout=("a" * 40) + "\n", stderr=""
        )
        remote = subprocess.CompletedProcess(
            [], 0, stdout=("b" * 40) + "\trefs/heads/main\n", stderr=""
        )
        with mock.patch.object(pipeline.subprocess, "run", side_effect=[branch, head, remote]):
            with self.assertRaisesRegex(RuntimeError, "verified current remote main"):
                pipeline._assert_production_source_ready(
                    Path("/app"),
                    {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
                )

    def test_collection_source_guard_preserves_integrity_without_remote_main_probe(self) -> None:
        branch = subprocess.CompletedProcess([], 0, stdout="main\n", stderr="")
        commit = subprocess.CompletedProcess([], 0, stdout=("a" * 40) + "\n", stderr="")
        clean = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        dirty = subprocess.CompletedProcess([], 0, stdout=" M scripts/collector.py\n", stderr="")
        with mock.patch.object(pipeline, "verify_remote_main") as remote_probe:
            with mock.patch.object(pipeline.subprocess, "run", side_effect=[branch, commit, clean]):
                pipeline._assert_production_source_ready(
                    Path("/app"), {}, require_current_remote_main=False
                )
            diff = subprocess.CompletedProcess([], 1, stdout="", stderr="")
            with mock.patch.object(pipeline.subprocess, "run", side_effect=[branch, commit, dirty, diff]):
                with self.assertRaisesRegex(RuntimeError, "source changes outside generated public data"):
                    pipeline._assert_production_source_ready(
                        Path("/app"), {}, require_current_remote_main=False
                    )
            remote_probe.assert_not_called()

    def test_collection_resume_rebinds_all_downstream_universe_counts(self) -> None:
        self.assertIn("public_smoke", pipeline.COLLECTION_RESUME_FAILURE_STAGES)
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
            subprocess.run(
                ["git", "remote", "add", "origin", str(root)], cwd=root, check=True,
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

    @unittest.skipUnless(os.name == "posix", "process-group lifecycle is a Linux contract")
    def test_run_stage_timeout_terminates_descendant_process_group(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            child_pid_path = root / "child.pid"
            status_path = root / "status.json"
            log_path = root / "stage.log"
            status = {"ok": False, "status": "running", "stages": {}}
            command = [
                sys.executable,
                "-c",
                (
                    "import pathlib, subprocess, sys, time; "
                    "child=subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)']); "
                    f"pathlib.Path({str(child_pid_path)!r}).write_text(str(child.pid)); "
                    "print('child-ready', flush=True); time.sleep(300)"
                ),
            ]

            with self.assertRaisesRegex(RuntimeError, "stage timed out"):
                pipeline._run_stage(
                    "timeout_tree",
                    command,
                    cwd=root,
                    environment=dict(os.environ),
                    status=status,
                    status_path=status_path,
                    timeout_seconds=1,
                    log_path=log_path,
                )

            child_pid = int(child_pid_path.read_text(encoding="utf-8"))
            deadline = time.monotonic() + 5
            while Path(f"/proc/{child_pid}").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertFalse(Path(f"/proc/{child_pid}").exists())

    def test_release_source_identity_rejects_override_that_differs_from_head(self) -> None:
        head = "a" * 40

        with mock.patch.object(
            pipeline.subprocess,
            "run",
            return_value=subprocess.CompletedProcess(
                ["git", "rev-parse", "--verify", "HEAD"], 0, head + "\n", ""
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "KSTOCK_SOURCE_COMMIT"):
                pipeline._release_source_identity(
                    Path("/project"),
                    {
                        "KSTOCK_SOURCE_COMMIT": "b" * 40,
                        "KIWOM_PUBLIC_PAGES_BRANCH": "main",
                    },
                )

    def test_public_deploy_command_binds_wrangler_metadata_to_sealed_head(self) -> None:
        head = "c" * 40

        command = pipeline._public_deploy_command("kiwom-public-web", "main", head)

        self.assertEqual(command[command.index("--commit-hash") + 1], head)
        with self.assertRaisesRegex(RuntimeError, "40-hex"):
            pipeline._public_deploy_command("kiwom-public-web", "main", "unknown")

    def test_release_source_binding_rejects_head_change_after_dist_seal(self) -> None:
        with mock.patch.object(
            pipeline,
            "_release_source_identity",
            return_value=("d" * 40, "main"),
        ):
            with self.assertRaisesRegex(RuntimeError, "changed after dist sealing"):
                pipeline._assert_release_source_unchanged(
                    Path("/project"),
                    {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
                    sealed_commit="c" * 40,
                    sealed_branch="main",
                )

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
            "OPENDART_API_KEY": "dart-secret",
        }
        sanitized = pipeline._without_secrets(environment)
        self.assertEqual(sanitized, {"SAFE_VALUE": "kept"})
        deploy_environment = pipeline._without_secrets(environment, include_cloudflare=True)
        self.assertEqual(deploy_environment, {"CLOUDFLARE_API_TOKEN": "cloudflare-token", "SAFE_VALUE": "kept"})
        stages = ("rest_daily_core", "rest_scan_core", "rest_anomaly_core", "rest_company_fundamentals",
                  "opendart_company_financials", "opendart_stock_disclosures", "public_static_export", "public_data_quality_source", "public_web_build")
        for stage in stages:
            stage_env = pipeline._stage_environment(stage, environment)
            self.assertEqual("OPENDART_API_KEY" in stage_env, stage in {"opendart_company_financials", "opendart_stock_disclosures"})
            if stage in {"opendart_company_financials", "opendart_stock_disclosures"}:
                self.assertEqual(stage_env, {"SAFE_VALUE": "kept", "OPENDART_API_KEY": "dart-secret"})
        self.assertEqual(pipeline._redact("dart-secret", environment), "[redacted]")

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
                    "public_static_export",
                    "public_source_quality",
                    "public_release_receipt_write",
                    "public_web_build",
                    "public_release_receipt_dist_verify",
                    "public_dist_quarantine",
                ],
            )
            self.assertNotIn("public_deploy", payload["planned_stages"])

    def test_deploy_plan_seals_and_browser_smokes_the_same_dist_before_upload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            rest_env = root / "kiwoom.rest.env"
            pipeline_env = root / "public_pipeline.env"
            rest_env.write_text(
                "KIWOOM_REST_APP_KEY=placeholder\nKIWOOM_REST_APP_SECRET=placeholder\n",
                encoding="utf-8",
            )
            pipeline_env.write_text("CLOUDFLARE_API_TOKEN=configured\n", encoding="utf-8")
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

            planned = json.loads(args.status_path.read_text(encoding="utf-8"))["planned_stages"]
            self.assertEqual(
                planned[-3:],
                ["public_dist_seal", "public_smoke", "public_deploy"],
            )
            self.assertEqual(planned.count("public_web_build"), 1)

    def test_linux_public_smoke_timeout_is_bounded_and_independent(self) -> None:
        self.assertEqual(pipeline._resolve_smoke_timeout_seconds({}), 1800)
        self.assertEqual(
            pipeline._resolve_smoke_timeout_seconds(
                {"KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS": "601"}
            ),
            601,
        )
        for invalid in ("59", "1801", "not-an-int"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(RuntimeError):
                    pipeline._resolve_smoke_timeout_seconds(
                        {"KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS": invalid}
                    )

    def test_morning_image_installs_one_pinned_playwright_chromium_layer(self) -> None:
        root = Path(__file__).resolve().parents[1]
        requirements = (root / "requirements-server.txt").read_text(encoding="utf-8")
        dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")

        self.assertRegex(requirements, r"(?m)^playwright==[0-9]+\.[0-9]+\.[0-9]+$")
        self.assertIn("PLAYWRIGHT_BROWSERS_PATH=/ms-playwright", dockerfile)
        self.assertEqual(
            dockerfile.count("playwright install --with-deps --only-shell chromium"),
            1,
        )
        self.assertLess(
            dockerfile.index("playwright install --with-deps --only-shell chromium"),
            dockerfile.index("COPY . ."),
        )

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
                    "public_source_quality",
                    "public_web_build",
                    "public_release_receipt_dist_verify",
                    "public_dist_quarantine",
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
            verified = {
                "ok": True, "action": "verify", "universe_count": 3,
                "universe_fingerprint": "fingerprint", "anomaly_snapshot_id": "snapshot",
                "anomaly_as_of_date": "2026-07-17", "tree_sha256": "tree", "file_count": 17,
            }

            def record_stage(name, command, **kwargs):
                kwargs["status"]["stages"][name] = {
                    "exit_code": 0, "stdout_tail": json.dumps(verified),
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
                pipeline, "_run_stage", side_effect=record_stage
            ) as run_stage:
                self.assertEqual(pipeline.run_pipeline(args), 0)

            validate_secret.assert_called_once_with(pipeline_env)
            fixed_ip.assert_not_called()
            self.public_anomaly_probe.assert_not_called()
            called_stages = [call.args[0] for call in run_stage.call_args_list]
            self.assertEqual(
                called_stages,
                [
                    "public_release_receipt_source_verify",
                    "public_source_quality",
                    "public_web_build",
                    "public_release_receipt_dist_verify",
                    "public_dist_quarantine",
                ],
            )
            commands = [call.args[1] for call in run_stage.call_args_list]
            calls = {call.args[0]: call for call in run_stage.call_args_list}
            report = str(root / "tmp" / "public_pages_quality_report.json")
            self.assertIn(report, calls["public_source_quality"].args[1])
            self.assertEqual(calls["public_web_build"].kwargs["environment"]["KSTOCK_QUALITY_REPORT"], report)
            self.assertIn(report, calls["public_dist_quarantine"].args[1])
            flattened = " ".join(part for command in commands for part in command)
            self.assertNotIn("refresh_public_", flattened)
            self.assertNotIn("export_public_pages_static_snapshots.py", flattened)
            payload = json.loads(args.status_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["cache_only_contract"]["external_market_data_calls"], 0)
            self.assertFalse(payload["cache_only_contract"]["public_api_export"])
            self.assertEqual(payload["cache_only_contract"]["universe_count"], 3)

    def test_cache_only_cannot_be_combined_with_exporting_resume_mode(self) -> None:
        args = argparse.Namespace(project_root=Path.cwd(), reuse_current_cache=True,
                                  resume_after_collection=True)
        with mock.patch.object(pipeline, "_run_stage") as run_stage:
            with self.assertRaisesRegex(RuntimeError, "mutually exclusive"):
                pipeline.run_pipeline(args)
        run_stage.assert_not_called()

    def test_cache_release_requires_successful_verification_and_current_anomaly(self) -> None:
        anomaly = {"universe_count": 3, "universe_fingerprint": "members",
                   "snapshot_id": "current", "as_of_date": "2026-11-03"}
        result = {"ok": True, "action": "verify", "universe_count": 3,
                  "universe_fingerprint": "members", "anomaly_snapshot_id": "current",
                  "anomaly_as_of_date": "2026-11-03", "tree_sha256": "verified-tree"}
        stage = {"exit_code": 0, "stdout_tail": json.dumps(result)}
        self.assertEqual(pipeline._verified_cache_release(stage, anomaly)["tree_sha256"], "verified-tree")
        with_warning = {**stage, "stdout_tail": "Optional library warning\n" + stage["stdout_tail"]}
        self.assertEqual(pipeline._verified_cache_release(with_warning, anomaly)["tree_sha256"], "verified-tree")
        for changed in ({"snapshot_id": "other"}, {"as_of_date": "2026-11-04"},
                        {"universe_fingerprint": "different"}, {"universe_count": 2}):
            with self.subTest(changed=changed), self.assertRaisesRegex(RuntimeError, "does not match"):
                pipeline._verified_cache_release(stage, {**anomaly, **changed})
        for invalid in ({}, {**stage, "exit_code": 1}, {**stage, "stdout_tail": "not-json"},
                        {**stage, "stdout_tail": json.dumps({**result, "ok": False})}):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(RuntimeError, "missing or invalid"):
                pipeline._verified_cache_release(invalid, anomaly)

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
                "_release_source_identity",
                return_value=("a" * 40, "main"),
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
            seal = commands_by_stage["public_dist_seal"]
            smoke = commands_by_stage["public_smoke"]
            self.assertEqual(seal[seal.index("--validation-profile") + 1], "full")
            self.assertEqual(smoke[smoke.index("--browser-profile") + 1], "ui-fast")
            self.assertEqual(seal[seal.index("--dist-root") + 1], smoke[smoke.index("--dist-root") + 1])
            for stage_name in ("public_static_export", "public_source_quality"):
                command = commands_by_stage[stage_name]
                minimum_index = command.index("--min-scan-rows")
                self.assertEqual(command[minimum_index + 1], "937")

    def test_valid_completed_session_receipt_skips_only_remote_anomaly_stage(self) -> None:
        for source_count in (1, 1001):
            with self.subTest(source_count=source_count):
                self._assert_completed_session_anomaly_reuse(source_count)

    def test_api_stale_receipt_collects_again_instead_of_reusing(self) -> None:
        self.public_anomaly_probe.return_value = False
        for source_count in (1, 1001):
            with self.subTest(source_count=source_count):
                self._assert_completed_session_anomaly_reuse(source_count, expected_reuse=False)

    def _assert_completed_session_anomaly_reuse(self, source_count: int, *, expected_reuse=True) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            codes = [f"{index:06d}" for index in range(1, source_count + 1)]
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
                "expected_as_of_date": "2026-07-17",
                "session_lag": 0,
                "trading_session_ready": True,
                "snapshot_id": "snapshot",
                "universe_count": source_count,
                "universe_fingerprint": "fingerprint",
            }
            scan_release = {
                "snapshot_sha256": "scan-sha",
                "snapshot_scanned_at": "2026-07-17T15:30:00+09:00",
                "universe_count": source_count,
                "membership_fingerprint": "fingerprint",
                "orders_authorized": False,
            }
            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                pipeline, "_validate_runtime_environment", return_value=120
            ), mock.patch.object(
                pipeline, "_validate_secret_file"
            ), mock.patch.object(
                pipeline, "_fixed_ip_preflight", return_value="127.0.0.1"
            ), mock.patch.object(
                pipeline, "_public_effective_counts", return_value=(source_count,) * 3
            ), mock.patch.object(
                pipeline, "load_tradable_core_reference_codes", return_value=codes
            ), mock.patch.object(
                pipeline, "filter_public_codes", side_effect=lambda codes: list(codes)
            ), mock.patch.object(
                pipeline,
                "_materialize_active_common_universe",
                return_value=(
                    root / "cache" / "active_common_universe.json",
                    {
                        "codes": codes,
                        "count": source_count,
                        "fingerprint": "fingerprint",
                        "reference_count": source_count,
                        "excluded_count": 0,
                    },
                ),
            ), mock.patch.object(
                pipeline, "validate_anomaly_premarket_data", return_value=receipt
            ), mock.patch.object(
                pipeline, "write_anomaly_premarket_receipt", return_value=receipt
            ), mock.patch.object(
                pipeline, "_run_stage"
            ) as run_stage, mock.patch.object(
                pipeline,
                "seal_public_scan_snapshot_release",
                return_value=scan_release,
            ) as _seal_release, mock.patch.object(
                pipeline, "verify_public_scan_snapshot_release", return_value=scan_release
            ), mock.patch.object(
                pipeline, "_load_latest_scan_codes", return_value=codes
            ):
                self.assertEqual(pipeline.run_pipeline(args), 0)

            called_stages = [call.args[0] for call in run_stage.call_args_list]
            self.assertEqual("rest_anomaly_core" not in called_stages, expected_reuse)
            self.assertIn("rest_daily_core", called_stages)
            self.assertIn("rest_scan_core", called_stages)
            payload = json.loads(args.status_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["stages"]["fixed_ip_preflight"]["status"], "completed")
            if expected_reuse:
                self.assertTrue(payload["stages"]["rest_anomaly_core"]["reused"])
                self.assertEqual(payload["stages"]["rest_anomaly_core"]["universe_count"], source_count)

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
            rest_env.write_text("KIWOM_REST_APP_KEY=test-key\nKIWOM_REST_APP_SECRET=test-secret\n", encoding="utf-8")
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
            ):
                command = commands[stage]
                count_flag = "--expected-stock-count" if stage == "public_static_export" else "--expected-count"
                self.assertEqual(command[command.index(count_flag) + 1], "2")
            active_path = root / "cache" / "active_common_universe.json"
            active_rows = json.loads(active_path.read_text(encoding="utf-8"))
            self.assertEqual([row["code"] for row in active_rows], ["000001", "000003"])
            self.assertIn(str(active_path), commands["rest_anomaly_core"])
            self.assertIn(str(active_path), commands["longterm_research"])
            # Company facts use the same accepted membership and daily owner,
            # rather than a separate timer or browser-time broker request.
            stage_names = [call.args[0] for call in run_stage.call_args_list]
            financials_command = commands["opendart_company_financials"]
            self.assertTrue(any("refresh_public_company_financials.py" in part for part in financials_command))
            self.assertIn(str(root / "cache" / "public_company_financials.json"), financials_command)
            self.assertEqual(stage_names.index("opendart_company_financials"), stage_names.index("rest_company_fundamentals") + 1)
            disclosure_command = commands["opendart_stock_disclosures"]
            self.assertTrue(any("refresh_public_stock_disclosures.py" in part for part in disclosure_command))
            self.assertIn(str(active_path), disclosure_command)
            self.assertIn(str(root / "cache" / "public_stock_disclosures"), disclosure_command)
            self.assertEqual(stage_names.index("opendart_stock_disclosures"), stage_names.index("opendart_company_financials") + 1)
            self.assertEqual(stage_names.index("public_static_export"), stage_names.index("opendart_stock_disclosures") + 1)
            company_command = commands["rest_company_fundamentals"]
            self.assertIn(str(active_path), company_command)
            self.assertIn(str(root / "cache" / "public_company_fundamentals.json"), company_command)
            stage_names = [call.args[0] for call in run_stage.call_args_list]
            self.assertLess(stage_names.index("rest_company_fundamentals"), stage_names.index("public_static_export"))
            company_stage = next(call for call in run_stage.call_args_list if call.args[0] == "rest_company_fundamentals")
            self.assertEqual(company_stage.kwargs["environment"]["KIWOOM_REST_APP_KEY"], "test-key")
            export_stage = next(call for call in run_stage.call_args_list if call.args[0] == "public_static_export")
            self.assertNotIn("KIWOOM_REST_APP_KEY", export_stage.kwargs["environment"])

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


class PublicOnlySourceSnapshotTest(unittest.TestCase):
    @unittest.skipUnless(os.name == 'posix', 'Requires real Linux flock')
    def test_handoff_waits_for_natural_lock_release(self):
        import fcntl
        from scripts import run_aws_public_source_handoff as handoff
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pipeline.lock'
            child = subprocess.Popen([
                sys.executable, '-c',
                'import fcntl,sys,time; f=open(sys.argv[1], "a+"); '
                'fcntl.flock(f.fileno(),fcntl.LOCK_EX); print("locked",flush=True); time.sleep(.3)',
                str(path),
            ], stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), 'locked')
                with path.open('a+') as handle:
                    handoff.acquire_existing_lock(handle, 'pipeline', deadline=time.monotonic() + 5)
                    self.assertEqual(child.wait(timeout=5), 0)
                    with path.open('a+') as competitor:
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(competitor.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                child.wait(timeout=5)
                child.stdout.close()

    @unittest.skipUnless(os.name == 'posix', 'Requires real Linux flock')
    def test_handoff_default_and_timeout_preserve_active_owner(self):
        import fcntl
        from scripts import run_aws_public_source_handoff as handoff
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pipeline.lock'
            with path.open('a+') as owner, path.open('a+') as waiter:
                fcntl.flock(owner.fileno(), fcntl.LOCK_EX)
                for deadline in (None, time.monotonic() + .05):
                    with self.assertRaisesRegex(RuntimeError, 'An existing owner is active|Idle wait expired'):
                        handoff.acquire_existing_lock(waiter, 'pipeline', deadline=deadline)
                with path.open('a+') as competitor:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(competitor.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(owner.fileno(), fcntl.LOCK_UN)
                with self.assertRaisesRegex(RuntimeError, 'Idle wait expired'):
                    handoff.acquire_existing_lock(waiter, 'pipeline', deadline=time.monotonic() - 1)
                fcntl.flock(owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_public_github_key_is_mounted_only_in_publisher_and_probe_still_checks_main(self):
        from scripts import run_aws_public_source_handoff as handoff
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory) / 'read-only-key'
            hosts = Path(directory) / 'known_hosts'
            key.write_text('test fixture, never a real credential')
            key.chmod(0o600)
            hosts.write_text('verified host fixture')
            override = handoff.public_auth_override(key, hosts)
            self.assertEqual(list(override['services']), ['morning-pipeline'])
            publisher = override['services']['morning-pipeline']
            self.assertTrue(all(item['read_only'] for item in publisher['volumes']))
            command = publisher['environment']['GIT_SSH_COMMAND']
            self.assertIn('StrictHostKeyChecking=yes', command)
            self.assertIn('IdentitiesOnly=yes', command)
            target = 'a' * 40
            result = subprocess.CompletedProcess([], 0, target + '\trefs/heads/main\n', '')
            # Windows chmod cannot represent POSIX owner-only permissions.
            with mock.patch.object(Path, 'stat', return_value=mock.Mock(st_mode=0o100600)), mock.patch.object(
                Path, 'is_file', return_value=True
            ), mock.patch.object(handoff.subprocess, 'run', return_value=result) as probe:
                self.assertEqual(handoff.verify_canonical_target(target,key=key,known_hosts=hosts),handoff.CANONICAL_SSH_ORIGIN)
                self.assertIn('StrictHostKeyChecking=yes', probe.call_args.kwargs['env']['GIT_SSH_COMMAND'])
                result.stdout = 'b' * 40 + '\trefs/heads/main\n'
                with self.assertRaisesRegex(RuntimeError, 'current approved canonical main'):
                    handoff.verify_canonical_target(target,key=key,known_hosts=hosts)

    def test_cache_only_projects_existing_reader_without_other_settings(self):
        from scripts import run_aws_public_source_handoff as handoff
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            key, hosts, root = base/'key', base/'hosts', base/'checkout'
            managed = handoff.public_auth_override(key, hosts)
            publisher = managed['services']['morning-pipeline']
            publisher['environment']['KIWOOM_REST_APP_SECRET'] = 'never copy'
            publisher['volumes'].append({'type':'bind','source':str(base/'private'), 'target':'/app/private'})
            publisher['mem_limit'] = '1g'
            projected, actual_key, actual_hosts = handoff.cache_only_auth_override(managed, root)
            self.assertEqual(actual_key, key.resolve())
            self.assertEqual(actual_hosts, hosts.resolve())
            self.assertEqual(list(projected['services']), ['public-release'])
            public = projected['services']['public-release']
            self.assertEqual(set(public['environment']), {'GIT_SSH_COMMAND'})
            self.assertEqual(len(public['volumes']), 2)
            self.assertTrue(all(item['read_only'] for item in public['volumes']))
            self.assertNotIn('mem_limit', public)

    def test_cache_only_rejects_writable_or_unsafe_reader(self):
        from scripts import run_aws_public_source_handoff as handoff
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, key, hosts = base/'checkout', base/'key', base/'hosts'
            cases = ('writable', 'duplicate', 'inside-checkout', 'relaxed-ssh')
            for case in cases:
                with self.subTest(case=case):
                    managed = handoff.public_auth_override(key, hosts)
                    publisher = managed['services']['morning-pipeline']
                    if case == 'writable': publisher['volumes'][0]['read_only'] = False
                    if case == 'duplicate': publisher['volumes'].append(dict(publisher['volumes'][0]))
                    if case == 'inside-checkout': publisher['volumes'][0]['source'] = str(root/'key')
                    if case == 'relaxed-ssh': publisher['environment']['GIT_SSH_COMMAND'] = 'ssh -o StrictHostKeyChecking=no'
                    with self.assertRaises(RuntimeError):
                        handoff.cache_only_auth_override(managed, root)

    def test_cache_harness_verifies_main_then_passes_only_auth_overlay(self):
        content = (Path(__file__).resolve().parents[1]/'scripts/run_real_kstock_harness.sh').read_text()
        cached = content[content.index('compose_file_args=()'):]
        self.assertIn('cache_only_auth_override', cached)
        self.assertLess(cached.index('verify_canonical_target(target'), cached.index('compose_file_args+=(-f'))
        self.assertIn('trap \'rm -f -- "$public_auth_override_path"\' EXIT', cached)
        self.assertIn('--reuse-current-cache', cached)

    def test_public_handoff_probes_canonical_origin_not_private_bundle_remote(self):
        from scripts import run_aws_public_source_handoff as handoff
        target = 'a' * 40
        result = subprocess.CompletedProcess([], 0, target + '\trefs/heads/main\n', '')
        with mock.patch.object(handoff.subprocess, 'run', return_value=result) as probe:
            self.assertEqual(handoff.verify_canonical_target(target), handoff.CANONICAL_ORIGIN)
        self.assertEqual(probe.call_args.args[0], [
            'git', 'ls-remote', '--exit-code', handoff.CANONICAL_ORIGIN, 'refs/heads/main',
        ])
        self.assertEqual(probe.call_args.kwargs['env']['GIT_TERMINAL_PROMPT'], '0')
        for status, output in ((128, ''), (0, 'b' * 40 + '\trefs/heads/main\n')):
            with self.subTest(status=status), mock.patch.object(
                handoff.subprocess, 'run', return_value=subprocess.CompletedProcess([], status, output, '')
            ):
                with self.assertRaisesRegex(RuntimeError, 'Canonical main verification|current approved canonical main'):
                    handoff.verify_canonical_target(target)

    def test_real_git_snapshot_preserves_shared_source_and_checks_remote_main(self):
        from scripts import aws_public_source_snapshot as snapshot
        from scripts import public_release_source as identity

        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            live = base / "live"
            live.mkdir()
            git = lambda *args: snapshot.run(["git", "-C", str(live), *args])
            git("init", "-b", "main")
            git("config", "user.name", "KSTOCK isolated test")
            git("config", "user.email", "test@example.invalid")
            git("config", "core.autocrlf", "false")
            public = live / "public-web/src/page.ts"
            public.parent.mkdir(parents=True)
            public.write_text("export const version = 1;\n", encoding="utf-8")
            generated = live / "public-web/public/data/manifest.json"
            generated.parent.mkdir(parents=True)
            generated.write_text("{}\n", encoding="utf-8")
            private = live / "domains/private.py"
            private.parent.mkdir()
            private.write_text("unchanged = True\n", encoding="utf-8")
            git("add", "--", "public-web", "domains")
            git("update-index", "--add", "--cacheinfo", "160000," + "a" * 40 + ",.workbench/external/reference")
            git("commit", "-m", "baseline")
            baseline = git("rev-parse", "HEAD")
            public.write_text("export const version = 2;\n", encoding="utf-8")
            git("add", "--", "public-web/src/page.ts")
            git("commit", "-m", "public-only")
            target = git("rev-parse", "HEAD")
            bundle = base / "source.bundle"
            git("bundle", "create", str(bundle), "refs/heads/main", "^" + baseline)
            git("checkout", "--detach", baseline)
            git_before = git("show-ref")
            work = base / "handoff"
            work.mkdir()
            prepared = snapshot.prepare_source(live, bundle, "refs/heads/main", target, baseline, work)
            self.assertEqual(prepared["changed_paths"], ["public-web/src/page.ts"])
            source = Path(prepared["source"])
            self.assertFalse((source / "public-web/public/data/manifest.json").exists())
            self.assertEqual((source / "domains/private.py").read_bytes(), private.read_bytes())
            owned = snapshot.prepare_identity(Path(prepared["git_dir"]), source, target, baseline,
                                              work, str(live), prepared["changed_paths"])
            self.assertEqual(git("rev-parse", "HEAD"), baseline)
            self.assertEqual(git("show-ref"), git_before)
            self.assertFalse((owned / "git/objects/info/alternates").exists())
            commit_file = owned / "source-commit"
            commit_file.write_text(target + "\n", encoding="utf-8")
            env = {"KSTOCK_PUBLIC_SOURCE_GIT_DIR": str(owned / "git")}
            with mock.patch.object(identity, "PUBLIC_GIT_PATH", owned / "git"), mock.patch.object(
                identity, "IMAGE_COMMIT_PATH", commit_file
            ):
                self.assertEqual(pipeline._release_source_identity(source, env), (target, "main"))
                pipeline._assert_production_source_ready(source, env)
                calculation = identity.public_calculation_environment(live, env)
                self.assertEqual(calculation["KSTOCK_SOURCE_COMMIT"], baseline)
                self.assertEqual(calculation["KSTOCK_PUBLIC_RELEASE_COMMIT"], target)
                self.assertEqual(calculation["KIWOM_REST_LIVE_ORDERS"], "0")
                changed = source / "public-web/src/page.ts"
                changed.write_text("unreviewed change\n", encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "source changes outside generated public data"):
                    pipeline._assert_production_source_ready(source, env)
                changed.write_text("export const version = 2;\n", encoding="utf-8")
                git("update-ref", "refs/heads/main", baseline, target)
                with self.assertRaisesRegex(RuntimeError, "verified current remote main"):
                    pipeline._assert_production_source_ready(source, env)
                git("checkout", "--detach", target)
                with self.assertRaisesRegex(RuntimeError, "shared calculation source changed"):
                    identity.public_calculation_environment(live, env)

    def test_public_path_boundary_rejects_private_formula_and_runtime_changes(self):
        from scripts.aws_public_source_snapshot import validate_public_paths
        validate_public_paths(["public-web/src/page.ts", "scripts/public_search_history.py", "scripts/run_kstock_site_harness.ps1"])
        validate_public_paths(["wiki/flows/linux-docker-pages-autotrade.md",
                               "scripts/run_test_suite.py", "config/wiki_code_rag_scenarios.json"])
        validate_public_paths(["domains/market_data/public_chart_history.py",
                               "domains/market_data/kiwoom_rest_client.py",
                               "scripts/refresh_public_chart_history.py",
                               "scripts/run_linux_autotrade_scheduler.py"])
        validate_public_paths([".agents/skills/kstock-feature-evolution/references/tradingview-aside-playbook.md"])
        for path in ("domains/orders/submit.py", "shared/analysis/price_features.py", "compose.yaml",
                     "Dockerfile", "linux_autotrade.env", "scripts/run_linux_trading_scheduler.py",
                     ".agents/skills/kstock-feature-evolution/scripts/run.py"):
            with self.subTest(path=path), self.assertRaisesRegex(RuntimeError, "Not a public-only source change"):
                validate_public_paths([path])

    def test_completed_collection_reuse_rejects_ambiguous_or_overwritten_evidence(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = argparse.Namespace(project_root=root, event="post_close", reuse_completed_collection=True,
                                      resume_after_collection=False, reuse_current_cache=False,
                                      collection_receipt=None, status_path=root / "run.json")
            with self.assertRaisesRegex(RuntimeError, "explicit receipt"):
                pipeline.run_pipeline(args)
            args.collection_receipt = args.status_path
            with self.assertRaisesRegex(RuntimeError, "must not be overwritten"):
                pipeline.run_pipeline(args)

    def test_remote_main_probe_fails_closed_on_changed_main_and_transport_failure(self):
        from scripts.public_release_source import verify_remote_main
        for code, stdout in ((0, "b" * 40 + "\trefs/heads/main\n"), (128, ""), (0, "")):
            result = subprocess.CompletedProcess([], code, stdout, "")
            with mock.patch("scripts.public_release_source.subprocess.run", return_value=result):
                with self.assertRaisesRegex(RuntimeError, "verified current remote main"):
                    verify_remote_main(Path("."), "main", "a" * 40)

    def test_remote_main_probe_accepts_ancestor_and_rejects_unpushed_commit(self):
        from scripts.public_release_source import verify_remote_main
        if shutil.which("git") is None:
            self.skipTest("git is unavailable")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            origin, work = root / "origin.git", root / "work"
            environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            environment.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
            def git(*args, cwd=work):
                return subprocess.run(["git", *args], cwd=cwd, env=environment, check=True,
                                      capture_output=True, text=True).stdout.strip()
            git("init", "--bare", "--quiet", "-b", "main", str(origin), cwd=root)
            git("clone", "--quiet", str(origin), str(work), cwd=root)
            git("checkout", "--quiet", "-B", "main")
            def commit(message):
                (work / "note.txt").write_text(message, encoding="utf-8")
                git("add", "note.txt")
                git("commit", "--quiet", "-m", message)
                return git("rev-parse", "HEAD")
            released = commit("released")
            git("push", "--quiet", "origin", "main")
            commit("docs pushed during the release")
            git("push", "--quiet", "origin", "main")
            # The released revision is behind remote main but still contained.
            git("checkout", "--quiet", released)
            verify_remote_main(work, "main", released, git_environment=environment)
            git("checkout", "--quiet", "main")
            unpushed = commit("never pushed")
            with self.assertRaisesRegex(RuntimeError, "verified current remote main"):
                verify_remote_main(work, "main", unpushed, git_environment=environment)

    def test_remote_main_probe_preserves_image_shallow_boundary(self):
        from scripts.public_release_source import verify_remote_main
        if shutil.which("git") is None:
            self.skipTest("git is unavailable")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            origin, work, image = root / "origin.git", root / "work", root / "image.git"
            environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            environment.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
            def git(*args, cwd=work):
                return subprocess.run(["git", *args], cwd=cwd, env=environment, check=True,
                                      capture_output=True, text=True).stdout.strip()
            git("init", "--bare", "--quiet", "-b", "main", str(origin), cwd=root)
            git("clone", "--quiet", str(origin), str(work), cwd=root)
            git("commit", "--quiet", "--allow-empty", "-m", "baseline")
            baseline = git("rev-parse", "HEAD")
            git("commit", "--quiet", "--allow-empty", "-m", "installed image")
            released = git("rev-parse", "HEAD")
            git("branch", "public-image")
            git("commit", "--quiet", "--allow-empty", "-m", "new main")
            git("push", "--quiet", "origin", "main", "public-image")
            git("clone", "--quiet", "--bare", "--depth=1", "--branch=public-image",
                origin.as_uri(), str(image), cwd=root)
            boundary = (image / "shallow").read_bytes()
            image_environment = {**environment, "GIT_DIR": str(image), "GIT_WORK_TREE": str(work)}
            verify_remote_main(work, "main", released, git_environment=image_environment)
            # The same image must be rejected when actual main no longer contains it.
            git("update-ref", "refs/heads/main", baseline, cwd=origin)
            with self.assertRaisesRegex(RuntimeError, "verified current remote main"):
                verify_remote_main(work, "main", released, git_environment=image_environment)
            self.assertEqual((image / "shallow").read_bytes(), boundary)


class PublicAnomalyReuseProbeTest(unittest.TestCase):
    def test_valid_api_snapshot_is_reusable_only_for_the_verified_identity(self):
        receipt = {'snapshot_id': 'snapshot', 'as_of_date': '2026-09-22', 'universe_fingerprint': 'universe'}
        response = LinuxMorningPipelineContractTest._ip_response(json.dumps({'ok': True, 'data': {'snapshot': receipt}}))
        with mock.patch.object(pipeline.urllib.request, 'urlopen', return_value=response):
            self.assertTrue(pipeline._public_anomaly_is_servable('http://127.0.0.1:8100', receipt))
            with self.assertRaisesRegex(ValueError, 'different snapshots'):
                pipeline._public_anomaly_is_servable('http://127.0.0.1:8100', {**receipt, 'snapshot_id': 'other'})

    def test_api_staleness_requires_collection_but_service_failure_does_not(self):
        for error, expected in [('stale_anomaly_snapshot', False), ('invalid_anomaly_snapshot', None)]:
            failure = pipeline.urllib.error.HTTPError('http://127.0.0.1:8100/api/anomaly/summary', 503, 'Unavailable', {}, io.BytesIO(json.dumps({'ok': False, 'error': error}).encode()))
            with self.subTest(error=error), mock.patch.object(pipeline.urllib.request, 'urlopen', side_effect=failure):
                if expected is False:
                    self.assertFalse(pipeline._public_anomaly_is_servable('http://127.0.0.1:8100', {}))
                else:
                    with self.assertRaisesRegex(ValueError, 'HTTP 503'):
                        pipeline._public_anomaly_is_servable('http://127.0.0.1:8100', {})

    def test_unreadable_api_response_is_not_treated_as_stale_market_data(self):
        with mock.patch.object(pipeline.urllib.request, 'urlopen', side_effect=TimeoutError('unavailable')):
            with self.assertRaisesRegex(ValueError, 'could not read'):
                pipeline._public_anomaly_is_servable('http://127.0.0.1:8100', {})


if __name__ == "__main__":
    unittest.main()
