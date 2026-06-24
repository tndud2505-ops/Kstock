from __future__ import annotations

import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.order_store_infra import OrderStore
from domains.position.position_store_infra import PositionStore


class JsonStoreResilienceTests(unittest.TestCase):
    def test_autotrade_state_store_recovers_from_backup_when_primary_is_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "autotrade_state.json"
            store = AutoTradeStateStore(path)
            store.save({"engine_state": "RUNNING", "mode": "real"})

            path.write_text("{bad json", encoding="utf-8")

            payload = store.load()

            self.assertEqual(payload["engine_state"], "RUNNING")
            self.assertEqual(payload["mode"], "real")
            self.assertTrue(list(path.parent.glob("autotrade_state.corrupt.*.json")))

    def test_order_store_recovers_recent_orders_from_backup_when_primary_is_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "orders.json"
            store = OrderStore(path)
            store.add({"code": "005930", "action": "BUY", "status": "FILLED"})

            path.write_text("{bad json", encoding="utf-8")

            orders = store.list_recent()

            self.assertEqual(len(orders), 1)
            self.assertEqual(orders[0]["code"], "005930")
            self.assertTrue(list(path.parent.glob("orders.corrupt.*.json")))

    def test_position_store_sanitizes_non_finite_numbers_before_save(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "positions.json"
            store = PositionStore(path)

            store.save(
                {
                    "positions": {
                        "005930": {
                            "code": "005930",
                            "avg_price": math.nan,
                        }
                    }
                }
            )

            payload = store.load()

            self.assertIsNone(payload["positions"]["005930"]["avg_price"])
            self.assertIn('"avg_price": null', path.read_text(encoding="utf-8"))

    def test_autotrade_state_store_retries_transient_permission_error_during_atomic_replace(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "autotrade_state.json"
            store = AutoTradeStateStore(path)
            replace_calls: list[tuple[str, str | os.PathLike[str]]] = []
            real_replace = os.replace

            def flaky_replace(src: str, dst: str | os.PathLike[str]) -> None:
                replace_calls.append((src, dst))
                if len(replace_calls) == 1:
                    raise PermissionError(5, "Access is denied", str(dst))
                real_replace(src, dst)

            with patch("common.json_store_utils.os.replace", side_effect=flaky_replace):
                store.save({"engine_state": "RUNNING", "mode": "real"})

            payload = store.load()
            self.assertEqual(payload["engine_state"], "RUNNING")
            self.assertEqual(payload["mode"], "real")
            self.assertEqual(len(replace_calls), 2)


if __name__ == "__main__":
    unittest.main()
