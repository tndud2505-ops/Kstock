from __future__ import annotations

import hashlib
import json
import os
import subprocess
import shutil
from pathlib import Path
from unittest import mock

import pytest

from scripts import run_linux_morning_pipeline as pipeline
from scripts.run_aws_public_source_handoff import reviewed_compose_files
from scripts import verify_kstock_public_site_browser as browser_check


def test_browser_heap_follows_existing_cgroup_budget():
    with mock.patch.object(browser_check.sys, "platform", "linux"), mock.patch.object(
        browser_check.Path, "read_text", return_value=str(1024 * 1024 * 1024),
    ):
        assert browser_check._browser_launch_args() == ["--js-flags=--max-old-space-size=256"]
        launch = mock.Mock(return_value="browser")
        playwright = mock.Mock()
        playwright.chromium.launch = launch
        assert browser_check._launch_browser(playwright) == "browser"
        assert launch.call_args.kwargs["args"] == browser_check._browser_launch_args()
    with mock.patch.object(browser_check.sys, "platform", "linux"), mock.patch.object(
        browser_check.Path, "read_text", return_value="max",
    ):
        assert browser_check._browser_launch_args() == []
    with mock.patch.object(browser_check.sys, "platform", "win32"), mock.patch.object(
        browser_check.Path, "read_text",
    ) as read:
        assert browser_check._browser_launch_args() == []
        read.assert_not_called()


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
    assert "public_deploy" not in pipeline.COLLECTION_RESUME_FAILURE_STAGES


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


def test_unified_source_upload_preserves_its_environment(tmp_path):
    owner = {"NODE_OPTIONS": "--trace-warnings --max-old-space-size=4096",
             "CLOUDFLARE_API_TOKEN": "publication-fixture-token"}
    result = pipeline._public_upload_environment(owner, tmp_path)
    assert result["CLOUDFLARE_API_TOKEN"] == owner["CLOUDFLARE_API_TOKEN"]
    assert result["NODE_OPTIONS"] == "--trace-warnings --max-old-space-size=512"
    assert owner["NODE_OPTIONS"].endswith("4096")


def test_independent_public_source_upload_uses_its_git_environment(tmp_path):
    with mock.patch.object(pipeline, "public_git_environment", return_value={
        "GIT_DIR": "/opt/kstock/public-source.git", "NODE_OPTIONS": "--trace-warnings",
    }):
        result = pipeline._public_upload_environment({}, tmp_path)
    assert result["GIT_DIR"] == "/opt/kstock/public-source.git"
    assert result["NODE_OPTIONS"] == "--trace-warnings --max-old-space-size=512"


def test_pages_batches_bound_transport_without_changing_worker_uploads():
    script = Path(__file__).resolve().parents[1] / "scripts/run_bounded_public_upload.mjs"
    code = """
      const { boundedPagesSource, childExitCode } = await import(process.argv[1]);
      const original = 'MAX_BUCKET_SIZE = 40 * 1024 * 1024; BULK_UPLOAD_CONCURRENCY2 = 3; BULK_UPLOAD_CONCURRENCY = 3;';
      const actual = boundedPagesSource(original);
      if (!actual.includes('MAX_BUCKET_SIZE = 8 * 1024 * 1024;') ||
          !actual.includes('BULK_UPLOAD_CONCURRENCY2 = 1;') ||
          !actual.includes('BULK_UPLOAD_CONCURRENCY = 3;')) throw Error('transport mismatch');
      for (const changed of ['', original + original]) {
        let rejected = false; try { boundedPagesSource(changed); } catch { rejected = true; }
        if (!rejected) throw Error('unreviewed uploader accepted');
      }
      if (childExitCode({status: null, signal: 'SIGKILL'}) !== 1 || childExitCode({status: 37}) !== 37) throw Error('child failure hidden');
    """
    subprocess.run(["node", "--input-type=module", "-e", code, script.as_uri()], check=True)


def test_bounded_wrapper_invokes_pinned_cli_and_propagates_failure(tmp_path):
    package = tmp_path / "wrangler"
    binary = package / "bin"
    cli = package / "wrangler-dist"
    binary.mkdir(parents=True)
    cli.mkdir()
    (binary / "wrangler").write_text("pinned package locator")
    metadata = package / "package.json"
    metadata.write_text(json.dumps({"name": "wrangler", "version": "4.111.0"}))
    (cli / "cli.js").write_text("""
      let MAX_BUCKET_SIZE, BULK_UPLOAD_CONCURRENCY2, BULK_UPLOAD_CONCURRENCY;
      MAX_BUCKET_SIZE = 40 * 1024 * 1024;
      BULK_UPLOAD_CONCURRENCY2 = 3;
      BULK_UPLOAD_CONCURRENCY = 3;
      console.log(JSON.stringify({bucket:MAX_BUCKET_SIZE, concurrency:BULK_UPLOAD_CONCURRENCY2,
        worker:BULK_UPLOAD_CONCURRENCY, args:process.argv.slice(2)}));
      process.exit(37);
    """)
    script = Path(__file__).resolve().parents[1] / "scripts/run_bounded_public_upload.mjs"
    environment = dict(os.environ, PATH=str(binary) + os.pathsep + os.environ["PATH"])
    result = subprocess.run([shutil.which("node"), str(script), "pages", "deploy", "dist"],
                            env=environment, capture_output=True, text=True)
    assert result.returncode == 37
    assert json.loads(result.stdout) == {"bucket": 8 * 1024 * 1024, "concurrency": 1,
                                        "worker": 3, "args": ["pages", "deploy", "dist"]}
    assert list(cli.glob("kstock-pages-*.js")) == []
    metadata.write_text(json.dumps({"name": "wrangler", "version": "4.112.0"}))
    wrong = subprocess.run([shutil.which("node"), str(script)], env=environment, capture_output=True, text=True)
    assert wrong.returncode == 1 and "Pinned Wrangler" in wrong.stderr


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
    settings = {"mem_limit": 123456, "memswap_limit": 246912,
                "cgroup_parent": "kstock.slice", "oom_score_adj": 500}
    services["morning-pipeline"].update(cgroup_parent="kstock.slice", oom_score_adj=500)
    memory.write_text(json.dumps({"services": {"morning-pipeline": settings}}))
    assert reviewed_compose_files(root, override, existing, services)[-1] == memory
    memory.write_text(json.dumps({"services": {"morning-pipeline": {**settings, "oom_score_adj": -500}}}))
    with pytest.raises(RuntimeError, match="actual installed"):
        reviewed_compose_files(root, override, existing, services)
    memory.write_text(json.dumps({"services": {"morning-pipeline": {**settings, "environment": {"UNREVIEWED": "1"}}}}))
    with pytest.raises(RuntimeError, match="more than installed"):
        reviewed_compose_files(root, override, existing, services)
