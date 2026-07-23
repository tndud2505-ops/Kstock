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
                "now": self.now.isoformat(),
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "running")

    def test_running_scheduler_requires_fresh_heartbeat(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=10)).isoformat(),
                "now": (self.now - timedelta(minutes=4)).isoformat(),
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "scheduler_heartbeat_stale")

    def test_fresh_heartbeat_keeps_long_running_scheduler_healthy(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(days=10)).isoformat(),
                "heartbeat_at": self.now.isoformat(),
                "now": (self.now - timedelta(hours=6)).isoformat(),
            },
            max_age_hours=96,
            now=self.now,
        )

        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "running")
        self.assertEqual(result["age_hours"], 240.0)

    def test_enabled_autotrade_requires_authenticated_private_runtime(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
                "now": self.now.isoformat(),
                "autotrade_enabled": True,
            },
            max_age_hours=96,
            now=self.now,
            private_runtime={
                "gateway_status": None,
                "gateway_status_error": "HTTP Error 500",
                "strategy_state": None,
                "strategy_state_error": "HTTP Error 500",
            },
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "authenticated_autotrade_failed")
        self.assertIn("account_auth_state_unavailable", result["failures"])
        self.assertIn("autotrade_state_unavailable", result["failures"])

    def test_enabled_autotrade_rejects_invalid_token_even_when_endpoints_return_json(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
                "now": self.now.isoformat(),
                "autotrade_enabled": True,
            },
            max_age_hours=96,
            now=self.now,
            private_runtime={
                "gateway_status": {
                    "connected": False,
                    "account_resolved": False,
                    "last_gateway_error": "8005: Token이 유효하지 않습니다",
                },
                "gateway_status_error": None,
                "strategy_state": {"engine_state": "ERROR", "mode": "real"},
                "strategy_state_error": None,
            },
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "authenticated_autotrade_failed")
        self.assertIn("account_auth_not_ready", result["failures"])
        self.assertIn("autotrade_engine_error", result["failures"])
        self.assertEqual(result["broker_error"], "8005: Token이 유효하지 않습니다")

    def test_enabled_autotrade_health_accepts_available_authenticated_stopped_state(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
                "now": self.now.isoformat(),
                "autotrade_enabled": True,
            },
            max_age_hours=96,
            now=self.now,
            private_runtime={
                "gateway_status": {
                    "connected": True,
                    "resolved_account_no": "masked-test-account",
                    "account_resolved": True,
                    "financial_snapshot_ready": True,
                    "last_gateway_error": None,
                },
                "gateway_status_error": None,
                "strategy_state": {"engine_state": "STOPPED", "mode": "real"},
                "strategy_state_error": None,
            },
        )

        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["authenticated_autotrade"]["ok"])

    def test_enabled_autotrade_requires_current_financial_snapshot(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
                "now": self.now.isoformat(),
                "autotrade_enabled": True,
            },
            max_age_hours=96,
            now=self.now,
            private_runtime={
                "gateway_status": {
                    "connected": True,
                    "account_resolved": True,
                    "financial_snapshot_ready": False,
                    "last_gateway_error": None,
                },
                "gateway_status_error": None,
                "strategy_state": {"engine_state": "STOPPED", "mode": "real"},
                "strategy_state_error": None,
            },
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "authenticated_autotrade_failed")
        self.assertIn("account_auth_not_ready", result["failures"])

    def test_enabled_autotrade_surfaces_last_direct_state_endpoint_failure(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
                "now": self.now.isoformat(),
                "autotrade_enabled": True,
                "last_autotrade": {
                    "action": "start_blocked",
                    "at": (self.now - timedelta(minutes=1)).isoformat(),
                    "reason": "invalid JSON from http://trading-api:8200/api/autotrade/state: HTTP Error 500",
                },
            },
            max_age_hours=96,
            now=self.now,
            private_runtime={
                "gateway_status": {
                    "connected": True,
                    "account_resolved": True,
                    "financial_snapshot_ready": True,
                    "last_gateway_error": None,
                },
                "gateway_status_error": None,
                "strategy_state": {"engine_state": "STOPPED", "mode": "real"},
                "strategy_state_error": None,
            },
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "authenticated_autotrade_failed")
        self.assertIn("autotrade_start_failed", result["failures"])

    def test_running_scheduler_with_failed_pipeline_is_unhealthy(self) -> None:
        code, result = evaluate_health(
            {
                "status": "running",
                "ok": True,
                "started_at": (self.now - timedelta(minutes=5)).isoformat(),
                "now": self.now.isoformat(),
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
                "now": self.now.isoformat(),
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
                "now": self.now.isoformat(),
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
