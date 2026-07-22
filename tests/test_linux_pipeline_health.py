from __future__ import annotations

import unittest
from datetime import datetime, timezone, timedelta

from scripts.check_linux_pipeline_health import evaluate_health


UTC = timezone.utc


class LinuxPipelineHealthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 7, 21, 1, 0, tzinfo=UTC)

    def test_running_scheduler_without_failures_is_healthy(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "running")

    def test_running_scheduler_with_failed_pipeline_is_unhealthy(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
                "last_pipeline": {"ok": False, "event": "post_close", "error": "deploy failed"},
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "pipeline_failed")

    def test_running_scheduler_recovery_ignores_previous_pipeline_failure(self) -> None:
        active_started = self.now - timedelta(minutes=2)
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": False,
                "started_at": (self.now - timedelta(minutes=10)).isoformat(),
                "active_event": "post_close",
                "active_pipeline_started_at": active_started.isoformat(),
                "last_pipeline": {
                    "ok": False,
                    "event": "post_close",
                    "finished_at": (active_started - timedelta(minutes=15)).isoformat(),
                    "error": "previous attempt failed",
                },
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "pipeline_running")

    def test_running_scheduler_with_failed_account_refresh_is_unhealthy(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": False,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
                "last_account_refresh": {"action": "failed", "reason": "trading api unavailable"},
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "scheduler_failed")

    def test_completed_success_is_healthy(self) -> None:
        code, result = evaluate_health(
            {
                "status": "ok",
                "ok": True,
                "finished_at": (self.now - timedelta(hours=1)).isoformat(),
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "ok")

    def test_completed_failure_is_unhealthy(self) -> None:
        code, result = evaluate_health(
            {
                "status": "ok",
                "ok": True,
                "finished_at": (self.now - timedelta(hours=1)).isoformat(),
                "last_account_refresh": {"action": "retry_wait", "reason": "still unavailable"},
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "account_refresh_failed")


if __name__ == "__main__":
    unittest.main()
