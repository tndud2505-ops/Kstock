import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts import run_real_scan


class RealScanScriptTests(unittest.TestCase):
    def test_insufficient_history_error_is_tolerated_only_when_explicitly_enabled(self) -> None:
        error = "get_daily_failed:Kiwoom REST error (-1): ka10081 returned insufficient daily rows for 012510"
        self.assertTrue(run_real_scan._is_insufficient_history_error(error))
        self.assertFalse(run_real_scan._is_insufficient_history_error("status=429"))

    def test_rest_scan_uses_transport_limiter_not_openapi_delay(self) -> None:
        with patch.dict(run_real_scan.os.environ, {"KIWOOM_REST_SCAN_INTERVAL_MS": "50"}, clear=False):
            interval = run_real_scan._scan_interval_ms(
                universe_size=937,
                full_universe_size=937,
                provider="rest",
            )

        self.assertEqual(interval, 50)

    def test_partial_scan_uses_private_overlay_by_default(self) -> None:
        path, publish_reason = run_real_scan._resolve_snapshot_path(
            default_path=Path("cache/latest_scan.json"),
            universe_size=250,
            full_universe_size=1142,
            publish_partial=False,
            explicit_output_path=None,
        )

        self.assertEqual(path, Path("cache/latest_scan_partial.json"))
        self.assertIn("partial", publish_reason)

    def test_partial_publish_flag_cannot_overwrite_full_source(self) -> None:
        for explicit in (None, "cache/latest_scan.json"):
            with self.subTest(explicit=explicit):
                kwargs = dict(universe_size=2, full_universe_size=5,
                              publish_partial=True, explicit_output_path=explicit)
                if explicit:
                    with self.assertRaisesRegex(ValueError, "canonical"):
                        run_real_scan._resolve_snapshot_path(**kwargs)
                else:
                    path, _ = run_real_scan._resolve_snapshot_path(**kwargs)
                    self.assertEqual(path, Path("cache/latest_scan_partial.json"))

    def test_full_scan_publishes_to_latest_scan(self) -> None:
        path, publish_reason = run_real_scan._resolve_snapshot_path(
            default_path=Path("cache/latest_scan.json"),
            universe_size=1142,
            full_universe_size=1142,
            publish_partial=False,
            explicit_output_path=None,
        )

        self.assertEqual(path, Path("cache/latest_scan.json"))
        self.assertIn("full", publish_reason)

    def test_purge_stale_daily_cache_removes_only_files_before_today_kst(self) -> None:
        kst = timezone(timedelta(hours=9))
        today = datetime(2026, 5, 14, 10, 0, tzinfo=kst)

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            fresh = cache_dir / "fresh.pkl"
            stale = cache_dir / "stale.pkl"
            other = cache_dir / "note.txt"
            fresh.write_bytes(b"fresh")
            stale.write_bytes(b"stale")
            other.write_text("keep", encoding="utf-8")

            fresh_ts = datetime(2026, 5, 14, 9, 0, tzinfo=kst).timestamp()
            stale_ts = datetime(2026, 5, 13, 23, 59, tzinfo=kst).timestamp()
            fresh.touch()
            stale.touch()
            other.touch()
            import os

            os.utime(fresh, (fresh_ts, fresh_ts))
            os.utime(stale, (stale_ts, stale_ts))

            deleted = run_real_scan._purge_stale_daily_cache(cache_dir, now=today)

            self.assertEqual(deleted, 1)
            self.assertTrue(fresh.exists())
            self.assertFalse(stale.exists())
            self.assertTrue(other.exists())

    def test_public_web_refresh_defers_append_publish_during_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script_dir = root / "scripts"
            script_dir.mkdir(parents=True, exist_ok=True)
            (script_dir / "refresh_public_web_static_data.ps1").write_text("# noop", encoding="utf-8")
            (script_dir / "export_public_pages_static_snapshots.py").write_text("# noop", encoding="utf-8")
            tmp_dir = root / "tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            (tmp_dir / "public_web_refresh.last.json").write_text(
                '{"status":"ok","finished_at":"2026-05-27T09:01:00+09:00"}',
                encoding="utf-8",
            )

            with (
                patch.dict(
                    run_real_scan.os.environ,
                    {
                        "KIWOM_PUBLIC_WEB_REFRESH_COOLDOWN_SEC": "300",
                        "KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB": "1",
                    },
                    clear=False,
                ),
                patch.object(run_real_scan, "_now_kst", return_value=datetime(2026, 5, 27, 9, 3, tzinfo=timezone(timedelta(hours=9)))),
            ):
                result = run_real_scan._trigger_public_web_refresh(
                    project_root=root,
                    snapshot_path=root / "cache" / "latest_scan.json",
                )

            self.assertEqual(result["status"], "deferred")
            self.assertEqual(result["reason"], "cooldown_active")

    def test_public_web_refresh_force_bypasses_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script_dir = root / "scripts"
            script_dir.mkdir(parents=True, exist_ok=True)
            (script_dir / "refresh_public_web_static_data.ps1").write_text("# noop", encoding="utf-8")
            (script_dir / "export_public_pages_static_snapshots.py").write_text("# noop", encoding="utf-8")
            tmp_dir = root / "tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            (tmp_dir / "public_web_refresh.last.json").write_text(
                '{"status":"ok","finished_at":"2026-05-27T09:01:00+09:00"}',
                encoding="utf-8",
            )

            completed = type("Completed", (), {"returncode": 0, "stderr": "", "stdout": ""})()
            with (
                patch.dict(
                    run_real_scan.os.environ,
                    {
                        "KIWOM_PUBLIC_WEB_REFRESH_COOLDOWN_SEC": "300",
                        "KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB": "1",
                    },
                    clear=False,
                ),
                patch.object(run_real_scan, "_now_kst", return_value=datetime(2026, 5, 27, 9, 3, tzinfo=timezone(timedelta(hours=9)))),
                patch.object(run_real_scan.subprocess, "run", return_value=completed) as mocked_run,
            ):
                result = run_real_scan._trigger_public_web_refresh(
                    project_root=root,
                    snapshot_path=root / "cache" / "latest_scan.json",
                    force=True,
                )

            self.assertEqual(result["status"], "ok")
            self.assertTrue(mocked_run.called)


if __name__ == "__main__":
    unittest.main()
