"""Bounded Docker self-recovery for persistent Kiwoom REST error 8005.

OAuth normally refreshes in-process. This guard restarts the API only when
8005 survives that refresh, the engine is fail-closed, and no working order or
operator/deploy brake exists.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


SAFE_RESTART_ENGINE_STATES = frozenset({"STOPPED", "PAUSED", "ERROR"})


def _fetch_json(url: str, *, timeout: float = 10.0) -> dict[str, Any]:
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "kstock-auth-health/1"},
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


def _parse_timestamp(value: object) -> datetime | None:
    raw = str(value or "").strip().replace("Z", "+00:00")
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _read_state(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_state_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _gateway_error_text(gateway: dict[str, Any] | None) -> str:
    if not isinstance(gateway, dict):
        return ""
    failure = gateway.get("failure") if isinstance(gateway.get("failure"), dict) else {}
    values = (
        gateway.get("last_gateway_error"),
        gateway.get("last_error"),
        gateway.get("error"),
        failure.get("reason"),
        failure.get("code"),
    )
    return " ".join(str(value) for value in values if value not in (None, ""))[:1000]


def _pending_order_count(strategy: dict[str, Any] | None) -> int | None:
    if not isinstance(strategy, dict):
        return None
    pending = strategy.get("pending_orders")
    counts = [len(pending) if isinstance(pending, list) else 0]
    for key in (
        "pending_orders_count",
        "working_live_orders_count",
        "working_orders_count",
    ):
        try:
            counts.append(max(0, int(strategy.get(key) or 0)))
        except (TypeError, ValueError):
            counts.append(0)
    return max(counts)


def evaluate_auth_health(
    *,
    liveness: dict[str, Any] | None,
    gateway: dict[str, Any] | None,
    strategy: dict[str, Any] | None,
    previous_state: dict[str, Any] | None = None,
    now: datetime | None = None,
    scheduler_pause_engaged: bool = False,
    durable_buy_brake_engaged: bool = False,
    auto_restart_enabled: bool = False,
    consecutive_threshold: int = 3,
    consecutive_window_seconds: int = 240,
    restart_cooldown_seconds: int = 900,
    max_restarts_24h: int = 4,
) -> tuple[int, dict[str, Any], dict[str, Any], bool]:
    """Return exit code, report, next state, and restart decision."""

    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    current_iso = current.isoformat(timespec="seconds")
    state = dict(previous_state or {})
    state.update(schema_version=1, last_probe_at=current_iso)

    if not isinstance(liveness, dict) or liveness.get("ok") is False:
        state["last_action"] = "api_unavailable"
        return 1, {"ok": False, "status": "api_unavailable"}, state, False

    error_text = _gateway_error_text(gateway)
    token_invalid = "8005" in error_text
    connected = bool(isinstance(gateway, dict) and gateway.get("connected") is True)
    restart_history = [
        parsed
        for raw in state.get("restart_attempts", [])
        if (parsed := _parse_timestamp(raw)) is not None
        and current - parsed <= timedelta(hours=24)
    ]
    state["restart_attempts"] = [
        item.isoformat(timespec="seconds") for item in restart_history
    ]

    if not token_invalid:
        state["consecutive_8005"] = 0
        state["last_action"] = "auth_ready" if connected else "awaiting_auth"
        return 0, {
            "ok": True,
            "status": state["last_action"],
            "connected": connected,
            "restart_attempts_24h": len(restart_history),
        }, state, False

    last_invalid = _parse_timestamp(state.get("last_8005_at"))
    consecutive = 1
    if (
        last_invalid is not None
        and 0 <= (current - last_invalid).total_seconds() <= consecutive_window_seconds
    ):
        consecutive = max(0, int(state.get("consecutive_8005") or 0)) + 1
    state["consecutive_8005"] = consecutive
    state["last_8005_at"] = current_iso

    engine_state = str((strategy or {}).get("engine_state") or "").upper()
    pending_count = _pending_order_count(strategy)
    report: dict[str, Any] = {
        "ok": False,
        "status": "token_invalid_8005",
        "consecutive_8005": consecutive,
        "engine_state": engine_state or None,
        "pending_orders": pending_count,
        "restart_attempts_24h": len(restart_history),
    }

    if scheduler_pause_engaged or durable_buy_brake_engaged:
        state["last_action"] = "restart_suppressed_by_brake"
        return 0, {
            **report,
            "ok": True,
            "status": "restart_suppressed_by_brake",
        }, state, False
    if not auto_restart_enabled:
        state["last_action"] = "auto_restart_disabled"
        return 1, {**report, "status": "auto_restart_disabled"}, state, False
    if consecutive < max(1, int(consecutive_threshold)):
        state["last_action"] = "waiting_for_consecutive_confirmation"
        return 1, {
            **report,
            "status": "waiting_for_consecutive_confirmation",
        }, state, False

    restart_safe = bool(
        engine_state in SAFE_RESTART_ENGINE_STATES
        and pending_count is not None
        and pending_count == 0
    )
    if not restart_safe:
        state["last_action"] = "restart_blocked_by_runtime_state"
        return 1, {
            **report,
            "status": "restart_blocked_by_runtime_state",
        }, state, False
    if len(restart_history) >= max(1, int(max_restarts_24h)):
        state["last_action"] = "restart_limit_reached"
        return 1, {**report, "status": "restart_limit_reached"}, state, False
    if restart_history:
        age_seconds = (current - restart_history[-1]).total_seconds()
        if age_seconds < max(1, int(restart_cooldown_seconds)):
            state["last_action"] = "restart_cooldown"
            return 1, {
                **report,
                "status": "restart_cooldown",
                "retry_after_seconds": int(restart_cooldown_seconds - age_seconds),
            }, state, False

    restart_history.append(current)
    state["restart_attempts"] = [
        item.isoformat(timespec="seconds") for item in restart_history
    ]
    state["consecutive_8005"] = 0
    state["last_action"] = "docker_restart_requested"
    state["last_restart_requested_at"] = current_iso
    return 1, {
        **report,
        "status": "docker_restart_requested",
        "restart_attempts_24h": len(restart_history),
    }, state, True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8200")
    parser.add_argument(
        "--state-path",
        type=Path,
        default=Path("/app/tmp/trading_api_auth_health.json"),
    )
    parser.add_argument(
        "--scheduler-pause-path",
        type=Path,
        default=Path("/app/tmp/linux_autotrade.paused"),
    )
    parser.add_argument(
        "--durable-buy-brake-path",
        type=Path,
        default=Path("/app/tmp/live_new_buys.paused"),
    )
    parser.add_argument("--auto-restart", action="store_true")
    parser.add_argument("--consecutive-threshold", type=int, default=3)
    parser.add_argument("--consecutive-window-seconds", type=int, default=240)
    parser.add_argument("--restart-cooldown-seconds", type=int, default=900)
    parser.add_argument("--max-restarts-24h", type=int, default=4)
    parser.add_argument("--restart-pid", type=int, default=1)
    args = parser.parse_args(argv)

    base_url = args.base_url.rstrip("/")
    endpoint_errors: dict[str, str] = {}

    def fetch(name: str, path: str) -> dict[str, Any] | None:
        try:
            return _fetch_json(f"{base_url}{path}")
        except (
            HTTPError,
            URLError,
            OSError,
            RuntimeError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            endpoint_errors[name] = str(exc)[:300]
            return None

    liveness = fetch("liveness", "/health")
    gateway = fetch("gateway", "/api/gateway/status") if liveness is not None else None
    # Docker runs this probe every minute. The full state endpoint assembles
    # candidates and quote context, so timed-out probes can keep expensive
    # work alive and overlap the next probe during a broker cycle. The control
    # receipt contains the engine and pending-order fields needed here.
    strategy = (
        fetch("strategy", "/api/autotrade/control-state")
        if liveness is not None
        else None
    )
    exit_code, report, next_state, should_restart = evaluate_auth_health(
        liveness=liveness,
        gateway=gateway,
        strategy=strategy,
        previous_state=_read_state(args.state_path),
        scheduler_pause_engaged=args.scheduler_pause_path.exists(),
        durable_buy_brake_engaged=args.durable_buy_brake_path.exists(),
        auto_restart_enabled=args.auto_restart,
        consecutive_threshold=args.consecutive_threshold,
        consecutive_window_seconds=args.consecutive_window_seconds,
        restart_cooldown_seconds=args.restart_cooldown_seconds,
        max_restarts_24h=args.max_restarts_24h,
    )
    if endpoint_errors:
        report["endpoint_errors"] = endpoint_errors
    _write_state_atomic(args.state_path, next_state)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    if should_restart:
        os.kill(int(args.restart_pid), signal.SIGTERM)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
