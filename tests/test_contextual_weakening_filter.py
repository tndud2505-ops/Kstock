import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.analysis_gateway.analysis_gateway_service_application import AnalysisGatewayService
from domains.recommendation.recommendation_service_application import RecommendationService
from domains.scan.context_risk_logic_domain import apply_contextual_weakening_scores
from shared.models.scan import MainRowData


class _DummyWatchlistStore:
    def get_watchlist(self, user_id: str) -> list[object]:
        return []


class _DummyStockService:
    pass


class _DummyChartService:
    pass


class _DummyEventProvider:
    pass


class _DummyEventStore:
    pass


class ContextualWeakeningFilterTests(unittest.TestCase):
    def test_group_and_market_weakness_scores_raise_context_risk(self) -> None:
        leader = MainRowData(
            code="005930",
            name="Samsung Electronics",
            group_key="semiconductor",
            rs_group_key="industry:반도체 제조업",
            signal_state="BREAKDOWN",
            ma_status="MIXED",
            pattern_name="UP_CHANNEL",
            pattern_score=62.0,
            bullish_score=42.0,
            bearish_score=68.0,
            breakdown_score=61.0,
            rs_score=85.0,
            gap20=-3.5,
            slope20=-0.08,
        )
        lagger = MainRowData(
            code="000660",
            name="SK Hynix",
            group_key="semiconductor",
            rs_group_key="industry:반도체 제조업",
            signal_state="BEARISH_WATCH",
            ma_status="MIXED",
            pattern_name="UP_CHANNEL",
            pattern_score=60.0,
            bullish_score=44.0,
            bearish_score=58.0,
            breakdown_score=22.0,
            rs_score=80.0,
            gap20=-1.5,
            slope20=-0.05,
        )
        target = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            rs_group_key="industry:반도체 제조업",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="UP_CHANNEL",
            pattern_score=63.0,
            bullish_score=67.0,
            bearish_score=28.0,
            breakdown_score=8.0,
            rs_score=70.0,
            gap20=1.2,
            slope20=0.04,
        )
        market_weak = MainRowData(
            code="035420",
            name="NAVER",
            group_key="internet",
            rs_group_key="industry:소프트웨어 개발 및 공급업",
            signal_state="BEARISH_WATCH",
            ma_status="MIXED",
            pattern_name="UP_CHANNEL",
            pattern_score=57.0,
            bullish_score=39.0,
            bearish_score=55.0,
            breakdown_score=12.0,
            rs_score=52.0,
            gap20=-2.2,
            slope20=-0.03,
        )

        rows = [leader, lagger, target, market_weak]
        apply_contextual_weakening_scores(rows)

        self.assertGreaterEqual(target.context_weakening_score, 60.0)
        self.assertGreaterEqual(target.group_leader_weakness_score, 70.0)
        self.assertGreaterEqual(target.group_breadth_weakness_score, 50.0)
        self.assertGreater(target.market_risk_off_score, 0.0)

    def test_context_peers_do_not_mix_same_display_group_across_official_industries(self) -> None:
        rows = [
            MainRowData(
                code="011200", name="HMM", group_key="auto",
                rs_group_key="industry:해상 운송업", signal_state="BREAKDOWN",
                ma_status="MIXED", pattern_name="NONE", pattern_score=0.0,
                bearish_score=80.0, breakdown_score=70.0,
            ),
            MainRowData(
                code="001450", name="현대해상", group_key="auto",
                rs_group_key="industry:보험업", signal_state="BULLISH_CANDIDATE",
                ma_status="BULLISH", pattern_name="UP_CHANNEL", pattern_score=60.0,
                bullish_score=70.0,
            ),
        ]

        apply_contextual_weakening_scores(rows)

        self.assertEqual([row.group_peer_count for row in rows], [1, 1])

    def test_preclose_entry_is_disabled_when_context_weakening_is_high(self) -> None:
        row = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="UP_CHANNEL",
            pattern_score=63.0,
            bullish_score=67.0,
            bearish_score=28.0,
            breakdown_score=8.0,
            rs_score=70.0,
            rs_scoring_version="industry-lead-lag-daily-role-max-v1",
            gap20=1.2,
            atr=2.0,
            slope20=0.04,
            pullback20=4.0,
            rebound20=6.0,
            vol_ratio=1.1,
            ma20=100.0,
            box_upper=102.0,
            box_lower=96.0,
            breakout_proximity_pct=1.9,
            context_weakening_score=58.0,
            group_leader_weakness_score=75.0,
            group_breadth_weakness_score=62.0,
            market_risk_off_score=48.0,
        )

        recommendation_service = RecommendationService(watchlist_store=_DummyWatchlistStore())
        gateway = AnalysisGatewayService(
            stock_service=_DummyStockService(),
            chart_service=_DummyChartService(),
            recommendation_service=recommendation_service,
            event_provider=_DummyEventProvider(),
            event_store=_DummyEventStore(),
        )

        gateway.update_context(
            scan_items_by_code={},
            collected_by_code={},
            rs_results=None,
            all_main_rows=[row],
            trade_plan_by_code=recommendation_service.build_trade_plan_map([row]),
        )

        candidates = gateway.get_autotrade_candidates()

        self.assertEqual(len(candidates), 1)
        self.assertFalse(candidates[0].preclose_entry_ready)
        self.assertLess(candidates[0].preclose_entry_score, candidates[0].total_score)
        self.assertEqual(candidates[0].watch_level, "WATCH_TIGHT")
        self.assertTrue(candidates[0].watch_reason)


if __name__ == "__main__":
    unittest.main()
