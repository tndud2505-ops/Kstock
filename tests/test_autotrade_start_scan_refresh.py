import json
import os
import sys
import tempfile
import unittest
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "platform"))

from api import web_shell_service
from scripts import run_linux_trading_scheduler as trading_scheduler
from scripts import run_real_scan
from shared.models import RecommendationRowData, RecommendationSnapshot, RecommendationWeights
from storage.snapshot_store import load_snapshot_json, save_snapshot_json


class _MemoryStateStore:
    def __init__(self, payload: dict) -> None:
        self.payload = dict(payload)

    def load(self) -> dict:
        return dict(self.payload)

    def save(self, payload: dict) -> None:
        self.payload = dict(payload)


class AutotradeStartScanRefreshTests(unittest.TestCase):
    def test_partial_writers_preserve_full_source_and_overlay_latest_generation(self) -> None:
        def snapshot(stamp, rows):
            return RecommendationSnapshot(scanned_at=stamp, weights=RecommendationWeights(), items=[
                RecommendationRowData(rank=0, total_score=score, signal_state="BULLISH_CANDIDATE",
                    code=code, name=code, group_key="other", pattern_name="UP_CHANNEL",
                    pattern_score=60, rs_score=61, quality_score=62, reason="test", scanned_at=stamp)
                for code, score in rows
            ])
        old = "2026-10-13T09:00:00+09:00"
        fresh = "2026-10-13T09:30:00+09:00"
        newer = "2026-10-13T09:40:00+09:00"
        writers = (web_shell_service._save_runtime_scan_snapshot, run_real_scan._save_snapshot_with_publish_mode)
        for writer in writers:
            with self.subTest(writer=writer.__module__), tempfile.TemporaryDirectory() as tmp:
                full_path = Path(tmp) / "latest_scan.json"
                partial_path = full_path.with_name("latest_scan_partial.json")
                save_snapshot_json(snapshot(old, [("000001", 50), ("000002", 60)]), full_path)
                before = full_path.read_bytes()
                service = type("Saver", (), {"save_snapshot_json": staticmethod(save_snapshot_json)})()
                with patch.object(web_shell_service, "DEFAULT_SNAPSHOT_PATH", full_path), patch.object(run_real_scan, "DEFAULT_SNAPSHOT_PATH", full_path):
                    writer(service, snapshot(fresh, [("000001", 80)]), path=partial_path,
                           universe_size=1, full_universe_size=2)
                    self.assertEqual(full_path.read_bytes(), before)
                    self.assertEqual(len(load_snapshot_json(partial_path).items), 1)
                    overlay = web_shell_service._load_runtime_partial_snapshot(partial_path)
                    rows = {row.code: row for row in overlay.items}
                    self.assertEqual(rows["000001"].scanned_at, fresh)
                    self.assertEqual(rows["000002"].scanned_at, old)
                    # Full publication may finish after the partial write. Read
                    # against that new generation instead of a persisted old base.
                    save_snapshot_json(snapshot(newer, [("000001", 90), ("000002", 95)]), full_path)
                    overlay = web_shell_service._load_runtime_partial_snapshot(partial_path)
                    self.assertTrue(all(row.scanned_at == newer for row in overlay.items))
                    self.assertEqual({row.code: row.total_score for row in overlay.items}, {"000001": 90, "000002": 95})
                    with self.assertRaisesRegex(ValueError, "canonical"):
                        writer(service, snapshot(fresh, [("000001", 80)]), path=full_path,
                               universe_size=1, full_universe_size=2)

    def test_partial_path_selection_preserves_full_and_preclose_ownership(self) -> None:
        resolve = web_shell_service._resolve_runtime_scan_snapshot_path
        self.assertEqual(resolve(universe_size=2, full_universe_size=3), Path("cache/latest_scan_partial.json"))
        self.assertEqual(resolve(universe_size=3, full_universe_size=3), Path("cache/latest_scan.json"))
        self.assertEqual(resolve(default_path=web_shell_service._PRECLOSE_SNAPSHOT_PATH,
            universe_size=2, full_universe_size=3, preclose_mode=True), web_shell_service._PRECLOSE_SNAPSHOT_PATH)
        service = object.__new__(web_shell_service.WebShellService)
        now = datetime(2026, 10, 13, 10, 0, tzinfo=timezone(timedelta(hours=9)))
        def meta(*, path):
            if path == web_shell_service._RUNTIME_PARTIAL_SNAPSHOT_PATH:
                return {"scanned_at": "2026-10-13T09:50:00+09:00"}
            if path == web_shell_service.DEFAULT_SNAPSHOT_PATH:
                return {"scanned_at": "2026-10-13T09:30:00+09:00"}
            return {}
        with patch.object(web_shell_service, "get_snapshot_meta", side_effect=meta):
            self.assertEqual(service._active_runtime_snapshot_path(now=now), web_shell_service._RUNTIME_PARTIAL_SNAPSHOT_PATH)
        self.assertEqual(service._snapshot_source_kind(web_shell_service._RUNTIME_PARTIAL_SNAPSHOT_PATH), "runtime_partial")

    def test_runtime_status_uses_common_core_count_instead_of_legacy_master(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe_cache = root / "universe_today.json"

            oversized_rows = [{"code": f"{index:06d}"} for index in range(949)]
            universe_cache.write_text(json.dumps({"items": oversized_rows}), encoding="utf-8")


            with (
                patch.object(web_shell_service, "_UNIVERSE_CACHE_PATH", universe_cache),

                patch.object(web_shell_service, "tradable_core_count", return_value=937, create=True),
            ):
                self.assertEqual(web_shell_service._current_common_universe_size(), 937)
    def test_refresh_scan_reports_skip_scope_when_snapshot_is_already_fresh(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED"})
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": web_shell_service._now_iso(),
        }

        result = web_shell_service.WebShellService._refresh_scan_before_real_start_if_needed(service)

        self.assertTrue(result["ok"])
        self.assertFalse(result["refreshed"])
        self.assertEqual(result["coverage_scope"], "skip")
        self.assertEqual(result["coverage_scope_reason"], "fresh_snapshot")
        persisted = service.state_store.load()
        self.assertEqual(persisted["last_start_scan_refresh_result"]["coverage_scope"], "skip")
        self.assertEqual(persisted["last_start_scan_refresh_progress"]["coverage_scope"], "skip")

    def test_existing_session_scan_reports_full_refresh_scope_and_cache_counts(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        saved_updates: list[dict] = []
        service._save_state_patch = lambda **updates: saved_updates.append(dict(updates))

        universe = [
            type("Meta", (), {"code": "000001"})(),
            type("Meta", (), {"code": "000002"})(),
            type("Meta", (), {"code": "000003"})(),
        ]
        rs_input_codes: list[str] = []

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        class _ScanService:
            def __init__(self, client, collector=None) -> None:
                self.client = client
                self.collector = collector
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}

            def start(self, metas) -> None:
                for meta in metas:
                    code = str(meta.code)
                    item = type("ScanItem", (), {"code": code})()
                    collected = {"code": code, "ok": code != "000003"}
                    self.collected_cache_all[code] = collected
                    if collected["ok"]:
                        self.collected_cache_pass[code] = collected
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results):
                return list(scan_items_by_code.values())

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                rs_input_codes.extend(sorted(collected_by_code))
                return {"count": len(collected_by_code)}

        class _Snapshot:
            def __init__(self, items):
                self.scanned_at = "2026-05-24T09:00:00+09:00"
                self.items = list(items)

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                return [f"rec-{index}" for index, _ in enumerate(rows, start=1)]

            def build_snapshot(self, rows):
                return _Snapshot(rows)

            def save_snapshot_json(self, snapshot, path):
                return path

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=1),
            patch.object(web_shell_service.time, "time", side_effect=[100.0, 102.5]),
        ):
            result = web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=0)

        self.assertEqual(result["coverage_scope"], "full")
        self.assertEqual(result["coverage_scope_reason"], "target_matches_full_universe")
        self.assertEqual(result["target_universe_size"], 3)
        self.assertEqual(result["full_universe_size"], 3)
        self.assertEqual(result["fresh_cache_count"], 1)
        self.assertEqual(result["stale_cache_count_estimate"], 2)
        self.assertEqual(rs_input_codes, ["000001", "000002", "000003"])
        progress_updates = [
            update["last_start_scan_refresh_progress"]
            for update in saved_updates
            if "last_start_scan_refresh_progress" in update
        ]
        self.assertTrue(progress_updates)
        self.assertEqual(progress_updates[0]["coverage_scope"], "full")
        self.assertEqual(progress_updates[0]["target_universe_size"], 3)
        self.assertEqual(progress_updates[0]["full_universe_size"], 3)
        self.assertEqual(progress_updates[0]["cached"], 1)
        self.assertEqual(progress_updates[0]["missing"], 2)
        self.assertEqual(progress_updates[0]["fresh_cache_count"], 1)
        self.assertEqual(progress_updates[0]["stale_cache_count_estimate"], 2)
        self.assertIn("scan_diagnostics", progress_updates[0])
        self.assertEqual(progress_updates[0]["scan_diagnostics"]["current_interval_ms"], 1200)
        self.assertFalse(bool(progress_updates[0]["scan_diagnostics"]["include_foreign_metrics"]))

    def test_existing_session_scan_disables_foreign_metrics_and_enables_overload_abort(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [type("Meta", (), {"code": "000001"})()]
        captured: dict[str, object] = {}

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        class _ScanService:
            def __init__(self, client, collector=None, interval_ms=200) -> None:
                self.client = client
                self.collector = collector
                self.interval_ms = interval_ms
                self.include_foreign_metrics = True
                self.abort_on_provider_overload = False
                self.overload_failure_threshold = 0
                self.abort_reason = None
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}
                self.stock_service = type("StockService", (), {"include_foreign_metrics": True})()

            def start(self, metas) -> None:
                captured["include_foreign_metrics"] = self.include_foreign_metrics
                captured["stock_include_foreign_metrics"] = self.stock_service.include_foreign_metrics
                captured["abort_on_provider_overload"] = self.abort_on_provider_overload
                captured["overload_failure_threshold"] = self.overload_failure_threshold
                for meta in metas:
                    code = str(meta.code)
                    item = type("ScanItem", (), {"code": code})()
                    self.collected_cache_all[code] = {"code": code}
                    self.collected_cache_pass[code] = {"code": code}
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results):
                return list(scan_items_by_code.values())

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                return {"count": len(collected_by_code)}

        class _Snapshot:
            def __init__(self, items):
                self.scanned_at = "2026-05-24T09:00:00+09:00"
                self.items = list(items)

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                return list(rows)

            def build_snapshot(self, rows):
                return _Snapshot(rows)

            def save_snapshot_json(self, snapshot, path):
                return path

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(web_shell_service.time, "time", side_effect=[120.0, 121.0]),
        ):
            result = web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=0)

        self.assertEqual(result["coverage_scope"], "full")
        self.assertFalse(bool(captured["include_foreign_metrics"]))
        self.assertFalse(bool(captured["stock_include_foreign_metrics"]))
        self.assertTrue(bool(captured["abort_on_provider_overload"]))
        self.assertEqual(captured["overload_failure_threshold"], 3)
        self.assertIn("scan_diagnostics", result)
        self.assertEqual(result["scan_diagnostics"]["current_interval_ms"], 1200)
        self.assertEqual(result["scan_diagnostics"]["provider_overload_failures"], 0)

    def test_existing_session_scan_raises_when_provider_overload_abort_reason_is_set(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [type("Meta", (), {"code": "000001"})()]

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        class _ScanService:
            def __init__(self, client, collector=None, interval_ms=200) -> None:
                self.client = client
                self.collector = collector
                self.interval_ms = interval_ms
                self.abort_reason = None
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}

            def start(self, metas) -> None:
                self.abort_reason = (
                    "Scan aborted after repeated provider overload errors: "
                    "get_daily_failed:gateway_request_queue_full: Gateway owner request queue is full."
                )

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(web_shell_service.time, "time", side_effect=[130.0, 131.0]),
        ):
            with self.assertRaisesRegex(RuntimeError, "provider overload errors"):
                web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=0)

    def test_preclose_prepare_deadline_stops_scan_without_publishing_partial_snapshot(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None
        universe = [type("Meta", (), {"code": code})() for code in ("000001", "000002")]
        observed = []
        deadline = datetime(2026, 10, 2, 14, 35, tzinfo=web_shell_service._KST)
        clock = {"now": deadline - timedelta(seconds=1)}

        class Collector:
            def __init__(self, client):
                pass

            def build_default_universe(self):
                return universe

        class Scan:
            def __init__(self, *args, **kwargs):
                self.collected_cache_all = {}
                self.collected_cache_pass = {}
                self.abort_reason = None
                self.running = True

            def stop(self):
                self.running = False

            def start(self, metas):
                for meta in metas:
                    if not self.running:
                        break
                    observed.append(meta.code)
                    clock["now"] = deadline
                    self.on_item_done(meta)

        with (
            patch.object(web_shell_service, "MarketDataCollector", Collector),
            patch.object(web_shell_service, "ScanService", Scan),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=2),
            patch.object(web_shell_service, "_now_kst", side_effect=lambda: clock["now"]),
            patch.object(web_shell_service, "_save_runtime_scan_snapshot") as publish,
        ):
            with self.assertRaisesRegex(RuntimeError, "preclose_prepare_scan_deadline_reached"):
                service._run_real_scan_with_existing_session(scan_deadline=deadline)
        self.assertEqual(observed, ["000001"])
        publish.assert_not_called()

    def test_existing_session_scan_reports_partial_refresh_scope_when_target_is_limited(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [
            type("Meta", (), {"code": "000001"})(),
            type("Meta", (), {"code": "000002"})(),
            type("Meta", (), {"code": "000003"})(),
        ]

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        class _ScanService:
            def __init__(self, client, collector=None) -> None:
                self.client = client
                self.collector = collector
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}

            def start(self, metas) -> None:
                for meta in metas:
                    code = str(meta.code)
                    item = type("ScanItem", (), {"code": code})()
                    self.collected_cache_all[code] = {"code": code}
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results):
                return list(scan_items_by_code.values())

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                return {"count": len(collected_by_code)}

        class _Snapshot:
            def __init__(self, items):
                self.scanned_at = "2026-05-24T09:00:00+09:00"
                self.items = list(items)

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                return list(rows)

            def build_snapshot(self, rows):
                return _Snapshot(rows)

            def save_snapshot_json(self, snapshot, path):
                return path

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(web_shell_service.time, "time", side_effect=[200.0, 201.0]),
        ):
            result = web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=2)

        self.assertEqual(result["coverage_scope"], "partial")
        self.assertEqual(result["coverage_scope_reason"], "target_is_subset_of_full_universe")
        self.assertEqual(result["target_universe_size"], 2)
        self.assertEqual(result["full_universe_size"], 3)
        self.assertEqual(result["stale_cache_count_estimate"], 2)

    def test_existing_session_scan_fails_when_no_symbol_has_valid_daily_data(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [type("Meta", (), {"code": "000001"})()]

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        class _ScanService:
            def __init__(self, client, collector=None) -> None:
                self.client = client
                self.collector = collector
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}

            def start(self, metas) -> None:
                for meta in metas:
                    code = str(meta.code)
                    item = type(
                        "ScanItem",
                        (),
                        {
                            "code": code,
                            "collected": type(
                                "Collected",
                                (),
                                {"ok": False, "error": "get_daily_failed:gateway_disconnected"},
                            )(),
                        },
                    )()
                    self.collected_cache_all[code] = type(
                        "Collected",
                        (),
                        {"code": code, "ok": False, "error": "get_daily_failed:gateway_disconnected"},
                    )()
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results):
                raise AssertionError("scan rows should not build when no valid daily data exists")

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                raise AssertionError("RS should not run when no valid daily data exists")

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                raise AssertionError("recommendations should not build when no valid daily data exists")

            def build_snapshot(self, rows):
                raise AssertionError("snapshot should not build when no valid daily data exists")

            def save_snapshot_json(self, snapshot, path):
                raise AssertionError("snapshot save should not run when no valid daily data exists")

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(web_shell_service.time, "time", side_effect=[210.0, 211.0]),
        ):
            with self.assertRaisesRegex(RuntimeError, "valid daily data"):
                web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=0)

    def test_existing_session_partial_scan_writes_dedicated_runtime_snapshot(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [
            type("Meta", (), {"code": "000001"})(),
            type("Meta", (), {"code": "000002"})(),
            type("Meta", (), {"code": "000003"})(),
        ]
        saved_paths: list[Path] = []

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        class _ScanService:
            def __init__(self, client, collector=None) -> None:
                self.client = client
                self.collector = collector
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}

            def start(self, metas) -> None:
                for meta in metas:
                    code = str(meta.code)
                    item = type("ScanItem", (), {"code": code})()
                    self.collected_cache_all[code] = {"code": code}
                    self.collected_cache_pass[code] = {"code": code}
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results):
                return list(scan_items_by_code.values())

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                return {"count": len(collected_by_code)}

        class _Snapshot:
            def __init__(self, items):
                self.scanned_at = "2026-05-24T09:00:00+09:00"
                self.items = list(items)

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                return list(rows)

            def build_snapshot(self, rows):
                return _Snapshot(rows)

            def save_snapshot_json(self, snapshot, path):
                saved_paths.append(Path(path))
                return path

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(web_shell_service.time, "time", side_effect=[200.0, 201.0]),
        ):
            result = web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=2)

        self.assertEqual(result["coverage_scope"], "partial")
        self.assertEqual(result["publish_mode"], "append")
        self.assertEqual(saved_paths, [Path("cache/latest_scan_partial.json")])

    def test_existing_session_scan_can_target_explicit_codes_for_append_refresh(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [
            type("Meta", (), {"code": "000001"})(),
            type("Meta", (), {"code": "000002"})(),
            type("Meta", (), {"code": "000003"})(),
        ]
        started_codes: list[str] = []

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

            def _build_meta(self, code):
                return type("Meta", (), {"code": str(code)})()

        class _ScanService:
            def __init__(self, client, collector=None, interval_ms=200) -> None:
                self.client = client
                self.collector = collector
                self.interval_ms = interval_ms
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}

            def start(self, metas) -> None:
                for meta in metas:
                    code = str(meta.code)
                    started_codes.append(code)
                    item = type("ScanItem", (), {"code": code})()
                    self.collected_cache_all[code] = {"code": code}
                    self.collected_cache_pass[code] = {"code": code}
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results):
                return list(scan_items_by_code.values())

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                return {"count": len(collected_by_code)}

        class _Snapshot:
            def __init__(self, items):
                self.scanned_at = "2026-05-24T09:00:00+09:00"
                self.items = list(items)

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                return list(rows)

            def build_snapshot(self, rows):
                return _Snapshot(rows)

            def save_snapshot_json(self, snapshot, path):
                return path

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(web_shell_service.time, "time", side_effect=[220.0, 221.0]),
        ):
            result = web_shell_service.WebShellService._run_real_scan_with_existing_session(
                service,
                scan_codes=["000003", "000001"],
            )

        self.assertEqual(started_codes, ["000003", "000001"])
        self.assertEqual(result["coverage_scope"], "partial")
        self.assertEqual(result["publish_mode"], "append")

    def test_existing_session_preclose_scan_saves_to_dedicated_preclose_snapshot_path(self) -> None:
        preserved_rs_items = []
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type(
            "Client",
            (),
            {
                "is_connected": lambda self: True,
                "get_current_price": lambda self, code: 10100,
            },
        )()
        service._save_state_patch = lambda **updates: None

        universe = [
            type("Meta", (), {"code": "000001"})(),
            type("Meta", (), {"code": "000002"})(),
            type("Meta", (), {"code": "000003"})(),
        ]
        saved_paths: list[Path] = []

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        class _Row:
            def __init__(self, code: str) -> None:
                self.code = code
                self.signal_state = "BULLISH_CANDIDATE"
                self.preclose_entry_score = 70.0
                self.total_score = 70.0
                self.rs_score = 70.0
                self.rs_scoring_version = "industry-lead-lag-daily-role-max-v1"
                self.lead_lag_status = "waiting"
                self.lead_lag_days = 2
                self.rs_gap = None
                self.similarity = None
                self.trade_plan = type(
                    "Plan",
                    (),
                    {
                        "trade_setup": "pullback",
                        "entry_min": 10000.0,
                        "entry_max": 10200.0,
                        "stop_loss": 9500.0,
                        "target_1": 11000.0,
                    },
                )()

        class _ScanService:
            def __init__(self, client, collector=None) -> None:
                self.client = client
                self.collector = collector
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}

            def start(self, metas) -> None:
                for meta in metas:
                    code = str(meta.code)
                    item = type("ScanItem", (), {"code": code})()
                    collected = {"code": code, "ok": code != "000002"}
                    self.collected_cache_all[code] = collected
                    if collected["ok"]:
                        self.collected_cache_pass[code] = collected
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results, current_price_by_code=None):
                if hasattr(rs_results, "by_code"):
                    preserved_rs_items.extend(rs_results.by_code.values())
                return [_Row(code) for code in scan_items_by_code.keys()]

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                return {"count": len(collected_by_code)}

        class _Snapshot:
            def __init__(self, items):
                self.scanned_at = "2026-05-24T14:55:00+09:00"
                self.items = list(items)

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                return list(rows)

            def build_snapshot(self, rows):
                return _Snapshot(rows)

            def save_snapshot_json(self, snapshot, path):
                saved_paths.append(Path(path))
                return path

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(
                web_shell_service.time,
                "time",
                side_effect=range(300, 312),
            ),
        ):
            result = web_shell_service.WebShellService._run_real_scan_with_existing_session(
                service,
                scan_limit=0,
                preclose_mode=True,
            )
            service._get_live_price_map = lambda codes: (
                {},
                [
                    {
                        "code": "*",
                        "error": (
                            "Kiwoom network request failed: Temporary failure "
                            "in name resolution secret=must-not-leak"
                        ),
                    }
                ],
            )
            failed = (
                web_shell_service.WebShellService._run_real_scan_with_existing_session(
                    service,
                    scan_limit=0,
                    preclose_mode=True,
                )
            )
            reference = _Row("000001")
            unavailable_reference = _Row("000002")
            with patch.object(
                web_shell_service,
                "load_snapshot_json",
                return_value=_Snapshot([reference, unavailable_reference]),
            ):
                preserved_rs_items.clear()
                partial = web_shell_service.WebShellService._run_real_scan_with_existing_session(
                    service, scan_codes=["000001", "000002"], preclose_mode=True,
                )
                reference.rs_scoring_version = "official-industry-laggard-follow-pit-v2"
                with self.assertRaisesRegex(RuntimeError, "daily lead/lag reference is incompatible"):
                    web_shell_service.WebShellService._run_real_scan_with_existing_session(
                        service, scan_codes=["000001", "000002"], preclose_mode=True,
                    )

        self.assertEqual(result["scan_profile"], "preclose_intraday")
        self.assertEqual(partial["coverage_scope"], "partial")
        self.assertTrue(preserved_rs_items)
        preserved_by_code = {item.code: item for item in preserved_rs_items}
        self.assertEqual(preserved_by_code["000001"].lead_lag_status, "waiting")
        self.assertEqual(preserved_by_code["000001"].lead_lag_days, 2)
        self.assertEqual(
            preserved_by_code["000002"].lead_lag_status,
            "insufficient_sample",
        )
        self.assertEqual(preserved_by_code["000002"].total_score, 0.0)
        for item in preserved_by_code.values():
            self.assertEqual(item.rs_scoring_version, "industry-lead-lag-daily-role-max-v1")
            self.assertIsNone(item.rs_gap)
            self.assertIsNone(item.similarity)
        self.assertEqual(result["snapshot_kind"], "preclose_intraday")
        self.assertEqual(result["intraday_price_count"], 3)
        self.assertEqual(result["preclose_quote_error_count"], 0)
        self.assertEqual(result["preclose_quote_error_counts_by_class"], {})
        self.assertEqual(failed["intraday_price_count"], 0)
        self.assertEqual(failed["preclose_quote_error_count"], 1)
        self.assertEqual(
            failed["preclose_quote_error_counts_by_class"],
            {"dns": 1},
        )
        self.assertEqual(failed["preclose_quote_error_codes"], ["*"])
        self.assertIn("live_quote_dns", failed["preclose_quote_blockers"])
        self.assertNotIn("must-not-leak", str(failed))
        self.assertEqual(
            saved_paths,
            [
                Path("cache/latest_scan_preclose.json"),
                Path("cache/latest_scan_preclose.json"),
                Path("cache/latest_scan_preclose.json"),
            ],
        )

    def test_existing_session_scan_refreshes_stale_top_daily_candidates_before_snapshot(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [
            type("Meta", (), {"code": "000001"})(),
            type("Meta", (), {"code": "000002"})(),
            type("Meta", (), {"code": "000003"})(),
        ]
        refresh_calls: list[dict] = []

        class _Collected:
            def __init__(self, code: str) -> None:
                self.code = code
                self.name = code
                self.meta = type("Meta", (), {"code": code, "name": code, "group_key": None, "industry": None})()
                self.daily_df = {"code": code}
                self.ok = True
                self.error = None
                self.warnings = []
                self.debug_info = {}

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

            def collect_daily(self, code, end_yyyymmdd=None, *, meta=None, force_refresh=False):
                refresh_calls.append({"code": code, "force_refresh": force_refresh})
                return _Collected(str(code))

        class _Row:
            def __init__(self, code: str) -> None:
                self.code = code
                self.signal_state = "BULLISH_CANDIDATE"

        class _ScanService:
            def __init__(self, client, collector=None) -> None:
                self.client = client
                self.collector = collector
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}
                self.daily_cache_all = {}
                self.daily_cache_pass = {}

            def start(self, metas) -> None:
                for meta in metas:
                    code = str(meta.code)
                    item = type("ScanItem", (), {"code": code, "collected": type("Collected", (), {"ok": True})()})()
                    self.collected_cache_all[code] = {"code": code, "ok": True}
                    self.collected_cache_pass[code] = {"code": code, "ok": True}
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results, current_price_by_code=None):
                return [_Row(code) for code in scan_items_by_code.keys()]

            def build_scan_item_result(self, collected):
                return type("ScanItem", (), {"code": collected.code, "ok": True, "collected": collected})()

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                return {"count": len(collected_by_code)}

        class _Snapshot:
            def __init__(self, items):
                self.scanned_at = "2026-05-24T14:55:00+09:00"
                self.items = list(items)

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                return list(rows)

            def build_snapshot(self, rows):
                return _Snapshot(rows)

            def save_snapshot_json(self, snapshot, path):
                return path

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(web_shell_service, "_intraday_scan_data_window_open", return_value=True),
            patch.object(web_shell_service, "_daily_cache_age_minutes", return_value=90.0),
            patch.object(web_shell_service.time, "time", side_effect=[300.0, 301.0]),
        ):
            result = web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=0)

        self.assertEqual(result["targeted_daily_refresh"]["refreshed"], 3)
        self.assertEqual(len(refresh_calls), 3)
        self.assertTrue(all(call["force_refresh"] for call in refresh_calls))

    def test_existing_session_scan_refreshes_positions_and_pending_orders_before_top_candidates(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None
        service.position_service = type(
            "PositionService",
            (),
            {"list_positions": lambda self: [{"code": "000004", "qty": 1}]},
        )()
        service.order_store = type(
            "OrderStore",
            (),
            {"list_pending": lambda self, limit=100: [{"code": "000003", "action": "BUY"}]},
        )()

        universe = [
            type("Meta", (), {"code": "000001"})(),
            type("Meta", (), {"code": "000002"})(),
            type("Meta", (), {"code": "000003"})(),
            type("Meta", (), {"code": "000004"})(),
        ]
        refresh_calls: list[dict] = []

        class _Collected:
            def __init__(self, code: str) -> None:
                self.code = code
                self.name = code
                self.meta = type("Meta", (), {"code": code, "name": code, "group_key": None, "industry": None})()
                self.daily_df = {"code": code}
                self.ok = True
                self.error = None
                self.warnings = []
                self.debug_info = {}

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

            def collect_daily(self, code, end_yyyymmdd=None, *, meta=None, force_refresh=False):
                refresh_calls.append({"code": str(code), "force_refresh": force_refresh})
                return _Collected(str(code))

        class _Row:
            def __init__(self, code: str) -> None:
                self.code = code
                self.signal_state = "BULLISH_CANDIDATE" if code in {"000001", "000002"} else "BEARISH_WATCH"
                self.total_score = 90.0 if code == "000001" else 80.0
                self.rs_score = self.total_score
                self.quality_score = 50.0
                self.group_key = "G1"
                self.trade_plan = type("Plan", (), {"trade_setup": "pullback"})()
                self.preclose_entry_score = self.total_score

        class _ScanService:
            def __init__(self, client, collector=None) -> None:
                self.client = client
                self.collector = collector
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}
                self.daily_cache_all = {}
                self.daily_cache_pass = {}

            def start(self, metas) -> None:
                for meta in metas:
                    code = str(meta.code)
                    item = type("ScanItem", (), {"code": code, "collected": type("Collected", (), {"ok": True})()})()
                    self.collected_cache_all[code] = {"code": code, "ok": True}
                    self.collected_cache_pass[code] = {"code": code, "ok": True}
                    if self.on_item_done is not None:
                        self.on_item_done(item)

            def build_all_main_rows(self, scan_items_by_code, rs_results, current_price_by_code=None):
                return [_Row(code) for code in scan_items_by_code.keys()]

            def build_scan_item_result(self, collected):
                return type("ScanItem", (), {"code": collected.code, "ok": True, "collected": collected})()

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                return {"count": len(collected_by_code)}

        class _Snapshot:
            def __init__(self, items):
                self.scanned_at = "2026-05-24T14:55:00+09:00"
                self.items = list(items)

        class _RecommendationService:
            def build_recommendations(self, rows, **kwargs):
                return list(rows)

            def build_snapshot(self, rows):
                return _Snapshot(rows)

            def save_snapshot_json(self, snapshot, path):
                return path

        with (
            patch.dict(web_shell_service.os.environ, {"KIWOM_SCAN_TARGETED_DAILY_REFRESH_LIMIT": "3"}),
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "RecommendationService", _RecommendationService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(web_shell_service, "_intraday_scan_data_window_open", return_value=True),
            patch.object(web_shell_service, "_daily_cache_age_minutes", return_value=90.0),
            patch.object(web_shell_service.time, "time", side_effect=[300.0, 301.0]),
        ):
            result = web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=0)

        self.assertEqual([call["code"] for call in refresh_calls], ["000004", "000003", "000001"])
        self.assertEqual(result["targeted_daily_refresh"]["target_codes"], ["000004", "000003", "000001"])
        self.assertTrue(all(call["force_refresh"] for call in refresh_calls))

    def test_targeted_daily_refresh_does_not_inject_position_outside_tradable_core(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        refresh_calls: list[str] = []

        class _Collected:
            code = "000001"
            daily_df = {"code": "000001"}
            ok = True

        class _Collector:
            client = object()

            def collect_daily(self, code, **kwargs):
                refresh_calls.append(str(code))
                return _Collected()

        class _ScanService:
            collected_cache_all = {}
            collected_cache_pass = {}
            daily_cache_all = {}
            daily_cache_pass = {}

            def build_scan_item_result(self, collected):
                return type("ScanItem", (), {"code": collected.code, "ok": True})()

        with patch.object(
            web_shell_service,
            "_daily_cache_age_minutes",
            return_value=90.0,
        ):
            result = web_shell_service.WebShellService._refresh_scan_daily_candidates_if_needed(
                service,
                collector=_Collector(),
                scan_service=_ScanService(),
                scan_items_by_code={},
                target_codes=["444490", "000001"],
                meta_by_code={"000001": object()},
                max_age_minutes=45.0,
            )

        self.assertEqual(refresh_calls, ["000001"])
        self.assertEqual(result["refreshed"], 1)
        self.assertEqual(result["skipped_non_universe_codes"], ["444490"])

    def test_existing_session_scan_blocks_large_after_hours_refresh_without_cache(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [type("Meta", (), {"code": f"{index:06d}"})() for index in range(100)]

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=0),
            patch.object(
                web_shell_service,
                "_now_kst",
                return_value=web_shell_service.datetime(2026, 5, 24, 23, 45, tzinfo=web_shell_service._KST),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "market data window is closed"):
                web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=0)

    def test_existing_session_scan_reports_zero_collection_before_rs_compute(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: None

        universe = [type("Meta", (), {"code": "000001"})()]

        class _Collector:
            def __init__(self, client) -> None:
                self.client = client

            def build_default_universe(self):
                return list(universe)

        class _ScanService:
            def __init__(self, client, collector=None) -> None:
                self.client = client
                self.collector = collector
                self._timer = None
                self.on_item_done = None
                self.collected_cache_all = {}
                self.collected_cache_pass = {}

            def start(self, metas) -> None:
                return None

        class _RSService:
            def compute_from_collected(self, collected_by_code):
                raise AssertionError("RS should not run with zero collected symbols")

        with (
            patch.object(web_shell_service, "MarketDataCollector", _Collector),
            patch.object(web_shell_service, "ScanService", _ScanService),
            patch.object(web_shell_service, "RSService", _RSService),
            patch.object(web_shell_service, "_count_fresh_daily_cache_codes", return_value=1),
            patch.object(web_shell_service.time, "time", side_effect=[300.0, 301.0]),
        ):
            with self.assertRaisesRegex(RuntimeError, "collected 0 symbols"):
                web_shell_service.WebShellService._run_real_scan_with_existing_session(service, scan_limit=0)

    def test_refresh_candidate_scan_persists_skip_contract_in_public_state(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        runtime_profile = (
            web_shell_service._load_current_runtime_parameter_profile()
        )
        runtime_fingerprint = runtime_profile["profile_fingerprint"]
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "last_real_scan_runtime_profile_fingerprint": (
                    runtime_fingerprint
                ),
            }
        )
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": web_shell_service._now_iso(),
            "runtime_parameter_profile_fingerprint": runtime_fingerprint,
        }
        service.get_autotrade_state = lambda: service.state_store.load()

        result = web_shell_service.WebShellService.refresh_candidate_scan(service)

        self.assertTrue(result["ok"])
        self.assertEqual(result["scan_refresh"]["coverage_scope"], "skip")
        self.assertEqual(result["state"]["last_start_scan_refresh_result"]["coverage_scope"], "skip")

    def test_refresh_candidate_scan_persists_blocked_status_and_error_when_engine_is_active(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "RUNNING"})
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service.get_autotrade_state = lambda: service.state_store.load()

        result = web_shell_service.WebShellService.refresh_candidate_scan(service)

        self.assertFalse(result["ok"])
        self.assertEqual(result["scan_refresh"]["reason"], "scan_refresh_blocked_engine_active")
        self.assertEqual(result["state"]["last_start_scan_refresh_status"], "blocked")
        self.assertEqual(
            result["state"]["last_start_scan_refresh_error"],
            "Stop the autotrade engine before refreshing the candidate scan.",
        )
        self.assertEqual(
            result["state"]["last_start_scan_refresh_result"]["reason"],
            "scan_refresh_blocked_engine_active",
        )

    def test_refresh_candidate_scan_persists_failed_status_and_error_when_existing_session_scan_raises(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        stale_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED"})
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._load_candidate_snapshot = lambda limit=100, force=False: {"scanned_at": stale_scan}
        service._start_scan_refresh_lock = threading.Lock()
        service._run_real_scan_with_existing_session = lambda scan_limit=0: (_ for _ in ()).throw(
            RuntimeError("get_daily_failed:gateway_disconnected")
        )
        service.get_autotrade_state = lambda: service.state_store.load()

        result = web_shell_service.WebShellService.refresh_candidate_scan(service)

        self.assertFalse(result["ok"])
        self.assertEqual(result["scan_refresh"]["reason"], "start_scan_refresh_failed")
        self.assertEqual(result["scan_refresh"]["error"], "get_daily_failed:gateway_disconnected")
        self.assertEqual(result["state"]["last_start_scan_refresh_status"], "failed")
        self.assertEqual(
            result["state"]["last_start_scan_refresh_error"],
            "get_daily_failed:gateway_disconnected",
        )
        self.assertEqual(
            result["state"]["last_start_scan_refresh_result"]["reason"],
            "start_scan_refresh_failed",
        )

    def test_refresh_scan_persists_cooldown_status_in_public_state(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        stale_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "last_start_scan_refresh_attempt_at": web_shell_service._now_iso(),
                "last_start_scan_refresh_status": "ok",
            }
        )
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._load_candidate_snapshot = lambda limit=100, force=False: {"scanned_at": stale_scan}
        service._start_scan_refresh_lock = threading.Lock()

        result = web_shell_service.WebShellService._refresh_scan_before_real_start_if_needed(service)

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "start_scan_refresh_cooldown")
        persisted = service.state_store.load()
        self.assertEqual(persisted["last_start_scan_refresh_status"], "cooldown")
        self.assertEqual(persisted["last_start_scan_refresh_result"]["reason"], "start_scan_refresh_cooldown")

    def test_public_refresh_candidate_scan_bypasses_cooldown_and_runs_refresh(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        stale_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        fresh_scan = web_shell_service._now_iso()
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "last_start_scan_refresh_attempt_at": web_shell_service._now_iso(),
                "last_start_scan_refresh_status": "ok",
            }
        )
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._load_candidate_snapshot = lambda limit=100, force=False: {"scanned_at": fresh_scan if force else stale_scan}
        service._start_scan_refresh_lock = threading.Lock()
        service._run_real_scan_with_existing_session = lambda scan_limit=0: {
            "path": "cache\\latest_scan.json",
            "scanned_at": fresh_scan,
            "items": 10,
            "coverage_scope": "full",
            "coverage_scope_reason": "target_matches_full_universe",
            "target_universe_size": 10,
            "full_universe_size": 10,
            "fresh_cache_count": 10,
            "stale_cache_count_estimate": 0,
        }
        service.get_autotrade_state = lambda: service.state_store.load()

        result = web_shell_service.WebShellService.refresh_candidate_scan(service)

        self.assertTrue(result["ok"])
        self.assertEqual(result["scan_refresh"]["reason"], "start_scan_refresh_done")
        self.assertEqual(result["state"]["last_start_scan_refresh_status"], "ok")
        self.assertEqual(result["state"]["last_start_scan_refresh_result"]["reason"], "start_scan_refresh_done")

    def test_refresh_scan_persists_running_status_when_another_refresh_is_active(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        stale_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "last_start_scan_refresh_status": "running",
            }
        )
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._load_candidate_snapshot = lambda limit=100, force=False: {"scanned_at": stale_scan}
        service._start_scan_refresh_lock = threading.Lock()
        service._start_scan_refresh_lock.acquire()
        try:
            result = web_shell_service.WebShellService._refresh_scan_before_real_start_if_needed(service)
        finally:
            service._start_scan_refresh_lock.release()

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "start_scan_refresh_in_progress")
        persisted = service.state_store.load()
        self.assertEqual(persisted["last_start_scan_refresh_status"], "running")
        self.assertEqual(persisted["last_start_scan_refresh_result"]["reason"], "start_scan_refresh_in_progress")

    def test_get_autotrade_state_exposes_last_scan_refresh_contract_fields(self) -> None:
        class _DummyPositionService:
            def list_positions(self) -> list[dict]:
                return []

        class _DummyOrderStore:
            def list_pending(self, _limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _DummyExecutionConfig:
            max_new_buys_per_cycle = 2

        class _DummyExecutionService:
            config = _DummyExecutionConfig()

        fresh_scan = web_shell_service._now_iso()
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "candidate_snapshot": {
                    "built_at": fresh_scan,
                    "scanned_at": fresh_scan,
                    "candidate_count": 2,
                    "candidates": [{"code": "000001"}, {"code": "000002"}],
                },
                "last_live_sync_at": fresh_scan,
                "last_live_sync_status": "OK",
                "last_start_scan_refresh_status": "ok",
                "last_start_scan_refresh_error": None,
                "last_start_scan_refresh_result": {
                    "ok": True,
                    "refreshed": True,
                    "reason": "start_scan_refresh_done",
                    "coverage_scope": "partial",
                    "coverage_scope_reason": "target_is_subset_of_full_universe",
                    "target_universe_size": 2,
                    "full_universe_size": 3,
                    "fresh_cache_count": 1,
                    "stale_cache_count_estimate": 1,
                },
                "last_start_scan_refresh_progress": {
                    "done": 2,
                    "total": 2,
                    "pass": 1,
                    "cached": 1,
                    "missing": 1,
                    "coverage_scope": "partial",
                    "coverage_scope_reason": "target_is_subset_of_full_universe",
                    "target_universe_size": 2,
                    "full_universe_size": 3,
                    "fresh_cache_count": 1,
                    "stale_cache_count_estimate": 1,
                    "updated_at": fresh_scan,
                },
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: service.state_store.load()["candidate_snapshot"]
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = web_shell_service.WebShellService.get_autotrade_state(service)

        self.assertEqual(state["last_start_scan_refresh_result"]["coverage_scope"], "partial")
        self.assertEqual(state["last_start_scan_refresh_result"]["fresh_cache_count"], 1)
        self.assertEqual(state["last_start_scan_refresh_progress"]["coverage_scope"], "partial")
        self.assertEqual(state["last_start_scan_refresh_progress"]["stale_cache_count_estimate"], 1)

    def test_get_autotrade_state_flags_stalled_in_progress_cycle(self) -> None:
        class _DummyPositionService:
            def list_positions(self) -> list[dict]:
                return []

        class _DummyOrderStore:
            def list_pending(self, _limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _DummyExecutionConfig:
            max_new_buys_per_cycle = 2

        class _DummyExecutionService:
            config = _DummyExecutionConfig()

        fresh_scan = web_shell_service._now_iso()
        stalled_start = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=5)).isoformat(timespec="seconds")
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "PRICE_WARMUP",
                "cycle_started_at": stalled_start,
                "candidate_snapshot": {
                    "built_at": fresh_scan,
                    "scanned_at": fresh_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "000001"}],
                },
                "last_live_sync_at": fresh_scan,
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: service.state_store.load()["candidate_snapshot"]
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = web_shell_service.WebShellService.get_autotrade_state(service)

        self.assertTrue(state["cycle_stalled"])
        self.assertEqual(state["cycle_started_at"], stalled_start)
        self.assertIn("stalled", state["start_reason"].lower())
        self.assertIn("cycle_stalled", state["operator_runtime_warning"]["codes"])
        self.assertGreaterEqual(float(state["cycle_stalled_for_seconds"] or 0.0), 180.0)

    def test_get_autotrade_state_does_not_flag_paused_engine_as_stalled_cycle(self) -> None:
        class _DummyPositionService:
            def list_positions(self) -> list[dict]:
                return []

        class _DummyOrderStore:
            def list_pending(self, _limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _DummyExecutionConfig:
            max_new_buys_per_cycle = 2

        class _DummyExecutionService:
            config = _DummyExecutionConfig()

        fresh_scan = web_shell_service._now_iso()
        old_cycle_start = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=10)).isoformat(timespec="seconds")
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "PAUSED",
                "cycle_started_at": old_cycle_start,
                "candidate_snapshot": {
                    "built_at": fresh_scan,
                    "scanned_at": fresh_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "000001"}],
                },
                "last_live_sync_at": fresh_scan,
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: service.state_store.load()["candidate_snapshot"]
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = web_shell_service.WebShellService.get_autotrade_state(service)

        self.assertFalse(state["cycle_stalled"])
        self.assertNotIn("cycle_stalled", state["operator_runtime_warning"]["codes"])
        self.assertEqual(state["start_reason"], "Engine is already active.")

    def test_running_progress_schema_is_initialized_before_scan_details_are_known(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        stale_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED"})
        saved_updates: list[dict] = []

        def save_patch(**updates):
            saved_updates.append(dict(updates))
            service.state_store.save({**service.state_store.load(), **updates})

        service._save_state_patch = save_patch
        service._load_candidate_snapshot = lambda limit=100, force=False: {"scanned_at": stale_scan}
        service._start_scan_refresh_lock = threading.Lock()
        service._run_real_scan_with_existing_session = lambda scan_limit=0: {
            "coverage_scope": "full",
            "coverage_scope_reason": "target_matches_full_universe",
            "target_universe_size": 3,
            "full_universe_size": 3,
            "fresh_cache_count": 1,
            "stale_cache_count_estimate": 2,
        }

        web_shell_service.WebShellService._refresh_scan_before_real_start_if_needed(service)

        first_progress = next(
            update["last_start_scan_refresh_progress"]
            for update in saved_updates
            if "last_start_scan_refresh_progress" in update
        )
        self.assertIn("coverage_scope", first_progress)
        self.assertIn("coverage_scope_reason", first_progress)
        self.assertIn("fresh_cache_count", first_progress)
        self.assertIn("stale_cache_count_estimate", first_progress)
        self.assertIsNone(first_progress["coverage_scope"])
        self.assertIsNone(first_progress["fresh_cache_count"])

    def test_start_autofixable_blocker_detection(self) -> None:
        self.assertTrue(
            web_shell_service._only_start_autofixable_blockers(
                [
                    "Candidate scan is older than 180 minutes.",
                    "A fresh live account sync is required before real trading.",
                ]
            )
        )
        self.assertTrue(
            web_shell_service._only_start_autofixable_blockers(
                ["Candidate scan time is unknown."]
            )
        )
        self.assertFalse(
            web_shell_service._only_start_autofixable_blockers(
                ["Candidate scan is older than 180 minutes.", "Kiwoom login is required."]
            )
        )

    def test_real_scan_command_uses_full_scan_without_limit(self) -> None:
        command = web_shell_service._real_scan_command(scan_limit=0)

        self.assertEqual(command[0], sys.executable)
        self.assertTrue(command[1].endswith("scripts\\run_real_scan.py") or command[1].endswith("scripts/run_real_scan.py"))
        self.assertNotIn("--limit", command)

    def test_real_scan_command_can_limit_explicitly(self) -> None:
        command = web_shell_service._real_scan_command(scan_limit=10000)

        self.assertIn("--limit", command)
        self.assertIn("10000", command)
        self.assertIn("--publish-partial", command)

    def test_existing_session_scan_wrapper_checks_login_once_per_scan(self) -> None:
        class _Client:
            def __init__(self) -> None:
                self.connected_checks = 0

            def is_connected(self) -> bool:
                self.connected_checks += 1
                return True

        client = _Client()
        wrapper = web_shell_service._ExistingSessionOnlyKiwoomClient(client)

        wrapper.ensure_login()
        wrapper.ensure_login()

        self.assertEqual(client.connected_checks, 1)

    def test_runtime_cycle_refreshes_stale_real_buy_scan_when_window_is_open(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: False})()
        stale_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        calls = []

        def refresh(**kwargs) -> dict:
            calls.append(kwargs)
            return {
                "ok": True,
                "refreshed": True,
                "reason": "start_scan_refresh_done",
                "snapshot_scanned_at": web_shell_service._now_iso(),
            }

        service._refresh_scan_before_real_start_if_needed = refresh

        result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
            service,
            candidate_snapshot={"scanned_at": stale_scan},
            mode="real",
            buy_window_open=True,
        )

        self.assertTrue(result["ok"])
        self.assertTrue(result["attempted"])
        self.assertTrue(result["refreshed"])
        self.assertEqual(result["trigger"], "runtime_buy_scan_stale")
        self.assertEqual(calls, [{"max_age_minutes": None}])

    def test_runtime_cycle_does_not_launch_full_scan_for_stale_preclose_snapshot(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: True})()
        older_preclose_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=61)).isoformat(timespec="seconds")
        service._refresh_scan_before_real_start_if_needed = lambda **kwargs: self.fail(
            "the runtime loop must not launch a full preclose scan"
        )

        result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
            service,
            candidate_snapshot={
                "scanned_at": older_preclose_scan,
                "source_kind": "preclose_intraday",
            },
            mode="real",
            buy_window_open=True,
        )

        self.assertFalse(result["ok"])
        self.assertFalse(result["attempted"])
        self.assertFalse(result["refreshed"])
        self.assertEqual(result["reason"], "preclose_scheduler_snapshot_required")
        self.assertEqual(result["preclose_refresh_max_age_minutes"], 15.0)

    def test_runtime_cycle_does_not_launch_full_scan_when_preclose_snapshot_is_missing(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: True})()
        fresh_default_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=5)).isoformat(timespec="seconds")
        service._refresh_scan_before_real_start_if_needed = lambda **kwargs: self.fail(
            "the scheduler owns preclose snapshot generation"
        )

        result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
            service,
            candidate_snapshot={"scanned_at": fresh_default_scan, "source_kind": "default"},
            mode="real",
            buy_window_open=True,
        )

        self.assertFalse(result["ok"])
        self.assertFalse(result["attempted"])
        self.assertFalse(result["refreshed"])
        self.assertEqual(result["reason"], "preclose_scheduler_snapshot_required")

    def test_runtime_cycle_rejects_preclose_snapshot_older_than_fifteen_minutes(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: True})()
        fresh_preclose_scan = (
            web_shell_service._now_kst() - web_shell_service.timedelta(minutes=16)
        ).isoformat(timespec="seconds")
        service._refresh_scan_before_real_start_if_needed = lambda **kwargs: self.fail(
            "the runtime loop must not launch a full preclose scan"
        )

        result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
            service,
            candidate_snapshot={
                "scanned_at": fresh_preclose_scan,
                "source_kind": "preclose_intraday",
            },
            mode="real",
            buy_window_open=True,
        )

        self.assertFalse(result["ok"])
        self.assertFalse(result["attempted"])
        self.assertEqual(result["reason"], "preclose_scheduler_snapshot_required")
        self.assertEqual(result["preclose_refresh_max_age_minutes"], 15.0)

    def test_runtime_cycle_does_not_refresh_stale_scan_when_buy_window_is_closed(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: False})()
        stale_scan = "2026-05-27T04:28:09+09:00"
        service._refresh_scan_before_real_start_if_needed = lambda: self.fail("refresh should not run")

        with patch.object(
            web_shell_service,
            "_now_kst",
            return_value=web_shell_service.datetime(2026, 5, 27, 7, 30, tzinfo=web_shell_service._KST),
        ):
            result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
                service,
                candidate_snapshot={"scanned_at": stale_scan},
                mode="real",
                buy_window_open=False,
            )

        self.assertFalse(result["ok"])
        self.assertFalse(result["attempted"])
        self.assertEqual(result["reason"], "buy_window_closed")

    def test_runtime_cycle_waits_for_buy_window_during_preopen_warmup(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: False})()
        service.risk_service = type("Risk", (), {"config": type("Config", (), {"buy_start_hour": 9, "buy_start_minute": 15})()})()
        stale_scan = "2026-05-27T07:29:09+09:00"
        service._refresh_scan_before_real_start_if_needed = lambda **kwargs: self.fail("preopen warmup should wait for the buy window")

        with patch.object(
            web_shell_service,
            "_now_kst",
            return_value=web_shell_service.datetime(2026, 5, 27, 8, 31, tzinfo=web_shell_service._KST),
        ):
            result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
                service,
                candidate_snapshot={"scanned_at": stale_scan},
                mode="real",
                buy_window_open=False,
            )

        self.assertTrue(result["ok"])
        self.assertFalse(result["attempted"])
        self.assertEqual(result["reason"], "buy_window_closed")

    def test_runtime_cycle_keeps_fresh_intraday_premarket_scan_without_repeating_refresh(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: False})()
        service.risk_service = type("Risk", (), {"config": type("Config", (), {"buy_start_hour": 9, "buy_start_minute": 15})()})()
        service._refresh_scan_before_real_start_if_needed = lambda **kwargs: self.fail("fresh intraday preopen scan should not refresh")

        with patch.object(
            web_shell_service,
            "_now_kst",
            return_value=web_shell_service.datetime(2026, 5, 27, 8, 51, tzinfo=web_shell_service._KST),
        ):
            result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
                service,
                candidate_snapshot={"scanned_at": "2026-05-27T08:31:00+09:00"},
                mode="real",
                buy_window_open=False,
            )

        self.assertTrue(result["ok"])
        self.assertFalse(result["attempted"])
        self.assertEqual(result["reason"], "scan_already_fresh")
        self.assertTrue(result["real_scan_fresh"])
        self.assertTrue(result["candidate_snapshot_cache_refresh_due"])
        self.assertEqual(result["candidate_snapshot_cache_refresh_minutes"], 15.0)
        self.assertEqual(result["real_scan_max_age_minutes"], 30.0)
        self.assertEqual(
            result["freshness_note"],
            "candidate_snapshot_cache_older_than_refresh_window_but_real_scan_still_trade_fresh",
        )

    def test_runtime_cycle_reuses_trade_fresh_source_when_local_cache_window_expired(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: False})()
        service.risk_service = type("Risk", (), {"config": type("Config", (), {"buy_start_hour": 9, "buy_start_minute": 15})()})()
        service._refresh_scan_before_real_start_if_needed = lambda **kwargs: self.fail(
            "a trade-fresh 1,984-symbol source must not start a synchronous broker rescan"
        )

        with patch.object(
            web_shell_service,
            "_now_kst",
            return_value=web_shell_service.datetime(2026, 5, 27, 9, 40, tzinfo=web_shell_service._KST),
        ):
            result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
                service,
                candidate_snapshot={"scanned_at": "2026-05-27T09:18:00+09:00"},
                mode="real",
                buy_window_open=True,
            )

        self.assertTrue(result["ok"])
        self.assertFalse(result["attempted"])
        self.assertEqual(result["reason"], "scan_already_fresh")
        self.assertTrue(result["candidate_snapshot_cache_refresh_due"])

    def test_start_does_not_rescan_for_locally_recalculable_profile_change(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        shortterm_profile = web_shell_service.build_default_shortterm_profile()
        service.state_store = _MemoryStateStore(
            {"last_real_scan_runtime_profile_fingerprint": "a" * 64}
        )
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": web_shell_service._now_iso(),
            "runtime_parameter_profile_fingerprint": "b" * 64,
            "shortterm_parameter_profile": shortterm_profile,
        }
        service._run_real_scan_with_existing_session = lambda **kwargs: self.fail(
            "outer, RS, and quality parameters are recalculated from sealed source rows"
        )

        result = web_shell_service.WebShellService._refresh_scan_before_real_start_if_needed(
            service
        )

        self.assertTrue(result["ok"])
        self.assertFalse(result["refreshed"])
        self.assertEqual(result["reason"], "scan_already_fresh")

    def test_non_default_pattern_profile_still_requires_source_rescan(self) -> None:
        profile = web_shell_service.build_default_shortterm_profile()
        changed = json.loads(json.dumps(profile))
        changed["pattern_parameters"]["slope20_weight"] += 1

        self.assertTrue(
            web_shell_service._shortterm_profile_requires_source_scan_refresh(
                changed
            )
        )
        self.assertFalse(
            web_shell_service._shortterm_profile_requires_source_scan_refresh(
                profile
            )
        )

    def test_real_start_with_open_positions_defers_stale_scan_refresh_until_buy_window(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED", "mode": "real"})
        service.client = type("Client", (), {"external_session_gateway": True})()
        start_calls: list[str] = []
        service.execution_service = type("Execution", (), {"start": lambda _self, mode: start_calls.append(mode)})()
        service.position_service = type("PositionService", (), {"list_positions": lambda _self: [{"code": "217270", "qty": 1}]})()
        service.order_store = type("OrderStore", (), {"list_pending": lambda _self, limit=200: []})()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service.get_gateway_status = lambda: {"connected": True, "capabilities": {"order_submit": True}}
        service.prepare_account_session = lambda: {"auth_status": "ready"}
        service.get_account_auth_status = lambda: {"auth_status": "ready"}
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        }
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        service._auto_optimize_candidate_weights_before_start = lambda: self.fail(
            "after-hours position-management start should defer candidate optimization"
        )
        service._refresh_scan_before_real_start_if_needed = lambda: self.fail("premarket position-management start should defer scan refresh")
        service._build_autotrade_readiness = lambda **kwargs: {
            "live_ready": False,
            "live_blockers": ["Candidate scan is older than 180 minutes."],
        }
        service._buy_window_status = lambda: (False, "New buys start at 09:15 KST.")
        service.get_autotrade_state = lambda: service.state_store.load()

        payload = web_shell_service.WebShellService._start_autotrade_locked(service, mode="real", confirm_live=True)

        self.assertEqual(start_calls, ["real"])
        self.assertEqual(payload["last_cycle_status"], "STARTING")

    def test_guarded_real_start_with_open_positions_defers_scan_inside_buy_window(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "mode": "real",
                "new_buys_paused": True,
            }
        )
        service.client = type("Client", (), {"external_session_gateway": True})()
        start_calls: list[str] = []
        service.execution_service = type(
            "Execution", (), {"start": lambda _self, mode: start_calls.append(mode)}
        )()
        service.position_service = type(
            "PositionService",
            (),
            {"list_positions": lambda _self: [{"code": "217270", "qty": 1}]},
        )()
        service.order_store = type(
            "OrderStore", (), {"list_pending": lambda _self, limit=200: []}
        )()
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        service.get_gateway_status = lambda: {
            "connected": True,
            "capabilities": {"order_submit": True},
        }
        service.prepare_account_session = lambda: {"auth_status": "ready"}
        service.get_account_auth_status = lambda: {"auth_status": "ready"}
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": (
                web_shell_service._now_kst()
                - web_shell_service.timedelta(minutes=181)
            ).isoformat(timespec="seconds")
        }
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        service._auto_optimize_candidate_weights_before_start = lambda: self.fail(
            "guarded position monitoring must not optimize BUY candidates"
        )
        service._refresh_scan_before_real_start_if_needed = lambda: self.fail(
            "guarded position monitoring must not launch a candidate scan"
        )
        service._build_autotrade_readiness = lambda **kwargs: {
            "live_ready": False,
            "live_blockers": ["Candidate scan is older than 180 minutes."],
        }
        service._buy_window_status = lambda: (True, "")
        service.get_autotrade_state = lambda: service.state_store.load()

        payload = web_shell_service.WebShellService._start_autotrade_locked(
            service, mode="real", confirm_live=True
        )

        self.assertEqual(start_calls, ["real"])
        self.assertEqual(payload["last_cycle_status"], "STARTING")

    def test_real_start_allows_reference_snapshot_before_buy_window_without_open_positions(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED", "mode": "real"})
        service.client = type("Client", (), {"external_session_gateway": True})()
        start_calls: list[str] = []
        service.execution_service = type("Execution", (), {"start": lambda _self, mode: start_calls.append(mode)})()
        service.position_service = type("PositionService", (), {"list_positions": lambda _self: []})()
        service.order_store = type("OrderStore", (), {"list_pending": lambda _self, limit=200: []})()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service.get_gateway_status = lambda: {"connected": True, "capabilities": {"order_submit": True}}
        service.prepare_account_session = lambda: {"auth_status": "ready"}
        service.get_account_auth_status = lambda: {"auth_status": "ready"}
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": "2026-05-26T18:10:00+09:00"
        }
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        service._auto_optimize_candidate_weights_before_start = lambda: {"ok": True}
        service._refresh_scan_before_real_start_if_needed = lambda: self.fail("premarket reference start should not force scan refresh")
        service._build_autotrade_readiness = lambda **kwargs: {
            "live_ready": False,
            "live_blockers": [
                "Candidate scan is older than 180 minutes.",
                "A successful live account sync is required before real trading.",
            ],
        }
        service._buy_window_status = lambda: (False, "New buys start at 09:15 KST.")
        service.get_autotrade_state = lambda: service.state_store.load()

        with patch.object(
            web_shell_service,
            "_now_kst",
            return_value=web_shell_service.datetime(2026, 5, 27, 8, 45, tzinfo=web_shell_service._KST),
        ):
            payload = web_shell_service.WebShellService._start_autotrade_locked(service, mode="real", confirm_live=True)

        self.assertEqual(start_calls, ["real"])
        self.assertEqual(payload["last_cycle_status"], "STARTING")

    def test_real_start_auto_optimizes_candidate_weights_before_engine_start(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED", "mode": "real"})
        service.client = type("Client", (), {"external_session_gateway": True})()
        events: list[str] = []
        service.execution_service = type("Execution", (), {"start": lambda _self, mode: events.append(f"start:{mode}")})()
        service.position_service = type("PositionService", (), {"list_positions": lambda _self: []})()
        service.order_store = type("OrderStore", (), {"list_pending": lambda _self, limit=200: []})()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service.get_gateway_status = lambda: {"connected": True, "capabilities": {"order_submit": True}}
        service.get_account_auth_status = lambda: {"auth_status": "ready"}
        service.prepare_account_session = lambda: {"auth_status": "ready"}
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "scanned_at": web_shell_service._now_iso(),
            "candidate_count": 3,
        }
        service._auto_optimize_candidate_weights_before_start = lambda: events.append("auto_optimize") or {"ok": True}
        service._refresh_scan_before_real_start_if_needed = lambda: {"ok": True, "reason": "scan_already_fresh"}
        service._build_autotrade_readiness = lambda **kwargs: {"live_ready": True, "live_blockers": [], "can_start": True}
        service._buy_window_status = lambda: (True, "")
        service.get_autotrade_state = lambda: service.state_store.load()

        payload = web_shell_service.WebShellService._start_autotrade_locked(service, mode="real", confirm_live=True)

        self.assertEqual(events, ["auto_optimize", "start:real"])
        self.assertEqual(payload["last_cycle_status"], "STARTING")

    def test_run_autotrade_cycle_uses_reference_snapshot_before_buy_window(self) -> None:
        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _Positions:
            def list_positions(self) -> list[dict]:
                return []

        class _ExecutionConfig:
            max_new_buys_per_cycle = 2

        class _Execution:
            config = _ExecutionConfig()

            def monitor_and_sell(self, **kwargs) -> list[dict]:
                return []

            def _consecutive_stop_loss_count(self) -> int:
                return 0

            def stop(self) -> None:
                return None

        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "PAUSED", "mode": "real"})
        service.order_store = _Orders()
        service.position_service = _Positions()
        service.execution_service = _Execution()
        service.risk_service = web_shell_service.RiskService()
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._cached_account_payload = lambda: {"auth_status": "ready"}
        service._refresh_account_for_loop = lambda force=False: {"auth_status": "ready", "orderable_cash": 1000000.0}
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        service._stop_requested_since = lambda cycle_started_at: False
        service._finish_stopped_cycle = lambda **kwargs: self.fail("cycle should not stop")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": "2026-05-27T07:29:09+09:00",
            "scanned_at": "2026-05-27T07:29:09+09:00",
            "candidate_count": 0,
            "candidates": [],
        }
        service._restore_cached_position_strategy_context = lambda snapshot: {"updated": False}
        service._build_context_live_watch_set = lambda **kwargs: {"codes": [], "count": 0, "categories": {}}
        service._collect_current_prices = lambda **kwargs: ({}, {}, [])
        service._record_context_live_prices = lambda **kwargs: {"tracked_codes": 0}
        service._context_feed_status = lambda **kwargs: {
            "status": "OFF",
            "reason": "",
            "code_count": 0,
            "live_count": 0,
            "covered_count": 0,
        }
        service._build_live_group_context = lambda **kwargs: {}
        service._paper_cash_balance = lambda: 0.0
        service._available_cash_from_account = lambda snapshot: 1000000.0
        service._account_equity = lambda snapshot, cash_balance=0.0: 1000000.0
        service._decorate_candidate_for_runtime = lambda item, **kwargs: dict(item)
        refresh_calls = []
        service._refresh_scan_during_real_cycle_if_needed = lambda **kwargs: refresh_calls.append(dict(kwargs)) or {
            "ok": True,
            "attempted": False,
            "refreshed": False,
            "reason": "premarket_reference_snapshot",
        }

        with patch.object(
            web_shell_service,
            "_now_kst",
            return_value=web_shell_service.datetime(2026, 5, 27, 8, 31, tzinfo=web_shell_service._KST),
        ):
            summary = web_shell_service.WebShellService.run_autotrade_cycle(service)

        self.assertEqual(len(refresh_calls), 1)
        self.assertFalse(refresh_calls[0]["buy_window_open"])
        self.assertEqual(summary["cycle_scan_refresh"]["reason"], "premarket_reference_snapshot")
        self.assertEqual(summary["engine_state"], "PAUSED")

    def test_run_autotrade_cycle_keeps_fresh_live_sync_when_lock_is_already_held(self) -> None:
        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _Positions:
            def list_positions(self) -> list[dict]:
                return []

        class _ExecutionConfig:
            max_new_buys_per_cycle = 2

        class _Execution:
            config = _ExecutionConfig()

            def monitor_and_sell(self, **kwargs) -> list[dict]:
                return []

            def stop(self) -> None:
                return None

            def _consecutive_stop_loss_count(self) -> int:
                return 0

        fresh_sync = web_shell_service._now_iso()
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "PAUSED",
                "mode": "real",
                "last_live_sync_status": "OK",
                "last_live_sync_at": fresh_sync,
            }
        )
        service.order_store = _Orders()
        service.position_service = _Positions()
        service.execution_service = _Execution()
        service.risk_service = web_shell_service.RiskService()
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._buy_window_status = lambda: (False, "New buys start at 09:15 KST.")
        service._cached_account_payload = lambda: {"auth_status": "ready"}
        service._refresh_account_for_loop = lambda force=False: {"auth_status": "ready", "orderable_cash": 1000000.0}
        service._maybe_sync_positions_from_live_account = lambda force=False: {
            "ok": True,
            "skipped": True,
            "reason": "sync_in_progress",
        }
        service._stop_requested_since = lambda cycle_started_at: False
        service._finish_stopped_cycle = lambda **kwargs: self.fail("cycle should not stop")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": "2026-05-27T07:29:09+09:00",
            "scanned_at": "2026-05-27T07:29:09+09:00",
            "candidate_count": 0,
            "candidates": [],
        }
        service._restore_cached_position_strategy_context = lambda snapshot: {"updated": False}
        service._build_context_live_watch_set = lambda **kwargs: {"codes": [], "count": 0, "categories": {}}
        service._collect_current_prices = lambda **kwargs: ({}, {}, [])
        service._record_context_live_prices = lambda **kwargs: {"tracked_codes": 0}
        service._context_feed_status = lambda **kwargs: {
            "status": "OFF",
            "reason": "",
            "code_count": 0,
            "live_count": 0,
            "covered_count": 0,
        }
        service._build_live_group_context = lambda **kwargs: {}
        service._paper_cash_balance = lambda: 0.0
        service._available_cash_from_account = lambda snapshot: 1000000.0
        service._account_equity = lambda snapshot, cash_balance=0.0: 1000000.0
        service._decorate_candidate_for_runtime = lambda item, **kwargs: dict(item)
        service._refresh_scan_during_real_cycle_if_needed = lambda **kwargs: {
            "ok": True,
            "attempted": False,
            "refreshed": False,
            "reason": "premarket_reference_snapshot",
        }

        with patch.object(
            web_shell_service,
            "_now_kst",
            return_value=web_shell_service.datetime(2026, 5, 27, 8, 31, tzinfo=web_shell_service._KST),
        ):
            summary = web_shell_service.WebShellService.run_autotrade_cycle(service)

        self.assertEqual(summary["live_sync_status"], "OK")
        self.assertIsNone(summary["live_sync_error"])
        persisted = service.state_store.load()
        self.assertEqual(persisted["last_live_sync_status"], "OK")
        self.assertIsNone(persisted["last_live_sync_error"])

    def test_run_autotrade_cycle_rechecks_stop_before_live_buy_submit(self) -> None:
        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _Positions:
            def list_positions(self) -> list[dict]:
                return []

        class _ExecutionConfig:
            max_new_buys_per_cycle = 2

        class _Execution:
            config = _ExecutionConfig()

            def __init__(self) -> None:
                self.buy_calls = 0

            def monitor_and_sell(self, **kwargs) -> list[dict]:
                return []

            def evaluate_and_buy(self, **kwargs) -> dict:
                self.buy_calls += 1
                return {"ok": True, "code": "005930", "cash_delta": -100000.0}

            def _consecutive_stop_loss_count(self) -> int:
                return 0

            def stop(self) -> None:
                return None

        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "RUNNING", "mode": "real"})
        service.order_store = _Orders()
        service.position_service = _Positions()
        service.execution_service = _Execution()
        service.risk_service = web_shell_service.RiskService()
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._buy_window_status = lambda: (True, None)
        service._cached_account_payload = lambda: {"auth_status": "ready"}
        service._refresh_account_for_loop = lambda force=False: {"auth_status": "ready", "orderable_cash": 1000000.0}
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        stop_checks = {"count": 0}

        def _stop_requested_since(cycle_started_at):
            stop_checks["count"] += 1
            return stop_checks["count"] >= 5

        service._stop_requested_since = _stop_requested_since
        service._finish_stopped_cycle = lambda **kwargs: self.fail("cycle should only stop after pre-submit buy gate")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": "2026-06-04T10:00:00+09:00",
            "scanned_at": web_shell_service._now_iso(),
            "candidate_count": 1,
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung",
                    "group_key": "semiconductor",
                    "runtime_execution_status": "now",
                    "preflight_ready": True,
                    "runtime_total_score": 70.0,
                    "price_source": "live",
                }
            ],
        }
        service._restore_cached_position_strategy_context = lambda snapshot: {"updated": False}
        service._build_context_live_watch_set = lambda **kwargs: {"codes": ["005930"], "count": 1, "categories": {}}
        service._collect_current_prices = lambda **kwargs: ({"005930": 70000.0}, {"005930": "live"}, [])
        service._record_context_live_prices = lambda **kwargs: {"tracked_codes": 1}
        service._context_feed_status = lambda **kwargs: {
            "status": "LIVE",
            "reason": "",
            "code_count": 1,
            "live_count": 1,
            "covered_count": 1,
        }
        service._build_live_group_context = lambda **kwargs: {}
        service._paper_cash_balance = lambda: 0.0
        service._available_cash_from_account = lambda snapshot: 1000000.0
        service._account_equity = lambda snapshot, cash_balance=0.0: 1000000.0
        service._decorate_candidate_for_runtime = lambda item, **kwargs: dict(item)
        service._refresh_scan_during_real_cycle_if_needed = lambda **kwargs: {
            "ok": True,
            "attempted": False,
            "refreshed": False,
            "reason": "scan_already_fresh",
        }
        service._pending_buy_group_count = lambda group_key: 0

        summary = web_shell_service.WebShellService.run_autotrade_cycle(service)

        self.assertEqual(service.execution_service.buy_calls, 0)
        self.assertEqual(summary["buy_actions"], [])
        self.assertEqual(summary["engine_state"], "STOPPED")
        self.assertEqual(summary["skipped_buys"][0]["reason"], "Stop requested before live buy submit.")

    def test_run_autotrade_cycle_new_buys_paused_allows_sells_but_skips_buys(self) -> None:
        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _Positions:
            def list_positions(self) -> list[dict]:
                return []

        class _ExecutionConfig:
            max_new_buys_per_cycle = 2

        class _Execution:
            config = _ExecutionConfig()

            def __init__(self) -> None:
                self.buy_calls = 0
                self.sell_calls = 0

            def monitor_and_sell(self, **kwargs) -> list[dict]:
                self.sell_calls += 1
                return [{"ok": True, "action": "SELL", "code": "000270", "cash_delta": 100000.0}]

            def evaluate_and_buy(self, **kwargs) -> dict:
                self.buy_calls += 1
                return {"ok": True, "code": "005930", "cash_delta": -100000.0}

            def _consecutive_stop_loss_count(self) -> int:
                return 0

            def stop(self) -> None:
                return None

        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "RUNNING",
                "mode": "real",
                "new_buys_paused": True,
                "new_buys_paused_reason": "operator_risk_exit",
            }
        )
        service.order_store = _Orders()
        service.position_service = _Positions()
        service.execution_service = _Execution()
        service.risk_service = web_shell_service.RiskService()
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._buy_window_status = lambda: (True, None)
        service._cached_account_payload = lambda: {"auth_status": "ready"}
        service._refresh_account_for_loop = lambda force=False: {"auth_status": "ready", "orderable_cash": 1000000.0}
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        service._stop_requested_since = lambda cycle_started_at: False
        service._finish_stopped_cycle = lambda **kwargs: self.fail("cycle should not stop")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": "2026-06-04T10:00:00+09:00",
            "scanned_at": web_shell_service._now_iso(),
            "candidate_count": 1,
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung",
                    "group_key": "semiconductor",
                    "runtime_execution_status": "now",
                    "preflight_ready": True,
                    "runtime_total_score": 70.0,
                    "price_source": "live",
                }
            ],
        }
        service._restore_cached_position_strategy_context = lambda snapshot: {"updated": False}
        service._build_context_live_watch_set = lambda **kwargs: {"codes": ["005930"], "count": 1, "categories": {}}
        service._collect_current_prices = lambda **kwargs: ({"005930": 70000.0}, {"005930": "live"}, [])
        service._record_context_live_prices = lambda **kwargs: {"tracked_codes": 1}
        service._context_feed_status = lambda **kwargs: {
            "status": "LIVE",
            "reason": "",
            "code_count": 1,
            "live_count": 1,
            "covered_count": 1,
        }
        service._build_live_group_context = lambda **kwargs: {}
        service._paper_cash_balance = lambda: 0.0
        service._available_cash_from_account = lambda snapshot: 1000000.0
        service._account_equity = lambda snapshot, cash_balance=0.0: 1000000.0
        service._decorate_candidate_for_runtime = lambda item, **kwargs: dict(item)
        service._refresh_scan_during_real_cycle_if_needed = lambda **kwargs: {
            "ok": True,
            "attempted": False,
            "refreshed": False,
            "reason": "scan_already_fresh",
        }
        service._pending_buy_group_count = lambda group_key: 0

        summary = web_shell_service.WebShellService.run_autotrade_cycle(service)

        self.assertEqual(service.execution_service.sell_calls, 1)
        self.assertEqual(service.execution_service.buy_calls, 0)
        self.assertEqual(summary["sell_actions"][0]["code"], "000270")
        self.assertEqual(summary["buy_actions"], [])
        self.assertTrue(summary["new_buys_paused"])
        self.assertEqual(summary["new_buy_block_reason"], "operator_risk_exit")
        self.assertEqual(summary["market_regime"]["market_risk_off_score"], 0.0)
        self.assertEqual(
            summary["market_regime"]["group_breadth_weakness_score"],
            0.0,
        )
        self.assertEqual(summary["market_regime"]["context_weakening_score"], 0.0)

    def test_broker_account_context_rechecks_persisted_buy_pause_at_submit_boundary(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "RUNNING",
                "mode": "real",
                "new_buys_paused": True,
                "new_buys_paused_reason": "public_trading_data_not_ready",
            }
        )
        service.get_account_auth_status = lambda: {"resolved_account_no": "masked"}
        service._ensure_primary_ready_payload = lambda payload, timeout_sec: payload
        service._build_autotrade_readiness = lambda **_kwargs: {
            "live_ready": True,
            "live_blockers": [],
        }

        buy_context = web_shell_service.WebShellService._get_broker_account_context(
            service,
            side="buy",
        )
        sell_context = web_shell_service.WebShellService._get_broker_account_context(
            service,
            side="sell",
        )

        self.assertFalse(buy_context["live_ready"])
        self.assertEqual(
            buy_context["reason"],
            "public_trading_data_not_ready",
        )
        self.assertTrue(sell_context["live_ready"])
        self.assertEqual(sell_context["reason"], "")

    def test_run_once_0841_disk_profile_mismatch_monitors_without_late_profile_apply(
        self,
    ) -> None:
        events: list[str] = []

        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _Positions:
            def list_positions(self) -> list[dict]:
                return []

        class _ExecutionConfig:
            max_new_buys_per_cycle = 2

        class _Execution:
            config = _ExecutionConfig()

            def __init__(self) -> None:
                self.buy_calls = 0
                self.monitor_calls = 0

            def monitor_and_sell(self, **kwargs) -> list[dict]:
                self.monitor_calls += 1
                events.append("monitor_and_sell")
                return []

            def evaluate_and_buy(self, **kwargs) -> dict:
                self.buy_calls += 1
                return {
                    "ok": True,
                    "code": "005930",
                    "cash_delta": -100000.0,
                }

            def _consecutive_stop_loss_count(self) -> int:
                return 0

            def stop(self) -> None:
                return None

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = Path(temp_dir.name)
        scheduler = trading_scheduler.LinuxTradingScheduler(
            trading_scheduler.parse_args(
                [
                    "--project-root",
                    str(root),
                    "--status-path",
                    str(root / "tmp" / "scheduler.json"),
                ]
            )
        )
        now = datetime(2026, 7, 20, 8, 41, tzinfo=timezone(timedelta(hours=9)))
        active_fingerprint = "b" * 64
        session_date = now.date().isoformat()
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "RUNNING",
                "mode": "real",
                "premarket_parameter_policy": {
                    "policy_id": "sealed-policy",
                    "session_date": session_date,
                },
                "premarket_parameter_policy_status": "ready",
                "runtime_parameter_profile_fingerprint": active_fingerprint,
                "runtime_parameter_consumer_profile_fingerprint": (
                    active_fingerprint
                ),
            }
        )
        service._runtime_parameter_consumer_policy_id = "sealed-policy"
        service.order_store = _Orders()
        service.position_service = _Positions()
        service.execution_service = _Execution()
        service.risk_service = web_shell_service.RiskService()
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        service._apply_pending_candidate_weights_at_cycle_boundary = (
            lambda state: (
                state,
                {"applied": False, "reason": "no_pending_weights"},
            )
        )
        service._sanitize_candidate_weight_state = lambda state=None: (
            dict(state or service.state_store.load()),
            {"remediated": False, "reason": "already_current"},
        )
        service._buy_window_status = lambda: (True, None)
        service._cached_account_payload = lambda: {"auth_status": "ready"}
        service._refresh_account_for_loop = lambda force=False: {
            "auth_status": "ready",
            "orderable_cash": 1000000.0,
        }
        service._maybe_sync_positions_from_live_account = lambda force=False: {
            "ok": True
        }
        service._stop_requested_since = lambda cycle_started_at: False
        service._finish_stopped_cycle = lambda **kwargs: self.fail(
            "cycle should not stop"
        )
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": "2026-06-04T10:00:00+09:00",
            "scanned_at": now.isoformat(timespec="seconds"),
            "candidate_count": 1,
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung",
                    "group_key": "semiconductor",
                    "runtime_execution_status": "now",
                    "preflight_ready": True,
                    "runtime_total_score": 70.0,
                    "price_source": "live",
                }
            ],
        }
        service._restore_cached_position_strategy_context = lambda snapshot: {
            "updated": False
        }
        service._build_context_live_watch_set = lambda **kwargs: {
            "codes": ["005930"],
            "count": 1,
            "categories": {},
        }
        service._collect_current_prices = lambda **kwargs: (
            {"005930": 70000.0},
            {"005930": "live"},
            [],
        )
        service._record_context_live_prices = lambda **kwargs: {
            "tracked_codes": 1
        }
        service._context_feed_status = lambda **kwargs: {
            "status": "LIVE",
            "reason": "",
            "code_count": 1,
            "live_count": 1,
            "covered_count": 1,
        }
        service._build_live_group_context = lambda **kwargs: {}
        service._paper_cash_balance = lambda: 0.0
        service._available_cash_from_account = lambda snapshot: 1000000.0
        service._account_equity = (
            lambda snapshot, cash_balance=0.0: 1000000.0
        )
        service._decorate_candidate_for_runtime = lambda item, **kwargs: dict(item)
        service._refresh_scan_during_real_cycle_if_needed = lambda **kwargs: {
            "ok": True,
            "attempted": False,
            "refreshed": False,
            "reason": "scan_already_fresh",
        }
        service._pending_buy_group_count = lambda group_key: 0

        cycle_summary: dict = {}

        def autotrade_tick(_now) -> None:
            cycle_summary.update(
                web_shell_service.WebShellService.run_autotrade_cycle(service)
            )

        def fake_http(_method: str, url: str, **_kwargs):
            if url.endswith("/health"):
                return {"ok": True}
            if url.endswith("/api/account/prepare"):
                return {
                    "data": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "financial_snapshot_ready": True,
                        "resolved_account_no": "1234567890",
                        "account_queries_complete": True,
                        "prepare_completed": True,
                    }
                }
            self.assertTrue(url.endswith("/api/autotrade/premarket/weights"))
            events.append("profile_apply_attempt")
            return {
                "data": {
                    "ok": True,
                    "status": "ready",
                    "runtime_parameter_profile_fingerprint": active_fingerprint,
                    "consumer_profile_fingerprint": active_fingerprint,
                }
            }

        scheduler.now = lambda: now
        scheduler.delegate._autotrade_tick = autotrade_tick
        with patch.dict(
            os.environ,
            {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
            clear=False,
        ), patch.object(
            trading_scheduler.base,
            "_http_json",
            side_effect=fake_http,
        ), patch.object(
            web_shell_service,
            "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
            scheduler.active_profile_path,
        ), patch.object(
            web_shell_service,
            "_now_kst",
            return_value=now,
        ):
            scheduler_result = scheduler.run_once(now)

        self.assertEqual(service.execution_service.monitor_calls, 1)
        self.assertEqual(service.execution_service.buy_calls, 0)
        self.assertEqual(events, ["monitor_and_sell"])
        self.assertEqual(cycle_summary["buy_actions"], [])
        self.assertTrue(cycle_summary["new_buys_paused"])
        self.assertEqual(
            cycle_summary["new_buy_block_reason"],
            "runtime_parameter_consumers_not_ready",
        )
        self.assertFalse(scheduler.active_profile_path.exists())
        self.assertFalse(scheduler_result["last_premarket_weights"]["ok"])

    def test_run_autotrade_cycle_blocks_buys_but_keeps_monitoring_when_preclose_snapshot_is_missing(self) -> None:
        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

            def realized_pnl_today(self) -> float:
                return 0.0

        class _Positions:
            def list_positions(self) -> list[dict]:
                return []

        class _ExecutionConfig:
            max_new_buys_per_cycle = 2

        class _Execution:
            config = _ExecutionConfig()

            def __init__(self) -> None:
                self.buy_calls = 0
                self.monitor_calls = 0

            def monitor_and_sell(self, **kwargs) -> list[dict]:
                self.monitor_calls += 1
                return []

            def evaluate_and_buy(self, **kwargs) -> dict:
                self.buy_calls += 1
                return {"ok": True, "code": "005930", "cash_delta": -100000.0}

            def _consecutive_stop_loss_count(self) -> int:
                return 0

            def stop(self) -> None:
                return None

        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "RUNNING", "mode": "real"})
        service.order_store = _Orders()
        service.position_service = _Positions()
        service.execution_service = _Execution()
        service.risk_service = web_shell_service.RiskService()
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        service._buy_window_status = lambda: (True, None)
        service._cached_account_payload = lambda: {"auth_status": "ready"}
        service._refresh_account_for_loop = lambda force=False: {
            "auth_status": "ready",
            "orderable_cash": 1000000.0,
        }
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        service._stop_requested_since = lambda cycle_started_at: False
        service._finish_stopped_cycle = lambda **kwargs: self.fail("cycle should not stop")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": "2026-07-27T14:56:09+09:00",
            "scanned_at": "2026-07-27T14:56:08+09:00",
            "source_kind": "default",
            "candidate_count": 1,
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung",
                    "group_key": "semiconductor",
                    "runtime_execution_status": "now",
                    "preflight_ready": True,
                    "runtime_total_score": 70.0,
                    "price_source": "live",
                }
            ],
        }
        service._restore_cached_position_strategy_context = lambda snapshot: {"updated": False}
        service._build_context_live_watch_set = lambda **kwargs: {
            "codes": ["005930"],
            "count": 1,
            "categories": {"005930": "candidate"},
        }
        service._collect_current_prices = lambda **kwargs: (
            {"005930": 70000.0},
            {"005930": "live"},
            [],
        )
        service._record_context_live_prices = lambda **kwargs: {"tracked_codes": 1}
        service._context_feed_status = lambda **kwargs: {
            "status": "LIVE",
            "reason": "",
            "code_count": 1,
            "live_count": 1,
            "covered_count": 1,
        }
        service._build_live_group_context = lambda **kwargs: {}
        service._paper_cash_balance = lambda: 0.0
        service._available_cash_from_account = lambda snapshot: 1000000.0
        service._account_equity = lambda snapshot, cash_balance=0.0: 1000000.0
        service._decorate_candidate_for_runtime = lambda item, **kwargs: dict(item)
        service._refresh_scan_during_real_cycle_if_needed = lambda **kwargs: {
            "ok": False,
            "attempted": False,
            "refreshed": False,
            "reason": "preclose_scheduler_snapshot_required",
        }
        block_reason = "The scheduled preclose candidate snapshot is not active."
        service._preclose_snapshot_buy_block_reason = lambda snapshot: block_reason
        service._pending_buy_group_count = lambda group_key: 0

        summary = web_shell_service.WebShellService.run_autotrade_cycle(service)

        self.assertEqual(service.execution_service.monitor_calls, 1)
        self.assertEqual(service.execution_service.buy_calls, 0)
        self.assertEqual(summary["actionable_count"], 0)
        self.assertEqual(summary["buy_actions"], [])
        self.assertTrue(summary["new_buys_paused"])
        self.assertEqual(summary["new_buy_block_reason"], block_reason)
        self.assertTrue(summary["preclose_snapshot_buy_blocked"])
        self.assertEqual(summary["preclose_snapshot_buy_block_reason"], block_reason)

    def test_set_new_buys_paused_persists_operator_brake_state(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "RUNNING",
                "mode": "real",
                "live_watch_set": {
                    "feed_status": "LIVE",
                    "feed_reason": "quotes_ready",
                    "count": 12,
                    "live_count": 9,
                },
            }
        )
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service.get_autotrade_state = lambda: service.state_store.load()

        enabled = web_shell_service.WebShellService.set_new_buys_paused(
            service,
            enabled=True,
            reason="operator_risk_exit",
            source="test",
        )
        enabled_control = web_shell_service.WebShellService.get_autotrade_control_state(
            service
        )
        disabled = web_shell_service.WebShellService.set_new_buys_paused(
            service,
            enabled=False,
            reason="risk_exit_done",
            source="test",
        )

        self.assertTrue(enabled["new_buys_paused"])
        self.assertEqual(enabled["new_buys_paused_reason"], "operator_risk_exit")
        self.assertEqual(
            enabled_control["new_buys_paused_updated_by"],
            "test",
        )
        self.assertIsNotNone(enabled_control["new_buys_paused_updated_at"])
        self.assertEqual(enabled_control["context_feed_status"], "LIVE")
        self.assertEqual(enabled_control["context_feed_reason"], "quotes_ready")
        self.assertEqual(enabled_control["context_watch_count"], 12)
        self.assertEqual(enabled_control["context_live_count"], 9)
        self.assertFalse(disabled["new_buys_paused"])
        self.assertEqual(disabled["new_buys_paused_reason"], "risk_exit_done")

        service.state_store.save(
            {
                **service.state_store.load(),
                "live_watch_set": {
                    "feed_status": "IDLE",
                    "feed_reason": "watch_empty",
                    "count": 0,
                    "live_count": 0,
                },
                "last_cycle_summary": {
                    "context_watch_count": 12,
                    "context_live_count": 9,
                },
            }
        )
        empty_control = web_shell_service.WebShellService.get_autotrade_control_state(
            service
        )
        self.assertEqual(empty_control["context_watch_count"], 0)
        self.assertEqual(empty_control["context_live_count"], 0)

    def test_stopped_state_without_stop_timestamp_does_not_cancel_active_cycle(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "stop_requested_at": None,
            }
        )
        cycle_started_at = web_shell_service._now_iso()

        self.assertFalse(
            web_shell_service.WebShellService._stop_requested_since(
                service,
                cycle_started_at,
            )
        )

    def test_stop_timestamp_after_cycle_start_cancels_active_cycle(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        cycle_started_at = web_shell_service._now_iso()
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "stop_requested_at": web_shell_service._now_iso(),
            }
        )

        self.assertTrue(
            web_shell_service.WebShellService._stop_requested_since(
                service,
                cycle_started_at,
            )
        )

    def test_stop_autotrade_records_source_and_reason(self) -> None:
        class _Execution:
            def __init__(self) -> None:
                self.stopped = False

            def stop(self) -> None:
                self.stopped = True

        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

        for engine_state in ("RUNNING", "ERROR"):
            with self.subTest(engine_state=engine_state):
                service = object.__new__(web_shell_service.WebShellService)
                service.state_store = _MemoryStateStore(
                    {"engine_state": engine_state, "mode": "real", "last_cycle_error": "retained evidence"}
                )
                service.execution_service = _Execution()
                service.order_store = _Orders()
                service.get_autotrade_state = lambda: self.fail(
                    "stop receipt must not build the heavyweight full autotrade state"
                )

                result = web_shell_service.WebShellService.stop_autotrade(
                    service,
                    source="discord_autotrade_ops",
                    reason="discord_stop_command",
                )

                self.assertTrue(service.execution_service.stopped)
                self.assertEqual(result["engine_state"], "STOPPING")
                self.assertEqual(result["stop_requested_source"], "discord_autotrade_ops")
                self.assertEqual(result["stop_requested_reason"], "discord_stop_command")
                self.assertIsNotNone(result["stop_requested_at"])
                self.assertFalse(result["is_engine_active"])
                self.assertEqual(result["pending_orders_count"], 0)
                self.assertEqual(service.state_store.load()["last_cycle_error"], "retained evidence")

    def test_start_autotrade_rejects_concurrent_start_request(self) -> None:
        class _Execution:
            def start(self, mode: str) -> None:
                raise AssertionError("concurrent start must be rejected before engine start")

        class _Positions:
            def list_positions(self) -> list[dict]:
                return []

        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED", "mode": "real"})
        service.execution_service = _Execution()
        service.position_service = _Positions()
        service.order_store = _Orders()
        service._engine_start_lock = threading.Lock()
        service._engine_start_lock.acquire()
        service.get_account_auth_status = lambda: {"connected": False}
        service._build_autotrade_readiness = lambda **kwargs: {"live_ready": False, "live_blockers": [], "can_start": True}
        service._buy_window_status = lambda: (True, None)
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service.get_autotrade_state = lambda: service.state_store.load()

        try:
            with self.assertRaisesRegex(RuntimeError, "Autotrade engine start is already in progress"):
                web_shell_service.WebShellService.start_autotrade(service, mode="real", confirm_live=True)
        finally:
            service._engine_start_lock.release()


