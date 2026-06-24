import sys
import unittest
from pathlib import Path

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
        return []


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
        self.assertTrue(any(call[0] == "prices" for call in client.calls))


if __name__ == "__main__":
    unittest.main()
