"""Audit the deployed Linux KSTOCK runtime without changing broker state.

The report intentionally excludes credentials, account numbers, positions,
orders, and candidate details.  It combines scheduler, pipeline, public-site,
and private autotrade readiness evidence into one operator-safe artifact.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import time as wall_clock
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


KST = timezone(timedelta(hours=9))
SCHEDULER_HEARTBEAT_MAX_AGE_MINUTES = 3.0
_KNOWN_AUTOTRADE_ENGINE_STATES = {
    "INIT_DATA_LOADING",
    "ACCOUNT_SYNCING",
    "BUILDING_SNAPSHOT",
    "PRICE_WARMUP",
    "READY",
    "RUNNING",
    "STARTING",
    "STOPPED",
    "PAUSED",
    "ERROR",
}
_ACTIVE_AUTOTRADE_ENGINE_STATES = {
    "INIT_DATA_LOADING",
    "ACCOUNT_SYNCING",
    "BUILDING_SNAPSHOT",
    "PRICE_WARMUP",
    "READY",
    "RUNNING",
    "PAUSED",
}

_EXECUTION_CRITICAL_PREFIXES = (
    "common/",
    "config/",
    "domains/",
    "platform/api/",
    "platform/persistence/",
    "shared/",
    "storage/",
)
_EXECUTION_CRITICAL_FILES = {
    "Dockerfile",
    "compose.yaml",
    "kiwoom.rest.execution.env.example",
    "linux_autotrade.env.example",
    "scripts/run_linux_autotrade_scheduler.py",
    "scripts/run_linux_trading_scheduler.py",
    "scripts/run_longterm_close_refresh.py",
    "scripts/run_longterm_next_session_orders.py",
}


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _fetch_json(url: str, timeout: int = 15) -> Any:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "kstock-runtime-audit/1"})
    with urlopen(request, timeout=timeout) as response:
        if response.status < 200 or response.status >= 300:
            raise RuntimeError(f"HTTP {response.status}: {url}")
        return json.loads(response.read().decode("utf-8"))


def _unwrap(payload: Any) -> Any:
    if isinstance(payload, dict) and payload.get("ok") is True and "data" in payload:
        return payload.get("data")
    return payload


def _iso(value: Any) -> datetime | None:
    raw = str(value or "").strip().replace("Z", "+00:00")
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed.astimezone(KST)


def _age_hours(value: Any, now: datetime) -> float | None:
    parsed = _iso(value)
    if parsed is None:
        return None
    return round(max(0.0, (now.astimezone(KST) - parsed).total_seconds() / 3600.0), 2)


def _age_minutes(value: Any, now: datetime) -> float | None:
    parsed = _iso(value)
    if parsed is None:
        return None
    return round(max(0.0, (now.astimezone(KST) - parsed).total_seconds() / 60.0), 2)


def _scheduler_liveness(
    payload: Mapping[str, Any],
    *,
    now: datetime,
    expected_owner: str | None = None,
) -> dict[str, Any]:
    heartbeat_at = payload.get("heartbeat_at") or payload.get("now")
    heartbeat_age_minutes = _age_minutes(heartbeat_at, now)
    owner = str(payload.get("scheduler") or "").strip()
    owner_matches = expected_owner is None or owner == expected_owner
    status_running = payload.get("status") == "running" and payload.get("ok") is not False
    heartbeat_fresh = bool(
        heartbeat_age_minutes is not None
        and heartbeat_age_minutes <= SCHEDULER_HEARTBEAT_MAX_AGE_MINUTES
    )
    return {
        "owner": owner or None,
        "owner_matches": owner_matches,
        "status_running": status_running,
        "heartbeat_at": heartbeat_at,
        "heartbeat_age_minutes": heartbeat_age_minutes,
        "heartbeat_fresh": heartbeat_fresh,
        "running": bool(owner_matches and status_running and heartbeat_fresh),
    }


def _is_execution_critical_path(path: str) -> bool:
    return bool(
        path in _EXECUTION_CRITICAL_FILES
        or path.startswith(_EXECUTION_CRITICAL_PREFIXES)
    )


def _pipeline_summary(path: Path, now: datetime) -> dict[str, Any] | None:
    payload = _read_json(path)
    if payload is None:
        return None
    stages = payload.get("stages") if isinstance(payload.get("stages"), dict) else {}
    stage_results = {
        str(name): {
            "exit_code": item.get("exit_code"),
            "status": item.get("status"),
            "started_at": item.get("started_at"),
            "finished_at": item.get("finished_at"),
        }
        for name, item in stages.items()
        if isinstance(item, dict)
    }
    if path.name.startswith("real_kstock_harness."):
        event = path.name.removeprefix("real_kstock_harness.").removesuffix(".last.json")
    else:
        event = path.name.removeprefix("linux_pipeline_").removesuffix(".last.json")
    return {
        "event": event,
        "status": payload.get("status"),
        "ok": payload.get("ok"),
        "started_at": payload.get("started_at"),
        "finished_at": payload.get("finished_at"),
        "age_hours": _age_hours(payload.get("finished_at") or payload.get("started_at"), now),
        "current_stage": payload.get("current_stage"),
        "failed_stage": payload.get("failed_stage"),
        "error": payload.get("error"),
        "completed_stages": [name for name, item in stages.items() if isinstance(item, dict) and item.get("exit_code") == 0],
        "stage_results": stage_results,
    }


def _pipeline_status_paths(tmp_root: Path) -> list[Path]:
    paths = set(tmp_root.glob("linux_pipeline_*.last.json"))
    paths.update(tmp_root.glob("real_kstock_harness.*.last.json"))
    return sorted(
        path
        for path in paths
        if path.name != "real_kstock_harness.audit.last.json"
    )


def _safe_fetch(fetch: Callable[[str, int], Any], url: str, timeout: int) -> tuple[Any | None, str | None]:
    try:
        return _unwrap(fetch(url, timeout)), None
    except (HTTPError, URLError, OSError, RuntimeError, json.JSONDecodeError, ValueError) as exc:
        return None, str(exc)


# The public scan snapshot is a large static file behind a CDN. Right after a
# Pages upload its first read can exceed one short timeout; a single transient
# read must not roll back an otherwise verified deployment. Every attempt still
# has to return real rows, and exhausting them remains a critical finding.
_PUBLIC_SITE_FETCH_ATTEMPTS = ((30, 0.0), (45, 1.0), (60, 2.0))


def _fetch_public_site(
    fetch: Callable[[str, int], Any],
    url: str,
    *,
    sleep: Callable[[float], None] = wall_clock.sleep,
) -> tuple[Any | None, str | None, int]:
    error: str | None = None
    for attempt, (timeout, delay) in enumerate(_PUBLIC_SITE_FETCH_ATTEMPTS, start=1):
        if delay:
            sleep(delay)
        payload, error = _safe_fetch(fetch, url, timeout)
        if error is None and isinstance(payload, dict) and isinstance(payload.get("rows"), list) and payload["rows"]:
            return payload, None, attempt
        error = error or "public scan snapshot has no rows"
    return None, error, len(_PUBLIC_SITE_FETCH_ATTEMPTS)


def _same_kst_date(value: Any, now: datetime) -> bool:
    parsed = _iso(value)
    return parsed is not None and parsed.date() == now.astimezone(KST).date()


_DECISION_PRICE_LOOKBACK_DAYS = 5


def _positive_price(value: Any) -> float | None:
    try:
        number = abs(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _quote_freshness_report(project_root: Path, current: datetime) -> dict[str, Any]:
    """Summarize today's ka10001 quotes rejected as not today's traded price."""
    day = current.astimezone(KST).date().isoformat()
    rejected: dict[str, dict[str, Any]] = {}
    recovered: set[str] = set()
    for name in (f"{day}.jsonl", f"{day}.critical.jsonl"):
        path = project_root / "cache" / "runtime-events" / name
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if '"kiwoom_rest_quote"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
            code = str(payload.get("code") or "")[-6:]
            if record.get("event") == "stale_quote_rejected" and code:
                rejected.setdefault(code, {"status": payload.get("status"), "at": record.get("ts")})
            elif record.get("event") == "quote_recovered_after_stale" and code:
                recovered.add(code)
    return {
        "session_date": day,
        "rejected_count": len(rejected),
        "recovered_count": len(recovered & set(rejected)),
        "unrecovered_codes": sorted(code for code in rejected if code not in recovered)[:20],
    }


def _decision_price_range_findings(project_root: Path, current: datetime) -> list[dict[str, Any]]:
    """Orders whose decision price lies outside that session's traded high/low.

    A real traded price of the day cannot be outside the day's range, so such an
    order was decided on a stale quote. This is a review warning, never a gate;
    a session without a collected daily candle is skipped.
    """
    payload = _read_json(project_root / "cache" / "orders.json") or {}
    rows = payload.get("orders")
    rows = list(rows.values()) if isinstance(rows, dict) else list(rows or [])
    cutoff = (current - timedelta(days=_DECISION_PRICE_LOOKBACK_DAYS)).date()
    ranges: dict[str, dict[str, tuple[float, float]]] = {}
    findings: list[dict[str, Any]] = []
    for order in rows:
        if not isinstance(order, dict):
            continue
        action = str(order.get("action") or "").upper()
        price = _positive_price(order.get("price"))
        decided_at = _iso(order.get("ts"))
        code = str(order.get("code") or "").strip()[-6:]
        if action not in {"BUY", "SELL"} or price is None or decided_at is None or not code.isdigit():
            continue
        if decided_at.date() < cutoff:
            continue
        if code not in ranges:
            chart = _read_json(project_root / "public-web" / "public" / "data" / "stocks" / f"{code}-chart.json") or {}
            by_date: dict[str, tuple[float, float]] = {}
            for candle in chart.get("candles") or []:
                if not isinstance(candle, dict):
                    continue
                low, high = _positive_price(candle.get("low")), _positive_price(candle.get("high"))
                if low and high and high >= low:
                    by_date[str(candle.get("date") or "").replace("-", "")[:8]] = (low, high)
            ranges[code] = by_date
        session = ranges[code].get(decided_at.strftime("%Y%m%d"))
        if session is None:
            continue
        low, high = session
        if price < low or price > high:
            findings.append({
                "code": code, "action": action, "decided_at": decided_at.isoformat(timespec="seconds"),
                "price": price, "session_low": low, "session_high": high, "reason": order.get("reason"),
            })
    return findings[:20]


_READY_PROFILE_POLICY_STATUSES = {"ready", "fallback_ready"}


def _runtime_profile_parity(state: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    """Compare the persisted runtime profile identities of the trading API.

    A rollback or an interrupted apply can leave the active, consumer and
    expected profiles apart while every service stays healthy. The engine
    already withholds BUY consumers in that state, so the audit reports it
    instead of failing the deployment.
    """
    active = str(state.get("runtime_parameter_profile_fingerprint") or "").strip()
    consumer = str(state.get("runtime_parameter_consumer_profile_fingerprint") or "").strip()
    expected = ""
    session = str(state.get("premarket_expected_runtime_profile_session_date") or "").strip()
    if session == now.astimezone(KST).date().isoformat():
        expected = str(state.get("premarket_expected_runtime_profile_fingerprint") or "").strip()
    policy_status = str(state.get("premarket_parameter_policy_status") or "").strip()
    reasons: list[str] = []
    if active:
        if consumer != active:
            reasons.append("consumer_differs_from_active")
        if expected and expected != active:
            reasons.append("active_differs_from_expected")
        if policy_status and policy_status not in _READY_PROFILE_POLICY_STATUSES:
            reasons.append(f"policy_status_{policy_status}")
    return {
        "available": bool(active),
        "active": active[:16] or None,
        "consumer": consumer[:16] or None,
        "expected_today": expected[:16] or None,
        "policy_status": policy_status or None,
        "mismatch_reasons": reasons,
    }


def _strategy_runtime_phase(now: datetime) -> dict[str, Any]:
    current = now.astimezone(KST)
    clock = current.timetz().replace(tzinfo=None)
    market_day = current.weekday() < 5
    return {
        "market_day": market_day,
        "kst_time": clock.isoformat(timespec="seconds"),
        "execution_monitoring_required_now": bool(
            market_day and time(8, 40) <= clock <= time(15, 45)
        ),
        "candidate_weights_required_now": bool(
            market_day and time(8, 20) <= clock <= time(15, 20)
        ),
        "ctx_feed_required_now": bool(
            market_day and time(9, 0) <= clock <= time(15, 20)
        ),
    }


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _git_summary(project_root: Path) -> dict[str, Any]:
    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=project_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )

    head = run("rev-parse", "HEAD")
    if head.returncode != 0 or not head.stdout.strip():
        return {
            "available": False,
            "error": "unable to inspect deployed Git commit",
            "head_commit": None,
            "generated_public_data": [],
            "ignored_non_runtime": [],
            "site_or_operator_surface": [],
            "execution_critical": [],
            "other_source_changes": [],
        }
    # Runtime rollback can mount an index created by a separate checkout. Its
    # stat cache then reports false porcelain modifications against identical
    # image content, especially when the metadata mount is read-only. Derive
    # changed paths from content diffs plus an explicit untracked listing.
    unstaged = run("diff", "--name-only", "-z", "--no-renames", "--", ".")
    staged = run(
        "diff", "--cached", "--name-only", "-z", "--no-renames", "HEAD", "--", "."
    )
    untracked = run("ls-files", "--others", "--exclude-standard", "-z", "--", ".")
    if any(result.returncode != 0 for result in (unstaged, staged, untracked)):
        return {
            "available": False,
            "error": "unable to inspect deployed Git worktree",
            "head_commit": head.stdout.strip(),
            "generated_public_data": [],
            "ignored_non_runtime": [],
            "site_or_operator_surface": [],
            "execution_critical": [],
            "other_source_changes": [],
        }
    generated_public_data: list[str] = []
    ignored_non_runtime: list[str] = []
    site_or_operator_surface: list[str] = []
    execution_critical: list[str] = []
    other_source_changes: list[str] = []
    changed_paths = {
        record.strip().replace("\\", "/")
        for result in (unstaged, staged, untracked)
        for record in result.stdout.split("\0")
        if record.strip()
    }
    for path in sorted(changed_paths):
        if not path:
            continue
        if path.startswith("public-web/public/data/"):
            generated_public_data.append(path)
        elif path == "docs" or path.startswith("docs/") or path == ".workbench" or path.startswith(".workbench/"):
            ignored_non_runtime.append(path)
        elif path.startswith(
            (
                "public-web/",
                "ui-shared/",
                "KIWOMWEB/",
                "deployment/",
                "project-communication/",
            )
        ):
            site_or_operator_surface.append(path)
        elif _is_execution_critical_path(path):
            execution_critical.append(path)
        else:
            other_source_changes.append(path)
    return {
        "available": True,
        "error": None,
        "head_commit": head.stdout.strip(),
        "generated_public_data": sorted(generated_public_data),
        "ignored_non_runtime": sorted(ignored_non_runtime),
        "site_or_operator_surface": sorted(site_or_operator_surface),
        "execution_critical": sorted(execution_critical),
        "other_source_changes": sorted(other_source_changes),
    }


def _journal_summary(
    project_root: Path,
    environment: Mapping[str, str],
    now: datetime | None = None,
) -> dict[str, Any]:
    execution_mode = str(environment.get("KIWOOM_REST_TRADING_MODE") or "general").strip().lower()
    configured = (
        environment.get("KIWOOM_REST_PILOT_ORDER_JOURNAL_PATH")
        if execution_mode == "pilot"
        else environment.get("KIWOOM_REST_TRADING_ORDER_JOURNAL_PATH")
    )
    default_name = "rest_live_pilot_orders.sqlite3" if execution_mode == "pilot" else "rest_live_orders.sqlite3"
    path = Path(str(configured or project_root / "cache" / default_name))
    if not path.is_absolute():
        path = project_root / path
    if not path.is_file():
        return {
            "available": False,
            "exists": False,
            "intent_count": 0,
            "submitted_count": 0,
            "status_counts": {},
            "session_intent_count": 0,
            "session_submitted_count": 0,
            "session_status_counts": {},
            "session_counts_available": False,
            "error": "order intent journal is missing",
        }
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            rows = connection.execute(
                "SELECT status, COUNT(*) FROM rest_pilot_order_intents GROUP BY status"
            ).fetchall()
            columns = {
                str(row[1])
                for row in connection.execute("PRAGMA table_info(rest_pilot_order_intents)").fetchall()
            }
            session_rows: list[tuple[str, int]] = []
            if "updated_at" in columns:
                session_date = (now or datetime.now(KST)).astimezone(KST).date()
                session_counts: dict[str, int] = {}
                for status, updated_at in connection.execute(
                    "SELECT status, updated_at FROM rest_pilot_order_intents"
                ):
                    parsed = _iso(updated_at)
                    if parsed is None or parsed.date() != session_date:
                        continue
                    normalized_status = str(status or "UNKNOWN").upper()
                    session_counts[normalized_status] = session_counts.get(normalized_status, 0) + 1
                session_rows = list(session_counts.items())
        finally:
            connection.close()
    except (OSError, sqlite3.Error, ValueError):
        return {
            "available": False,
            "exists": True,
            "intent_count": 0,
            "submitted_count": 0,
            "status_counts": {},
            "session_intent_count": 0,
            "session_submitted_count": 0,
            "session_status_counts": {},
            "session_counts_available": False,
            "error": "order intent journal could not be read",
        }
    status_counts = {str(status or "UNKNOWN").upper(): int(count or 0) for status, count in rows}
    session_status_counts = {
        str(status or "UNKNOWN").upper(): int(count or 0)
        for status, count in session_rows
    }
    return {
        "available": True,
        "exists": True,
        "intent_count": sum(status_counts.values()),
        "submitted_count": int(status_counts.get("SUBMITTED", 0)),
        "status_counts": status_counts,
        "session_intent_count": sum(session_status_counts.values()),
        "session_submitted_count": int(session_status_counts.get("SUBMITTED", 0)),
        "session_status_counts": session_status_counts,
        "session_counts_available": "updated_at" in columns,
        "error": None,
    }


def _resolved_pause_path(project_root: Path, scheduler: Mapping[str, Any]) -> Path:
    raw = str(scheduler.get("pause_path") or "").strip()
    if not raw:
        return project_root / "tmp" / "linux_autotrade.paused"
    path = Path(raw)
    return path if path.is_absolute() else project_root / path


def _latest_public_deploy(
    pipelines: list[dict[str, Any]],
    *,
    now: datetime,
    max_age_hours: float,
) -> dict[str, Any]:
    for pipeline in pipelines:
        stages = pipeline.get("stage_results") if isinstance(pipeline.get("stage_results"), dict) else {}
        deploy = stages.get("public_deploy") if isinstance(stages, dict) else None
        if not isinstance(deploy, dict) or deploy.get("exit_code") != 0:
            continue
        deployed_at = deploy.get("finished_at") or pipeline.get("finished_at")
        age_hours = _age_hours(deployed_at, now)
        return {
            "proven": True,
            "event": pipeline.get("event"),
            "deployed_at": deployed_at,
            "age_hours": age_hours,
            "fresh": age_hours is not None and age_hours <= max_age_hours,
        }
    return {
        "proven": False,
        "event": None,
        "deployed_at": None,
        "age_hours": None,
        "fresh": False,
    }


def build_report(
    *,
    project_root: Path,
    public_api_base: str,
    trading_api_base: str,
    public_origin: str,
    max_public_age_hours: float,
    max_live_sync_age_minutes: float = 15.0,
    require_live_orders: bool = False,
    audit_scope: str = "all",
    fetch: Callable[[str, int], Any] = _fetch_json,
    now: datetime | None = None,
    environment: Mapping[str, str] | None = None,
    git_probe: Callable[[Path], dict[str, Any]] = _git_summary,
    journal_probe: Callable[[Path, Mapping[str, str], datetime], dict[str, Any]] = _journal_summary,
) -> tuple[int, dict[str, Any]]:
    if audit_scope not in {"all", "private"}:
        raise ValueError("audit_scope must be all or private")
    current = (now or datetime.now(KST)).astimezone(KST)
    strategy_runtime_phase = _strategy_runtime_phase(current)
    runtime_environment = dict(os.environ if environment is None else environment)
    tmp_root = project_root / "tmp"
    public_scheduler = _read_json(tmp_root / "linux_orchestrator.last.json") or {}
    trading_scheduler = _read_json(tmp_root / "linux_trading_orchestrator.last.json") or {}
    partitioned_research = (
        public_scheduler.get("last_partitioned_research")
        if isinstance(public_scheduler.get("last_partitioned_research"), dict)
        else _read_json(tmp_root / "partitioned_research.last.json") or None
    )
    public_scheduler_liveness = _scheduler_liveness(public_scheduler, now=current)
    trading_scheduler_liveness = _scheduler_liveness(
        trading_scheduler,
        now=current,
        expected_owner="linux_trading_scheduler",
    )
    pipelines = [
        summary
        for path in _pipeline_status_paths(tmp_root)
        if (summary := _pipeline_summary(path, current)) is not None
    ]
    pipelines.sort(key=lambda item: str(item.get("started_at") or ""), reverse=True)

    public_health, public_health_error = _safe_fetch(fetch, f"{public_api_base.rstrip('/')}/health", 15)
    trading_health, trading_health_error = _safe_fetch(fetch, f"{trading_api_base.rstrip('/')}/health", 15)
    strategy_state_raw, strategy_state_error = _safe_fetch(
        fetch,
        f"{trading_api_base.rstrip('/')}/api/strategy/health",
        3,
    )
    strategy_state = strategy_state_raw if isinstance(strategy_state_raw, dict) else {}
    strategy_state_source = "current_passive_strategy_health"
    strategy_health_error = strategy_state_error
    control_state_error = None
    if not str(strategy_state.get("engine_state") or "").strip():
        control_state_raw, control_state_error = _safe_fetch(
            fetch,
            f"{trading_api_base.rstrip('/')}/api/autotrade/control-state",
            5,
        )
        control_state = (
            control_state_raw if isinstance(control_state_raw, dict) else {}
        )
        if str(control_state.get("engine_state") or "").strip():
            strategy_state = control_state
            strategy_state_error = None
            strategy_state_source = "lightweight_autotrade_control_state"
        elif control_state_error:
            strategy_state_error = "; ".join(
                value
                for value in (strategy_state_error, control_state_error)
                if value
            ) or None
    persisted_autotrade = _read_json(project_root / "cache" / "autotrade_state.json") or {}
    if not str(strategy_state.get("engine_state") or "").strip():
        persisted_engine_state = str(
            persisted_autotrade.get("engine_state") or ""
        ).upper()
        persisted_cycle_age = _age_minutes(
            persisted_autotrade.get("last_cycle_at"), current
        )
        persisted_control_fresh = bool(
            trading_scheduler_liveness["running"]
            and str(persisted_autotrade.get("mode") or "").lower() == "real"
            and persisted_engine_state in _ACTIVE_AUTOTRADE_ENGINE_STATES
            and str(persisted_autotrade.get("last_cycle_status") or "").upper()
            == "OK"
            and persisted_cycle_age is not None
            and persisted_cycle_age <= 5.0
        )
        if persisted_control_fresh:
            strategy_state = dict(persisted_autotrade)
            strategy_state.update(
                {
                    "engine_state": persisted_engine_state,
                    "is_engine_active": True,
                    "cycle_stalled": False,
                    "context_brake_enabled": (
                        persisted_autotrade.get("context_brake_enabled") is not False
                    ),
                }
            )
            strategy_state_error = None
            strategy_state_source = "fresh_persisted_autotrade_state"
    autotrade = dict(persisted_autotrade)
    autotrade.update(strategy_state)
    gateway_raw, gateway_error = _safe_fetch(
        fetch,
        f"{trading_api_base.rstrip('/')}/api/gateway/status",
        15,
    )
    gateway = gateway_raw if isinstance(gateway_raw, dict) else {}
    current_candidate_snapshot = (
        strategy_state.get("candidate_snapshot")
        if isinstance(strategy_state.get("candidate_snapshot"), dict)
        else {}
    )
    if current_candidate_snapshot:
        autotrade["candidate_snapshot_scanned_at"] = current_candidate_snapshot.get("scanned_at")
        autotrade["snapshot_scanned_at"] = current_candidate_snapshot.get("scanned_at")
        if current_candidate_snapshot.get("source_kind"):
            autotrade["snapshot_source_kind"] = current_candidate_snapshot.get("source_kind")
    for target, source in (
        ("last_live_sync_at", "last_live_sync_at"),
        ("live_positions_count", "live_positions_count"),
        ("live_open_orders_count", "live_open_orders_count"),
    ):
        if source in gateway:
            autotrade[target] = gateway.get(source)
    longterm_state = _read_json(project_root / "cache" / "longterm_engine_state.json") or {}
    longterm_error = None if longterm_state else "persisted long-term engine state is missing or invalid"

    public_scan, public_scan_error, public_scan_attempts = _fetch_public_site(
        fetch, f"{public_origin.rstrip('/')}/data/scan-snapshot.json"
    )
    public_scan = public_scan if isinstance(public_scan, dict) else {}
    public_rows = public_scan.get("rows") if isinstance(public_scan.get("rows"), list) else []
    public_snapshot_meta = public_scan.get("snapshot") if isinstance(public_scan.get("snapshot"), dict) else {}
    public_scanned_at = (
        public_scan.get("scanned_at")
        or public_scan.get("snapshot_scanned_at")
        or public_snapshot_meta.get("scanned_at")
        or public_snapshot_meta.get("snapshot_updated_at")
    )
    public_age_hours = _age_hours(public_scanned_at, current)

    manifest = _read_json(project_root / "public-web" / "public" / "data" / "manifest.json") or {}
    active_event = str(public_scheduler.get("active_event") or "").strip()
    latest_pipeline = pipelines[0] if pipelines else None
    # Cache-only publication never collects data. Its target/auth failure must
    # remain visible without masking the latest actual collection receipt or
    # forcing a rollback of otherwise verified private services.
    latest_collection = next(
        (pipeline for pipeline in pipelines if pipeline.get("event") != "deploy_cached"), None
    )
    latest_cache_publication = next(
        (pipeline for pipeline in pipelines if pipeline.get("event") == "deploy_cached"), None
    )
    pipeline_running = bool(latest_collection and latest_collection.get("status") == "running")
    pipeline_ok = bool(latest_collection and latest_collection.get("ok") is True and latest_collection.get("status") in {"ok", "dry_run"})
    recovery_active = bool(active_event and public_scheduler.get("active_pipeline_started_at"))

    public_api_ok = isinstance(public_health, dict) and public_health.get("ok") is not False
    trading_api_ok = isinstance(trading_health, dict) and trading_health.get("ok") is not False
    site_ok = public_scan_error is None and len(public_rows) > 0
    site_fresh = bool(public_age_hours is not None and public_age_hours <= max_public_age_hours)
    public_deploy = _latest_public_deploy(
        pipelines,
        now=current,
        max_age_hours=max_public_age_hours,
    )

    critical_failures: list[str] = []
    warnings: list[str] = []
    public_lane_findings: list[str] = []
    if latest_cache_publication and latest_cache_publication.get("status") == "failed":
        warnings.append("cache_publication_failed")
    if not public_scheduler_liveness["status_running"]:
        public_lane_findings.append("scheduler_not_running")
    elif not public_scheduler_liveness["heartbeat_fresh"]:
        public_lane_findings.append("scheduler_heartbeat_stale")
    if not trading_scheduler_liveness["owner_matches"]:
        critical_failures.append("trading_scheduler_owner_invalid")
    if not trading_scheduler_liveness["status_running"]:
        critical_failures.append("trading_scheduler_not_running")
    elif not trading_scheduler_liveness["heartbeat_fresh"]:
        critical_failures.append("trading_scheduler_heartbeat_stale")
    if not public_api_ok:
        public_lane_findings.append("public_api_unhealthy")
    if not (pipeline_ok or pipeline_running or recovery_active):
        public_lane_findings.append("pipeline_not_healthy_or_recovering")
    if not site_ok:
        public_lane_findings.append("public_site_snapshot_unavailable")
    elif not site_fresh:
        warnings.append("public_site_snapshot_stale")
    if audit_scope == "all":
        critical_failures.extend(public_lane_findings)
    else:
        warnings.extend(public_lane_findings)
    if not public_deploy["proven"]:
        warnings.append("public_deploy_not_proven")
    elif not public_deploy["fresh"]:
        warnings.append("public_deploy_stale")
    autotrade_state_available = bool(
        strategy_state_error is None
        and strategy_state
        and str(strategy_state.get("engine_state") or "").strip()
    )
    if not autotrade_state_available:
        critical_failures.append("autotrade_state_unavailable")
    account_resolved = bool(
        gateway.get("account_resolved") is True
        or str(gateway.get("resolved_account_no") or "").strip()
    )
    account_snapshot_ready = bool(gateway.get("financial_snapshot_ready"))
    account_auth_ready = bool(
        gateway
        and gateway.get("connected") is True
        and account_resolved
        and account_snapshot_ready
        and not (
            gateway.get("last_gateway_error")
            or gateway.get("last_error")
            or gateway.get("error")
        )
    )
    if not gateway:
        critical_failures.append("account_auth_state_unavailable")
    elif not account_auth_ready:
        critical_failures.append("account_auth_not_ready")
    trading_api_runtime_ok = bool(
        trading_api_ok
        or (
            autotrade_state_available
            and gateway_error is None
            and gateway
        )
    )
    if not trading_api_runtime_ok:
        critical_failures.append("trading_api_unhealthy")
    broker_error = (
        gateway.get("last_gateway_error")
        or gateway.get("last_error")
        or gateway.get("error")
    )
    combined_auth_error = " ".join(
        str(value or "")
        for value in (broker_error, gateway_error, strategy_state_error)
    )
    token_invalid = "8005" in combined_auth_error
    if token_invalid:
        critical_failures.append("broker_token_invalid")
    scheduler_autotrade_enabled = trading_scheduler.get("autotrade_enabled") is True
    scheduler_live_confirmation_enabled = trading_scheduler.get("live_confirmation_enabled") is True
    if not scheduler_autotrade_enabled:
        critical_failures.append("scheduler_autotrade_disabled")
    if not scheduler_live_confirmation_enabled:
        if require_live_orders:
            critical_failures.append("live_orders_not_confirmed")
        else:
            warnings.append("live_orders_not_confirmed")
    configured_live_orders_enabled = _truthy(
        runtime_environment.get("KIWOOM_REST_TRADING_LIVE_ORDERS")
    )
    gateway_live_orders_enabled = gateway.get("live_orders_enabled") is True
    execution_live_orders_enabled = bool(
        configured_live_orders_enabled and gateway_live_orders_enabled
    )
    if require_live_orders and not execution_live_orders_enabled:
        critical_failures.append("execution_live_orders_not_enabled")
    engine_state = str(strategy_state.get("engine_state") or "").upper()
    engine_active = bool(strategy_state.get("is_engine_active")) or engine_state in {"RUNNING", "STARTING"}
    cycle_stalled = strategy_state.get("cycle_stalled") is True
    cycle_stalled_reason = (
        str(strategy_state.get("cycle_stalled_reason") or "").strip() or None
    )
    cycle_stalled_for_seconds = strategy_state.get("cycle_stalled_for_seconds")
    gateway_capabilities = (
        gateway.get("capabilities")
        if isinstance(gateway.get("capabilities"), dict)
        else {}
    )
    gateway_order_submit_ready = bool(
        gateway_capabilities.get("buy_submit")
        or gateway_capabilities.get("order_submit")
    )
    gateway_server_real = str(gateway.get("server_mode") or "").lower() == "real"
    primary_connected = gateway.get("primary_connected") is True
    password_configured = gateway.get("password_configured") is True
    passive_live_blockers: list[str] = []
    if not autotrade_state_available:
        passive_live_blockers.append("current_strategy_health_unavailable")
    if str(strategy_state.get("mode") or "").lower() != "real":
        passive_live_blockers.append("strategy_mode_not_real")
    if not engine_active:
        passive_live_blockers.append("autotrade_engine_not_active")
    if not account_auth_ready:
        passive_live_blockers.append("account_not_ready")
    if not primary_connected:
        passive_live_blockers.append("primary_session_not_connected")
    if not gateway_server_real:
        passive_live_blockers.append("gateway_server_not_real")
    if not password_configured:
        passive_live_blockers.append("account_password_not_configured")
    if not execution_live_orders_enabled:
        passive_live_blockers.append("live_order_switches_not_enabled")
    if not gateway_order_submit_ready:
        passive_live_blockers.append("gateway_buy_submit_not_enabled")
    if not scheduler_autotrade_enabled:
        passive_live_blockers.append("scheduler_autotrade_not_enabled")
    if not scheduler_live_confirmation_enabled:
        passive_live_blockers.append("scheduler_live_confirmation_not_enabled")
    if cycle_stalled:
        passive_live_blockers.append("autotrade_cycle_stalled")
    if engine_state == "ERROR":
        critical_failures.append("autotrade_engine_error")
    if require_live_orders and not engine_active:
        critical_failures.append("autotrade_not_startable")
    if strategy_state and engine_state not in _KNOWN_AUTOTRADE_ENGINE_STATES:
        warnings.append("autotrade_engine_state_unknown")

    pause_path = _resolved_pause_path(project_root, trading_scheduler)
    pause_file_exists = pause_path.is_file()
    scheduler_pause_observed = bool(
        isinstance(trading_scheduler.get("last_autotrade"), dict)
        and trading_scheduler["last_autotrade"].get("action") == "paused"
    )
    live_retry_enabled = bool(
        scheduler_autotrade_enabled
        and scheduler_live_confirmation_enabled
    )
    last_autotrade = (
        trading_scheduler.get("last_autotrade")
        if isinstance(trading_scheduler.get("last_autotrade"), dict)
        else {}
    )
    last_autotrade_start_failed = bool(
        last_autotrade.get("action") == "start_blocked" and not engine_active
    )
    authenticated_runtime_failed = bool(
        not account_auth_ready
        or not autotrade_state_available
        or engine_state == "ERROR"
        or last_autotrade_start_failed
    )
    if live_retry_enabled and authenticated_runtime_failed and not pause_file_exists:
        critical_failures.append("live_retry_not_fenced_during_failure")

    def count_value(*values: Any) -> int:
        counts: list[int] = []
        for value in values:
            try:
                counts.append(max(0, int(value or 0)))
            except (TypeError, ValueError):
                continue
        return max(counts or [0])

    positions = autotrade.get("positions") if isinstance(autotrade.get("positions"), list) else []
    pending_orders = autotrade.get("pending_orders") if isinstance(autotrade.get("pending_orders"), list) else []
    known_position_count = count_value(
        autotrade.get("live_positions_count"),
        autotrade.get("positions_open"),
        len(positions),
    )
    known_pending_order_count = count_value(
        autotrade.get("pending_orders_count"),
        autotrade.get("working_live_orders_count"),
        autotrade.get("live_open_orders_count"),
        len(pending_orders),
    )
    last_live_sync_at = autotrade.get("last_live_sync_at")
    last_live_sync_age_minutes = (
        round(float(_age_hours(last_live_sync_at, current) or 0.0) * 60.0, 2)
        if _iso(last_live_sync_at) is not None
        else None
    )
    live_sync_stale = bool(
        last_live_sync_age_minutes is not None
        and last_live_sync_age_minutes > max(1.0, max_live_sync_age_minutes)
    )
    if last_live_sync_age_minutes is None:
        passive_live_blockers.append("live_account_sync_unproven")
    elif live_sync_stale:
        passive_live_blockers.append("live_account_sync_stale")
    passive_live_ready = not passive_live_blockers
    if require_live_orders and not passive_live_ready:
        critical_failures.append("passive_live_readiness_not_confirmed")
    last_cycle_at = autotrade.get("last_cycle_at")
    last_cycle_age_minutes = (
        round(float(_age_hours(last_cycle_at, current) or 0.0) * 60.0, 2)
        if _iso(last_cycle_at) is not None
        else None
    )
    monitoring_required = bool(
        str(autotrade.get("mode") or "").lower() == "real"
        and scheduler_autotrade_enabled
        and (
            engine_active
            or known_pending_order_count > 0
            or require_live_orders
            or (
                known_position_count > 0
                and strategy_runtime_phase["execution_monitoring_required_now"]
            )
        )
    )
    if monitoring_required and last_live_sync_age_minutes is None:
        critical_failures.append("live_sync_unproven")
    elif live_sync_stale:
        if monitoring_required:
            critical_failures.append("live_sync_stale")
        else:
            warnings.append("live_sync_stale")
    if (
        known_position_count > 0
        and not engine_active
        and strategy_runtime_phase["execution_monitoring_required_now"]
    ):
        critical_failures.append("position_monitoring_not_active")
    if cycle_stalled:
        if require_live_orders or known_position_count > 0 or known_pending_order_count > 0:
            critical_failures.append("autotrade_cycle_stalled")
        else:
            warnings.append("autotrade_cycle_stalled")
    if (
        known_position_count > 0
        and engine_active
        and (last_cycle_age_minutes is None or last_cycle_age_minutes > max(5.0, max_live_sync_age_minutes))
    ):
        critical_failures.append("position_monitoring_cycle_stale")

    try:
        git_state = git_probe(project_root)
    except Exception:
        git_state = {
            "available": False,
            "error": "execution identity probe failed",
            "head_commit": None,
            "generated_public_data": [],
            "ignored_non_runtime": [],
            "site_or_operator_surface": [],
            "execution_critical": [],
            "other_source_changes": [],
        }
    execution_mode = str(runtime_environment.get("KIWOOM_REST_TRADING_MODE") or "general").strip().lower()
    configured_commit_key = (
        "KIWOOM_REST_PILOT_COMMIT_HASH"
        if execution_mode == "pilot"
        else "KIWOOM_REST_TRADING_COMMIT_HASH"
    )
    configured_commit = str(runtime_environment.get(configured_commit_key) or "").strip()
    deployed_commit = str(git_state.get("head_commit") or "").strip()
    commit_matches = bool(configured_commit and deployed_commit and configured_commit == deployed_commit)
    execution_dirty = list(git_state.get("execution_critical") or [])
    generated_public_dirty = list(git_state.get("generated_public_data") or [])
    ignored_non_runtime_dirty = list(git_state.get("ignored_non_runtime") or [])
    site_or_operator_surface_dirty = list(git_state.get("site_or_operator_surface") or [])
    other_source_dirty = list(git_state.get("other_source_changes") or [])
    worktree_sample_limit = 50
    if live_retry_enabled or require_live_orders:
        if not git_state.get("available"):
            critical_failures.append("execution_identity_unverifiable")
        if not configured_commit:
            critical_failures.append("execution_commit_unconfigured")
        elif deployed_commit and not commit_matches:
            critical_failures.append("execution_commit_mismatch")
        if execution_dirty:
            critical_failures.append("execution_worktree_dirty")
    elif execution_dirty:
        warnings.append("execution_worktree_dirty")

    weights_applied_at = autotrade.get("candidate_score_weights_applied_at")
    weights_fresh_today = _same_kst_date(weights_applied_at, current)
    weight_optimization_status = str(
        autotrade.get("last_candidate_weight_optimization_status") or ""
    ).lower()
    if autotrade and scheduler_autotrade_enabled and not weights_fresh_today:
        if strategy_runtime_phase["candidate_weights_required_now"] and (
            engine_active or require_live_orders
        ):
            critical_failures.append("candidate_weights_not_fresh_today")
        else:
            warnings.append("candidate_weights_not_fresh_today")
    if weight_optimization_status == "failed":
        if require_live_orders:
            critical_failures.append("candidate_weight_optimization_failed")
        else:
            warnings.append("candidate_weight_optimization_failed")
    profile_parity = _runtime_profile_parity(autotrade, current)
    if profile_parity["mismatch_reasons"]:
        warnings.append("runtime_profile_consumer_mismatch")
    quote_freshness = _quote_freshness_report(project_root, current)
    quote_freshness["decision_price_outside_session_range"] = _decision_price_range_findings(project_root, current)
    if quote_freshness["decision_price_outside_session_range"]:
        warnings.append("decision_price_outside_session_range")

    raw_context_brake = autotrade.get("context_brake_enabled")
    context_brake_state_available = isinstance(raw_context_brake, bool)
    context_brake_enabled = raw_context_brake is True
    context_feed_status = str(autotrade.get("context_feed_status") or "").upper()
    if autotrade and not context_brake_state_available:
        if engine_active or require_live_orders:
            critical_failures.append("ctx_brake_state_unavailable")
        else:
            warnings.append("ctx_brake_state_unavailable")
    elif autotrade and not context_brake_enabled:
        if require_live_orders:
            critical_failures.append("ctx_brake_disabled")
        else:
            warnings.append("ctx_brake_disabled")
    if engine_active and context_feed_status not in {"LIVE", "READY", "HEALTHY"}:
        if require_live_orders and strategy_runtime_phase["ctx_feed_required_now"]:
            critical_failures.append("ctx_feed_not_live")
        else:
            warnings.append("ctx_feed_not_live")

    kst_clock = current.timetz().replace(tzinfo=None)
    preclose_required_now = bool(
        current.weekday() < 5
        # Match preclose_rerank_contract's exclusive submission deadline.
        # A missed preclose snapshot cannot authorize an order after 15:15
        # and must not prevent protective runtime recovery after that deadline.
        and time(14, 40) <= kst_clock < time(15, 15)
    )
    preclose_scanned_at = autotrade.get("candidate_snapshot_scanned_at") or autotrade.get("snapshot_scanned_at")
    preclose_age_minutes = (
        round(float(_age_hours(preclose_scanned_at, current) or 0.0) * 60.0, 2)
        if _iso(preclose_scanned_at) is not None
        else None
    )
    try:
        preclose_max_age_minutes = max(
            1.0,
            float(autotrade.get("preclose_scan_refresh_max_age_minutes") or 60.0),
        )
    except (TypeError, ValueError):
        preclose_max_age_minutes = 60.0
    preclose_source = str(autotrade.get("snapshot_source_kind") or "")
    preclose_fresh = bool(
        preclose_source == "preclose_intraday"
        and _same_kst_date(preclose_scanned_at, current)
        and preclose_age_minutes is not None
        and preclose_age_minutes <= preclose_max_age_minutes
    )
    if preclose_required_now and not preclose_fresh:
        if engine_active or require_live_orders:
            critical_failures.append("preclose_snapshot_not_fresh")
        else:
            warnings.append("preclose_snapshot_not_fresh")

    next_events = (
        trading_scheduler.get("next_events")
        if isinstance(trading_scheduler.get("next_events"), dict)
        else {}
    )
    longterm_scheduler_enabled = trading_scheduler.get("longterm_scheduler_enabled") is True
    close_cycle_scheduled = bool(
        longterm_scheduler_enabled and "longterm_close" in next_events
    )
    next_session_orders_scheduled = "longterm_open" in next_events
    longterm_live_execution_enabled = bool(
        trading_scheduler.get("longterm_live_execution_enabled") is True
        and trading_scheduler.get("longterm_live_confirmation_enabled") is True
    )
    longterm_engine_state = str(longterm_state.get("engine_state") or "").upper()
    longterm_state_available = bool(longterm_state and longterm_engine_state)
    longterm_active = bool(longterm_state.get("is_active")) or longterm_engine_state in {
        "SCHEDULED",
        "ANALYZING_CLOSE",
        "READY_FOR_NEXT_SESSION",
        "SUBMITTING_REBALANCE",
        "RUNNING",
        "PAUSED",
    }
    if not longterm_state_available:
        critical_failures.append("longterm_state_unavailable")
    trading_scheduler_owner_verified = bool(trading_scheduler_liveness["running"])
    linux_longterm_schedule_complete = bool(
        trading_scheduler_owner_verified
        and close_cycle_scheduled
        and next_session_orders_scheduled
    )
    if not linux_longterm_schedule_complete:
        if longterm_active:
            critical_failures.append("longterm_schedule_owner_unverified")
        else:
            warnings.append("longterm_schedule_not_proven")
    if longterm_active and not longterm_live_execution_enabled:
        if require_live_orders:
            critical_failures.append("longterm_live_execution_not_confirmed")
        else:
            warnings.append("longterm_live_execution_not_confirmed")

    try:
        journal = journal_probe(project_root, runtime_environment, current)
    except Exception:
        journal = {
            "available": False,
            "intent_count": 0,
            "submitted_count": 0,
            "status_counts": {},
            "session_intent_count": 0,
            "session_submitted_count": 0,
            "session_status_counts": {},
            "session_counts_available": False,
            "error": "order intent journal probe failed",
        }
    order_submission_proven = int(journal.get("session_submitted_count") or 0) > 0
    last_start_failure = None
    if last_autotrade_start_failed:
        last_start_failure = {
            "at": last_autotrade.get("at"),
            "reason": str(last_autotrade.get("reason") or "")[:500],
        }
    last_state_endpoint_failure = None
    if (
        last_autotrade.get("action") == "start_blocked"
        and "/api/autotrade/state" in str(last_autotrade.get("reason") or "")
    ):
        last_state_endpoint_failure = {
            "at": last_autotrade.get("at"),
            "reason": str(last_autotrade.get("reason") or "")[:500],
        }

    critical_failures = list(dict.fromkeys(critical_failures))
    warnings = [
        warning
        for warning in dict.fromkeys(warnings)
        if warning not in critical_failures
    ]
    report = {
        "schema_version": 3,
        "generated_at": current.isoformat(timespec="seconds"),
        "audit_scope": audit_scope,
        "verdict": "failed" if critical_failures else ("degraded" if warnings else "ok"),
        "critical_failures": critical_failures,
        "warnings": warnings,
        "readiness": {
            "ready": not critical_failures,
            "live_order_ready": bool(
                not critical_failures
                and live_retry_enabled
                and engine_active
                and passive_live_ready
            ),
            "scope": "runtime readiness only; this is not proof of an order, fill, profit, or strategy edge",
        },
        "scheduler": {
            "status": trading_scheduler.get("status"),
            "ok": trading_scheduler.get("ok"),
            "started_at": trading_scheduler.get("started_at"),
            "heartbeat_at": trading_scheduler_liveness["heartbeat_at"],
            "heartbeat_age_minutes": trading_scheduler_liveness["heartbeat_age_minutes"],
            "heartbeat_fresh": trading_scheduler_liveness["heartbeat_fresh"],
            "owner": trading_scheduler_liveness["owner"],
            "owner_verified": trading_scheduler_liveness["owner_matches"],
            "next_events": next_events,
            "autotrade_enabled": trading_scheduler.get("autotrade_enabled"),
            "live_confirmation_enabled": trading_scheduler.get("live_confirmation_enabled"),
            "execution_live_orders_enabled": execution_live_orders_enabled,
            "last_autotrade": last_autotrade or None,
            "last_preclose": (
                trading_scheduler.get("last_preclose")
                if isinstance(trading_scheduler.get("last_preclose"), dict)
                else None
            ),
            "last_premarket_weights": (
                trading_scheduler.get("last_premarket_weights")
                if isinstance(trading_scheduler.get("last_premarket_weights"), dict)
                else None
            ),
            "last_longterm_close": (
                trading_scheduler.get("last_longterm_close")
                if isinstance(trading_scheduler.get("last_longterm_close"), dict)
                else None
            ),
            "last_longterm_open": (
                trading_scheduler.get("last_longterm_open")
                if isinstance(trading_scheduler.get("last_longterm_open"), dict)
                else None
            ),
            "last_preclose_outcome": (
                trading_scheduler.get("last_preclose_outcome")
                if isinstance(trading_scheduler.get("last_preclose_outcome"), dict)
                else None
            ),
            "public_pipeline_scheduler": {
                "status": public_scheduler.get("status"),
                "ok": public_scheduler.get("ok"),
                "started_at": public_scheduler.get("started_at"),
                "heartbeat_at": public_scheduler_liveness["heartbeat_at"],
                "heartbeat_age_minutes": public_scheduler_liveness["heartbeat_age_minutes"],
                "heartbeat_fresh": public_scheduler_liveness["heartbeat_fresh"],
                "active_event": public_scheduler.get("active_event"),
                "active_pipeline_started_at": public_scheduler.get("active_pipeline_started_at"),
                "pipeline_attempts": (
                    public_scheduler.get("pipeline_attempts")
                    if isinstance(public_scheduler.get("pipeline_attempts"), dict)
                    else {}
                ),
                "next_events": (
                    public_scheduler.get("next_events")
                    if isinstance(public_scheduler.get("next_events"), dict)
                    else {}
                ),
                "last_partitioned_research": partitioned_research,
            },
        },
        "services": {
            "public_api": {"ok": public_api_ok, "error": public_health_error},
            "trading_api": {
                "ok": trading_api_runtime_ok,
                "direct_health_ok": trading_api_ok,
                "fallback_contract_ok": bool(
                    not trading_api_ok and trading_api_runtime_ok
                ),
                "error": trading_health_error,
            },
            "account_auth_state": {
                "ok": account_auth_ready,
                "source": "passive_gateway_status",
                "error": gateway_error,
                "connected": gateway.get("connected"),
                "account_resolved": account_resolved,
                "financial_snapshot_ready": account_snapshot_ready,
                "token_invalid_8005": token_invalid,
                "broker_error": str(broker_error)[:500] if broker_error else None,
            },
            "autotrade_state": {
                "ok": autotrade_state_available,
                "source": strategy_state_source,
                "persisted_state_used_for_diagnostics": bool(persisted_autotrade),
                "error": strategy_state_error,
                "strategy_health_error": strategy_health_error,
                "control_state_error": control_state_error,
                "direct_state_endpoint_probed": False,
                "last_start_failure": last_start_failure,
                "last_direct_endpoint_failure": last_state_endpoint_failure,
            },
            "longterm_state": {
                "ok": longterm_state_available,
                "source": "persisted_state",
                "error": longterm_error,
            },
        },
        "pipeline": {
            "latest": latest_pipeline,
            "latest_collection": latest_collection,
            "latest_cache_publication": latest_cache_publication,
            "recent": pipelines[:4],
        },
        "autotrade": {
            "available": autotrade_state_available,
            "error": strategy_state_error,
            "engine_state": engine_state or None,
            "mode": strategy_state.get("mode"),
            "passive_live_ready": passive_live_ready,
            "passive_live_blockers": passive_live_blockers,
            "direct_live_readiness_evaluated": False,
            "strategy_health_contract": (
                strategy_state.get("readiness")
                if isinstance(strategy_state.get("readiness"), dict)
                else {}
            ),
            "last_live_sync_status": autotrade.get("last_live_sync_status"),
            "last_live_sync_at": autotrade.get("last_live_sync_at"),
            "last_cycle_at": autotrade.get("last_cycle_at"),
            "new_buys_paused": autotrade.get("new_buys_paused"),
            "cycle_stalled": cycle_stalled,
            "cycle_stalled_reason": cycle_stalled_reason,
            "cycle_stalled_for_seconds": cycle_stalled_for_seconds,
        },
        "pause": {
            "path": str(pause_path),
            "pause_file_exists": pause_file_exists,
            "scheduler_pause_observed": scheduler_pause_observed,
            "durable_buy_brake_path": gateway.get("durable_buy_brake_path"),
            "durable_buy_brake_engaged": gateway.get("durable_buy_brake_engaged"),
            "durable_buy_brake_source": "execution_adapter_pre_submit_guard",
            "new_buys_paused": bool(autotrade.get("new_buys_paused")),
            "live_retry_fenced": pause_file_exists,
        },
        "position_monitoring": {
            "required": monitoring_required,
            "engine_active": engine_active,
            "known_position_count": known_position_count,
            "known_pending_order_count": known_pending_order_count,
            "last_live_sync_at": last_live_sync_at,
            "last_live_sync_status": autotrade.get("last_live_sync_status"),
            "live_sync_age_minutes": last_live_sync_age_minutes,
            "live_sync_stale": live_sync_stale,
            "last_cycle_at": last_cycle_at,
            "last_cycle_age_minutes": last_cycle_age_minutes,
            "cycle_stalled": cycle_stalled,
            "cycle_stalled_reason": cycle_stalled_reason,
            "cycle_stalled_for_seconds": cycle_stalled_for_seconds,
            "broker_native_stop_target_proven": False,
        },
        "execution_identity": {
            "execution_mode": execution_mode,
            "configured_commit_key": configured_commit_key,
            "configured_commit": configured_commit or None,
            "deployed_commit": deployed_commit or None,
            "commit_matches": commit_matches,
            "allowlist": {
                "mode": gateway.get("symbol_allowlist_mode"),
                "id": gateway.get("symbol_allowlist_id"),
                "count": gateway.get("symbol_allowlist_count"),
                "fingerprint": gateway.get("symbol_allowlist_fingerprint"),
                "source_commit": gateway.get("symbol_allowlist_source_commit"),
                "source": "private_immutable_execution_env",
            },
            "worktree": {
                "available": bool(git_state.get("available")),
                "error": git_state.get("error"),
                "generated_public_data_count": len(generated_public_dirty),
                "generated_public_data": generated_public_dirty[:worktree_sample_limit],
                "ignored_non_runtime_count": len(ignored_non_runtime_dirty),
                "ignored_non_runtime": ignored_non_runtime_dirty[:worktree_sample_limit],
                "site_or_operator_surface_count": len(site_or_operator_surface_dirty),
                "site_or_operator_surface": site_or_operator_surface_dirty[:worktree_sample_limit],
                "other_source_changes_count": len(other_source_dirty),
                "other_source_changes": other_source_dirty[:worktree_sample_limit],
                "execution_critical_count": len(execution_dirty),
                "execution_critical": execution_dirty[:worktree_sample_limit],
                "sample_limit": worktree_sample_limit,
                "classification_note": (
                    "execution_critical is limited to the deployed order, risk, position, "
                    "strategy, scheduler, private API, and execution configuration surfaces"
                ),
                "clean_for_execution": bool(git_state.get("available") and not execution_dirty),
            },
        },
        "strategy_runtime": {
            "phase": strategy_runtime_phase,
            "automatic_weights": {
                "applied_at": weights_applied_at,
                "fresh_for_kst_session": weights_fresh_today,
                "required_now": strategy_runtime_phase[
                    "candidate_weights_required_now"
                ],
                "optimization_at": autotrade.get("last_candidate_weight_optimization_at"),
                "optimization_status": autotrade.get("last_candidate_weight_optimization_status"),
                "optimization_error": autotrade.get("last_candidate_weight_optimization_error"),
            },
            "profile_parity": profile_parity,
            "ctx": {
                "state_available": context_brake_state_available if autotrade else False,
                "brake_enabled": context_brake_enabled if context_brake_state_available else None,
                "feed_status": autotrade.get("context_feed_status"),
                "feed_required_now": strategy_runtime_phase["ctx_feed_required_now"],
                "feed_reason": autotrade.get("context_feed_reason"),
                "watch_count": autotrade.get("context_watch_count"),
                "live_count": autotrade.get("context_live_count"),
            },
            "preclose": {
                "required_now": preclose_required_now,
                "prepare_scheduled": "preclose_prepare" in next_events,
                "rerank_scheduled": "preclose_rerank" in next_events,
                "outcome_scheduled": "preclose_outcome" in next_events,
                "last_scheduler_result": (
                    trading_scheduler.get("last_preclose")
                    if isinstance(trading_scheduler.get("last_preclose"), dict)
                    else None
                ),
                "snapshot_source_kind": preclose_source or None,
                "scanned_at": preclose_scanned_at,
                "age_minutes": preclose_age_minutes,
                "max_age_minutes": preclose_max_age_minutes,
                "fresh": preclose_fresh,
                "scored_count": autotrade.get("preclose_scored_count"),
                "ready_count": autotrade.get("preclose_ready_count"),
                "actionable_count": autotrade.get("preclose_ready_actionable_count"),
            },
        },
        "longterm": {
            "state_available": longterm_state_available,
            "error": longterm_error,
            "engine_state": longterm_state.get("engine_state"),
            "is_active": longterm_active,
            "last_close_cycle_at": longterm_state.get("last_close_cycle_at"),
            "schedule_scope": "linux_trading_orchestrator.next_events",
            "scheduler_enabled": longterm_scheduler_enabled,
            "close_cycle_scheduled": close_cycle_scheduled,
            "next_session_orders_scheduled": next_session_orders_scheduled,
            "live_execution_enabled": (
                trading_scheduler.get("longterm_live_execution_enabled") is True
            ),
            "live_confirmation_enabled": (
                trading_scheduler.get("longterm_live_confirmation_enabled") is True
            ),
            "live_execution_confirmed": longterm_live_execution_enabled,
            "trading_scheduler_schedule_complete": linux_longterm_schedule_complete,
            "external_scheduler_owner_verified": trading_scheduler_owner_verified,
            "overall_schedule_proven": linux_longterm_schedule_complete,
        },
        "quote_freshness": quote_freshness,
        "public_site": {
            "origin": public_origin,
            "ok": site_ok,
            "error": public_scan_error,
            "attempts": public_scan_attempts,
            "scanned_at": public_scanned_at,
            "age_hours": public_age_hours,
            "row_count": len(public_rows),
            "fresh": site_fresh,
        },
        "public_deploy": public_deploy,
        "local_bundle": {
            "manifest_available": bool(manifest),
            "generated_at": manifest.get("generated_at"),
            "scan_snapshot_scanned_at": manifest.get("scan_snapshot_scanned_at"),
            "total_stock_count": (manifest.get("deployment_contract") or {}).get("total_stock_count")
            if isinstance(manifest.get("deployment_contract"), dict)
                else None,
        },
        "trade_evidence": {
            "order_journal_available": bool(journal.get("available")),
            "all_time_order_intent_count": int(journal.get("intent_count") or 0),
            "all_time_submitted_intent_count": int(journal.get("submitted_count") or 0),
            "all_time_journal_status_counts": (
                journal.get("status_counts")
                if isinstance(journal.get("status_counts"), dict)
                else {}
            ),
            "current_kst_session_counts_available": bool(journal.get("session_counts_available")),
            "current_kst_session_order_intent_count": int(journal.get("session_intent_count") or 0),
            "current_kst_session_submitted_intent_count": int(journal.get("session_submitted_count") or 0),
            "current_kst_session_status_counts": (
                journal.get("session_status_counts")
                if isinstance(journal.get("session_status_counts"), dict)
                else {}
            ),
            "journal_error": journal.get("error"),
            "order_submission_proven": order_submission_proven,
            "broker_fill_proven": False,
            "strategy_edge_proven": False,
            "note": "A ready runtime or submitted intent is not proof of broker fill, profit, or predictive edge.",
        },
        "safety": {
            "contains_credentials": False,
            "contains_account_number": False,
            "contains_positions_or_orders": False,
            "audit_is_read_only": True,
            "broker_mutation_attempted": False,
            "account_refresh_attempted": False,
            "engine_start_attempted": False,
            "compose_start_required": False,
            "live_orders_required_for_pass": require_live_orders,
        },
    }
    return (1 if critical_failures else 0), report


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Linux KSTOCK runtime audit")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--public-api-base", default="http://127.0.0.1:8100")
    parser.add_argument("--trading-api-base", default="http://trading-api:8200")
    parser.add_argument("--public-origin", default="https://kstockclock.com")
    parser.add_argument("--max-public-age-hours", type=float, default=96.0)
    parser.add_argument("--max-live-sync-age-minutes", type=float, default=15.0)
    parser.add_argument("--require-live-orders", action="store_true")
    parser.add_argument("--scope", choices=("all", "private"), default="all")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    exit_code, report = build_report(
        project_root=args.project_root.resolve(),
        public_api_base=args.public_api_base,
        trading_api_base=args.trading_api_base,
        public_origin=args.public_origin,
        max_public_age_hours=max(1.0, args.max_public_age_hours),
        max_live_sync_age_minutes=max(1.0, args.max_live_sync_age_minutes),
        require_live_orders=args.require_live_orders,
        audit_scope=args.scope,
    )
    body = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(output.suffix + ".tmp")
        temporary.write_text(body, encoding="utf-8")
        temporary.replace(output)
    print(body, end="")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
