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
        rs_group_key="industry:반도체 제조업",
        pattern_name="pullback",
        pattern_score=68.0,
        rs_score=72.0,
        quality_score=70.0,
        reason="context contract fixture",
        similarity=0.72,
        rs_gap=12.5,
        rs_value=18.25,
        leader_code="000660",
        leader_name="SK hynix",
        leader_rs_value=30.75,
        is_laggard_candidate=True,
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
    def test_saved_chart_factors_survive_operator_and_public_projection(self) -> None:
        from scripts.verify_public_data_quality import _validate_scan

        spec = spec_from_file_location("public_chart_projection_contract", ROOT / "platform/api/public_api.py")
        public_api = module_from_spec(spec)
        spec.loader.exec_module(public_api)
        for available in (True, False):
            with self.subTest(available=available):
                row = _row()
                row.score_model_version = "candidate-four-factor-v2"
                row.scanned_at = "2026-10-07T08:38:50+09:00"
                row.rs_scoring_version = "industry-lead-lag-daily-role-max-v1"
                row.rs_gap = row.similarity = row.rs_value = row.leader_rs_value = None
                row.chart_type_score = 74.4356 if available else None
                row.trend_structure_score = 56.0952 if available else None
                row.total_score = 67.32 if available else None
                row.chart_factor_evidence = {
                    "policy": "chart-comparison-v3", "window": 120, "asOf": "20261006",
                    "status": "ok" if available else "invalid",
                    "chartScore": row.chart_type_score, "trendScore": row.trend_structure_score,
                    "calculation_id": "a" * 64, "input_id": "b" * 64,
                    "broker_debug": {"account_no": "must-not-leak"},
                }
                saved = snapshot_to_dict(RecommendationSnapshot(
                    scanned_at=row.scanned_at, weights=RecommendationWeights(), items=[row]))
                restored = dict_to_snapshot(saved).items[0]
                projected = public_api._public_signal_row(_api_row_to_dict(restored))
                evidence = projected["chart_factor_evidence"]
                self.assertEqual(evidence["status"], row.chart_factor_evidence["status"])
                self.assertEqual(evidence["calculation_id"], "a" * 64)
                self.assertEqual(projected["chart_type_score"], row.chart_type_score)
                self.assertEqual(projected["trend_structure_score"], row.trend_structure_score)
                self.assertNotIn("broker_debug", evidence)
                _validate_scan({"rows": [projected], "snapshot": {
                    "scanned_at": row.scanned_at, "total_scanned": 1}},
                    expected_count=1, min_rows=1, strict_freshness=False)

    def test_snapshot_save_load_contract_preserves_context_fields(self) -> None:
        snap = RecommendationSnapshot(
            scanned_at="2026-05-19T15:00:00+09:00",
            weights=RecommendationWeights(),
            items=[_row()],
        )

        payload = snapshot_to_dict(snap)
        restored = dict_to_snapshot(payload).items[0]

        self.assertEqual(payload["items"][0]["context_weakening_score"], 72.0)
        self.assertEqual(payload["items"][0]["rs_group_key"], "industry:반도체 제조업")
        self.assertEqual(payload["items"][0]["group_leader_weakness_score"], 86.0)
        self.assertEqual(payload["items"][0]["group_breadth_weakness_score"], 64.0)
        self.assertEqual(payload["items"][0]["market_risk_off_score"], 51.0)
        self.assertEqual(payload["items"][0]["preclose_entry_score"], 55.5)
        self.assertEqual(payload["items"][0]["rs_gap"], 12.5)
        self.assertEqual(payload["items"][0]["similarity"], 0.72)
        self.assertEqual(payload["items"][0]["rs_value"], 18.25)
        self.assertEqual(payload["items"][0]["leader_code"], "000660")
        self.assertEqual(payload["items"][0]["leader_name"], "SK hynix")
        self.assertEqual(payload["items"][0]["leader_rs_value"], 30.75)
        self.assertTrue(payload["items"][0]["is_laggard_candidate"])
        self.assertEqual(payload["items"][0]["ma120"], 120000.0)
        self.assertEqual(payload["items"][0]["foreign_avg_5"], 118000.0)
        self.assertEqual(payload["items"][0]["foreign_avg_20"], 119500.0)
        self.assertEqual(payload["items"][0]["foreign_avg_40"], 121000.0)
        self.assertEqual(restored.context_weakening_score, 72.0)
        self.assertEqual(restored.rs_group_key, "industry:반도체 제조업")
        self.assertEqual(restored.group_leader_weakness_score, 86.0)
        self.assertEqual(restored.group_breadth_weakness_score, 64.0)
        self.assertEqual(restored.market_risk_off_score, 51.0)
        self.assertEqual(restored.preclose_entry_score, 55.5)
        self.assertEqual(restored.rs_gap, 12.5)
        self.assertEqual(restored.similarity, 0.72)
        self.assertEqual(restored.rs_value, 18.25)
        self.assertEqual(restored.leader_code, "000660")
        self.assertEqual(restored.leader_name, "SK hynix")
        self.assertEqual(restored.leader_rs_value, 30.75)
        self.assertTrue(restored.is_laggard_candidate)
        self.assertEqual(restored.ma120, 120000.0)
        self.assertEqual(restored.foreign_avg_5, 118000.0)
        self.assertEqual(restored.foreign_avg_20, 119500.0)
        self.assertEqual(restored.foreign_avg_40, 121000.0)

    def test_operator_api_row_projection_preserves_chart_filter_fields(self) -> None:
        row = _row()
        expected = {
            "current_price": 123000.0,
            "ma5": 122000.0,
            "ma20": 120000.0,
            "ma60": 115000.0,
            "gap5": 0.82,
            "slope5": 0.31,
            "box_upper": 124000.0,
            "box_lower": 112000.0,
            "box_width_pct": 10.71,
            "breakout_proximity_pct": 0.81,
            "days_since_bullish_alignment": 2,
            "days_since_ma5_cross_ma20": 3,
            "days_since_ma20_cross_ma60": 4,
            "days_since_ma5_cross_down_ma20": 12,
            "days_since_ma20_cross_down_ma60": 18,
            "days_since_price_cross_above_ma5": 1,
            "days_since_price_cross_above_ma20": 5,
            "days_since_price_cross_below_ma5": 9,
            "days_since_price_cross_below_ma20": 15,
            "recent_large_drop_pct_20d": -6.2,
            "recent_large_drop_pct_60d": -11.4,
        }
        for field_name, value in expected.items():
            setattr(row, field_name, value)

        projected = _api_row_to_dict(row)

        for field_name, value in expected.items():
            self.assertEqual(projected[field_name], value)

    def test_api_row_contract_includes_context_fields(self) -> None:
        payload = _api_row_to_dict(_row())

        self.assertEqual(payload["context_weakening_score"], 72.0)
        self.assertEqual(payload["rs_group_key"], "industry:반도체 제조업")
        self.assertEqual(payload["group_leader_weakness_score"], 86.0)
        self.assertEqual(payload["group_breadth_weakness_score"], 64.0)
        self.assertEqual(payload["market_risk_off_score"], 51.0)
        self.assertEqual(payload["preclose_entry_score"], 55.5)
        self.assertEqual(payload["rs_value"], 18.25)
        self.assertEqual(payload["leader_code"], "000660")
        self.assertEqual(payload["leader_name"], "SK hynix")
        self.assertEqual(payload["leader_rs_value"], 30.75)
        self.assertTrue(payload["is_laggard_candidate"])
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
            rs_scoring_version="industry-lead-lag-daily-role-max-v1",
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

    def test_recommendation_row_preserves_explicit_rs_leader_contract(self) -> None:
        row = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="BREAKOUT_READY",
            pattern_score=68.0,
            rs_score=72.0,
            rs_scoring_version="industry-lead-lag-daily-role-max-v1",
            rs_gap=None,
            rs_value=18.25,
            leader_code="000660",
            leader_name="SK hynix",
            leader_rs_value=30.75,
            is_laggard_candidate=True,
        )

        rec = RecommendationService().build_recommendations([row])[0]

        self.assertEqual(rec.rs_value, 18.25)
        self.assertEqual(rec.leader_code, "000660")
        self.assertEqual(rec.leader_name, "SK hynix")
        self.assertEqual(rec.leader_rs_value, 30.75)
        self.assertTrue(rec.is_laggard_candidate)

    def test_legacy_snapshot_without_explicit_rs_leader_fields_remains_readable(self) -> None:
        payload = snapshot_to_dict(
            RecommendationSnapshot(
                scanned_at="2026-05-19T15:00:00+09:00",
                weights=RecommendationWeights(),
                items=[_row()],
            )
        )
        for field in (
            "rs_value",
            "leader_code",
            "leader_name",
            "leader_rs_value",
            "is_laggard_candidate",
        ):
            payload["items"][0].pop(field, None)

        restored = dict_to_snapshot(payload).items[0]

        self.assertIsNone(restored.rs_value)
        self.assertIsNone(restored.leader_code)
        self.assertIsNone(restored.leader_name)
        self.assertIsNone(restored.leader_rs_value)
        self.assertFalse(restored.is_laggard_candidate)


if __name__ == "__main__":
    unittest.main()
