"""Run private trading clocks independently from the long public-data pipeline.

This scheduler never runs the public collection or deployment pipeline. It
owns premarket weight selection, short-term autotrade recovery, preclose
current-price reranking, and long-term close/open events.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from domains.execution.preclose_outcome_service import collect_pending_preclose_outcomes
from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.promotion_policy import (
    build_atomic_promotion_decision,
    canonical_fingerprint,
    write_json_atomic,
)
from domains.strategy_parameters.runtime_profile import (
    build_checked_in_runtime_profile,
    build_runtime_profile_from_harness,
    config_fingerprint,
    validate_runtime_profile,
    write_runtime_profile_atomic,
)
from scripts.build_trading_parameter_harness_input import (
    build_and_write_trading_parameter_harness_input,
)
from scripts import run_linux_autotrade_scheduler as base
from scripts.run_trading_parameter_harness import run_harness


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATUS_PATH = ROOT / "tmp" / "linux_trading_orchestrator.last.json"
DEFAULT_HARNESS_INPUT_NAME = "trading_parameter_harness_input.json"
DEFAULT_SHORTTERM_BASE_NAME = "public_shortterm_simulation_base.json"
DEFAULT_HARNESS_REPORT_NAME = "trading_parameter_harness_latest.json"
DEFAULT_PROMOTION_ARTIFACT_NAME = "trading_parameter_promotion_latest.json"
DEFAULT_ACTIVE_PROFILE_NAME = "active_trading_parameter_profile.json"


def _clock_minutes(value: str) -> int:
    hour, minute = base._parse_clock(value)
    return hour * 60 + minute


def _minutes_now(now: datetime) -> int:
    current = now.astimezone(base.KST)
    return current.hour * 60 + current.minute


def _next_weekly_clock(now: datetime, weekday: int, value: str) -> datetime:
    current = now.astimezone(base.KST)
    hour, minute = base._parse_clock(value)
    days_ahead = (weekday - current.weekday()) % 7
    candidate = (current + timedelta(days=days_ahead)).replace(
        hour=hour,
        minute=minute,
        second=0,
        microsecond=0,
    )
    if candidate <= current:
        candidate += timedelta(days=7)
    return candidate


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
        self.harness_input_path = self._configured_path(
            args.parameter_harness_input,
            DEFAULT_HARNESS_INPUT_NAME,
        )
        self.shortterm_base_path = self._configured_path(
            args.shortterm_simulation_base,
            DEFAULT_SHORTTERM_BASE_NAME,
        )
        self.harness_report_path = self._configured_path(
            args.parameter_harness_report,
            DEFAULT_HARNESS_REPORT_NAME,
        )
        self.promotion_artifact_path = self._configured_path(
            args.parameter_promotion_artifact,
            DEFAULT_PROMOTION_ARTIFACT_NAME,
        )
        self.active_profile_path = self._configured_path(
            args.active_parameter_profile,
            DEFAULT_ACTIVE_PROFILE_NAME,
        )
        self.now = lambda: datetime.now(base.KST)
        self._status_lock = threading.Lock()
        self.runtime_status: dict[str, Any] = {
            "scheduler": "linux_trading_scheduler",
            "status": "running",
            "ok": True,
            "started_at": self.now().isoformat(timespec="seconds"),
            "last_premarket_weights": None,
            "last_weekly_parameter_cache": None,
            "last_longterm_review_capture": None,
            "last_longterm_close": None,
            "last_longterm_open": None,
            "last_preclose_outcome": None,
            "event_attempts": {},
        }

    def _configured_path(
        self,
        configured: Path | None,
        default_name: str,
    ) -> Path:
        if configured is None:
            return self.root / "cache" / default_name
        path = Path(configured)
        return path if path.is_absolute() else self.root / path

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

    @staticmethod
    def _read_object(path: Path) -> dict[str, Any]:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError(f"JSON object required: {path}")
        return value

    def _rejected_harness_report(
        self,
        *,
        now: datetime,
        reason: str,
        simulation_status: str,
        detail: str | None = None,
    ) -> dict[str, Any]:
        config = load_premarket_parameter_config()
        resolved_config_fingerprint = config_fingerprint(config)
        lane_results = {
            lane: {
                "scope": lane,
                "status": "rejected",
                "shadow_eligible": False,
                "auto_live_allowed": False,
                "profile_payload": None,
                "profile_fingerprint": None,
                "blockers": [{"code": reason}],
                "auto_live_blockers": [],
                "metrics": {},
            }
            for lane in ("shortterm", "longterm")
        }
        generated_at = now.isoformat(timespec="seconds")
        promotion_artifact = build_atomic_promotion_decision(
            policy_key=str(config.get("policy_key") or ""),
            generated_at=generated_at,
            config_fingerprint=resolved_config_fingerprint,
            shortterm=lane_results["shortterm"],
            longterm=lane_results["longterm"],
        )
        evidence_fingerprint = canonical_fingerprint(
            {
                "session_date": now.date().isoformat(),
                "reason": reason,
                "detail": detail,
            }
        )
        automatic_promotion = {
            "status": "rejected",
            "live_apply_allowed": False,
            "blockers": [
                *promotion_artifact["blockers"],
                *promotion_artifact["auto_live_blockers"],
            ],
            "config_fingerprint": resolved_config_fingerprint,
            "evidence_fingerprint": evidence_fingerprint,
            "lanes": {
                lane: {
                    "eligible": False,
                    "selected_profile": None,
                    "selected_profile_fingerprint": None,
                    "status": "rejected",
                    "blockers": lane_results[lane]["blockers"],
                    "auto_live_blockers": [],
                    "metrics": {},
                }
                for lane in ("shortterm", "longterm")
            },
        }
        return {
            "schema_version": 1,
            "generated_at": generated_at,
            "scheduler_session_date": now.date().isoformat(),
            "status": "needs_evidence",
            "scheduler_simulation_status": simulation_status,
            "simulation_detail": detail,
            "live_apply_allowed": False,
            "promotion_allowed": False,
            "config_policy_key": str(config.get("policy_key") or ""),
            "config_fingerprint": resolved_config_fingerprint,
            "evidence_fingerprints": {
                "combined": evidence_fingerprint,
            },
            "evidence_counts": {
                "shortterm_observations": 0,
                "longterm_observations": 0,
            },
            "promotion_blockers": automatic_promotion["blockers"],
            "automatic_promotion": automatic_promotion,
            "promotion_artifact": promotion_artifact,
            "safety": {
                "real_account_touched": False,
                "orders_sent": False,
                "deployment_performed": False,
            },
        }

    @staticmethod
    def _file_fingerprint(path: Path) -> str | None:
        if not path.is_file():
            return None
        digest = hashlib.sha256()
        try:
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError as exc:
            return f"unreadable:{type(exc).__name__}"
        return digest.hexdigest()

    def _current_scheduler_inputs(self) -> dict[str, Any]:
        harness_fingerprint = self._file_fingerprint(
            self.harness_input_path
        )
        shortterm_fingerprint = self._file_fingerprint(
            self.shortterm_base_path
        )
        return {
            "harness_input_used": harness_fingerprint is not None,
            "shortterm_base_used": shortterm_fingerprint is not None,
            "harness_input_fingerprint": harness_fingerprint,
            "shortterm_base_fingerprint": shortterm_fingerprint,
            "evidence_fingerprint": canonical_fingerprint(
                {
                    "harness_input": harness_fingerprint,
                    "shortterm_base": shortterm_fingerprint,
                }
            ),
        }

    def _existing_premarket_profile(
        self,
        now: datetime,
        *,
        scheduler_inputs: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not (
            self.active_profile_path.is_file()
            and self.harness_report_path.is_file()
            and self.promotion_artifact_path.is_file()
        ):
            return None
        try:
            profile = validate_runtime_profile(
                self._read_object(self.active_profile_path),
                expected_session_date=now.date(),
            )
            report = self._read_object(self.harness_report_path)
            self._read_object(self.promotion_artifact_path)
            report_inputs = report.get("scheduler_inputs")
            if (
                Path(str(profile.get("source_report") or "")).resolve()
                != self.harness_report_path.resolve()
                or not isinstance(report_inputs, dict)
                or str(
                    scheduler_inputs.get("evidence_fingerprint") or ""
                )
                != str(
                    report_inputs.get("evidence_fingerprint") or ""
                )
            ):
                return None
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            return None
        return self._profile_preparation_summary(
            report=report,
            profile=profile,
            reused=True,
            refresh_mode=str(
                profile.get("parameter_refresh_mode")
                or report.get("scheduler_refresh_mode")
                or "full_search"
            ),
        )

    def _profile_preparation_summary(
        self,
        *,
        report: dict[str, Any],
        profile: dict[str, Any],
        reused: bool,
        refresh_mode: str,
    ) -> dict[str, Any]:
        fallback_reasons = [
            str(reason)
            for reason in list(profile.get("fallback_reasons") or [])
            if str(reason)
        ]
        scheduler_inputs = (
            report.get("scheduler_inputs")
            if isinstance(report.get("scheduler_inputs"), dict)
            else {}
        )
        return {
            "ok": True,
            "simulation_status": str(
                report.get("scheduler_simulation_status")
                or report.get("status")
                or "unknown"
            ),
            "harness_status": str(report.get("status") or "unknown"),
            "profile_status": str(profile.get("status") or "unknown"),
            "profile_fingerprint": str(
                profile.get("profile_fingerprint") or ""
            ),
            "fallback_used": bool(profile.get("fallback_used")),
            "fallback_reasons": fallback_reasons,
            "reused": reused,
            "parameter_refresh_mode": refresh_mode,
            "daily_policy_refresh": (
                "premarket_api_current_market_and_account"
            ),
            "weekly_search_date": str(
                profile.get("weekly_search_date")
                or report.get("scheduler_weekly_search_date")
                or ""
            ),
            "harness_input_used": bool(
                scheduler_inputs.get("harness_input_used")
            ),
            "shortterm_base_used": bool(
                scheduler_inputs.get("shortterm_base_used")
            ),
            "harness_report_path": str(self.harness_report_path),
            "promotion_artifact_path": str(self.promotion_artifact_path),
            "active_profile_path": str(self.active_profile_path),
        }

    def _reusable_weekly_report(
        self,
        *,
        now: datetime,
        scheduler_inputs: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not (
            self.harness_report_path.is_file()
            and self.promotion_artifact_path.is_file()
        ):
            return None
        try:
            report = self._read_object(self.harness_report_path)
            self._read_object(self.promotion_artifact_path)
            weekly_search_date = datetime.fromisoformat(
                str(
                    report.get("scheduler_weekly_search_date")
                    or report.get("scheduler_session_date")
                    or ""
                )
            ).date()
            age_days = (now.date() - weekly_search_date).days
            prior_inputs = report.get("scheduler_inputs")
            same_evidence = bool(
                isinstance(prior_inputs, dict)
                and str(prior_inputs.get("evidence_fingerprint") or "")
                == str(scheduler_inputs.get("evidence_fingerprint") or "")
            )
            if (
                age_days < 0
                or age_days >= 7
                or not same_evidence
                or not isinstance(report.get("promotion_artifact"), dict)
            ):
                return None
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
        ):
            return None
        return report

    def prepare_weekly_parameter_cache(
        self,
        now: datetime | None = None,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        """Run the expensive search outside the market-start critical path."""

        current = (now or self.now()).astimezone(base.KST)
        input_builder: dict[str, Any]
        try:
            built_input = build_and_write_trading_parameter_harness_input(
                output_path=self.harness_input_path,
                shortterm_base_path=self.shortterm_base_path,
                longterm_review_log_path=self.root
                / "cache"
                / "longterm_review_log.json",
                daily_cache_dir=self.root / "cache" / "daily",
                orders_path=self.root / "cache" / "orders.json",
                positions_path=self.root / "cache" / "positions.json",
                embed_shortterm_observations=False,
            )
            builder_evidence = (
                built_input.get("builder_evidence")
                if isinstance(built_input.get("builder_evidence"), dict)
                else {}
            )
            input_builder = {
                "status": str(built_input.get("status") or "unknown"),
                "observation_counts": dict(
                    builder_evidence.get("observation_counts") or {}
                ),
                "blocker_count": len(
                    list(builder_evidence.get("blockers") or [])
                ),
                "shortterm_observations_embedded": bool(
                    builder_evidence.get("shortterm_observations_embedded")
                ),
            }
        except Exception as exc:
            input_builder = {
                "status": "failed",
                "reason": f"{type(exc).__name__}: {str(exc)[:400]}",
            }
        scheduler_inputs = self._current_scheduler_inputs()
        if not force:
            reusable = self._reusable_weekly_report(
                now=current,
                scheduler_inputs=scheduler_inputs,
            )
            if reusable is not None:
                return {
                    "ok": True,
                    "status": "reused",
                    "weekly_search_date": str(
                        reusable.get("scheduler_weekly_search_date") or ""
                    ),
                    "simulation_status": str(
                        reusable.get("scheduler_simulation_status")
                        or reusable.get("status")
                        or "unknown"
                    ),
                    "harness_report_path": str(self.harness_report_path),
                    "promotion_artifact_path": str(
                        self.promotion_artifact_path
                    ),
                }

        harness_input_exists = bool(scheduler_inputs["harness_input_used"])
        shortterm_base_exists = bool(scheduler_inputs["shortterm_base_used"])
        weekly_run_failed = False
        if input_builder["status"] == "failed":
            weekly_run_failed = True
            report = self._rejected_harness_report(
                now=current,
                reason="parameter_harness_input_build_failed",
                simulation_status="failed_input_build",
                detail=str(input_builder.get("reason") or ""),
            )
        elif not harness_input_exists and not shortterm_base_exists:
            report = self._rejected_harness_report(
                now=current,
                reason="parameter_harness_inputs_missing",
                simulation_status="skipped_no_inputs",
            )
        else:
            try:
                harness_payload = (
                    self._read_object(self.harness_input_path)
                    if harness_input_exists
                    else {}
                )
                report = run_harness(
                    harness_payload,
                    shortterm_base_path=(
                        self.shortterm_base_path
                        if shortterm_base_exists
                        and not input_builder.get(
                            "shortterm_observations_embedded"
                        )
                        else None
                    ),
                )
                report["scheduler_simulation_status"] = str(
                    report.get("status") or "unknown"
                )
            except Exception as exc:
                weekly_run_failed = True
                report = self._rejected_harness_report(
                    now=current,
                    reason="parameter_harness_execution_failed",
                    simulation_status="failed",
                    detail=f"{type(exc).__name__}: {str(exc)[:400]}",
                )

        promotion_artifact = report.get("promotion_artifact")
        if not isinstance(promotion_artifact, dict):
            weekly_run_failed = True
            report = self._rejected_harness_report(
                now=current,
                reason="parameter_promotion_artifact_missing",
                simulation_status="failed_contract",
            )
            promotion_artifact = report["promotion_artifact"]

        report["scheduler_session_date"] = current.date().isoformat()
        report["scheduler_weekly_search_date"] = current.date().isoformat()
        report["scheduler_refresh_mode"] = "weekly_precomputed"
        report["scheduler_inputs"] = scheduler_inputs
        report["scheduler_input_builder"] = input_builder
        write_json_atomic(self.harness_report_path, report)
        write_json_atomic(self.promotion_artifact_path, promotion_artifact)
        input_build_ok = (
            input_builder["status"] != "failed"
            and not weekly_run_failed
        )
        return {
            "ok": input_build_ok,
            "status": "computed" if input_build_ok else "failed",
            "weekly_search_date": current.date().isoformat(),
            "simulation_status": str(
                report.get("scheduler_simulation_status")
                or report.get("status")
                or "unknown"
            ),
            "input_builder": input_builder,
            "harness_report_path": str(self.harness_report_path),
            "promotion_artifact_path": str(self.promotion_artifact_path),
        }

    def _prepare_premarket_runtime_profile(
        self,
        now: datetime,
    ) -> dict[str, Any]:
        scheduler_inputs = self._current_scheduler_inputs()
        existing = self._existing_premarket_profile(
            now,
            scheduler_inputs=scheduler_inputs,
        )
        if existing is not None:
            return existing

        report = self._reusable_weekly_report(
            now=now,
            scheduler_inputs=scheduler_inputs,
        )
        refresh_mode = (
            "weekly_reused"
            if report is not None
            else "premarket_safe_fallback"
        )
        if report is None:
            config = load_premarket_parameter_config()
            profile = build_checked_in_runtime_profile(
                config=config,
                session_date=now.date(),
                generated_at=now,
                fallback_reasons=[
                    "weekly_parameter_cache_missing_stale_or_changed"
                ],
            )
            profile["parameter_refresh_mode"] = refresh_mode
            profile["weekly_search_date"] = ""
            write_runtime_profile_atomic(
                profile,
                path=self.active_profile_path,
            )
            return self._profile_preparation_summary(
                report={
                    "status": "needs_evidence",
                    "scheduler_simulation_status": (
                        "skipped_no_reusable_weekly_cache"
                    ),
                    "scheduler_inputs": scheduler_inputs,
                },
                profile=profile,
                reused=False,
                refresh_mode=refresh_mode,
            )

        profile = build_runtime_profile_from_harness(
            report,
            session_date=now.date(),
            generated_at=now,
            source_report=str(self.harness_report_path),
        )
        profile["parameter_refresh_mode"] = refresh_mode
        profile["weekly_search_date"] = str(
            report.get("scheduler_weekly_search_date")
            or report.get("scheduler_session_date")
            or now.date().isoformat()
        )
        write_runtime_profile_atomic(
            profile,
            path=self.active_profile_path,
        )
        return self._profile_preparation_summary(
            report=report,
            profile=profile,
            reused=False,
            refresh_mode=refresh_mode,
        )

    def _prepare_safe_same_session_catchup_profile(
        self,
        now: datetime,
    ) -> dict[str, Any]:
        """Apply the complete fallback without delaying a late engine start."""

        config = load_premarket_parameter_config()
        refresh_mode = "same_session_safe_fallback"
        profile = build_checked_in_runtime_profile(
            config=config,
            session_date=now.date(),
            generated_at=now,
            fallback_reasons=["premarket_event_missed_safe_fallback"],
        )
        profile["parameter_refresh_mode"] = refresh_mode
        profile["weekly_search_date"] = now.date().isoformat()
        write_runtime_profile_atomic(
            profile,
            path=self.active_profile_path,
        )
        return self._profile_preparation_summary(
            report={
                "status": "needs_evidence",
                "scheduler_simulation_status": "skipped_missed_window",
                "scheduler_weekly_search_date": now.date().isoformat(),
                "scheduler_inputs": self._current_scheduler_inputs(),
            },
            profile=profile,
            reused=False,
            refresh_mode=refresh_mode,
        )

    def _weekly_parameter_cache_tick(self, now: datetime) -> None:
        if now.astimezone(base.KST).weekday() != 6:
            return
        current_minute = _minutes_now(now)
        if not (
            _clock_minutes(self.args.weekly_parameter_search_at)
            <= current_minute
            < _clock_minutes(self.args.weekly_parameter_search_window_end)
        ):
            return
        marker = self._marker("weekly_parameter_cache", now)
        if marker.is_file() or not self._retry_due(
            "weekly_parameter_cache",
            now,
        ):
            return
        try:
            result = self.prepare_weekly_parameter_cache(now, force=True)
            self.runtime_status["last_weekly_parameter_cache"] = {
                **result,
                "at": now.isoformat(timespec="seconds"),
            }
            if bool(result.get("ok")):
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(
                    f"{now.isoformat(timespec='seconds')}\n",
                    encoding="utf-8",
                )
        except Exception as exc:
            self.runtime_status["last_weekly_parameter_cache"] = {
                "ok": False,
                "status": "failed",
                "at": now.isoformat(timespec="seconds"),
                "reason": str(exc)[:500],
            }

    def _premarket_weights_tick(self, now: datetime) -> None:
        if not base._truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            return
        current_minute = _minutes_now(now)
        premarket_minute = _clock_minutes(self.args.premarket_weights_at)
        autotrade_start_minute = _clock_minutes(self.args.autotrade_start_at)
        if not (
            premarket_minute
            <= current_minute
            < _clock_minutes(self.args.autotrade_start_window_end)
        ):
            return
        marker = self._marker("premarket_weights", now)
        if marker.is_file() or not self._retry_due("premarket_weights", now):
            return
        try:
            profile_preparation = (
                self._prepare_safe_same_session_catchup_profile(now)
                if current_minute >= autotrade_start_minute
                else self._prepare_premarket_runtime_profile(now)
            )
            payload = base._response_data(
                base._http_json(
                    "POST",
                    self._api_url("api/autotrade/premarket/weights"),
                    payload={},
                    timeout_seconds=float(self.args.weights_timeout_seconds),
                )
            )
            api_status = str(payload.get("status") or "")
            ok = bool(payload.get("ok")) and api_status == "ready"
            prepared_fingerprint = str(
                profile_preparation["profile_fingerprint"]
            )
            consumer_fingerprint = str(
                payload.get("runtime_parameter_profile_fingerprint")
                or payload.get("profile_fingerprint")
                or ""
            )
            if ok and consumer_fingerprint != prepared_fingerprint:
                raise RuntimeError(
                    "trading API consumer profile fingerprint does not match "
                    "the prepared runtime profile"
                )
            result = {
                "ok": ok,
                "at": now.isoformat(timespec="seconds"),
                "status": api_status,
                "response": payload,
                "automatic_simulation_status": profile_preparation[
                    "simulation_status"
                ],
                "profile_status": profile_preparation["profile_status"],
                "profile_fingerprint": profile_preparation[
                    "profile_fingerprint"
                ],
                "consumer_profile_fingerprint": (
                    consumer_fingerprint or None
                ),
                "fallback_used": profile_preparation["fallback_used"],
                "fallback_reasons": profile_preparation["fallback_reasons"],
                "parameter_refresh_mode": profile_preparation[
                    "parameter_refresh_mode"
                ],
                "weekly_search_date": profile_preparation[
                    "weekly_search_date"
                ],
                "daily_policy_refresh": profile_preparation[
                    "daily_policy_refresh"
                ],
                "runtime_profile": profile_preparation,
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
        review_marker = self._marker("longterm_review_capture", now)
        if not review_marker.is_file() and self._retry_due(
            "longterm_review_capture", now
        ):
            try:
                review_capture = base._response_data(
                    base._http_json(
                        "POST",
                        self._api_url("api/longterm/reviews/capture"),
                        payload={
                            "note": "scheduled close-cycle PIT evidence",
                            "capture_all_eligible": True,
                            "scheduled_auto_capture": True,
                            "force_refresh_board": True,
                        },
                        timeout_seconds=float(
                            self.args.longterm_close_timeout_seconds
                        ),
                    )
                )
                provenance = (
                    review_capture.get("provenance")
                    if isinstance(review_capture.get("provenance"), dict)
                    else {}
                )
                candidate_count = int(
                    review_capture.get("candidate_count") or 0
                )
                eligible_candidate_count = int(
                    review_capture.get("eligible_candidate_count") or 0
                )
                captured_membership_count = int(
                    review_capture.get(
                        "captured_eligible_membership_count"
                    )
                    or 0
                )
                evidence_ready_candidate_count = int(
                    review_capture.get("evidence_ready_candidate_count")
                    or 0
                )
                capture_ok = bool(
                    provenance.get("verification_status") == "verified"
                    and provenance.get("lookahead_free") is True
                    and review_capture.get("snapshot_stale") is False
                    and str(
                        review_capture.get("evidence_session_date") or ""
                    ).strip()
                    and review_capture.get("capture_policy")
                    == "all_dynamic_outcome_eligible_candidates"
                    and candidate_count > 0
                    and candidate_count == eligible_candidate_count
                    and candidate_count == captured_membership_count
                    and candidate_count == evidence_ready_candidate_count
                    and int(
                        review_capture.get(
                            "position_engine_context_blocked_count"
                        )
                        or 0
                    )
                    == 0
                    and int(
                        review_capture.get(
                            "evidence_blocked_candidate_count"
                        )
                        or 0
                    )
                    == 0
                )
                self.runtime_status["last_longterm_review_capture"] = {
                    "ok": capture_ok,
                    "at": now.isoformat(timespec="seconds"),
                    "status": (
                        "captured" if capture_ok else "evidence_blocked"
                    ),
                    "response": review_capture,
                }
                if capture_ok:
                    review_marker.parent.mkdir(
                        parents=True, exist_ok=True
                    )
                    review_marker.write_text(
                        f"{now.isoformat(timespec='seconds')}\n",
                        encoding="utf-8",
                    )
            except Exception as exc:
                self.runtime_status["last_longterm_review_capture"] = {
                    "ok": False,
                    "at": now.isoformat(timespec="seconds"),
                    "status": "failed",
                    "reason": str(exc)[:500],
                }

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
            close_completed = bool(
                (
                    payload.get("ran")
                    and str(payload.get("engine_state") or "")
                    == "READY_FOR_NEXT_SESSION"
                )
                or (
                    not payload.get("ran")
                    and str(payload.get("reason") or "")
                    == "rebalance_interval_not_reached"
                    and str(payload.get("engine_state") or "") == "RUNNING"
                )
            )
            ok = close_completed
            result = {
                "ok": ok,
                "at": now.isoformat(timespec="seconds"),
                "status": payload.get("engine_state"),
                "response": payload,
                "review_capture": self.runtime_status.get(
                    "last_longterm_review_capture"
                ),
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
                "weekly_parameter_search": _next_weekly_clock(
                    current,
                    6,
                    self.args.weekly_parameter_search_at,
                ).isoformat(timespec="seconds"),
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
        self._weekly_parameter_cache_tick(current)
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
    parser.add_argument(
        "--parameter-harness-input",
        type=Path,
        default=(
            Path(os.environ["KIWOM_TRADING_PARAMETER_HARNESS_INPUT"])
            if os.environ.get("KIWOM_TRADING_PARAMETER_HARNESS_INPUT")
            else None
        ),
    )
    parser.add_argument(
        "--shortterm-simulation-base",
        type=Path,
        default=(
            Path(os.environ["KIWOM_SHORTTERM_SIMULATION_BASE"])
            if os.environ.get("KIWOM_SHORTTERM_SIMULATION_BASE")
            else None
        ),
    )
    parser.add_argument(
        "--parameter-harness-report",
        type=Path,
        default=(
            Path(os.environ["KIWOM_TRADING_PARAMETER_HARNESS_REPORT"])
            if os.environ.get("KIWOM_TRADING_PARAMETER_HARNESS_REPORT")
            else None
        ),
    )
    parser.add_argument(
        "--parameter-promotion-artifact",
        type=Path,
        default=(
            Path(os.environ["KIWOM_TRADING_PARAMETER_PROMOTION_ARTIFACT"])
            if os.environ.get("KIWOM_TRADING_PARAMETER_PROMOTION_ARTIFACT")
            else None
        ),
    )
    parser.add_argument(
        "--active-parameter-profile",
        type=Path,
        default=(
            Path(os.environ["KIWOM_ACTIVE_TRADING_PARAMETER_PROFILE"])
            if os.environ.get("KIWOM_ACTIVE_TRADING_PARAMETER_PROFILE")
            else None
        ),
    )
    parser.add_argument("--premarket-weights-at", default=os.environ.get("KIWOM_LINUX_PREMARKET_WEIGHTS_AT", "08:20"))
    parser.add_argument("--weekly-parameter-search-at", default=os.environ.get("KIWOM_WEEKLY_PARAMETER_SEARCH_AT", "07:00"))
    parser.add_argument("--weekly-parameter-search-window-end", default=os.environ.get("KIWOM_WEEKLY_PARAMETER_SEARCH_WINDOW_END", "12:00"))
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
    parser.add_argument(
        "--prepare-weekly-parameter-cache",
        action="store_true",
        help=(
            "run the expensive weekly parameter search and exit without "
            "calling trading APIs or starting the scheduler"
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for clock in (
        args.weekly_parameter_search_at,
        args.weekly_parameter_search_window_end,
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
    if args.prepare_weekly_parameter_cache:
        print(
            json.dumps(
                scheduler.prepare_weekly_parameter_cache(force=True),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.once:
        print(json.dumps(scheduler.run_once(), ensure_ascii=False, indent=2))
        return 0
    return scheduler.run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
