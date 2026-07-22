"""Audit the deployed Linux KSTOCK runtime without changing broker state.

The report intentionally excludes credentials, account numbers, positions,
orders, and candidate details.  It combines scheduler, pipeline, public-site,
and private autotrade readiness evidence into one operator-safe artifact.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


KST = timezone(timedelta(hours=9))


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


def _pipeline_summary(path: Path, now: datetime) -> dict[str, Any] | None:
    payload = _read_json(path)
    if payload is None:
        return None
    stages = payload.get("stages") if isinstance(payload.get("stages"), dict) else {}
    return {
        "event": path.name.removeprefix("linux_pipeline_").removesuffix(".last.json"),
        "status": payload.get("status"),
        "ok": payload.get("ok"),
        "started_at": payload.get("started_at"),
        "finished_at": payload.get("finished_at"),
        "age_hours": _age_hours(payload.get("finished_at") or payload.get("started_at"), now),
        "current_stage": payload.get("current_stage"),
        "failed_stage": payload.get("failed_stage"),
        "error": payload.get("error"),
        "completed_stages": [name for name, item in stages.items() if isinstance(item, dict) and item.get("exit_code") == 0],
    }


def _safe_fetch(fetch: Callable[[str, int], Any], url: str, timeout: int) -> tuple[Any | None, str | None]:
    try:
        return _unwrap(fetch(url, timeout)), None
    except (HTTPError, URLError, OSError, RuntimeError, json.JSONDecodeError, ValueError) as exc:
        return None, str(exc)


def build_report(
    *,
    project_root: Path,
    public_api_base: str,
    trading_api_base: str,
    public_origin: str,
    max_public_age_hours: float,
    require_live_orders: bool = False,
    fetch: Callable[[str, int], Any] = _fetch_json,
    now: datetime | None = None,
) -> tuple[int, dict[str, Any]]:
    current = (now or datetime.now(KST)).astimezone(KST)
    tmp_root = project_root / "tmp"
    scheduler = _read_json(tmp_root / "linux_orchestrator.last.json") or {}
    pipelines = [
        summary
        for path in sorted(tmp_root.glob("linux_pipeline_*.last.json"))
        if (summary := _pipeline_summary(path, current)) is not None
    ]
    pipelines.sort(key=lambda item: str(item.get("started_at") or ""), reverse=True)

    public_health, public_health_error = _safe_fetch(fetch, f"{public_api_base.rstrip('/')}/health", 15)
    trading_health, trading_health_error = _safe_fetch(fetch, f"{trading_api_base.rstrip('/')}/health", 15)
    autotrade_raw, autotrade_error = _safe_fetch(fetch, f"{trading_api_base.rstrip('/')}/api/autotrade/state", 20)
    autotrade = autotrade_raw if isinstance(autotrade_raw, dict) else {}

    public_scan, public_scan_error = _safe_fetch(fetch, f"{public_origin.rstrip('/')}/data/scan-snapshot.json", 20)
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
    active_event = str(scheduler.get("active_event") or "").strip()
    scheduler_running = scheduler.get("status") == "running" and scheduler.get("ok") is not False
    latest_pipeline = pipelines[0] if pipelines else None
    pipeline_running = bool(latest_pipeline and latest_pipeline.get("status") == "running")
    pipeline_ok = bool(latest_pipeline and latest_pipeline.get("ok") is True and latest_pipeline.get("status") in {"ok", "dry_run"})
    recovery_active = bool(active_event and scheduler.get("active_pipeline_started_at"))

    public_api_ok = isinstance(public_health, dict) and public_health.get("ok") is not False
    trading_api_ok = isinstance(trading_health, dict) and trading_health.get("ok") is not False
    site_ok = public_scan_error is None and len(public_rows) > 0
    site_fresh = bool(public_age_hours is not None and public_age_hours <= max_public_age_hours)

    critical_failures: list[str] = []
    warnings: list[str] = []
    if not scheduler_running:
        critical_failures.append("scheduler_not_running")
    if not public_api_ok:
        critical_failures.append("public_api_unhealthy")
    if not trading_api_ok:
        critical_failures.append("trading_api_unhealthy")
    if not (pipeline_ok or pipeline_running or recovery_active):
        critical_failures.append("pipeline_not_healthy_or_recovering")
    if not site_ok:
        critical_failures.append("public_site_snapshot_unavailable")
    elif not site_fresh:
        warnings.append("public_site_snapshot_stale")
    if not autotrade:
        critical_failures.append("autotrade_state_unavailable")
    if scheduler.get("autotrade_enabled") is not True:
        critical_failures.append("scheduler_autotrade_disabled")
    if scheduler.get("live_confirmation_enabled") is not True:
        if require_live_orders:
            critical_failures.append("live_orders_not_confirmed")
        else:
            warnings.append("live_orders_not_confirmed")
    engine_state = str(autotrade.get("engine_state") or "").upper()
    engine_active = bool(autotrade.get("is_engine_active")) or engine_state in {"RUNNING", "STARTING"}
    if require_live_orders and autotrade and not engine_active and autotrade.get("start_available") is not True:
        critical_failures.append("autotrade_not_startable")
    if autotrade and engine_state not in {"RUNNING", "STARTING", "STOPPED", "PAUSED"}:
        warnings.append("autotrade_engine_state_unknown")

    report = {
        "schema_version": 1,
        "generated_at": current.isoformat(timespec="seconds"),
        "verdict": "failed" if critical_failures else ("degraded" if warnings else "ok"),
        "critical_failures": critical_failures,
        "warnings": warnings,
        "scheduler": {
            "status": scheduler.get("status"),
            "ok": scheduler.get("ok"),
            "started_at": scheduler.get("started_at"),
            "active_event": scheduler.get("active_event"),
            "active_pipeline_started_at": scheduler.get("active_pipeline_started_at"),
            "pipeline_attempts": scheduler.get("pipeline_attempts") if isinstance(scheduler.get("pipeline_attempts"), dict) else {},
            "next_events": scheduler.get("next_events") if isinstance(scheduler.get("next_events"), dict) else {},
            "autotrade_enabled": scheduler.get("autotrade_enabled"),
            "live_confirmation_enabled": scheduler.get("live_confirmation_enabled"),
            "last_autotrade": scheduler.get("last_autotrade") if isinstance(scheduler.get("last_autotrade"), dict) else None,
            "last_account_refresh": scheduler.get("last_account_refresh") if isinstance(scheduler.get("last_account_refresh"), dict) else None,
        },
        "services": {
            "public_api": {"ok": public_api_ok, "error": public_health_error},
            "trading_api": {"ok": trading_api_ok, "error": trading_health_error},
        },
        "pipeline": {
            "latest": latest_pipeline,
            "recent": pipelines[:4],
        },
        "autotrade": {
            "available": bool(autotrade),
            "error": autotrade_error,
            "engine_state": autotrade.get("engine_state"),
            "mode": autotrade.get("mode"),
            "live_ready": autotrade.get("live_ready"),
            "real_live_ready": autotrade.get("real_live_ready"),
            "start_available": autotrade.get("start_available"),
            "start_reason": autotrade.get("start_reason"),
            "last_live_sync_status": autotrade.get("last_live_sync_status"),
            "last_live_sync_at": autotrade.get("last_live_sync_at"),
            "last_cycle_at": autotrade.get("last_cycle_at"),
            "new_buys_paused": autotrade.get("new_buys_paused"),
        },
        "public_site": {
            "origin": public_origin,
            "ok": site_ok,
            "error": public_scan_error,
            "scanned_at": public_scanned_at,
            "age_hours": public_age_hours,
            "row_count": len(public_rows),
            "fresh": site_fresh,
        },
        "local_bundle": {
            "manifest_available": bool(manifest),
            "generated_at": manifest.get("generated_at"),
            "scan_snapshot_scanned_at": manifest.get("scan_snapshot_scanned_at"),
            "total_stock_count": (manifest.get("deployment_contract") or {}).get("total_stock_count")
            if isinstance(manifest.get("deployment_contract"), dict)
            else None,
        },
        "safety": {
            "contains_credentials": False,
            "contains_account_number": False,
            "contains_positions_or_orders": False,
            "audit_is_read_only": True,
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
    parser.add_argument("--require-live-orders", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    exit_code, report = build_report(
        project_root=args.project_root.resolve(),
        public_api_base=args.public_api_base,
        trading_api_base=args.trading_api_base,
        public_origin=args.public_origin,
        max_public_age_hours=max(1.0, args.max_public_age_hours),
        require_live_orders=args.require_live_orders,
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
