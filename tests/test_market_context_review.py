from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.models.recommendation import RecommendationRowData, RecommendationSnapshot, RecommendationWeights
from storage.snapshot_store import save_snapshot_json

from shared.testing.market_context_review import (
    build_market_context_alignment_review,
    build_market_context_snapshot,
    market_context_alignment_review_to_dict,
    market_context_snapshot_to_dict,
)
from shared.testing.market_context_sources import collect_market_context_snapshot


KST = timezone(timedelta(hours=9))


def _row(
    *,
    code: str,
    group_key: str,
    context_weakening_score: float,
    group_leader_weakness_score: float,
    group_breadth_weakness_score: float,
    market_risk_off_score: float,
) -> RecommendationRowData:
    return RecommendationRowData(
        rank=0,
        total_score=70.0,
        signal_state="BULLISH_CANDIDATE",
        code=code,
        name=code,
        group_key=group_key,
        pattern_name="UP_CHANNEL",
        pattern_score=62.0,
        rs_score=68.0,
        quality_score=64.0,
        reason="market context review fixture",
        context_weakening_score=context_weakening_score,
        group_leader_weakness_score=group_leader_weakness_score,
        group_breadth_weakness_score=group_breadth_weakness_score,
        market_risk_off_score=market_risk_off_score,
        preclose_entry_score=55.0,
    )


