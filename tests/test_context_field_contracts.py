import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from storage.snapshot_store import dict_to_snapshot, snapshot_to_dict
from shared.models.recommendation import RecommendationRowData, RecommendationSnapshot, RecommendationWeights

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
        group_leader_weakness_score=86.0,
        group_breadth_weakness_score=64.0,
        market_risk_off_score=51.0,
        context_weakening_score=72.0,
        preclose_entry_score=55.5,
        ma120=120000.0,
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
        self.assertEqual(payload["items"][0]["ma120"], 120000.0)
        self.assertEqual(restored.context_weakening_score, 72.0)
        self.assertEqual(restored.group_leader_weakness_score, 86.0)
        self.assertEqual(restored.group_breadth_weakness_score, 64.0)
        self.assertEqual(restored.market_risk_off_score, 51.0)
        self.assertEqual(restored.preclose_entry_score, 55.5)
        self.assertEqual(restored.ma120, 120000.0)

    def test_api_row_contract_includes_context_fields(self) -> None:
        payload = _api_row_to_dict(_row())

        self.assertEqual(payload["context_weakening_score"], 72.0)
        self.assertEqual(payload["group_leader_weakness_score"], 86.0)
        self.assertEqual(payload["group_breadth_weakness_score"], 64.0)
        self.assertEqual(payload["market_risk_off_score"], 51.0)
        self.assertEqual(payload["preclose_entry_score"], 55.5)
        self.assertEqual(payload["ma120"], 120000.0)


if __name__ == "__main__":
    unittest.main()
