from __future__ import annotations

import pickle
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from domains.longterm.taxonomy_audit import audit_longterm_universe, build_longterm_universe_snapshot, classify_listing_type


def write_daily_cache(root: str, code: str, *, days: int) -> None:
    path = Path(root) / f"{code}.pkl"
    df = pd.DataFrame({"close": list(range(days))})
    with path.open("wb") as handle:
        pickle.dump(df, handle)


class LongTermResearchStrategyTest(unittest.TestCase):
    def test_universe_audit_reports_shared_tradable_core_integrity(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "000020", days=270)
            report = audit_longterm_universe(
                current_universe={
                    "items": [
                        {
                            "code": "000020",
                            "name": "동화약품",
                            "group_key": "pharma",
                            "industry": "제약",
                            "sub_industry": None,
                            "market": "KOSPI",
                            "is_etf": False,
                        },
                        {
                            "code": "000040",
                            "name": "KR모터스",
                            "group_key": "unknown_group",
                            "industry": "오토바이",
                            "sub_industry": None,
                            "market": "KOSPI",
                            "is_etf": False,
                        },
                    ]
                },
                taxonomy={"sector_aliases": {"pharma": {"sector": "pharma"}}},
                daily_cache_dir=tmp,
            )

        self.assertEqual(report["universe_policy"], "shared_tradable_core")
        self.assertEqual(report["universe_id"], "public_scan_common_equity_v1")
        self.assertEqual(report["common_universe_count"], 2)
        self.assertNotIn("phase_target_1500", report)
        self.assertNotIn("expansion_review", report)
        self.assertEqual(report["current_universe"]["group_counts"]["pharma"], 1)
        self.assertEqual(report["current_universe"]["invalid_group_keys"]["unknown_group"], 1)
        self.assertEqual(report["integrity"]["invalid_group_key_count"], 1)
        self.assertEqual(report["current_universe"]["daily_cache_readiness"]["ready_count"], 1)

    def test_build_longterm_universe_snapshot_uses_shared_core_membership_and_manual_metadata(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "000020", days=270)
            payload = build_longterm_universe_snapshot(
                current_universe={
                    "items": [
                        {
                            "code": "000020",
                            "name": "동화약품",
                            "group_key": "pharma",
                            "industry": "제약",
                            "sub_industry": "일반의약품",
                            "market": "KOSPI",
                            "is_etf": False,
                        }
                    ]
                },
                taxonomy={"sector_aliases": {"pharma": {"sector": "pharma"}}},
                daily_cache_dir=tmp,
                generated_at="2026-06-24T09:00:00+09:00",
            )

        self.assertEqual(payload["item_count"], 1)
        self.assertEqual(payload["universe_policy"], "shared_tradable_core")
        self.assertEqual(payload["universe_id"], "public_scan_common_equity_v1")
        self.assertEqual(payload["items"][0]["universe_source"], "shared_tradable_core")
        self.assertEqual(payload["items"][0]["taxonomy_resolution_method"], "tradable_core_reference")
        self.assertTrue(payload["items"][0]["daily_cache_ready"])

    def test_listing_type_heuristics_still_separate_common_equity_from_products(self) -> None:
        self.assertEqual(classify_listing_type("005930", "삼성전자"), "common_equity")
        self.assertEqual(classify_listing_type("0000D0", "KODEX 테스트"), "exchange_traded_product")
        self.assertEqual(classify_listing_type("123450", "테스트스팩"), "spac")
        self.assertEqual(classify_listing_type("000087", "하이트진로2우B"), "preferred_stock")
        self.assertEqual(classify_listing_type("045300", "성우테크론"), "common_equity")
        self.assertEqual(classify_listing_type("046940", "우원개발"), "common_equity")
        self.assertEqual(classify_listing_type("355390", "크라우드웍스"), "common_equity")


if __name__ == "__main__":
    unittest.main()
