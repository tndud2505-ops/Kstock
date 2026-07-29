"""Run private trading clocks independently from the long public-data pipeline.

This scheduler never runs the public collection or deployment pipeline. It
owns premarket weight selection, short-term autotrade recovery, preclose
current-price reranking, and long-term close/open events.
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from domains.execution.preclose_outcome_service import collect_pending_preclose_outcomes
from scripts import run_linux_autotrade_scheduler as base


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATUS_PATH = ROOT / "tmp" / "linux_trading_orchestrator.last.json"


def _clock_minutes(value: str) -> int:
    hour, minute = base._parse_clock(value)
    return hour * 60 + minute


def _minutes_now(now: datetime) -> int:
    current = now.astimezone(base.KST)
    return current.hour * 60 + current.minute


class LinuxTradingScheduler:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        delegate_args = base.parse_args(
            [
                "--project-root",
                str(args.project_root),
                "--trading-api-base",
                str(args.trading_api_base),
                "--status-path",
                str(args.status_path),
                "--skip-deploy",
            ]
        )
        delegate_args.preclose_prepare_at = args.preclose_prepare_at
        delegate_args.preclose_rerank_at = args.preclose_rerank_at
        delegate_args.preclose_submit_deadline = args.preclose_submit_deadline
        delegate_args.autotrade_start_at = args.autotrade_start_at
        delegate_args.autotrade_start_window_end = args.autotrade_start_window_end
        self.delegate = base.LinuxAutotradeScheduler(delegate_args)
        self.root = args.project_root.resolve()
        self.now = lambda: datetime.now(base.KST)
        self._status_lock = threading.Lock()
        self.runtime_status: dict[str, Any] = {
            "scheduler": "linux_trading_scheduler",
            "status": "running",
            "ok": True,
            "started_at": self.now().isoformat(timespec="seconds"),
            "last_premarket_weights": None,
            "last_longterm_close": None,
            "last_longterm_open": None,
            "last_preclose_outcome": None,
            "event_attempts": {},
        }

    def _write_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = dict(payload)
        body["heartbeat_at"] = self.now().isoformat(timespec="seconds")
        with self._status_lock:
            base._write_json_atomic(self.args.status_path, body)
        return body

    def _refresh_heartbeat(self) -> dict[str, Any]:
        with self._status_lock:
            payload = base._json_load(self.args.status_path)
            if not isinstance(payload, dict):
                payload = {
                    **self.runtime_status,
                    "now": self.now().isoformat(timespec="seconds"),
                }
            payload["heartbeat_at"] = self.now().isoformat(timespec="seconds")
            base._write_json_atomic(self.args.status_path, payload)
        return payload

    def _heartbeat_loop(self, stop_event: threading.Event) -> None:
        interval = min(30, max(5, int(self.args.poll_seconds)))
        while not stop_event.wait(interval):
            self._refresh_heartbeat()

    def _api_url(self, path: str) -> str:
        return self.args.trading_api_base.rstrip("/") + "/" + path.lstrip("/")

    def _marker(self, event: str, now: datetime) -> Path:
        return base._marker_path(self.root, event, now)

    def _retry_due(self, event: str, now: datetime) -> bool:
        attempts = self.runtime_status.setdefault("event_attempts", {})
        previous = attempts.get(event) if isinstance(attempts, dict) else None
        age = base._age_minutes(previous, now=now)
        if age is not None and age < float(self.args.retry_seconds) / 60.0:
            return False
        if isinstance(attempts, dict):
            attempts[event] = now.isoformat(timespec="seconds")
        return True

    def _premarket_weights_tick(self, now: datetime) -> None:
        if not base._truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            return
        current_minute = _minutes_now(now)
        if not (
            _clock_minutes(self.args.premarket_weights_at)
            <= current_minute
            < _clock_minutes(self.args.autotrade_start_at)
        ):
            return
        marker = self._marker("premarket_weights", now)
        if marker.is_file() or not self._retry_due("premarket_weights", now):
            return
        try:
            payload = base._response_data(
                base._http_json(
                    "POST",
                    self._api_url("api/autotrade/premarket/weights"),
                    payload={},
                    timeout_seconds=float(self.args.weights_timeout_seconds),
                )
            )
            ok = bool(payload.get("ok")) and str(payload.get("status") or "") == "ready"
            result = {
                "ok": ok,
                "at": now.isoformat(timespec="seconds"),
                "status": payload.get("status"),
                "response": payload,
            }
            self.runtime_status["last_premarket_weights"] = result
            if ok:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            self.runtime_status["last_premarket_weights"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "failed",
                "reason": str(exc)[:500],
            }

    def _longterm_close_tick(self, now: datetime) -> None:
        if not base._truthy(os.environ.get("KIWOM_LONGTERM_SCHEDULER_ENABLED", "1")):
            return
        current_minute = _minutes_now(now)
        if not (
            _clock_minutes(self.args.longterm_close_at)
            <= current_minute
            < _clock_minutes(self.args.longterm_close_window_end)
        ):
            return
        marker = self._marker("longterm_close", now)
        if marker.is_file() or not self._retry_due("longterm_close", now):
            return
        try:
            state = base._response_data(
                base._http_json("GET", self._api_url("api/longterm/state"), timeout_seconds=30)
            )
            if not bool(state.get("is_active")):
                base._http_json(
                    "POST",
                    self._api_url("api/longterm/start"),
                    payload={},
                    timeout_seconds=120,
                )
            payload = base._response_data(
                base._http_json(
                    "POST",
                    self._api_url("api/longterm/run-close-cycle"),
                    payload={},
                    timeout_seconds=float(self.args.longterm_close_timeout_seconds),
                )
            )
            ok = bool(payload.get("ran")) and str(payload.get("engine_state") or "") == "READY_FOR_NEXT_SESSION"
            result = {
                "ok": ok,
                "at": now.isoformat(timespec="seconds"),
                "status": payload.get("engine_state"),
                "response": payload,
            }
            self.runtime_status["last_longterm_close"] = result
            if ok:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            self.runtime_status["last_longterm_close"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "failed",
                "reason": str(exc)[:500],
            }

    def _longterm_open_tick(self, now: datetime) -> None:
        current_minute = _minutes_now(now)
        if not (
            _clock_minutes(self.args.longterm_open_at)
            <= current_minute
            < _clock_minutes(self.args.longterm_open_window_end)
        ):
            return
        if not (
            base._truthy(os.environ.get("KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED"))
            and base._truthy(os.environ.get("KIWOM_LONGTERM_CONFIRM_LIVE"))
        ):
            self.runtime_status["last_longterm_open"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "disabled",
                "reason": "longterm live execution requires both explicit flags",
            }
            return
        if self.delegate.pause_path.exists():
            self.runtime_status["last_longterm_open"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "paused",
                "reason": f"pause file exists: {self.delegate.pause_path}",
            }
            return
        marker = self._marker("longterm_open", now)
        if marker.is_file() or not self._retry_due("longterm_open", now):
            return
        try:
            payload = base._response_data(
                base._http_json(
                    "POST",
                    self._api_url("api/longterm/run-next-session-orders"),
                    payload={},
                    timeout_seconds=float(self.args.longterm_open_timeout_seconds),
                )
            )
            ok = bool(payload.get("ran"))
            result = {
                "ok": ok,
                "at": now.isoformat(timespec="seconds"),
                "status": payload.get("engine_state"),
                "submitted_count": int(payload.get("submitted_count") or 0),
                "rejected_count": int(payload.get("rejected_count") or 0),
                "response": payload,
            }
            self.runtime_status["last_longterm_open"] = result
            if ok:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            self.runtime_status["last_longterm_open"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "failed",
                "reason": str(exc)[:500],
            }

    def _preclose_outcome_tick(self, now: datetime) -> None:
        current_minute = _minutes_now(now)
        if not (
            _clock_minutes(self.args.preclose_outcome_at)
            <= current_minute
            < _clock_minutes(self.args.preclose_outcome_window_end)
        ):
            return
        marker = self._marker("preclose_outcome", now)
        if marker.is_file() or not self._retry_due("preclose_outcome", now):
            return
        try:
            payload = collect_pending_preclose_outcomes(project_root=self.root)
            pending_count = int(payload.get("pending_count") or 0)
            result = {
                "ok": bool(payload.get("ok")),
                "at": now.isoformat(timespec="seconds"),
                "status": "complete" if bool(payload.get("ok")) and pending_count == 0 else "pending",
                "response": payload,
            }
            self.runtime_status["last_preclose_outcome"] = result
            if result["status"] == "complete":
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            self.runtime_status["last_preclose_outcome"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "failed",
                "reason": str(exc)[:500],
            }

    def _status_payload(self, current: datetime) -> dict[str, Any]:
        return {
            **self.runtime_status,
            "now": current.isoformat(timespec="seconds"),
            "last_autotrade": self.delegate.runtime_status.get("last_autotrade"),
            "last_preclose": self.delegate.runtime_status.get("last_preclose"),
            "pause_path": str(self.delegate.pause_path),
            "autotrade_enabled": base._truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")),
            "live_confirmation_enabled": base._truthy(
                os.environ.get("KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE")
            ),
            "longterm_scheduler_enabled": base._truthy(
                os.environ.get("KIWOM_LONGTERM_SCHEDULER_ENABLED", "1")
            ),
            "longterm_live_execution_enabled": base._truthy(
                os.environ.get("KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED")
            ),
            "longterm_live_confirmation_enabled": base._truthy(
                os.environ.get("KIWOM_LONGTERM_CONFIRM_LIVE")
            ),
            "next_events": {
                "premarket_weights": base._next_kst_clock(current, self.args.premarket_weights_at).isoformat(timespec="seconds"),
                "longterm_open": base._next_kst_clock(current, self.args.longterm_open_at).isoformat(timespec="seconds"),
                "preclose_prepare": base._next_kst_clock(current, self.args.preclose_prepare_at).isoformat(timespec="seconds"),
                "preclose_rerank": base._next_kst_clock(current, self.args.preclose_rerank_at).isoformat(timespec="seconds"),
                "longterm_close": base._next_kst_clock(current, self.args.longterm_close_at).isoformat(timespec="seconds"),
                "preclose_outcome": base._next_kst_clock(current, self.args.preclose_outcome_at).isoformat(timespec="seconds"),
            },
        }

    def run_once(self, now: datetime | None = None) -> dict[str, Any]:
        current = (now or self.now()).astimezone(base.KST)
        self._write_status(self._status_payload(current))
        if current.weekday() < 5:
            self._premarket_weights_tick(current)
            self._longterm_open_tick(current)
            if (
                _clock_minutes(self.args.preclose_prepare_at)
                <= _minutes_now(current)
                < _clock_minutes(self.args.preclose_rerank_at)
            ):
                self.delegate._run_preclose_event("prepare", current)
            if (
                _clock_minutes(self.args.preclose_rerank_at)
                <= _minutes_now(current)
                < _clock_minutes(self.args.preclose_submit_deadline)
            ):
                self.delegate._run_preclose_event("rerank", current)
            self._longterm_close_tick(current)
            self._preclose_outcome_tick(current)
        self.delegate._autotrade_tick(current)
        payload = self._status_payload(current)
        return self._write_status(payload)

    def run_forever(self) -> int:
        self.args.status_path.parent.mkdir(parents=True, exist_ok=True)
        stop_event = threading.Event()
        heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            args=(stop_event,),
            name="linux-trading-scheduler-heartbeat",
            daemon=True,
        )
        heartbeat_thread.start()
        try:
            while True:
                payload = self.run_once()
                print(json.dumps({"now": payload["now"], "next_events": payload["next_events"]}, ensure_ascii=False), flush=True)
                time.sleep(max(10, int(self.args.poll_seconds)))
        finally:
            stop_event.set()
            heartbeat_thread.join(timeout=2)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--trading-api-base", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_API_BASE", "http://trading-api:8200"))
    parser.add_argument("--status-path", type=Path, default=DEFAULT_STATUS_PATH)
    parser.add_argument("--premarket-weights-at", default=os.environ.get("KIWOM_LINUX_PREMARKET_WEIGHTS_AT", "08:20"))
    parser.add_argument("--autotrade-start-at", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_START_AT", "08:40"))
    parser.add_argument("--autotrade-start-window-end", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_START_WINDOW_END", "15:45"))
    parser.add_argument("--longterm-open-at", default=os.environ.get("KIWOM_LONGTERM_OPEN_AT", "09:01"))
    parser.add_argument("--longterm-open-window-end", default=os.environ.get("KIWOM_LONGTERM_OPEN_WINDOW_END", "09:10"))
    parser.add_argument("--preclose-prepare-at", default=os.environ.get("KIWOM_LINUX_PRECLOSE_PREPARE_AT", "13:50"))
    parser.add_argument("--preclose-rerank-at", default=os.environ.get("KIWOM_LINUX_PRECLOSE_RERANK_AT", "14:40"))
    parser.add_argument("--preclose-submit-deadline", default=os.environ.get("KIWOM_LINUX_PRECLOSE_SUBMIT_DEADLINE", "15:15"))
    parser.add_argument("--longterm-close-at", default=os.environ.get("KIWOM_LONGTERM_CLOSE_AT", "18:05"))
    parser.add_argument("--longterm-close-window-end", default=os.environ.get("KIWOM_LONGTERM_CLOSE_WINDOW_END", "23:00"))
    parser.add_argument("--preclose-outcome-at", default=os.environ.get("KIWOM_PRECLOSE_OUTCOME_AT", "20:30"))
    parser.add_argument("--preclose-outcome-window-end", default=os.environ.get("KIWOM_PRECLOSE_OUTCOME_WINDOW_END", "23:30"))
    parser.add_argument("--retry-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_TRADING_RETRY_SECONDS", "120")))
    parser.add_argument("--weights-timeout-seconds", type=float, default=float(os.environ.get("KIWOM_LINUX_PREMARKET_WEIGHTS_TIMEOUT_SECONDS", "2400")))
    parser.add_argument("--longterm-open-timeout-seconds", type=float, default=float(os.environ.get("KIWOM_LONGTERM_OPEN_TIMEOUT_SECONDS", "300")))
    parser.add_argument("--longterm-close-timeout-seconds", type=float, default=float(os.environ.get("KIWOM_LONGTERM_CLOSE_TIMEOUT_SECONDS", "1800")))
    parser.add_argument("--poll-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_TRADING_POLL_SECONDS", "30")))
    parser.add_argument("--once", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for clock in (
        args.premarket_weights_at,
        args.autotrade_start_at,
        args.autotrade_start_window_end,
        args.longterm_open_at,
        args.longterm_open_window_end,
        args.preclose_prepare_at,
        args.preclose_rerank_at,
        args.preclose_submit_deadline,
        args.longterm_close_at,
        args.longterm_close_window_end,
        args.preclose_outcome_at,
        args.preclose_outcome_window_end,
    ):
        base._parse_clock(clock)
    if args.retry_seconds <= 0 or args.poll_seconds <= 0:
        raise SystemExit("scheduler retry and poll settings must be positive")
    scheduler = LinuxTradingScheduler(args)
    if args.once:
        print(json.dumps(scheduler.run_once(), ensure_ascii=False, indent=2))
        return 0
    return scheduler.run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
