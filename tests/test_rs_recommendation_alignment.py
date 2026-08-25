from __future__ import annotations

import unittest
from unittest.mock import patch

from domains.recommendation.scoring_logic_domain import compute_quality_score
from domains.rs.rs_logic_domain import LaggardConfig, compute_rs_follow_score, compute_rs_groups
from shared.models import SymbolMeta


class RsRecommendationAlignmentTest(unittest.TestCase):
    def test_rs_follow_score_uses_gap_and_similarity_only(self) -> None:
        base = compute_rs_follow_score(
            rs_gap=10.0,
            similarity=0.8,
            trend_score=0.0,
            is_leader=False,
        )
        changed_trend = compute_rs_follow_score(
            rs_gap=10.0,
            similarity=0.8,
            trend_score=1.0,
            is_leader=False,
        )

        self.assertEqual(base, 31.0)
        self.assertEqual(changed_trend, base)

    def test_rs_leader_gets_default_similarity_score_not_zero_or_hundred(self) -> None:
        self.assertEqual(
            compute_rs_follow_score(
                rs_gap=0.0,
                similarity=1.0,
                trend_score=1.0,
                is_leader=True,
            ),
            30.0,
        )

    def test_quality_score_does_not_count_similarity_again(self) -> None:
        weak_similarity = compute_quality_score(
            atr=1.5,
            gap20=1.5,
            gap60=2.0,
            vol_ratio=1.2,
            similarity=0.0,
        )
        strong_similarity = compute_quality_score(
            atr=1.5,
            gap20=1.5,
            gap60=2.0,
            vol_ratio=1.2,
            similarity=1.0,
        )

        self.assertEqual(weak_similarity, 87.5)
        self.assertEqual(strong_similarity, weak_similarity)

    def test_rs_group_output_sets_leader_default_score_and_percent_gap(self) -> None:
        import pandas as pd

        dates = pd.date_range("2026-01-01", periods=30, freq="D")
        leader_prices = [100.0 + i for i in range(30)]
        follower_prices = [100.0 + (i * 0.5) for i in range(30)]
        price_map = {
            "AAA": pd.DataFrame({"date": dates, "close": leader_prices}),
            "BBB": pd.DataFrame({"date": dates, "close": follower_prices}),
        }
        meta_map = {
            "AAA": SymbolMeta(code="AAA", name="Leader", industry="1차 철강 제조업", group_key="steel"),
            "BBB": SymbolMeta(code="BBB", name="Follower", industry="1차 철강 제조업", group_key="steel"),
        }

        [group] = compute_rs_groups(price_map, meta_map)
        items = {item.code: item for item in group.items}

        self.assertEqual(group.leader_code, "AAA")
        self.assertEqual(group.leader_name, "Leader")
        self.assertEqual(items["AAA"].total_score, 30.0)
        self.assertEqual(items["AAA"].rs_gap, 0.0)
        self.assertEqual(items["AAA"].leader_code, "AAA")
        self.assertEqual(items["AAA"].leader_name, "Leader")
        self.assertEqual(items["AAA"].leader_rs_value, items["AAA"].rs_value)
        self.assertEqual(items["BBB"].leader_rs_value, items["AAA"].rs_value)
        self.assertGreater(items["AAA"].rs_value or 0.0, items["BBB"].rs_value or 0.0)
        self.assertGreater(items["BBB"].rs_gap or 0.0, 0.0)
        self.assertEqual(
            items["BBB"].total_score,
            compute_rs_follow_score(
                rs_gap=items["BBB"].rs_gap,
                similarity=items["BBB"].similarity,
                trend_score=items["BBB"].trend_score,
                is_leader=False,
            ),
        )

    def test_rs_leader_tie_break_uses_lexically_larger_code(self) -> None:
        import pandas as pd

        dates = pd.bdate_range("2026-01-01", periods=80)
        closes = [100.0 + index for index in range(80)]
        price_map = {
            "100000": pd.DataFrame({"date": dates, "close": closes}),
            "200000": pd.DataFrame({"date": dates, "close": closes}),
        }
        meta_map = {
            code: SymbolMeta(code=code, name=code, industry="동일 업종", group_key="tie")
            for code in price_map
        }

        [group] = compute_rs_groups(price_map, meta_map)

        self.assertEqual(group.leader_code, "200000")
        self.assertTrue(next(item for item in group.items if item.code == "200000").is_leader)

    def test_rs_correlation_keeps_existing_maximum_64_daily_returns(self) -> None:
        import numpy as np
        import pandas as pd

        dates = pd.bdate_range("2025-01-01", periods=100)
        price_map = {
            "AAA": pd.DataFrame({"date": dates, "close": [100.0 + index for index in range(100)]}),
            "BBB": pd.DataFrame({"date": dates, "close": [90.0 + index * 0.7 for index in range(100)]}),
        }
        meta_map = {
            code: SymbolMeta(code=code, name=code, industry="동일 업종", group_key="window")
            for code in price_map
        }
        observed_finite_pairs: list[int] = []

        def capture_correlation(a, b):
            observed_finite_pairs.append(int((np.isfinite(a) & np.isfinite(b)).sum()))
            return 0.5

        with patch("domains.rs.rs_logic_domain._corr_with", side_effect=capture_correlation):
            compute_rs_groups(price_map, meta_map, config=LaggardConfig())

        self.assertEqual(observed_finite_pairs, [64])

    def test_rs_peers_follow_official_industry_not_legacy_display_group(self) -> None:
        import pandas as pd

        dates = pd.bdate_range("2026-01-01", periods=80)
        price_map = {
            "AUTO": pd.DataFrame({"date": dates, "close": [100.0 + i for i in range(80)]}),
            "INSURE": pd.DataFrame({"date": dates, "close": [80.0 + i * 0.2 for i in range(80)]}),
        }
        meta_map = {
            "AUTO": SymbolMeta(code="AUTO", name="Auto", industry="자동차 신품 부품 제조업", group_key="auto"),
            "INSURE": SymbolMeta(code="INSURE", name="Insurance", industry="보험업", group_key="auto"),
        }

        groups = compute_rs_groups(price_map, meta_map)

        self.assertEqual(
            {group.group_key for group in groups},
            {"industry:자동차 신품 부품 제조업", "industry:보험업"},
        )
        self.assertTrue(all(len(group.items) == 1 for group in groups))


if __name__ == "__main__":
    unittest.main()
