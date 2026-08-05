import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.scan.scan_service_application import ScanService
from shared.models.market import CollectedSymbolData, SymbolMeta


def _daily_df() -> pd.DataFrame:
    closes = [100.0 + index for index in range(120)]
    return pd.DataFrame(
        {
            "close": closes,
            "high": [value + 1.0 for value in closes],
            "low": [value - 1.0 for value in closes],
            "volume": [1000.0 + index for index in range(120)],
        }
    )


class _ForeignAvgClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def get_foreign_avg_prices(self, code: str, end_yyyymmdd: str, windows=(5, 20, 40)):
        self.calls.append(("prices", code, end_yyyymmdd))
        return {"5": 118.0, "20": 116.0, "40": 110.0}

    def get_foreign_avg_price_source(self, code: str, end_yyyymmdd: str, count: int = 200):
        self.calls.append(("source", code, end_yyyymmdd))
        return [
            {
                "date": "20260715",
                "foreign_buy_qty": 100.0,
                "foreign_buy_amt": 11_800.0,
                "source_method": "gross_foreign_buy_vwap_v1",
            }
        ]


class ScanServiceForeignAvgBridgeTests(unittest.TestCase):
    def test_build_scan_item_result_attaches_foreign_avg_metrics(self) -> None:
        service = ScanService(_ForeignAvgClient())
        collected = CollectedSymbolData(
            code="005930",
            name="Samsung Electronics",
            meta=SymbolMeta(code="005930", name="Samsung Electronics", group_key="semiconductor"),
            daily_df=_daily_df(),
            ok=True,
        )

        result = service.build_scan_item_result(collected)

        self.assertEqual(result.feature_dict["foreign_avg"]["5"], 118.0)
        self.assertEqual(result.feature_dict["foreign_avg"]["20"], 116.0)
        self.assertEqual(result.feature_dict["foreign_avg"]["40"], 110.0)
        self.assertEqual(result.feature_dict["foreign_avg_method"], "gross_foreign_buy_vwap_v1")
        self.assertIn("foreign_gap_pct", result.feature_dict)

    def test_build_all_main_rows_keeps_foreign_avg_when_current_price_is_applied(self) -> None:
        client = _ForeignAvgClient()
        service = ScanService(client)
        collected = CollectedSymbolData(
            code="005930",
            name="Samsung Electronics",
            meta=SymbolMeta(code="005930", name="Samsung Electronics", group_key="semiconductor"),
            daily_df=_daily_df(),
            ok=True,
        )
        item = service.build_scan_item_result(collected)

        rows = service.build_all_main_rows(
            {"005930": item},
            current_price_by_code={"005930": 130.0},
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].foreign_avg_5, 118.0)
        self.assertEqual(rows[0].foreign_avg_20, 116.0)
        self.assertEqual(rows[0].foreign_avg_40, 110.0)
        self.assertEqual(rows[0].foreign_avg_method, "gross_foreign_buy_vwap_v1")
        self.assertTrue(any(call[0] == "prices" for call in client.calls))

    def test_build_scan_item_result_skips_foreign_avg_metrics_when_disabled(self) -> None:
        client = _ForeignAvgClient()
        service = ScanService(client, include_foreign_metrics=False)
        collected = CollectedSymbolData(
            code="005930",
            name="Samsung Electronics",
            meta=SymbolMeta(code="005930", name="Samsung Electronics", group_key="semiconductor"),
            daily_df=_daily_df(),
            ok=True,
        )

        result = service.build_scan_item_result(collected)

        self.assertEqual(result.feature_dict["foreign_avg"], {"5": None, "20": None, "40": None})
        self.assertEqual(result.feature_dict["foreign_gap_pct"], {"5": None, "20": None, "40": None})
        self.assertEqual(client.calls, [])

    def test_build_all_main_rows_skips_foreign_avg_refresh_when_disabled(self) -> None:
        client = _ForeignAvgClient()
        service = ScanService(client, include_foreign_metrics=False)
        collected = CollectedSymbolData(
            code="005930",
            name="Samsung Electronics",
            meta=SymbolMeta(code="005930", name="Samsung Electronics", group_key="semiconductor"),
            daily_df=_daily_df(),
            ok=True,
        )
        item = service.build_scan_item_result(collected)

        rows = service.build_all_main_rows(
            {"005930": item},
            current_price_by_code={"005930": 130.0},
        )

        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0].foreign_avg_5)
        self.assertIsNone(rows[0].foreign_avg_20)
        self.assertIsNone(rows[0].foreign_avg_40)
        self.assertEqual(client.calls, [])

    def test_scan_service_aborts_after_repeated_provider_overload_errors(self) -> None:
        class _OverloadedCollector:
            def __init__(self) -> None:
                self.calls: list[str] = []

            def collect_daily(self, code, end_yyyymmdd=None, *, meta=None, force_refresh=False):
                self.calls.append(str(code))
                return CollectedSymbolData(
                    code=str(code),
                    name=str(code),
                    meta=meta or SymbolMeta(code=str(code), name=str(code)),
                    daily_df=pd.DataFrame(),
                    ok=False,
                    error="get_daily_failed:gateway_request_queue_full: Gateway owner request queue is full.",
                    warnings=[],
                    debug_info={},
                )

        collector = _OverloadedCollector()
        service = ScanService(
            object(),
            collector=collector,
            include_foreign_metrics=False,
            abort_on_provider_overload=True,
            overload_failure_threshold=3,
        )
        service._timer = None

        service.start(
            [
                SymbolMeta(code="000001", name="one"),
                SymbolMeta(code="000002", name="two"),
                SymbolMeta(code="000003", name="three"),
                SymbolMeta(code="000004", name="four"),
            ]
        )

        self.assertEqual(collector.calls, ["000001", "000002", "000003"])
        self.assertIn("gateway owner request queue is full", str(service.abort_reason).lower())

    def test_scan_service_applies_backoff_and_recovers_after_single_overload(self) -> None:
        class _RecoveringCollector:
            def __init__(self) -> None:
                self.calls: list[str] = []

            def collect_daily(self, code, end_yyyymmdd=None, *, meta=None, force_refresh=False):
                self.calls.append(str(code))
                if len(self.calls) == 1:
                    return CollectedSymbolData(
                        code=str(code),
                        name=str(code),
                        meta=meta or SymbolMeta(code=str(code), name=str(code)),
                        daily_df=pd.DataFrame(),
                        ok=False,
                        error="get_daily_failed:gateway_request_queue_full: Gateway owner request queue is full.",
                        warnings=[],
                        debug_info={},
                    )
                return CollectedSymbolData(
                    code=str(code),
                    name=str(code),
                    meta=meta or SymbolMeta(code=str(code), name=str(code)),
                    daily_df=_daily_df(),
                    ok=True,
                    warnings=[],
                    debug_info={},
                )

        collector = _RecoveringCollector()
        service = ScanService(
            object(),
            collector=collector,
            include_foreign_metrics=False,
            abort_on_provider_overload=True,
            overload_failure_threshold=3,
            interval_ms=200,
        )
        service._timer = None

        with patch("domains.scan.scan_service_application.append_jsonl_debug") as debug_mock:
            service.start(
                [
                    SymbolMeta(code="000001", name="one"),
                    SymbolMeta(code="000002", name="two"),
                ]
            )

        self.assertIsNone(service.abort_reason)
        self.assertEqual(service._interval_ms, 200)
        self.assertEqual(service._provider_overload_events, 1)
        events = [call.args[1] for call in debug_mock.call_args_list]
        self.assertIn("provider_overload_signal", events)
        self.assertIn("provider_overload_recovered", events)


if __name__ == "__main__":
    unittest.main()
