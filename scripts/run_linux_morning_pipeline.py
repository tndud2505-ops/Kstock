"""Run collection or a cache-only static Pages release on Linux.

This is deliberately separate from the Windows Scheduled Task pipeline.  It
does not import or start Kiwoom OpenAPI, account, order, cancel, or autotrade
code.  Normal collection uses only the explicit Kiwoom REST market-data
allowlist.  ``--reuse-current-cache`` is stricter: it performs no Kiwoom/KRX
collection, no fixed-outbound-IP probe, and no public-API export.  It validates
the existing static cache, builds it, validates ``dist``, and uploads it.
"""

from __future__ import annotations

import argparse
from collections import deque
from contextlib import contextmanager
import hashlib
import ipaddress
try:
    import fcntl
except ImportError:  # Windows-side dry-run and unit-test fallback.
    fcntl = None  # type: ignore[assignment]
import json
import os
import re
import signal
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
import time
from typing import Mapping
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.universe.symbol_exclusion_policy import filter_public_codes, public_data_exclusion_codes
from domains.universe.tradable_core import (
    TRADABLE_CORE_REFERENCE_PATH,
    load_tradable_core_codes,
    load_tradable_core_reference_codes,
    load_tradable_core_reference_rows,
    require_exact_tradable_core_membership,
    resolve_tradable_core_reference_path,
    tradable_core_membership_identity,
)
from domains.anomaly.premarket_readiness import (
    ANOMALY_MAX_PROVIDER_SESSION_LAG,
    validate_anomaly_premarket_data,
    write_anomaly_premarket_receipt,
)
from scripts.public_scan_snapshot_release import (
    public_scan_snapshot_paths,
    seal_public_scan_snapshot_release,
    verify_public_scan_snapshot_release,
)
from scripts.prune_kstock_docker_artifacts import require_storage_capacity
from scripts.public_release_source import public_git_environment, public_calculation_environment, verify_remote_main, IMAGE_COMMIT_PATH
from scripts.verify_sealed_public_preview import MARKER_FIELDS, _asset_path, _fetch
KST = ZoneInfo("Asia/Seoul")
REST_CREDENTIAL_ALIASES = (
    ("KIWOOM_REST_APP_KEY", "KIWOM_REST_APP_KEY"),
    ("KIWOOM_REST_APP_SECRET", "KIWOM_REST_APP_SECRET"),
    ("KIWOOM_REST_ACCESS_TOKEN", "KIWOM_REST_ACCESS_TOKEN"),
)
PARTITIONED_HEAVY_WORK_LOCK_NAME = "partitioned_heavy_work.lock"
LINUX_MORNING_PIPELINE_LOCK_NAME = "linux_morning_pipeline.lock"
COLLECTION_STAGE_NAMES = frozenset(
    {"rest_daily_core", "rest_scan_core", "rest_anomaly_core", "longterm_research"}
)
COLLECTION_RESUME_FAILURE_STAGES = frozenset(
    {
        "public_static_export",
        "public_source_quality",
        "public_release_receipt_write",
        "public_web_build",
        "public_bundle_quality",
        "public_release_receipt_dist_verify",
        "public_dist_quarantine",
        "public_smoke",
    }
)
COLLECTION_RESUME_MAX_AGE_SECONDS = 12 * 60 * 60


def _is_preupload_file_limit_rejection(previous: Mapping[str, object]) -> bool:
    """Recognize Wrangler's local file-count rejection, never an uncertain upload."""
    if previous.get("failed_stage") != "public_deploy_verification":
        return False
    if "public_deployment_receipt" in previous:
        return False
    stages = previous.get("stages")
    deploy = stages.get("public_deploy") if isinstance(stages, dict) else None
    if not isinstance(deploy, dict) or type(deploy.get("exit_code")) is not int or deploy["exit_code"] != 1:
        return False
    output = re.sub(r"\x1b\[[0-9;]*m", "", str(deploy.get("stdout_tail") or ""))
    if re.search(r"https?://", output):
        return False
    return bool(re.search(
        r"Error: Pages only supports up to [1-9][0-9,]* files in a deployment "
        r"for your current plan\. Ensure you have specified your build output directory correctly\.",
        output,
    ))


FIXED_IP_CHECK_ENDPOINTS = (
    "https://api.ipify.org",
    "https://checkip.amazonaws.com",
)
FIXED_IP_CHECK_ENDPOINT_ALLOWLIST = frozenset(FIXED_IP_CHECK_ENDPOINTS)
FIXED_IP_CHECK_DEFAULT_RETRIES = 2
FIXED_IP_CHECK_MAX_RETRIES = 4
FIXED_IP_CHECK_TIMEOUT_SECONDS = 5
FIXED_IP_CHECK_INITIAL_BACKOFF_SECONDS = 0.25


@contextmanager
def _exclusive_process_lock(path: Path, *, busy_error: str):
    """Own one host-visible lock without making nested tape work self-deadlock."""

    path.parent.mkdir(parents=True, exist_ok=True)
    handle = None
    fallback_lock = False
    try:
        if fcntl is not None:
            handle = path.open("w", encoding="utf-8")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                handle.close()
                handle = None
                raise RuntimeError(busy_error) from exc
        else:
            try:
                handle = path.open("x", encoding="utf-8")
            except FileExistsError as exc:
                raise RuntimeError(busy_error) from exc
            fallback_lock = True
        handle.write(f"{os.getpid()}\n")
        handle.flush()
        yield
    finally:
        if handle is not None:
            if fcntl is not None and not fallback_lock:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()
        if fallback_lock:
            path.unlink(missing_ok=True)


