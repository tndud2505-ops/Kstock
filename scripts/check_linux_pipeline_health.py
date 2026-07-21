"""Return a health status for the Linux collection/autotrade scheduler."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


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
    status = str(payload.get("status") or "unknown")
    if status == "running":
        started_at = str(payload.get("started_at") or "").replace("Z", "+00:00")
        try:
            started = datetime.fromisoformat(started_at)
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
        except ValueError:
            print(json.dumps({"ok": False, "status": "invalid", "error": "started_at is not ISO-8601"}))
            return 1
        age_hours = (datetime.now(timezone.utc) - started.astimezone(timezone.utc)).total_seconds() / 3600
        if age_hours > max(1.0, args.max_age_hours):
            print(json.dumps({"ok": False, "status": "stuck", "age_hours": round(age_hours, 2)}))
            return 1
        last_pipeline = payload.get("last_pipeline")
        last_failure = None
        if isinstance(last_pipeline, dict) and last_pipeline.get("ok") is False:
            last_failure = {
                "event": last_pipeline.get("event"),
                "error": last_pipeline.get("error") or last_pipeline.get("status"),
            }
        result = {"ok": True, "status": status, "age_hours": round(age_hours, 2)}
        if last_failure:
            result["last_pipeline_failure"] = last_failure
        print(json.dumps(result))
        return 0
    last_pipeline = payload.get("last_pipeline")
    if isinstance(last_pipeline, dict) and last_pipeline.get("ok") is False:
        print(
            json.dumps(
                {
                    "ok": False,
                    "status": "pipeline_failed",
                    "error": last_pipeline.get("error") or last_pipeline.get("status"),
                    "event": last_pipeline.get("event"),
                }
            )
        )
        return 1
    if status not in {"ok", "dry_run"}:
        print(json.dumps({"ok": False, "status": status, "error": payload.get("error")}))
        return 1
    finished_at = str(payload.get("finished_at") or "").replace("Z", "+00:00")
    try:
        finished = datetime.fromisoformat(finished_at)
        if finished.tzinfo is None:
            finished = finished.replace(tzinfo=timezone.utc)
    except ValueError:
        print(json.dumps({"ok": False, "status": "invalid", "error": "finished_at is not ISO-8601"}))
        return 1
    age_hours = (datetime.now(timezone.utc) - finished.astimezone(timezone.utc)).total_seconds() / 3600
    if age_hours > max(1.0, args.max_age_hours):
        print(json.dumps({"ok": False, "status": "stale", "age_hours": round(age_hours, 2)}))
        return 1
    print(json.dumps({"ok": True, "status": status, "age_hours": round(age_hours, 2)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
