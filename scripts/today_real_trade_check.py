from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

try:
    import winreg
except ImportError:  # pragma: no cover - Windows-only registry helper
    winreg = None


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
DEFAULT_BASE_URL = os.environ.get("KIWOM_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
DEFAULT_TIMEOUT = 20.0

HttpRequest = Callable[[str, str, float], dict[str, Any]]


@dataclass
class EndpointCheck:
    name: str
    ok: bool
    summary: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class TradeReadinessReport:
    trade_available: bool
    endpoint_checks: list[EndpointCheck]
    blockers: list[str]
    warnings: list[str]
    position_summary: dict[str, int]
    order_summary: dict[str, int]
    candidate_summary: dict[str, Any]
    harness_summary: dict[str, Any]


def request_json(method: str, path: str, timeout: float) -> dict[str, Any]:
    url = f"{DEFAULT_BASE_URL}{path}"
    body = b"{}" if method.upper() == "POST" else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code}: {raw[:300]}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(str(error.reason)) from error
    if not raw.strip():
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise RuntimeError(f"JSON object response expected from {path}")
    return parsed


def _unwrap_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    if isinstance(data, dict):
        return data
    return payload


def _rows_from_cache(payload: Any, key: str) -> list[dict[str, Any]]:
    if isinstance(payload, dict) and key in payload:
        payload = payload[key]
    if isinstance(payload, dict):
        rows = list(payload.values())
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


def _read_cache_rows(cache_dir: Path, file_name: str, key: str) -> tuple[list[dict[str, Any]], str | None]:
    path = cache_dir / file_name
    if not path.exists():
        return [], f"{path} 파일이 없습니다."
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001 - readiness scripts should report all local file failures.
        return [], f"{path} 파일을 읽지 못했습니다: {error}"
    return _rows_from_cache(payload, key), None


