from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from scripts import prune_kstock_docker_artifacts as artifacts
from scripts.prune_kstock_docker_artifacts import (
    maintain_storage,
    require_storage_capacity,
    select_retired_kstock_refs,
    select_retired_rollback_refs,
)


class FakeStorageDocker:
    """The real subprocess wrapper is exercised without a Docker daemon."""

    def __init__(self, images: list[dict], containers: list[dict] | None = None):
        self.images = {item["Id"]: dict(item) for item in images}
        self.containers = containers or []
        self.calls: list[list[str]] = []
        self.processes = f"{os.getpid()} 1 python-maintenance\n1 0 bash /app/scripts/run_aws_source_handoff.sh\n"
        self.retag = None
        self.cascade = None
        self.inspect_error = False
        self.cache_error = False

    def __call__(self, command, *, capture_output, text, check, timeout):
        assert capture_output and text and 0 < timeout <= 300
        self.calls.append(command)
        code, output, error = 0, "", ""
        if command[0] == "ps":
            output = self.processes
        elif command[:3] == ["docker", "system", "df"]:
            output = '{"Type":"Images","Reclaimable":"native Docker report"}\n'
        elif command[:3] == ["docker", "image", "ls"]:
            output = "\n".join(self.images)
        elif command[:3] == ["docker", "image", "inspect"]:
            identifiers = command[5:]
            if not check and self.inspect_error:
                code, error = 1, "daemon unavailable"
            elif any(identifier not in self.images for identifier in identifiers):
                code, error = 1, "Error: No such image"
            else:
                if not check and identifiers == [self.retag]:
                    self.images[self.retag]["RepoTags"] = ["used-pick:just-tagged"]
                output = "\n".join(json.dumps(self.images[identifier]) for identifier in identifiers)
        elif command[:2] == ["docker", "ps"]:
            output = "\n".join(item["Id"] for item in self.containers)
        elif command[:3] == ["docker", "container", "inspect"]:
            output = "\n".join(json.dumps(item) for item in self.containers)
        elif command[:3] == ["docker", "image", "rm"]:
            assert command[3] == "--no-prune" and len(command) == 5
            self.images.pop(command[-1])
            if self.cascade:
                self.images.pop(self.cascade, None)
        elif command[:3] == ["docker", "builder", "prune"]:
            assert command[3:] == ["--all", "--force", "--filter", "until=168h"]
            code = 1 if self.cache_error else 0
            output = "Total reclaimed space: 1.087GB"
        else:
            raise AssertionError(f"Unexpected subprocess: {command}")
        result = subprocess.CompletedProcess(command, code, output, error)
        if check and code:
            raise subprocess.CalledProcessError(code, command, output, error)
        return result


def storage_image(number: int, *, age_days: float = 10, tags: list[str] | None = None) -> dict:
    return {"Id": "sha256:" + f"{number:064x}", "RepoTags": tags or [], "Size": 1024,
            "Created": (datetime.now(timezone.utc) - timedelta(days=age_days)).isoformat()}


def fake_fcntl() -> types.ModuleType:
    module = types.ModuleType("fcntl")
    module.LOCK_EX, module.LOCK_NB = 2, 4
    module.flock = Mock()
    return module


