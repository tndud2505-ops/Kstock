from __future__ import annotations

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zoneinfo import ZoneInfo

import pandas as pd

from scripts.market_data_lifecycle import (
    assess_daily_cache,
    latest_completed_session_date,
    public_market_calendar,
    prune_quarantine,
    prune_scan_backup_residue,
    quarantine_daily_cache,
)
from scripts.verify_market_data_lifecycle import build_harness_report


KST = ZoneInfo("Asia/Seoul")


def _daily_frame(end_date: str = "20260717") -> pd.DataFrame:
    dates = pd.bdate_range(end=pd.Timestamp(end_date), periods=20)
    return pd.DataFrame(
        {
            "date": dates.strftime("%Y%m%d"),
            "open": [100.0] * len(dates),
            "high": [102.0] * len(dates),
            "low": [99.0] * len(dates),
            "close": [101.0] * len(dates),
            "volume": [1_000.0] * len(dates),
        }
    )


class MarketDataLifecycleTest(unittest.TestCase):
    def test_public_calendar_shares_krx_holidays_with_collector(self) -> None:
        now = datetime(2026, 10, 9, 10, 17, tzinfo=KST)
        calendar = public_market_calendar(now)
        self.assertIn("20261009", calendar["closed_dates"])
        self.assertEqual(calendar["valid_from"], "20250101")
        self.assertEqual(calendar["valid_to"], "20271231")
        self.assertEqual(latest_completed_session_date(now), "20261008")

    def test_premarket_uses_previous_completed_session(self) -> None:
        now = datetime(2026, 7, 13, 8, 40, tzinfo=KST)  # Monday

        self.assertEqual(latest_completed_session_date(now), "20260710")

    def test_post_close_uses_today_after_close_window(self) -> None:
        now = datetime(2026, 7, 20, 15, 31, tzinfo=KST)

        self.assertEqual(latest_completed_session_date(now), "20260720")

    def test_configured_market_holiday_uses_previous_completed_session(self) -> None:
        now = datetime(2026, 7, 13, 8, 40, tzinfo=KST)

        self.assertEqual(
            latest_completed_session_date(now, closed_dates={"20260710"}),
            "20260709",
        )

    def test_constitution_day_is_automatic_market_closure(self) -> None:
        now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)

        self.assertEqual(latest_completed_session_date(now), "20260716")

    def test_substitute_public_holiday_is_automatic_market_closure(self) -> None:
        now = datetime(2026, 8, 18, 8, 40, tzinfo=KST)

        self.assertEqual(latest_completed_session_date(now), "20260814")

    def test_workers_day_is_automatic_market_closure(self) -> None:
        now = datetime(2026, 5, 4, 8, 40, tzinfo=KST)

        self.assertEqual(latest_completed_session_date(now), "20260430")

    def test_year_end_market_closure_is_automatic(self) -> None:
        now = datetime(2026, 12, 31, 16, 0, tzinfo=KST)

        self.assertEqual(latest_completed_session_date(now), "20261230")

    def test_latest_valid_cache_is_reused_without_remote_refresh(self) -> None:
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "005930.pkl"
            _daily_frame().to_pickle(path)

            assessment = assess_daily_cache(path, target_as_of="20260717", min_rows=20)

        self.assertEqual(assessment.state, "reused")
        self.assertEqual(assessment.as_of_date, "20260717")
        self.assertFalse(assessment.quarantine_required)

    def test_stale_cache_requires_targeted_append(self) -> None:
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "005930.pkl"
            _daily_frame("20260716").to_pickle(path)

            assessment = assess_daily_cache(path, target_as_of="20260717", min_rows=20)

        self.assertEqual(assessment.state, "append_required")
        self.assertEqual(assessment.reason, "as_of_mismatch")
        self.assertFalse(assessment.quarantine_required)

    def test_corrupt_cache_is_quarantined_instead_of_served(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "005930.pkl"
            frame = _daily_frame()
            frame.loc[1, "date"] = frame.loc[0, "date"]
            path.parent.mkdir(parents=True, exist_ok=True)
            frame.to_pickle(path)

            assessment = assess_daily_cache(path, target_as_of="20260717", min_rows=20)
            quarantined = quarantine_daily_cache(
                path,
                quarantine_root=root / "quarantine",
                now=datetime(2026, 7, 20, tzinfo=KST),
                reason=assessment.reason,
            )

            self.assertEqual(assessment.state, "quarantined_corrupt")
            self.assertTrue(assessment.quarantine_required)
            self.assertFalse(path.exists())
            self.assertTrue(quarantined.is_file())
            self.assertIn("duplicate_dates", quarantined.name)

    def test_quarantine_retention_removes_expired_and_over_limit_files(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "quarantine"
            root.mkdir(parents=True)
            now = datetime(2026, 7, 22, 18, 0, tzinfo=KST)
            paths = []
            for index, age_days in enumerate((40, 3, 2, 1)):
                path = root / f"cache-{index}.pkl"
                path.write_bytes(b"x" * 10)
                timestamp = (now.timestamp() - age_days * 86400)
                path.touch()
                import os

                os.utime(path, (timestamp, timestamp))
                paths.append(path)

            result = prune_quarantine(
                root,
                now=now,
                retention_days=30,
                max_files=2,
                max_bytes=100,
            )

            self.assertEqual(result.deleted_count, 2)
            self.assertFalse(paths[0].exists())
            self.assertFalse(paths[1].exists())
            self.assertTrue(paths[2].exists())
            self.assertTrue(paths[3].exists())
            self.assertEqual(result.retained_count, 2)

    def test_scan_backup_retention_only_targets_known_residue_pattern(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            residue = root / ".latest_scan.json.deadbeef.bak.tmp"
            unrelated = root / "keep.bak.tmp"
            residue.write_text("old", encoding="utf-8")
            unrelated.write_text("keep", encoding="utf-8")

            result = prune_scan_backup_residue(root, retention_days=0, max_files=0)

            self.assertEqual(result.deleted_count, 1)
            self.assertFalse(residue.exists())
            self.assertTrue(unrelated.exists())

    def test_fixture_harness_verifies_append_and_persistent_mount_contracts(self) -> None:
        report = build_harness_report(Path(__file__).resolve().parents[1])

        self.assertTrue(report["ok"])
        self.assertTrue(report["compose_persistence"]["cache_mount"])
        self.assertTrue(report["compose_persistence"]["tmp_mount"])
        self.assertTrue(report["cases"]["premarket_reuse"])
        self.assertTrue(report["cases"]["targeted_append"])
        self.assertTrue(report["cases"]["corrupt_quarantine"])


if __name__ == "__main__":
    unittest.main()