def _public_anomaly_is_servable(api_base: str, receipt: Mapping[str, object]) -> bool:
    """Reuse only what the running public API accepts, including its freshness policy.

    A stale response requests collection. Other availability/identity failures
    stop with evidence instead of triggering an unrelated multi-hour collection.
    Cache-only releases never call this network probe.
    """
    url = api_base.rstrip('/') + '/api/anomaly/summary'
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            error = json.loads(exc.read())
        except (ValueError, OSError):
            error = {}
        if exc.code == 503 and isinstance(error, dict) and error.get('error') == 'stale_anomaly_snapshot':
            return False
        raise ValueError(f'Public anomaly availability probe failed: HTTP {exc.code}') from exc
    except (OSError, ValueError) as exc:
        raise ValueError('Public anomaly availability probe could not read a valid response') from exc
    data = payload.get('data') if isinstance(payload, dict) else None
    snapshot = data.get('snapshot') if isinstance(data, dict) else None
    if not isinstance(payload, dict) or payload.get('ok') is not True or not isinstance(snapshot, dict) or any(
        not receipt.get(key) or snapshot.get(key) != receipt[key]
        for key in ('snapshot_id', 'as_of_date', 'universe_fingerprint')
    ):
        raise ValueError('Public anomaly API and verified collection receipt identify different snapshots')
    return True


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _parse_datetime(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed


def _validate_collection_resume_started_at(
    value: object,
    *,
    now: datetime | None = None,
) -> datetime:
    previous_started = _parse_datetime(value)
    if previous_started is None:
        raise RuntimeError("collection resume evidence has an invalid start time")
    observed_at = (now or datetime.now(KST)).astimezone(KST)
    age_seconds = (
        observed_at - previous_started.astimezone(KST)
    ).total_seconds()
    if age_seconds < 0 or age_seconds > COLLECTION_RESUME_MAX_AGE_SECONDS:
        raise RuntimeError("collection resume evidence is stale")
    return previous_started


def _load_env(path: Path, target: dict[str, str]) -> None:
    if not path.is_file():
        raise RuntimeError(f"environment file not found: {path}")
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if separator and key.strip() and key.strip() not in target:
            target[key.strip()] = value.strip().strip('"').strip("'")


def _normalize_rest_credential_aliases(environment: dict[str, str]) -> None:
    """Accept the canonical KIWOOM spelling and the legacy KIWOM spelling."""
    for canonical, legacy in REST_CREDENTIAL_ALIASES:
        if not str(environment.get(canonical) or "").strip() and str(environment.get(legacy) or "").strip():
            environment[canonical] = environment[legacy]


def _rest_credential(environment: dict[str, str], canonical: str, legacy: str) -> str:
    return str(environment.get(canonical) or environment.get(legacy) or "").strip()


def _write_status(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _append_stage_log(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)


def _directory_tree_sha256(root: Path) -> str:
    """Hash an entire deploy directory, including paths and file sizes."""
    base = root.resolve()
    if not base.is_dir():
        raise RuntimeError(f"deploy directory not found: {base}")
    digest = hashlib.sha256()
    files = sorted(path for path in base.rglob("*") if path.is_file() or path.is_symlink())
    if not files:
        raise RuntimeError(f"deploy directory is empty: {base}")
    for path in files:
        if path.is_symlink():
            raise RuntimeError(f"deploy directory contains a symlink: {path}")
        relative = path.relative_to(base).as_posix()
        file_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        digest.update(f"{relative}\0{path.stat().st_size}\0{file_digest}\n".encode("utf-8"))
    return digest.hexdigest()


def _progress_from_line(line: str, stage: str) -> dict[str, object] | None:
    """Normalize a child progress JSON line for the live status file."""
    try:
        payload = json.loads(line)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict) or "processed" not in payload or "total" not in payload:
        return None
    try:
        processed = int(payload["processed"])
        total = int(payload["total"])
    except (TypeError, ValueError):
        return None
    if processed < 0 or total < 0:
        return None
    progress = dict(payload)
    progress.update(
        {
            "progress": True,
            "stage": str(payload.get("stage") or stage),
            "processed": processed,
            "total": total,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    if "completed" not in progress:
        progress["completed"] = int(progress.get("success") or 0) + int(progress.get("refreshed") or 0) + int(progress.get("reused") or 0)
    if "failed" not in progress:
        progress["failed"] = int(progress.get("failures") or 0)
    return progress


def _progress_display(progress: dict[str, object]) -> str:
    processed = int(progress.get("processed") or 0)
    total = int(progress.get("total") or 0)
    completed = progress.get("completed")
    failed = progress.get("failed")
    text = f"[progress] {progress.get('stage')}: {processed}/{total}"
    if completed is not None:
        text += f" completed={completed}"
    if failed is not None:
        text += f" failed={failed}"
    last_code = str(progress.get("last_code") or "").strip()
    if last_code:
        text += f" last={last_code}"
    return text


def _redact(value: object, environment: dict[str, str]) -> str:
    text = str(value or "")
    for name in (
        "KIWOOM_REST_APP_KEY",
        "KIWOOM_REST_APP_SECRET",
        "KIWOOM_REST_ACCESS_TOKEN",
        "KIWOM_REST_APP_KEY",
        "KIWOM_REST_APP_SECRET",
        "KIWOM_REST_ACCESS_TOKEN",
        "CLOUDFLARE_API_TOKEN",
        "OPENDART_API_KEY",
    ):
        secret = str(environment.get(name) or "")
        if len(secret) >= 4:
            text = text.replace(secret, "[redacted]")
    return text


def _without_secrets(environment: dict[str, str], *, include_cloudflare: bool = False) -> dict[str, str]:
    blocked = {
        "OPENDART_API_KEY",
        "KIWOOM_REST_APP_KEY",
        "KIWOOM_REST_APP_SECRET",
        "KIWOOM_REST_ACCESS_TOKEN",
        "KIWOM_REST_APP_KEY",
        "KIWOM_REST_APP_SECRET",
        "KIWOM_REST_ACCESS_TOKEN",
    }
    if not include_cloudflare:
        blocked.add("CLOUDFLARE_API_TOKEN")
    return {key: value for key, value in environment.items() if key not in blocked}



def _stage_environment(name: str, environment: dict[str, str]) -> dict[str, str]:
    if name in {"rest_daily_core", "rest_scan_core", "rest_anomaly_core", "rest_company_fundamentals"}:
        return {key: value for key, value in environment.items() if key != "OPENDART_API_KEY"}
    result = _without_secrets(environment)
    if name in {"opendart_company_financials", "opendart_stock_disclosures"} and "OPENDART_API_KEY" in environment:
        result["OPENDART_API_KEY"] = environment["OPENDART_API_KEY"]
    return result


def _validate_secret_file(path: Path) -> None:
    if os.name != "posix":
        return
    # Windows bind mounts appear as 0777 inside a Linux Docker container.
    # The local Windows harness opts into this narrow exception explicitly;
    # the AWS Linux service must keep the normal chmod 600 requirement.
    if _truthy(os.environ.get("KIWOM_ALLOW_DOCKER_SECRET_FILE_MODE")):
        return
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        raise RuntimeError(f"secret environment file must be owner-readable only (chmod 600): {path} mode={mode:04o}")


def _public_effective_counts(
    project_root: Path,
    *,
    reuse_current_cache: bool = False,
) -> tuple[int, int, int]:
    scan_path = project_root / "public-web" / "public" / "data" / "scan-snapshot.json"
    if reuse_current_cache:
        source_codes = load_tradable_core_codes(scan_path)
    else:
        source_codes = load_tradable_core_reference_codes(
            resolve_tradable_core_reference_path(project_root=project_root)
        )
    effective_codes = filter_public_codes(source_codes)
    return len(effective_codes), len(source_codes), len(effective_codes)


def _materialize_active_common_universe(
    project_root: Path,
    *,
    reference_codes: list[str],
) -> tuple[Path, dict[str, object]]:
    """Seal the validated scanner membership for all downstream collectors."""
    scan_path = project_root / "cache" / "latest_scan.json"
    payload = json.loads(scan_path.read_text(encoding="utf-8-sig"))
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise RuntimeError("The validated REST scan must contain an items list")
    active_codes = [str(item.get("code") or "").strip() for item in items]
    active_identity = tradable_core_membership_identity(active_codes)
    reference_identity = tradable_core_membership_identity(reference_codes)
    if not set(active_identity["codes"]).issubset(reference_identity["codes"]):
        raise RuntimeError("The active REST scan is not a subset of the canonical reference")

    reference_rows = load_tradable_core_reference_rows(
        resolve_tradable_core_reference_path(project_root=project_root)
    )
    row_by_code = {str(row.get("code") or "").strip(): row for row in reference_rows}
    active_rows = [row_by_code[code] for code in active_codes]
    target = project_root / "cache" / "active_common_universe.json"
    temporary = target.with_suffix(target.suffix + ".tmp")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_text(
        json.dumps(active_rows, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, target)
    return target, {
        "count": active_identity["count"],
        "fingerprint": active_identity["fingerprint"],
        "codes": list(active_codes),
        "reference_count": reference_identity["count"],
        "excluded_count": int(reference_identity["count"]) - int(active_identity["count"]),
    }


def _load_latest_scan_codes(scan_path: Path) -> list[str]:
    payload = json.loads(Path(scan_path).read_text(encoding="utf-8-sig"))
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise RuntimeError("The partitioned live scan must contain an items list")
    codes = [str(item.get("code") or "").strip() for item in items]
    identity = tradable_core_membership_identity(codes)
    return list(identity["codes"])


def _validate_longterm_resume_evidence(
    path: Path,
    *,
    expected_codes: list[str] | tuple[str, ...],
) -> dict[str, object]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(candidates, list) or any(
        not isinstance(candidate, dict) for candidate in candidates
    ):
        raise RuntimeError("collection resume long-term candidates are invalid")
    candidate_codes = [str(candidate.get("code") or "").strip() for candidate in candidates]
    identity = require_exact_tradable_core_membership(
        candidate_codes,
        expected_codes,
        actual_label="collection resume long-term evidence",
    )
    diagnostics = payload.get("diagnostics")
    provenance = payload.get("point_in_time_provenance")
    if not isinstance(diagnostics, dict) or not isinstance(provenance, dict):
        raise RuntimeError("collection resume long-term evidence is incomplete")
    expected_count = int(identity["count"])
    if (
        str(payload.get("freshness_status") or "") != "fresh"
        or int(diagnostics.get("input_rows") or -1) != expected_count
        or int(diagnostics.get("candidate_count") or -1) != expected_count
        or int(provenance.get("membership_count") or -1) != expected_count
        or str(provenance.get("membership_fingerprint") or "")
        != str(identity["fingerprint"])
        or provenance.get("point_in_time_membership") is not True
        or provenance.get("point_in_time_features") is not True
        or provenance.get("point_in_time_price") is not True
        or provenance.get("lookahead_free") is not True
    ):
        raise RuntimeError("collection resume long-term evidence is invalid")
    return {
        "count": expected_count,
        "fingerprint": identity["fingerprint"],
        "generated_at": str(payload.get("generated_at") or ""),
    }


def _validate_runtime_environment(
    environment: dict[str, str],
    *,
    public_api_base: str,
    skip_deploy: bool,
    reuse_current_cache: bool = False,
) -> int:
    if _truthy(environment.get("KIWOM_REST_LIVE_ORDERS")) or _truthy(environment.get("KIWOM_GATEWAY_ENABLE_LIVE_ORDERS")):
        raise RuntimeError("Linux public pipeline refuses live-order environment flags")
    if not reuse_current_cache:
        if str(environment.get("KIWOM_MARKET_DATA_PROVIDER") or "rest").strip().lower() != "rest":
            raise RuntimeError("Linux public pipeline requires KIWOM_MARKET_DATA_PROVIDER=rest")
        for canonical, legacy in REST_CREDENTIAL_ALIASES[:2]:
            value = _rest_credential(environment, canonical, legacy)
            if not value or value.startswith("replace_with_"):
                raise RuntimeError(f"{canonical} is not configured")

        base_url = str(environment.get("KIWOM_REST_BASE_URL") or "https://api.kiwoom.com").strip()
        parsed_base = urlsplit(base_url)
        if (
            parsed_base.scheme != "https"
            or parsed_base.hostname not in {"api.kiwoom.com", "mockapi.kiwoom.com"}
            or parsed_base.port not in (None, 443)
            or parsed_base.username is not None
            or parsed_base.password is not None
            or parsed_base.path not in {"", "/"}
            or parsed_base.query
            or parsed_base.fragment
        ):
            raise RuntimeError("KIWOM_REST_BASE_URL must be an official Kiwoom HTTPS origin")

    parsed_api = urlsplit(str(public_api_base or "").strip())
    if (
        parsed_api.scheme != "http"
        or parsed_api.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed_api.port not in (None, 80, 8100)
        or parsed_api.username is not None
        or parsed_api.password is not None
        or parsed_api.path not in {"", "/"}
        or parsed_api.query
        or parsed_api.fragment
    ):
        raise RuntimeError("KIWOM_PUBLIC_API_BASE must be a loopback HTTP origin")
    if not skip_deploy and not str(environment.get("CLOUDFLARE_API_TOKEN") or "").strip():
        raise RuntimeError("Unattended public deploy requires CLOUDFLARE_API_TOKEN")
    try:
        stage_timeout = int(str(environment.get("KIWOM_PIPELINE_STAGE_TIMEOUT_SECONDS") or "10800"))
    except ValueError as exc:
        raise RuntimeError("KIWOM_PIPELINE_STAGE_TIMEOUT_SECONDS must be an integer") from exc
    if stage_timeout < 60:
        raise RuntimeError("KIWOM_PIPELINE_STAGE_TIMEOUT_SECONDS must be at least 60")
    return stage_timeout


def _resolve_smoke_timeout_seconds(environment: Mapping[str, str]) -> int:
    # Full browser verification plus seal checks took about 23 minutes on the
    # shared Linux host. Keep one bounded budget with room for that observed run.
    raw = str(environment.get("KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS") or "1800").strip()
    try:
        timeout_seconds = int(raw)
    except ValueError as exc:
        raise RuntimeError("KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS must be an integer") from exc
    if not 60 <= timeout_seconds <= 1800:
        raise RuntimeError("KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS must be between 60 and 1800")
    return timeout_seconds


def _release_source_identity(project_root: Path, environment: Mapping[str, str]) -> tuple[str, str]:
    expected_commit = str(environment.get("KSTOCK_SOURCE_COMMIT") or "").strip().lower()
    branch = str(environment.get("KIWOM_PUBLIC_PAGES_BRANCH") or "main").strip()
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=project_root,
            env=public_git_environment(project_root, environment),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise RuntimeError("release source identity requires git rev-parse HEAD") from exc
    commit = result.stdout.strip().lower() if result.returncode == 0 else ""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise RuntimeError("release source HEAD must resolve to an exact 40-hex git commit")
    if expected_commit and expected_commit != commit:
        raise RuntimeError(
            "KSTOCK_SOURCE_COMMIT does not match the checked-out git HEAD: "
            f"expected={expected_commit} actual={commit}"
        )
    return commit, branch or "main"


def _public_deploy_command(project_name: str, branch: str, commit: str) -> list[str]:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise RuntimeError("public deploy commit must be an exact 40-hex git commit")
    return [
        "npm", "exec", "--yes", "--package=wrangler@4.111.0", "--",
        "node", "../scripts/run_bounded_public_upload.mjs",
        "pages",
        "deploy",
        "dist",
        "--project-name",
        project_name,
        "--branch",
        branch,
        "--commit-hash",
        commit,
    ]


def _public_upload_environment(environment: Mapping[str, str], project_root: Path | None = None) -> dict[str, str]:
    result = _without_secrets(environment, include_cloudflare=True)
    if project_root is not None:
        git_environment = public_git_environment(project_root, result)
        if git_environment is not None:
            result = git_environment
    # Bound V8's heap while Wrangler hashes/encodes thousands of public assets;
    # the publisher's existing container cap and sealed assets stay unchanged.
    options = re.sub(r"--max[-_]old[-_]space[-_]size(?:=|\s+)\d+", "", result.get("NODE_OPTIONS", "")).strip()
    result["NODE_OPTIONS"] = f"{options} --max-old-space-size=512".strip()
    return result


def _verify_public_deployment(project_name: str, output: str, receipt: Mapping[str, object], *, production: bool) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", project_name):
        raise RuntimeError("Invalid Pages project identity")
    matches = re.findall(r"https://[0-9a-f]{8,32}\." + re.escape(project_name) + r"\.pages\.dev\b", output)
    if not matches:
        raise RuntimeError("Public upload has no deployment URL; exit code alone is not publication proof")
    deployment_url = matches[-1]
    bases = [deployment_url]
    if production:
        bases.extend(["https://www.kstockclock.com", "https://kstockclock.com"])
    for base in bases:
        for attempt in range(6):
            try:
                marker = json.loads(_fetch(base + "/release-marker.json", timeout_seconds=15, maximum_bytes=1024 * 1024))
                if any(marker.get(field) != receipt.get(field) for field in MARKER_FIELDS):
                    raise RuntimeError(f"Public release marker does not match the sealed release: {base}")
                break
            except (OSError, ValueError, RuntimeError):
                if attempt == 5:
                    raise
                time.sleep(3)
    # Check the immutable deployment's browser entry assets against the seal.
    assets = receipt.get("asset_files")
    if not isinstance(assets, list) or not assets:
        raise RuntimeError("Sealed public release has no browser assets")
    for descriptor in assets:
        path = _asset_path(descriptor.get("path"))
        size = int(descriptor["bytes"])
        payload = _fetch(deployment_url + "/" + path, timeout_seconds=15, maximum_bytes=size)
        if len(payload) != size or hashlib.sha256(payload).hexdigest() != descriptor["sha256"]:
            raise RuntimeError(f"Deployed browser asset differs from the sealed release: {path}")
    return {"status": "verified", "deployment_url": deployment_url,
            "git_commit": receipt["git_commit"], "data_sha256": receipt["data_sha256"],
            "asset_sha256": receipt["asset_sha256"], "verified_origins": bases,
            "verified_asset_count": len(assets)}


def _assert_release_source_unchanged(
    project_root: Path,
    environment: Mapping[str, str],
    *,
    sealed_commit: str,
    sealed_branch: str,
) -> None:
    current_commit, current_branch = _release_source_identity(project_root, environment)
    if (current_commit, current_branch) != (sealed_commit, sealed_branch):
        raise RuntimeError(
            "release source changed after dist sealing: "
            f"sealed={sealed_commit}/{sealed_branch} "
            f"current={current_commit}/{current_branch}"
        )


def _assert_scheduled_public_source_ready(project_root: Path, environment: dict[str, str]) -> None:
    """Daily data publication belongs to the installed, immutable source release.

    Promoting new source still verifies current canonical main in the handoff.
    Advancing unrelated main files must not stop an approved collector's data.
    """
    embedded = IMAGE_COMMIT_PATH.read_text(encoding='utf-8').strip()
    commit, branch = _release_source_identity(project_root, environment)
    if not re.fullmatch(r'[0-9a-f]{40}', embedded) or embedded != commit or branch != 'main':
        raise RuntimeError('Scheduled public release source does not match the installed image')
    _assert_production_source_ready(project_root, environment, require_current_remote_main=False)


def _assert_production_source_ready(
    project_root: Path,
    environment: dict[str, str],
    *,
    require_current_remote_main: bool = True,
) -> None:
    expected_branch = str(environment.get("KIWOM_PUBLIC_PAGES_BRANCH") or "main").strip()
    git_environment = public_git_environment(project_root, environment)
    branch_result = subprocess.run(
        ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
        cwd=project_root,
        env=git_environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    branch = branch_result.stdout.strip() if branch_result.returncode == 0 else ""
    if branch != expected_branch:
        raise RuntimeError(
            f"production Pages deploy requires the checked-out branch to be {expected_branch!r}; observed={branch or 'detached/unknown'}"
        )

    head_result = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=project_root,
        env=git_environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    head_commit = head_result.stdout.strip().lower() if head_result.returncode == 0 else ""
    if not re.fullmatch(r"[0-9a-f]{40}", head_commit):
        raise RuntimeError(
            "production source requires HEAD to resolve to an exact commit"
        )

    # Collection may use the coherent deployed source while a newer release is
    # awaiting handoff. A cached origin/main is not publication authority:
    # publication verifies the actual remote main, even after bundle-based handoff.
    if require_current_remote_main:
        verify_remote_main(project_root, expected_branch, head_commit, git_environment=git_environment)

    status_result = subprocess.run(
        [
            "git",
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
            "--",
            ".",
            ":(exclude).gitignore",
            ":(exclude)docs",
            ":(exclude).workbench",
            ":(exclude).obsidian",
            ":(exclude)KIWOMWEB",
            ":(exclude)tests",
        ],
        cwd=project_root,
        env=git_environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if status_result.returncode:
        raise RuntimeError("production Pages deploy could not inspect the Git worktree")
    # Docs, review artifacts, editor state, local KIWOMWEB logs, and the
    # Windows checkout's .gitignore and the pre-deploy-only tests are not part
    # of the Pages image or execution runtime. Generated public data is the only
    # remaining mutable source accepted for production deploy.
    allowed_prefix = "public-web/public/data/"
    transient_generated_path = re.compile(
        r"^public-web/public/\.(?:data-staging|data-backup)-[0-9a-f]{32}/"
    )
    violations: list[str] = []
    for raw_line in status_result.stdout.splitlines():
        if len(raw_line) < 4:
            continue
        status_code = raw_line[:2]
        path = raw_line[3:].strip()
        if " -> " in path:
            path = path.rsplit(" -> ", 1)[-1]
        normalized_path = path.replace("\\", "/")
        if normalized_path.startswith(allowed_prefix):
            continue
        if transient_generated_path.match(normalized_path):
            continue
        if status_code == " M":
            # The production container mounts the host .git directory read-only.
            # Git cannot refresh index stat metadata there, so files copied into
            # the image can appear modified even when their content is identical.
            # Keep the guard fail-closed, but reject only a real content diff.
            diff_result = subprocess.run(
                ["git", "diff", "--quiet", "--no-ext-diff", "--", path],
                cwd=project_root,
                env=git_environment,
                capture_output=True,
                check=False,
            )
            if diff_result.returncode == 0:
                continue
            if diff_result.returncode != 1:
                raise RuntimeError(
                    f"production Pages deploy could not verify Git content for {path}"
                )
        violations.append(path)
    if violations:
        sample = ", ".join(violations[:10])
        raise RuntimeError(
            "production Pages deploy found source changes outside generated public data: "
            f"{sample}"
        )


def _fixed_ip_preflight(environment: dict[str, str]) -> str:
    expected = str(environment.get("KIWOM_REST_EXPECTED_OUTBOUND_IP") or "").strip()
    if not expected:
        raise RuntimeError("KIWOM_REST_EXPECTED_OUTBOUND_IP is required")
    try:
        expected_ip = ipaddress.ip_address(expected)
    except ValueError as exc:
        raise RuntimeError("KIWOM_REST_EXPECTED_OUTBOUND_IP is invalid") from exc
    if expected_ip.version != 4:
        raise RuntimeError("KIWOM_REST_EXPECTED_OUTBOUND_IP must be an IPv4 address")

    configured_endpoints = str(
        environment.get("KIWOM_REST_OUTBOUND_IP_CHECK_ENDPOINTS") or ""
    ).strip()
    legacy_primary = str(environment.get("KIWOM_REST_OUTBOUND_IP_CHECK_URL") or "").strip()
    if configured_endpoints:
        endpoints = tuple(
            dict.fromkeys(part.strip() for part in configured_endpoints.split(",") if part.strip())
        )
    elif legacy_primary:
        endpoints = tuple(dict.fromkeys((legacy_primary, FIXED_IP_CHECK_ENDPOINTS[1])))
    else:
        endpoints = FIXED_IP_CHECK_ENDPOINTS
    unsupported = [url for url in endpoints if url not in FIXED_IP_CHECK_ENDPOINT_ALLOWLIST]
    if unsupported:
        raise RuntimeError("fixed outbound IP check endpoint override contains an unsupported endpoint")
    if not endpoints or len(endpoints) > len(FIXED_IP_CHECK_ENDPOINT_ALLOWLIST):
        raise RuntimeError("fixed outbound IP check endpoint override is invalid")

    raw_retries = str(
        environment.get("KIWOM_REST_OUTBOUND_IP_CHECK_RETRIES")
        or FIXED_IP_CHECK_DEFAULT_RETRIES
    ).strip()
    try:
        retry_count = int(raw_retries)
    except ValueError as exc:
        raise RuntimeError("KIWOM_REST_OUTBOUND_IP_CHECK_RETRIES must be an integer") from exc
    if not 0 <= retry_count <= FIXED_IP_CHECK_MAX_RETRIES:
        raise RuntimeError(
            f"KIWOM_REST_OUTBOUND_IP_CHECK_RETRIES must be between 0 and {FIXED_IP_CHECK_MAX_RETRIES}"
        )

    for endpoint in endpoints:
        for attempt in range(retry_count + 1):
            try:
                with urllib.request.urlopen(
                    endpoint,
                    timeout=FIXED_IP_CHECK_TIMEOUT_SECONDS,
                ) as response:
                    observed = response.read(64).decode("utf-8").strip()
            except (OSError, TimeoutError):
                if attempt < retry_count:
                    time.sleep(
                        min(
                            FIXED_IP_CHECK_INITIAL_BACKOFF_SECONDS * (2**attempt),
                            1.0,
                        )
                    )
                    continue
                break
            except UnicodeError:
                break
            try:
                observed_ip = ipaddress.ip_address(observed)
            except ValueError:
                break
            if observed_ip != expected_ip:
                raise RuntimeError(
                    f"fixed outbound IP mismatch: expected={expected} observed={observed}"
                )
            return str(observed_ip)
    raise RuntimeError("fixed outbound IP check failed after bounded retries") from None


def _run_stage(
    name: str,
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    status: dict[str, object],
    status_path: Path,
    timeout_seconds: int,
    log_path: Path,
) -> None:
    print(json.dumps({"stage": name, "command": command}, ensure_ascii=False), flush=True)
    if name in COLLECTION_STAGE_NAMES or name == "public_static_export":
        environment = public_calculation_environment(cwd, environment)
    started = datetime.now(timezone.utc).isoformat()
    started_monotonic = time.monotonic()
    _append_stage_log(log_path, f"\n[{started}] START {name}\nCOMMAND {json.dumps(command, ensure_ascii=False)}\n")
    status["progress"] = {
        "progress": True,
        "stage": name,
        "processed": 0,
        "total": None,
        "completed": 0,
        "failed": 0,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_status(status_path, status)
    process: subprocess.Popen[str] | None = None
    output_tail: deque[str] = deque(maxlen=200)
    output_queue: Queue[str | None] = Queue()
    reader: Thread | None = None
    try:
        start_new_session = os.name == "posix"
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            start_new_session=start_new_session,
        )
        assert process.stdout is not None

        def read_output() -> None:
            assert process is not None and process.stdout is not None
            for raw_line in process.stdout:
                output_queue.put(raw_line)
            output_queue.put(None)

        reader = Thread(target=read_output, name=f"pipeline-{name}-output", daemon=True)
        reader.start()
        stream_closed = False
        deadline = time.monotonic() + timeout_seconds
        while not stream_closed or process.poll() is None:
            if time.monotonic() >= deadline:
                _terminate_stage_process_tree(process)
                raise subprocess.TimeoutExpired(command, timeout_seconds)
            try:
                raw_line = output_queue.get(timeout=0.25)
            except Empty:
                continue
            if raw_line is None:
                stream_closed = True
                continue
            line = _redact(raw_line.rstrip("\r\n"), environment)
            if not line:
                continue
            output_tail.append(line)
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
            progress = _progress_from_line(line, name)
            if progress is not None:
                status["progress"] = progress
                print(_progress_display(progress), flush=True)
                _write_status(status_path, status)
            else:
                print(line, flush=True)

        return_code = int(process.wait())
        combined_output = "\n".join(output_tail)[-4000:].strip()
        _append_stage_log(
            log_path,
            f"[{datetime.now(timezone.utc).isoformat()}] END {name} exit_code={return_code}\n"
            f"OUTPUT_TAIL\n{combined_output}\n",
        )
        stage_payload = {
            "started_at": started,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "duration_seconds": round(time.monotonic() - started_monotonic, 3),
            "exit_code": return_code,
        }
        if combined_output:
            stage_payload["stdout_tail"] = combined_output
        status.setdefault("stages", {})[name] = stage_payload
        if return_code:
            status["failed_stage"] = name
            status["error"] = f"stage failed: {name} exit_code={return_code}"
            raise subprocess.CalledProcessError(return_code, command, output=combined_output, stderr="")
        progress = status.get("progress")
        if isinstance(progress, dict):
            progress = dict(progress)
            progress["status"] = "completed"
            progress["finished_at"] = datetime.now(timezone.utc).isoformat()
            status["progress"] = progress
    except subprocess.CalledProcessError as exc:
        status["failed_stage"] = name
        status["error"] = _redact(f"stage failed: {name} exit_code={exc.returncode}", environment)
        raise
    except subprocess.TimeoutExpired as exc:
        status["failed_stage"] = name
        status["error"] = f"stage timed out: {name} timeout_seconds={timeout_seconds}"
        raise RuntimeError(status["error"]) from exc
    finally:
        if reader is not None:
            reader.join(timeout=2)
        if process is not None and process.stdout is not None:
            process.stdout.close()
        status.setdefault("stages", {}).setdefault(
            name,
            {
                "started_at": started,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "duration_seconds": round(time.monotonic() - started_monotonic, 3),
                "exit_code": process.poll() if process is not None else None,
            },
        )
        _write_status(status_path, status)


def _terminate_stage_process_tree(
    process: subprocess.Popen[str],
    *,
    grace_seconds: float = 5.0,
) -> None:
    if process.poll() is not None:
        return
    if os.name != "posix":
        process.terminate()
        try:
            process.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return

    process_group = os.getpgid(process.pid)
    try:
        os.killpg(process_group, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        process.poll()
        try:
            os.killpg(process_group, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        try:
            os.killpg(process_group, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _verified_cache_release(stage: dict, anomaly: dict) -> dict:
    """Bind the one recorded source verification to current anomaly evidence."""
    try:
        # The verifier emits its compact result last; earlier library warnings
        # are not an invalid data receipt.
        result = json.loads(stage["stdout_tail"].splitlines()[-1])
        if stage.get("exit_code") != 0 or result.get("ok") is not True or result.get("action") != "verify":
            raise ValueError("source verification did not succeed")
        identity = {
            "universe_count": result["universe_count"],
            "universe_fingerprint": result["universe_fingerprint"],
            "snapshot_id": result["anomaly_snapshot_id"],
            "as_of_date": result["anomaly_as_of_date"],
        }
    except (KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
        raise RuntimeError("cache-only source verification result is missing or invalid") from exc
    if identity != {key: anomaly[key] for key in identity}:
        raise RuntimeError("cache-only static release does not match the current anomaly receipt")
    return result


def run_pipeline(args: argparse.Namespace) -> int:
    project_root = args.project_root.resolve()
    pipeline_event = str(getattr(args, "event", "manual") or "manual")
    reuse_completed_collection = bool(getattr(args, "reuse_completed_collection", False))
    resume_after_collection = bool(getattr(args, "resume_after_collection", False)) or reuse_completed_collection
    collection_receipt = getattr(args, "collection_receipt", None)
    if args.reuse_current_cache and bool(getattr(args, "resume_after_collection", False)):
        raise RuntimeError("Cache-only publication and collection resume are mutually exclusive")
    if reuse_completed_collection and (not collection_receipt or args.reuse_current_cache or getattr(args, "resume_after_collection", False)):
        raise RuntimeError('Completed collection reuse requires its explicit receipt and cannot be combined with another reuse mode')
    if reuse_completed_collection and Path(collection_receipt).resolve() == args.status_path.resolve():
        raise RuntimeError('The collection receipt must not be overwritten by this run status')
    anomaly_max_session_lag = ANOMALY_MAX_PROVIDER_SESSION_LAG
    environment = dict(os.environ)
    rest_env_path = args.rest_env_file.resolve()
    pipeline_env_path = args.pipeline_env_file.resolve()
    if not args.reuse_current_cache and not resume_after_collection:
        _load_env(rest_env_path, environment)
    _load_env(pipeline_env_path, environment)
    if not args.reuse_current_cache and not resume_after_collection:
        _normalize_rest_credential_aliases(environment)
    args.public_api_base = str(args.public_api_base or environment.get("KIWOM_PUBLIC_API_BASE") or "http://127.0.0.1:8100")
    skip_deploy = bool(args.skip_deploy or _truthy(environment.get("KIWOM_PIPELINE_SKIP_DEPLOY")))
    stage_timeout_seconds = _validate_runtime_environment(
        environment,
        public_api_base=args.public_api_base,
        skip_deploy=skip_deploy,
        reuse_current_cache=(args.reuse_current_cache or resume_after_collection),
    ) if not args.dry_run else max(60, int(str(environment.get("KIWOM_PIPELINE_STAGE_TIMEOUT_SECONDS") or "10800")))
    smoke_timeout_seconds = _resolve_smoke_timeout_seconds(environment)
    environment.update(
        {
            "KIWOM_RESEARCH_ONLY_API": "1",
            "KIWOM_REST_LIVE_ORDERS": "0",
            "KIWOM_GATEWAY_ENABLE_LIVE_ORDERS": "0",
            "KIWOM_PUBLIC_API_BASE": args.public_api_base,
            "MPLBACKEND": "Agg",
            "TZ": "Asia/Seoul",
        }
    )
    expected_longterm_count, source_scan_count, expected_scan_count = _public_effective_counts(
        project_root,
        reuse_current_cache=(args.reuse_current_cache or resume_after_collection),
    )
    if expected_scan_count <= 0:
        raise RuntimeError("The active public scan membership must be nonempty")
    minimum_scan_rows = expected_scan_count

    status_path = args.status_path.resolve()
    log_path = status_path.with_suffix(".log")
    log_path.write_text(
        f"[{datetime.now(KST).isoformat()}] PIPELINE START deployment_mode={args.deployment_mode}\n",
        encoding="utf-8",
    )
    status: dict[str, object] = {
        "ok": False,
        "status": "running",
        "started_at": datetime.now(KST).isoformat(),
        "project_root": str(project_root),
        "deployment_mode": args.deployment_mode,
        "event": pipeline_event,
        "skip_deploy": skip_deploy,
        "stage_timeout_seconds": stage_timeout_seconds,
        "smoke_timeout_seconds": smoke_timeout_seconds,
        "log_path": str(log_path),
        "stages": {},
    }
    _write_status(status_path, status)
    if not args.dry_run:
        status["current_stage"] = "storage_admission"
        _write_status(status_path, status)
        status["storage"] = require_storage_capacity(project_root)
        status.pop("current_stage", None)
        if not args.reuse_current_cache and not resume_after_collection:
            _validate_secret_file(rest_env_path)
        _validate_secret_file(pipeline_env_path)
        if args.reuse_current_cache:
            status["cache_only_contract"] = {
                "external_market_data_calls": 0,
                "fixed_outbound_ip_probe": False,
            }
        elif not resume_after_collection:
            preflight_started_at = datetime.now(KST).isoformat()
            status["current_stage"] = "fixed_ip_preflight"
            status["current_stage_started_at"] = preflight_started_at
            status["stages"]["fixed_ip_preflight"] = {
                "status": "running",
                "started_at": preflight_started_at,
            }
            _write_status(status_path, status)
            try:
                status["fixed_outbound_ip"] = _fixed_ip_preflight(environment)
            except Exception:
                status["stages"]["fixed_ip_preflight"].update(
                    {
                        "status": "failed",
                        "finished_at": datetime.now(KST).isoformat(),
                    }
                )
                _write_status(status_path, status)
                raise
            status["stages"]["fixed_ip_preflight"].update(
                {
                    "status": "completed",
                    "finished_at": datetime.now(KST).isoformat(),
                }
            )
            status.pop("current_stage", None)
            status.pop("current_stage_started_at", None)
            _write_status(status_path, status)

    python = sys.executable
    script = lambda name: str(project_root / "scripts" / name)
    rest_env = str(args.rest_env_file.resolve())
    public_data_root = project_root / "public-web" / "public" / "data"
    active_reference_path = resolve_tradable_core_reference_path(project_root=project_root)
    release_receipt_path = project_root / "cache" / "public_static_release_receipt.json"
    quality_report_path = project_root / "tmp" / "public_pages_quality_report.json"
    collection_stage_names = [
        "rest_daily_core",
        "rest_scan_core",
        "rest_anomaly_core",
        "longterm_research",
        "public_static_export",
    ]

    def quality_command(data_root: Path, count: int) -> list[str]:
        return [
            python,
            "-m",
            "scripts.verify_public_data_quality",
            "--data-root",
            str(data_root),
            "--expected-count",
            str(count),
            "--min-scan-rows",
            str(count),
            "--chart-period",
            "120",
            "--expected-longterm-count",
            str(count),
            "--report-path",
            str(quality_report_path),
        ]

    def anomaly_command(universe_path: Path, count: int) -> list[str]:
        return [
            python,
            script("refresh_public_anomaly_via_rest.py"),
            "--env-file",
            rest_env,
            "--universe-path",
            str(universe_path),
            "--expected-count",
            str(count),
            "--min-coverage-ratio",
            "0.0",
            "--progress-every",
            "100",
            "--output",
            str(project_root / "cache" / "public_anomaly_summary.json"),
        ]

    initial_collection_commands = [
        (
            "rest_daily_core",
            (
                [
                    python,
                    script("refresh_public_longterm_daily_partitioned_via_rest.py"),
                    "--env-file",
                    rest_env,
                    "--universe-path",
                    str(active_reference_path),
                    "--expected-count",
                    str(source_scan_count),
                    "--partition-limit",
                    "1000",
                    "--max-insufficient-history",
                    "10",
                    "--progress-every",
                    "100",
                ]
                if source_scan_count > 1000
                else [
                    python,
                    script("refresh_public_longterm_daily_via_rest.py"),
                    "--env-file",
                    rest_env,
                    "--universe-path",
                    str(active_reference_path),
                    "--expected-count",
                    str(source_scan_count),
                    "--max-insufficient-history",
                    "10",
                    "--progress-every",
                    "100",
                ]
            ),
        ),
        *(
            [("rest_anomaly_core", anomaly_command(active_reference_path, source_scan_count))]
            if source_scan_count > 1000
            else []
        ),
        (
            "rest_scan_core",
            (
                [
                    python,
                    script("refresh_public_scan_partitioned_via_rest.py"),
                    "--env-file",
                    rest_env,
                    "--universe-path",
                    str(active_reference_path),
                    "--expected-count",
                    str(source_scan_count),
                    "--partition-limit",
                    "1000",
                    "--progress-every",
                    "100",
                ]
                if source_scan_count > 1000
                else [
                    python,
                    script("refresh_public_scan_via_rest.py"),
                    "--env-file",
                    rest_env,
                    "--source-snapshot",
                    str(active_reference_path),
                    "--expected-count",
                    str(source_scan_count),
                    "--min-success-ratio",
                    "1.0",
                    "--max-missing-data-exclusions",
                    "0",
                    "--progress-every",
                    "100",
                ]
            ),
        ),
    ]
    receipt_write = (
        "public_release_receipt_write",
        [
            python,
            "-m",
            "scripts.public_static_release_receipt",
            "write",
            "--data-root",
            str(public_data_root),
            "--receipt",
            str(release_receipt_path),
            "--allow-oversized-legacy-replay",
        ],
    )
    receipt_source_verify = (
        "public_release_receipt_source_verify",
        [
            python,
            "-m",
            "scripts.public_static_release_receipt",
            "verify",
            "--data-root",
            str(public_data_root),
            "--receipt",
            str(release_receipt_path),
        ],
    )
    source_quality = ("public_source_quality", quality_command(public_data_root, expected_scan_count))
    commands = (
        [
            receipt_source_verify,
            source_quality,
        ]
        if args.reuse_current_cache
        else list(initial_collection_commands)
    )

    closed_dates = [
        value.strip()
        for value in str(environment.get("KIWOM_KRX_MARKET_CLOSED_DATES") or "").split(",")
        if value.strip()
    ]

    if resume_after_collection:
        previous_status = {}
        try:
            loaded = json.loads(status_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                previous_status = loaded
        except (OSError, json.JSONDecodeError):
            pass
        # The current status was written above, so the scheduler seals the
        # previous result into an adjacent resume file before launching us.
        resume_evidence_path = Path(collection_receipt).resolve() if reuse_completed_collection else status_path.with_suffix(".resume.json")
        if reuse_completed_collection and resume_evidence_path == status_path:
            raise RuntimeError('The collection receipt must not be overwritten by this run status')
        try:
            loaded = json.loads(resume_evidence_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                previous_status = loaded
        except (OSError, json.JSONDecodeError):
            previous_status = {}
        failed_stage = str(previous_status.get("failed_stage") or "")
        if reuse_completed_collection:
            if previous_status.get('ok') is not True or previous_status.get('status') != 'ok':
                raise RuntimeError('Completed collection reuse requires a genuine successful pipeline receipt')
        elif failed_stage not in COLLECTION_RESUME_FAILURE_STAGES and not _is_preupload_file_limit_rejection(previous_status):
            raise RuntimeError("collection resume evidence has an unsupported failed stage")
        if str(previous_status.get("event") or "") != pipeline_event:
            raise RuntimeError("collection resume evidence event mismatch")
        _validate_collection_resume_started_at(previous_status.get("started_at"))
        previous_stages = previous_status.get("stages")
        if not isinstance(previous_stages, dict):
            raise RuntimeError("collection resume evidence stages are missing")
        required = ("rest_daily_core", "rest_anomaly_core", "rest_scan_core", "longterm_research")
        for stage_name in required:
            stage = previous_stages.get(stage_name)
            if not isinstance(stage, dict) or int(stage.get("exit_code", -1)) != 0:
                raise RuntimeError(f"collection resume prerequisite is not successful: {stage_name}")
        reference_codes = filter_public_codes(load_tradable_core_reference_codes(active_reference_path))
        public_scan_release_root, public_scan_pointer_path = public_scan_snapshot_paths(project_root)
        public_scan_release = verify_public_scan_snapshot_release(
            release_root=public_scan_release_root,
            pointer_path=public_scan_pointer_path,
        )
        active_codes = filter_public_codes(public_scan_release["codes"])
        active_identity = require_exact_tradable_core_membership(
            active_codes,
            reference_codes,
            actual_label="collection resume scan",
        )
        public_scan_release = verify_public_scan_snapshot_release(
            release_root=public_scan_release_root,
            pointer_path=public_scan_pointer_path,
            expected_codes=active_identity["codes"],
        )
        expected_scan_count = int(active_identity["count"])
        expected_longterm_count = expected_scan_count
        minimum_scan_rows = expected_scan_count
        active_universe_path = active_reference_path
        anomaly_reuse = validate_anomaly_premarket_data(
            project_root,
            active_codes=active_codes,
            now=datetime.now(KST),
            require_receipt=True,
            closed_dates=closed_dates,
            max_as_of_session_lag=anomaly_max_session_lag,
        )
        if not _public_anomaly_is_servable(args.public_api_base, anomaly_reuse):
            raise RuntimeError('Completed collection anomaly snapshot is stale at the public API; fresh collection is required')
        longterm_reuse = _validate_longterm_resume_evidence(
            project_root / "cache" / "longterm_research.json",
            expected_codes=active_identity["codes"],
        )
        status["resume_after_collection"] = {
            "verified": True,
            "failed_stage": failed_stage,
            "reused_stages": list(required),
            "universe_count": expected_scan_count,
            "universe_fingerprint": active_identity["fingerprint"],
            "anomaly_snapshot_id": anomaly_reuse["snapshot_id"],
            "longterm_evidence_fingerprint": longterm_reuse["fingerprint"],
            "public_scan_snapshot_sha256": public_scan_release["snapshot_sha256"],
            "public_scan_snapshot_scanned_at": public_scan_release["snapshot_scanned_at"],
            "completed_collection_reuse": reuse_completed_collection,
            "evidence_path": str(resume_evidence_path),
        }
        status["stages"] = {name: {**previous_stages[name], "reused_from_receipt": str(resume_evidence_path)} for name in required}
        commands = [
            (
                "public_static_export",
                [
                    python,
                    script("export_public_pages_static_snapshots.py"),
                    "--project-root",
                    str(project_root),
                    "--api-base",
                    args.public_api_base,
                    "--deployment-mode",
                    args.deployment_mode,
                    "--stock-detail-limit",
                    str(expected_scan_count),
                    "--chart-period",
                    "120",
                    "--min-scan-rows",
                    str(expected_scan_count),
                    "--expected-stock-count",
                    str(expected_scan_count),
                    "--progress-every",
                    "100",
                    "--allow-in-place-fallback",
                    "--require-sealed-scan-release",
                ],
            ),
            ("public_source_quality", quality_command(public_data_root, expected_scan_count)),
            receipt_write,
        ]
        _write_status(status_path, status)
    if args.dry_run:
        status["planned_stages"] = (
            [name for name, _ in commands]
            if args.reuse_current_cache or resume_after_collection
            else collection_stage_names + ["public_source_quality", "public_release_receipt_write"]
        ) + [
            "public_web_build",
            "public_release_receipt_dist_verify",
            "public_dist_quarantine",
        ]
        if not skip_deploy:
            status["planned_stages"].extend(
                ["public_dist_seal", "public_smoke", "public_deploy"]
            )
        status["ok"] = True
        status["status"] = "dry_run"
        status["finished_at"] = datetime.now(KST).isoformat()
        _write_status(status_path, status)
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0

    active_codes: list[str] = []
    active_universe_path = active_reference_path
    if not args.reuse_current_cache and source_scan_count > 1000:
        active_codes = filter_public_codes(
            load_tradable_core_reference_codes(active_reference_path)
        )
        if len(active_codes) != source_scan_count:
            raise RuntimeError("The expanded active reference changed while collection was starting")
        active_identity = tradable_core_membership_identity(active_codes)
        status["active_common_universe"] = {
            "path": str(active_reference_path),
            "count": active_identity["count"],
            "fingerprint": active_identity["fingerprint"],
            "reference_count": active_identity["count"],
            "runtime_excluded_count": 0,
            "maximum_safe_live": True,
        }
    if args.reuse_current_cache:
        active_codes = filter_public_codes(load_tradable_core_codes(
            project_root / "public-web" / "public" / "data" / "scan-snapshot.json"
        ))
        if len(active_codes) != expected_scan_count:
            raise RuntimeError("The cached public scan membership changed while release was starting")
    anomaly_reuse: dict[str, object] | None = None
    # Partitioned scans collect anomaly before scanning; apply the same existing
    # session/membership/hash receipt validation before that early stage too.
    if args.reuse_current_cache or any(name == "rest_anomaly_core" for name, _ in commands):
        try:
            anomaly_reuse = validate_anomaly_premarket_data(
                project_root,
                active_codes=active_codes,
                now=datetime.now(KST),
                require_receipt=True,
                closed_dates=closed_dates,
                max_as_of_session_lag=anomaly_max_session_lag,
            )
        except RuntimeError as exc:
            status["anomaly_reuse"] = {"ready": False, "reason": str(exc)[:500]}
        else:
            status["anomaly_reuse"] = {
                "ready": True,
                "as_of_date": anomaly_reuse["as_of_date"],
                "snapshot_id": anomaly_reuse["snapshot_id"],
                "universe_count": anomaly_reuse["universe_count"],
                "universe_fingerprint": anomaly_reuse["universe_fingerprint"],
            }
    if args.reuse_current_cache and anomaly_reuse is None:
        raise RuntimeError("cache-only release requires a valid current anomaly receipt and fingerprint")
    _write_status(status_path, status)

    for name, command in commands:
        if name == "rest_anomaly_core" and anomaly_reuse is not None:
            if not _public_anomaly_is_servable(args.public_api_base, anomaly_reuse):
                anomaly_reuse = None
                status["anomaly_reuse"] = {"ready": False, "reason": "public API rejected stale anomaly snapshot; collecting fresh data"}
                _write_status(status_path, status)
        if name == "rest_anomaly_core" and anomaly_reuse is not None:
            completed_at = datetime.now(timezone.utc).isoformat()
            status.setdefault("stages", {})[name] = {
                "started_at": completed_at,
                "finished_at": completed_at,
                "exit_code": 0,
                "reused": True,
                "as_of_date": anomaly_reuse["as_of_date"],
                "snapshot_id": anomaly_reuse["snapshot_id"],
                "universe_count": anomaly_reuse["universe_count"],
                "universe_fingerprint": anomaly_reuse["universe_fingerprint"],
            }
            _append_stage_log(
                log_path,
                f"\n[{completed_at}] REUSE rest_anomaly_core "
                f"as_of_date={anomaly_reuse['as_of_date']} "
                f"snapshot_id={anomaly_reuse['snapshot_id']}\n",
            )
            _write_status(status_path, status)
            continue
        stage_environment = _stage_environment(name, environment)
        status["current_stage"] = name
        status["current_stage_started_at"] = datetime.now(KST).isoformat()
        _write_status(status_path, status)
        if name in COLLECTION_STAGE_NAMES:
            with _exclusive_process_lock(
                project_root / "tmp" / PARTITIONED_HEAVY_WORK_LOCK_NAME,
                busy_error="partitioned heavy operation lock is already held",
            ):
                _run_stage(
                    name,
                    command,
                    cwd=project_root,
                    environment=stage_environment,
                    status=status,
                    status_path=status_path,
                    timeout_seconds=stage_timeout_seconds,
                    log_path=log_path,
                )
        else:
            _run_stage(
                name,
                command,
                cwd=project_root,
                environment=stage_environment,
                status=status,
                status_path=status_path,
                timeout_seconds=stage_timeout_seconds,
                log_path=log_path,
            )
        if name == "public_release_receipt_source_verify" and args.reuse_current_cache:
            # Reuse verified bytes, privacy and core identity here. Full chart
            # semantics are checked by the following source-quality stage.
            sealed_release = _verified_cache_release(status["stages"][name], anomaly_reuse)
            status["cache_only_contract"] = {
                "external_market_data_calls": 0,
                "fixed_outbound_ip_probe": False,
                "public_api_export": False,
                "collection_stages_skipped": collection_stage_names,
                "universe_count": sealed_release["universe_count"],
                "universe_fingerprint": sealed_release["universe_fingerprint"],
                "snapshot_id": sealed_release["anomaly_snapshot_id"],
                "release_receipt": str(release_receipt_path),
                "release_tree_sha256": sealed_release["tree_sha256"],
            }
        if name == "rest_scan_core" and not args.reuse_current_cache:
            reference_codes = filter_public_codes(load_tradable_core_reference_codes(active_reference_path))
            if source_scan_count > 1000:
                observed_codes = _load_latest_scan_codes(
                    project_root / "cache" / "latest_scan.json"
                )
                active_identity = require_exact_tradable_core_membership(
                    observed_codes,
                    reference_codes,
                    actual_label="partitioned live scan",
                )
                active_codes = list(active_identity["codes"])
                active_identity = {
                    **active_identity,
                    "reference_count": len(reference_codes),
                    "excluded_count": 0,
                }
            else:
                active_universe_path, active_identity = _materialize_active_common_universe(
                    project_root,
                    reference_codes=reference_codes,
                )
                active_codes = [str(code) for code in active_identity["codes"]]
            expected_scan_count = int(active_identity["count"])
            expected_longterm_count = expected_scan_count
            minimum_scan_rows = expected_scan_count
            public_scan_release_root, public_scan_pointer_path = public_scan_snapshot_paths(project_root)
            if source_scan_count > 1000:
                public_scan_release = verify_public_scan_snapshot_release(
                    release_root=public_scan_release_root,
                    pointer_path=public_scan_pointer_path,
                    expected_codes=active_codes,
                )
            else:
                public_scan_release = seal_public_scan_snapshot_release(
                    source_path=project_root / "cache" / "latest_scan.json",
                    release_root=public_scan_release_root,
                    pointer_path=public_scan_pointer_path,
                    expected_codes=active_codes,
                )
            status["public_scan_snapshot_release"] = {
                **public_scan_release,
                "release_root": str(public_scan_release_root),
                "pointer_path": str(public_scan_pointer_path),
            }
            status["active_common_universe"] = {
                "path": str(active_universe_path),
                "count": expected_scan_count,
                "fingerprint": active_identity["fingerprint"],
                "reference_count": active_identity["reference_count"],
                "runtime_excluded_count": active_identity["excluded_count"],
            }
            try:
                anomaly_reuse = validate_anomaly_premarket_data(
                    project_root,
                    active_codes=active_codes,
                    now=datetime.now(KST),
                    require_receipt=True,
                    closed_dates=closed_dates,
                    max_as_of_session_lag=anomaly_max_session_lag,
                )
            except RuntimeError as exc:
                anomaly_reuse = None
                status["anomaly_reuse"] = {"ready": False, "reason": str(exc)[:500]}
            else:
                status["anomaly_reuse"] = {
                    "ready": True,
                    "as_of_date": anomaly_reuse["as_of_date"],
                    "snapshot_id": anomaly_reuse["snapshot_id"],
                    "universe_count": anomaly_reuse["universe_count"],
                    "universe_fingerprint": anomaly_reuse["universe_fingerprint"],
                }
            commands.extend(
                [
                    *(
                        [("rest_anomaly_core", anomaly_command(active_universe_path, expected_scan_count))]
                        if source_scan_count <= 1000
                        else []
                    ),
                    (
                        "longterm_research",
                        [
                            python,
                            script("refresh_public_longterm_research.py"),
                            "--universe-path",
                            str(active_universe_path),
                            "--expected-count",
                            str(expected_scan_count),
                            "--min-return-coverage",
                            str(max(1, expected_scan_count - 10)),
                        ],
                    ),
                    (
                        "rest_company_fundamentals",
                        [
                            python,
                            script("refresh_public_company_fundamentals.py"),
                            "--env-file",
                            rest_env,
                            "--universe-path",
                            str(active_universe_path),
                            "--output",
                            str(project_root / "cache" / "public_company_fundamentals.json"),
                            "--progress-every",
                            "100",
                        ],
                    ),
                    (
                        "opendart_company_financials",
                        [python, script("refresh_public_company_financials.py"),
                         "--universe-path", str(active_universe_path),
                         "--output", str(project_root / "cache" / "public_company_financials.json")],
                    ),
                    (
                        "opendart_stock_disclosures",
                        [python, script("refresh_public_stock_disclosures.py"),
                         "--universe-path", str(active_universe_path),
                         "--cache-dir", str(project_root / "cache" / "public_stock_disclosures")],
                    ),
                    (
                        "public_static_export",
                        [
                            python,
                            script("export_public_pages_static_snapshots.py"),
                            "--project-root",
                            str(project_root),
                            "--api-base",
                            args.public_api_base,
                            "--deployment-mode",
                            args.deployment_mode,
                            "--stock-detail-limit",
                            str(expected_scan_count),
                            "--chart-period",
                            "120",
                            "--min-scan-rows",
                            str(expected_scan_count),
                            "--expected-stock-count",
                            str(expected_scan_count),
                            "--progress-every",
                            "100",
                            "--allow-in-place-fallback",
                            "--require-sealed-scan-release",
                        ],
                    ),
                    ("public_source_quality", quality_command(public_data_root, expected_scan_count)),
                    receipt_write,
                ]
            )
            _write_status(status_path, status)
        if name == "rest_anomaly_core":
            receipt = write_anomaly_premarket_receipt(
                project_root,
                active_codes=active_codes,
                now=datetime.now(KST),
                closed_dates=closed_dates,
                max_as_of_session_lag=anomaly_max_session_lag,
            )
            status["anomaly_reuse"] = {
                "ready": True,
                "created": True,
                "as_of_date": receipt["as_of_date"],
                "expected_as_of_date": receipt["expected_as_of_date"],
                "session_lag": receipt["session_lag"],
                "trading_session_ready": receipt["trading_session_ready"],
                "snapshot_id": receipt["snapshot_id"],
                "universe_count": receipt["universe_count"],
                "universe_fingerprint": receipt["universe_fingerprint"],
            }
        status.pop("current_stage", None)
        status.pop("current_stage_started_at", None)
        _write_status(status_path, status)

    frontend_root = project_root / "public-web"
    build_environment = _without_secrets(environment)
    build_environment["VITE_API_BASE"] = ""
    build_environment["KSTOCK_QUALITY_REPORT"] = str(quality_report_path)
    status["current_stage"] = "public_web_build"
    status["current_stage_started_at"] = datetime.now(KST).isoformat()
    _write_status(status_path, status)
    _run_stage(
        "public_web_build",
        ["npm", "run", "build"],
        cwd=frontend_root,
        environment=build_environment,
        status=status,
        status_path=status_path,
        timeout_seconds=stage_timeout_seconds,
        log_path=log_path,
    )
    status.pop("current_stage", None)
    status.pop("current_stage_started_at", None)
    _write_status(status_path, status)

    status["current_stage"] = "public_release_receipt_dist_verify"
    status["current_stage_started_at"] = datetime.now(KST).isoformat()
    _write_status(status_path, status)
    _run_stage(
        "public_release_receipt_dist_verify",
        [
            python,
            "-m",
            "scripts.public_static_release_receipt",
            "verify",
            "--data-root",
            str(frontend_root / "dist" / "data"),
            "--receipt",
            str(release_receipt_path),
        ],
        cwd=project_root,
        environment=build_environment,
        status=status,
        status_path=status_path,
        timeout_seconds=stage_timeout_seconds,
        log_path=log_path,
    )
    status.pop("current_stage", None)
    status.pop("current_stage_started_at", None)
    # Match the existing Windows release path: first verify the untouched
    # source copy, then remove only the validator's rejected stock artifacts.
    dist_root = frontend_root / "dist"
    status["current_stage"] = "public_dist_quarantine"
    status["current_stage_started_at"] = datetime.now(KST).isoformat()
    _write_status(status_path, status)
    _run_stage(
        "public_dist_quarantine",
        [python, script("quarantine_public_pages_dist.py"),
         "--dist-root", str(dist_root), "--quality-report", str(quality_report_path)],
        cwd=project_root,
        environment=build_environment,
        status=status,
        status_path=status_path,
        timeout_seconds=stage_timeout_seconds,
        log_path=log_path,
    )
    status.pop("current_stage", None)
    status.pop("current_stage_started_at", None)
    _write_status(status_path, status)
    if not skip_deploy:
        dist_release_receipt_path = dist_root / ".kstock-release-receipt.json"
        smoke_receipt_path = project_root / "tmp" / "kstock_sealed_dist_smoke_receipt.json"
        status["current_stage"] = "public_dist_seal"
        status["current_stage_started_at"] = datetime.now(KST).isoformat()
        _write_status(status_path, status)
        release_commit, release_branch = _release_source_identity(project_root, environment)
        _run_stage(
            "public_dist_seal",
            [
                python,
                script("seal_public_pages_dist.py"),
                "--dist-root",
                str(dist_root),
                "--data-root",
                str(dist_root / "data"),
                "--source-data-root",
                str(public_data_root),
                "--quality-report",
                str(quality_report_path),
                "--receipt",
                str(dist_release_receipt_path),
                "--git-commit",
                release_commit,
                "--git-branch",
                release_branch,
                "--deployment-mode",
                args.deployment_mode,
                "--validation-profile",
                "full",
                "--static-only",
            ],
            cwd=project_root,
            environment=build_environment,
            status=status,
            status_path=status_path,
            timeout_seconds=stage_timeout_seconds,
            log_path=log_path,
        )
        status.pop("current_stage", None)
        status.pop("current_stage_started_at", None)
        _write_status(status_path, status)

        status["current_stage"] = "public_smoke"
        status["current_stage_started_at"] = datetime.now(KST).isoformat()
        _write_status(status_path, status)
        _run_stage(
            "public_smoke",
            [
                python,
                script("run_sealed_dist_browser_smoke.py"),
                "--dist-root",
                str(dist_root),
                "--release-receipt",
                str(dist_release_receipt_path),
                "--smoke-receipt",
                str(smoke_receipt_path),
                "--browser-profile",
                "ui-fast",
            ],
            cwd=project_root,
            environment=build_environment,
            status=status,
            status_path=status_path,
            timeout_seconds=smoke_timeout_seconds,
            log_path=log_path,
        )
        status.pop("current_stage", None)
        status.pop("current_stage_started_at", None)
        status["sealed_dist_smoke_receipt"] = str(smoke_receipt_path)
        status["deploy_bundle_tree_sha256"] = _directory_tree_sha256(frontend_root / "dist")
    _write_status(status_path, status)

    if not skip_deploy:
        project_name = str(environment.get("KIWOM_PUBLIC_PAGES_PROJECT_NAME") or "kiwom-public-web")
        branch = str(environment.get("KIWOM_PUBLIC_PAGES_BRANCH") or "main")
        if args.deployment_mode == "production" and branch != "main":
            raise RuntimeError("production Pages deploy requires KIWOM_PUBLIC_PAGES_BRANCH=main")
        status["current_stage"] = "public_deploy"
        status["current_stage_started_at"] = datetime.now(KST).isoformat()
        _write_status(status_path, status)
        if args.deployment_mode == "production":
            if pipeline_event in {'startup', 'morning', 'post_close'}:
                _assert_scheduled_public_source_ready(project_root, environment)
                status['source_authority'] = 'installed_image'
            else:
                _assert_production_source_ready(project_root, environment)
        _assert_release_source_unchanged(
            project_root,
            environment,
            sealed_commit=release_commit,
            sealed_branch=release_branch,
        )
        if _directory_tree_sha256(frontend_root / "dist") != status["deploy_bundle_tree_sha256"]:
            raise RuntimeError("public deploy bundle changed after receipt validation")
        deploy_command = _public_deploy_command(project_name, branch, release_commit)
        _run_stage(
            "public_deploy",
            deploy_command,
            cwd=frontend_root,
            environment=_public_upload_environment(environment, project_root),
            status=status,
            status_path=status_path,
            timeout_seconds=stage_timeout_seconds,
            log_path=log_path,
        )
        status["current_stage"] = "public_deploy_verification"
        _write_status(status_path, status)
        try:
            status["public_deployment_receipt"] = _verify_public_deployment(
                project_name, status["stages"]["public_deploy"].get("stdout_tail", ""),
                json.loads(dist_release_receipt_path.read_text(encoding="utf-8")),
                production=args.deployment_mode == "production",
            )
        except Exception as exc:
            # Ambiguous publication requires read-back reconciliation. Exclude
            # this stage from automatic collection-resume/upload retries.
            status["failed_stage"] = "public_deploy_verification"
            status["error"] = f"Public deployment could not be verified: {type(exc).__name__}: {exc}"
            _write_status(status_path, status)
            raise
        status.pop("current_stage", None)
        status.pop("current_stage_started_at", None)
        _write_status(status_path, status)

    status["ok"] = True
    status["status"] = "ok"
    status["finished_at"] = datetime.now(KST).isoformat()
    _write_status(status_path, status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--rest-env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--pipeline-env-file", type=Path, default=ROOT / "public_pipeline.env")
    parser.add_argument("--public-api-base", default="")
    parser.add_argument("--deployment-mode", choices=("preview", "production"), default="production")
    parser.add_argument("--status-path", type=Path, default=ROOT / "tmp" / "linux_morning_pipeline.last.json")
    parser.add_argument("--event", choices=("manual", "startup", "morning", "post_close"), default="manual")
    parser.add_argument("--reuse-current-cache", action="store_true")
    parser.add_argument("--resume-after-collection", action="store_true")
    parser.add_argument("--reuse-completed-collection", action="store_true", help="Re-export a recent verified successful collection without collecting or changing private state")
    parser.add_argument("--collection-receipt", type=Path, help="Existing successful collection receipt, distinct from this run's status")
    parser.add_argument("--skip-deploy", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    # Prevent duplicate morning/post-close pipelines. Heavy collection stages
    # take the partitioned-work lock individually; the nested tape process then
    # owns that same lock itself without self-deadlocking.
    lock_path = args.project_root.resolve() / "tmp" / LINUX_MORNING_PIPELINE_LOCK_NAME
    if fcntl is None:
        # Windows and Docker Linux have different PID namespaces and cannot
        # safely share a PID-based fallback lock file.
        lock_path = lock_path.with_name(f"{lock_path.name}.windows")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_handle = None
    fallback_lock = False
    try:
        if fcntl is not None:
            lock_handle = lock_path.open("w", encoding="utf-8")
            try:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(json.dumps({"ok": False, "error": "another Linux morning pipeline is already running"}, ensure_ascii=False))
                return 2
            lock_handle.write(f"{os.getpid()}\n")
            lock_handle.flush()
        else:
            try:
                lock_handle = lock_path.open("x", encoding="utf-8")
            except FileExistsError:
                stale = True
                try:
                    pid = int(lock_path.read_text(encoding="utf-8").strip())
                    if os.name == "nt":
                        import ctypes

                        process = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
                        if process:
                            ctypes.windll.kernel32.CloseHandle(process)
                            stale = False
                    else:
                        os.kill(pid, 0)
                        stale = False
                except PermissionError:
                    stale = False
                except (OSError, ValueError):
                    pass
                if not stale:
                    print(json.dumps({"ok": False, "error": "another Linux morning pipeline is already running"}, ensure_ascii=False))
                    return 2
                lock_path.unlink(missing_ok=True)
                lock_handle = lock_path.open("x", encoding="utf-8")
            fallback_lock = True
            lock_handle.write(f"{os.getpid()}\n")
            lock_handle.flush()
        try:
            return run_pipeline(args)
        except Exception as exc:
            status: dict[str, object] = {}
            try:
                loaded = json.loads(args.status_path.resolve().read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    status.update(loaded)
            except (OSError, json.JSONDecodeError):
                pass
            current_stage = str(status.get("current_stage") or "").strip()
            if current_stage:
                # Even a nonzero upload exit can follow remote acceptance. Do
                # not recollect/re-upload blindly; pre-upload guards have no
                # public_deploy stage receipt and remain safely retryable.
                stages = status.get('stages') or {}
                status["failed_stage"] = ('public_deploy_verification'
                    if current_stage == 'public_deploy' and 'public_deploy' in stages else current_stage)
                status.pop("current_stage", None)
                status.pop("current_stage_started_at", None)
            status.update({"ok": False, "status": "failed", "finished_at": datetime.now(KST).isoformat(), "error": str(exc)})
            _write_status(args.status_path.resolve(), status)
            print(json.dumps(status, ensure_ascii=False))
            return 1
    finally:
        if lock_handle is not None:
            if fcntl is not None and not fallback_lock:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
            lock_handle.close()
        if fallback_lock:
            lock_path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
