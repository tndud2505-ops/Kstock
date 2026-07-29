from __future__ import annotations

import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from domains.events.event_store_infra import EventStore


class EventStoreConcurrencyTests(unittest.TestCase):
    def test_parallel_writes_are_serialized_around_atomic_replace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = EventStore(Path(tmp) / "events.json")
            start = threading.Barrier(2)
            counter_lock = threading.Lock()
            active_replaces = 0
            max_active_replaces = 0
            real_replace = os.replace

            def observed_replace(source: str, destination: str) -> None:
                nonlocal active_replaces, max_active_replaces
                with counter_lock:
                    active_replaces += 1
                    max_active_replaces = max(max_active_replaces, active_replaces)
                try:
                    time.sleep(0.03)
                    real_replace(source, destination)
                finally:
                    with counter_lock:
                        active_replaces -= 1

            def write(code: str) -> None:
                start.wait()
                store.set(code, {"code": code})

            with (
                mock.patch(
                    "domains.events.event_store_infra.os.replace",
                    side_effect=observed_replace,
                ),
                ThreadPoolExecutor(max_workers=2) as executor,
            ):
                futures = [
                    executor.submit(write, "000001"),
                    executor.submit(write, "000002"),
                ]
                for future in futures:
                    future.result()

            self.assertEqual(max_active_replaces, 1)
            self.assertEqual(store.get("000001")["code"], "000001")
            self.assertEqual(store.get("000002")["code"], "000002")


if __name__ == "__main__":
    unittest.main()
