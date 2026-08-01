#!/usr/bin/env python3
"""Fail-closed controls used by the AWS live deploy harness."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.universe.tradable_core import TRADABLE_CORE_ID, load_tradable_core_codes
from domains.strategy_parameters.runtime_profile import validate_runtime_profile


KST = ZoneInfo("Asia/Seoul")
SCHEDULER_HEARTBEAT_MAX_AGE = timedelta(minutes=3)
SCHEDULER_FUTURE_TOLERANCE = timedelta(minutes=1)
NEXT_PREMARKET_MAX_HORIZON = timedelta(days=7)


def _unwrap(payload: Any) -> Any:
    if isinstance(payload, dict) and payload.get("ok") is False:
        raise RuntimeError(str(payload.get("message") or payload.get("error") or "API returned ok=false"))
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def _request_json(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> Any:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = Request(
        base_url.rstrip("/") + path,
        data=data,
        method=method,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return _unwrap(json.loads(response.read().decode("utf-8")))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} for {path}: {detail[:500]}") from exc
    except URLError as exc:
        raise RuntimeError(f"request failed for {path}: {exc.reason}") from exc


def set_new_buys_pause(*, base_url: str, enabled: bool, reason: str, timeout: float) -> dict[str, Any]:
    payload = _request_json(
        base_url,
        "/api/autotrade/new-buys-pause",
        method="POST",
        body={"enabled": enabled, "reason": reason, "source": "aws_deploy_harness"},
        timeout=timeout,
    )
    if not isinstance(payload, dict) or bool(payload.get("new_buys_paused")) is not enabled:
        raise RuntimeError("trading API did not confirm the requested new-buy pause state")
    return {
        "ok": True,
        "action": "new_buys_pause",
        "enabled": enabled,
        "reason": payload.get("new_buys_paused_reason"),
        "updated_at": payload.get("new_buys_paused_updated_at"),
    }


def _read_json_object(path: Path, *, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"unable to read {label}: {path}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"{label} must be a JSON object")
    return payload


def _parse_timestamp(value: Any, *, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value or ""))
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"{label} is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise RuntimeError(f"{label} must include a timezone")
    return parsed.astimezone(KST)


def _clock_parts(value: str, *, label: str) -> tuple[int, int]:
    try:
        hour_text, minute_text = str(value).split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"{label} must use HH:MM") from exc
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise RuntimeError(f"{label} must use HH:MM")
    return hour, minute


def _scheduler_contract(
    *,
    status_path: Path,
    observed_at: datetime,
    premarket_at: str,
    heartbeat_max_age: timedelta,
) -> dict[str, Any]:
    status = _read_json_object(status_path, label="trading scheduler status")
    if (
        status.get("scheduler") != "linux_trading_scheduler"
        or status.get("status") != "running"
        or status.get("ok") is not True
    ):
        raise RuntimeError("trading scheduler is not running cleanly")
    if status.get("autotrade_enabled") is not True:
        raise RuntimeError("trading scheduler automatic premarket lane is disabled")

    heartbeat = _parse_timestamp(
        status.get("heartbeat_at"),
        label="trading scheduler heartbeat_at",
    )
    heartbeat_age = (
        observed_at.astimezone(timezone.utc)
        - heartbeat.astimezone(timezone.utc)
    )
    if (
        heartbeat_age < -SCHEDULER_FUTURE_TOLERANCE
        or heartbeat_age > heartbeat_max_age
    ):
        raise RuntimeError("trading scheduler heartbeat is stale")

    next_events = status.get("next_events")
    if not isinstance(next_events, dict):
        raise RuntimeError("trading scheduler next_events is missing")
    next_premarket = _parse_timestamp(
        next_events.get("premarket_weights"),
        label="trading scheduler next premarket event",
    )
    if next_premarket < observed_at - SCHEDULER_FUTURE_TOLERANCE:
        raise RuntimeError("trading scheduler next premarket event is in the past")
    if next_premarket - observed_at > NEXT_PREMARKET_MAX_HORIZON:
        raise RuntimeError("trading scheduler next premarket event is too far away")
    expected_hour, expected_minute = _clock_parts(
        premarket_at,
        label="premarket clock",
    )
    if (
        next_premarket.weekday() >= 5
        or (next_premarket.hour, next_premarket.minute)
        != (expected_hour, expected_minute)
    ):
        raise RuntimeError("trading scheduler next premarket clock is invalid")
    return {
        "payload": status,
        "heartbeat_at": heartbeat.isoformat(timespec="seconds"),
        "next_premarket_at": next_premarket.isoformat(timespec="seconds"),
    }


def _validated_active_profile(
    *,
    profile_path: Path,
    session_date: str,
) -> dict[str, Any]:
    payload = _read_json_object(
        profile_path,
        label="active trading parameter profile",
    )
    try:
        profile = validate_runtime_profile(
            payload,
            expected_session_date=session_date,
        )
    except (TypeError, ValueError) as exc:
        raise RuntimeError("active trading parameter profile validation failed") from exc

    status = str(profile.get("status") or "")
    fallback_used = profile.get("fallback_used")
    if status not in {"auto_validated_applied", "fallback_applied"}:
        raise RuntimeError("active trading parameter profile status is invalid")
    if fallback_used is not (status == "fallback_applied"):
        raise RuntimeError("active trading parameter profile fallback status is inconsistent")

    atomic = profile.get("atomic_application")
    if not isinstance(atomic, dict):
        raise RuntimeError("active trading parameter profile atomic contract is missing")
    if (
        atomic.get("partial_lane_profile_allowed") is not False
        or atomic.get("all_runtime_parameters_present") is not True
    ):
        raise RuntimeError("active trading parameter profile is not atomic")

    automatic = profile.get("automatic_validation")
    if not isinstance(automatic, dict):
        raise RuntimeError("active trading parameter automatic validation is missing")
    expected_applied_lanes = (
        [] if status == "fallback_applied" else ["shortterm", "longterm"]
    )
    expected_fallback_lanes = (
        ["shortterm", "longterm"] if status == "fallback_applied" else []
    )
    for container in (profile, automatic, atomic):
        if (
            container.get("applied_lanes") != expected_applied_lanes
            or container.get("fallback_lanes") != expected_fallback_lanes
        ):
            raise RuntimeError(
                "active trading parameter profile all-lane metadata mismatch"
            )

    safety = profile.get("safety")
    if not isinstance(safety, dict):
        raise RuntimeError("active trading parameter profile safety contract is missing")
    required_safety = {
        "broker_live_authority_unchanged": True,
        "order_preflight_unchanged": True,
        "sell_requires_price_evidence": True,
        "target_forced_buy_enabled": False,
        "anomaly_forced_sell_enabled": False,
    }
    if any(safety.get(field) is not expected for field, expected in required_safety.items()):
        raise RuntimeError("active trading parameter profile safety contract mismatch")

    lanes = profile.get("lanes")
    expected_lane_source = (
        "checked_in_default"
        if status == "fallback_applied"
        else "auto_validated_walk_forward"
    )
    if not isinstance(lanes, dict) or any(
        not isinstance(lanes.get(lane), dict)
        or lanes[lane].get("source") != expected_lane_source
        for lane in ("shortterm", "longterm")
    ):
        raise RuntimeError("active trading parameter profile lane source mismatch")
    return profile


def _same_kst_session(value: Any, observed_at: datetime) -> bool:
    try:
        return (
            _parse_timestamp(value, label="premarket application time").date()
            == observed_at.date()
        )
    except RuntimeError:
        return False


def _automatic_premarket_snapshot(
    *,
    scheduler_status_path: Path,
    active_profile_path: Path,
    observed_at: datetime,
    premarket_at: str,
    market_close_at: str,
    heartbeat_max_age: timedelta,
) -> dict[str, Any]:
    current = observed_at.astimezone(KST)
    scheduler = _scheduler_contract(
        status_path=scheduler_status_path,
        observed_at=current,
        premarket_at=premarket_at,
        heartbeat_max_age=heartbeat_max_age,
    )
    premarket_hour, premarket_minute = _clock_parts(
        premarket_at,
        label="premarket clock",
    )
    close_hour, close_minute = _clock_parts(
        market_close_at,
        label="market close clock",
    )
    premarket_today = current.replace(
        hour=premarket_hour,
        minute=premarket_minute,
        second=0,
        microsecond=0,
    )
    market_close_today = current.replace(
        hour=close_hour,
        minute=close_minute,
        second=0,
        microsecond=0,
    )
    current_profile_required = (
        current.weekday() < 5
        and premarket_today <= current < market_close_today
    )

    if not current_profile_required:
        return {
            "ok": True,
            "action": "verify_automatic_premarket",
            "mode": "next_premarket_scheduled",
            "scheduler_heartbeat_at": scheduler["heartbeat_at"],
            "next_premarket_at": scheduler["next_premarket_at"],
            "simulation_invoked": False,
        }

    profile = _validated_active_profile(
        profile_path=active_profile_path,
        session_date=current.date().isoformat(),
    )
    status_payload = scheduler["payload"]
    last_premarket = status_payload.get("last_premarket_weights")
    if (
        isinstance(last_premarket, dict)
        and _same_kst_session(last_premarket.get("at"), current)
    ):
        if (
            last_premarket.get("ok") is not True
            or last_premarket.get("status") != "ready"
            or last_premarket.get("profile_fingerprint")
            != profile.get("profile_fingerprint")
            or bool(last_premarket.get("fallback_used"))
            is not bool(profile.get("fallback_used"))
        ):
            raise RuntimeError(
                "scheduler premarket result does not match the active profile"
            )

    return {
        "ok": True,
        "action": "verify_automatic_premarket",
        "mode": "current_profile_verified",
        "scheduler_heartbeat_at": scheduler["heartbeat_at"],
        "next_premarket_at": scheduler["next_premarket_at"],
        "profile_status": profile["status"],
        "profile_fingerprint": profile["profile_fingerprint"],
        "fallback_used": bool(profile.get("fallback_used")),
        "simulation_invoked": False,
    }


def verify_automatic_premarket(
    *,
    scheduler_status_path: Path,
    active_profile_path: Path,
    premarket_at: str,
    market_close_at: str,
    wait_seconds: float,
    poll_seconds: float,
    heartbeat_max_age_seconds: float,
    now: datetime | None = None,
) -> dict[str, Any]:
    deadline = time.monotonic() + max(0.0, wait_seconds)
    last_error: RuntimeError | None = None
    while True:
        observed_at = (now or datetime.now(KST)).astimezone(KST)
        try:
            return _automatic_premarket_snapshot(
                scheduler_status_path=scheduler_status_path,
                active_profile_path=active_profile_path,
                observed_at=observed_at,
                premarket_at=premarket_at,
                market_close_at=market_close_at,
                heartbeat_max_age=timedelta(
                    seconds=max(1.0, heartbeat_max_age_seconds)
                ),
            )
        except RuntimeError as exc:
            last_error = exc
        if time.monotonic() >= deadline:
            raise last_error
        time.sleep(max(0.2, min(poll_seconds, 10.0)))


def freeze_execution_authority(
    *,
    snapshot_path: Path,
    output_env_path: Path,
    commit: str,
) -> dict[str, Any]:
    codes = tuple(sorted(load_tradable_core_codes(snapshot_path)))
    if not codes:
        raise RuntimeError("execution authority snapshot contains no symbols")
    fingerprint = hashlib.sha256("\n".join(codes).encode("ascii")).hexdigest()
    commit_text = str(commit or "").strip()
    if not commit_text:
        raise RuntimeError("execution authority requires a deployed commit")
    lines = [
        f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST={','.join(codes)}",
        f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_ID={TRADABLE_CORE_ID}",
        f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_COUNT={len(codes)}",
        f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_FINGERPRINT={fingerprint}",
        f"KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT={commit_text}",
    ]
    output_env_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_env_path.with_name(f".{output_env_path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, output_env_path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return {
        "ok": True,
        "action": "freeze_execution_authority",
        "allowlist_id": TRADABLE_CORE_ID,
        "allowlist_count": len(codes),
        "allowlist_fingerprint": fingerprint,
        "source_commit": commit_text,
        "output": str(output_env_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8200")
    subparsers = parser.add_subparsers(dest="command", required=True)

    pause_parser = subparsers.add_parser("pause-new-buys")
    pause_parser.add_argument("--enabled", choices=("true", "false"), required=True)
    pause_parser.add_argument("--reason", default="aws_deploy_safety")
    pause_parser.add_argument("--timeout", type=float, default=30.0)

    verify_parser = subparsers.add_parser("verify-automatic-premarket")
    verify_parser.add_argument("--scheduler-status-path", type=Path, required=True)
    verify_parser.add_argument("--active-profile-path", type=Path, required=True)
    verify_parser.add_argument(
        "--premarket-at",
        default=os.getenv("KIWOM_LINUX_PREMARKET_WEIGHTS_AT", "08:20"),
    )
    verify_parser.add_argument("--market-close-at", default="15:30")
    verify_parser.add_argument("--wait-seconds", type=float, default=60.0)
    verify_parser.add_argument("--poll-seconds", type=float, default=2.0)
    verify_parser.add_argument(
        "--heartbeat-max-age-seconds",
        type=float,
        default=SCHEDULER_HEARTBEAT_MAX_AGE.total_seconds(),
    )

    freeze_parser = subparsers.add_parser("freeze-execution-authority")
    freeze_parser.add_argument("--snapshot-path", type=Path, required=True)
    freeze_parser.add_argument("--output-env-path", type=Path, required=True)
    freeze_parser.add_argument("--commit", required=True)

    args = parser.parse_args()
    try:
        if args.command == "pause-new-buys":
            result = set_new_buys_pause(
                base_url=args.base_url,
                enabled=args.enabled == "true",
                reason=args.reason,
                timeout=args.timeout,
            )
        elif args.command == "freeze-execution-authority":
            result = freeze_execution_authority(
                snapshot_path=args.snapshot_path,
                output_env_path=args.output_env_path,
                commit=args.commit,
            )
        else:
            result = verify_automatic_premarket(
                scheduler_status_path=args.scheduler_status_path,
                active_profile_path=args.active_profile_path,
                premarket_at=args.premarket_at,
                market_close_at=args.market_close_at,
                wait_seconds=args.wait_seconds,
                poll_seconds=args.poll_seconds,
                heartbeat_max_age_seconds=args.heartbeat_max_age_seconds,
            )
    except (RuntimeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
