from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts import run_linux_trading_scheduler as scheduler_module


KST = timezone(timedelta(hours=9))


def _scheduler(root: Path) -> scheduler_module.LinuxTradingScheduler:
    args = scheduler_module.parse_args(
        [
            "--project-root",
            str(root),
            "--status-path",
            str(root / "tmp" / "linux_trading_orchestrator.last.json"),
        ]
    )
    scheduler = scheduler_module.LinuxTradingScheduler(args)
    scheduler.delegate._autotrade_tick = lambda now: None
    return scheduler


class LinuxTradingSchedulerTests(unittest.TestCase):
    def test_weekly_cache_builds_fresh_input_before_running_harness(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.shortterm_base_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            built_payload = {
                "status": "needs_evidence",
                "shortterm_observations": [],
                "longterm_observations": [],
                "builder_evidence": {
                    "observation_counts": {"shortterm": 0, "longterm": 0},
                    "blockers": [{"code": "fixture_incomplete"}],
                    "shortterm_observations_embedded": False,
                },
            }

            def fake_build(**kwargs):
                output = Path(kwargs["output_path"])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(built_payload), encoding="utf-8")
                return built_payload

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                side_effect=fake_build,
            ) as builder, mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value=scheduler._rejected_harness_report(
                    now=datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    reason="fixture_incomplete",
                    simulation_status="needs_evidence",
                ),
            ) as harness:
                result = scheduler.prepare_weekly_parameter_cache(
                    datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    force=True,
                )

            builder.assert_called_once()
            harness.assert_called_once()
            self.assertEqual(
                harness.call_args.kwargs["shortterm_base_path"],
                scheduler.shortterm_base_path,
            )
            self.assertEqual(result["input_builder"]["status"], "needs_evidence")
            self.assertEqual(result["input_builder"]["blocker_count"], 1)
            report = json.loads(
                scheduler.harness_report_path.read_text(encoding="utf-8")
            )
            self.assertEqual(
                report["scheduler_input_builder"]["status"],
                "needs_evidence",
            )

    def test_weekly_cache_never_reuses_old_input_after_builder_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text(
                json.dumps({"shortterm_observations": [{"session": "old"}]}),
                encoding="utf-8",
            )

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                side_effect=RuntimeError("builder failed"),
            ), mock.patch.object(scheduler_module, "run_harness") as harness:
                result = scheduler.prepare_weekly_parameter_cache(
                    datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    force=True,
                )

            harness.assert_not_called()
            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["simulation_status"], "failed_input_build")
            self.assertEqual(result["input_builder"]["status"], "failed")
            report = json.loads(
                scheduler.harness_report_path.read_text(encoding="utf-8")
            )
            self.assertFalse(report["live_apply_allowed"])
            self.assertEqual(
                report["promotion_blockers"][0]["code"],
                "parameter_harness_input_build_failed",
            )

    def test_weekly_tick_retries_when_input_builder_failed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            marker = scheduler._marker("weekly_parameter_cache", now)
            with mock.patch.object(
                scheduler,
                "prepare_weekly_parameter_cache",
                return_value={"ok": False, "status": "failed"},
            ):
                scheduler._weekly_parameter_cache_tick(now)

            self.assertFalse(marker.exists())
            self.assertEqual(
                scheduler.runtime_status["last_weekly_parameter_cache"]["status"],
                "failed",
            )

    def test_weekly_cache_reports_failure_when_harness_raises(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            built_payload = {
                "status": "needs_evidence",
                "shortterm_observations": [],
                "longterm_observations": [],
                "builder_evidence": {
                    "observation_counts": {"shortterm": 0, "longterm": 0},
                    "blockers": [],
                    "shortterm_observations_embedded": True,
                },
            }

            def fake_build(**kwargs):
                output = Path(kwargs["output_path"])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(built_payload), encoding="utf-8")
                return built_payload

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                side_effect=fake_build,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
                side_effect=RuntimeError("harness failed"),
            ):
                result = scheduler.prepare_weekly_parameter_cache(
                    datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    force=True,
                )

            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["simulation_status"], "failed")
            report = json.loads(
                scheduler.harness_report_path.read_text(encoding="utf-8")
            )
            self.assertFalse(report["live_apply_allowed"])
            self.assertEqual(
                report["promotion_blockers"][0]["code"],
                "parameter_harness_execution_failed",
            )

    def test_weekly_cache_reports_failure_without_promotion_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            built_payload = {
                "status": "needs_evidence",
                "shortterm_observations": [],
                "longterm_observations": [],
                "builder_evidence": {
                    "observation_counts": {"shortterm": 0, "longterm": 0},
                    "blockers": [],
                    "shortterm_observations_embedded": True,
                },
            }

            def fake_build(**kwargs):
                output = Path(kwargs["output_path"])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(built_payload), encoding="utf-8")
                return built_payload

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                side_effect=fake_build,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value={"status": "validated"},
            ):
                result = scheduler.prepare_weekly_parameter_cache(
                    datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    force=True,
                )

            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["simulation_status"], "failed_contract")

    def test_heartbeat_refresh_preserves_runtime_evidence_during_long_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.now = lambda: datetime(2026, 7, 20, 13, 55, tzinfo=KST)
            scheduler.args.status_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.args.status_path.write_text(
                json.dumps(
                    {
                        "scheduler": "linux_trading_scheduler",
                        "status": "running",
                        "last_preclose": {"phase": "prepare", "status": "running"},
                    }
                ),
                encoding="utf-8",
            )

            payload = scheduler._refresh_heartbeat()

            self.assertEqual(payload["heartbeat_at"], "2026-07-20T13:55:00+09:00")
            self.assertEqual(payload["last_preclose"]["phase"], "prepare")
            persisted = json.loads(scheduler.args.status_path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["last_preclose"]["status"], "running")

    def test_status_payload_keeps_authority_flags_available_before_long_event_finishes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            current = datetime(2026, 7, 20, 13, 50, tzinfo=KST)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "0",
                    "KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED": "0",
                    "KIWOM_LONGTERM_CONFIRM_LIVE": "0",
                },
                clear=False,
            ):
                payload = scheduler._status_payload(current)

            self.assertTrue(payload["autotrade_enabled"])
            self.assertFalse(payload["live_confirmation_enabled"])
            self.assertFalse(payload["longterm_live_execution_enabled"])
            self.assertEqual(
                payload["next_events"]["preclose_prepare"],
                "2026-07-21T13:50:00+09:00",
            )

    def test_premarket_weights_run_independently_before_autotrade_start(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            calls: list[str] = []

            def fake_http(method: str, url: str, **_kwargs):
                self.assertTrue(scheduler.active_profile_path.is_file())
                calls.append(f"{method} {url}")
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": profile["profile_fingerprint"],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(scheduler_module.base, "_http_json", side_effect=fake_http):
                payload = scheduler.run_once(datetime(2026, 7, 20, 8, 20, tzinfo=KST))

            self.assertTrue(payload["last_premarket_weights"]["ok"])
            self.assertEqual(
                calls,
                ["POST http://trading-api:8200/api/autotrade/premarket/weights"],
            )
            self.assertEqual(
                payload["last_premarket_weights"][
                    "automatic_simulation_status"
                ],
                "skipped_no_reusable_weekly_cache",
            )
            self.assertTrue(payload["last_premarket_weights"]["fallback_used"])
            self.assertEqual(
                len(payload["last_premarket_weights"]["profile_fingerprint"]),
                64,
            )
            self.assertFalse(scheduler.harness_report_path.exists())
            self.assertFalse(scheduler.promotion_artifact_path.exists())

    def test_premarket_weights_retry_until_staged_weights_are_applied(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            marker = scheduler._marker("premarket_weights", datetime(2026, 7, 20, 8, 20, tzinfo=KST))
            statuses = iter(("staged", "ready"))

            def fake_http(*_args, **_kwargs):
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                return {
                    "data": {
                        "ok": True,
                        "status": next(statuses),
                        "profile_fingerprint": profile["profile_fingerprint"],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                staged = scheduler.run_once(datetime(2026, 7, 20, 8, 20, tzinfo=KST))
                marker_after_staged = marker.is_file()
                applied = scheduler.run_once(datetime(2026, 7, 20, 8, 22, tzinfo=KST))
                marker_after_ready = marker.is_file()

            self.assertFalse(staged["last_premarket_weights"]["ok"])
            self.assertEqual(staged["last_premarket_weights"]["status"], "staged")
            self.assertFalse(marker_after_staged)
            self.assertTrue(applied["last_premarket_weights"]["ok"])
            self.assertEqual(applied["last_premarket_weights"]["status"], "ready")
            self.assertTrue(marker_after_ready)
            self.assertFalse(
                applied["last_premarket_weights"]["runtime_profile"]["reused"]
            )

    def test_premarket_never_runs_expensive_harness_when_weekly_cache_is_missing(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            harness_payload = {
                "shortterm_observations": [],
                "longterm_observations": [],
            }
            scheduler.harness_input_path.write_text(
                json.dumps(harness_payload),
                encoding="utf-8",
            )
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as run_harness, mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=lambda *_args, **_kwargs: {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": json.loads(
                            scheduler.active_profile_path.read_text(
                                encoding="utf-8"
                            )
                        )["profile_fingerprint"],
                    }
                },
            ):
                payload = scheduler.run_once(now)

            run_harness.assert_not_called()
            result = payload["last_premarket_weights"]
            self.assertTrue(result["ok"])
            self.assertEqual(result["profile_status"], "fallback_applied")
            self.assertTrue(result["fallback_used"])
            self.assertIn(
                "weekly_parameter_cache_missing_stale_or_changed",
                result["fallback_reasons"],
            )
            self.assertEqual(
                result["parameter_refresh_mode"],
                "premarket_safe_fallback",
            )
            persisted = json.loads(
                scheduler.active_profile_path.read_text(encoding="utf-8")
            )
            self.assertEqual(
                persisted["profile_fingerprint"],
                result["profile_fingerprint"],
            )

    def test_invalid_weekly_input_is_not_parsed_on_market_start_path(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            scheduler.harness_input_path.write_text(
                "{invalid-json",
                encoding="utf-8",
            )
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            marker = scheduler._marker("premarket_weights", now)

            def fake_http(method: str, url: str, **_kwargs):
                self.assertTrue(scheduler.active_profile_path.is_file())
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": profile["profile_fingerprint"],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                payload = scheduler.run_once(now)

            result = payload["last_premarket_weights"]
            self.assertTrue(result["ok"])
            self.assertEqual(
                result["automatic_simulation_status"],
                "skipped_no_reusable_weekly_cache",
            )
            self.assertEqual(result["profile_status"], "fallback_applied")
            self.assertIn(
                "weekly_parameter_cache_missing_stale_or_changed",
                result["fallback_reasons"],
            )
            self.assertTrue(marker.is_file())

    def test_missed_premarket_window_applies_safe_fallback_before_autotrade_start(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 8, 41, tzinfo=KST)
            events: list[str] = []

            def fake_http(*_args, **_kwargs):
                events.append("profile_applied")
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": profile["profile_fingerprint"],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as run_harness, mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ), mock.patch.object(
                scheduler.delegate,
                "_autotrade_tick",
                side_effect=lambda _now: events.append("autotrade_start"),
            ):
                payload = scheduler.run_once(now)

            result = payload["last_premarket_weights"]
            self.assertEqual(events, ["profile_applied", "autotrade_start"])
            self.assertTrue(result["ok"])
            self.assertEqual(
                result["automatic_simulation_status"],
                "skipped_missed_window",
            )
            self.assertEqual(result["profile_status"], "fallback_applied")
            self.assertEqual(
                result["parameter_refresh_mode"],
                "same_session_safe_fallback",
            )
            self.assertIn(
                "premarket_event_missed_safe_fallback",
                result["fallback_reasons"],
            )
            self.assertTrue(scheduler._marker("premarket_weights", now).is_file())
            run_harness.assert_not_called()

    def test_ready_api_fingerprint_mismatch_does_not_create_premarket_marker(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                return_value={
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": "f" * 64,
                    }
                },
            ):
                payload = scheduler.run_once(now)

            result = payload["last_premarket_weights"]
            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "failed")
            self.assertIn("fingerprint", result["reason"])
            self.assertFalse(scheduler._marker("premarket_weights", now).exists())

    def test_weekly_precompute_is_reused_daily_then_expires_after_seven_days(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            monday = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            cache = _scheduler(root).prepare_weekly_parameter_cache(
                sunday,
                force=True,
            )
            first = _scheduler(root)._prepare_premarket_runtime_profile(monday)
            tuesday = _scheduler(root)._prepare_premarket_runtime_profile(
                monday + timedelta(days=1)
            )
            next_monday = _scheduler(
                root
            )._prepare_premarket_runtime_profile(
                sunday + timedelta(days=7)
            )

            self.assertEqual(cache["status"], "computed")
            self.assertEqual(
                first["parameter_refresh_mode"],
                "weekly_reused",
            )
            self.assertEqual(
                tuesday["parameter_refresh_mode"],
                "weekly_reused",
            )
            self.assertEqual(tuesday["weekly_search_date"], "2026-07-19")
            self.assertEqual(
                next_monday["parameter_refresh_mode"],
                "premarket_safe_fallback",
            )
            self.assertEqual(next_monday["weekly_search_date"], "")
            active = json.loads(
                (root / "cache" / "active_trading_parameter_profile.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(active["session_date"], "2026-07-26")

    def test_evidence_change_uses_immediate_fallback_until_next_precompute(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            monday = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            first_scheduler = _scheduler(root)
            first_scheduler.prepare_weekly_parameter_cache(
                monday,
                force=True,
            )
            input_path = (
                root / "cache" / "trading_parameter_harness_input.json"
            )
            input_path.write_text(
                json.dumps(
                    {
                        "shortterm_observations": [],
                        "longterm_observations": [],
                    }
                ),
                encoding="utf-8",
            )
            wednesday = monday + timedelta(days=2)
            scheduler = _scheduler(root)
            with mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as run_harness:
                result = scheduler._prepare_premarket_runtime_profile(
                    wednesday
                )

            run_harness.assert_not_called()
            self.assertEqual(
                result["parameter_refresh_mode"],
                "premarket_safe_fallback",
            )
            self.assertEqual(result["weekly_search_date"], "")

    def test_weekly_precompute_runs_harness_without_trading_api_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            harness_payload = {
                "shortterm_observations": [],
                "longterm_observations": [],
            }
            scheduler.harness_input_path.write_text(
                json.dumps(harness_payload),
                encoding="utf-8",
            )
            now = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            rejected = scheduler._rejected_harness_report(
                now=now,
                reason="test_insufficient_evidence",
                simulation_status="needs_evidence",
            )

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                return_value={
                    **harness_payload,
                    "status": "needs_evidence",
                    "builder_evidence": {
                        "observation_counts": {
                            "shortterm": 0,
                            "longterm": 0,
                        },
                        "blockers": [],
                    },
                },
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value=rejected,
            ) as run_harness, mock.patch.object(
                scheduler_module.base,
                "_http_json",
            ) as http_json:
                result = scheduler.prepare_weekly_parameter_cache(
                    now,
                    force=True,
                )

            run_harness.assert_called_once_with(
                harness_payload,
                shortterm_base_path=None,
            )
            http_json.assert_not_called()
            self.assertEqual(result["status"], "computed")
            self.assertTrue(scheduler.harness_report_path.is_file())
            self.assertTrue(scheduler.promotion_artifact_path.is_file())

    def test_sunday_scheduler_automatically_precomputes_weekly_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text(
                json.dumps(
                    {
                        "shortterm_observations": [],
                        "longterm_observations": [],
                    }
                ),
                encoding="utf-8",
            )
            sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            rejected = scheduler._rejected_harness_report(
                now=sunday,
                reason="test_insufficient_evidence",
                simulation_status="needs_evidence",
            )

            with mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value=rejected,
            ) as run_harness, mock.patch.object(
                scheduler_module.base,
                "_http_json",
            ) as http_json:
                payload = scheduler.run_once(sunday)

            run_harness.assert_called_once()
            http_json.assert_not_called()
            self.assertEqual(
                payload["last_weekly_parameter_cache"]["status"],
                "computed",
            )
            self.assertTrue(
                scheduler._marker("weekly_parameter_cache", sunday).is_file()
            )

    def test_longterm_open_requires_both_flags_and_uses_only_longterm_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            calls: list[str] = []

            def fake_http(method: str, url: str, **_kwargs):
                calls.append(f"{method} {url}")
                return {
                    "data": {
                        "ran": True,
                        "engine_state": "RUNNING",
                        "submitted_count": 1,
                        "rejected_count": 0,
                    }
                }

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED": "1",
                    "KIWOM_LONGTERM_CONFIRM_LIVE": "1",
                },
                clear=False,
            ), mock.patch.object(scheduler_module.base, "_http_json", side_effect=fake_http):
                payload = scheduler.run_once(datetime(2026, 7, 20, 9, 1, tzinfo=KST))

            self.assertTrue(payload["last_longterm_open"]["ok"])
            self.assertEqual(
                calls,
                ["POST http://trading-api:8200/api/longterm/run-next-session-orders"],
            )

    def test_longterm_close_builds_plan_without_enabling_live_orders(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            calls: list[str] = []

            def fake_http(method: str, url: str, **_kwargs):
                calls.append(f"{method} {url}")
                if url.endswith("/api/longterm/state"):
                    return {"data": {"is_active": False}}
                if url.endswith("/api/longterm/start"):
                    return {"data": {"is_active": True, "engine_state": "SCHEDULED"}}
                if url.endswith("/api/longterm/run-close-cycle"):
                    return {"data": {"ran": True, "engine_state": "READY_FOR_NEXT_SESSION"}}
                if url.endswith("/api/longterm/reviews/capture"):
                    return {
                        "data": {
                            "review_mode": "scheduled_daily_close_evidence",
                            "capture_policy": "all_dynamic_outcome_eligible_candidates",
                            "candidate_count": 17,
                            "eligible_candidate_count": 17,
                            "captured_eligible_membership_count": 17,
                            "evidence_ready_candidate_count": 17,
                            "evidence_blocked_candidate_count": 0,
                            "evidence_session_date": "2026-07-20",
                            "snapshot_stale": False,
                            "position_engine_context_blocked_count": 0,
                            "provenance": {
                                "verification_status": "verified",
                                "lookahead_free": True,
                            },
                        }
                    }
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "1",
                    "KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(scheduler_module.base, "_http_json", side_effect=fake_http):
                payload = scheduler.run_once(datetime(2026, 7, 20, 18, 5, tzinfo=KST))

            self.assertTrue(payload["last_longterm_close"]["ok"])
            self.assertEqual(
                calls,
                [
                    "POST http://trading-api:8200/api/longterm/reviews/capture",
                    "GET http://trading-api:8200/api/longterm/state",
                    "POST http://trading-api:8200/api/longterm/start",
                    "POST http://trading-api:8200/api/longterm/run-close-cycle",
                ],
            )
            self.assertEqual(
                payload["last_longterm_close"]["review_capture"]["response"]["candidate_count"],
                17,
            )

    def test_longterm_close_deferred_cadence_still_captures_daily_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            calls: list[tuple[str, str, dict]] = []

            def fake_http(method: str, url: str, **kwargs):
                calls.append((method, url, dict(kwargs.get("payload") or {})))
                if url.endswith("/api/longterm/state"):
                    return {"data": {"is_active": True}}
                if url.endswith("/api/longterm/run-close-cycle"):
                    return {
                        "data": {
                            "ran": False,
                            "engine_state": "RUNNING",
                            "reason": "rebalance_interval_not_reached",
                            "rebalance_cadence": {
                                "rebalance_due": False,
                                "sessions_since_rebalance": 3,
                            },
                        }
                    }
                if url.endswith("/api/longterm/reviews/capture"):
                    return {
                        "data": {
                            "candidate_count": 23,
                            "eligible_candidate_count": 23,
                            "captured_eligible_membership_count": 23,
                            "evidence_ready_candidate_count": 23,
                            "evidence_blocked_candidate_count": 0,
                            "evidence_session_date": "2026-07-21",
                            "capture_policy": "all_dynamic_outcome_eligible_candidates",
                            "deduplicated": False,
                            "snapshot_stale": False,
                            "position_engine_context_blocked_count": 0,
                            "provenance": {
                                "verification_status": "verified",
                                "lookahead_free": True,
                            },
                        }
                    }
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module.base, "_http_json", side_effect=fake_http
            ):
                payload = scheduler.run_once(
                    datetime(2026, 7, 21, 18, 5, tzinfo=KST)
                )

            self.assertTrue(payload["last_longterm_close"]["ok"])
            capture_call = next(
                item for item in calls if item[1].endswith("/reviews/capture")
            )
            self.assertTrue(capture_call[2]["capture_all_eligible"])
            self.assertTrue(capture_call[2]["scheduled_auto_capture"])
            self.assertTrue(capture_call[2]["force_refresh_board"])
            self.assertNotIn("max_candidates", capture_call[2])

    def test_longterm_evidence_capture_is_independent_from_engine_start_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))

            def fake_http(method: str, url: str, **_kwargs):
                if url.endswith("/api/longterm/reviews/capture"):
                    return {
                        "data": {
                            "candidate_count": 9,
                            "eligible_candidate_count": 9,
                            "captured_eligible_membership_count": 9,
                            "evidence_ready_candidate_count": 9,
                            "evidence_blocked_candidate_count": 0,
                            "evidence_session_date": "2026-07-22",
                            "capture_policy": "all_dynamic_outcome_eligible_candidates",
                            "snapshot_stale": False,
                            "position_engine_context_blocked_count": 0,
                            "provenance": {
                                "verification_status": "verified",
                                "lookahead_free": True,
                            },
                        }
                    }
                if url.endswith("/api/longterm/state"):
                    return {"data": {"is_active": False}}
                if url.endswith("/api/longterm/start"):
                    raise RuntimeError("engine readiness failed")
                raise AssertionError(url)

            now = datetime(2026, 7, 22, 18, 5, tzinfo=KST)
            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module.base, "_http_json", side_effect=fake_http
            ):
                payload = scheduler.run_once(now)

            self.assertTrue(payload["last_longterm_review_capture"]["ok"])
            self.assertTrue(
                scheduler._marker("longterm_review_capture", now).is_file()
            )
            self.assertFalse(payload["last_longterm_close"]["ok"])
            self.assertFalse(scheduler._marker("longterm_close", now).exists())

    def test_longterm_zero_candidate_capture_never_writes_success_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))

            def fake_http(method: str, url: str, **_kwargs):
                if url.endswith("/api/longterm/reviews/capture"):
                    return {
                        "data": {
                            "candidate_count": 0,
                            "eligible_candidate_count": 0,
                            "captured_eligible_membership_count": 0,
                            "evidence_ready_candidate_count": 0,
                            "evidence_blocked_candidate_count": 0,
                            "evidence_session_date": None,
                            "capture_policy": "all_dynamic_outcome_eligible_candidates",
                            "snapshot_stale": False,
                            "position_engine_context_blocked_count": 0,
                            "provenance": {
                                "verification_status": "verified",
                                "lookahead_free": True,
                            },
                        }
                    }
                if url.endswith("/api/longterm/state"):
                    return {"data": {"is_active": False}}
                if url.endswith("/api/longterm/start"):
                    raise RuntimeError("engine unavailable")
                raise AssertionError(url)

            now = datetime(2026, 7, 23, 18, 5, tzinfo=KST)
            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module.base, "_http_json", side_effect=fake_http
            ):
                payload = scheduler.run_once(now)

            self.assertFalse(payload["last_longterm_review_capture"]["ok"])
            self.assertEqual(
                payload["last_longterm_review_capture"]["status"],
                "evidence_blocked",
            )
            self.assertFalse(
                scheduler._marker("longterm_review_capture", now).exists()
            )

    def test_1620_never_invokes_preclose_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))

            with mock.patch.object(scheduler.delegate, "_run_preclose_event") as preclose:
                scheduler.run_once(datetime(2026, 7, 20, 16, 20, tzinfo=KST))

            preclose.assert_not_called()

    def test_evening_outcome_event_tracks_prior_decisions_without_order_api(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "0",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "collect_pending_preclose_outcomes",
                return_value={
                    "ok": True,
                    "completed_count": 1,
                    "pending_count": 0,
                    "artifacts": ["cache/preclose_rerank/2026-07-19.outcome.json"],
                    "errors": [],
                },
            ) as collect:
                payload = scheduler.run_once(datetime(2026, 7, 20, 20, 30, tzinfo=KST))

            collect.assert_called_once()
            self.assertEqual(payload["last_preclose_outcome"]["status"], "complete")


if __name__ == "__main__":
    unittest.main()
