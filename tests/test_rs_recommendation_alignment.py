from __future__ import annotations

import unittest

from domains.recommendation.scoring_logic_domain import compute_quality_score
from domains.rs.rs_logic_domain import compute_rs_follow_score, compute_rs_groups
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
            "AAA": SymbolMeta(code="AAA", name="Leader", group_key="steel"),
            "BBB": SymbolMeta(code="BBB", name="Follower", group_key="steel"),
        }

        [group] = compute_rs_groups(price_map, meta_map)
        items = {item.code: item for item in group.items}

        self.assertEqual(group.leader_code, "AAA")
        self.assertEqual(items["AAA"].total_score, 30.0)
        self.assertEqual(items["AAA"].rs_gap, 0.0)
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


if __name__ == "__main__":
    unittest.main()
