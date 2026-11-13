"""Publish a completed UI-only change using the existing sealed-release pipeline.

Run after committing/pushing the reviewed change to main, not on every save.
No broker, engine, profile selection, or AWS activation is invoked here.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.resolve_public_release_validation_profile import _is_sensitive, resolve_source_baseline, PUBLISHER_ONLY_FILES
from scripts.seal_public_pages_dist import _sha256_tree
from scripts.sync_kstock_public_bundle import sync_bundle

ORIGIN = "https://www.kstockclock.com"
ALIASES = (ORIGIN, "https://kstockclock.com")
HARNESS_FILES = {
    "tests/test_chart_annotations_contract.py",
    "scripts/run_public_ui_release.py",
    "scripts/build_public_pages_bundle.ps1",
    "public-web/vite.config.ts",
    "scripts/run_kstock_site_harness.ps1",
    "scripts/run_sealed_dist_browser_smoke.py",
    "scripts/invoke_sealed_dist_browser_smoke.ps1",
    "scripts/deploy_public_pages_bundle.ps1",
    "scripts/resolve_public_release_validation_profile.py",
    "scripts/seal_public_pages_dist.py",
    "tests/test_public_deploy_fast_gate_contract.py",
    "tests/test_public_browser_sidecar.py",
    "scripts/verify_kstock_public_site_browser.py",
    "tests/test_public_adfit_score_cleanup_contract.py",
    "tests/test_public_anomaly_contract.py",
    "tests/test_longterm_anomaly_mobile_css_contract.py",
    "tests/test_public_mobile_list_release_contract.py",
    "tests/test_public_mobile_scanner_state_contract.py",
    "tests/test_stock_price_chart_interaction_contract.py",
    "tests/test_public_web_scaffold_contract.py",
    "tests/test_shared_public_ui_contract.py",
    "tests/test_public_ui_release.py",
    "tests/test_public_route_shell_contract.py",
    "public-web/scripts/check-chart-display.mjs",
    "public-web/scripts/generate-route-shells.mjs",
    "public-web/scripts/verify-adsense-readiness.mjs",
    "public-web/public/ads/adcash-300x250.html",
    "public-web/public/404.html",
}

# Shared display copy/formatters and existing-data view models only. Scoring
# and parameter utilities remain outside this lane.
PRESENTATION_FILES = {
    "ui-shared/utils/publicChartScoreHelp.ts",
    "ui-shared/utils/publicMetricHelp.ts",
    "ui-shared/utils/publicScoreExplanation.ts",
    "ui-shared/utils/stockIndustryPerformance.ts",
    "ui-shared/types/publicStocks.ts",
}


def _outside_static_build(path: str) -> bool:
    from scripts.aws_public_source_snapshot import is_public_path
    if path.startswith(("domains/execution/", "tests/")):
        return True
    return not (_is_sensitive(path) or is_public_path(path)
                or path.startswith(("ui-shared/", "public-web/", ".agents/")))


def assert_ui_paths(paths: list[str]) -> None:
    rejected = [p for p in paths if _is_sensitive(p) or not (
        p.startswith(("public-web/src/", "ui-shared/components/", "docs/", "project-communication/"))
        # Skill notes and wiki Markdown are documentation, not static-site executables.
        or (p.startswith((".agents/skills/", "wiki/")) and p.endswith(".md"))
        or p in HARNESS_FILES | PRESENTATION_FILES | PUBLISHER_ONLY_FILES | {"AGENTS.md", "CLAUDE.md", "AI_CONTEXT.md", "ui-shared/styles/chartSeries.css", "ui-shared/styles/stockDetailV2.css"}
    )]
    # The release reuses production data byte-for-byte, so only paths that build
    # the static site or compute public data can make it a non-UI release.
    rejected = [p for p in rejected if not _outside_static_build(p)]
    if rejected:
        raise RuntimeError(f"Not a UI-only release; use the owning release workflow: {rejected}")


def marker(origin: str = ORIGIN) -> dict:
    request = Request(origin + "/release-marker.json", headers={
        "Cache-Control": "no-cache", "Accept": "application/json", "User-Agent": "KSTOCK-ui-release/1",
    })
    with urlopen(request, timeout=25) as response:
        result = json.load(response)
    if (not isinstance(result, dict)
        or not re.fullmatch(r"[0-9a-f]{40}", str(result.get("git_commit", "")))
        or not re.fullmatch(r"[0-9a-f]{64}", str(result.get("data_sha256", "")))
        or not re.fullmatch(r"[0-9a-f]{64}", str(result.get("asset_sha256", "")))
        or result.get("deployment_mode") != "production"):
        raise RuntimeError("Invalid production release marker")
    return result


def identity(value: dict) -> tuple:
    return tuple(value[k] for k in ("git_commit", "data_sha256", "asset_sha256"))


def git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], check=True,
                            capture_output=True, text=True, encoding="utf-8")
    return result.stdout.strip()


@contextmanager
def release_lock(root: Path):
    # A process-owned OS lock also excludes other worktrees; crashes release it.
    import msvcrt
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    with (common / "public-ui-release.lock").open("a+b") as stream:
        stream.seek(0)
        if not stream.read(1):
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def powershell(root: Path, script: str, *args: str) -> None:
    print(f"STEP {script}", flush=True)
    env = dict(os.environ)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    env["PYTHONUTF8"] = "1"
    log = root / "tmp" / (script + ".log")
    with log.open("w", encoding="utf-8") as output:
        shell = shutil.which("pwsh") or "powershell.exe"
        result = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass",
                                 "-File", str(root / "scripts" / script), "-ProjectRoot", str(root), *args],
                                cwd=root, env=env, stdout=output, stderr=subprocess.STDOUT)
    if result.returncode:
        print(log.read_text(encoding="utf-8", errors="replace")[-6000:], flush=True)
        raise RuntimeError(f"{script} failed; log={log}")
    print(f"PASS {script}; log={log}", flush=True)


def release(root: Path, cache: Path | None, check_only: bool = False) -> dict:
    root = root.resolve()
    with release_lock(root):
        if git(root, "status", "--porcelain"):
            raise RuntimeError("Commit the reviewed UI change first; unrelated work is never auto-staged")
        git(root, "fetch", "--quiet", "origin", "main")
        head = git(root, "rev-parse", "HEAD")
        if head != git(root, "rev-parse", "origin/main"):
            raise RuntimeError("Push/merge the reviewed change to main first; HEAD must equal origin/main")
        before = marker()
        # No force-push or obsolete-source publication through this UI lane.
        baseline = resolve_source_baseline(root, before, head)
        paths = git(root, "diff", "--name-only", baseline, head).splitlines()
        assert_ui_paths(paths)
        if check_only:
            return {"status": "preflight_ok", "commit": head, "changed_paths": paths}
        if before["git_commit"] == head:
            if any(identity(marker(alias)) != identity(before) for alias in ALIASES):
                raise RuntimeError("Production aliases disagree; no duplicate upload was attempted")
            return {"status": "already_deployed", "commit": head}

        tmp = root / "tmp"
        tmp.mkdir(exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="ui-release-", dir=tmp))
        (run / "previous-production.json").write_text(json.dumps(before, indent=2), encoding="utf-8")
        staged = run / "data"
        cache = cache or root / "public-web/dist/data"
        if cache and cache.is_dir() and _sha256_tree(cache, excluded=set())[0] == before["data_sha256"]:
            print("Reusing hash-verified production data cache", flush=True)
            shutil.copytree(cache, staged)
        else:
            print("Downloading current production data with manifest hash verification", flush=True)
            sync_bundle(base_url=ORIGIN, data_root=staged, timeout=30, max_workers=16,
                        strict_freshness=False)
        if _sha256_tree(staged, excluded=set())[0] != before["data_sha256"]:
            raise RuntimeError("Production data changed during download; old data will not be published")
        # Build from the verified input directly. Never rename a checkout data
        # directory that a preview/browser/editor may still hold open on Windows.
        powershell(root, "build_public_pages_bundle.ps1", "-PublicApiBase", "http://127.0.0.1:8100",
                   "-DeploymentMode", "production", "-BuildProfile", "release",
                   "-ValidationProfile", "ui-fast", "-StaticOnly", "-AllowStaleScanSnapshot",
                   "-DataRoot", str(staged), "-ComparisonReceipt", str(run / "previous-production.json"))
        receipt = json.loads((root / "public-web/dist/.kstock-release-receipt.json").read_text(encoding="utf-8"))
        if receipt["data_sha256"] != before["data_sha256"]:
            raise RuntimeError("UI-only build modified production data; refusing upload")
        powershell(root, "invoke_sealed_dist_browser_smoke.ps1")
        if identity(marker()) != identity(before):
            raise RuntimeError("Another publisher changed production; rerun with the new baseline")
        # The canonical deployer verifies clean HEAD/main, seal, smoke receipt and uploaded assets.
        powershell(root, "deploy_public_pages_bundle.ps1", "-PublicApiBase", "http://127.0.0.1:8100",
                   "-ProjectName", "kiwom-public-web", "-PagesOrigin", ORIGIN,
                   "-Branch", "main", "-ProductionBranch", "main", "-DeploymentMode", "production",
                   "-ValidationProfile", "ui-fast", "-CommitHash", head, "-StaticOnly", "-SkipApiChecks")
        for alias in ALIASES:
            for attempt in range(6):
                if identity(marker(alias)) == identity(receipt):
                    break
                if attempt == 5:
                    raise RuntimeError(f"Upload finished but production alias mismatch: {alias}; inspect rollback")
                time.sleep(3)
        return {"status": "deployed", "commit": head, "url": ORIGIN,
                "data_sha256": receipt["data_sha256"], "recovery_directory": str(run)}


def main() -> int:
    # Some Windows launchers retain cp949; a diagnostic emoji must not hide the actual error.
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--data-cache", type=Path, help="Optional read-only copy of production data; verified against live marker")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(release(args.project_root, args.data_cache, args.check_only), ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"UI release stopped: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
