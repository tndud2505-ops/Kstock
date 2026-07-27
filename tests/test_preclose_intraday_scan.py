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
    def test_preclose_intraday_default_limit_is_reduced_for_query_safety(self) -> None:
        self.assertEqual(web_shell_service._PRECLOSE_INTRADAY_PRICE_LIMIT, 48)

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

    def test_rerank_endpoint_blocks_before_scan_when_candidate_universe_exceeds_quote_cap(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "RUNNING"})
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service._start_scan_refresh_lock = threading.Lock()
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service._run_real_scan_with_existing_session = lambda **kwargs: self.fail("overflow must block before scan")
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
        fixed_now = web_shell_service.datetime(2026, 7, 23, 14, 41, tzinfo=web_shell_service._KST)

        with mock.patch.object(web_shell_service, "_now_kst", return_value=fixed_now), mock.patch.object(
            web_shell_service,
            "save_preclose_rerank_decision",
        ):
            result = web_shell_service.WebShellService.run_preclose_current_price_rerank(service)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "eligible_universe_exceeds_live_quote_cap")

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
