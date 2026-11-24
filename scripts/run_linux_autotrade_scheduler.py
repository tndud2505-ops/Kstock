"""Coordinate Linux data publication and the private REST autotrade runtime.

The public-data pipeline and the trading API are intentionally separate.  This
process owns only scheduling and private API calls; it never receives broker
credentials and it never publishes account, order, or position payloads.

The scheduler is fail-closed:

* the fresh trading-data checkpoint must finish before the pre-market start;
* live autotrade requires two explicit Linux flags plus the REST execution
  adapter's own live-order gates;
* stale, incomplete, or identity-mismatched trading data never starts the engine;
* a failed Pages deployment does not replace the last successful bundle.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.anomaly.premarket_readiness import (  # noqa: E402
    ANOMALY_MAX_PROVIDER_SESSION_LAG,
    DEFAULT_MAX_WALL_AGE_MINUTES as ANOMALY_MAX_WALL_AGE_MINUTES,
    validate_anomaly_premarket_data,
)
from domains.universe.tradable_core import (  # noqa: E402
    load_runtime_tradable_core_codes,
    require_exact_tradable_core_membership,
    tradable_core_membership_identity,
)

KST = ZoneInfo("Asia/Seoul")
UTC = timezone.utc
DEFAULT_STATUS_PATH = ROOT / "tmp" / "linux_orchestrator.last.json"
DEFAULT_PIPELINE_RETRY_SECONDS = 900
DEFAULT_AUTOTRADE_RETRY_SECONDS = 120
DEFAULT_AUTOTRADE_START_TIMEOUT_SECONDS = 3600.0
DEFAULT_PRECLOSE_PREPARE_TIMEOUT_SECONDS = 3600.0
DEFAULT_PRECLOSE_RERANK_TIMEOUT_SECONDS = 900.0
DEFAULT_SCHEDULER_HEARTBEAT_SECONDS = 30
DEFAULT_PARTITIONED_RESEARCH_ROOT = Path("/research/automated")
PARTITIONED_RESEARCH_LOCK_NAME = "partitioned_research.active.lock"
FULL_PUBLIC_REQUIRED_STAGES = (
    "rest_daily_core",
    "rest_scan_core",
    "rest_anomaly_core",
    "longterm_research",
    "public_static_export",
    "public_source_quality",
    "public_release_receipt_write",
    "public_web_build",
    "public_release_receipt_dist_verify",
)
CACHE_ONLY_PUBLIC_REQUIRED_STAGES = (
    "public_release_receipt_source_verify",
    "public_source_quality",
    "public_web_build",
    "public_release_receipt_dist_verify",
)
FULL_TRADING_DATA_REQUIRED_STAGES = (
    "rest_daily_core",
    "rest_scan_core",
    "rest_anomaly_core",
    "longterm_research",
)
CACHE_ONLY_TRADING_DATA_REQUIRED_STAGES: tuple[str, ...] = ()
PUBLIC_SITE_FAILURE_STAGES = frozenset(
    {
        "public_partitioned_feature_tape",
        "public_static_export",
        "public_source_quality",
        "public_release_receipt_source_verify",
        "public_release_receipt_write",
        "public_web_build",
        "public_bundle_quality",
        "public_release_receipt_dist_verify",
        "public_dist_quarantine",
        "public_dist_seal",
        "public_smoke",
        "public_deploy",
        "public_deploy_verification",
    }
)


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _positive_env_seconds(name: str, default: float) -> float:
    try:
        value = float(_text(os.environ.get(name)) or default)
    except (TypeError, ValueError):
        return float(default)
    return value if value > 0 else float(default)


def _parse_clock(value: str) -> tuple[int, int]:
    raw = _text(value)
    try:
        hour_text, minute_text = raw.split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid KST clock value: {value!r}") from exc
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError(f"invalid KST clock value: {value!r}")
    return hour, minute


def _kst_clock(now: datetime, clock: str) -> datetime:
    hour, minute = _parse_clock(clock)
    return now.astimezone(KST).replace(hour=hour, minute=minute, second=0, microsecond=0)


def _next_kst_clock(now: datetime, clock: str) -> datetime:
    target = _kst_clock(now, clock)
    if target <= now.astimezone(KST):
        target += timedelta(days=1)
    while target.weekday() >= 5:
        target += timedelta(days=1)
    return target


def _next_weekly_kst_clock(now: datetime, weekday: int, clock: str) -> datetime:
    target = _kst_clock(now, clock)
    days = (int(weekday) - target.weekday()) % 7
    target += timedelta(days=days)
    if target <= now.astimezone(KST):
        target += timedelta(days=7)
    return target


def _same_kst_date(value: Any, now: datetime) -> bool:
    parsed = _parse_timestamp(value)
    return parsed is not None and parsed.astimezone(KST).date() == now.astimezone(KST).date()


def _parse_timestamp(value: Any) -> datetime | None:
    raw = _text(value)
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=KST)
    return parsed


def _age_minutes(value: Any, *, now: datetime | None = None) -> float | None:
    parsed = _parse_timestamp(value)
    if parsed is None:
        return None
    current = now or datetime.now(KST)
    return max(0.0, (current.astimezone(UTC) - parsed.astimezone(UTC)).total_seconds() / 60.0)


def _json_load(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, target)


def _http_json(
    method: str,
    url: str,
    *,
    payload: Mapping[str, Any] | None = None,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    body = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        body = json.dumps(dict(payload), ensure_ascii=True).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read().decode("utf-8", errors="replace")
            status = int(response.status)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        status = int(exc.code)
    except (OSError, TimeoutError) as exc:
        raise RuntimeError(f"private trading API request failed: {exc}") from exc
    try:
        parsed = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"private trading API returned invalid JSON: status={status}") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError(f"private trading API returned a non-object payload: status={status}")
    if status >= 400:
        detail = parsed.get("detail") or parsed.get("error") or parsed.get("message") or "HTTP error"
        raise RuntimeError(f"private trading API rejected request: status={status} reason={detail}")
    return parsed


def _response_data(payload: Mapping[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    return dict(data) if isinstance(data, dict) else dict(payload)


def _anomaly_artifacts_ready(
    project_root: Path,
    *,
    active_codes: list[str],
    now: datetime,
    max_age_minutes: float,
) -> tuple[bool, str]:
    try:
        ready = validate_anomaly_premarket_data(
            project_root,
            active_codes=active_codes,
            now=now,
            # Scan/pipeline evidence remains same-day; public use retains the
            # caller's tighter age limit. The anomaly pair may legitimately be
            # collected after Friday close and reused before Monday open.
            max_wall_age_minutes=max(float(max_age_minutes), ANOMALY_MAX_WALL_AGE_MINUTES),
            require_receipt=True,
            # Kiwoom's short-sale/lending publication can trail the latest
            # completed KRX session by one session. Keep exact membership,
            # receipt identity, schema, hash and wall-age checks fail-closed.
            max_as_of_session_lag=ANOMALY_MAX_PROVIDER_SESSION_LAG,
        )
    except RuntimeError as exc:
        return False, str(exc)[:500]
    return (
        True,
        "matching anomaly receipt is ready for completed KRX session "
        f"{ready['as_of_date']} with bounded provider lag={ready['session_lag']}",
    )


def _pipeline_artifacts_ready(
    status: dict[str, Any],
    status_path: Path,
    scan_path: Path,
    *,
    now: datetime,
    max_age_minutes: float,
    full_required_stages: tuple[str, ...],
    cache_only_required_stages: tuple[str, ...],
    artifacts_finished_at: object | None = None,
    allow_same_session_trading_data: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    finished_at = artifacts_finished_at if artifacts_finished_at is not None else status.get("finished_at")
    pipeline_age = _age_minutes(finished_at, now=now)
    if pipeline_age is None:
        return False, "pipeline result timestamp is missing or invalid", status
    if not _same_kst_date(finished_at, now):
        return False, "pipeline result is not from today's KST run", status
    if _parse_timestamp(finished_at) > now:
        return False, "pipeline result timestamp is in the future", status
    scan = _json_load(scan_path)
    if not scan:
        return False, f"latest scan snapshot is missing: {scan_path}", status
    scanned_at = scan.get("scanned_at")
    scan_age = _age_minutes(scanned_at, now=now)
    # This complete snapshot is daily prerequisite evidence. Intraday refresh
    # deliberately writes a separate partial snapshot; the engine owns each
    # candidate's 30-minute freshness and live-quote checks. Do not require a
    # full-universe rewrite to keep that existing refresh/monitoring lane ready.
    # Public publication keeps its independent, bounded artifact-age contract.
    if pipeline_age > max_age_minutes and not allow_same_session_trading_data:
        return False, f"pipeline result is stale: age_minutes={pipeline_age}", status
    stages = status.get("stages") if isinstance(status.get("stages"), dict) else {}
    cache_only_contract = (
        status.get("cache_only_contract")
        if isinstance(status.get("cache_only_contract"), dict)
        else None
    )
    if cache_only_contract is not None:
        if cache_only_contract.get("external_market_data_calls") != 0:
            return False, "cache-only pipeline made external market-data calls", status
        skipped_collection_stages = set(
            cache_only_contract.get("collection_stages_skipped") or []
        )
        required_skips = {
            "rest_daily_core",
            "rest_scan_core",
            "rest_anomaly_core",
            "longterm_research",
            "public_static_export",
        }
        if not required_skips.issubset(skipped_collection_stages):
            return False, "cache-only pipeline skip contract is incomplete", status
        required_stages = cache_only_required_stages
    else:
        required_stages = full_required_stages
    for required in required_stages:
        stage = stages.get(required) if isinstance(stages, dict) else None
        exit_code = stage.get("exit_code", 1) if isinstance(stage, dict) else 1
        if not isinstance(stage, dict) or exit_code is None or int(exit_code) != 0:
            return False, f"required pipeline stage is missing or failed: {required}", status
    if scan_age is None or not _same_kst_date(scanned_at, now):
        return False, f"latest scan snapshot is stale: age_minutes={scan_age}", status
    if _parse_timestamp(scanned_at) > now:
        return False, "latest scan snapshot timestamp is in the future", status
    if scan_age > max_age_minutes and not allow_same_session_trading_data:
        return False, f"latest scan snapshot is stale: age_minutes={scan_age}", status
    scan_items = scan.get("items") if isinstance(scan.get("items"), list) else []
    active_codes = [
        str(item.get("code") or "")
        for item in scan_items
        if isinstance(item, dict)
    ]
    if not active_codes or len(active_codes) != len(scan_items):
        return False, "latest scan active membership is missing or invalid", status
    project_root = status_path.parent.parent
    try:
        canonical_codes = load_runtime_tradable_core_codes(
            project_root=project_root,
        )
        require_exact_tradable_core_membership(
            active_codes,
            canonical_codes,
            actual_label="latest scan membership",
        )
        if cache_only_contract is not None:
            identity = tradable_core_membership_identity(canonical_codes)
            if (
                int(cache_only_contract.get("universe_count") or 0)
                != int(identity["count"])
                or str(cache_only_contract.get("universe_fingerprint") or "")
                != str(identity["fingerprint"])
            ):
                return False, "cache-only pipeline universe contract does not match", status
    except (RuntimeError, TypeError, ValueError) as exc:
        return False, str(exc), status
    anomaly_ready, anomaly_reason = _anomaly_artifacts_ready(
        project_root,
        active_codes=active_codes,
        now=now,
        max_age_minutes=max_age_minutes,
    )
    if not anomaly_ready:
        return False, anomaly_reason, status
    if allow_same_session_trading_data and max(pipeline_age, scan_age) > max_age_minutes:
        return (
            True,
            "same-session trading-data checkpoint is ready; runtime row freshness remains required",
            status,
        )
    return True, "fresh pipeline artifacts are ready", status


def _pipeline_success(status_path: Path, scan_path: Path, *, now: datetime, max_age_minutes: float,
                      reuse_completed_close: bool = False) -> tuple[bool, str, dict[str, Any]]:
    status = _json_load(status_path)
    if not status:
        return False, f"pipeline status is missing: {status_path}", {}
    if str(status.get("status") or "") != "ok" or status.get("ok") is not True:
        return False, f"pipeline did not finish successfully: {status.get('status') or 'unknown'}", status
    # A completed close is daily data, not an intraday refresh obligation.
    # Only the public post-close scheduling decision may reuse it until midnight;
    # trading readiness and morning callers retain their existing freshness rules.
    if reuse_completed_close and status.get("event") == "post_close":
        started = _parse_timestamp(status.get("started_at"))
        finished = _parse_timestamp(status.get("finished_at"))
        scanned = _parse_timestamp((_json_load(scan_path) or {}).get("scanned_at"))
        close = _kst_clock(now, os.environ.get("KIWOM_LINUX_REGULAR_CLOSE_AT", "15:30"))
        if (started is not None and finished is not None and scanned is not None
            and close <= started <= scanned <= finished <= now):
            max_age_minutes = max(max_age_minutes, (now - started).total_seconds() / 60.0)
    ready, reason, status = _pipeline_artifacts_ready(
        status,
        status_path,
        scan_path,
        now=now,
        max_age_minutes=max_age_minutes,
        full_required_stages=FULL_PUBLIC_REQUIRED_STAGES,
        cache_only_required_stages=CACHE_ONLY_PUBLIC_REQUIRED_STAGES,
    )
    if not ready:
        return ready, reason, status
    return True, "fresh pipeline and scan are ready", status


def _trading_data_success(
    status_path: Path,
    scan_path: Path,
    *,
    now: datetime,
    max_age_minutes: float,
) -> tuple[bool, str, dict[str, Any]]:
    status = _json_load(status_path)
    if not status:
        return False, f"pipeline status is missing: {status_path}", {}
    pipeline_ok = bool(
        str(status.get("status") or "") == "ok"
        and status.get("ok") is True
    )
    failed_stage = str(status.get("failed_stage") or "")
    public_site_only_failure = bool(
        str(status.get("status") or "") == "failed"
        and status.get("ok") is False
        and failed_stage in PUBLIC_SITE_FAILURE_STAGES
    )
    public_site_in_progress = bool(
        str(status.get("status") or "") == "running"
        and status.get("ok") is False
        and str(status.get("current_stage") or "") in PUBLIC_SITE_FAILURE_STAGES
        and status.get("cache_only_contract") is None
    )
    if not pipeline_ok and not public_site_only_failure and not public_site_in_progress:
        return False, f"pipeline did not reach the trading-data checkpoint: {status.get('status') or 'unknown'}", status
    artifacts_finished_at = None
    if public_site_in_progress:
        stages = status.get("stages")
        checkpoint = stages.get("longterm_research") if isinstance(stages, dict) else None
        artifacts_finished_at = checkpoint.get("finished_at") if isinstance(checkpoint, dict) else None
        completed_at = _parse_timestamp(artifacts_finished_at)
        if completed_at is None or completed_at > now:
            return False, "completed trading-data checkpoint time is missing or in the future", status
        # The public build/upload is still running. Use the actual collection
        # completion for freshness, without marking the pipeline finished.
        # The shared validator still checks every required stage and live input.
    ready, reason, status = _pipeline_artifacts_ready(
        status,
        status_path,
        scan_path,
        now=now,
        max_age_minutes=max_age_minutes,
        full_required_stages=FULL_TRADING_DATA_REQUIRED_STAGES,
        cache_only_required_stages=CACHE_ONLY_TRADING_DATA_REQUIRED_STAGES,
        artifacts_finished_at=artifacts_finished_at,
        allow_same_session_trading_data=True,
    )
    if not ready:
        return ready, reason, status
    readiness_reason = (
        reason
        if reason.startswith("same-session trading-data checkpoint")
        else "fresh trading data is ready"
    )
    if public_site_in_progress:
        return True, f"{readiness_reason}; public site publication is still running", status
    if public_site_only_failure:
        return (
            True,
            f"{readiness_reason}; public site stage failed separately: {failed_stage}",
            status,
        )
    return True, readiness_reason, status


def _trading_data_success_from_events(
    event_paths: tuple[tuple[str, Path], ...],
    scan_path: Path,
    *,
    now: datetime,
    max_age_minutes: float,
) -> tuple[bool, str, dict[str, Any]]:
    """Return the first fresh successful pipeline from an ordered event list."""
    reasons: list[str] = []
    for event, status_path in event_paths:
        ready, reason, status = _trading_data_success(
            status_path,
            scan_path,
            now=now,
            max_age_minutes=max_age_minutes,
        )
        if ready:
            selected = dict(status)
            selected["source_event"] = event
            return True, f"{event}: {reason}", selected
        reasons.append(f"{event}: {reason}")
    return False, "; ".join(reasons), {}


def _marker_path(root: Path, event: str, now: datetime) -> Path:
    return root / "tmp" / f"linux_orchestrator_{event}_{now.astimezone(KST):%Y-%m-%d}.done"


def _post_close_reconciliation_due(
    project_root: Path,
    *,
    now: datetime,
    reconcile_at: str,
) -> bool:
    current = now.astimezone(KST)
    if current.weekday() >= 5 or current < _kst_clock(current, reconcile_at):
        return False
    if not _marker_path(project_root, "post_close", current).is_file():
        return False
    if _marker_path(project_root, "post_close_reconcile", current).is_file():
        return False
    receipt = _json_load(project_root / "cache" / "premarket_data_ready.json") or {}
    return bool(
        receipt.get("schema_version") == 2
        and receipt.get("status") == "ready"
        and receipt.get("trading_session_ready") is False
        and int(receipt.get("session_lag") or 0) == 1
    )


def _is_terminal_production_failure(status: Mapping[str, Any], *, now: datetime) -> bool:
    """Avoid repeating a full collection for a deterministic deploy guard failure."""
    if str(status.get("status") or "") != "failed" or status.get("ok") is not False:
        return False
    finished_at = status.get("finished_at") or status.get("scheduler_finished_at")
    if not _same_kst_date(finished_at, now):
        return False
    fragments = [str(status.get("error") or ""), str(status.get("failed_stage") or "")]
    stages = status.get("stages")
    if isinstance(stages, dict):
        for stage in stages.values():
            if isinstance(stage, dict):
                fragments.extend([str(stage.get("stdout_tail") or ""), str(stage.get("stderr_tail") or "")])
    text = "\n".join(fragments)
    return any(
        marker in text
        for marker in (
            "production Pages deploy requires",
            "production Pages deploy found source changes",
            "Production Pages source is not the verified current remote main",
            "Scheduled public release source does not match the installed image",
            "Unattended public deploy requires CLOUDFLARE_API_TOKEN",
        )
    )


def _account_refresh_marker_path(root: Path, now: datetime) -> Path:
    return root / "tmp" / f"linux_orchestrator_account_refresh_{now.astimezone(KST):%Y-%m-%d}.done"


def _account_prepare_ready(payload: Mapping[str, Any]) -> bool:
    return bool(
        payload.get("prepare_completed") is True
        and payload.get("connected") is True
        and str(payload.get("server_mode") or "").strip().lower() == "real"
        and str(payload.get("auth_status") or "").strip().lower() == "ready"
        and payload.get("financial_snapshot_ready") is True
        and str(payload.get("resolved_account_no") or "").strip()
        and payload.get("account_queries_complete") is True
    )


def _account_refresh_ready(payload: Mapping[str, Any]) -> bool:
    return bool(
        payload.get("connected") is True
        and str(payload.get("server_mode") or "").strip().lower() == "real"
        and str(payload.get("auth_status") or "").strip().lower() == "ready"
        and payload.get("financial_snapshot_ready") is True
        and str(payload.get("resolved_account_no") or "").strip()
    )


def _can_resume_publication(previous_status: dict[str, Any], event: str) -> bool:
    """Use the same bounded collection evidence for scheduler and deploy recovery."""
    from scripts.run_linux_morning_pipeline import (
        _is_preupload_file_limit_rejection, _validate_collection_resume_started_at,
    )

    stages = previous_status.get("stages")
    if not (
        str(previous_status.get("event") or "") == event
        and (str(previous_status.get("failed_stage") or "") in {
            "public_partitioned_feature_tape", "public_static_export", "public_source_quality",
            "public_release_receipt_write", "public_web_build", "public_bundle_quality",
            "public_release_receipt_dist_verify", "public_smoke", "public_deploy",
        } or _is_preupload_file_limit_rejection(previous_status))
        and isinstance(stages, dict)
        and all(isinstance(stages.get(name), dict) and stages[name].get("exit_code") == 0
                for name in ("rest_daily_core", "rest_anomaly_core", "rest_scan_core", "longterm_research"))
    ):
        return False
    try:
        _validate_collection_resume_started_at(previous_status.get("started_at"))
    except RuntimeError:
        return False
    return True


def _run_pipeline(
    *,
    project_root: Path,
    rest_env_file: Path,
    pipeline_env_file: Path,
    status_path: Path,
    deployment_mode: str,
    skip_deploy: bool,
    event: str = "manual",
    force_fresh_collection: bool = False,
) -> tuple[bool, dict[str, Any]]:
    previous_status = _json_load(status_path) or {}
    resume_after_collection = not force_fresh_collection and _can_resume_publication(previous_status, event)
    resume_evidence_path = status_path.with_suffix(".resume.json")
    if resume_after_collection:
        _write_json_atomic(resume_evidence_path, previous_status)
    command = [
        sys.executable,
        "-m",
        "scripts.run_linux_morning_pipeline",
        "--project-root",
        str(project_root),
        "--rest-env-file",
        str(rest_env_file),
        "--pipeline-env-file",
        str(pipeline_env_file),
        "--deployment-mode",
        deployment_mode,
        "--status-path",
        str(status_path),
        "--event",
        event,
    ]
    if resume_after_collection:
        command.append("--resume-after-collection")
    if skip_deploy:
        command.append("--skip-deploy")
    # Keep the child pipeline attached to the scheduler's stdout/stderr so
    # Docker logs show live stage progress instead of one large buffer at the
    # end of a 30-minute collection.
    result = subprocess.run(
        command,
        cwd=project_root,
        check=False,
    )
    status = _json_load(status_path) or {
        "ok": False,
        "status": "failed",
        "error": f"pipeline process exited without a status payload: exit_code={result.returncode}",
    }
    status["scheduler_exit_code"] = int(result.returncode)
    status["scheduler_finished_at"] = datetime.now(KST).isoformat(timespec="seconds")
    _write_json_atomic(status_path, status)
    if result.returncode == 0 and status.get("status") == "ok":
        resume_evidence_path.unlink(missing_ok=True)
    print(
        json.dumps(
            {
                "event": "pipeline_finished",
                "status_path": str(status_path),
                "ok": bool(result.returncode == 0 and status.get("status") == "ok"),
                "exit_code": int(result.returncode),
                "status": status.get("status"),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return bool(result.returncode == 0 and status.get("status") == "ok"), status


def _production_preflight_error(
    project_root: Path,
    pipeline_env_file: Path,
    rest_env_file: Path | None = None,
    *,
    cache_only: bool = False,
    installed_source: bool = False,
) -> str | None:
    """Validate coherent collection source or the exact publishing source."""
    try:
        resolved_root = project_root.resolve()
        if str(resolved_root) not in sys.path:
            sys.path.insert(0, str(resolved_root))
        from scripts.run_linux_morning_pipeline import (
            _assert_production_source_ready,
            _assert_scheduled_public_source_ready,
            _load_env,
            _normalize_rest_credential_aliases,
            _validate_runtime_environment,
        )

        environment = dict(os.environ)
        if not cache_only and rest_env_file is not None:
            _load_env(rest_env_file.resolve(), environment)
        _load_env(pipeline_env_file.resolve(), environment)
        if not cache_only:
            _normalize_rest_credential_aliases(environment)
        public_api_base = str(environment.get("KIWOM_PUBLIC_API_BASE") or "http://127.0.0.1:8100")
        _validate_runtime_environment(
            environment,
            public_api_base=public_api_base,
            skip_deploy=False,
            reuse_current_cache=cache_only,
        )
        if installed_source:
            _assert_scheduled_public_source_ready(project_root, environment)
        else:
            _assert_production_source_ready(project_root, environment, require_current_remote_main=cache_only)
    except Exception as exc:
        return str(exc)
    return None


class LinuxAutotradeScheduler:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.root = args.project_root.resolve()
        self.now = lambda: datetime.now(KST)
        previous_status = _json_load(args.status_path)
        self.runtime_status: dict[str, Any] = {
            "scheduler": "linux_autotrade_scheduler",
            "status": "running",
            "ok": True,
            "started_at": self.now().isoformat(timespec="seconds"),
            "pipeline_attempts": {},
            "last_pipeline": None,
            "last_account_refresh": None,
            "last_autotrade": None,
            "last_partitioned_research": None,
        }
        if isinstance(previous_status, dict):
            previous_research = previous_status.get("last_partitioned_research")
            if isinstance(previous_research, dict):
                self.runtime_status["last_partitioned_research"] = dict(
                    previous_research
                )
            previous_pipeline = previous_status.get("last_pipeline")
            if isinstance(previous_pipeline, dict):
                self.runtime_status["last_pipeline"] = dict(previous_pipeline)
                event = str(previous_pipeline.get("event") or "").strip()
                event_status = _json_load(self._event_status_path(event)) if event else None
                if isinstance(event_status, dict) and isinstance(event_status.get("ok"), bool):
                    previous_finished = _parse_timestamp(previous_pipeline.get("finished_at"))
                    event_finished = _parse_timestamp(
                        event_status.get("finished_at") or event_status.get("scheduler_finished_at")
                    )
                    if event_finished is not None and (
                        previous_finished is None or event_finished >= previous_finished
                    ):
                        self.runtime_status["last_pipeline"] = {
                            "event": event,
                            "ok": bool(event_status.get("ok")),
                            "status": event_status.get("status"),
                            "finished_at": event_finished.isoformat(),
                            "status_path": str(self._event_status_path(event)),
                            "error": event_status.get("error"),
                            "terminal_production_failure": _is_terminal_production_failure(
                                event_status,
                                now=self.now(),
                            ),
                        }
        self.started_at = self.now()
        self._status_lock = threading.Lock()

    @property
    def pause_path(self) -> Path:
        configured = _text(os.environ.get("KIWOM_LINUX_AUTOTRADE_PAUSE_FILE"))
        return Path(configured) if configured else self.root / "tmp" / "linux_autotrade.paused"

    def _event_status_path(self, event: str) -> Path:
        return self.root / "tmp" / f"linux_pipeline_{event}.last.json"

    def _preclose_status_path(self) -> Path:
        return self.root / "tmp" / "linux_preclose_rerank.last.json"

    def _write_scheduler_status(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        body = dict(payload)
        body["heartbeat_at"] = self.now().isoformat(timespec="seconds")
        with self._status_lock:
            _write_json_atomic(self.args.status_path, body)
        return body

    def _refresh_scheduler_heartbeat(self, now: datetime | None = None) -> dict[str, Any]:
        current = (now or self.now()).astimezone(KST)
        with self._status_lock:
            payload = _json_load(self.args.status_path)
            if not isinstance(payload, dict):
                payload = self._status_payload(current)
            payload["heartbeat_at"] = current.isoformat(timespec="seconds")
            _write_json_atomic(self.args.status_path, payload)
        return payload

    def _heartbeat_loop(self, stop_event: threading.Event) -> None:
        interval = min(
            DEFAULT_SCHEDULER_HEARTBEAT_SECONDS,
            max(5, int(self.args.poll_seconds)),
        )
        while not stop_event.wait(interval):
            self._refresh_scheduler_heartbeat()

    @staticmethod
    def _available_memory_mib() -> float | None:
        try:
            for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                if line.startswith("MemAvailable:"):
                    return float(line.split()[1]) / 1024.0
        except (OSError, UnicodeError, ValueError, IndexError):
            return None
        return None

    @staticmethod
    def _process_rss_mib(pid: int) -> float | None:
        try:
            for line in Path(f"/proc/{pid}/status").read_text(encoding="ascii").splitlines():
                if line.startswith("VmRSS:"):
                    return float(line.split()[1]) / 1024.0
        except (OSError, UnicodeError, ValueError, IndexError):
            return None
        return None

    @staticmethod
    def _partitioned_research_environment() -> dict[str, str]:
        allowed = {
            "PATH",
            "PYTHONPATH",
            "PYTHONHOME",
            "VIRTUAL_ENV",
            "LANG",
            "LC_ALL",
            "TZ",
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "NO_PROXY",
            "http_proxy",
            "https_proxy",
            "no_proxy",
        }
        environment = {
            key: value
            for key, value in os.environ.items()
            if key in allowed
        }
        environment.update(
            {
                "PYTHONUNBUFFERED": "1",
                "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "0",
                "KIWOM_LONGTERM_SCHEDULER_ENABLED": "0",
                "KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED": "0",
                "KIWOM_LONGTERM_CONFIRM_LIVE": "0",
            }
        )
        return environment

    def _partitioned_research_status_path(self) -> Path:
        return self.root / "tmp" / "partitioned_research.last.json"

    def _partitioned_research_marker(self, now: datetime) -> Path:
        return self.root / "tmp" / (
            f"partitioned_research_{now.astimezone(KST):%Y-%m-%d}.done"
        )

    def _partitioned_research_lock(self) -> Path:
        return self.root / "tmp" / PARTITIONED_RESEARCH_LOCK_NAME

    def _run_partitioned_research_subprocess(
        self,
        *,
        now: datetime,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        available = self._available_memory_mib()
        if os.name != "nt" and available is None:
            return {
                "ok": False,
                "status": "resource_preflight_unavailable",
                "orders_authorized": False,
            }
        if available is not None and available < float(
            self.args.partitioned_research_min_available_mib
        ):
            return {
                "ok": False,
                "status": "resource_preflight_failed",
                "available_memory_mib": round(available, 2),
                "orders_authorized": False,
            }
        lock_path = self._partitioned_research_lock()
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        if lock_path.exists():
            try:
                age = max(0.0, time.time() - lock_path.stat().st_mtime)
            except OSError:
                age = 0.0
            if age <= float(self.args.partitioned_research_timeout_seconds) + 600.0:
                return {
                    "ok": False,
                    "status": "research_lock_active",
                    "orders_authorized": False,
                }
            lock_path.unlink(missing_ok=True)
        try:
            lock_fd = os.open(
                lock_path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError:
            return {
                "ok": False,
                "status": "research_lock_active",
                "orders_authorized": False,
            }
        with os.fdopen(lock_fd, "w", encoding="ascii") as handle:
            handle.write(f"pid={os.getpid()} at={now.isoformat(timespec='seconds')}\n")
        command = [
            sys.executable,
            str(self.root / "scripts" / "run_partitioned_research_pipeline.py"),
            "--project-root",
            str(self.root),
            "--research-root",
            str(self.args.partitioned_research_root),
            "--rest-env-file",
            str(self.args.rest_env_file),
            "--scan-path",
            str(self.root / "cache" / "latest_scan.json"),
            "--sealed-tape-status",
            str(self.root / "tmp" / "live_partitioned_feature_tape.last.json"),
            "--active-universe",
            str(self.root / "cache" / "active-universe" / "current.json"),
            "--target-count",
            str(self.args.partitioned_research_target_count),
            "--partition-limit",
            str(self.args.partitioned_research_partition_limit),
            "--window-sessions",
            str(self.args.partitioned_research_window_sessions),
        ]
        process: subprocess.Popen[str] | None = None
        peak_rss_mib = 0.0
        try:
            process = subprocess.Popen(
                command,
                cwd=str(self.root),
                env=self._partitioned_research_environment(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            deadline = time.monotonic() + max(1.0, float(timeout_seconds))
            stdout = ""
            stderr = ""
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    process.terminate()
                    try:
                        process.communicate(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()
                    return {
                        "ok": False,
                        "status": "timed_out",
                        "orders_authorized": False,
                        "peak_rss_mib": round(peak_rss_mib, 2),
                    }
                try:
                    stdout, stderr = process.communicate(timeout=min(1.0, remaining))
                    break
                except subprocess.TimeoutExpired:
                    rss = self._process_rss_mib(process.pid)
                    if rss is not None:
                        peak_rss_mib = max(peak_rss_mib, rss)
                        if rss > float(self.args.partitioned_research_max_rss_mib):
                            process.terminate()
                            try:
                                process.communicate(timeout=10)
                            except subprocess.TimeoutExpired:
                                process.kill()
                                process.communicate()
                            return {
                                "ok": False,
                                "status": "memory_limit_exceeded",
                                "orders_authorized": False,
                                "peak_rss_mib": round(peak_rss_mib, 2),
                            }
            stderr_hash = hashlib.sha256(stderr.encode("utf-8")).hexdigest()
            if process.returncode != 0:
                return {
                    "ok": False,
                    "status": "failed",
                    "exit_code": process.returncode,
                    "stderr_sha256": stderr_hash,
                    "orders_authorized": False,
                    "peak_rss_mib": round(peak_rss_mib, 2),
                }
            payload: dict[str, Any] | None = None
            for line in reversed(stdout.splitlines()):
                try:
                    candidate = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(candidate, dict):
                    payload = candidate
                    break
            if (
                payload is None
                or payload.get("schema_version")
                != "maximum-safe-partitioned-research-run-v1"
                or payload.get("status") != "complete"
                or payload.get("research_only") is not True
                or payload.get("live_apply_allowed") is not False
                or payload.get("promotion_allowed") is not False
                or payload.get("runtime_connected") is not False
                or payload.get("orders_authorized") is not False
            ):
                return {
                    "ok": False,
                    "status": "invalid_worker_output",
                    "stderr_sha256": stderr_hash,
                    "orders_authorized": False,
                    "peak_rss_mib": round(peak_rss_mib, 2),
                }
            return {
                "ok": True,
                "status": "complete",
                "receipt_id": payload.get("receipt_id"),
                "universe_count": payload.get("universe_count"),
                "set_id": payload.get("set_id"),
                "selected_net_positive": payload.get("selected_net_positive"),
                "promotion_blockers": payload.get("promotion_blockers"),
                "promotion_allowed": False,
                "runtime_connected": False,
                "orders_authorized": False,
                "peak_rss_mib": round(peak_rss_mib, 2),
                "stderr_sha256": stderr_hash,
            }
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return {
                "ok": False,
                "status": "launch_failed",
                "reason": f"{type(exc).__name__}: {str(exc)[:300]}",
                "orders_authorized": False,
                "peak_rss_mib": round(peak_rss_mib, 2),
            }
        finally:
            lock_path.unlink(missing_ok=True)

    def _partitioned_research_tick(self, now: datetime) -> None:
        current = now.astimezone(KST)
        if not bool(
            getattr(self.args, "partitioned_research_enabled", False)
        ) or current.weekday() != 6:
            return
        start = _kst_clock(current, self.args.partitioned_research_at)
        end = _kst_clock(current, self.args.partitioned_research_window_end)
        if not start <= current < end:
            return
        marker = self._partitioned_research_marker(current)
        if marker.is_file():
            return
        previous = self.runtime_status.get("last_partitioned_research")
        if isinstance(previous, Mapping):
            age = _age_minutes(previous.get("at"), now=current)
            if age is not None and age < float(self.args.pipeline_retry_seconds) / 60.0:
                return
        remaining = max(1.0, (end - current).total_seconds())
        timeout = min(float(self.args.partitioned_research_timeout_seconds), remaining)
        self.runtime_status["active_event"] = "partitioned_research"
        self.runtime_status["active_pipeline_started_at"] = current.isoformat(
            timespec="seconds"
        )
        self._write_scheduler_status(self._status_payload(current))
        try:
            result = self._run_partitioned_research_subprocess(
                now=current,
                timeout_seconds=timeout,
            )
        finally:
            self.runtime_status["active_event"] = None
            self.runtime_status["active_pipeline_started_at"] = None
        observed = {
            **result,
            "at": self.now().isoformat(timespec="seconds"),
            "orders_authorized": False,
        }
        self.runtime_status["last_partitioned_research"] = observed
        _write_json_atomic(self._partitioned_research_status_path(), observed)
        if result.get("ok") is True:
            marker.write_text(
                f"{current.isoformat(timespec='seconds')}\n",
                encoding="utf-8",
            )

    def _prior_startup_failure_is_recoverable(self, now: datetime) -> bool:
        # Container recreation must stay cheap by default. A failed public
        # pipeline is retried at the normal 06:20/16:20 windows; operators can
        # explicitly opt into an immediate startup recovery when required.
        if not _truthy(os.environ.get("KIWOM_LINUX_PIPELINE_RECOVER_ON_START")):
            return False
        if self.args.deployment_mode != "production" or bool(self.args.skip_deploy):
            return False
        previous_pipeline = self.runtime_status.get("last_pipeline")
        if (
            not isinstance(previous_pipeline, dict)
            or str(previous_pipeline.get("event") or "") != "startup"
            or previous_pipeline.get("ok") is not False
        ):
            return False
        startup_status = _json_load(self._event_status_path("startup")) or {}
        if not _is_terminal_production_failure(startup_status, now=now):
            return False
        return (
            _production_preflight_error(
                self.root,
                self.args.pipeline_env_file,
                self.args.rest_env_file,
            )
            is None
        )

    def _pipeline_due(self, event: str, now: datetime, *, allow_terminal_recovery: bool = False) -> bool:
        if now.astimezone(KST).weekday() >= 5:
            return False
        marker = _marker_path(self.root, event, now)
        # Recovery can finish the canonical event while this scheduler is already
        # running, without writing its per-day marker. Validate that receipt first
        # so a missing marker cannot trigger another collection/publication.
        ready, _, completed = _pipeline_success(
            self._event_status_path(event),
            self.root / "cache" / "latest_scan.json",
            now=now,
            max_age_minutes=float(self.args.pipeline_max_age_minutes),
            reuse_completed_close=event == "post_close",
        )
        if ready:
            if not marker.is_file():
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
            # A recovery collection that actually began after the late-data
            # retry clock already performed that check. A slow publication
            # alone does not turn an earlier collection into reconciliation.
            started = _parse_timestamp(completed.get("started_at"))
            if (event == "post_close" and started is not None
                and _same_kst_date(started.isoformat(), now)
                and _kst_clock(now, self.args.post_close_reconcile_at) <= started <= now):
                reconcile = _marker_path(self.root, "post_close_reconcile", now)
                if not reconcile.exists():
                    reconcile.write_text(f"reused_collection_at={started.isoformat()}\n", encoding="utf-8")
            self.runtime_status["last_pipeline"] = {
                "event": event, "ok": True, "status": completed.get("status"),
                "finished_at": completed.get("finished_at"),
                "status_path": str(self._event_status_path(event)),
                "error": None, "terminal_production_failure": False,
            }
            self.runtime_status["ok"] = True
            return False
        if marker.is_file():
            # A marker alone cannot attest to usable artifacts. Retain the
            # existing bounded-lag post-close exception and retry cooldown.
            if event == "post_close":
                receipt = _json_load(
                    self.root / "cache" / "premarket_data_ready.json"
                ) or {}
                if bool(
                    receipt.get("schema_version") == 2
                    and receipt.get("status") == "ready"
                    and receipt.get("trading_session_ready") is False
                    and int(receipt.get("session_lag") or 0) == 1
                ):
                    # A bounded-lag post-close publication is complete for the
                    # public lane. It is still rejected by the strict trading
                    # readiness path and gets only one 19:00 exact-data retry.
                    return False
        event_status = _json_load(self._event_status_path(event)) or {}
        if _is_terminal_production_failure(event_status, now=now):
            if not allow_terminal_recovery:
                return False
            finished_at = event_status.get("finished_at") or event_status.get("scheduler_finished_at")
            failure_age = _age_minutes(finished_at, now=now)
            if failure_age is None or failure_age < float(self.args.pipeline_retry_seconds) / 60.0:
                return False
            # A source/branch/config failure is terminal only while the
            # production preflight still reports it. Once the operator fixes
            # the deployment configuration, retry without a container restart.
            if _production_preflight_error(self.root, self.args.pipeline_env_file, self.args.rest_env_file) is not None:
                return False
        if event == "morning":
            startup_ready, _, _ = _pipeline_success(
                self._event_status_path("startup"),
                self.root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=float(self.args.pipeline_max_age_minutes),
            )
            if startup_ready:
                # Startup already produced a fresh, complete public bundle for
                # today's KST session. Reuse it as the morning gate instead of
                # running the same shared-core collection a second time.
                return False
        previous_pipeline = self.runtime_status.get("last_pipeline")
        if (
            event != "startup"
            and not allow_terminal_recovery
            and isinstance(previous_pipeline, dict)
            and str(previous_pipeline.get("event") or "") == event
            and not bool(previous_pipeline.get("ok"))
            and "production Pages deploy" in str(previous_pipeline.get("error") or "")
        ):
            return False
        attempts = self.runtime_status.setdefault("pipeline_attempts", {})
        previous = attempts.get(event) if isinstance(attempts, dict) else None
        age = _age_minutes(previous, now=now)
        return age is None or age >= float(self.args.pipeline_retry_seconds) / 60.0

    def _refresh_optional_chart_history(self, event: str, status: dict) -> None:
        if (event not in {"morning", "post_close", "post_close_reconcile"}
                or self.args.deployment_mode != "production" or self.args.skip_deploy
                or status.get("stages", {}).get("public_deploy", {}).get("exit_code") != 0
                or os.environ.get("KIWOM_PUBLIC_CHART_HISTORY_ENABLED", "1") == "0"):
            return
        self._pending_chart_history = True

    def _run_pending_chart_history(self) -> None:
        if not getattr(self, "_pending_chart_history", False):
            return
        self._pending_chart_history = False
        # Optional history follows all due regular/private actions in this tick.
        # Public production has embedded trading disabled; legacy owners defer
        # history rather than holding up any trading event in a later tick.
        if _truthy(os.environ.get("KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED", "1")):
            self.runtime_status["chart_history"] = {"status": "embedded_trading_deferred"}
            return
        try:
            from scripts.refresh_public_chart_history import run_bounded
            self.runtime_status["chart_history"] = run_bounded(self.root, self.args.rest_env_file.resolve())
        except Exception as exc:
            self.runtime_status["chart_history"] = {"status": "failed", "reason": type(exc).__name__}
        self._write_scheduler_status(self._status_payload(self.now()))

    def _run_scheduled_pipeline(
        self,
        event: str,
        now: datetime,
        *,
        allow_terminal_recovery: bool = False,
        force: bool = False,
        publish_only: bool = False,
    ) -> bool | None:
        # During an owned source transition the old image sees the new Git
        # checkout. Defer without replacing valid collection/resume evidence
        # with a transient dirty-source preflight failure.
        transition = self.root / "tmp" / "prebuild_image_tag_restore.required"
        if transition.exists() or transition.is_symlink():
            return None
        unresolved = _json_load(self._event_status_path(event)) or {}
        if (unresolved.get('failed_stage') == 'public_deploy_verification'
                and not self._unverified_upload_superseded(event, unresolved)):
            # A clean preflight cannot establish whether an earlier upload was
            # accepted. Even forced collection must preserve this receipt until
            # a later publication has replaced it (11/09 and 11/23 OOM uploads).
            self.runtime_status['ok'] = False
            return False
        reused_startup = self._reuse_startup_as_post_close(event, now)
        if reused_startup is not None:
            return reused_startup
        deploy_retry = self._run_public_deploy_retry(event, now)
        if deploy_retry is not None:
            status = _json_load(self._event_status_path(event)) or {}
            self.runtime_status["last_pipeline"] = {
                "event": event,
                "ok": bool(deploy_retry),
                "status": status.get("status"),
                "finished_at": status.get("finished_at"),
                "status_path": str(self._event_status_path(event)),
                "error": status.get("error"),
                "terminal_production_failure": _is_terminal_production_failure(status, now=now),
            }
            self.runtime_status["ok"] = bool(deploy_retry)
            if deploy_retry:
                marker = _marker_path(self.root, event, now)
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
                self._refresh_optional_chart_history(event, status)
            return bool(deploy_retry)
        if publish_only:
            return None  # Never start collection during the trading session.
        if not force and not self._pipeline_due(
            event,
            now,
            allow_terminal_recovery=allow_terminal_recovery,
        ):
            return None
        attempts = self.runtime_status.setdefault("pipeline_attempts", {})
        if isinstance(attempts, dict):
            attempts[event] = now.isoformat(timespec="seconds")
        self.runtime_status["active_event"] = event
        self.runtime_status["active_pipeline_started_at"] = now.isoformat(timespec="seconds")
        self._write_scheduler_status(self._status_payload(now))
        status: dict[str, Any]
        try:
            preflight_error = None
            if self.args.deployment_mode == "production" and not bool(self.args.skip_deploy):
                preflight_error = _production_preflight_error(
                    self.root,
                    self.args.pipeline_env_file,
                    self.args.rest_env_file,
                )
            if preflight_error:
                success = False
                status = {
                    "ok": False,
                    "status": "failed",
                    "failed_stage": "production_preflight",
                    "finished_at": now.isoformat(),
                    "error": preflight_error,
                }
                _write_json_atomic(self._event_status_path(event), status)
            else:
                success, status = _run_pipeline(
                    project_root=self.root,
                    rest_env_file=self.args.rest_env_file.resolve(),
                    pipeline_env_file=self.args.pipeline_env_file.resolve(),
                    status_path=self._event_status_path(event),
                    deployment_mode=self.args.deployment_mode,
                    skip_deploy=bool(self.args.skip_deploy),
                    event=event,
                )
        finally:
            self.runtime_status["active_event"] = None
            self.runtime_status["active_pipeline_started_at"] = None
            self._write_scheduler_status(self._status_payload(self.now()))
        self.runtime_status["last_pipeline"] = {
            "event": event,
            "ok": success,
            "status": status.get("status"),
            "finished_at": status.get("finished_at") or status.get("scheduler_finished_at"),
            "status_path": str(self._event_status_path(event)),
            "error": status.get("error"),
            "terminal_production_failure": _is_terminal_production_failure(status, now=now),
        }
        self.runtime_status["ok"] = bool(success)
        if success:
            marker = _marker_path(self.root, event, now)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
            self._refresh_optional_chart_history(event, status)
        return bool(success)

    def _reuse_startup_as_post_close(self, event: str, now: datetime) -> bool | None:
        """Promote a late startup run instead of collecting the same close twice."""
        if event != "post_close" or now < _kst_clock(now, self.args.post_close_at):
            return None
        startup_path = self._event_status_path("startup")
        ready, _, startup_status = _pipeline_success(
            startup_path,
            self.root / "cache" / "latest_scan.json",
            now=now,
            max_age_minutes=float(self.args.pipeline_max_age_minutes),
        )
        if not ready:
            return None
        started_at = _parse_timestamp(startup_status.get("started_at"))
        finished_at = _parse_timestamp(startup_status.get("finished_at"))
        regular_close_at = _kst_clock(now, os.environ.get("KIWOM_LINUX_REGULAR_CLOSE_AT", "15:30"))
        post_close_at = _kst_clock(now, self.args.post_close_at)
        if (
            started_at is None
            or finished_at is None
            or started_at.astimezone(KST) < regular_close_at
            or finished_at.astimezone(KST) < post_close_at
        ):
            return None

        promoted = dict(startup_status)
        promoted["source_event"] = "startup"
        promoted["reused_as_event"] = "post_close"
        promoted["reused_at"] = now.isoformat(timespec="seconds")
        post_close_path = self._event_status_path("post_close")
        _write_json_atomic(post_close_path, promoted)
        marker = _marker_path(self.root, "post_close", now)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        self.runtime_status["last_pipeline"] = {
            "event": "post_close",
            "source_event": "startup",
            "ok": True,
            "status": promoted.get("status"),
            "finished_at": promoted.get("finished_at"),
            "status_path": str(post_close_path),
            "error": None,
            "terminal_production_failure": False,
        }
        self.runtime_status["ok"] = True
        return True

    def _run_public_deploy_retry(self, event: str, now: datetime) -> bool | None:
        """Retry only a failed Pages deploy when the validated bundle remains available."""
        # Share the collector/handoff lock; two publishers must never upload in parallel.
        try:
            import fcntl
        except ImportError:
            return self._run_public_deploy_retry_locked(event, now)
        lock_path = self.root / 'tmp' / 'linux_morning_pipeline.lock'
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open('a+') as handle:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            return self._run_public_deploy_retry_locked(event, now)

    def _unverified_upload_superseded(self, event: str, failed: Mapping[str, Any]) -> bool:
        """A later uploaded publication replaced whatever the unverified upload left."""
        failed_at = _parse_timestamp(failed.get("finished_at"))
        if failed_at is None:
            return False
        for other in ("morning", "post_close"):
            if other == event:
                continue
            status = _json_load(self._event_status_path(other)) or {}
            stages = status.get("stages") if isinstance(status.get("stages"), dict) else {}
            deploy = stages.get("public_deploy") if isinstance(stages.get("public_deploy"), dict) else {}
            finished = _parse_timestamp(status.get("finished_at"))
            if (status.get("ok") is True and not status.get("skip_deploy") and deploy.get("exit_code") == 0
                    and finished is not None and finished > failed_at):
                return True
        return False

    def _run_public_deploy_retry_locked(self, event: str, now: datetime) -> bool | None:
        status_path = self._event_status_path(event)
        status = _json_load(status_path) or {}
        if str(status.get("status") or "") != "failed" or str(status.get("failed_stage") or "") != "public_deploy":
            return None
        # A retry updates finished_at, but it cannot make yesterday's release
        # today's collection. Let the existing scheduled pipeline handle a new
        # session instead of retrying an overwritten dist forever.
        if not _same_kst_date(status.get("started_at"), now):
            return None
        stages = status.get("stages") if isinstance(status.get("stages"), dict) else {}
        cache_only_release = isinstance(status.get("cache_only_contract"), dict)
        required_stages = (
            (
                "public_release_receipt_source_verify",
                "public_source_quality",
                "public_web_build",
                "public_release_receipt_dist_verify",
            )
            if cache_only_release
            else (
                "public_static_export",
                "public_release_receipt_write",
                "public_web_build",
                "public_release_receipt_dist_verify",
            )
        )
        for required in required_stages:
            stage = stages.get(required) if isinstance(stages, dict) else None
            if not isinstance(stage, dict) or int(stage.get("exit_code", 1)) != 0:
                return None
        dist_path = self.root / "public-web" / "dist"
        if not dist_path.is_dir():
            # A recreated container may not retain dist. The normal pipeline
            # will rebuild it from the persisted public data instead.
            return None
        attempted_at = status.get("deploy_retry_attempted_at")
        attempted_age = _age_minutes(attempted_at, now=now)
        if attempted_age is not None and attempted_age < float(self.args.pipeline_retry_seconds) / 60.0:
            return False

        preflight_error = _production_preflight_error(
            self.root,
            self.args.pipeline_env_file,
            self.args.rest_env_file,
            cache_only=True,
            installed_source=True,
        )
        if preflight_error:
            status['deploy_retry_attempted_at'] = now.isoformat(timespec='seconds')
            status['error'] = preflight_error
            _write_json_atomic(status_path, status)
            return False
        try:
            from scripts.run_linux_morning_pipeline import (
                _directory_tree_sha256,
                _load_env,
                _without_secrets,
                _assert_release_source_unchanged,
                _public_deploy_command,
                _public_upload_environment,
                _verify_public_deployment,
            )
            from scripts.seal_public_pages_dist import verify_receipt as verify_dist

            environment = dict(os.environ)
            _load_env(self.args.pipeline_env_file.resolve(), environment)
            project_name = str(environment.get("KIWOM_PUBLIC_PAGES_PROJECT_NAME") or "kiwom-public-web")
            branch = str(environment.get("KIWOM_PUBLIC_PAGES_BRANCH") or "main")
            if self.args.deployment_mode == "production" and branch != "main":
                raise RuntimeError("production Pages deploy retry requires branch=main")
            sealed_bundle_tree = str(status.get("deploy_bundle_tree_sha256") or "").strip()
            if not sealed_bundle_tree:
                return None
            if _directory_tree_sha256(dist_path) != sealed_bundle_tree:
                raise RuntimeError("public deploy retry bundle differs from the validated failed release")
            # The final seal owns the accepted subset after quarantine. The
            # pre-quarantine source receipt intentionally describes more files
            # and must not be compared to this already browser-tested dist.
            release = verify_dist(argparse.Namespace(dist_root=dist_path, data_root=dist_path / 'data',
                receipt=dist_path / '.kstock-release-receipt.json', git_commit=''))
            _assert_release_source_unchanged(self.root, environment,
                sealed_commit=release['git_commit'], sealed_branch=branch)
            smoke_path = Path(str(status.get('sealed_dist_smoke_receipt') or ''))
            smoke = _json_load(smoke_path) or {}
            if (smoke.get('used_sealed_dist') is not True
                or smoke.get('release_git_commit') != release['git_commit']
                or smoke.get('release_dist_sha256') != release['dist_sha256']
                or smoke.get('release_data_sha256') != release['data_sha256']):
                raise RuntimeError('Upload retry has no matching successful sealed browser receipt')
            if _directory_tree_sha256(dist_path) != sealed_bundle_tree:
                raise RuntimeError("public deploy retry full bundle changed after receipt validation")
            command = _public_deploy_command(project_name, branch, release['git_commit'])
            status["deploy_retry_attempted_at"] = now.isoformat(timespec="seconds")
            status["current_stage"] = "public_deploy_retry"
            status["current_stage_started_at"] = now.isoformat(timespec="seconds")
            _write_json_atomic(status_path, status)
            result = subprocess.run(
                command,
                cwd=dist_path.parent,
                env=_public_upload_environment(environment, self.root),
                check=False,
                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600,
            )
            finished_at = datetime.now(KST).isoformat()
            status.setdefault("stages", {})["public_deploy"] = {
                "started_at": status.get("current_stage_started_at"),
                "finished_at": finished_at,
                "exit_code": int(result.returncode),
                "retry": True,
            }
            status.pop("current_stage", None)
            status.pop("current_stage_started_at", None)
            status["finished_at"] = finished_at
            status["scheduler_finished_at"] = finished_at
            if result.returncode == 0:
                status['failed_stage'] = 'public_deploy_verification'
                _write_json_atomic(status_path, status)
                status['public_deployment_receipt'] = _verify_public_deployment(
                    project_name, result.stdout, release, production=self.args.deployment_mode == 'production')
                status["ok"] = True
                status["status"] = "ok"
                status.pop("failed_stage", None)
                status.pop("error", None)
            else:
                status["ok"] = False
                status["status"] = "failed"
                status["failed_stage"] = "public_deploy_verification"
                status["error"] = f"public upload outcome requires read-back reconciliation: exit_code={result.returncode}"
            _write_json_atomic(status_path, status)
            return result.returncode == 0
        except Exception as exc:
            status["ok"] = False
            status["status"] = "failed"
            status["failed_stage"] = 'public_deploy_verification' if (
                status.get('failed_stage') == 'public_deploy_verification' or isinstance(exc, subprocess.TimeoutExpired)
            ) else 'public_deploy'
            status["error"] = f"public deploy retry failed: {str(exc)[:500]}"
            status["finished_at"] = datetime.now(KST).isoformat()
            _write_json_atomic(status_path, status)
            return False


    def _refresh_private_account(
        self,
        now: datetime,
        *,
        pipeline_ok: bool,
        health_checked: bool = False,
        gateway_snapshot: Mapping[str, Any] | None = None,
        require_prepare: bool = False,
        request_timeout_seconds: float = 1200,
    ) -> None:
        """Refresh private account/order/position caches without persisting payloads here."""
        if not _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            self.runtime_status["last_account_refresh"] = {
                "action": "disabled",
                "at": now.isoformat(timespec="seconds"),
            }
            return
        previous = self.runtime_status.get("last_account_refresh")
        if isinstance(previous, dict) and previous.get("action") in {"failed", "retry_wait"}:
            previous_age = _age_minutes(previous.get("at"), now=now)
            if previous_age is not None and previous_age < float(self.args.autotrade_retry_seconds) / 60.0:
                self.runtime_status["last_account_refresh"] = {
                    "action": "retry_wait",
                    "at": previous.get("at"),
                    "retry_at": (now + timedelta(seconds=self.args.autotrade_retry_seconds)).isoformat(timespec="seconds"),
                    "pipeline_ok": bool(pipeline_ok),
                    "reason": previous.get("reason") or "private account refresh retry is cooling down",
                }
                self.runtime_status["ok"] = False
                return
        marker = _account_refresh_marker_path(self.root, now)
        if marker.is_file():
            live_sync_ready = not require_prepare
            try:
                gateway = (
                    dict(gateway_snapshot)
                    if isinstance(gateway_snapshot, Mapping)
                    else _response_data(
                        _http_json(
                            "GET",
                            self._trading_api_url("api/gateway/status"),
                            timeout_seconds=15,
                        )
                    )
                )
                account_resolved = bool(
                    gateway.get("account_resolved") is True
                    or str(gateway.get("resolved_account_no") or "").strip()
                )
                gateway_ready = bool(
                    gateway.get("connected") is True
                    and account_resolved
                    and gateway.get("financial_snapshot_ready") is True
                    and not (
                        gateway.get("last_gateway_error")
                        or gateway.get("last_error")
                        or gateway.get("error")
                    )
                )
                if require_prepare and gateway_ready:
                    autotrade_state = _response_data(
                        _http_json(
                            "GET",
                            self._trading_api_url("api/autotrade/state"),
                            timeout_seconds=15,
                        )
                    )
                    live_sync_status = str(
                        autotrade_state.get("last_live_sync_status") or ""
                    ).strip().upper()
                    live_sync_age = _age_minutes(
                        autotrade_state.get("last_live_sync_at"),
                        now=now,
                    )
                    live_sync_ready = bool(
                        live_sync_status == "OK"
                        and live_sync_age is not None
                        and live_sync_age <= 4.0
                    )
            except Exception:
                gateway_ready = False
                live_sync_ready = False
            if gateway_ready and live_sync_ready:
                self.runtime_status["last_account_refresh"] = {
                    "action": "already_done",
                    "at": now.isoformat(timespec="seconds"),
                    "gateway_revalidated": True,
                    "live_sync_revalidated": bool(require_prepare),
                }
                self.runtime_status["ok"] = bool(pipeline_ok)
                return
        try:
            if not health_checked:
                health = _response_data(
                    _http_json(
                        "GET",
                        self._trading_api_url("health"),
                        timeout_seconds=15,
                    )
                )
                if health.get("ok") is False:
                    raise RuntimeError("private trading API health is not ready")
            endpoint = "api/account/prepare" if require_prepare else "api/account/refresh"
            prepared = _response_data(
                _http_json(
                    "POST",
                    self._trading_api_url(endpoint),
                    payload={},
                    timeout_seconds=request_timeout_seconds,
                )
            )
            ready = (
                _account_prepare_ready(prepared)
                if require_prepare
                else _account_refresh_ready(prepared)
            )
            if not ready:
                reason = str(
                    prepared.get("last_error")
                    or prepared.get("reason")
                    or prepared.get("next_step")
                    or "private account refresh returned incomplete readiness"
                ).strip()
                raise RuntimeError(f"private account readiness is incomplete: {reason}")
            self.runtime_status["last_account_refresh"] = {
                "action": "refreshed",
                "at": now.isoformat(timespec="seconds"),
                "pipeline_ok": bool(pipeline_ok),
                "response_ok": True,
                "prepare_completed": True,
            }
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
            self.runtime_status["ok"] = bool(pipeline_ok)
            if pipeline_ok:
                self.runtime_status.pop("last_error", None)
        except Exception as exc:
            self.runtime_status["last_account_refresh"] = {
                "action": "failed",
                "at": now.isoformat(timespec="seconds"),
                "pipeline_ok": bool(pipeline_ok),
                "reason": str(exc)[:500],
            }
            self.runtime_status["ok"] = False
            self.runtime_status["last_error"] = str(exc)[:500]

    def _event_reached(self, clock: str, now: datetime) -> bool:
        target = _kst_clock(now, clock)
        if now < target:
            return False
        if _truthy(os.environ.get("KIWOM_LINUX_SCHEDULER_CATCH_UP")):
            return True
        # Do not launch a full collection immediately when a fresh container
        # is first started after the scheduled time. The next KST window is
        # the normal recovery point unless catch-up is explicitly enabled.
        return now.astimezone(KST).date() != self.started_at.astimezone(KST).date() or self.started_at <= target + timedelta(seconds=1)

    def _trading_api_url(self, path: str) -> str:
        return self.args.trading_api_base.rstrip("/") + "/" + path.lstrip("/")

    def _record_autotrade_pause(self, now: datetime) -> bool:
        if not self.pause_path.exists():
            return False
        self.runtime_status["last_autotrade"] = {
            "action": "paused",
            "at": now.isoformat(timespec="seconds"),
            "reason": f"pause file exists: {self.pause_path}",
        }
        return True

    def _run_preclose_event(self, phase: str, now: datetime) -> None:
        if phase not in {"prepare", "rerank"}:
            raise ValueError(f"unsupported preclose phase: {phase}")
        if not _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            return
        if now.astimezone(KST).weekday() >= 5 or self.pause_path.exists():
            return
        marker = _marker_path(self.root, f"preclose_{phase}", now)
        if marker.is_file():
            return
        attempts = self.runtime_status.setdefault("preclose_attempts", {})
        previous = attempts.get(phase) if isinstance(attempts, dict) else None
        previous_age = _age_minutes(previous, now=now)
        if previous_age is not None and previous_age < float(self.args.autotrade_retry_seconds) / 60.0:
            return
        if isinstance(attempts, dict):
            attempts[phase] = now.isoformat(timespec="seconds")
        endpoint = (
            "api/autotrade/preclose/prepare"
            if phase == "prepare"
            else "api/autotrade/preclose/rerank"
        )
        timeout_seconds = (
            _positive_env_seconds(
                "KIWOM_LINUX_PRECLOSE_PREPARE_TIMEOUT_SECONDS",
                DEFAULT_PRECLOSE_PREPARE_TIMEOUT_SECONDS,
            )
            if phase == "prepare"
            else _positive_env_seconds(
                "KIWOM_LINUX_PRECLOSE_RERANK_TIMEOUT_SECONDS",
                DEFAULT_PRECLOSE_RERANK_TIMEOUT_SECONDS,
            )
        )
        try:
            health = _response_data(_http_json("GET", self._trading_api_url("health"), timeout_seconds=15))
            if health.get("ok") is False:
                raise RuntimeError("private trading API health is not ready")
            transport_now = self.now().astimezone(KST)
            phase_deadline = _kst_clock(
                transport_now,
                "14:35" if phase == "prepare" else self.args.preclose_submit_deadline,
            )
            remaining_seconds = (phase_deadline - transport_now).total_seconds()
            if remaining_seconds <= 0:
                raise RuntimeError(f"preclose_{phase}_deadline_reached")
            # Leave one bounded broker read to unwind cooperative preparation.
            timeout_seconds = min(timeout_seconds, remaining_seconds + 30.0)
            payload = _response_data(
                _http_json(
                    "POST",
                    self._trading_api_url(endpoint),
                    payload={},
                    timeout_seconds=timeout_seconds,
                )
            )
            status = str(payload.get("status") or "").strip().lower()
            terminal_ok = status in (
                {"prepared"}
                if phase == "prepare"
                else {"snapshot_ready", "ready", "no_eligible"}
            )
            event_status = {
                "ok": terminal_ok,
                "phase": phase,
                "status": status or "unknown",
                "at": now.isoformat(timespec="seconds"),
                "response": payload,
            }
            self.runtime_status["last_preclose"] = event_status
            _write_json_atomic(self._preclose_status_path(), event_status)
            if terminal_ok:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            event_status = {
                "ok": False,
                "phase": phase,
                "status": "failed",
                "at": now.isoformat(timespec="seconds"),
                "reason": str(exc)[:500],
            }
            self.runtime_status["last_preclose"] = event_status
            _write_json_atomic(self._preclose_status_path(), event_status)

    def _autotrade_tick(self, now: datetime) -> None:
        if not _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            self.runtime_status["last_autotrade"] = {"action": "disabled", "at": now.isoformat(timespec="seconds")}
            return
        if now.astimezone(KST).weekday() >= 5:
            self.runtime_status["last_autotrade"] = {"action": "weekend_wait", "at": now.isoformat(timespec="seconds")}
            return
        if self._record_autotrade_pause(now):
            return
        start_at = _kst_clock(now, self.args.autotrade_start_at)
        end_at = _kst_clock(now, self.args.autotrade_start_window_end)
        if now < start_at:
            self.runtime_status["last_autotrade"] = {
                "action": "outside_start_window",
                "at": now.isoformat(timespec="seconds"),
                "start_at": start_at.isoformat(timespec="seconds"),
                "end_at": end_at.isoformat(timespec="seconds"),
            }
            return
        if now > end_at:
            # Position and order reconciliation already runs in the scheduled
            # post-close pipeline. Do not restart the live engine or assemble
            # heavyweight private state after the execution window closes.
            self.runtime_status["last_autotrade"] = {
                "action": "outside_start_window",
                "at": now.isoformat(timespec="seconds"),
                "start_at": start_at.isoformat(timespec="seconds"),
                "end_at": end_at.isoformat(timespec="seconds"),
                "reason": "live engine waits for the next scheduled execution window",
            }
            return
        pipeline_events = [
            ("morning", self._event_status_path("morning")),
            ("startup", self._event_status_path("startup")),
        ]
        ready, reason, pipeline_status = _trading_data_success_from_events(
            tuple(pipeline_events),
            self.root / "cache" / "latest_scan.json",
            now=now,
            max_age_minutes=float(self.args.pipeline_max_age_minutes),
        )
        if not _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE")):
            self.runtime_status["last_autotrade"] = {
                "action": "blocked_by_confirmation",
                "at": now.isoformat(timespec="seconds"),
                "reason": "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE is not enabled",
            }
            return
        attempts = self.runtime_status.setdefault("autotrade_attempts", {})
        if ready:
            last_attempt = (
                attempts.get("start") if isinstance(attempts, dict) else None
            )
            last_attempt_age = _age_minutes(last_attempt, now=now)
            if (
                last_attempt_age is not None
                and last_attempt_age
                < float(self.args.autotrade_retry_seconds) / 60.0
            ):
                return
            if isinstance(attempts, dict):
                attempts["start"] = now.isoformat(timespec="seconds")
        try:
            health = _response_data(_http_json("GET", self._trading_api_url("health"), timeout_seconds=15))
            if health.get("ok") is False:
                raise RuntimeError("private trading API health is not ready")
            gateway = _response_data(
                _http_json(
                    "GET",
                    self._trading_api_url("api/gateway/status"),
                    timeout_seconds=30,
                )
            )
            if gateway.get("connected") is False:
                _http_json(
                    "POST",
                    self._trading_api_url("api/account/connect"),
                    payload={},
                    timeout_seconds=180,
                )
                if self._record_autotrade_pause(now):
                    return
                gateway = _response_data(
                    _http_json(
                        "GET",
                        self._trading_api_url("api/gateway/status"),
                        timeout_seconds=30,
                    )
                )
            if self._record_autotrade_pause(now):
                return
            # Always observe an engine that is already active. A guarded deploy
            # can start position monitoring while the independent public-data
            # pipeline is still running. The pipeline gate must continue to
            # block a *new* start, but it must not hide the active engine from
            # the private scheduler or make activation look unsuccessful.
            state: dict[str, Any] | None = _response_data(
                _http_json(
                    "GET",
                    self._trading_api_url("api/autotrade/control-state"),
                    timeout_seconds=30,
                )
            )
            if bool(state.get("is_engine_active")):
                if (
                    gateway.get("financial_snapshot_ready") is False
                    or gateway.get("account_resolved") is False
                    or gateway.get("last_gateway_error")
                    or gateway.get("last_error")
                    or gateway.get("error")
                ):
                    # An active engine still needs read-only account recovery.
                    # Reuse the existing cooldown; never restart it or retry an order.
                    self._refresh_private_account(
                        now, pipeline_ok=ready, health_checked=True,
                        gateway_snapshot=gateway, require_prepare=True,
                        request_timeout_seconds=60,
                    )
                    if self._record_autotrade_pause(now):
                        return
                pipeline_pause_reason = "public_trading_data_not_ready"
                pipeline_pause_source = "linux_autotrade_scheduler"
                pipeline_pause_action = "unchanged"
                new_buys_paused = state.get("new_buys_paused") is True
                scheduler_owns_pipeline_pause = bool(
                    new_buys_paused
                    and state.get("new_buys_paused_reason")
                    == pipeline_pause_reason
                    and state.get("new_buys_paused_updated_by")
                    == pipeline_pause_source
                )
                if not ready and not new_buys_paused:
                    pause_result = _response_data(
                        _http_json(
                            "POST",
                            self._trading_api_url("api/autotrade/new-buys-pause"),
                            payload={
                                "enabled": True,
                                "reason": pipeline_pause_reason,
                                "source": pipeline_pause_source,
                            },
                            timeout_seconds=15,
                        )
                    )
                    if pause_result.get("new_buys_paused") is not True:
                        raise RuntimeError(
                            "active engine did not confirm the public-data BUY pause"
                        )
                    pipeline_pause_action = "engaged"
                elif ready and scheduler_owns_pipeline_pause:
                    pause_result = _response_data(
                        _http_json(
                            "POST",
                            self._trading_api_url("api/autotrade/new-buys-pause"),
                            payload={
                                "enabled": False,
                                "reason": "public_trading_data_restored",
                                "source": pipeline_pause_source,
                            },
                            timeout_seconds=15,
                        )
                    )
                    if pause_result.get("new_buys_paused") is not False:
                        raise RuntimeError(
                            "active engine did not confirm the public-data BUY pause release"
                        )
                    pipeline_pause_action = "released"
                elif not ready and new_buys_paused:
                    pipeline_pause_action = "retained"
                self.runtime_status["last_autotrade"] = {
                    "action": "already_active",
                    "at": now.isoformat(timespec="seconds"),
                    "engine_state": state.get("engine_state"),
                    "trading_data_ready": ready,
                    "trading_data_readiness": reason,
                    "pipeline_buy_pause_action": pipeline_pause_action,
                }
                return
            self._refresh_private_account(
                now,
                pipeline_ok=ready,
                health_checked=True,
                gateway_snapshot=gateway,
            )
            if self._record_autotrade_pause(now):
                return
            account_refresh = self.runtime_status.get("last_account_refresh")
            account_refresh_action = (
                account_refresh.get("action")
                if isinstance(account_refresh, Mapping)
                else None
            )
            if account_refresh_action not in {"refreshed", "already_done"}:
                account_refresh_reason = (
                    account_refresh.get("reason")
                    if isinstance(account_refresh, Mapping)
                    else None
                )
                raise RuntimeError(
                    str(account_refresh_reason or "private account refresh is not ready")
                )
            if not ready:
                self.runtime_status["last_autotrade"] = {
                    "action": "blocked_by_pipeline",
                    "at": now.isoformat(timespec="seconds"),
                    "reason": reason,
                    "pipeline_status": pipeline_status.get("status"),
                    "account_refresh_action": account_refresh_action,
                }
                return
            capabilities = gateway.get("capabilities") if isinstance(gateway.get("capabilities"), dict) else {}
            live_orders_enabled = bool(gateway.get("live_orders_enabled") or state.get("live_orders_enabled"))
            buy_submit = bool(capabilities.get("buy_submit") or capabilities.get("order_submit"))
            if not live_orders_enabled or not buy_submit:
                raise RuntimeError("Kiwoom REST live order capability is not enabled")
            if self._record_autotrade_pause(now):
                return
            _http_json(
                "POST",
                self._trading_api_url("api/autotrade/start"),
                payload={"mode": "real", "confirm_live": True},
                # A full shared-core Kiwoom refresh can still take many
                # minutes at the production request interval. Keep the
                # scheduler attached long enough to receive the real result.
                timeout_seconds=_positive_env_seconds(
                    "KIWOM_LINUX_AUTOTRADE_START_TIMEOUT_SECONDS",
                    DEFAULT_AUTOTRADE_START_TIMEOUT_SECONDS,
                ),
            )
            self.runtime_status["last_autotrade"] = {
                "action": "started",
                "at": now.isoformat(timespec="seconds"),
                "engine_state": "STARTING",
                "pipeline_finished_at": pipeline_status.get("finished_at"),
                "trading_data_ready": ready,
                "trading_data_readiness": reason,
                "public_pipeline_status": pipeline_status.get("status"),
                "public_pipeline_failed_stage": pipeline_status.get(
                    "failed_stage"
                ),
            }
        except Exception as exc:
            self.runtime_status["last_autotrade"] = {
                "action": "start_blocked",
                "at": now.isoformat(timespec="seconds"),
                "reason": str(exc)[:500],
            }

    def _status_payload(self, now: datetime) -> dict[str, Any]:
        embedded_trading_events_enabled = _truthy(
            os.environ.get("KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED", "1")
        )
        configured_autotrade_enabled = _truthy(
            os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")
        )
        effective_autotrade_enabled = (
            embedded_trading_events_enabled and configured_autotrade_enabled
        )
        next_events = {
            "morning_pipeline": _next_kst_clock(now, self.args.pipeline_at).isoformat(timespec="seconds"),
            "post_close_pipeline": _next_kst_clock(now, self.args.post_close_at).isoformat(timespec="seconds"),
            "post_close_reconcile": _next_kst_clock(
                now,
                self.args.post_close_reconcile_at,
            ).isoformat(timespec="seconds"),
            "autotrade_start": _next_kst_clock(now, self.args.autotrade_start_at).isoformat(timespec="seconds"),
            "preclose_prepare": _next_kst_clock(now, self.args.preclose_prepare_at).isoformat(timespec="seconds"),
            "preclose_rerank": _next_kst_clock(now, self.args.preclose_rerank_at).isoformat(timespec="seconds"),
            "partitioned_research": _next_weekly_kst_clock(
                now,
                6,
                getattr(self.args, "partitioned_research_at", "12:30"),
            ).isoformat(timespec="seconds"),
        }
        payload = dict(self.runtime_status)
        payload.update(
            {
                "now": now.isoformat(timespec="seconds"),
                "heartbeat_at": now.isoformat(timespec="seconds"),
                "embedded_trading_events_enabled": embedded_trading_events_enabled,
                "configured_autotrade_enabled": configured_autotrade_enabled,
                "autotrade_enabled": effective_autotrade_enabled,
                "live_confirmation_enabled": effective_autotrade_enabled
                and _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE")),
                "pause_path": str(self.pause_path),
                "next_events": next_events,
            }
        )
        return payload

    def run_once(self, now: datetime | None = None) -> dict[str, Any]:
        current = (now or self.now()).astimezone(KST)
        self._partitioned_research_tick(current)
        embedded_trading_events = _truthy(
            os.environ.get("KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED", "1")
        )
        startup_pipeline_enabled = (
            _truthy(os.environ.get("KIWOM_LINUX_PIPELINE_RUN_ON_START"))
            or _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_RUN_ON_START"))
            or self._prior_startup_failure_is_recoverable(current)
        )
        post_close_reached = self._event_reached(self.args.post_close_at, current)
        if (not embedded_trading_events and not post_close_reached
            and current >= _kst_clock(current, self.args.autotrade_start_at)):
            pending_public = _json_load(self._event_status_path('morning')) or {}
            if pending_public.get('failed_stage') == 'public_deploy':
                self._run_scheduled_pipeline('morning', current, publish_only=True)
        startup_result: bool | None = None
        if startup_pipeline_enabled and not post_close_reached:
            # The per-day marker and retry cooldown live in _pipeline_due. Do
            # not permanently mark startup complete before the child pipeline
            # succeeds; otherwise one failed bootstrap would never retry.
            startup_result = self._run_scheduled_pipeline("startup", current, allow_terminal_recovery=True)
        if (
            self._event_reached(self.args.pipeline_at, current)
            and not post_close_reached
            and current < _kst_clock(current, self.args.autotrade_start_at)
            # When startup recovery is enabled it owns the same-day pipeline
            # decision. Do not let a failed/cooling-down startup fall through
            # to a second morning collection on the next poll. A successful
            # startup is already reused by _pipeline_due("morning").
            and (not startup_pipeline_enabled or startup_result is True)
        ):
            self._run_scheduled_pipeline("morning", current, allow_terminal_recovery=True)
        preclose_deadline = _kst_clock(current, self.args.preclose_submit_deadline)
        if embedded_trading_events and (
            self._event_reached(self.args.preclose_prepare_at, current)
            and current < _kst_clock(current, self.args.preclose_rerank_at)
        ):
            self._run_preclose_event("prepare", current)
        if embedded_trading_events and (
            self._event_reached(self.args.preclose_rerank_at, current)
            and current < preclose_deadline
        ):
            self._run_preclose_event("rerank", current)
        if post_close_reached:
            # Adopt an externally completed event before deciding whether the
            # late-data retry is still needed. A collection after that clock
            # must not be followed by a third collection on the next poll.
            post_close_due = self._pipeline_due("post_close", current, allow_terminal_recovery=True)
            reconcile_due = _post_close_reconciliation_due(
                self.root,
                now=current,
                reconcile_at=self.args.post_close_reconcile_at,
            )
            if reconcile_due:
                reconcile_marker = _marker_path(
                    self.root,
                    "post_close_reconcile",
                    current,
                )
                reconcile_marker.parent.mkdir(parents=True, exist_ok=True)
                reconcile_marker.write_text(
                    f"attempted_at={current.isoformat(timespec='seconds')}\n",
                    encoding="utf-8",
                )
                self._run_scheduled_pipeline(
                    "post_close",
                    current,
                    allow_terminal_recovery=True,
                    force=True,
                )
            elif post_close_due:
                self._run_scheduled_pipeline(
                    "post_close",
                    current,
                    allow_terminal_recovery=True,
                )
            post_close_status = _json_load(self._event_status_path("post_close")) or {}
            if embedded_trading_events:
                self._refresh_private_account(current, pipeline_ok=bool(post_close_status.get("ok")))
        if embedded_trading_events:
            self._autotrade_tick(current)
        self._run_pending_chart_history()
        payload = self._status_payload(current)
        self._write_scheduler_status(payload)
        return payload

    def run_forever(self) -> int:
        self.args.status_path.parent.mkdir(parents=True, exist_ok=True)
        stop_event = threading.Event()
        heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            args=(stop_event,),
            name="linux-scheduler-heartbeat",
            daemon=True,
        )
        heartbeat_thread.start()
        try:
            while True:
                payload = self.run_once()
                print(
                    "Next Linux REST pipeline run: "
                    f"morning={payload['next_events']['morning_pipeline']} "
                    f"post_close={payload['next_events']['post_close_pipeline']} "
                    f"autotrade_start={payload['next_events']['autotrade_start']}",
                    flush=True,
                )
                time.sleep(max(10, int(self.args.poll_seconds)))
        finally:
            stop_event.set()
            heartbeat_thread.join(timeout=5)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--trading-api-base", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_API_BASE", "http://trading-api:8200"))
    parser.add_argument("--rest-env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--pipeline-env-file", type=Path, default=ROOT / "public_pipeline.env")
    parser.add_argument("--status-path", type=Path, default=DEFAULT_STATUS_PATH)
    parser.add_argument("--deployment-mode", choices=("preview", "production"), default="production")
    parser.add_argument("--pipeline-at", default=os.environ.get("KIWOM_LINUX_PIPELINE_AT", "06:20"))
    parser.add_argument("--post-close-at", default=os.environ.get("KIWOM_LINUX_POST_CLOSE_PIPELINE_AT", "16:20"))
    parser.add_argument(
        "--post-close-reconcile-at",
        default=os.environ.get("KIWOM_LINUX_POST_CLOSE_RECONCILE_AT", "19:00"),
    )
    parser.add_argument("--autotrade-start-at", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_START_AT", "08:40"))
    parser.add_argument("--autotrade-start-window-end", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_START_WINDOW_END", "15:45"))
    parser.add_argument("--preclose-prepare-at", default=os.environ.get("KIWOM_LINUX_PRECLOSE_PREPARE_AT", "13:50"))
    parser.add_argument("--preclose-rerank-at", default=os.environ.get("KIWOM_LINUX_PRECLOSE_RERANK_AT", "14:40"))
    parser.add_argument("--preclose-submit-deadline", default=os.environ.get("KIWOM_LINUX_PRECLOSE_SUBMIT_DEADLINE", "15:15"))
    parser.add_argument("--pipeline-max-age-minutes", type=float, default=float(os.environ.get("KIWOM_LINUX_PIPELINE_MAX_AGE_MINUTES", "240")))
    parser.add_argument("--pipeline-retry-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_PIPELINE_RETRY_SECONDS", str(DEFAULT_PIPELINE_RETRY_SECONDS))))
    parser.add_argument(
        "--partitioned-research-enabled",
        action=argparse.BooleanOptionalAction,
        default=_truthy(os.environ.get("KIWOM_PARTITIONED_RESEARCH_ENABLED", "0")),
    )
    parser.add_argument(
        "--partitioned-research-root",
        type=Path,
        default=Path(
            os.environ.get(
                "KIWOM_PARTITIONED_RESEARCH_ROOT",
                str(DEFAULT_PARTITIONED_RESEARCH_ROOT),
            )
        ),
    )
    parser.add_argument(
        "--partitioned-research-at",
        default=os.environ.get("KIWOM_PARTITIONED_RESEARCH_AT", "12:30"),
    )
    parser.add_argument(
        "--partitioned-research-window-end",
        default=os.environ.get("KIWOM_PARTITIONED_RESEARCH_WINDOW_END", "20:30"),
    )
    parser.add_argument(
        "--partitioned-research-timeout-seconds",
        type=float,
        default=float(os.environ.get("KIWOM_PARTITIONED_RESEARCH_TIMEOUT_SECONDS", "28800")),
    )
    parser.add_argument(
        "--partitioned-research-min-available-mib",
        type=float,
        default=float(os.environ.get("KIWOM_PARTITIONED_RESEARCH_MIN_AVAILABLE_MIB", "768")),
    )
    parser.add_argument(
        "--partitioned-research-max-rss-mib",
        type=float,
        default=float(os.environ.get("KIWOM_PARTITIONED_RESEARCH_MAX_RSS_MIB", "700")),
    )
    parser.add_argument(
        "--partitioned-research-target-count",
        type=int,
        default=int(os.environ.get("KIWOM_PARTITIONED_RESEARCH_TARGET_COUNT", "2000")),
    )
    parser.add_argument(
        "--partitioned-research-partition-limit",
        type=int,
        default=int(os.environ.get("KIWOM_PARTITIONED_RESEARCH_PARTITION_LIMIT", "625")),
    )
    parser.add_argument(
        "--partitioned-research-window-sessions",
        type=int,
        default=int(os.environ.get("KIWOM_PARTITIONED_RESEARCH_WINDOW_SESSIONS", "63")),
    )
    parser.add_argument("--autotrade-retry-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_AUTOTRADE_RETRY_SECONDS", str(DEFAULT_AUTOTRADE_RETRY_SECONDS))))
    parser.add_argument("--poll-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_SCHEDULER_POLL_SECONDS", "30")))
    parser.add_argument("--skip-deploy", action="store_true")
    parser.add_argument("--once", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for clock in (
        args.pipeline_at,
        args.post_close_at,
        args.post_close_reconcile_at,
        args.autotrade_start_at,
        args.autotrade_start_window_end,
        args.preclose_prepare_at,
        args.preclose_rerank_at,
        args.preclose_submit_deadline,
        args.partitioned_research_at,
        args.partitioned_research_window_end,
    ):
        _parse_clock(clock)
    if args.pipeline_max_age_minutes <= 0 or args.pipeline_retry_seconds <= 0 or args.autotrade_retry_seconds <= 0:
        raise SystemExit("scheduler age and retry settings must be positive")
    if (
        args.partitioned_research_timeout_seconds <= 0
        or args.partitioned_research_min_available_mib <= 0
        or args.partitioned_research_max_rss_mib <= 0
        or not 1 <= args.partitioned_research_target_count <= 2000
        or not 1 <= args.partitioned_research_partition_limit <= 1000
        or args.partitioned_research_window_sessions not in {21, 63, 126, 252}
        or _kst_clock(datetime.now(KST), args.partitioned_research_at)
        >= _kst_clock(datetime.now(KST), args.partitioned_research_window_end)
    ):
        raise SystemExit("partitioned research settings are invalid")
    scheduler = LinuxAutotradeScheduler(args)
    if args.once:
        print(json.dumps(scheduler.run_once(), ensure_ascii=False, indent=2))
        return 0
    return scheduler.run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
