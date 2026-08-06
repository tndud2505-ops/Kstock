from __future__ import annotations

import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common.debug_utils import append_jsonl_debug
from common.json_store_utils import load_json_dict
from scripts.cleanup_legacy_runtime_logs import cleanup_legacy_runtime_logs
from scripts.search_runtime_events import search_runtime_events
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.order_store_infra import OrderStore, summarize_operational_orders
from domains.position.position_store_infra import PositionStore
from shared.models import RecommendationRowData, RecommendationSnapshot, RecommendationWeights
from storage.snapshot_store import load_snapshot_json, save_snapshot_json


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

    def test_json_store_sanitizes_invalid_unicode_strings_before_save(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "positions.json"
            store = PositionStore(path)

            store.save({"positions": {"005930": {"code": "005930", "name": "bad\ud800name"}}})

            text = path.read_text(encoding="utf-8")
            self.assertIn("bad?name", text)
            self.assertEqual(store.load()["positions"]["005930"]["name"], "bad?name")

    def test_snapshot_store_recovers_from_backup_when_latest_scan_is_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "latest_scan.json"
            snapshot = RecommendationSnapshot(
                scanned_at="2026-06-25T09:10:00+09:00",
                weights=RecommendationWeights(),
                items=[
                    RecommendationRowData(
                        rank=1,
                        total_score=70.0,
                        signal_state="BULLISH",
                        code="005930",
                        name="Samsung",
                        group_key="semiconductor",
                        pattern_name="PULLBACK",
                        pattern_score=65.0,
                        rs_score=72.0,
                        quality_score=60.0,
                        reason="fixture",
                    )
                ],
            )
            save_snapshot_json(snapshot, path)

            path.write_text("{bad json", encoding="utf-8")
            loaded = load_snapshot_json(path)

            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.items[0].code, "005930")
            self.assertTrue(list(path.parent.glob("latest_scan.corrupt.*.json")))

    def test_runtime_event_log_keeps_failures_redacts_secrets_and_retires_module_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            fake_common = Path(temp_dir) / "repo" / "common" / "debug_utils.py"
            fake_common.parent.mkdir(parents=True, exist_ok=True)
            with (
                patch("common.debug_utils.__file__", str(fake_common)),
                patch.dict(os.environ, {"KSTOCK_RUNTIME_EVENT_SAMPLE_SECONDS": "600"}),
            ):
                append_jsonl_debug(
                    "unit_json_safety",
                    "request_failed",
                    {
                        "value": math.inf,
                        "name": "bad\ud800name",
                        "account_no": "1234567890",
                        "password": "1234",
                    },
                )

            event_files = list((Path(temp_dir) / "repo" / "cache" / "runtime-events").glob("*.jsonl"))
            self.assertEqual(len(event_files), 1)
            record = json.loads(event_files[0].read_text(encoding="utf-8"))
            self.assertEqual(record["severity"], "ERROR")
            self.assertIsNone(record["payload"]["value"])
            self.assertEqual(record["payload"]["name"], "bad?name")
            self.assertEqual(record["payload"]["account_no"], "[REDACTED]")
            self.assertEqual(record["payload"]["password"], "[REDACTED]")
            self.assertFalse((Path(temp_dir) / "repo" / "cache" / "debug" / "unit_json_safety.jsonl").exists())

    def test_runtime_event_log_drops_routine_noise_and_samples_cycle_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            fake_common = Path(temp_dir) / "repo" / "common" / "debug_utils.py"
            fake_common.parent.mkdir(parents=True, exist_ok=True)
            with (
                patch("common.debug_utils.__file__", str(fake_common)),
                patch.dict(os.environ, {"KSTOCK_RUNTIME_EVENT_SAMPLE_SECONDS": "600"}),
            ):
                append_jsonl_debug("account_service", "resolve_exact_match", {"resolved": "1234567890"})
                append_jsonl_debug("autotrade_loop", "cycle_ok", {"candidate_count": 86})
                append_jsonl_debug("autotrade_loop", "cycle_ok", {"candidate_count": 86})

            event_files = list((Path(temp_dir) / "repo" / "cache" / "runtime-events").glob("*.jsonl"))
            self.assertEqual(len(event_files), 1)
            records = [json.loads(line) for line in event_files[0].read_text(encoding="utf-8").splitlines()]
            self.assertEqual([(row["module"], row["event"]) for row in records], [("autotrade_loop", "cycle_ok")])

    def test_runtime_event_search_is_streamed_filtered_and_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            event_dir = Path(temp_dir) / "cache" / "runtime-events"
            event_dir.mkdir(parents=True)
            path = event_dir / "2026-08-03.jsonl"
            rows = [
                {
                    "ts": f"2026-08-03T09:{index:02d}:00+09:00",
                    "module": "autotrade_loop",
                    "event": "cycle_failed" if index % 2 else "cycle_ok",
                    "severity": "ERROR" if index % 2 else "INFO",
                    "payload": {"reason": f"fixture-{index}"},
                }
                for index in range(10)
            ]
            path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

            result = search_runtime_events(
                project_root=Path(temp_dir),
                severity="ERROR",
                text="fixture",
                limit=3,
            )

            self.assertEqual(result["matched_count"], 5)
            self.assertEqual(len(result["events"]), 3)
            self.assertEqual(result["counts_by_event"], {"cycle_failed": 5})
            self.assertNotIn("payload", result["events"][0])

    def test_runtime_event_log_prunes_old_days_and_bounds_critical_overflow(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            fake_common = Path(temp_dir) / "repo" / "common" / "debug_utils.py"
            fake_common.parent.mkdir(parents=True, exist_ok=True)
            event_dir = Path(temp_dir) / "repo" / "cache" / "runtime-events"
            event_dir.mkdir(parents=True)
            old_path = event_dir / "2026-01-01.jsonl"
            old_path.write_text("{}\n", encoding="utf-8")
            old_timestamp = 1_767_225_600
            os.utime(old_path, (old_timestamp, old_timestamp))

            with (
                patch("common.debug_utils.__file__", str(fake_common)),
                patch.dict(
                    os.environ,
                    {
                        "KSTOCK_RUNTIME_EVENT_RETENTION_DAYS": "14",
                        "KSTOCK_RUNTIME_EVENT_MAX_DAILY_BYTES": "1",
                    },
                ),
            ):
                append_jsonl_debug("unit_bound", "first_failed", {"error": "one"})
                append_jsonl_debug("unit_bound", "second_failed", {"error": "two"})
                append_jsonl_debug("unit_bound", "third_failed", {"error": "three"})

            self.assertFalse(old_path.exists())
            current_files = list(event_dir.glob("*.jsonl"))
            self.assertEqual(len(current_files), 2)
            self.assertEqual(sum(len(path.read_text(encoding="utf-8").splitlines()) for path in current_files), 2)

    def test_legacy_runtime_log_cleanup_is_explicit_and_allowlisted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            debug_dir = root / "cache" / "debug"
            debug_dir.mkdir(parents=True)
            legacy = debug_dir / "autotrade_decision.jsonl"
            retained = debug_dir / "session_guard.jsonl"
            legacy.write_text("legacy\n", encoding="utf-8")
            retained.write_text("retain\n", encoding="utf-8")

            dry_run = cleanup_legacy_runtime_logs(project_root=root)
            self.assertEqual(dry_run["found_count"], 1)
            self.assertTrue(legacy.exists())

            executed = cleanup_legacy_runtime_logs(project_root=root, execute=True)
            self.assertEqual(executed["removed"], ["cache/debug/autotrade_decision.jsonl"])
            self.assertFalse(legacy.exists())
            self.assertTrue(retained.exists())

    def test_autotrade_cycle_evidence_no_longer_serializes_top_candidate_rows(self) -> None:
        root = Path(__file__).resolve().parents[1]
        content = (root / "platform" / "api" / "web_shell_service.py").read_text(encoding="utf-8")
        start = content.index('"autotrade_decision",\n            "cycle_summary"')
        end = content.index("        return summary", start)
        decision_block = content[start:end]

        self.assertNotIn("top_candidates", decision_block)
        self.assertNotIn("_candidate_trace_row", content)
        self.assertIn("skipped_buy_reason_counts", decision_block)
        self.assertIn("actionable_codes", decision_block)
        self.assertIn('"cycle_order_actions"', decision_block)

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



    def test_order_store_caches_unchanged_json_and_separates_blocked_intents(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "orders.json"
            path.write_text(
                json.dumps(
                    {
                        "orders": [
                            {"broker_mode": "real", "status": "PREVIEW_BLOCKED"},
                            {"broker_mode": "real", "status": "LIVE_SUBMIT_BLOCKED"},
                            {"broker_mode": "real", "status": "FILLED", "filled_qty": 1},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            store = OrderStore(path)
            with patch("domains.execution.order_store_infra.load_json_dict", wraps=load_json_dict) as loader:
                self.assertEqual(len(store.list_recent(10)), 3)
                self.assertEqual(len(store.list_recent(10)), 3)
            self.assertEqual(loader.call_count, 1)
            summary = summarize_operational_orders(store.list_recent(10))
            self.assertEqual(summary["record_total"], 3)
            self.assertEqual(summary["broker_order_total"], 1)
            self.assertEqual(summary["filled"], 1)
            self.assertEqual(summary["blocked_attempts"], 2)

    def test_order_store_lists_complete_date_without_recent_record_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "orders.json"
            old_fill = {
                "ts": "2026-08-06T09:01:00+09:00",
                "broker_mode": "real",
                "status": "FILLED",
                "filled_qty": 1,
            }
            blocked = [
                {
                    "ts": "2026-08-06T09:02:00+09:00",
                    "broker_mode": "real",
                    "status": "PREVIEW_BLOCKED",
                }
                for _ in range(1100)
            ]
            previous_day = {
                "ts": "2026-08-05T15:00:00+09:00",
                "broker_mode": "real",
                "status": "FILLED",
                "filled_qty": 1,
            }
            path.write_text(
                json.dumps({"orders": [previous_day, old_fill, *blocked]}),
                encoding="utf-8",
            )
            store = OrderStore(path)

            today = store.list_for_date("2026-08-06")

            self.assertEqual(len(today), 1101)
            self.assertEqual(summarize_operational_orders(today)["filled"], 1)
            today[0]["status"] = "MUTATED"
            self.assertEqual(store.list_for_date("2026-08-06")[0]["status"], "FILLED")


if __name__ == "__main__":
    unittest.main()
