import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from storage.snapshot_store import dict_to_snapshot, snapshot_to_dict
from shared.models.recommendation import RecommendationRowData, RecommendationSnapshot, RecommendationWeights
from shared.models.scan import MainRowData
from domains.recommendation.recommendation_service_application import RecommendationService

_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_API_SERVER_SPEC = spec_from_file_location("kiwom_api_server_context_contract", _API_SERVER_PATH)
if _API_SERVER_SPEC is None or _API_SERVER_SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
_API_SERVER_MODULE = module_from_spec(_API_SERVER_SPEC)
_API_SERVER_SPEC.loader.exec_module(_API_SERVER_MODULE)
_api_row_to_dict = _API_SERVER_MODULE._row_to_dict


def _row() -> RecommendationRowData:
    return RecommendationRowData(
        rank=1,
        total_score=76.0,
        signal_state="BULLISH_CANDIDATE",
        code="042700",
        name="Hanmi Semiconductor",
        group_key="semiconductor",
        pattern_name="pullback",
        pattern_score=68.0,
        rs_score=72.0,
        quality_score=70.0,
        reason="context contract fixture",
        similarity=0.72,
        rs_gap=12.5,
        group_leader_weakness_score=86.0,
        group_breadth_weakness_score=64.0,
        market_risk_off_score=51.0,
        context_weakening_score=72.0,
        preclose_entry_score=55.5,
        ma120=120000.0,
        foreign_avg_5=118000.0,
        foreign_avg_20=119500.0,
        foreign_avg_40=121000.0,
        foreign_avg_method="gross_foreign_buy_vwap_v1",
    )


class ContextFieldContractsTests(unittest.TestCase):
    def test_snapshot_save_load_contract_preserves_context_fields(self) -> None:
        snap = RecommendationSnapshot(
            scanned_at="2026-05-19T15:00:00+09:00",
            weights=RecommendationWeights(),
            items=[_row()],
        )

        payload = snapshot_to_dict(snap)
        restored = dict_to_snapshot(payload).items[0]

        self.assertEqual(payload["items"][0]["context_weakening_score"], 72.0)
        self.assertEqual(payload["items"][0]["group_leader_weakness_score"], 86.0)
        self.assertEqual(payload["items"][0]["group_breadth_weakness_score"], 64.0)
        self.assertEqual(payload["items"][0]["market_risk_off_score"], 51.0)
        self.assertEqual(payload["items"][0]["preclose_entry_score"], 55.5)
        self.assertEqual(payload["items"][0]["rs_gap"], 12.5)
        self.assertEqual(payload["items"][0]["similarity"], 0.72)
        self.assertEqual(payload["items"][0]["ma120"], 120000.0)
        self.assertEqual(payload["items"][0]["foreign_avg_5"], 118000.0)
        self.assertEqual(payload["items"][0]["foreign_avg_20"], 119500.0)
        self.assertEqual(payload["items"][0]["foreign_avg_40"], 121000.0)
        self.assertEqual(restored.context_weakening_score, 72.0)
        self.assertEqual(restored.group_leader_weakness_score, 86.0)
        self.assertEqual(restored.group_breadth_weakness_score, 64.0)
        self.assertEqual(restored.market_risk_off_score, 51.0)
        self.assertEqual(restored.preclose_entry_score, 55.5)
        self.assertEqual(restored.rs_gap, 12.5)
        self.assertEqual(restored.similarity, 0.72)
        self.assertEqual(restored.ma120, 120000.0)
        self.assertEqual(restored.foreign_avg_5, 118000.0)
        self.assertEqual(restored.foreign_avg_20, 119500.0)
        self.assertEqual(restored.foreign_avg_40, 121000.0)

    def test_api_row_contract_includes_context_fields(self) -> None:
        payload = _api_row_to_dict(_row())

        self.assertEqual(payload["context_weakening_score"], 72.0)
        self.assertEqual(payload["group_leader_weakness_score"], 86.0)
        self.assertEqual(payload["group_breadth_weakness_score"], 64.0)
        self.assertEqual(payload["market_risk_off_score"], 51.0)
        self.assertEqual(payload["preclose_entry_score"], 55.5)
        self.assertEqual(payload["ma120"], 120000.0)
        self.assertEqual(payload["foreign_avg_5"], 118000.0)
        self.assertEqual(payload["foreign_avg_20"], 119500.0)
        self.assertEqual(payload["foreign_avg_40"], 121000.0)

    def test_api_chart_foreign_avg_prefers_snapshot_levels_over_close_placeholder(self) -> None:
        class FakeSeries:
            def __init__(self, values):
                self.values = list(values)

            def tail(self, count):
                return FakeSeries(self.values[-count:])

            def mean(self):
                return sum(self.values) / len(self.values) if self.values else None

        class FakeFrame:
            columns = ["close"]

            def __len__(self):
                return 5

            def __getitem__(self, key):
                if key == "close":
                    return FakeSeries([68000.0, 69000.0, 70000.0, 71000.0, 72000.0])
                raise KeyError(key)

        foreign_avg, source, method = _API_SERVER_MODULE._resolve_chart_foreign_avg(_row(), FakeFrame())

        self.assertEqual(source, "scan_snapshot")
        self.assertEqual(method, "gross_foreign_buy_vwap_v1")
        self.assertEqual(foreign_avg["5d"], 118000.0)
        self.assertEqual(foreign_avg["20d"], 119500.0)
        self.assertEqual(foreign_avg["40d"], 121000.0)

    def test_api_chart_foreign_avg_hides_unversioned_legacy_levels(self) -> None:
        row = _row()
        row.foreign_avg_method = None

        foreign_avg, source, method = _API_SERVER_MODULE._resolve_chart_foreign_avg(row, object())

        self.assertEqual(source, "unavailable")
        self.assertIsNone(method)
        self.assertTrue(all(value is None for value in foreign_avg.values()))

    def test_recommendation_row_preserves_foreign_avg_levels_from_main_row(self) -> None:
        row = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="BREAKOUT_READY",
            pattern_score=68.0,
            rs_score=72.0,
            gap20=2.2,
            gap60=4.1,
            atr=2.1,
            pullback20=4.5,
            rebound20=6.2,
            vol_ratio=1.1,
            foreign_avg_5=118000.0,
            foreign_avg_20=119500.0,
            foreign_avg_40=121000.0,
        )

        rec = RecommendationService().build_recommendations([row])[0]

        self.assertEqual(rec.foreign_avg_5, 118000.0)
        self.assertEqual(rec.foreign_avg_20, 119500.0)
        self.assertEqual(rec.foreign_avg_40, 121000.0)


if __name__ == "__main__":
    unittest.main()