class DockerArtifactRetentionTests(unittest.TestCase):
    def test_keeps_latest_tags_per_rollback_repository(self) -> None:
        rows = [
            ("kstock-rollback-trading", "20260807T010000Z"),
            ("kstock-rollback-trading", "20260806T010000Z"),
            ("kstock-rollback-trading", "20260805T010000Z"),
            ("kstock-rollback-trading", "20260804T010000Z"),
            ("kstock-rollback-public", "20260807T020000Z"),
            ("kstock-rollback-public", "20260806T020000Z"),
            ("kstock-rollback-public-research", "deploy-20260807T030000Z"),
            ("kstock-rollback-public-research", "20260806T030000Z"),
            ("kstock-rollback-public-research", "deploy-20260805T030000Z"),
            ("kstock-public-api", "latest"),
            ("unrelated", "20260801T010000Z"),
        ]

        self.assertEqual(
            select_retired_rollback_refs(rows, keep=2),
            [
                "kstock-rollback-public-research:deploy-20260805T030000Z",
                "kstock-rollback-trading:20260805T010000Z",
                "kstock-rollback-trading:20260804T010000Z",
            ],
        )

    def test_rejects_zero_retention(self) -> None:
        with self.assertRaises(ValueError):
            select_retired_rollback_refs([], keep=0)

    def test_selects_only_exact_kstock_transient_refs(self) -> None:
        rows = [
            ("kstock-prebuild-rollback-public-api", "20261009T010203Z"),
            ("kstock-prebuild-rollback-not-a-service", "20261009T010203Z"),
            ("kstock-public-source", "build-" + "a" * 40),
            ("kstock-public-source", "b" * 40),
            ("kstock-public-source", "rollback-20261009T010203Z"),
            ("kstock-public-source", "rollback-20261008T010203Z"),
            ("kstock-public-api", "latest"),
            ("kstock-morning-pipeline", "latest"),
            ("kstock-manual-public-recovery", "old"),
            ("used-pick-api", "latest"),
        ]

        self.assertEqual(
            select_retired_kstock_refs(
                rows, rollback_keep=1, public_source_rollback_keep=1
            ),
            [
                "kstock-manual-public-recovery:old",
                "kstock-prebuild-rollback-public-api:20261009T010203Z",
                "kstock-public-source:" + "b" * 40,
                "kstock-public-source:build-" + "a" * 40,
                "kstock-public-source:rollback-20261008T010203Z",
            ],
        )

    def test_rejects_zero_combined_retention(self) -> None:
        with self.assertRaises(ValueError):
            select_retired_kstock_refs(
                [], rollback_keep=0, public_source_rollback_keep=0
            )

    def test_full_deploy_retires_all_public_source_rollbacks(self) -> None:
        rows = [
            ("kstock-public-source", "rollback-20261009T010203Z"),
            ("kstock-public-source", "rollback-20261008T010203Z"),
        ]

        self.assertEqual(
            select_retired_kstock_refs(
                rows, rollback_keep=1, public_source_rollback_keep=0
            ),
            [
                "kstock-public-source:rollback-20261008T010203Z",
                "kstock-public-source:rollback-20261009T010203Z",
            ],
        )