def _is_open_position(row: dict[str, Any]) -> bool:
    status = str(row.get("status") or "").upper()
    qty = _to_float(row.get("qty")) or 0.0
    return qty > 0 and status not in {"CLOSED", "SOLD", "EXITED"}


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_iso_datetime(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _position_name(row: dict[str, Any]) -> str:
    code = str(row.get("code") or row.get("symbol") or "UNKNOWN")
    name = str(row.get("name") or "").strip()
    return f"{code}({name})" if name else code


def _is_auto_managed_position(row: dict[str, Any]) -> bool:
    group_key = str(row.get("group_key") or "").strip()
    if group_key:
        return True
    last_action = str(row.get("last_action") or "").upper()
    return last_action in {"BUY", "RULE_ENGINE_BUY", "TARGET_1", "TARGET_2", "STOP_LOSS"}


def inspect_positions(rows: list[dict[str, Any]]) -> tuple[dict[str, int], list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    open_positions = [row for row in rows if _is_open_position(row)]
    for row in open_positions:
        missing = [field for field in ("stop_loss", "target_1", "target_2") if _to_float(row.get(field)) is None]
        if missing:
            message = f"OPEN 포지션 {_position_name(row)}의 {('/'.join(missing))} 값이 없습니다."
            if _is_auto_managed_position(row):
                blockers.append(message)
            else:
                warnings.append(f"수동/기존 보유로 판단되어 자동매도 기준 없이 감시만 합니다: {message}")
    return {
        "total": len(rows),
        "open": len(open_positions),
        "missing_risk": len(blockers),
    }, blockers, warnings


def _is_real_order(row: dict[str, Any]) -> bool:
    mode = str(row.get("broker_mode") or row.get("mode") or "").lower()
    if mode == "real":
        return True
    metadata = row.get("metadata")
    return isinstance(metadata, dict) and bool(metadata.get("account_no"))


def inspect_orders(rows: list[dict[str, Any]]) -> tuple[dict[str, int], list[str], list[str]]:
    from domains.execution.order_store_infra import is_broker_order_record

    real_orders = [row for row in rows if _is_real_order(row) and is_broker_order_record(row)]
    blocked_attempts = 0
    for row in rows:
        if _is_real_order(row) and is_broker_order_record(row):
            continue
        try:
            attempt_count = int(row.get("attempt_count") or 1)
        except (TypeError, ValueError):
            attempt_count = 1
        blocked_attempts += max(1, attempt_count)
    summary = {
        "total": len(rows),
        "real_total": len(real_orders),
        "filled": 0,
        "pending": 0,
        "rejected_or_failed": 0,
        "blocked_attempts": blocked_attempts,
    }
    blockers: list[str] = []
    warnings: list[str] = []
    for row in real_orders:
        status = str(row.get("status") or row.get("order_status_text") or "").lower()
        normalized_status = str(row.get("normalized_status") or "").lower()
        status_values = {value for value in (status, normalized_status) if value}
        if "expired" in status_values:
            status = "failed"
        terminal_statuses = {"filled", "cancelled", "canceled", "expired", "rejected", "failed", "error"}
        is_terminal = bool(status_values & terminal_statuses)
        remaining_qty = _to_float(row.get("remaining_qty")) or 0.0
        fill_pending = (bool(row.get("fill_pending")) or remaining_qty > 0) and not is_terminal
        if fill_pending or any(token in status for token in ("pending", "submitted", "accepted", "working", "접수", "확인")):
            summary["pending"] += 1
            blockers.append("Live working orders remain. Cancel or reconcile them before premarket readiness.")
            remaining_text = int(remaining_qty) if remaining_qty.is_integer() else remaining_qty
            blockers.append(
                "REAL working order remains: "
                f"{row.get('code') or 'UNKNOWN'} {row.get('action') or ''} "
                f"order_no={row.get('order_no') or '--'} remaining_qty={remaining_text}. "
                "Use explicit live cancel if this order should not stay open."
            )
            if bool(row.get("cancel_requested")):
                warnings.append(
                    f"Cancel was requested but not confirmed yet: {row.get('code') or 'UNKNOWN'} order_no={row.get('order_no') or '--'}"
                )
        elif any(token in status for token in ("reject", "rejected", "fail", "failed", "error", "cancel", "거부", "취소")):
            summary["rejected_or_failed"] += 1
            warnings.append(f"실주문 {row.get('code') or 'UNKNOWN'} {row.get('action') or ''} 상태 확인 필요: {row.get('status') or row.get('order_status_text')}")
        else:
            summary["filled"] += 1
    return summary, blockers, warnings


def _candidate_rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict) and "data" in payload:
        payload = payload.get("data")
    if isinstance(payload, dict) and "candidates" in payload:
        payload = payload.get("candidates")
    if isinstance(payload, dict):
        rows = list(payload.values())
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


def summarize_candidates(rows: list[dict[str, Any]]) -> dict[str, Any]:
    preflight_blockers: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    setup_counts: Counter[str] = Counter()
    total = len(rows)
    runtime_now = 0
    preflight_ready = 0
    actionable = 0
    watch_exit = 0
    watch_tight = 0
    slow = 0

    for row in rows:
        runtime_status = str(row.get("runtime_execution_status") or row.get("execution_status") or "").lower()
        trade_plan = row.get("trade_plan") if isinstance(row.get("trade_plan"), dict) else {}
        trade_setup = str(row.get("trade_setup") or trade_plan.get("trade_setup") or "none")
        watch_level = str(row.get("watch_level") or "").upper()
        ready = bool(row.get("preflight_ready"))
        explicit_actionable = row.get("actionable")
        actionable_now = bool(explicit_actionable) if isinstance(explicit_actionable, bool) else bool(ready and runtime_status == "now")

        status_counts[runtime_status or "unknown"] += 1
        setup_counts[trade_setup or "none"] += 1
        if runtime_status == "now":
            runtime_now += 1
        if ready:
            preflight_ready += 1
        if actionable_now:
            actionable += 1
        if watch_level == "WATCH_EXIT":
            watch_exit += 1
        elif watch_level == "WATCH_TIGHT":
            watch_tight += 1
        elif watch_level == "SLOW":
            slow += 1

        raw_blockers = row.get("preflight_blockers")
        if isinstance(raw_blockers, list):
            for blocker in _normalize_reasons([str(item) for item in raw_blockers]):
                preflight_blockers[blocker] += 1

    return {
        "total": total,
        "runtime_now": runtime_now,
        "preflight_ready": preflight_ready,
        "actionable": actionable,
        "watch_exit": watch_exit,
        "watch_tight": watch_tight,
        "slow": slow,
        "status_counts": dict(status_counts),
        "setup_counts": dict(setup_counts),
        "top_preflight_blockers": dict(preflight_blockers.most_common(8)),
    }


def _endpoint(method: str, path: str, label: str, http_request: HttpRequest, timeout: float) -> EndpointCheck:
    try:
        payload = http_request(method, path, timeout)
        data = _unwrap_data(payload)
        ok_value = payload.get("ok")
        ok = ok_value is not False
        summary = _endpoint_summary(label, data, ok)
        return EndpointCheck(label, ok, summary, data)
    except Exception as error:  # noqa: BLE001 - endpoint check should continue and summarize all failures.
        return EndpointCheck(label, False, str(error), {})


def _endpoint_summary(label: str, data: dict[str, Any], ok: bool) -> str:
    if not ok:
        return "응답 ok=false"
    if label == "health":
        return f"ok={data.get('ok', True)} snapshot_items={data.get('snapshot_items', '--')} stale={data.get('snapshot_is_stale', '--')}"
    if label == "account_prepare":
        connected = data.get("connected", data.get("prepare_completed", "--"))
        next_step = data.get("next_step") or data.get("last_error") or ""
        return f"connected/prepared={connected}" + (f" next={next_step}" if next_step else "")
    if label == "account_auth_status":
        return f"connected={data.get('connected', '--')} server={data.get('server_mode', '--')} auth={data.get('auth_status', '--')}"
    if label == "autotrade_state":
        return (
            f"mode={data.get('mode', '--')} engine={data.get('engine_state', '--')} "
            f"start={data.get('start_available', '--')} live={data.get('live_trading_available', '--')}"
        )
    return "응답 정상"


def _normalize_reasons(reasons: list[str]) -> list[str]:
    normalized: list[str] = []
    for reason in reasons:
        for part in str(reason).replace("\n", ";").split(";"):
            cleaned = part.strip()
            if cleaned:
                normalized.append(cleaned)
    return list(dict.fromkeys(normalized))


def _scan_refresh_diagnostics_summary(state: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(state, dict):
        return {}

    result = state.get("last_start_scan_refresh_result")
    progress = state.get("last_start_scan_refresh_progress")
    scan_result = result.get("scan_result") if isinstance(result, dict) else None
    diagnostic_sources = [result, scan_result, progress]
    diagnostics: dict[str, Any] = {}
    for source in diagnostic_sources:
        if isinstance(source, dict) and isinstance(source.get("scan_diagnostics"), dict):
            diagnostics = dict(source.get("scan_diagnostics") or {})
            break

    summary = dict(diagnostics)
    summary["last_start_scan_refresh_status"] = state.get("last_start_scan_refresh_status")
    if isinstance(result, dict):
        summary["last_start_scan_refresh_reason"] = result.get("reason")
        summary["last_start_scan_refresh_error"] = result.get("error")
    if isinstance(progress, dict):
        summary["last_start_scan_refresh_updated_at"] = progress.get("updated_at")
        if "done" in progress:
            summary["last_start_scan_refresh_done"] = progress.get("done")
        if "total" in progress:
            summary["last_start_scan_refresh_total"] = progress.get("total")
    return summary


def _is_provider_overload_text(value: Any) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return False
    markers = (
        "provider overload",
        "gateway_request_queue_full",
        "request queue is full",
        "timed out",
        "timeout",
        "too many requests",
    )
    return any(marker in text for marker in markers)


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _expected_workspace_signature_metadata(project_root: Path = PROJECT_ROOT) -> dict[str, str | None]:
    api_entry = project_root / "api_server.py"
    platform_api_entry = project_root / "platform" / "api" / "api_server.py"
    web_shell_service_entry = project_root / "platform" / "api" / "web_shell_service.py"
    signature_version = None
    try:
        content = api_entry.read_text(encoding="utf-8")
    except OSError:
        content = ""
    match = re.search(r'_SIGNATURE_VERSION\s*=\s*"([^"]+)"', content)
    if match:
        signature_version = match.group(1).strip() or None
    return {
        "signature_version": signature_version,
        "wrapper_sha256": _sha256_file(api_entry),
        "platform_api_sha256": _sha256_file(platform_api_entry),
        "web_shell_service_sha256": _sha256_file(web_shell_service_entry),
    }


def _startup_launcher_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "KIWOM_Auto_Prepare_Forever.cmd"
    return Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "KIWOM_Auto_Prepare_Forever.cmd"


def _run_registry_bootstrap_command() -> str | None:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            value, _value_type = winreg.QueryValueEx(key, "KIWOMAutoPrepareForever")
    except OSError:
        return None
    text = str(value or "").strip()
    return text or None


def _owner_loop_process_snapshot(project_root: Path) -> dict[str, Any]:
    try:
        if project_root.resolve() != PROJECT_ROOT.resolve():
            return {
                "process_count": None,
                "newest_process_id": None,
                "newest_process_started_at": None,
                "script_last_modified_at": None,
                "running_process_is_stale": None,
            }
    except OSError:
        return {
            "process_count": None,
            "newest_process_id": None,
            "newest_process_started_at": None,
            "script_last_modified_at": None,
            "running_process_is_stale": None,
        }

    script_path = project_root / "scripts" / "run_kiwoom_auto_prepare_forever.ps1"
    script_last_modified_at = None
    try:
        script_last_modified_at = datetime.fromtimestamp(script_path.stat().st_mtime)
    except OSError:
        script_last_modified_at = None

    command = (
        "Get-CimInstance Win32_Process | "
        "Where-Object { ($_.Name -match 'powershell') -and ($_.CommandLine -match 'run_kiwoom_auto_prepare_forever\\.ps1') } | "
        "Select-Object ProcessId, CreationDate | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            cwd=str(project_root),
        )
    except (OSError, subprocess.SubprocessError):
        return {
            "process_count": None,
            "newest_process_id": None,
            "newest_process_started_at": None,
            "script_last_modified_at": script_last_modified_at.isoformat() if script_last_modified_at else None,
            "running_process_is_stale": None,
        }

    if result.returncode != 0 or not result.stdout.strip():
        return {
            "process_count": 0,
            "newest_process_id": None,
            "newest_process_started_at": None,
            "script_last_modified_at": script_last_modified_at.isoformat() if script_last_modified_at else None,
            "running_process_is_stale": None,
        }

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        payload = []
    rows = payload if isinstance(payload, list) else ([payload] if isinstance(payload, dict) else [])

    newest_pid = None
    newest_started_at = None
    for row in rows:
        if not isinstance(row, dict):
            continue
        created_raw = row.get("CreationDate")
        created_at = None
        if isinstance(created_raw, str) and created_raw.startswith("/Date(") and created_raw.endswith(")/"):
            try:
                millis = int(created_raw[6:-2])
                created_at = datetime.fromtimestamp(millis / 1000.0)
            except ValueError:
                created_at = None
        if created_at is not None and (newest_started_at is None or created_at > newest_started_at):
            newest_started_at = created_at
            newest_pid = row.get("ProcessId")

    running_process_is_stale = None
    if newest_started_at is not None and script_last_modified_at is not None:
        running_process_is_stale = newest_started_at < script_last_modified_at

    return {
        "process_count": len(rows),
        "newest_process_id": newest_pid,
        "newest_process_started_at": newest_started_at.isoformat() if newest_started_at else None,
        "script_last_modified_at": script_last_modified_at.isoformat() if script_last_modified_at else None,
        "running_process_is_stale": running_process_is_stale,
    }


def _scheduled_task_snapshot(task_name: str) -> dict[str, Any]:
    command = [
        "powershell.exe",
        "-NoProfile",
        "-Command",
        (
            f"$task = Get-ScheduledTask -TaskName '{task_name}' -ErrorAction SilentlyContinue; "
            "if ($null -eq $task) { "
            "  [pscustomobject]@{ exists = $false; state = $null } | ConvertTo-Json -Compress; "
            "} else { "
            "  [pscustomobject]@{ exists = $true; state = [string]$task.State } | ConvertTo-Json -Compress; "
            "}"
        ),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except OSError:
        return {"exists": None, "state": None, "probe_ok": False}
    raw = (result.stdout or "").strip()
    if result.returncode != 0 or not raw:
        return {"exists": None, "state": None, "probe_ok": False}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {"exists": None, "state": None, "probe_ok": False}
    if not isinstance(payload, dict):
        return {"exists": None, "state": None, "probe_ok": False}
    return {
        "exists": payload.get("exists"),
        "state": payload.get("state"),
        "probe_ok": True,
    }


def _morning_autostart_evidence_snapshot(project_root: Path, current: datetime) -> dict[str, Any]:
    log_path = project_root / "cache" / "debug" / "morning_autostart.jsonl"
    if not log_path.exists():
        return {
            "log_path": str(log_path),
            "log_exists": False,
            "auto_arm_done_count": 0,
            "watchdog_engine_started_count": 0,
            "watchdog_safe_start_ok_count": 0,
            "last_event_ts": None,
        }

    auto_arm_done_count = 0
    watchdog_engine_started_count = 0
    watchdog_safe_start_ok_count = 0
    last_event_ts = None
    date_prefix = current.date().isoformat()
    window_start = current.replace(hour=8, minute=35, second=0, microsecond=0)
    window_end = current.replace(hour=10, minute=0, second=0, microsecond=0)

    try:
        for raw_line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            ts = str(payload.get("ts") or "")
            if ts and not ts.startswith(date_prefix):
                continue
            parsed_ts = _parse_iso_datetime(ts)
            if parsed_ts is not None:
                if parsed_ts.tzinfo is not None:
                    compare_window_start = window_start.replace(tzinfo=parsed_ts.tzinfo)
                    compare_window_end = window_end.replace(tzinfo=parsed_ts.tzinfo)
                else:
                    compare_window_start = window_start
                    compare_window_end = window_end
                if parsed_ts < compare_window_start or parsed_ts > compare_window_end:
                    continue
            event = str(payload.get("event") or "")
            details = payload.get("details")
            if ts:
                last_event_ts = ts
            if event == "conditional_real_start_auto_arm_done":
                auto_arm_done_count += 1
            elif event == "watchdog_engine_started":
                watchdog_engine_started_count += 1
            elif event == "watchdog_safe_start_result" and isinstance(details, dict) and int(details.get("exit_code", -1)) == 0:
                watchdog_safe_start_ok_count += 1
    except OSError:
        return {
            "log_path": str(log_path),
            "log_exists": True,
            "auto_arm_done_count": 0,
            "watchdog_engine_started_count": 0,
            "watchdog_safe_start_ok_count": 0,
            "last_event_ts": None,
        }

    return {
        "log_path": str(log_path),
        "log_exists": True,
        "auto_arm_done_count": auto_arm_done_count,
        "watchdog_engine_started_count": watchdog_engine_started_count,
        "watchdog_safe_start_ok_count": watchdog_safe_start_ok_count,
        "last_event_ts": last_event_ts,
    }


def inspect_automation_harness(*, project_root: Path = PROJECT_ROOT, now: datetime | None = None) -> tuple[dict[str, Any], list[str], list[str]]:
    current = now or datetime.now()
    blockers: list[str] = []
    warnings: list[str] = []
    startup_path = _startup_launcher_path()
    loop_log_path = project_root / "tmp" / f"run_kiwoom_auto_prepare_forever_{current.strftime('%Y-%m-%d')}.log"
    pause_marker_path = project_root / "tmp" / "auto_prepare.paused"
    watchdog_marker_path = project_root / "tmp" / f"opening_schedule_state_{current.strftime('%Y-%m-%d')}_real_autostart_watchdog_0915.marker"
    prelive_marker_path = project_root / "tmp" / f"opening_schedule_state_{current.strftime('%Y-%m-%d')}_pre_live_full_verification_0919.marker"
    longterm_open_marker_path = project_root / "tmp" / f"opening_schedule_state_{current.strftime('%Y-%m-%d')}_longterm_next_session_orders_0901.marker"
    longterm_close_marker_path = project_root / "tmp" / f"opening_schedule_state_{current.strftime('%Y-%m-%d')}_longterm_close_refresh_1805.marker"
    longterm_close_script = project_root / "scripts" / "run_longterm_close_refresh.py"
    longterm_close_wrapper = project_root / "scripts" / "run_longterm_close_refresh.ps1"
    longterm_ensure_script = project_root / "scripts" / "ensure_longterm_engine.py"
    longterm_ensure_wrapper = project_root / "scripts" / "ensure_longterm_engine.ps1"
    longterm_open_script = project_root / "scripts" / "run_longterm_next_session_orders.py"
    longterm_open_wrapper = project_root / "scripts" / "run_longterm_next_session_orders.ps1"
    longterm_issue_wrapper = project_root / "scripts" / "run_longterm_issue_weekly_sync.ps1"
    owner_loop_process = _owner_loop_process_snapshot(project_root)
    owner_loop_started_at = _parse_iso_datetime(str(owner_loop_process.get("newest_process_started_at") or ""))
    elevated_task = _scheduled_task_snapshot("KIWOM Auto Prepare Elevated")
    autostart_evidence = _morning_autostart_evidence_snapshot(project_root, current)
    run_registry_command = None
    try:
        if project_root.resolve() == PROJECT_ROOT.resolve():
            run_registry_command = _run_registry_bootstrap_command()
    except OSError:
        run_registry_command = None

    startup_exists = startup_path.exists()
    startup_bootstrap_ok = False
    if startup_exists:
        try:
            startup_content = startup_path.read_text(encoding="ascii", errors="replace")
            startup_bootstrap_ok = "start_kiwoom_auto_prepare_session.ps1" in startup_content
        except OSError:
            startup_bootstrap_ok = False
    else:
        blockers.append(f"Startup launcher is missing: {startup_path}")
    if startup_exists and not startup_bootstrap_ok:
        blockers.append("Startup launcher does not point to start_kiwoom_auto_prepare_session.ps1.")
    run_registry_bootstrap_ok = "start_kiwoom_auto_prepare_session.ps1" in str(run_registry_command or "")
    pause_marker_exists = pause_marker_path.exists()
    if pause_marker_exists:
        blockers.append(f"Auto-prepare is paused by marker: {pause_marker_path}")

    loop_log_exists = loop_log_path.exists()
    loop_log_age_minutes = None
    loop_log_recent = False
    if loop_log_exists:
        try:
            loop_log_age_minutes = max(0.0, (current - datetime.fromtimestamp(loop_log_path.stat().st_mtime)).total_seconds() / 60.0)
            loop_log_recent = loop_log_age_minutes <= 20.0
        except OSError:
            loop_log_age_minutes = None
    else:
        blockers.append(f"Owner loop log is missing for today: {loop_log_path}")
    if loop_log_exists and not loop_log_recent:
        blockers.append(
            "Owner loop log is stale; unattended auto-prepare may not be running: "
            f"age_minutes={round(loop_log_age_minutes or 0.0, 3)}"
        )
    process_count = owner_loop_process.get("process_count")
    if process_count == 0 and loop_log_recent:
        blockers.append("Owner loop process is not running even though the log is recent.")
    if isinstance(process_count, int) and process_count > 1:
        blockers.append(f"Multiple owner loop processes are running: count={process_count}")
    if owner_loop_process.get("running_process_is_stale"):
        warnings.append(
            "The running owner loop process predates the current run_kiwoom_auto_prepare_forever.ps1 file; "
            "restart the loop before the next session to pick up the latest harness fixes."
        )
    if elevated_task.get("probe_ok") and elevated_task.get("exists") is False:
        if startup_bootstrap_ok and run_registry_bootstrap_ok:
            fallback_text = "autostart currently depends on login fallbacks (Startup folder + HKCU Run)."
        elif startup_bootstrap_ok:
            fallback_text = "autostart currently depends on the Startup-folder fallback launcher only."
        elif run_registry_bootstrap_ok:
            fallback_text = "autostart currently depends on the HKCU Run fallback launcher only."
        else:
            fallback_text = "no verified login fallback launcher is configured."
        warnings.append(
            "The elevated logon task 'KIWOM Auto Prepare Elevated' is missing; "
            f"{fallback_text}"
        )

    longterm_scripts_ready = all(
        path.exists()
        for path in (
            longterm_close_script,
            longterm_close_wrapper,
            longterm_ensure_script,
            longterm_ensure_wrapper,
            longterm_open_script,
            longterm_open_wrapper,
            longterm_issue_wrapper,
        )
    )
    if not longterm_scripts_ready:
        blockers.append("Long-term engine harness scripts are missing.")

    longterm_output_path = project_root / "output" / "longterm_close_refresh_latest.json"
    longterm_output_exists = longterm_output_path.exists()
    if not longterm_output_exists:
        warnings.append("Long-term close refresh artifact has not been produced yet.")
    longterm_open_output_path = project_root / "output" / "longterm_next_session_orders_latest.json"
    longterm_open_output_exists = longterm_open_output_path.exists()

    prelive_output_path = project_root / "output" / "pre_live_full_verification_latest.json"
    prelive_output_exists = prelive_output_path.exists()
    watchdog_marker_exists = watchdog_marker_path.exists()
    prelive_marker_exists = prelive_marker_path.exists()
    watchdog_window_end = current.replace(hour=9, minute=45, second=0, microsecond=0)
    prelive_window_end = current.replace(hour=9, minute=40, second=0, microsecond=0)
    longterm_open_window_end = current.replace(hour=9, minute=10, second=0, microsecond=0)
    longterm_window_end = current.replace(hour=18, minute=35, second=0, microsecond=0)
    owner_loop_started_after_watchdog_window = owner_loop_started_at is not None and owner_loop_started_at > watchdog_window_end
    owner_loop_started_after_prelive_window = owner_loop_started_at is not None and owner_loop_started_at > prelive_window_end
    owner_loop_started_after_longterm_open_window = owner_loop_started_at is not None and owner_loop_started_at > longterm_open_window_end
    owner_loop_started_after_longterm_window = owner_loop_started_at is not None and owner_loop_started_at > longterm_window_end
    if current.weekday() < 5 and current >= current.replace(hour=9, minute=25, second=0, microsecond=0):
        if not watchdog_marker_exists:
            if owner_loop_started_after_watchdog_window:
                warnings.append(
                    "Today's 09:15 real autostart watchdog marker is missing because the current owner loop "
                    f"started after the watchdog window: started_at={owner_loop_process.get('newest_process_started_at')}."
                )
            else:
                warnings.append("Today's 09:15 real autostart watchdog marker is missing.")
        if not prelive_marker_exists:
            if owner_loop_started_after_prelive_window:
                warnings.append(
                    "Today's 09:19 pre-live full verification marker is missing because the current owner loop "
                    f"started after the pre-live window: started_at={owner_loop_process.get('newest_process_started_at')}."
                )
            else:
                warnings.append("Today's 09:19 pre-live full verification marker is missing.")
        if not prelive_output_exists:
            warnings.append("Today's pre-live full verification artifact has not been produced yet.")
        if prelive_output_exists and not prelive_marker_exists:
            if owner_loop_started_after_prelive_window:
                warnings.append(
                    "Today's pre-live verification artifact exists without a 09:19 opening-chain marker because "
                    "the current owner loop started after the morning window; the visible bundle was produced "
                    "manually or by an earlier loop."
                )
            else:
                warnings.append(
                    "Today's pre-live verification artifact exists without a 09:19 opening-chain marker; "
                    "the latest bundle may have been produced manually."
                )

    longterm_open_marker_exists = longterm_open_marker_path.exists()
    if (
        current.weekday() < 5
        and current >= longterm_open_window_end
        and longterm_open_output_exists
        and not longterm_open_marker_exists
    ):
        if owner_loop_started_after_longterm_open_window:
            warnings.append(
                "Today's long-term next-session order marker is missing because the current owner loop "
                f"started after the 09:01 order window: started_at={owner_loop_process.get('newest_process_started_at')}."
            )
        else:
            warnings.append(
                "Today's long-term next-session order marker is missing; "
                "the latest order artifact may have been produced manually or the loop may have missed the dispatch window."
            )

    longterm_close_marker_exists = longterm_close_marker_path.exists()
    if (
        current.weekday() < 5
        and current >= longterm_window_end
        and longterm_output_exists
        and not longterm_close_marker_exists
    ):
        if owner_loop_started_after_longterm_window:
            warnings.append(
                "Today's long-term close refresh owner-loop marker is missing because the current owner loop "
                f"started after the 18:05 close-refresh window: started_at={owner_loop_process.get('newest_process_started_at')}."
            )
        else:
            warnings.append(
                "Today's long-term close refresh owner-loop marker is missing; "
                "the latest artifact may have been produced manually or the loop may have missed the dispatch window."
            )

    return (
        {
            "startup_launcher_path": str(startup_path),
            "startup_launcher_exists": startup_exists,
            "startup_launcher_bootstrap_ok": startup_bootstrap_ok,
            "run_registry_bootstrap_exists": bool(run_registry_command),
            "run_registry_bootstrap_ok": run_registry_bootstrap_ok,
            "pause_marker_path": str(pause_marker_path),
            "pause_marker_exists": pause_marker_exists,
            "owner_loop_log_path": str(loop_log_path),
            "owner_loop_log_exists": loop_log_exists,
            "owner_loop_log_age_minutes": round(loop_log_age_minutes, 3) if loop_log_age_minutes is not None else None,
            "owner_loop_log_recent": loop_log_recent,
            "owner_loop_process_count": process_count,
            "owner_loop_process_id": owner_loop_process.get("newest_process_id"),
            "owner_loop_process_started_at": owner_loop_process.get("newest_process_started_at"),
            "owner_loop_script_last_modified_at": owner_loop_process.get("script_last_modified_at"),
            "owner_loop_process_is_stale": owner_loop_process.get("running_process_is_stale"),
            "elevated_task_probe_ok": elevated_task.get("probe_ok"),
            "elevated_task_exists": elevated_task.get("exists"),
            "elevated_task_state": elevated_task.get("state"),
            "owner_loop_started_after_watchdog_window": owner_loop_started_after_watchdog_window,
            "owner_loop_started_after_prelive_window": owner_loop_started_after_prelive_window,
            "owner_loop_started_after_longterm_open_window": owner_loop_started_after_longterm_open_window,
            "owner_loop_started_after_longterm_window": owner_loop_started_after_longterm_window,
            "morning_autostart_log_path": autostart_evidence.get("log_path"),
            "morning_autostart_log_exists": autostart_evidence.get("log_exists"),
            "morning_auto_arm_done_count": autostart_evidence.get("auto_arm_done_count"),
            "morning_watchdog_engine_started_count": autostart_evidence.get("watchdog_engine_started_count"),
            "morning_watchdog_safe_start_ok_count": autostart_evidence.get("watchdog_safe_start_ok_count"),
            "morning_autostart_last_event_ts": autostart_evidence.get("last_event_ts"),
            "watchdog_marker_path": str(watchdog_marker_path),
            "watchdog_marker_exists": watchdog_marker_exists,
            "prelive_marker_path": str(prelive_marker_path),
            "prelive_marker_exists": prelive_marker_exists,
            "longterm_next_session_orders_script_exists": longterm_open_script.exists(),
            "longterm_next_session_orders_wrapper_exists": longterm_open_wrapper.exists(),
            "longterm_close_refresh_script_exists": longterm_close_script.exists(),
            "longterm_close_refresh_wrapper_exists": longterm_close_wrapper.exists(),
            "longterm_ensure_script_exists": longterm_ensure_script.exists(),
            "longterm_ensure_wrapper_exists": longterm_ensure_wrapper.exists(),
            "longterm_issue_weekly_sync_wrapper_exists": longterm_issue_wrapper.exists(),
            "longterm_scripts_ready": longterm_scripts_ready,
            "prelive_output_path": str(prelive_output_path),
            "prelive_output_exists": prelive_output_exists,
            "longterm_next_session_orders_marker_path": str(longterm_open_marker_path),
            "longterm_next_session_orders_marker_exists": longterm_open_marker_exists,
            "longterm_next_session_orders_output_exists": longterm_open_output_exists,
            "longterm_close_refresh_marker_path": str(longterm_close_marker_path),
            "longterm_close_refresh_marker_exists": longterm_close_marker_exists,
            "longterm_close_refresh_output_exists": longterm_output_exists,
        },
        blockers,
        warnings,
    )


def build_report(
    *,
    base_url: str = DEFAULT_BASE_URL,
    cache_dir: Path | str = PROJECT_ROOT / "cache",
    timeout: float = DEFAULT_TIMEOUT,
    http_request: HttpRequest | None = None,
) -> TradeReadinessReport:
    cache_path = Path(cache_dir)
    base = base_url.rstrip("/")

    def default_http(method: str, path: str, request_timeout: float) -> dict[str, Any]:
        url = f"{base}{path}"
        body = b"{}" if method.upper() == "POST" else None
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(request, timeout=request_timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {error.code}: {raw[:300]}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(str(error.reason)) from error
        return json.loads(raw) if raw.strip() else {}

    fetch = http_request or default_http
    endpoint_checks = [
        _endpoint("GET", "/health", "health", fetch, timeout),
        _endpoint("POST", "/api/account/prepare", "account_prepare", fetch, timeout),
        _endpoint("GET", "/api/account/auth-status", "account_auth_status", fetch, timeout),
        _endpoint("GET", "/api/autotrade/state", "autotrade_state", fetch, timeout),
    ]
    checks_by_name = {check.name: check for check in endpoint_checks}

    blockers: list[str] = []
    warnings: list[str] = []
    for check in endpoint_checks:
        if not check.ok:
            blockers.append(f"{check.name} 실패: {check.summary}")

    health = checks_by_name["health"].data
    account = checks_by_name["account_auth_status"].data
    state = checks_by_name["autotrade_state"].data
    readiness = state.get("readiness") if isinstance(state.get("readiness"), dict) else {}

    if health and health.get("ok") is False:
        blockers.append("/health ok=false")
    if health and health.get("snapshot_is_stale") is True:
        blockers.append(f"스캔 스냅샷이 오래되었습니다: {health.get('snapshot_age_minutes', '--')}분")

    if account:
        if not account.get("connected"):
            blockers.append("키움/API 계좌 세션이 연결되어 있지 않습니다.")
        if account.get("server_mode") != "real":
            blockers.append(f"실서버 세션이 아닙니다: server_mode={account.get('server_mode') or '--'}")
        if account.get("auth_status") != "ready":
            blockers.append(f"계좌 인증 상태가 ready가 아닙니다: auth_status={account.get('auth_status') or '--'}")
        if not account.get("resolved_account_no"):
            blockers.append("확정된 실계좌 번호가 없습니다.")
        if not account.get("password_configured"):
            blockers.append("4자리 계좌 비밀번호가 적용되어 있지 않습니다.")

    if state:
        live_blockers = readiness.get("live_blockers") if isinstance(readiness.get("live_blockers"), list) else []
        for blocker in live_blockers:
            blockers.append(str(blocker))
        if state.get("real_scan_fresh") is False:
            blockers.append(state.get("real_scan_reason") or "실거래 후보 스캔 갱신이 필요합니다.")
        elif state.get("snapshot_refresh_due") is True:
            warnings.append("후보 캐시는 운영상 재구성 대상이지만, 실거래 freshness 기준은 통과했습니다.")
        if state.get("live_trading_available") is False:
            blockers.append(state.get("live_trading_reason") or "live_trading_available=false")
        if readiness and readiness.get("live_ready") is False and not live_blockers:
            blockers.append("readiness.live_ready=false")
        if int(state.get("working_live_orders_count") or state.get("live_open_orders_count") or 0) > 0:
            blockers.append("Live working orders remain. Cancel or reconcile them before premarket readiness.")
        engine_active = bool(state.get("is_engine_active")) or str(state.get("engine_state") or "").upper() == "RUNNING"
        if not engine_active and state.get("start_available") is False:
            blockers.append(state.get("start_reason") or "start_available=false")

    scan_refresh_diagnostics = _scan_refresh_diagnostics_summary(state if isinstance(state, dict) else {})
    overload_events = int(scan_refresh_diagnostics.get("provider_overload_events") or 0)
    overload_current_interval_ms = _to_float(scan_refresh_diagnostics.get("current_interval_ms"))
    overload_abort_reason = scan_refresh_diagnostics.get("abort_reason")
    overload_result_error = scan_refresh_diagnostics.get("last_start_scan_refresh_error")
    overload_failed = str(scan_refresh_diagnostics.get("last_start_scan_refresh_status") or "").lower() == "failed"
    overload_detected = any(
        _is_provider_overload_text(value)
        for value in (
            overload_abort_reason,
            overload_result_error,
            scan_refresh_diagnostics.get("last_provider_overload_error"),
        )
    ) or overload_events > 0
    if overload_failed and overload_detected:
        overload_reason = overload_abort_reason or overload_result_error or scan_refresh_diagnostics.get("last_provider_overload_error")
        blockers.append(
            "Latest start scan refresh failed due to provider overload/backpressure. "
            f"reason={overload_reason or '--'}"
        )
    elif overload_detected and overload_events > 0:
        interval_text = (
            f"{int(overload_current_interval_ms)}ms"
            if overload_current_interval_ms is not None
            else "--"
        )
        warnings.append(
            "Latest start scan refresh hit provider overload/backpressure "
            f"{overload_events} time(s), current_scan_interval={interval_text}."
        )

    try:
        signature_payload = fetch("GET", "/__workspace_signature", timeout)
        signature = _unwrap_data(signature_payload)
        if signature:
            expected_signature = _expected_workspace_signature_metadata(PROJECT_ROOT)
            if signature.get("owner") != "kiwoom-workspace-api":
                blockers.append("Running API workspace signature owner is unexpected.")
            expected_version = expected_signature.get("signature_version")
            if expected_version and str(signature.get("signature_version") or "") != expected_version:
                blockers.append(
                    "Running API signature version does not match local source: "
                    f"expected={expected_version} current={signature.get('signature_version') or '--'}"
                )
            wrapper_hash_mismatch = bool(
                expected_signature.get("wrapper_sha256")
                and str(signature.get("wrapper_sha256") or "") != expected_signature["wrapper_sha256"]
            )
            platform_hash_mismatch = bool(
                expected_signature.get("platform_api_sha256")
                and str(signature.get("platform_api_sha256") or "") != expected_signature["platform_api_sha256"]
            )
            web_shell_hash_mismatch = bool(
                expected_signature.get("web_shell_service_sha256")
                and str(signature.get("web_shell_service_sha256") or "") != expected_signature["web_shell_service_sha256"]
            )
            if wrapper_hash_mismatch or platform_hash_mismatch or web_shell_hash_mismatch:
                blockers.append("Running API runtime source hashes do not match the local workspace source.")
    except Exception:
        pass

    positions, position_error = _read_cache_rows(cache_path, "positions.json", "positions")
    if position_error:
        blockers.append(position_error)
    position_summary, position_blockers, position_warnings = inspect_positions(positions)
    blockers.extend(position_blockers)
    warnings.extend(position_warnings)

    operational_order_summary = (
        state.get("operational_order_summary")
        if isinstance(state.get("operational_order_summary"), dict)
        else None
    )
    if operational_order_summary is not None:
        order_summary = {
            "total": int(operational_order_summary.get("record_total") or 0),
            "real_total": int(operational_order_summary.get("broker_order_total") or 0),
            "filled": int(operational_order_summary.get("filled") or 0),
            "pending": int(operational_order_summary.get("pending") or 0),
            "rejected_or_failed": int(operational_order_summary.get("rejected_or_failed") or 0),
            "blocked_attempts": int(operational_order_summary.get("blocked_attempts") or 0),
        }
    else:
        orders, order_error = _read_cache_rows(cache_path, "orders.json", "orders")
        if order_error:
            warnings.append(order_error)
        order_summary, order_blockers, order_warnings = inspect_orders(orders)
        blockers.extend(order_blockers)
        warnings.extend(order_warnings)

    candidate_summary = summarize_candidates([])
    try:
        candidate_payload = fetch("GET", "/api/autotrade/candidates?limit=100", timeout)
        candidate_rows = _candidate_rows_from_payload(candidate_payload)
        candidate_summary = summarize_candidates(candidate_rows)
        if candidate_summary["total"] <= 0:
            warnings.append("No autotrade candidates were returned.")
        elif candidate_summary["runtime_now"] <= 0:
            warnings.append("No runtime-now autotrade candidates were returned.")
        elif candidate_summary["actionable"] <= 0:
            top_blockers = candidate_summary.get("top_preflight_blockers") or {}
            if top_blockers:
                top_text = ", ".join(f"{key}={value}" for key, value in list(top_blockers.items())[:3])
            else:
                top_text = "none"
            warnings.append(f"No actionable autotrade candidates right now. Top preflight blockers: {top_text}")
    except Exception as error:  # noqa: BLE001 - readiness scripts should report all endpoint failures.
        warnings.append(f"autotrade_candidates check failed: {error}")

    if http_request is None:
        harness_project_root = PROJECT_ROOT
        harness_summary, harness_blockers, harness_warnings = inspect_automation_harness(project_root=harness_project_root)
    else:
        harness_project_root = cache_path.parent if cache_path.name.lower() == "cache" else cache_path
        if (harness_project_root / "scripts").exists() or (harness_project_root / "tmp").exists():
            harness_summary, harness_blockers, harness_warnings = inspect_automation_harness(project_root=harness_project_root)
        else:
            harness_summary = {}
            harness_blockers = []
            harness_warnings = []
    if isinstance(harness_summary, dict):
        harness_summary = {
            **harness_summary,
            "last_scan_provider_overload_events": overload_events,
            "last_scan_current_interval_ms": int(overload_current_interval_ms) if overload_current_interval_ms is not None else None,
            "last_scan_abort_reason": overload_abort_reason,
            "last_scan_refresh_status": scan_refresh_diagnostics.get("last_start_scan_refresh_status"),
        }
    blockers.extend(harness_blockers)
    warnings.extend(harness_warnings)

    unique_blockers = _normalize_reasons(blockers)
    unique_warnings = _normalize_reasons(warnings)
    return TradeReadinessReport(
        trade_available=not unique_blockers,
        endpoint_checks=endpoint_checks,
        blockers=unique_blockers,
        warnings=unique_warnings,
        position_summary=position_summary,
        order_summary=order_summary,
        candidate_summary=candidate_summary,
        harness_summary=harness_summary,
    )


def render_report(report: TradeReadinessReport) -> str:
    lines = [
        f"Trade available: {'yes' if report.trade_available else 'no'}",
        "",
        "Endpoint checks:",
    ]
    for check in report.endpoint_checks:
        marker = "OK" if check.ok else "FAIL"
        lines.append(f"- {marker} {check.name}: {check.summary}")
    lines.extend(
        [
            "",
            "Cache checks:",
            f"- positions: total={report.position_summary['total']} open={report.position_summary['open']} missing_risk={report.position_summary['missing_risk']}",
            f"- today's broker orders: total={report.order_summary['real_total']} filled={report.order_summary['filled']} pending={report.order_summary['pending']} rejected_or_failed={report.order_summary['rejected_or_failed']} blocked_attempts={report.order_summary.get('blocked_attempts', 0)}",
            "",
            "Candidate checks:",
            (
                f"- candidates: total={report.candidate_summary.get('total', 0)} "
                f"runtime_now={report.candidate_summary.get('runtime_now', 0)} "
                f"preflight_ready={report.candidate_summary.get('preflight_ready', 0)} "
                f"actionable={report.candidate_summary.get('actionable', 0)} "
                f"watch_exit={report.candidate_summary.get('watch_exit', 0)} "
                f"watch_tight={report.candidate_summary.get('watch_tight', 0)}"
            ),
            "",
            "Harness checks:",
            (
                f"- startup launcher: present={report.harness_summary.get('startup_launcher_exists')} "
                f"bootstrap_ok={report.harness_summary.get('startup_launcher_bootstrap_ok')} "
                f"pause_marker={report.harness_summary.get('pause_marker_exists')}"
            ),
            (
                f"- login fallback registry: present={report.harness_summary.get('run_registry_bootstrap_exists')} "
                f"bootstrap_ok={report.harness_summary.get('run_registry_bootstrap_ok')}"
            ),
            (
                f"- owner loop: present={report.harness_summary.get('owner_loop_log_exists')} "
                f"recent={report.harness_summary.get('owner_loop_log_recent')} "
                f"age_minutes={report.harness_summary.get('owner_loop_log_age_minutes')}"
            ),
            (
                f"- owner loop process: count={report.harness_summary.get('owner_loop_process_count')} "
                f"stale={report.harness_summary.get('owner_loop_process_is_stale')}"
            ),
            (
                f"- morning markers: watchdog={report.harness_summary.get('watchdog_marker_exists')} "
                f"prelive={report.harness_summary.get('prelive_marker_exists')} "
                f"prelive_output={report.harness_summary.get('prelive_output_exists')}"
            ),
            (
                f"- recovery evidence: auto_arm_done={report.harness_summary.get('morning_auto_arm_done_count')} "
                f"watchdog_started={report.harness_summary.get('morning_watchdog_engine_started_count')} "
                f"safe_start_ok={report.harness_summary.get('morning_watchdog_safe_start_ok_count')}"
            ),
            (
                f"- scan pressure: overload_events={report.harness_summary.get('last_scan_provider_overload_events')} "
                f"interval_ms={report.harness_summary.get('last_scan_current_interval_ms')} "
                f"status={report.harness_summary.get('last_scan_refresh_status')}"
            ),
            (
                f"- long-term close refresh: scripts_ready={report.harness_summary.get('longterm_scripts_ready')} "
                f"artifact_exists={report.harness_summary.get('longterm_close_refresh_output_exists')}"
            ),
            "",
            "Blockers:" if report.blockers else "Blockers: none",
        ]
    )
    lines.extend([f"- {item}" for item in report.blockers])
    lines.append("")
    lines.append("Warnings:" if report.warnings else "Warnings: none")
    lines.extend([f"- {item}" for item in report.warnings])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate real-trade readiness from endpoint and cache evidence.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"API base URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--cache-dir", default=str(PROJECT_ROOT / "cache"), help="cache directory path")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="HTTP timeout seconds")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args(argv)

    report = build_report(base_url=args.base_url, cache_dir=Path(args.cache_dir), timeout=args.timeout)
    if args.json:
        print(
            json.dumps(
                {
                    "trade_available": report.trade_available,
                    "endpoint_checks": [check.__dict__ for check in report.endpoint_checks],
                    "blockers": report.blockers,
                    "warnings": report.warnings,
                    "position_summary": report.position_summary,
                    "order_summary": report.order_summary,
                    "candidate_summary": report.candidate_summary,
                    "harness_summary": report.harness_summary,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(render_report(report))
    return 0 if report.trade_available else 2


if __name__ == "__main__":
    raise SystemExit(main())