class ChartCycleCompositionTests(unittest.TestCase):
    """Run the real API cycle with synthetic account/quotes and recording executors."""

    def setUp(self):
        self.now = datetime(2026, 10, 13, 9, 16, tzinfo=timezone(timedelta(hours=9)))
        for name, value in (("_now_kst", self.now), ("_now_iso", self.now.isoformat())):
            patched = patch.object(web_shell_service, name, return_value=value)
            patched.start()
            self.addCleanup(patched.stop)
        self.calls = []
        self.service = s = object.__new__(web_shell_service.WebShellService)
        s.state_store = _MemoryStateStore({"engine_state": "RUNNING", "mode": "real"})
        s._save_state_patch = lambda **updates: s.state_store.save({**s.state_store.load(), **updates})
        s.order_store = SimpleNamespace(list_pending=lambda limit: [], realized_pnl_today=lambda: 0)
        s.position_service = SimpleNamespace(list_positions=lambda: [])
        s.risk_service = web_shell_service.RiskService()
        registry = {"enabled": True, "instances": [{"id": "legacy", "new_buys": True}, {"id": web_shell_service.CHART, "new_buys": True}]}
        s.client = SimpleNamespace(is_connected=lambda: True, _strategy_registry=registry)
        self.chart_pending = False

        def executor(owner):
            def buy(**kwargs):
                self.calls.append((owner, kwargs))
                pending = owner == web_shell_service.CHART and self.chart_pending
                return {"ok": not pending, "fill_pending": pending, "qty": 100,
                        "price": 1000, "code": kwargs["candidate"].code, "cash_delta": -100000}
            from domains.execution.strategy_registry import resolve_instance
            instance = resolve_instance(owner) if owner else None
            return SimpleNamespace(strategy_instance_id=owner, strategy_instance=instance,
                                   is_chart_strategy=bool(instance and instance.is_chart), config=SimpleNamespace(max_new_buys_per_cycle=2),
                                   evaluate_and_buy=buy, monitor_and_sell=lambda **kw: [],
                                   _consecutive_stop_loss_count=lambda: 0)

        self.executor = executor
        s.execution_service = executor(None)
        s._strategy_sell_services = (executor("legacy"), executor(web_shell_service.CHART))
        s._apply_pending_candidate_weights_at_cycle_boundary = lambda state: (state, {})
        s._sanitize_candidate_weight_state = lambda state: (state, {})
        s._runtime_parameter_consumers_current = lambda state: True
        s._effective_execution_limits = lambda state: {
            "capital_deployment_profile": "seed_15m_fast", "minimum_order_notional_krw": 0,
            "max_buy_qty": None, "max_buy_notional": None, "max_new_buys_per_cycle": 2,
            "execution_mode": "general"}
        s._buy_window_status = lambda: (True, None)
        s._cached_account_payload = lambda: {"auth_status": "ready", "orderable_cash": 1000000}
        s._refresh_account_for_loop = lambda force=False: s._cached_account_payload()
        s._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}
        s._stop_requested_since = lambda stamp: False
        s._restore_cached_position_strategy_context = lambda snapshot: {"updated": False}
        self.references = [
            {"code": "005930", "name": "legacy fixture", "group_key": "chips",
             "runtime_execution_status": "now", "preflight_ready": True, "runtime_total_score": 70},
            {"code": "000660", "name": "chart fixture", "group_key": "chips", "preflight_ready": False},
            {"code": "000270", "name": "second legacy", "group_key": "cars",
             "runtime_execution_status": "now", "preflight_ready": True, "runtime_total_score": 69}]
        s._load_candidate_snapshot = lambda **kw: {
            "built_at": self.now.isoformat(), "scanned_at": self.now.isoformat(),
            "candidates": self.references}
        self.quote_sources = {"005930": "live", "000660": "live", "000270": "live"}
        self.quote_stamp = self.now.isoformat()
        self.watched_codes = []

        def quotes(**kwargs):
            self.watched_codes[:] = kwargs["live_price_codes"]
            s._last_live_quote_batch_metadata = {"quoted_at_by_code": {"000660": self.quote_stamp}}
            return {"005930": 1000, "000660": 1000, "000270": 1000}, dict(self.quote_sources), []

        s._collect_current_prices = quotes
        s._record_context_live_prices = lambda **kw: {"tracked_codes": 2}
        s._context_feed_status = lambda **kw: {"status": "LIVE", "reason": "", "code_count": 2,
                                              "live_count": 2, "covered_count": 2}
        s._build_live_group_context = lambda **kw: {}
        s._paper_cash_balance = lambda: 0
        s._decorate_candidate_for_runtime = lambda item, **kw: dict(item)
        s._refresh_scan_during_real_cycle_if_needed = lambda **kw: {"ok": True, "refreshed": False}
        s._pending_buy_group_count = lambda **kw: 0
        signal = {"family": "breakout", "event_id": "fixture-event", "kind": "descending_triangle",
                  "signal_date": "20261012", "known_at": "20261012", "stop": 950,
                  "boundary": 980, "reference_close": 1000, "targets": [1120, 1200],
                  "rank": 60, "turnover": 100000000}
        self.payload = {"heartbeat_at": self.now.isoformat(), "names": {},
                        "frames": {"000660": {"date": "20261012", "close": 1000, "signals": [signal]}}}
        loader = patch.object(web_shell_service.chart_live_strategy, "load_signals", return_value=(self.payload, None))
        self.loader = loader.start()
        self.addCleanup(loader.stop)
        s._active_runtime_snapshot_path = lambda **kw: web_shell_service.DEFAULT_SNAPSHOT_PATH
        snapshot_loader = patch.object(web_shell_service, "load_snapshot_json", return_value=None)
        self.snapshot_loader = snapshot_loader.start()
        self.addCleanup(snapshot_loader.stop)

    def test_additional_consumers_use_shared_producer_filters_and_cycle_budget(self):
        import copy
        from domains.execution.strategy_registry import resolve_instance
        registry = self.service.client._strategy_registry
        registry["instances"][1]["new_buys"] = False
        registry["instances"].extend([
            {"id": "chart-trial", "kind": "chart_structure", "new_buys": True},
            {"id": "chart-strict", "kind": "chart_structure", "new_buys": True,
             "parameters": {"min_signal_rank": 80}},
        ])
        consumers = list(self.service._strategy_sell_services)
        for owner in ("chart-trial", "chart-strict"):
            service = self.executor(web_shell_service.CHART)
            service.strategy_instance_id = owner
            service.strategy_instance = resolve_instance(owner, registry)
            def buy(owner=owner, **kwargs):
                self.calls.append((owner, kwargs))
                return {"ok": True, "qty": 100, "price": 1000,
                        "code": kwargs["candidate"].code, "cash_delta": -100000}
            service.evaluate_and_buy = buy
            consumers.append(service)
        self.service._strategy_sell_services = tuple(consumers)
        original = copy.deepcopy(self.payload)
        watched, error = self.service._chart_entry_watch(self.references)
        self.assertIsNone(error)
        self.assertEqual([row["engine_id"] for row in watched], ["chart-trial"])
        result = self.service.run_autotrade_cycle()
        self.assertEqual([owner for owner, _ in self.calls], ["chart-trial", None])
        self.assertEqual(len(result["buy_actions"]), 2)
        self.assertEqual(self.payload, original)
        self.assertEqual(self.calls[1][1]["available_cash"], self.calls[0][1]["available_cash"] - 100000)

    def test_chart_signal_outside_legacy_candidates_uses_full_scan_metadata(self):
        self.references[:] = [row for row in self.references if row["code"] != "000660"]
        self.snapshot_loader.return_value = SimpleNamespace(items=[SimpleNamespace(
            code="000660", signal_state="NEUTRAL", group_key="chips",
            market_risk_off_score=12, group_breadth_weakness_score=8, context_weakening_score=4)])
        watched, error = self.service._chart_entry_watch(self.references)
        self.assertIsNone(error)
        self.assertEqual(watched[0]["group_key"], "chips")
        self.assertEqual(watched[0]["market_risk_off_score"], 12)
        self.assertEqual(watched[0]["group_breadth_weakness_score"], 8)
        self.assertEqual(watched[0]["context_weakening_score"], 4)
        self.service.run_autotrade_cycle()
        self.assertIn("000660", self.watched_codes)
        self.assertEqual([owner for owner, _ in self.calls], [web_shell_service.CHART, None])

    def test_chart_metadata_uses_existing_partial_merge_and_preserves_reference_context(self):
        self.service._active_runtime_snapshot_path = lambda **kw: web_shell_service._RUNTIME_PARTIAL_SNAPSHOT_PATH
        self.references[1]["market_risk_off_score"] = 0
        snapshot = SimpleNamespace(items=[SimpleNamespace(
            code="000660", group_key="chips", market_risk_off_score=60,
            group_breadth_weakness_score=8, context_weakening_score=4)])
        with patch.object(web_shell_service, "_load_runtime_partial_snapshot", return_value=snapshot) as merge:
            watched, error = self.service._chart_entry_watch(self.references)
        self.assertIsNone(error)
        self.assertEqual(watched[0]["market_risk_off_score"], 0)
        self.assertEqual(watched[0]["group_breadth_weakness_score"], 8)
        merge.assert_called_once_with(web_shell_service._RUNTIME_PARTIAL_SNAPSHOT_PATH)

    def test_cycle_routes_both_owners_through_shared_cash_without_changing_legacy_identity(self):
        result = self.service.run_autotrade_cycle()
        self.assertEqual([owner for owner, _ in self.calls], [web_shell_service.CHART, None])
        chart, legacy = [kwargs for _, kwargs in self.calls]
        self.assertIn("000660", self.watched_codes)
        self.assertEqual(chart["candidate"].scenario_id, "fixture-event")
        self.assertEqual(chart["candidate"].total_score, 0)
        self.assertEqual(chart["top_candidate_score"], 0)
        self.assertEqual(chart["actionable_candidates_count"], 1)
        self.assertEqual(legacy["top_candidate_score"], 70)
        self.assertEqual(legacy["actionable_candidates_count"], 2)
        self.assertGreater(chart["candidate"].suggested_position_pct, 0)
        self.assertEqual(chart["account_equity"], 50000000)
        self.assertEqual(legacy["account_equity"], 50000000)
        self.assertEqual(legacy["available_cash"], chart["available_cash"] - 100000)
        self.assertEqual(legacy["strategy_deployed_capital"], 100000)
        self.assertGreaterEqual(self.loader.call_count, 2)
        self.assertEqual(self.service._strategy_sell_services[1]._engine_state, "RUNNING")
        self.assertEqual(len(result["buy_actions"]), 2)

    def test_pending_chart_order_consumes_the_shared_cycle_slot(self):
        self.chart_pending = True
        with patch.object(web_shell_service, "_effective_cycle_buy_cap", return_value=1):
            self.service.run_autotrade_cycle()
        self.assertEqual([owner for owner, _ in self.calls], [web_shell_service.CHART])

    def test_pause_and_missing_live_quote_or_group_do_not_reach_chart_executor(self):
        for blocked in ("pause", "quote", "group", "disabled", "stale", "old_quote", "missing_quote"):
            with self.subTest(blocked=blocked):
                self.calls.clear()
                self.service.state_store.save({"engine_state": "RUNNING", "mode": "real",
                                               "new_buys_paused": blocked == "pause"})
                self.quote_sources["000660"] = "snapshot" if blocked == "quote" else "live"
                self.quote_stamp = (None if blocked == "missing_quote" else
                                    (self.now - timedelta(minutes=3)).isoformat() if blocked == "old_quote"
                                    else self.now.isoformat())
                self.references[1]["group_key"] = "" if blocked == "group" else "chips"
                next(item for item in self.service.client._strategy_registry["instances"]
                     if item["id"] == web_shell_service.CHART)["new_buys"] = blocked != "disabled"
                self.loader.return_value = ({"frames": {}, "names": {}}, "worker heartbeat stale") if blocked == "stale" else (self.payload, None)
                self.service.run_autotrade_cycle()
                self.assertNotIn(web_shell_service.CHART, [owner for owner, _ in self.calls])

    def test_quote_budget_preserves_holdings_and_includes_both_rankings(self):
        legacy = [{"code": f"{100000+i}", "total_score": 99-i} for i in range(50)]
        chart = [{"code": f"{200000+i}"} for i in range(50)]
        result = self.service._build_context_live_watch_set(
            candidates=legacy, strategy_candidates=chart,
            positions=[{"code": "005930"}], pending_orders=[{"code": "000660"}], limit=8)
        self.assertEqual(result["codes"][:2], ["005930", "000660"])
        self.assertEqual(result["count"], 8)
        self.assertIn("100000", result["codes"])
        self.assertIn("200000", result["codes"])

    def test_signal_expiring_during_quote_io_cannot_enter_the_buy_route(self):
        self.loader.side_effect = [(self.payload, None), ({"frames": {}, "names": {}}, "worker heartbeat stale")]
        result = self.service.run_autotrade_cycle()
        self.assertNotIn(web_shell_service.CHART, [owner for owner, _ in self.calls])
        self.assertEqual(result["chart_entry_input_error"], "worker heartbeat stale")


if __name__ == "__main__":
    unittest.main()
