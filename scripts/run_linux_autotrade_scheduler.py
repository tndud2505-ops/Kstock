"""Coordinate Linux data publication and the private REST autotrade runtime.

The public-data pipeline and the trading API are intentionally separate.  This
process owns only scheduling and private API calls; it never receives broker
credentials and it never publishes account, order, or position payloads.

The scheduler is fail-closed:

* data collection must finish successfully before the pre-market start;
* live autotrade requires two explicit Linux flags plus the REST execution
  adapter's own live-order gates;
* a stale or failed collection never starts the engine;
* a failed Pages deployment does not replace the last successful bundle.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
KST = ZoneInfo("Asia/Seoul")
UTC = timezone.utc
DEFAULT_STATUS_PATH = ROOT / "tmp" / "linux_orchestrator.last.json"
DEFAULT_PIPELINE_RETRY_SECONDS = 900
DEFAULT_AUTOTRADE_RETRY_SECONDS = 120


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _text(value: Any) -> str:
    return str(value or "").strip()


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


def _pipeline_success(status_path: Path, scan_path: Path, *, now: datetime, max_age_minutes: float) -> tuple[bool, str, dict[str, Any]]:
    status = _json_load(status_path)
    if not status:
        return False, f"pipeline status is missing: {status_path}", {}
    if str(status.get("status") or "") != "ok" or status.get("ok") is not True:
        return False, f"pipeline did not finish successfully: {status.get('status') or 'unknown'}", status
    finished_at = status.get("finished_at")
    age = _age_minutes(finished_at, now=now)
    if age is None or age > max_age_minutes:
        return False, f"pipeline result is stale: age_minutes={age}", status
    if not _same_kst_date(finished_at, now):
        return False, "pipeline result is not from today's KST run", status
    stages = status.get("stages") if isinstance(status.get("stages"), dict) else {}
    for required in ("rest_scan_948", "public_static_export", "public_web_build", "public_bundle_quality"):
        stage = stages.get(required) if isinstance(stages, dict) else None
        exit_code = stage.get("exit_code", 1) if isinstance(stage, dict) else 1
        if not isinstance(stage, dict) or exit_code is None or int(exit_code) != 0:
            return False, f"required pipeline stage is missing or failed: {required}", status
    scan = _json_load(scan_path)
    if not scan:
        return False, f"latest scan snapshot is missing: {scan_path}", status
    scanned_at = scan.get("scanned_at")
    scan_age = _age_minutes(scanned_at, now=now)
    if scan_age is None or scan_age > max_age_minutes or not _same_kst_date(scanned_at, now):
        return False, f"latest scan snapshot is stale: age_minutes={scan_age}", status
    return True, "fresh pipeline and scan are ready", status


def _marker_path(root: Path, event: str, now: datetime) -> Path:
    return root / "tmp" / f"linux_orchestrator_{event}_{now.astimezone(KST):%Y-%m-%d}.done"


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
            "Unattended public deploy requires CLOUDFLARE_API_TOKEN",
        )
    )


def _account_refresh_marker_path(root: Path, now: datetime) -> Path:
    return root / "tmp" / f"linux_orchestrator_account_refresh_{now.astimezone(KST):%Y-%m-%d}.done"


def _run_pipeline(
    *,
    project_root: Path,
    rest_env_file: Path,
    pipeline_env_file: Path,
    status_path: Path,
    deployment_mode: str,
    skip_deploy: bool,
) -> tuple[bool, dict[str, Any]]:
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
    ]
    if skip_deploy:
        command.append("--skip-deploy")
    result = subprocess.run(
        command,
        cwd=project_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.stdout:
        print(result.stdout.rstrip(), flush=True)
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr, flush=True)
    status = _json_load(status_path) or {
        "ok": False,
        "status": "failed",
        "error": f"pipeline process exited without a status payload: exit_code={result.returncode}",
    }
    status["scheduler_exit_code"] = int(result.returncode)
    status["scheduler_finished_at"] = datetime.now(KST).isoformat(timespec="seconds")
    _write_json_atomic(status_path, status)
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


def _production_preflight_error(project_root: Path, pipeline_env_file: Path) -> str | None:
    """Run the canonical production source guard before spending REST calls."""
    try:
        resolved_root = project_root.resolve()
        if str(resolved_root) not in sys.path:
            sys.path.insert(0, str(resolved_root))
        from scripts.run_linux_morning_pipeline import _assert_production_source_ready, _load_env

        environment = dict(os.environ)
        _load_env(pipeline_env_file.resolve(), environment)
        _assert_production_source_ready(project_root, environment)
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
        }
        if isinstance(previous_status, dict):
            previous_pipeline = previous_status.get("last_pipeline")
            if isinstance(previous_pipeline, dict):
                self.runtime_status["last_pipeline"] = dict(previous_pipeline)
        self.started_at = self.now()

    @property
    def pause_path(self) -> Path:
        configured = _text(os.environ.get("KIWOM_LINUX_AUTOTRADE_PAUSE_FILE"))
        return Path(configured) if configured else self.root / "tmp" / "linux_autotrade.paused"

    def _event_status_path(self, event: str) -> Path:
        return self.root / "tmp" / f"linux_pipeline_{event}.last.json"

    def _pipeline_due(self, event: str, now: datetime) -> bool:
        if now.astimezone(KST).weekday() >= 5:
            return False
        marker = _marker_path(self.root, event, now)
        if marker.is_file():
            # A marker alone is not proof that the public data is still usable.
            # Re-check every event's pipeline result and scan freshness; a
            # stale or failed result is allowed to retry after the cooldown.
            ready, _, _ = _pipeline_success(
                self._event_status_path(event),
                self.root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=float(self.args.pipeline_max_age_minutes),
            )
            if ready:
                return False
        if event != "startup" and _is_terminal_production_failure(
            _json_load(self._event_status_path(event)) or {},
            now=now,
        ):
            return False
        previous_pipeline = self.runtime_status.get("last_pipeline")
        if (
            event != "startup"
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

    def _run_scheduled_pipeline(self, event: str, now: datetime) -> None:
        if not self._pipeline_due(event, now):
            return
        attempts = self.runtime_status.setdefault("pipeline_attempts", {})
        if isinstance(attempts, dict):
            attempts[event] = now.isoformat(timespec="seconds")
        self.runtime_status["active_event"] = event
        self.runtime_status["active_pipeline_started_at"] = now.isoformat(timespec="seconds")
        _write_json_atomic(self.args.status_path, self._status_payload(now))
        status: dict[str, Any]
        try:
            preflight_error = None
            if self.args.deployment_mode == "production" and not bool(self.args.skip_deploy):
                preflight_error = _production_preflight_error(self.root, self.args.pipeline_env_file)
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
                )
        finally:
            self.runtime_status["active_event"] = None
            self.runtime_status["active_pipeline_started_at"] = None
            _write_json_atomic(self.args.status_path, self._status_payload(self.now()))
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
    def _refresh_private_account(self, now: datetime, *, pipeline_ok: bool) -> None:
        """Refresh private account/order/position caches without persisting payloads here."""
        if not _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            self.runtime_status["last_account_refresh"] = {
                "action": "disabled",
                "at": now.isoformat(timespec="seconds"),
            }
            return
        marker = _account_refresh_marker_path(self.root, now)
        if marker.is_file():
            self.runtime_status["last_account_refresh"] = {
                "action": "already_done",
                "at": now.isoformat(timespec="seconds"),
            }
            return
        try:
            health = _response_data(_http_json("GET", self._trading_api_url("health"), timeout_seconds=15))
            if health.get("ok") is False:
                raise RuntimeError("private trading API health is not ready")
            refreshed = _http_json(
                "POST",
                self._trading_api_url("api/account/refresh"),
                payload={},
                timeout_seconds=1200,
            )
            self.runtime_status["last_account_refresh"] = {
                "action": "refreshed",
                "at": now.isoformat(timespec="seconds"),
                "pipeline_ok": bool(pipeline_ok),
                "response_ok": bool(refreshed.get("ok", True)),
            }
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            self.runtime_status["last_account_refresh"] = {
                "action": "failed",
                "at": now.isoformat(timespec="seconds"),
                "pipeline_ok": bool(pipeline_ok),
                "reason": str(exc)[:500],
            }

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

    def _autotrade_tick(self, now: datetime) -> None:
        if not _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            self.runtime_status["last_autotrade"] = {"action": "disabled", "at": now.isoformat(timespec="seconds")}
            return
        if now.astimezone(KST).weekday() >= 5:
            self.runtime_status["last_autotrade"] = {"action": "weekend_wait", "at": now.isoformat(timespec="seconds")}
            return
        if self.pause_path.exists():
            self.runtime_status["last_autotrade"] = {
                "action": "paused",
                "at": now.isoformat(timespec="seconds"),
                "reason": f"pause file exists: {self.pause_path}",
            }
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
        ready, reason, pipeline_status = _pipeline_success(
            self._event_status_path("morning"),
            self.root / "cache" / "latest_scan.json",
            now=now,
            max_age_minutes=float(self.args.pipeline_max_age_minutes),
        )
        if not ready:
            self.runtime_status["last_autotrade"] = {
                "action": "blocked_by_pipeline",
                "at": now.isoformat(timespec="seconds"),
                "reason": reason,
                "pipeline_status": pipeline_status.get("status"),
            }
            return
        if not _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE")):
            self.runtime_status["last_autotrade"] = {
                "action": "blocked_by_confirmation",
                "at": now.isoformat(timespec="seconds"),
                "reason": "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE is not enabled",
            }
            return
        attempts = self.runtime_status.setdefault("autotrade_attempts", {})
        last_attempt = attempts.get("start") if isinstance(attempts, dict) else None
        if _age_minutes(last_attempt, now=now) is not None and _age_minutes(last_attempt, now=now) < float(self.args.autotrade_retry_seconds) / 60.0:
            return
        if isinstance(attempts, dict):
            attempts["start"] = now.isoformat(timespec="seconds")
        try:
            health = _response_data(_http_json("GET", self._trading_api_url("health"), timeout_seconds=15))
            if health.get("ok") is False:
                raise RuntimeError("private trading API health is not ready")
            state = _response_data(_http_json("GET", self._trading_api_url("api/autotrade/state"), timeout_seconds=30))
            if bool(state.get("is_engine_active")):
                self.runtime_status["last_autotrade"] = {
                    "action": "already_active",
                    "at": now.isoformat(timespec="seconds"),
                    "engine_state": state.get("engine_state"),
                }
                return
            if now > end_at:
                positions = state.get("positions") if isinstance(state.get("positions"), list) else []
                pending_orders = state.get("pending_orders") if isinstance(state.get("pending_orders"), list) else []
                if not positions and not pending_orders and not int(state.get("working_live_orders_count") or 0):
                    self.runtime_status["last_autotrade"] = {
                        "action": "outside_start_window",
                        "at": now.isoformat(timespec="seconds"),
                        "start_at": start_at.isoformat(timespec="seconds"),
                        "end_at": end_at.isoformat(timespec="seconds"),
                        "reason": "no active positions or working orders require after-hours recovery",
                    }
                    return
            gateway = state.get("gateway") if isinstance(state.get("gateway"), dict) else {}
            capabilities = gateway.get("capabilities") if isinstance(gateway.get("capabilities"), dict) else {}
            live_orders_enabled = bool(gateway.get("live_orders_enabled") or state.get("live_orders_enabled"))
            buy_submit = bool(capabilities.get("buy_submit") or capabilities.get("order_submit"))
            if not live_orders_enabled or not buy_submit:
                raise RuntimeError("Kiwoom REST live order capability is not enabled")
            _http_json("POST", self._trading_api_url("api/account/refresh"), payload={}, timeout_seconds=120)
            _http_json(
                "POST",
                self._trading_api_url("api/autotrade/start"),
                payload={"mode": "real", "confirm_live": True},
                timeout_seconds=1200,
            )
            self.runtime_status["last_autotrade"] = {
                "action": "started",
                "at": now.isoformat(timespec="seconds"),
                "engine_state": "STARTING",
                "pipeline_finished_at": pipeline_status.get("finished_at"),
            }
        except Exception as exc:
            self.runtime_status["last_autotrade"] = {
                "action": "start_blocked",
                "at": now.isoformat(timespec="seconds"),
                "reason": str(exc)[:500],
            }

    def _status_payload(self, now: datetime) -> dict[str, Any]:
        next_events = {
            "morning_pipeline": _next_kst_clock(now, self.args.pipeline_at).isoformat(timespec="seconds"),
            "post_close_pipeline": _next_kst_clock(now, self.args.post_close_at).isoformat(timespec="seconds"),
            "autotrade_start": _next_kst_clock(now, self.args.autotrade_start_at).isoformat(timespec="seconds"),
        }
        payload = dict(self.runtime_status)
        payload.update(
            {
                "now": now.isoformat(timespec="seconds"),
                "autotrade_enabled": _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")),
                "live_confirmation_enabled": _truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE")),
                "pause_path": str(self.pause_path),
                "next_events": next_events,
            }
        )
        return payload

    def run_once(self, now: datetime | None = None) -> dict[str, Any]:
        current = (now or self.now()).astimezone(KST)
        startup_pipeline_enabled = _truthy(os.environ.get("KIWOM_LINUX_PIPELINE_RUN_ON_START")) or _truthy(
            os.environ.get("KIWOM_LINUX_AUTOTRADE_RUN_ON_START")
        )
        if startup_pipeline_enabled and not self.runtime_status.get("startup_pipeline_done"):
            self.runtime_status["startup_pipeline_done"] = True
            self._run_scheduled_pipeline("startup", current)
        if self._event_reached(self.args.pipeline_at, current):
            self._run_scheduled_pipeline("morning", current)
        post_close_reached = self._event_reached(self.args.post_close_at, current)
        if post_close_reached:
            self._run_scheduled_pipeline("post_close", current)
            post_close_status = _json_load(self._event_status_path("post_close")) or {}
            self._refresh_private_account(current, pipeline_ok=bool(post_close_status.get("ok")))
        self._autotrade_tick(current)
        payload = self._status_payload(current)
        _write_json_atomic(self.args.status_path, payload)
        return payload

    def run_forever(self) -> int:
        self.args.status_path.parent.mkdir(parents=True, exist_ok=True)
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
    parser.add_argument("--autotrade-start-at", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_START_AT", "08:40"))
    parser.add_argument("--autotrade-start-window-end", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_START_WINDOW_END", "15:45"))
    parser.add_argument("--pipeline-max-age-minutes", type=float, default=float(os.environ.get("KIWOM_LINUX_PIPELINE_MAX_AGE_MINUTES", "240")))
    parser.add_argument("--pipeline-retry-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_PIPELINE_RETRY_SECONDS", str(DEFAULT_PIPELINE_RETRY_SECONDS))))
    parser.add_argument("--autotrade-retry-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_AUTOTRADE_RETRY_SECONDS", str(DEFAULT_AUTOTRADE_RETRY_SECONDS))))
    parser.add_argument("--poll-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_SCHEDULER_POLL_SECONDS", "30")))
    parser.add_argument("--skip-deploy", action="store_true")
    parser.add_argument("--once", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for clock in (args.pipeline_at, args.post_close_at, args.autotrade_start_at, args.autotrade_start_window_end):
        _parse_clock(clock)
    if args.pipeline_max_age_minutes <= 0 or args.pipeline_retry_seconds <= 0 or args.autotrade_retry_seconds <= 0:
        raise SystemExit("scheduler age and retry settings must be positive")
    scheduler = LinuxAutotradeScheduler(args)
    if args.once:
        print(json.dumps(scheduler.run_once(), ensure_ascii=False, indent=2))
        return 0
    return scheduler.run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
