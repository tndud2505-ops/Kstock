from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from unittest import mock

import pytest

from scripts import run_linux_morning_pipeline as pipeline
from scripts.run_aws_public_source_handoff import reviewed_compose_files


def sealed_receipt():
    asset = b"sealed browser entry"
    return asset, {"version": "kstock-public-release-v1", "git_commit": "a" * 40,
        "deployment_mode": "production", "validation_profile": "full",
        "data_sha256": "b" * 64, "asset_sha256": "c" * 64, "asset_file_count": 1,
        "asset_files": [{"path": "assets/index.js", "bytes": len(asset),
                         "sha256": hashlib.sha256(asset).hexdigest()}]}


def test_zero_exit_progress_is_not_publication_proof():
    _, receipt = sealed_receipt()
    with mock.patch.object(pipeline, "_fetch") as fetch:
        with pytest.raises(RuntimeError, match="exit code alone"):
            pipeline._verify_public_deployment("kiwom-public-web", "Uploading... (2057/9968)", receipt, production=True)
    fetch.assert_not_called()
    assert "public_deploy_verification" not in pipeline.COLLECTION_RESUME_FAILURE_STAGES


def test_publication_requires_exact_markers_and_sealed_asset():
    asset, receipt = sealed_receipt()
    def fetch(url, **kwargs):
        return asset if url.endswith("/assets/index.js") else json.dumps(receipt).encode()
    with mock.patch.object(pipeline, "_fetch", side_effect=fetch) as requests:
        result = pipeline._verify_public_deployment("kiwom-public-web", "Deployment complete! https://1234abcd.kiwom-public-web.pages.dev", receipt, production=True)
    assert result["status"] == "verified"
    assert result["verified_asset_count"] == 1
    assert len(result["verified_origins"]) == 3
    assert requests.call_count == 4


def test_publication_rejects_previous_marker():
    _, receipt = sealed_receipt()
    old = dict(receipt, git_commit="d" * 40)
    with mock.patch.object(pipeline, "_fetch", return_value=json.dumps(old).encode()), mock.patch.object(pipeline.time, "sleep"):
        with pytest.raises(RuntimeError, match="does not match"):
            pipeline._verify_public_deployment("kiwom-public-web", "https://1234abcd.kiwom-public-web.pages.dev", receipt, production=True)


def test_publication_rejects_changed_browser_asset():
    _, receipt = sealed_receipt()
    def fetch(url, **kwargs):
        return b"changed" if url.endswith("/assets/index.js") else json.dumps(receipt).encode()
    with mock.patch.object(pipeline, "_fetch", side_effect=fetch):
        with pytest.raises(RuntimeError, match="differs"):
            pipeline._verify_public_deployment("kiwom-public-web", "https://1234abcd.kiwom-public-web.pages.dev", receipt, production=False)


def test_upload_heap_is_bounded_without_mutating_owner_environment():
    owner = {"NODE_OPTIONS": "--trace-warnings --max-old-space-size=4096"}
    result = pipeline._public_upload_environment(owner)
    assert result["NODE_OPTIONS"] == "--trace-warnings --max-old-space-size=512"
    assert owner["NODE_OPTIONS"].endswith("4096")


@pytest.mark.skipif(os.name != "posix", reason="AWS-only Compose overlay admission uses Linux paths")
def test_public_handoff_preserves_only_actual_memory_overlay(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    override = tmp_path / "public-source.json"
    memory = tmp_path / "memory.json"
    memory.write_text(json.dumps({"services": {"morning-pipeline": {"mem_limit": 123456, "memswap_limit": 246912}}}))
    memory.chmod(0o600)
    services = {"morning-pipeline": {"memory": 123456, "memory_swap": 246912}}
    existing = f"COMPOSE_FILE={root / 'compose.yaml'}:{override}:{memory}\n"
    assert reviewed_compose_files(root, override, existing, services)[-1] == memory
    memory.write_text(json.dumps({"services": {"morning-pipeline": {"mem_limit": 654321, "memswap_limit": 246912}}}))
    with pytest.raises(RuntimeError, match="actual installed"):
        reviewed_compose_files(root, override, existing, services)
