"""Return a health status for the Linux collection/autotrade scheduler."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


KST = timezone(timedelta(hours=9))


def _account_auth_required_now(now: datetime) -> bool:
    """Require live broker auth while premarket/execution monitoring is active."""

    current = now.astimezone(KST)
    return bool(
        current.weekday() < 5
        and time(8, 20) <= current.time().replace(tzinfo=None) <= time(15, 45)
    )


def _afterhours_runtime_ready(
    now: datetime,
    private_runtime: dict[str, Any] | None,
) -> bool:
    if _account_auth_required_now(now) or not isinstance(private_runtime, dict):
        return False
    gateway_status = private_runtime.get("gateway_status")
    strategy_state = private_runtime.get("strategy_state")
    control_state = private_runtime.get("control_state")
    if not all(
        isinstance(item, dict)
        for item in (gateway_status, strategy_state, control_state)
    ):
        return False
    assert isinstance(gateway_status, dict)
    assert isinstance(strategy_state, dict)
    assert isinstance(control_state, dict)
    live_open_orders_count = gateway_status.get("live_open_orders_count")
    pending_orders_count = control_state.get("pending_orders_count")
    working_live_orders_count = control_state.get("working_live_orders_count")
    return bool(
        gateway_status.get("connected") is True
        and (
            gateway_status.get("account_resolved") is True
            or str(gateway_status.get("resolved_account_no") or "").strip()
        )
        and gateway_status.get("financial_snapshot_ready") is True
        and type(live_open_orders_count) is int
        and live_open_orders_count == 0
        and str(strategy_state.get("engine_state") or "").upper() == "STOPPED"
        and strategy_state.get("is_engine_active") is False
        and str(control_state.get("engine_state") or "").upper() == "STOPPED"
        and control_state.get("is_engine_active") is False
        and type(pending_orders_count) is int
        and pending_orders_count == 0
        and type(working_live_orders_count) is int
        and working_live_orders_count == 0
    )


def _fetch_json(url: str, *, timeout: int = 10) -> dict[str, Any]:
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "kstock-linux-health/1"},
    )
    with urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("endpoint did not return a JSON object")
    if payload.get("ok") is False:
        raise RuntimeError("endpoint returned ok=false")
    data = payload.get("data") if payload.get("ok") is True and "data" in payload else payload
    if not isinstance(data, dict):
        raise ValueError("endpoint data is not a JSON object")
    return data


def probe_private_runtime(trading_api_base: str) -> dict[str, Any]:
    """Read passive private state without connecting, refreshing, or starting."""

    result: dict[str, Any] = {}
    endpoints = {
        "strategy_state": "/api/strategy/health",
        "gateway_status": "/api/gateway/status",
        "control_state": "/api/autotrade/control-state",
    }
    for name, path in endpoints.items():
        try:
            result[name] = _fetch_json(f"{trading_api_base.rstrip('/')}{path}")
            result[f"{name}_error"] = None
        except (HTTPError, URLError, OSError, RuntimeError, json.JSONDecodeError, ValueError) as exc:
            result[name] = None
            result[f"{name}_error"] = str(exc)[:500]
    return result


def _parse_iso(value: object, *, field: str) -> datetime:
    raw = str(value or "").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{field} is not ISO-8601") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def evaluate_health(
    payload: dict,
    *,
    max_age_hours: float,
    max_heartbeat_age_minutes: float = 3.0,
    now: datetime | None = None,
    private_runtime: dict[str, Any] | None = None,
    scheduler_pause_engaged: bool = False,
    durable_buy_brake_file_engaged: bool = False,
) -> tuple[int, dict]:
    """Evaluate scheduler state for Docker healthcheck purposes.

    A scheduler can still be in ``running`` state while a child pipeline or
    private account refresh has already failed. Those failures must keep the
    container unhealthy so Compose/systemd can surface and recover them.
    """
    current = now or datetime.now(timezone.utc)

    def authenticated_result(result: dict[str, Any]) -> tuple[int, dict]:
        if payload.get("autotrade_enabled") is not True:
            return 0, result
        runtime = private_runtime if isinstance(private_runtime, dict) else {}
        gateway_status = runtime.get("gateway_status")
        strategy_state = runtime.get("strategy_state")
        paused_safety = {
            "scheduler_pause_engaged": scheduler_pause_engaged is True,
            "api_new_buys_paused": bool(
                isinstance(strategy_state, dict)
                and strategy_state.get("new_buys_paused") is True
            ),
            "durable_buy_brake_file_engaged": (
                durable_buy_brake_file_engaged is True
            ),
            "durable_buy_brake_backend_engaged": bool(
                isinstance(gateway_status, dict)
                and gateway_status.get("durable_buy_brake_engaged") is True
            ),
            "engine_inactive": bool(
                isinstance(strategy_state, dict)
                and strategy_state.get("is_engine_active") is False
            ),
        }
        paused_safety["ok"] = all(paused_safety.values())
        if paused_safety["ok"]:
            checked = dict(result)
            checked["status"] = "paused_safe"
            checked["paused_safety"] = paused_safety
            checked["account_auth_required"] = False
            return 0, checked
        account_auth_required = _account_auth_required_now(current)
        afterhours_runtime_ready = _afterhours_runtime_ready(
            current,
            private_runtime,
        )
        if afterhours_runtime_ready:
            checked = dict(result)
            checked["status"] = "afterhours_runtime_ready"
            checked["account_auth_required"] = False
            checked["authenticated_autotrade"] = {
                "ok": True,
                "source": "passive_afterhours_gateway_and_strategy_status",
                "engine_state": strategy_state.get("engine_state"),
                "mode": strategy_state.get("mode"),
            }
            broker_error = (
                gateway_status.get("last_gateway_error")
                or gateway_status.get("last_error")
                or gateway_status.get("error")
            )
            checked["broker_warning"] = (
                str(broker_error)[:500] if broker_error else None
            )
            return 0, checked
        failures: list[str] = []
        last_autotrade = payload.get("last_autotrade")
        if (
            isinstance(last_autotrade, dict)
            and last_autotrade.get("action") == "start_blocked"
        ):
            failures.append("autotrade_start_failed")
        if not isinstance(gateway_status, dict):
            failures.append("account_auth_state_unavailable")
        else:
            account_resolved = bool(
                gateway_status.get("account_resolved") is True
                or str(gateway_status.get("resolved_account_no") or "").strip()
            )
            auth_ready = bool(
                gateway_status.get("connected") is True
                and account_resolved
                and gateway_status.get("financial_snapshot_ready") is True
                and not (
                    gateway_status.get("last_gateway_error")
                    or gateway_status.get("last_error")
                    or gateway_status.get("error")
                )
            )
            if not auth_ready:
                failures.append("account_auth_not_ready")
        if not isinstance(strategy_state, dict):
            failures.append("autotrade_state_unavailable")
        elif str(strategy_state.get("engine_state") or "").upper() == "ERROR":
            failures.append("autotrade_engine_error")
        broker_error = None
        if isinstance(gateway_status, dict):
            broker_error = (
                gateway_status.get("last_gateway_error")
                or gateway_status.get("last_error")
                or gateway_status.get("error")
            )
        if failures:
            return 1, {
                "ok": False,
                "status": "authenticated_autotrade_failed",
                "failures": failures,
                "account_auth_error": runtime.get("gateway_status_error"),
                "autotrade_state_error": runtime.get("strategy_state_error"),
                "last_autotrade": {
                    "action": last_autotrade.get("action"),
                    "at": last_autotrade.get("at"),
                    "reason": str(last_autotrade.get("reason") or "")[:500],
                }
                if isinstance(last_autotrade, dict)
                else None,
                "broker_error": str(broker_error)[:500] if broker_error else None,
            }
        checked = dict(result)
        checked["authenticated_autotrade"] = {
            "ok": True,
            "source": "passive_gateway_and_strategy_status",
            "engine_state": strategy_state.get("engine_state"),
            "mode": strategy_state.get("mode"),
        }
        return 0, checked

    status = str(payload.get("status") or "unknown")
    last_pipeline = payload.get("last_pipeline")
    last_failure = None
    if isinstance(last_pipeline, dict) and last_pipeline.get("ok") is False:
        last_failure = {
            "event": last_pipeline.get("event"),
            "error": last_pipeline.get("error") or last_pipeline.get("status"),
        }
    account_refresh = payload.get("last_account_refresh")
    account_failure = None
    if isinstance(account_refresh, dict) and account_refresh.get("action") in {"failed", "retry_wait"}:
        account_failure = {
            "action": account_refresh.get("action"),
            "reason": account_refresh.get("reason") or "private account refresh has not succeeded",
        }
    account_refresh_warning = None
    if account_failure and _afterhours_runtime_ready(current, private_runtime):
        account_refresh_warning = account_failure
        account_failure = None

    if status == "running":
        try:
            started = _parse_iso(payload.get("started_at"), field="started_at")
        except ValueError as exc:
            return 1, {"ok": False, "status": "invalid", "error": str(exc)}
        age_hours = (current.astimezone(timezone.utc) - started.astimezone(timezone.utc)).total_seconds() / 3600
        try:
            heartbeat = _parse_iso(
                payload.get("heartbeat_at") or payload.get("now"),
                field="heartbeat_at",
            )
        except ValueError as exc:
            return 1, {
                "ok": False,
                "status": "scheduler_heartbeat_invalid",
                "error": str(exc),
            }
        heartbeat_age_minutes = max(
            0.0,
            (
                current.astimezone(timezone.utc)
                - heartbeat.astimezone(timezone.utc)
            ).total_seconds()
            / 60.0,
        )
        if heartbeat_age_minutes > max(1.0, max_heartbeat_age_minutes):
            return 1, {
                "ok": False,
                "status": "scheduler_heartbeat_stale",
                "heartbeat_age_minutes": round(heartbeat_age_minutes, 2),
            }
        active_event = str(payload.get("active_event") or "").strip()
        active_started_raw = payload.get("active_pipeline_started_at")
        active_recovery = bool(active_event and active_started_raw)
        if active_recovery and last_failure:
            try:
                active_started = _parse_iso(active_started_raw, field="active_pipeline_started_at")
                last_finished_raw = last_pipeline.get("finished_at") if isinstance(last_pipeline, dict) else None
                if last_finished_raw:
                    last_finished = _parse_iso(last_finished_raw, field="last_pipeline.finished_at")
                    if last_finished <= active_started:
                        last_failure = None
                else:
                    # No completed result can belong to the active attempt.
                    last_failure = None
            except ValueError:
                active_recovery = False
        if active_recovery:
            if account_failure:
                return 1, {
                    "ok": False,
                    "status": "account_refresh_failed",
                    "age_hours": round(age_hours, 2),
                    "last_account_refresh": account_failure,
                }
            return authenticated_result(
                {
                    "ok": True,
                    "status": "pipeline_running",
                    "event": active_event,
                    "age_hours": round(age_hours, 2),
                    "account_refresh_warning": account_refresh_warning,
                }
            )
        if account_failure:
            return 1, {
                "ok": False,
                "status": "account_refresh_failed",
                "age_hours": round(age_hours, 2),
                "last_account_refresh": account_failure,
            }
        if last_failure:
            # Public collection/publication failure is a degraded data-product
            # state, not proof that the scheduler process or private account
            # runtime is broken. Live BUY authorization still checks the
            # pipeline result separately and remains fail-closed.
            return authenticated_result(
                {
                    "ok": True,
                    "status": "degraded_public_pipeline",
                    "age_hours": round(age_hours, 2),
                    "pipeline_ready": False,
                    "last_pipeline_failure": last_failure,
                }
            )
        if payload.get("ok") is False and account_refresh_warning is None:
            return 1, {
                "ok": False,
                "status": "scheduler_failed",
                "age_hours": round(age_hours, 2),
                "error": payload.get("last_error") or "scheduler reported failure",
            }
        return authenticated_result(
            {
                "ok": True,
                "status": status,
                "age_hours": round(age_hours, 2),
                "account_refresh_warning": account_refresh_warning,
            }
        )

    if last_failure:
        return 1, {
            "ok": False,
            "status": "pipeline_failed",
            "error": last_failure["error"],
            "event": last_failure["event"],
        }
    if account_failure:
        return 1, {
            "ok": False,
            "status": "account_refresh_failed",
            "error": account_failure["reason"],
            "action": account_failure["action"],
        }
    if status not in {"ok", "dry_run"}:
        return 1, {"ok": False, "status": status, "error": payload.get("error")}
    try:
        finished = _parse_iso(payload.get("finished_at"), field="finished_at")
    except ValueError as exc:
        return 1, {"ok": False, "status": "invalid", "error": str(exc)}
    age_hours = (current.astimezone(timezone.utc) - finished.astimezone(timezone.utc)).total_seconds() / 3600
    if age_hours > max(1.0, max_age_hours):
        return 1, {"ok": False, "status": "stale", "age_hours": round(age_hours, 2)}
    return authenticated_result({"ok": True, "status": status, "age_hours": round(age_hours, 2)})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--status-path", type=Path, default=Path("tmp/linux_orchestrator.last.json"))
    parser.add_argument("--max-age-hours", type=float, default=96.0)
    parser.add_argument("--max-heartbeat-age-minutes", type=float, default=3.0)
    parser.add_argument("--trading-api-base", default="http://trading-api:8200")
    parser.add_argument("--scheduler-pause-path", type=Path)
    parser.add_argument("--durable-buy-brake-path", type=Path)
    args = parser.parse_args()
    path = args.status_path.resolve()
    if not path.is_file():
        # A fresh scheduler has not reached its first KST run yet.
        print(json.dumps({"ok": True, "status": "waiting", "path": str(path)}))
        return 0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "status": "invalid", "error": str(exc)}))
        return 1
    private_runtime = None
    if isinstance(payload, dict) and payload.get("autotrade_enabled") is True:
        private_runtime = probe_private_runtime(args.trading_api_base)
    exit_code, result = evaluate_health(
        payload,
        max_age_hours=args.max_age_hours,
        max_heartbeat_age_minutes=args.max_heartbeat_age_minutes,
        private_runtime=private_runtime,
        scheduler_pause_engaged=bool(
            args.scheduler_pause_path and args.scheduler_pause_path.is_file()
        ),
        durable_buy_brake_file_engaged=bool(
            args.durable_buy_brake_path and args.durable_buy_brake_path.is_file()
        ),
    )
    print(json.dumps(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
