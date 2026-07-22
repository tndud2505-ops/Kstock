from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.audit_linux_kstock_runtime import build_report


class LinuxKstockRuntimeAuditTests(unittest.TestCase):
    def _root(self) -> tuple[tempfile.TemporaryDirectory, Path]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / "tmp").mkdir()
        (root / "public-web" / "public" / "data").mkdir(parents=True)
        return temporary, root

    def test_report_combines_scheduler_pipeline_autotrade_and_site(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        (root / "tmp" / "linux_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-22T00:00:00+09:00",
                    "pipeline_attempts": {"startup": "2026-07-22T00:00:00+09:00"},
                    "next_events": {"post_close_pipeline": "2026-07-22T16:20:00+09:00"},
                    "autotrade_enabled": True,
                    "live_confirmation_enabled": True,
                }
            ),
            encoding="utf-8",
        )
        (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
            json.dumps(
                {
                    "status": "ok",
                    "ok": True,
                    "started_at": "2026-07-22T00:00:00+09:00",
                    "finished_at": "2026-07-22T01:00:00+09:00",
                    "stages": {"public_deploy": {"exit_code": 0}},
                }
            ),
            encoding="utf-8",
        )
        (root / "public-web" / "public" / "data" / "manifest.json").write_text(
            json.dumps(
                {
                    "generated_at": "2026-07-22T01:00:00+09:00",
                    "scan_snapshot_scanned_at": "2026-07-22T00:30:00+09:00",
                    "deployment_contract": {"total_stock_count": 946},
                }
            ),
            encoding="utf-8",
        )

        def fetch(url: str, timeout: int):
            del timeout
            if url.endswith("/health"):
                return {"ok": True}
            if url.endswith("/api/autotrade/state"):
                return {"ok": True, "data": {"engine_state": "RUNNING", "mode": "real", "live_ready": True}}
            if url.endswith("/data/scan-snapshot.json"):
                return {"snapshot": {"scanned_at": "2026-07-22T00:30:00+09:00"}, "rows": [{"code": "005930"}]}
            raise AssertionError(url)

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            fetch=fetch,
            now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(report["verdict"], "ok")
        self.assertEqual(report["pipeline"]["latest"]["completed_stages"], ["public_deploy"])
        self.assertEqual(report["autotrade"]["engine_state"], "RUNNING")
        self.assertEqual(report["public_site"]["row_count"], 1)
        self.assertTrue(report["safety"]["audit_is_read_only"])

    def test_report_fails_when_services_and_site_are_unavailable(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)

        def fetch(url: str, timeout: int):
            del url, timeout
            raise OSError("unreachable")

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            fetch=fetch,
            now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(exit_code, 1)
        self.assertEqual(report["verdict"], "failed")
        self.assertIn("scheduler_not_running", report["critical_failures"])
        self.assertIn("public_site_snapshot_unavailable", report["critical_failures"])

    def test_live_order_requirement_turns_unconfirmed_flag_into_failure(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        (root / "tmp" / "linux_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-22T00:00:00+09:00",
                    "active_event": "startup",
                    "active_pipeline_started_at": "2026-07-22T00:00:00+09:00",
                    "autotrade_enabled": True,
                    "live_confirmation_enabled": False,
                }
            ),
            encoding="utf-8",
        )
        (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
            json.dumps({"status": "running", "ok": False, "started_at": "2026-07-22T00:00:00+09:00"}),
            encoding="utf-8",
        )

        def fetch(url: str, timeout: int):
            del timeout
            if url.endswith("/health"):
                return {"ok": True}
            if url.endswith("/api/autotrade/state"):
                return {"ok": True, "data": {"engine_state": "STOPPED", "mode": "real"}}
            return {"scanned_at": "2026-07-22T00:30:00+09:00", "rows": [{"code": "005930"}]}

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            require_live_orders=True,
            fetch=fetch,
            now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(exit_code, 1)
        self.assertIn("live_orders_not_confirmed", report["critical_failures"])
        self.assertIn("autotrade_not_startable", report["critical_failures"])


if __name__ == "__main__":
    unittest.main()