class StorageMaintenanceTests(unittest.TestCase):
    def test_protects_tags_containers_recovery_and_age_while_removing_exact_ids(self) -> None:
        images = [storage_image(number) for number in range(1, 12)]
        images[0]["RepoTags"] = ["kstock:latest", "used-pick:latest"]
        images[5] = storage_image(6, age_days=1)
        images[7] = storage_image(8, age_days=9)
        containers = [
            {"Id": "running", "Name": "/kstock", "Image": images[1]["Id"]},
            {"Id": "stopped", "Name": "/used-pick", "Image": images[2]["Id"]},
        ]
        docker = FakeStorageDocker(images, containers)
        docker.retag, docker.cascade = images[8]["Id"], images[6]["Id"]
        locks = fake_fcntl()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            handoff = root / "tmp/source-handoff.retained"
            handoff.mkdir(parents=True)
            backup = root / "backups/retained"
            backup.mkdir(parents=True)
            (backup / "rollback.compose.yaml").write_text(f'image: {images[3]["Id"]}\n')
            (handoff / "runtime.json").write_text(json.dumps({"image": images[4]["Id"]}))
            (root / "tmp/other_recovery.required").write_text(images[9]["Id"])
            (backup / "old-images.json").write_text(json.dumps({"image": images[10]["Id"]}))
            environment = {"KSTOCK_DEPLOY_BACKUP_ROOT": str(root / "backups")}
            with patch.dict(os.environ, environment, clear=True), patch.dict(sys.modules, {"fcntl": locks}), \
                    patch.object(artifacts.subprocess, "run", side_effect=docker), \
                    patch.object(artifacts.shutil, "disk_usage", return_value=shutil._ntuple_diskusage(100 * 1024**3, 80 * 1024**3, 20 * 1024**3)):
                receipt = maintain_storage(root, execute=True)
            self.assertTrue(receipt["ok"], receipt)
            self.assertTrue(receipt["identities_preserved"])
            self.assertEqual({item["id"] for item in receipt["candidates"]},
                             {images[number - 1]["Id"] for number in (7, 8, 9)})
            self.assertEqual(receipt["removed_image_ids"], [images[7]["Id"]])
            self.assertEqual(receipt["already_removed_image_ids"], [images[6]["Id"]])
            self.assertEqual(receipt["skipped"], [{"id": images[8]["Id"], "reason": "now tagged"}])
            self.assertEqual(receipt["protected_recovery_image_count"], 4)
            self.assertEqual(locks.flock.call_count, 2)
            self.assertTrue(receipt["builder_cache"]["executed"])
            self.assertTrue((backup / "rollback.compose.yaml").is_file())
            self.assertTrue((root / "tmp/other_recovery.required").is_file())

    def test_dry_run_and_busy_or_failed_execution_preserve_runtime(self) -> None:
        image = storage_image(1)
        locks = fake_fcntl()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tmp").mkdir()
            with patch.dict(os.environ, {"KSTOCK_DEPLOY_BACKUP_ROOT": str(root / "backups")}, clear=True), \
                    patch.dict(sys.modules, {"fcntl": locks}), \
                    patch.object(artifacts.shutil, "disk_usage", return_value=shutil._ntuple_diskusage(100, 20, 80)):
                docker = FakeStorageDocker([image])
                with patch.object(artifacts.subprocess, "run", side_effect=docker):
                    receipt = maintain_storage(root, minimum_free_bytes=50)
                    self.assertTrue(receipt["ok"])
                    self.assertIsNone(receipt["disk_reclaimed_bytes"])
                    self.assertFalse(receipt["builder_cache"]["executed"])
                    self.assertFalse(any(command[2:3] in (["rm"], ["prune"]) for command in docker.calls))
                    locks.flock.assert_not_called()
                    for name in artifacts.RECOVERY_MARKERS:
                        marker = root / "tmp" / name
                        marker.touch()
                        with self.assertRaisesRegex(RuntimeError, "unresolved recovery"):
                            maintain_storage(root, execute=True, minimum_free_bytes=50)
                        self.assertTrue(marker.exists())
                        marker.unlink()
                    locks.flock.side_effect = BlockingIOError()
                    with self.assertRaisesRegex(RuntimeError, "busy"):
                        maintain_storage(root, execute=True, minimum_free_bytes=50)
                    locks.flock.side_effect = None
                # Wrong inherited descriptors cannot bypass ownership of the expected paths.
                with (root / "wrong.lock").open("w") as wrong, \
                        patch.dict(os.environ, {"KSTOCK_DEPLOY_LOCK_FD": str(wrong.fileno())}), \
                        patch.object(artifacts.subprocess, "run") as run:
                    with self.assertRaisesRegex(RuntimeError, "identity mismatch"):
                        maintain_storage(root, execute=True, minimum_free_bytes=50)
                    run.assert_not_called()
                # Correct inherited locks survive both an operation failure and core exit.
                with (root / "tmp/aws_deploy_harness.lock").open("a") as deploy, \
                        (root / "tmp/aws_runtime_recreation.lock").open("a") as runtime, \
                        patch.dict(os.environ, {"KSTOCK_DEPLOY_LOCK_FD": str(deploy.fileno()),
                                                "KSTOCK_RUNTIME_RECREATION_LOCK_FD": str(runtime.fileno())}):
                    docker = FakeStorageDocker([image])
                    docker.processes += "999999 1 docker build -t shared .\n"
                    with patch.object(artifacts.subprocess, "run", side_effect=docker):
                        with self.assertRaisesRegex(RuntimeError, "active build/handoff"):
                            maintain_storage(root, execute=True, minimum_free_bytes=50)
                    docker = FakeStorageDocker([image])
                    docker.inspect_error = True
                    with patch.object(artifacts.subprocess, "run", side_effect=docker):
                        receipt = maintain_storage(root, execute=True, minimum_free_bytes=50)
                    self.assertFalse(receipt["ok"])
                    self.assertTrue(receipt["identities_preserved"])
                    self.assertEqual(receipt["removed_image_ids"], [])
                    self.assertFalse(receipt["builder_cache"]["executed"])
                    self.assertEqual(set(docker.images), {image["Id"]})
                    os.fstat(deploy.fileno())
                    os.fstat(runtime.fileno())

    def test_disk_floor_is_docker_free_and_unmet_capacity_fails_after_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            disk = shutil._ntuple_diskusage(100, 50, 50)
            with patch.object(artifacts.shutil, "disk_usage", return_value=disk), \
                    patch.object(artifacts.subprocess, "run") as run:
                self.assertEqual(require_storage_capacity(root, 50),
                                 {"ok": True, "total_bytes": 100, "free_bytes": 50, "minimum_free_bytes": 50})
                with self.assertRaisesRegex(RuntimeError, "free=50.*minimum=51.*total=100"):
                    require_storage_capacity(root, 51)
                run.assert_not_called()
            docker = FakeStorageDocker([])
            with patch.dict(os.environ, {"KSTOCK_DEPLOY_BACKUP_ROOT": str(root / "backups")}, clear=True), \
                    patch.dict(sys.modules, {"fcntl": fake_fcntl()}), \
                    patch.object(artifacts.subprocess, "run", side_effect=docker), \
                    patch.object(artifacts.shutil, "disk_usage", return_value=disk):
                receipt = maintain_storage(root, execute=True, minimum_free_bytes=51)
            self.assertFalse(receipt["ok"])
            self.assertFalse(receipt["capacity"]["ok"])
            self.assertTrue(receipt["builder_cache"]["executed"])
            self.assertIn("before heavy writes", receipt["capacity"]["error"])


if __name__ == "__main__":
    unittest.main()
