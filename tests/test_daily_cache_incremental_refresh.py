import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kiwoom_client import KiwoomClient


class _FakeApi:
    def __init__(self, frame: pd.DataFrame) -> None:
        self.frame = frame
        self.calls: list[dict] = []

    def block_request(self, *args, **kwargs):
        self.calls.append(dict(kwargs))
        return self.frame.copy()


class DailyCacheIncrementalRefreshTests(unittest.TestCase):
    def _client(self, cache_dir: Path, frame: pd.DataFrame) -> tuple[KiwoomClient, _FakeApi]:
        client = object.__new__(KiwoomClient)
        client._daily_cache_dir = cache_dir
        client._KST = timezone(timedelta(hours=9))
        client.ensure_login = lambda: None
        client._throttle = lambda: None
        client._is_cache_fresh = lambda _path: True
        api = _FakeApi(frame)
        client._api = lambda: api
        return client, api

    def test_force_refresh_merges_new_rows_and_replaces_same_day_row(self) -> None:
        cached = pd.DataFrame(
            {
                "date": ["20260529", "20260530", "20260601"],
                "open": [98.0, 99.0, 100.0],
                "high": [101.0, 102.0, 103.0],
                "low": [97.0, 98.0, 99.0],
                "close": [100.0, 101.0, 102.0],
                "volume": [1000.0, 1100.0, 1200.0],
            }
        )
        fresh = pd.DataFrame(
            {
                "date": ["20260530", "20260601", "20260602"],
                "open": [99.5, 104.0, 105.0],
                "high": [102.5, 106.0, 107.0],
                "low": [98.5, 103.0, 104.0],
                "close": [101.5, 105.0, 106.0],
                "volume": [1110.0, 1800.0, 1300.0],
            }
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            cache_dir = Path(tmp_dir)
            cache_path = cache_dir / "005930.pkl"
            with cache_path.open("wb") as handle:
                pd.to_pickle(cached, handle)
            now_ts = datetime(2026, 6, 1, 10, 0, tzinfo=timezone(timedelta(hours=9))).timestamp()
            os.utime(cache_path, (now_ts, now_ts))

            client, api = self._client(cache_dir, fresh)

            merged = client.get_daily("005930", "20260602", force_refresh=True)

            self.assertEqual(len(api.calls), 1)
            self.assertEqual(list(merged["date"]), ["20260529", "20260530", "20260601", "20260602"])
            self.assertEqual(float(merged.loc[merged["date"] == "20260601", "close"].iloc[0]), 105.0)
            self.assertEqual(float(merged.loc[merged["date"] == "20260602", "close"].iloc[0]), 106.0)

            cached_again = client.get_daily("005930", "20260602")
            self.assertEqual(len(api.calls), 1)
            self.assertEqual(list(cached_again["date"]), ["20260529", "20260530", "20260601", "20260602"])

    def test_force_refresh_falls_back_to_cached_frame_when_live_fetch_is_invalid(self) -> None:
        cached = pd.DataFrame(
            {
                "date": ["20260530", "20260601"],
                "open": [99.0, 100.0],
                "high": [102.0, 103.0],
                "low": [98.0, 99.0],
                "close": [101.0, 102.0],
                "volume": [1100.0, 1200.0],
            }
        )
        invalid = pd.DataFrame({"date": ["20260601"], "close": [0.0]})

        with tempfile.TemporaryDirectory() as tmp_dir:
            cache_dir = Path(tmp_dir)
            cache_path = cache_dir / "000660.pkl"
            with cache_path.open("wb") as handle:
                pd.to_pickle(cached, handle)
            now_ts = datetime(2026, 6, 1, 11, 0, tzinfo=timezone(timedelta(hours=9))).timestamp()
            os.utime(cache_path, (now_ts, now_ts))

            client, api = self._client(cache_dir, invalid)

            loaded = client.get_daily("000660", "20260601", force_refresh=True)

            self.assertEqual(len(api.calls), 1)
            self.assertEqual(list(loaded["date"]), ["20260530", "20260601"])
            self.assertEqual(float(loaded["close"].iloc[-1]), 102.0)


if __name__ == "__main__":
    unittest.main()