class MarketContextReviewTests(unittest.TestCase):
    def test_market_context_snapshot_normalizes_series_and_breadth(self) -> None:
        snapshot = build_market_context_snapshot(
            captured_at="2026-05-28T15:25:00+09:00",
            reference_date="20260528",
            provider_status={
                "pykrx": "ok",
                "FinanceDataReader": "ok",
            },
            indices=[
                {
                    "symbol": "KOSPI",
                    "name": "KOSPI",
                    "close": 2671.349,
                    "change_pct": -1.23456,
                    "source": "FinanceDataReader",
                },
                {
                    "symbol": "KOSDAQ",
                    "name": "KOSDAQ",
                    "close": 845.551,
                    "change_pct": -0.65432,
                    "source": "FinanceDataReader",
                },
            ],
            fx=[
                {
                    "symbol": "USD/KRW",
                    "name": "USDKRW",
                    "close": 1378.22,
                    "change_pct": 0.5821,
                    "source": "FinanceDataReader",
                }
            ],
            breadth=[
                {
                    "market": "KOSPI",
                    "advancing": 128,
                    "declining": 745,
                    "unchanged": 21,
                    "average_change_pct": -0.91,
                    "source": "pykrx",
                }
            ],
        )

        payload = market_context_snapshot_to_dict(snapshot)

        self.assertEqual(payload["reference_date"], "20260528")
        self.assertEqual(payload["indices"][0]["close"], 2671.349)
        self.assertEqual(payload["indices"][0]["change_pct"], -1.2346)
        self.assertEqual(payload["fx"][0]["change_pct"], 0.5821)
        self.assertEqual(payload["breadth"][0]["advancing"], 128)
        self.assertEqual(payload["breadth"][0]["declining"], 745)
        self.assertAlmostEqual(payload["breadth"][0]["advance_decline_ratio"], 0.1718)

    def test_alignment_review_reports_risk_off_alignment(self) -> None:
        recommendation_snapshot = RecommendationSnapshot(
            scanned_at="2026-05-28T15:21:00+09:00",
            weights=RecommendationWeights(),
            items=[
                _row(
                    code="042700",
                    group_key="semiconductor",
                    context_weakening_score=72.0,
                    group_leader_weakness_score=86.0,
                    group_breadth_weakness_score=64.0,
                    market_risk_off_score=55.0,
                ),
                _row(
                    code="000660",
                    group_key="semiconductor",
                    context_weakening_score=68.0,
                    group_leader_weakness_score=74.0,
                    group_breadth_weakness_score=58.0,
                    market_risk_off_score=52.0,
                ),
                _row(
                    code="196170",
                    group_key="bio",
                    context_weakening_score=49.0,
                    group_leader_weakness_score=52.0,
                    group_breadth_weakness_score=48.0,
                    market_risk_off_score=42.0,
                ),
            ],
        )
        market_context_snapshot = build_market_context_snapshot(
            captured_at="2026-05-28T15:25:00+09:00",
            reference_date="20260528",
            provider_status={"pykrx": "ok", "FinanceDataReader": "ok"},
            indices=[
                {"symbol": "KOSPI", "name": "KOSPI", "close": 2671.3, "change_pct": -1.23, "source": "FinanceDataReader"},
                {"symbol": "KOSDAQ", "name": "KOSDAQ", "close": 845.5, "change_pct": -1.41, "source": "FinanceDataReader"},
                {"symbol": "KOSPI200", "name": "KOSPI200", "close": 355.2, "change_pct": -1.02, "source": "FinanceDataReader"},
            ],
            fx=[
                {"symbol": "USD/KRW", "name": "USDKRW", "close": 1378.22, "change_pct": 0.58, "source": "FinanceDataReader"}
            ],
            breadth=[
                {"market": "KOSPI", "advancing": 128, "declining": 745, "unchanged": 21, "average_change_pct": -0.91, "source": "pykrx"},
                {"market": "KOSDAQ", "advancing": 255, "declining": 1280, "unchanged": 41, "average_change_pct": -1.22, "source": "pykrx"},
            ],
        )

        review = build_market_context_alignment_review(
            recommendation_snapshot=recommendation_snapshot,
            market_context_snapshot=market_context_snapshot,
            generated_at="2026-05-28T15:30:00+09:00",
        )
        payload = market_context_alignment_review_to_dict(review)

        self.assertTrue(payload["research_only"])
        self.assertTrue(payload["paper_only"])
        self.assertFalse(payload["order_enabled"])
        self.assertEqual(payload["external_market_tone"], "risk_off")
        self.assertEqual(payload["internal_context_tone"], "elevated")
        self.assertEqual(payload["alignment_verdict"], "aligned")
        self.assertAlmostEqual(payload["internal_summary"]["average_context_weakening_score"], 63.0)
        self.assertEqual(payload["internal_summary"]["high_context_count"], 2)
        self.assertEqual(payload["top_group_pressure"][0]["group_key"], "semiconductor")
        self.assertGreater(payload["top_group_pressure"][0]["average_context_weakening_score"], 69.0)

    def test_collect_market_context_snapshot_skips_missing_optional_dependencies(self) -> None:
        now = datetime(2026, 5, 28, 15, 30, tzinfo=KST)

        snapshot = collect_market_context_snapshot(
            reference_date="20260528",
            source_availability={
                "pykrx": False,
                "FinanceDataReader": False,
            },
            now_provider=lambda: now,
        )
        payload = market_context_snapshot_to_dict(snapshot)

        self.assertEqual(payload["captured_at"], "2026-05-28T15:30:00+09:00")
        self.assertEqual(payload["provider_status"]["pykrx"], "missing_optional_dependency")
        self.assertEqual(payload["provider_status"]["FinanceDataReader"], "missing_optional_dependency")
        self.assertEqual(payload["indices"], [])
        self.assertEqual(payload["fx"], [])
        self.assertEqual(payload["breadth"], [])

    def test_collect_market_context_snapshot_uses_injected_fetchers(self) -> None:
        now = datetime(2026, 5, 28, 15, 30, tzinfo=KST)

        def fake_pykrx_fetcher(*, reference_date: str) -> list[dict[str, object]]:
            self.assertEqual(reference_date, "20260528")
            return [
                {
                    "market": "KOSPI",
                    "advancing": 320,
                    "declining": 510,
                    "unchanged": 30,
                    "average_change_pct": -0.21,
                    "source": "pykrx",
                }
            ]

        def fake_fdr_fetcher(*, reference_date: str) -> dict[str, list[dict[str, object]]]:
            self.assertEqual(reference_date, "20260528")
            return {
                "indices": [
                    {
                        "symbol": "KOSPI",
                        "name": "KOSPI",
                        "close": 2701.2,
                        "change_pct": -0.3,
                        "source": "FinanceDataReader",
                    }
                ],
                "fx": [
                    {
                        "symbol": "USD/KRW",
                        "name": "USDKRW",
                        "close": 1371.9,
                        "change_pct": 0.12,
                        "source": "FinanceDataReader",
                    }
                ],
            }

        snapshot = collect_market_context_snapshot(
            reference_date="20260528",
            source_availability={"pykrx": True, "FinanceDataReader": True},
            pykrx_fetcher=fake_pykrx_fetcher,
            fdr_fetcher=fake_fdr_fetcher,
            now_provider=lambda: now,
        )
        payload = market_context_snapshot_to_dict(snapshot)

        self.assertEqual(payload["provider_status"]["pykrx"], "ok")
        self.assertEqual(payload["provider_status"]["FinanceDataReader"], "ok")
        self.assertEqual(payload["indices"][0]["symbol"], "KOSPI")
        self.assertEqual(payload["fx"][0]["symbol"], "USD/KRW")
        self.assertEqual(payload["breadth"][0]["market"], "KOSPI")

    def test_cli_json_output_reports_partial_status_and_writes_output(self) -> None:
        snapshot = RecommendationSnapshot(
            scanned_at="2026-05-28T15:21:00+09:00",
            weights=RecommendationWeights(),
            items=[
                _row(
                    code="042700",
                    group_key="semiconductor",
                    context_weakening_score=60.0,
                    group_leader_weakness_score=82.0,
                    group_breadth_weakness_score=60.0,
                    market_risk_off_score=44.0,
                )
            ],
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            snapshot_path = tmp / "latest_scan.json"
            output_path = tmp / "market_context_review.json"
            save_snapshot_json(snapshot, snapshot_path)

            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "review_market_context_alignment.py"),
                    "--snapshot",
                    str(snapshot_path),
                    "--json",
                    "--output",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["provider_status"]["pykrx"], "missing_optional_dependency")
            self.assertEqual(payload["provider_status"]["FinanceDataReader"], "missing_optional_dependency")
            self.assertEqual(payload["alignment_verdict"], "mixed")
            self.assertTrue(output_path.is_file())


if __name__ == "__main__":
    unittest.main()
