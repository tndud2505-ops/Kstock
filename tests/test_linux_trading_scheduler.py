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
                calls.append(f"{method} {url}")
                return {"data": {"ok": True, "status": "ready"}}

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

    def test_premarket_weights_retry_until_staged_weights_are_applied(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            marker = scheduler._marker("premarket_weights", datetime(2026, 7, 20, 8, 20, tzinfo=KST))
            responses = iter(
                [
                    {"data": {"ok": True, "status": "staged"}},
                    {"data": {"ok": True, "status": "ready"}},
                ]
            )

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=lambda *_args, **_kwargs: next(responses),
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
                    "GET http://trading-api:8200/api/longterm/state",
                    "POST http://trading-api:8200/api/longterm/start",
                    "POST http://trading-api:8200/api/longterm/run-close-cycle",
                ],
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
