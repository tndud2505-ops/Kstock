import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "platform"))

from api import web_shell_service
from domains.risk.risk_service_application import RiskService
from domains.scan.analysis_logic_domain import analyze_collected
from shared.models.market import CollectedSymbolData, SymbolMeta


class _MemoryStateStore:
    def __init__(self, payload: dict) -> None:
        self.payload = dict(payload)

    def load(self) -> dict:
        return dict(self.payload)

    def save(self, payload: dict) -> None:
        self.payload = dict(payload)


class PrecloseIntradayScanTests(unittest.TestCase):
    def test_preclose_intraday_default_batch_size_is_reduced_for_query_safety(self) -> None:
        self.assertEqual(web_shell_service._PRECLOSE_INTRADAY_PRICE_LIMIT, 48)

    def test_preclose_quote_batch_size_clamps_legacy_environment_value(self) -> None:
        with mock.patch.dict(
            web_shell_service.os.environ,
            {"KIWOM_PRECLOSE_INTRADAY_PRICE_LIMIT": "100"},
        ):
            self.assertEqual(web_shell_service._preclose_quote_batch_size(), 48)

    def test_targeted_daily_refresh_prioritizes_preclose_pullbacks(self) -> None:
        def row(code: str, setup: str, total: float, preclose_score: float):
            return type(
                "Row",
                (),
                {
                    "code": code,
                    "signal_state": "BULLISH_CANDIDATE",
                    "total_score": total,
                    "rs_score": total,
                    "quality_score": total,
                    "group_key": code,
                    "preclose_entry_score": preclose_score,
                    "trade_plan": type("Plan", (), {"trade_setup": setup})(),
                },
            )()

        codes = web_shell_service._select_targeted_daily_refresh_codes(
            provisional_recs=[
                row("000001", "breakout", 99.0, 40.0),
                row("000002", "pullback", 80.0, 75.0),
                row("000003", "pullback", 70.0, 70.0),
            ],
            positions=[],
            pending_orders=[],
            limit=2,
            preclose_mode=True,
        )

        self.assertEqual(codes, ["000002", "000003"])

    def test_preclose_rerank_universe_includes_all_structured_live_and_shadow_setups(self) -> None:
        def row(code: str, setup: str, score: float):
            return {
                "code": code,
                "signal_state": "BULLISH_CANDIDATE",
                "total_score": score,
                "rs_score": score,
                "preclose_entry_score": score,
                "trade_plan": {
                    "trade_setup": setup,
                    "entry_min": 100,
                    "entry_max": 102,
                    "stop_loss": 95,
                    "target_1": 110,
                },
            }

        codes = web_shell_service._select_preclose_rerank_universe_codes(
            [
                row("000001", "breakout", 90),
                row("000002", "pullback", 80),
                row("000003", "rebound", 70),
                row("000004", "none", 99),
            ]
        )

        self.assertEqual(codes, ["000001", "000002", "000003"])

    def test_analyze_collected_recomputes_price_features_with_current_price_override(self) -> None:
        df = pd.DataFrame(
            {
                "close": [100.0] * 120,
                "high": [101.0] * 120,
                "low": [99.0] * 120,
                "volume": [1000.0] * 120,
            }
        )
        collected = CollectedSymbolData(
            code="000001",
            name="Alpha",
            meta=SymbolMeta(code="000001", name="Alpha"),
            daily_df=df,
            ok=True,
        )

        base = analyze_collected(collected)
        intraday = analyze_collected(collected, current_price=110.0)

        self.assertEqual(base.feature_dict["cur"], 100.0)
        self.assertEqual(base.feature_dict["gap_ma20_pct"], 0.0)
        self.assertEqual(intraday.feature_dict["cur"], 110.0)
        self.assertGreater(float(intraday.feature_dict["gap_ma20_pct"] or 0.0), 9.0)

    def test_rerank_endpoint_reviews_full_universe_without_global_cap_block(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "RUNNING",
                "preclose_rerank": {
                    "session_date": "2026-07-23",
                    "order_attempt_codes": ["700001", "700001"],
                    "order_accepted_count": 1,
                    "order_ids": ["ORDER-1"],
                },
            }
        )
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._start_scan_refresh_lock = threading.Lock()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        captured_scan_codes: list[str] = []

        def run_scan(**kwargs):
            captured_scan_codes.extend(kwargs.get("scan_codes") or [])
            fingerprint = web_shell_service._code_membership_fingerprint(
                kwargs.get("scan_codes") or []
            )
            return {
                "path": "cache/latest_scan_preclose.json",
                "scanned_at": "2026-07-23T14:41:00+09:00",
                "intraday_price_count": len(kwargs.get("scan_codes") or []),
                "preclose_price_coverage_pct": 100.0,
                "preclose_quote_blockers": [],
                "preclose_quote_error_count": 0,
                "preclose_quote_error_counts_by_class": {},
                "preclose_quote_error_codes": [],
                "preclose_quote_batch_size": 48,
                "preclose_quote_batch_count": 3,
                "preclose_quote_completed_batch_count": 3,
                "preclose_resolved_universe_count": len(kwargs.get("scan_codes") or []),
                "preclose_resolved_universe_fingerprint": fingerprint,
            }

        service._run_real_scan_with_existing_session = run_scan
        candidates = [
            {
                "code": f"{index:06d}",
                "signal_state": "BULLISH_CANDIDATE",
                "preclose_entry_score": 90 - index,
                "total_score": 90 - index,
                "rs_score": 90 - index,
                "trade_plan": {
                    "trade_setup": "rebound",
                    "entry_min": 100,
                    "entry_max": 102,
                    "stop_loss": 95,
                    "target_1": 110,
                },
            }
            for index in range(100)
        ]
        candidates.extend(
            {
                "code": f"8{index:05d}",
                "signal_state": "BULLISH_CANDIDATE",
                "preclose_entry_score": 70 - index,
                "total_score": 70 - index,
                "rs_score": 70 - index,
                "trade_plan": {
                    "trade_setup": "breakout",
                    "entry_min": 100,
                    "entry_max": 102,
                    "stop_loss": 95,
                    "target_1": 110,
                },
            }
            for index in range(3)
        )
        candidates.extend(
            [
                {
                    "code": "900001",
                    "signal_state": "BULLISH_CANDIDATE",
                    "preclose_entry_score": 61,
                    "total_score": 61,
                    "rs_score": 61,
                    "trade_plan": {
                        "trade_setup": "pullback",
                        "entry_min": 100,
                        "entry_max": 102,
                        "stop_loss": 95,
                        "target_1": 110,
                    },
                },
                {
                    "code": "900002",
                    "signal_state": "BULLISH_CANDIDATE",
                    "preclose_entry_score": 60,
                    "total_score": 60,
                    "rs_score": 60,
                    "trade_plan": {
                        "trade_setup": "pullback",
                        "entry_min": 100,
                        "entry_max": 102,
                        "stop_loss": 95,
                        "target_1": 110,
                    },
                },
                {
                    "code": "900003",
                    "signal_state": "BULLISH_CANDIDATE",
                    "preclose_entry_score": 59,
                    "total_score": 59,
                    "rs_score": 59,
                    "trade_plan": {
                        "trade_setup": "pullback",
                        "entry_min": 100,
                        "entry_max": 102,
                        "stop_loss": 95,
                        "target_1": 110,
                    },
                },
            ]
        )
        service._load_candidate_snapshot = lambda **kwargs: {
            "scanned_at": "2026-07-23T14:35:00+09:00",
            "candidates": candidates,
        }
        fixed_now = web_shell_service.datetime(2026, 7, 23, 14, 41, tzinfo=web_shell_service._KST)

        with mock.patch.object(web_shell_service, "_now_kst", return_value=fixed_now), mock.patch.object(
            web_shell_service,
            "save_preclose_rerank_decision",
        ):
            result = web_shell_service.WebShellService.run_preclose_current_price_rerank(service)

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "snapshot_ready")
        self.assertEqual(result["candidate_universe_count"], 106)
        self.assertEqual(result["quote_universe_count"], 106)
        self.assertEqual(result["shadow_universe_count"], 103)
        self.assertEqual(len(captured_scan_codes), 106)
        self.assertEqual(len(set(captured_scan_codes)), 106)
        self.assertEqual(result["quote_batch_size"], 48)
        self.assertEqual(result["quote_batch_count"], 3)
        self.assertEqual(result["order_attempt_codes"], ["700001"])
        self.assertEqual(result["order_attempt_count"], 1)
        self.assertEqual(result["order_accepted_count"], 1)
        self.assertEqual(result["order_ids"], ["ORDER-1"])

    def test_rerank_endpoint_does_not_treat_batch_size_as_global_cap(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "RUNNING"})
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._start_scan_refresh_lock = threading.Lock()
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        captured_scan_codes: list[str] = []

        def run_scan(**kwargs):
            captured_scan_codes.extend(kwargs.get("scan_codes") or [])
            fingerprint = web_shell_service._code_membership_fingerprint(
                kwargs.get("scan_codes") or []
            )
            return {
                "path": "cache/latest_scan_preclose.json",
                "scanned_at": "2026-07-23T14:41:00+09:00",
                "intraday_price_count": len(kwargs.get("scan_codes") or []),
                "preclose_price_coverage_pct": 100.0,
                "preclose_quote_blockers": [],
                "preclose_quote_error_count": 0,
                "preclose_quote_error_counts_by_class": {},
                "preclose_quote_error_codes": [],
                "preclose_quote_batch_size": 48,
                "preclose_quote_batch_count": 2,
                "preclose_quote_completed_batch_count": 2,
                "preclose_resolved_universe_count": len(kwargs.get("scan_codes") or []),
                "preclose_resolved_universe_fingerprint": fingerprint,
            }

        service._run_real_scan_with_existing_session = run_scan
        candidates = [
            {
                "code": f"{index:06d}",
                "signal_state": "BULLISH_CANDIDATE",
                "preclose_entry_score": 70,
                "total_score": 70,
                "rs_score": 70,
                "trade_plan": {
                    "trade_setup": "pullback",
                    "entry_min": 100,
                    "entry_max": 102,
                    "stop_loss": 95,
                    "target_1": 110,
                },
            }
            for index in range(49)
        ]
        service._load_candidate_snapshot = lambda **kwargs: {
            "scanned_at": "2026-07-23T14:35:00+09:00",
            "candidates": candidates,
        }
        fixed_now = web_shell_service.datetime(
            2026,
            7,
            23,
            14,
            41,
            tzinfo=web_shell_service._KST,
        )

        with mock.patch.object(
            web_shell_service,
            "_now_kst",
            return_value=fixed_now,
        ), mock.patch.object(
            web_shell_service,
            "save_preclose_rerank_decision",
        ):
            result = web_shell_service.WebShellService.run_preclose_current_price_rerank(
                service
            )

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "snapshot_ready")
        self.assertEqual(result["quote_universe_count"], 49)
        self.assertEqual(captured_scan_codes, [f"{index:06d}" for index in range(49)])

    def test_rerank_endpoint_blocks_when_scan_omits_requested_code(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "RUNNING"})
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._start_scan_refresh_lock = threading.Lock()
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        candidates = [
            {
                "code": "000001",
                "signal_state": "BULLISH_CANDIDATE",
                "preclose_entry_score": 90,
                "total_score": 90,
                "rs_score": 90,
                "trade_plan": {
                    "trade_setup": "pullback",
                    "entry_min": 100,
                    "entry_max": 102,
                    "stop_loss": 95,
                    "target_1": 110,
                },
            },
            {
                "code": "000002",
                "signal_state": "BULLISH_CANDIDATE",
                "preclose_entry_score": 89,
                "total_score": 89,
                "rs_score": 89,
                "trade_plan": {
                    "trade_setup": "pullback",
                    "entry_min": 100,
                    "entry_max": 102,
                    "stop_loss": 95,
                    "target_1": 110,
                },
            },
        ]
        service._load_candidate_snapshot = lambda **kwargs: {
            "scanned_at": "2026-07-23T14:35:00+09:00",
            "candidates": candidates,
        }
        service._run_real_scan_with_existing_session = lambda **kwargs: {
            "path": "cache/latest_scan_preclose.json",
            "scanned_at": "2026-07-23T14:41:00+09:00",
            "intraday_price_count": 1,
            "preclose_price_coverage_pct": 100.0,
            "preclose_quote_blockers": [],
            "preclose_quote_error_count": 0,
            "preclose_quote_error_counts_by_class": {},
            "preclose_quote_error_codes": [],
            "preclose_quote_batch_size": 48,
            "preclose_quote_batch_count": 1,
            "preclose_quote_completed_batch_count": 1,
            "preclose_resolved_universe_count": 1,
            "preclose_resolved_universe_fingerprint": (
                web_shell_service._code_membership_fingerprint(["000001"])
            ),
        }
        fixed_now = web_shell_service.datetime(
            2026, 7, 23, 14, 41, tzinfo=web_shell_service._KST
        )

        with mock.patch.object(
            web_shell_service, "_now_kst", return_value=fixed_now
        ), mock.patch.object(web_shell_service, "save_preclose_rerank_decision"):
            result = web_shell_service.WebShellService.run_preclose_current_price_rerank(
                service
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "blocked")
        self.assertIn("preclose_quote_universe_mismatch", result["blockers"])

    def test_live_quote_batches_cover_106_codes_as_48_48_10(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        observed_batches: list[list[str]] = []

        def get_prices(codes):
            observed_batches.append(list(codes))
            return {code: 1000.0 for code in codes}, []

        service._get_live_price_map = get_prices
        batch_times = [
            web_shell_service.datetime(
                2026,
                7,
                23,
                14,
                41,
                second=offset * 20,
                tzinfo=web_shell_service._KST,
            )
            for offset in range(3)
        ]
        codes = [f"{index:06d}" for index in range(106)] + ["000000", "000048"]

        with mock.patch.object(
            web_shell_service,
            "_now_kst",
            side_effect=batch_times,
        ):
            prices, errors, metadata = (
                web_shell_service.WebShellService._get_live_price_map_in_batches(
                    service,
                    codes,
                    batch_size=48,
                )
            )

        self.assertEqual([len(batch) for batch in observed_batches], [48, 48, 10])
        self.assertEqual(len(prices), 106)
        self.assertEqual(errors, [])
        self.assertEqual(metadata["batch_count"], 3)
        self.assertEqual(metadata["completed_batch_count"], 3)
        self.assertFalse(metadata["deadline_reached"])
        self.assertEqual(
            metadata["quoted_at_by_code"]["000000"],
            "2026-07-23T14:41:00+09:00",
        )
        self.assertEqual(
            metadata["quoted_at_by_code"]["000048"],
            "2026-07-23T14:41:20+09:00",
        )
        self.assertEqual(
            metadata["quoted_at_by_code"]["000096"],
            "2026-07-23T14:41:40+09:00",
        )

    def test_real_cycle_current_prices_use_the_same_safe_batching_path(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._price_seed_from_positions = lambda: {}
        observed: dict[str, object] = {}
        codes = [f"{index:06d}" for index in range(106)]

        def get_prices_in_batches(requested_codes, *, batch_size, deadline_at=None):
            observed["codes"] = list(requested_codes)
            observed["batch_size"] = batch_size
            observed["deadline_at"] = deadline_at
            return (
                {code: 1000.0 for code in requested_codes},
                [],
                {
                    "batch_count": 3,
                    "completed_batch_count": 3,
                    "quoted_at_by_code": {
                        requested_codes[0]: "2026-07-23T14:40:00+09:00",
                        requested_codes[-1]: "2026-07-23T14:42:10+09:00",
                    },
                },
            )

        service._get_live_price_map_in_batches = get_prices_in_batches
        with mock.patch.object(
            web_shell_service,
            "_live_quote_session_open",
            return_value=True,
        ):
            prices, sources, errors = (
                web_shell_service.WebShellService._collect_current_prices(
                    service,
                    mode="real",
                    candidates=[],
                    live_price_codes=codes,
                )
            )

        self.assertEqual(observed["codes"], codes)
        self.assertEqual(observed["batch_size"], 48)
        self.assertIsNone(observed["deadline_at"])
        self.assertEqual(len(prices), 106)
        self.assertEqual(set(sources.values()), {"live"})
        self.assertEqual(errors, [])
        self.assertEqual(
            service._last_live_quote_batch_metadata["quoted_at_by_code"][codes[0]],
            "2026-07-23T14:40:00+09:00",
        )

    def test_blocked_rerank_preserves_same_session_order_attempt_trace(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "RUNNING",
                "preclose_rerank": {
                    "session_date": "2026-07-23",
                    "order_attempt_codes": ["005930"],
                    "order_attempt_groups": ["SEMICONDUCTOR"],
                    "order_accepted_count": 1,
                    "order_ids": ["ORDER-1"],
                },
            }
        )
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        fixed_now = web_shell_service.datetime(
            2026, 7, 23, 15, 16, tzinfo=web_shell_service._KST
        )

        with mock.patch.object(web_shell_service, "_now_kst", return_value=fixed_now):
            result = web_shell_service.WebShellService.run_preclose_current_price_rerank(
                service
            )

        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "outside_preclose_submit_window")
        self.assertEqual(result["session_date"], "2026-07-23")
        self.assertEqual(result["order_attempt_codes"], ["005930"])
        self.assertEqual(result["order_attempt_groups"], ["SEMICONDUCTOR"])
        self.assertEqual(result["order_attempt_count"], 1)
        self.assertEqual(result["order_accepted_count"], 1)
        self.assertEqual(result["order_ids"], ["ORDER-1"])

        service.client = type(
            "Client", (), {"is_connected": lambda self: False}
        )()
        retry_now = web_shell_service.datetime(
            2026, 7, 23, 14, 41, tzinfo=web_shell_service._KST
        )
        with mock.patch.object(web_shell_service, "_now_kst", return_value=retry_now):
            retried = web_shell_service.WebShellService.run_preclose_current_price_rerank(
                service
            )

        self.assertEqual(retried["reason"], "primary_session_disconnected")
        self.assertEqual(retried["order_attempt_codes"], ["005930"])
        self.assertEqual(retried["order_attempt_groups"], ["SEMICONDUCTOR"])
        self.assertEqual(retried["order_attempt_count"], 1)

    def test_same_session_attempted_group_blocks_a_different_code(self) -> None:
        self.assertFalse(
            web_shell_service._preclose_candidate_not_attempted(
                {"code": "000002", "group_key": "INSURANCE"},
                attempted_codes={"000001"},
                attempted_groups={"INSURANCE"},
            )
        )
        self.assertTrue(
            web_shell_service._preclose_candidate_not_attempted(
                {"code": "000003", "group_key": "SEMICONDUCTOR"},
                attempted_codes={"000001"},
                attempted_groups={"INSURANCE"},
            )
        )

    def test_prepare_call_cannot_erase_same_session_attempt_trace(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "preclose_rerank": {
                    "session_date": "2026-07-23",
                    "order_attempt_codes": ["005930"],
                    "order_attempt_groups": ["SEMICONDUCTOR"],
                    "order_accepted_count": 1,
                    "order_ids": ["ORDER-1"],
                }
            }
        )
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        fixed_now = web_shell_service.datetime(
            2026, 7, 23, 15, 16, tzinfo=web_shell_service._KST
        )

        with mock.patch.object(web_shell_service, "_now_kst", return_value=fixed_now):
            result = (
                web_shell_service.WebShellService.prepare_preclose_current_price_rerank(
                    service
                )
            )

        self.assertEqual(result["reason"], "outside_preclose_prepare_window")
        self.assertEqual(result["session_date"], "2026-07-23")
        self.assertEqual(result["order_attempt_codes"], ["005930"])
        self.assertEqual(result["order_attempt_groups"], ["SEMICONDUCTOR"])
        self.assertEqual(result["order_attempt_count"], 1)
        self.assertEqual(result["order_accepted_count"], 1)
        self.assertEqual(result["order_ids"], ["ORDER-1"])

    def test_gateway_top_level_quote_error_is_not_ignored(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type(
            "Client",
            (),
            {"external_session_gateway": True},
        )()
        service.get_gateway_quotes = lambda **kwargs: {
            "quotes": [{"code": "005930", "price": 70000.0, "error": None}],
            "errors": ["gateway_degraded"],
        }

        prices, errors = web_shell_service.WebShellService._get_live_price_map(
            service,
            ["005930"],
        )

        self.assertEqual(prices, {"005930": 70000.0})
        self.assertIn({"code": "*", "error": "gateway_degraded"}, errors)

    def test_live_quote_batches_stop_before_starting_a_batch_at_deadline(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        observed_batches: list[list[str]] = []

        def get_prices(codes):
            observed_batches.append(list(codes))
            return {code: 1000.0 for code in codes}, []

        service._get_live_price_map = get_prices
        codes = [f"{index:06d}" for index in range(106)]
        times = [
            web_shell_service.datetime(
                2026,
                7,
                23,
                14,
                41,
                tzinfo=web_shell_service._KST,
            ),
            web_shell_service.datetime(
                2026,
                7,
                23,
                15,
                15,
                tzinfo=web_shell_service._KST,
            ),
        ]

        with mock.patch.object(web_shell_service, "_now_kst", side_effect=times):
            prices, errors, metadata = (
                web_shell_service.WebShellService._get_live_price_map_in_batches(
                    service,
                    codes,
                    batch_size=48,
                    deadline_at=times[1],
                )
            )

        self.assertEqual([len(batch) for batch in observed_batches], [48])
        self.assertEqual(len(prices), 48)
        self.assertEqual(
            errors,
            [{"code": "*", "error": "preclose_quote_deadline_reached"}],
        )
        self.assertEqual(metadata["completed_batch_count"], 1)
        self.assertTrue(metadata["deadline_reached"])

    def test_preclose_prepare_does_not_start_before_1350(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({})
        service._save_state_patch = lambda **updates: service.state_store.save(
            {**service.state_store.load(), **updates}
        )
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._start_scan_refresh_lock = threading.Lock()
        service._run_real_scan_with_existing_session = lambda **kwargs: self.fail(
            "13:49 must not start the preparation scan"
        )
        fixed_now = web_shell_service.datetime(
            2026,
            7,
            23,
            13,
            49,
            tzinfo=web_shell_service._KST,
        )

        with mock.patch.object(web_shell_service, "_now_kst", return_value=fixed_now):
            result = web_shell_service.WebShellService.prepare_preclose_current_price_rerank(
                service
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "outside_preclose_prepare_window")

    def test_load_candidate_snapshot_prefers_fresh_preclose_snapshot_during_preclose_window(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({})
        service.risk_service = RiskService()
        service.execution_service = type(
            "Execution",
            (),
            {"_is_preclose_window": lambda self, now: True},
        )()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})

        captured_top_paths: list[Path] = []
        original_get_snapshot_meta = web_shell_service.get_snapshot_meta
        original_get_top_recommendations = web_shell_service.get_top_recommendations
        try:
            def _fake_meta(*, path=web_shell_service.DEFAULT_SNAPSHOT_PATH):
                target = Path(path)
                if target == web_shell_service._PRECLOSE_SNAPSHOT_PATH:
                    return {"scanned_at": web_shell_service._now_iso()}
                return {"scanned_at": "2026-05-26T15:19:00+09:00"}

            def _fake_rows(n, signal_filter, path=web_shell_service.DEFAULT_SNAPSHOT_PATH):
                captured_top_paths.append(Path(path))
                return []

            web_shell_service.get_snapshot_meta = _fake_meta
            web_shell_service.get_top_recommendations = _fake_rows

            payload = web_shell_service.WebShellService._load_candidate_snapshot(service, limit=10, force=True)
        finally:
            web_shell_service.get_snapshot_meta = original_get_snapshot_meta
            web_shell_service.get_top_recommendations = original_get_top_recommendations

        self.assertEqual(captured_top_paths, [web_shell_service._PRECLOSE_SNAPSHOT_PATH])
        self.assertEqual(Path(payload["source_path"]), web_shell_service._PRECLOSE_SNAPSHOT_PATH)
        self.assertEqual(payload["source_kind"], "preclose_intraday")

    def test_active_runtime_snapshot_keeps_fresh_preclose_snapshot_when_default_is_newer(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.execution_service = type(
            "Execution",
            (),
            {"_is_preclose_window": lambda self, now: True},
        )()
        fixed_now = web_shell_service.datetime(2026, 7, 27, 14, 56, tzinfo=web_shell_service._KST)
        original_get_snapshot_meta = web_shell_service.get_snapshot_meta
        try:
            def _fake_meta(*, path=web_shell_service.DEFAULT_SNAPSHOT_PATH):
                target = Path(path)
                if target == web_shell_service._PRECLOSE_SNAPSHOT_PATH:
                    return {"scanned_at": "2026-07-27T14:40:36+09:00"}
                return {"scanned_at": "2026-07-27T14:56:08+09:00"}

            web_shell_service.get_snapshot_meta = _fake_meta
            selected = web_shell_service.WebShellService._active_runtime_snapshot_path(
                service,
                now=fixed_now,
            )
        finally:
            web_shell_service.get_snapshot_meta = original_get_snapshot_meta

        self.assertEqual(selected, web_shell_service._PRECLOSE_SNAPSHOT_PATH)

    def test_preclose_buy_block_requires_current_session_dedicated_snapshot(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.execution_service = type(
            "Execution",
            (),
            {"_is_preclose_window": lambda self, now: True},
        )()
        fixed_now = web_shell_service.datetime(2026, 7, 27, 14, 56, tzinfo=web_shell_service._KST)

        missing_reason = web_shell_service.WebShellService._preclose_snapshot_buy_block_reason(
            service,
            {
                "source_kind": "default",
                "scanned_at": "2026-07-27T14:56:08+09:00",
            },
            now=fixed_now,
        )
        ready_reason = web_shell_service.WebShellService._preclose_snapshot_buy_block_reason(
            service,
            {
                "source_kind": "preclose_intraday",
                "scanned_at": "2026-07-27T14:40:36+09:00",
            },
            now=fixed_now,
        )

        self.assertEqual(missing_reason, "The scheduled preclose candidate snapshot is not active.")
        self.assertIsNone(ready_reason)

    def test_preclose_buy_block_rejects_stale_dedicated_snapshot(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.execution_service = type(
            "Execution",
            (),
            {"_is_preclose_window": lambda self, now: True},
        )()
        fixed_now = web_shell_service.datetime(2026, 7, 27, 15, 10, tzinfo=web_shell_service._KST)

        reason = web_shell_service.WebShellService._preclose_snapshot_buy_block_reason(
            service,
            {
                "source_kind": "preclose_intraday",
                "scanned_at": "2026-07-27T14:00:00+09:00",
            },
            now=fixed_now,
        )

        self.assertEqual(
            reason,
            "The scheduled preclose candidate snapshot is older than 60 minutes.",
        )

    def test_load_candidate_snapshot_prefers_same_day_fresher_preclose_snapshot_after_preclose_window(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({})
        service.risk_service = RiskService()
        service.execution_service = type(
            "Execution",
            (),
            {"_is_preclose_window": lambda self, now: False},
        )()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})

        captured_top_paths: list[Path] = []
        original_get_snapshot_meta = web_shell_service.get_snapshot_meta
        original_get_top_recommendations = web_shell_service.get_top_recommendations
        original_now_kst = web_shell_service._now_kst
        try:
            fixed_now = web_shell_service.datetime(2026, 5, 28, 15, 30, 0, tzinfo=web_shell_service._KST)

            def _fake_meta(*, path=web_shell_service.DEFAULT_SNAPSHOT_PATH):
                target = Path(path)
                if target == web_shell_service._PRECLOSE_SNAPSHOT_PATH:
                    return {"scanned_at": "2026-05-28T14:49:38+09:00"}
                return {"scanned_at": "2026-05-28T14:39:34+09:00"}

            def _fake_rows(n, signal_filter, path=web_shell_service.DEFAULT_SNAPSHOT_PATH):
                captured_top_paths.append(Path(path))
                return []

            web_shell_service.get_snapshot_meta = _fake_meta
            web_shell_service.get_top_recommendations = _fake_rows
            web_shell_service._now_kst = lambda: fixed_now

            payload = web_shell_service.WebShellService._load_candidate_snapshot(service, limit=10, force=True)
        finally:
            web_shell_service.get_snapshot_meta = original_get_snapshot_meta
            web_shell_service.get_top_recommendations = original_get_top_recommendations
            web_shell_service._now_kst = original_now_kst

        self.assertEqual(captured_top_paths, [web_shell_service._PRECLOSE_SNAPSHOT_PATH])
        self.assertEqual(Path(payload["source_path"]), web_shell_service._PRECLOSE_SNAPSHOT_PATH)
        self.assertEqual(payload["source_kind"], "preclose_intraday")


if __name__ == "__main__":
    unittest.main()
