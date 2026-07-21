"""Return a health status for the Linux collection/autotrade scheduler."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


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
    now: datetime | None = None,
) -> tuple[int, dict]:
    """Evaluate scheduler state for Docker healthcheck purposes.

    A scheduler can still be in ``running`` state while a child pipeline or
    private account refresh has already failed. Those failures must keep the
    container unhealthy so Compose/systemd can surface and recover them.
    """
    current = now or datetime.now(timezone.utc)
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

    if status == "running":
        try:
            started = _parse_iso(payload.get("started_at"), field="started_at")
        except ValueError as exc:
            return 1, {"ok": False, "status": "invalid", "error": str(exc)}
        age_hours = (current.astimezone(timezone.utc) - started.astimezone(timezone.utc)).total_seconds() / 3600
        if age_hours > max(1.0, max_age_hours):
            return 1, {"ok": False, "status": "stuck", "age_hours": round(age_hours, 2)}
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
            return 0, {
                "ok": True,
                "status": "pipeline_running",
                "event": active_event,
                "age_hours": round(age_hours, 2),
            }
        if payload.get("ok") is False:
            return 1, {
                "ok": False,
                "status": "scheduler_failed",
                "age_hours": round(age_hours, 2),
                "error": payload.get("last_error") or "scheduler reported failure",
            }
        if last_failure:
            return 1, {
                "ok": False,
                "status": "pipeline_failed",
                "age_hours": round(age_hours, 2),
                "last_pipeline_failure": last_failure,
            }
        if account_failure:
            return 1, {
                "ok": False,
                "status": "account_refresh_failed",
                "age_hours": round(age_hours, 2),
                "last_account_refresh": account_failure,
            }
        return 0, {"ok": True, "status": status, "age_hours": round(age_hours, 2)}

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
    return 0, {"ok": True, "status": status, "age_hours": round(age_hours, 2)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--status-path", type=Path, default=Path("tmp/linux_orchestrator.last.json"))
    parser.add_argument("--max-age-hours", type=float, default=96.0)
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
    exit_code, result = evaluate_health(payload, max_age_hours=args.max_age_hours)
    print(json.dumps(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
