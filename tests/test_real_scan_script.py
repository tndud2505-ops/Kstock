import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts import run_real_scan


class RealScanScriptTests(unittest.TestCase):
    def test_partial_scan_does_not_publish_to_latest_scan_without_explicit_flag(self) -> None:
        path, publish_reason = run_real_scan._resolve_snapshot_path(
            default_path=Path("cache/latest_scan.json"),
            universe_size=250,
            full_universe_size=1142,
            publish_partial=False,
            explicit_output_path=None,
        )

        self.assertEqual(path, Path("cache/latest_scan_partial.json"))
        self.assertIn("partial", publish_reason)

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


if __name__ == "__main__":
    unittest.main()
