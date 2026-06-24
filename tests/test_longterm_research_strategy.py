from __future__ import annotations

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from domains.longterm.research_models import ResearchEvidence
from domains.longterm.research_service_application import LongTermResearchService
from domains.longterm.research_store_infra import LongTermResearchStore, LongTermReviewJournal
from domains.longterm.taxonomy_audit import audit_longterm_universe, build_longterm_universe_snapshot, classify_listing_type
from shared.models.recommendation import RecommendationRowData


KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parents[1]


def row(
    code: str,
    name: str,
    group_key: str,
    *,
    rs_score: float = 70.0,
    gap20: float = 6.0,
    gap60: float = 12.0,
    vol_ratio: float = 1.2,
    atr: float = 3.0,
    signal_state: str = "BULLISH_CANDIDATE",
) -> RecommendationRowData:
    return RecommendationRowData(
        rank=0,
        total_score=0.0,
        signal_state=signal_state,
        code=code,
        name=name,
        group_key=group_key,
        pattern_name="LONGTERM_FIXTURE",
        pattern_score=55.0,
        rs_score=rs_score,
        quality_score=60.0,
        reason="fixture",
        gap20=gap20,
        gap60=gap60,
        vol_ratio=vol_ratio,
        atr=atr,
    )


def write_daily_cache(directory: str, code: str, start: str = "2025-05-01", days: int = 270, step: float = 0.06) -> None:
    closes = [100.0 + index * step for index in range(days)]
    write_daily_cache_from_closes(directory, code, closes, start=start)


def write_daily_cache_from_closes(directory: str, code: str, closes: list[float], start: str = "2025-05-01") -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range(start, periods=len(closes), freq="D"),
            "close": closes,
            "volume": [1_000_000] * len(closes),
            "trading_value": [12_000_000_000] * len(closes),
        }
    )
    frame.to_pickle(f"{directory}/{code}.pkl")


class LongTermResearchStrategyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 5, 24, 13, 50, tzinfo=KST)
        self.service = LongTermResearchService(now_provider=lambda: self.now)

    def test_official_sources_only_are_score_eligible(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="KRX sector index confirms semiconductor breadth improvement.",
                source_url="https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                source_tier="official",
                published_at="2026-05-20T09:00:00+09:00",
                affected_sector="semiconductor",
                affected_codes=["005930"],
                confidence=0.9,
            ),
            ResearchEvidence(
                claim="Press article says retail interest is rising.",
                source_url="https://news.example.com/theme",
                source_tier="major_news",
                published_at="2026-05-20T10:00:00+09:00",
                affected_sector="semiconductor",
                affected_codes=["000660"],
                confidence=0.7,
            ),
        ]

        board = self.service.build_board(
            rows=[
                row("005930", "Samsung Electronics", "semiconductor"),
                row("000660", "SK hynix", "semiconductor"),
            ],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        eligible = {item["source_url"]: item["score_eligible"] for item in board["evidence"]}
        self.assertTrue(eligible["https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd"])
        self.assertFalse(eligible["https://news.example.com/theme"])
        ready = {item["source_url"]: item["score_input_ready"] for item in board["evidence"]}
        self.assertTrue(ready["https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd"])
        self.assertFalse(ready["https://news.example.com/theme"])
        scored = {item["code"]: item for item in board["candidates"]}
        self.assertGreater(scored["005930"]["official_event_score"], scored["000660"]["official_event_score"])

    def test_longterm_snapshot_cache_is_allowed_for_multiple_days(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at=(self.now - timedelta(days=2)).isoformat(),
            snapshot_scanned_at=(self.now - timedelta(days=3)).isoformat(),
        )

        self.assertEqual(board["refresh_policy"]["snapshot_stale_after_hours"], 96)
        self.assertFalse(board["research_stale"])
        self.assertFalse(board["snapshot_stale"])
        self.assertEqual(board["freshness_status"], "fresh")
        self.assertFalse(board["requires_refresh_before_interpretation"])

    def test_longterm_snapshot_cache_turns_stale_after_four_day_window(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at=(self.now - timedelta(days=1)).isoformat(),
            snapshot_scanned_at=(self.now - timedelta(days=5)).isoformat(),
        )

        self.assertFalse(board["research_stale"])
        self.assertTrue(board["snapshot_stale"])
        self.assertEqual(board["freshness_status"], "snapshot_stale")
        self.assertTrue(board["requires_refresh_before_interpretation"])

    def test_issue_heat_metrics_capture_recent_repeat_and_independent_sources(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="KEPCO transformer order filed on DART.",
                source_url="https://opendart.fss.or.kr/report-1",
                source_tier="disclosure",
                published_at="2026-05-23T09:00:00+09:00",
                affected_codes=["015760"],
                affected_industries=["AI 인프라"],
                affected_sub_industries=["전력 인프라"],
                affected_themes=["ai_power_grid"],
                mapping_tier="direct_beneficiary",
                source_class="issuer_event",
                confidence=0.92,
            ),
            ResearchEvidence(
                claim="Government announces grid capex expansion.",
                source_url="https://www.fsc.go.kr/policy-grid",
                source_tier="government",
                published_at="2026-05-21T09:00:00+09:00",
                affected_industries=["AI 인프라"],
                affected_sub_industries=["전력 인프라"],
                affected_themes=["ai_power_grid"],
                mapping_tier="value_chain_beneficiary",
                source_class="official_policy",
                confidence=0.88,
            ),
            ResearchEvidence(
                claim="Major paper highlights data-center power buildout.",
                source_url="https://news.example.com/grid-theme",
                source_tier="major_news",
                published_at="2026-05-19T09:00:00+09:00",
                affected_industries=["AI 인프라"],
                affected_sub_industries=["전력 인프라"],
                affected_themes=["ai_power_grid"],
                mapping_tier="reference_only",
                source_class="sector_news",
                confidence=0.67,
            ),
            ResearchEvidence(
                claim="Old article should decay out of the current heat window.",
                source_url="https://news.example.com/old-grid",
                source_tier="major_news",
                published_at="2026-04-01T09:00:00+09:00",
                affected_industries=["AI 인프라"],
                affected_sub_industries=["전력 인프라"],
                affected_themes=["ai_power_grid"],
                mapping_tier="reference_only",
                source_class="sector_news",
                confidence=0.6,
            ),
        ]

        board = self.service.build_board(
            rows=[
                row("015760", "KEPCO", "power_grid"),
                row("000660", "SK hynix", "semiconductor"),
            ],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        candidate_by_code = {item["code"]: item for item in board["candidates"]}
        kepco = candidate_by_code["015760"]
        hynix = candidate_by_code["000660"]
        self.assertGreater(kepco["issue_heat_score"], 0.0)
        self.assertEqual(kepco["recent_issue_count_7d"], 3)
        self.assertEqual(kepco["official_issue_count_30d"], 2)
        self.assertEqual(kepco["independent_source_count_7d"], 3)
        self.assertGreater(kepco["issue_heat_score"], hynix["issue_heat_score"])
        self.assertEqual(hynix["issue_heat_score"], 0.0)
        self.assertEqual(hynix["recent_issue_count_7d"], 0)

    def test_claimed_official_tier_on_untrusted_domain_is_not_score_eligible(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="Blog claims an official policy event.",
                source_url="https://blog.example.com/fake-policy",
                source_tier="official",
                published_at="2026-05-20T09:00:00+09:00",
                affected_sector="semiconductor",
                confidence=1.0,
                score_eligible=True,
            )
        ]

        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        self.assertEqual(board["evidence"][0]["source_tier"], "other")
        self.assertFalse(board["evidence"][0]["score_eligible"])
        self.assertFalse(board["evidence"][0]["score_input_ready"])
        self.assertEqual(board["evidence"][0]["score_block_reason"], "watch_only_source")
        self.assertEqual(board["candidates"][0]["official_event_score"], 0.0)

    def test_string_false_score_eligible_does_not_become_truthy(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="KRX source explicitly marked watch-only by parser.",
                source_url="https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                source_tier="exchange",
                published_at="2026-05-20T09:00:00+09:00",
                affected_sector="semiconductor",
                confidence=1.0,
                score_eligible="false",  # type: ignore[arg-type]
            )
        ]

        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        self.assertFalse(board["evidence"][0]["score_eligible"])
        self.assertFalse(board["evidence"][0]["score_input_ready"])
        self.assertEqual(board["candidates"][0]["official_event_score"], 0.0)

    def test_news_only_theme_is_displayed_but_not_scored(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="Election-cycle theme is gaining news attention.",
                source_url="https://news.example.com/election-theme",
                source_tier="major_news",
                published_at="2026-05-22T09:00:00+09:00",
                affected_sector="policy_theme",
                affected_codes=["123456"],
                confidence=0.65,
                theme_type="news_theme",
                watch_reason="News-only policy theme",
            )
        ]

        board = self.service.build_board(
            rows=[row("123456", "Policy Theme Co", "policy_theme")],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        self.assertEqual(board["themes"][0]["theme_type"], "news_theme")
        self.assertFalse(board["themes"][0]["score_eligible"])
        self.assertEqual(board["candidates"][0]["official_event_score"], 0.0)
        self.assertIn("News-only policy theme", board["candidates"][0]["watch_reason"])

    def test_weekly_research_cache_marks_stale(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at="2026-05-15T09:00:00+09:00",
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        self.assertTrue(board["research_stale"])
        self.assertEqual(board["refresh_policy"]["research_interval_days"], 7)

    def test_evidence_diagnostics_distinguish_eligible_source_from_score_input(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[
                ResearchEvidence(
                    claim="Official source directory, but not an event yet.",
                    source_url="https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                    source_tier="exchange",
                    published_at=None,
                    affected_sector=None,
                    confidence=0.9,
                ),
                ResearchEvidence(
                    claim="Mapped dated official event.",
                    source_url="https://kind.krx.co.kr/",
                    source_tier="exchange",
                    published_at="2026-05-22T09:00:00+09:00",
                    affected_sector="semiconductor",
                    confidence=0.9,
                ),
                ResearchEvidence(
                    claim="Official dated policy page without affected mapping.",
                    source_url="https://www.fsc.go.kr/eng/pr010101",
                    source_tier="government",
                    published_at="2026-05-22T09:00:00+09:00",
                    affected_sector=None,
                    confidence=0.8,
                ),
                ResearchEvidence(
                    claim="News-only theme.",
                    source_url="https://news.example.com/theme",
                    source_tier="major_news",
                    published_at="2026-05-22T09:00:00+09:00",
                    affected_sector="semiconductor",
                    confidence=0.6,
                ),
            ],
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        self.assertEqual(board["diagnostics"]["score_eligible_evidence_count"], 3)
        self.assertEqual(board["diagnostics"]["score_input_ready_evidence_count"], 1)
        self.assertEqual(board["diagnostics"]["watch_only_evidence_count"], 1)
        self.assertEqual(board["portfolio_review"]["source_quality"]["score_eligible"], 3)
        self.assertEqual(board["portfolio_review"]["source_quality"]["score_input_ready"], 1)
        self.assertEqual(board["portfolio_review"]["source_quality"]["score_blocked"], 2)
        self.assertEqual(board["portfolio_review"]["source_quality"]["score_block_reason_counts"]["missing_published_at"], 1)
        self.assertEqual(board["portfolio_review"]["source_quality"]["score_block_reason_counts"]["missing_affected_mapping"], 1)
        self.assertEqual(board["portfolio_review"]["source_quality"]["watch_only"], 1)
        self.assertIn("score_input_not_ready", board["portfolio_review"]["warnings"])
        self.assertTrue(any("공식 출처" in item for item in board["portfolio_review"]["action_items"]))

    def test_portfolio_review_warns_when_no_score_input_evidence_exists(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        self.assertEqual(board["portfolio_review"]["source_quality"]["score_eligible"], 0)
        self.assertEqual(board["portfolio_review"]["source_quality"]["score_input_ready"], 0)
        self.assertIn("no_score_input_evidence", board["portfolio_review"]["warnings"])
        self.assertTrue(any("공식" in item for item in board["portfolio_review"]["action_items"]))

    def test_cached_legacy_verified_policy_theme_is_normalized_to_value_up_taxonomy(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            store = LongTermResearchStore(tmp_path / "longterm_research.json")
            service = LongTermResearchService(
                daily_cache_dir=tmp_path / "daily",
                taxonomy_path=ROOT / "config" / "longterm_industry_taxonomy.json",
                theme_taxonomy_path=ROOT / "config" / "longterm_theme_taxonomy.json",
                store=store,
                now_provider=lambda: self.now,
            )
            store.save(
                {
                    "schema_version": 1,
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "live_trading_approved": False,
                    "generated_at": "2026-05-24T13:00:00+09:00",
                    "research_updated_at": "2026-05-24T13:00:00+09:00",
                    "snapshot_scanned_at": "2026-05-24T09:00:00+09:00",
                    "candidates": [],
                    "sectors": [],
                    "evidence": [
                        {
                            "claim": "기업 밸류업 정책은 검증된 정책 테마이지만, 발행사 단위 공식 근거가 연결되기 전까지는 관찰 전용입니다.",
                            "source_url": "https://www.fsc.go.kr/eng/pr010101/81778",
                            "source_tier": "government",
                            "published_at": "2024-02-26T00:00:00+09:00",
                            "score_eligible": False,
                            "theme_type": "verified_policy",
                            "watch_reason": "Verified policy theme; do not connect directly to orders.",
                        }
                    ],
                    "themes": [
                        {
                            "theme_name": "기업 밸류업 정책은 검증된 정책 테마이지만, 발행사 단위 공식 근거가 연결되기 전까지는 관찰 전용입니다.",
                            "theme_type": "verified_policy",
                            "watch_only": True,
                            "score_allowed": False,
                            "reason": "Verified policy theme; do not connect directly to orders.",
                            "order_enabled": False,
                            "autotrade_eligible": False,
                        }
                    ],
                }
            )

            board = service.load_cached_board()

        self.assertIsNotNone(board)
        theme = next(item for item in board["themes"] if item["theme_id"] == "value_up_policy")
        self.assertEqual(theme["theme_name"], "기업 밸류업")
        self.assertEqual(theme["reason"], "검증된 정책 테마지만 주문과 직접 연결하지 않습니다.")
        self.assertEqual(theme["status"], "watch_only")
        self.assertEqual(board["theme_map"]["themes"][0]["theme_id"], "value_up_policy")

    def test_capture_readiness_warns_when_baseline_would_be_thin_and_unscored(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        readiness = board["capture_readiness"]
        self.assertEqual(readiness["status"], "capture_with_caution")
        self.assertEqual(readiness["label"], "\uC800\uC7A5 \uC8FC\uC758")
        self.assertEqual(readiness["tone"], "warning")
        self.assertEqual(readiness["eligible_candidate_count"], 1)
        self.assertEqual(readiness["minimum_candidate_count_for_gate"], 5)
        self.assertIn("no_score_input_evidence", readiness["warnings"])
        self.assertIn("thin_baseline_sample", readiness["warnings"])

    def test_capture_readiness_is_ready_when_fresh_board_has_benchmarks_evidence_and_enough_candidates(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "KOSPI", days=270, step=0.03)
            write_daily_cache(tmp, "KRX_SOFTWARE", days=270, step=0.04)
            rows = []
            for index in range(5):
                code = f"55{index:04d}"
                write_daily_cache(tmp, code, days=270, step=0.05 + index * 0.005)
                rows.append(row(code, f"Software {index}", "software", rs_score=68.0 - index, gap20=3.0, gap60=6.0, vol_ratio=1.2, atr=3.0))
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=rows,
                evidence_items=[
                    ResearchEvidence(
                        claim="Official software-sector evidence.",
                        source_url="https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                        source_tier="exchange",
                        published_at="2026-05-22T09:00:00+09:00",
                        affected_sector="software",
                        confidence=0.95,
                    )
                ],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        readiness = board["capture_readiness"]
        self.assertEqual(readiness["status"], "ready_now")
        self.assertEqual(readiness["label"], "\uC800\uC7A5 \uC785\uB825 \uC900\uBE44")
        self.assertEqual(readiness["tone"], "positive")
        self.assertEqual(readiness["eligible_candidate_count"], 5)
        self.assertEqual(readiness["score_input_ready_count"], 1)
        self.assertEqual(readiness["missing_benchmark_count"], 0)
        self.assertEqual(readiness["warnings"], [])
        self.assertEqual(readiness["recommended_action"], "save_baseline_now")

    def test_scan_snapshot_staleness_is_separate_from_research_staleness(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at="2026-05-24T09:00:00+09:00",
            snapshot_scanned_at="2026-05-19T09:00:00+09:00",
        )

        self.assertFalse(board["research_stale"])
        self.assertTrue(board["snapshot_stale"])
        self.assertGreater(board["snapshot_age_minutes"], 60 * 48)

    def test_fresh_scan_snapshot_is_not_marked_stale(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at="2026-05-24T09:00:00+09:00",
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        self.assertFalse(board["snapshot_stale"])
        self.assertLess(board["snapshot_age_minutes"], 60 * 8)

    def test_freshness_status_is_exposed_for_research_and_snapshot_staleness(self) -> None:
        fresh_board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at="2026-05-24T09:00:00+09:00",
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )
        self.assertEqual(fresh_board["freshness_status"], "fresh")
        self.assertFalse(fresh_board["requires_refresh_before_interpretation"])

        research_stale_board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at="2026-05-10T09:00:00+09:00",
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )
        self.assertEqual(research_stale_board["freshness_status"], "research_stale")
        self.assertTrue(research_stale_board["requires_refresh_before_interpretation"])

        snapshot_stale_board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at="2026-05-24T09:00:00+09:00",
            snapshot_scanned_at="2026-05-19T09:00:00+09:00",
        )
        self.assertEqual(snapshot_stale_board["freshness_status"], "snapshot_stale")
        self.assertTrue(snapshot_stale_board["requires_refresh_before_interpretation"])

        both_stale_board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            research_updated_at="2026-05-10T09:00:00+09:00",
            snapshot_scanned_at="2026-05-19T09:00:00+09:00",
        )
        self.assertEqual(both_stale_board["freshness_status"], "both_stale")
        self.assertTrue(both_stale_board["requires_refresh_before_interpretation"])

    def test_longterm_candidates_never_mix_with_autotrade_orders(self) -> None:
        board = self.service.build_board(
            rows=[row("005930", "Samsung Electronics", "semiconductor")],
            evidence_items=[],
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        candidate = board["candidates"][0]
        self.assertEqual(candidate["strategy_scope"], "longterm_research_only")
        self.assertFalse(candidate["order_enabled"])
        self.assertFalse(candidate["autotrade_eligible"])
        self.assertNotIn("trade_plan", candidate)

    def test_rumor_theme_is_always_order_disconnected(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="Unverified political rumor.",
                source_url="https://blog.example.com/rumor",
                source_tier="other",
                published_at="2026-05-23T09:00:00+09:00",
                affected_sector="politics",
                affected_codes=["777777"],
                confidence=0.2,
                theme_type="rumor_theme",
            )
        ]

        board = self.service.build_board(
            rows=[row("777777", "Rumor Co", "politics")],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        theme = board["themes"][0]
        self.assertEqual(theme["theme_type"], "rumor_theme")
        self.assertFalse(theme["score_eligible"])
        self.assertFalse(theme["order_enabled"])
        self.assertFalse(theme["autotrade_eligible"])

    def test_daily_cache_adds_longterm_risk_metrics_and_risk_review_bucket(self) -> None:
        with TemporaryDirectory() as tmp:
            closes = [100.0] * 120 + [170.0] * 20 + [115.0] * 120
            frame = pd.DataFrame(
                {
                    "date": pd.date_range("2025-05-01", periods=len(closes), freq="D"),
                    "close": closes,
                    "volume": [1_000_000] * len(closes),
                    "trading_value": [12_000_000_000] * len(closes),
                }
            )
            frame.to_pickle(f"{tmp}/123456.pkl")
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[row("123456", "Drawdown Co", "materials", atr=3.0, vol_ratio=1.4)],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        self.assertIsNotNone(candidate["volatility_60d_pct"])
        self.assertLess(candidate["max_drawdown_6m_pct"], -25.0)
        self.assertIn("high_drawdown_6m", candidate["risk_flags"])
        self.assertEqual(candidate["review_bucket"], "risk_review")
        self.assertFalse(candidate["order_enabled"])
        self.assertFalse(candidate["autotrade_eligible"])

    def test_daily_cache_flags_recent_rollover_after_strong_12m_trend(self) -> None:
        with TemporaryDirectory() as tmp:
            uptrend = [100.0 + index * 0.55 for index in range(198)]
            rollover = [uptrend[-1] - index * 0.75 for index in range(64)]
            closes = uptrend + rollover
            frame = pd.DataFrame(
                {
                    "date": pd.date_range("2025-05-01", periods=len(closes), freq="D"),
                    "close": closes,
                    "volume": [1_000_000] * len(closes),
                    "trading_value": [12_000_000_000] * len(closes),
                }
            )
            frame.to_pickle(f"{tmp}/654321.pkl")
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[row("654321", "Rollover Co", "internet", atr=3.0, vol_ratio=1.4)],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        self.assertGreater(candidate["return_12m_pct"], 20.0)
        self.assertLess(candidate["return_3m_pct"], 0.0)
        self.assertIn("trend_rollover_3m", candidate["risk_flags"])
        self.assertEqual(candidate["review_bucket"], "risk_review")

    def test_missing_daily_cache_is_a_data_check_not_a_trade_signal(self) -> None:
        board = self.service.build_board(
            rows=[row("999999", "Missing Daily Co", "software")],
            evidence_items=[],
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        candidate = board["candidates"][0]
        self.assertEqual(candidate["review_bucket"], "data_check")
        self.assertIn("daily_cache_missing", candidate["risk_flags"])
        self.assertTrue(candidate["score_blocked"])
        self.assertFalse(candidate["rank_eligible"])
        self.assertEqual(candidate["score_block_reason"], "data_readiness_block")
        self.assertIn("daily_cache_missing", candidate["score_entry_blockers"])
        self.assertLessEqual(candidate["longterm_score"], 39.9)
        self.assertFalse(candidate["order_enabled"])
        self.assertFalse(candidate["autotrade_eligible"])

    def test_data_check_candidates_are_ranked_below_ready_candidates(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "111111", days=270, step=0.02)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[
                    row("111111", "Ready Slow Co", "software", rs_score=48.0, gap20=1.0, gap60=2.0),
                    row("999999", "Missing Hot Co", "software", rs_score=99.0, gap20=40.0, gap60=80.0),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        by_code = {candidate["code"]: candidate for candidate in board["candidates"]}
        self.assertTrue(by_code["111111"]["rank_eligible"])
        self.assertFalse(by_code["999999"]["rank_eligible"])
        self.assertEqual(by_code["111111"]["rank"], 1)
        self.assertEqual(by_code["999999"]["review_bucket"], "data_check")
        self.assertLessEqual(by_code["999999"]["longterm_score"], 39.9)

    def test_clean_watch_candidates_rank_ahead_of_higher_score_risk_review_candidates(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "111111", days=270, step=0.02)
            write_daily_cache(tmp, "222222", days=270, step=0.25)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[
                    row("111111", "Clean Watch Co", "software", rs_score=50.0, gap20=1.0, gap60=2.0, vol_ratio=1.1, atr=3.0),
                    row("222222", "Hot Risk Co", "software", rs_score=99.0, gap20=40.0, gap60=80.0, vol_ratio=0.5, atr=3.0),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        by_code = {candidate["code"]: candidate for candidate in board["candidates"]}
        self.assertEqual(by_code["111111"]["review_bucket"], "watch_review")
        self.assertEqual(by_code["222222"]["review_bucket"], "risk_review")
        self.assertGreater(by_code["222222"]["longterm_score"], by_code["111111"]["longterm_score"])
        self.assertLess(by_code["111111"]["rank"], by_code["222222"]["rank"])
        self.assertEqual(board["candidate_ordering"]["basis"], "review_bucket_priority_then_score_state_then_score")
        self.assertEqual(
            board["candidate_ordering"]["priority"],
            ["core_review", "watch_review", "risk_review", "low_priority", "data_check"],
        )
        self.assertEqual(
            board["candidate_ordering"]["score_state_priority"],
            ["score_input_ready", "official_but_not_ready", "watch_only", "data_check"],
        )

    def test_score_input_ready_candidate_ranks_ahead_of_higher_score_watch_only_in_same_bucket(self) -> None:
        candidates = [
            {
                "code": "111111",
                "rank_eligible": True,
                "review_bucket": "watch_review",
                "score_state": "score_input_ready",
                "longterm_score": 60.0,
            },
            {
                "code": "222222",
                "rank_eligible": True,
                "review_bucket": "watch_review",
                "score_state": "watch_only",
                "longterm_score": 69.0,
            },
        ]

        self.service._rerank_candidates(candidates)

        self.assertEqual(candidates[0]["code"], "111111")
        self.assertEqual(candidates[0]["rank"], 1)
        self.assertEqual(candidates[1]["rank"], 2)

    def test_confirmed_cycle_recovery_is_prioritized_over_extended_momentum(self) -> None:
        with TemporaryDirectory() as tmp:
            turnaround_closes = [130.0 - index * 0.18 for index in range(150)]
            turnaround_closes += [turnaround_closes[-1] + index * 0.34 for index in range(120)]
            extended_closes = [80.0 + index * 0.42 for index in range(270)]
            write_daily_cache_from_closes(tmp, "111111", turnaround_closes)
            write_daily_cache_from_closes(tmp, "222222", extended_closes)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[
                    row("111111", "Early Turn Co", "machinery", rs_score=64.0, gap20=6.0, gap60=10.0),
                    row("222222", "Already Hot Co", "semiconductor", rs_score=86.0, gap20=25.0, gap60=45.0),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        by_code = {candidate["code"]: candidate for candidate in board["candidates"]}
        self.assertEqual(by_code["111111"]["cycle_phase"], "confirmed_recovery")
        self.assertEqual(by_code["222222"]["cycle_phase"], "extended_momentum")
        self.assertGreater(by_code["111111"]["industry_turnaround_score"], by_code["222222"]["industry_turnaround_score"])
        self.assertGreater(by_code["111111"]["stock_recovery_score"], by_code["222222"]["stock_recovery_score"])
        self.assertIn("extended_momentum_chase_risk", by_code["222222"]["risk_flags"])
        self.assertEqual(board["score_policy"]["primary_strategy"], "industry_cycle_turnaround")

    def test_cycle_phase_separates_bottom_turn_from_confirmed_recovery(self) -> None:
        early = LongTermResearchService._cycle_phase(
            return_3m=0.4,
            return_6m=-2.9,
            return_12m=-7.2,
            return_1m=1.8,
            return_5d=0.7,
        )
        earlier_probe = LongTermResearchService._cycle_phase(
            return_3m=-1.2,
            return_6m=-8.0,
            return_12m=-18.0,
            return_1m=2.4,
            return_5d=0.9,
        )
        recovery = LongTermResearchService._cycle_phase(
            return_3m=6.8,
            return_6m=4.1,
            return_12m=-1.2,
            return_1m=1.4,
            return_5d=0.3,
        )

        self.assertEqual(early, "early_turn")
        self.assertEqual(earlier_probe, "early_turn")
        self.assertEqual(recovery, "confirmed_recovery")

    def test_industry_trend_phase_matches_public_tab_conditions(self) -> None:
        early = LongTermResearchService._industry_trend_phase(
            return_3m=0.4,
            return_6m=-2.9,
            return_12m=-7.2,
            return_1m=0.1,
            return_5d=0.8,
            persistence_score=1,
            industry_turnaround_score=41.6,
            leader_ratio=27.0,
            leader_count=111,
        )
        weak_short_bounce = LongTermResearchService._industry_trend_phase(
            return_3m=-1.2,
            return_6m=-8.0,
            return_12m=-18.0,
            return_1m=2.4,
            return_5d=0.9,
            persistence_score=0,
            industry_turnaround_score=18.0,
            leader_ratio=4.0,
            leader_count=1,
        )
        recovery = LongTermResearchService._industry_trend_phase(
            return_3m=6.8,
            return_6m=4.1,
            return_12m=-1.2,
            return_1m=1.4,
            return_5d=0.3,
            persistence_score=2,
            industry_turnaround_score=54.0,
            leader_ratio=26.0,
            leader_count=31,
        )
        uptrend = LongTermResearchService._industry_trend_phase(
            return_3m=10.3,
            return_6m=20.3,
            return_12m=10.6,
            return_1m=-4.1,
            return_5d=-3.8,
            persistence_score=2,
            industry_turnaround_score=74.6,
            leader_ratio=26.2,
            leader_count=16,
        )

        self.assertEqual(early, "early_turn")
        self.assertEqual(weak_short_bounce, "laggard")
        self.assertEqual(recovery, "confirmed_recovery")
        self.assertEqual(uptrend, "extended_momentum")

    def test_missing_industry_classification_is_data_check(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "333333")
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[row("333333", "No Sector Co", "")],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        self.assertEqual(candidate["sector"], "UNSET")
        self.assertFalse(candidate["classification"]["is_classified"])
        self.assertIn("industry_classification_missing", candidate["risk_flags"])
        self.assertEqual(candidate["review_bucket"], "data_check")
        self.assertIn("classification_coverage_low", board["portfolio_review"]["warnings"])

    def test_manual_taxonomy_override_supplies_sector_when_kiwoom_group_is_missing(self) -> None:
        with TemporaryDirectory() as tmp:
            taxonomy_path = f"{tmp}/taxonomy.json"
            with open(taxonomy_path, "w", encoding="utf-8") as f:
                f.write(
                    '{"code_overrides":{"444444":{"sector":"power_grid","industry_group":"infrastructure","source":"manual_review","confidence":0.96}}}'
                )
            write_daily_cache(tmp, "444444")
            service = LongTermResearchService(daily_cache_dir=tmp, taxonomy_path=taxonomy_path, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[row("444444", "Manual Sector Co", "")],
                evidence_items=[
                    ResearchEvidence(
                        claim="Official policy maps to power-grid infrastructure.",
                        source_url="https://www.fsc.go.kr/eng/pr010101/81778",
                        source_tier="government",
                        published_at="2026-05-20T09:00:00+09:00",
                        affected_sector="power_grid",
                        confidence=0.8,
                    )
                ],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        self.assertEqual(candidate["sector"], "power_grid")
        self.assertEqual(candidate["classification"]["source"], "manual_review")
        self.assertGreater(candidate["classification_quality_score"], 90.0)
        self.assertGreater(candidate["official_event_score"], 0.0)

    def test_industry_keyword_override_corrects_bad_group_key(self) -> None:
        with TemporaryDirectory() as tmp:
            taxonomy_path = f"{tmp}/taxonomy.json"
            with open(taxonomy_path, "w", encoding="utf-8") as f:
                f.write(
                    '{"industry_keyword_overrides":{"자동차":{"sector":"auto","industry_group":"mobility","source":"industry_keyword","confidence":0.91}},"sector_aliases":{"shipbuilding":{"sector":"shipbuilding"}}}'
                )
            write_daily_cache(tmp, "000270")
            bad_row = row("000270", "Kia", "shipbuilding")
            setattr(bad_row, "industry", "자동차용 엔진 및 자동차 제조업")
            service = LongTermResearchService(daily_cache_dir=tmp, taxonomy_path=taxonomy_path, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[bad_row],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        self.assertEqual(candidate["sector"], "auto")
        self.assertEqual(candidate["classification"]["raw_sector"], "shipbuilding")
        self.assertEqual(candidate["classification"]["source"], "industry_keyword")
        self.assertGreater(candidate["classification_quality_score"], 90.0)

    def test_universe_audit_filters_products_before_expanding_to_3000(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "000020", days=270)
            write_daily_cache(tmp, "000040", days=130)
            write_daily_cache(tmp, "333333", days=270)
            current = {
                "items": [
                    {"code": "000020", "name": "동화약품", "group_key": "pharma", "sub_industry": None},
                    {"code": "000040", "name": "KR모터스", "group_key": "unknown_group", "sub_industry": None},
                    {"code": "000270", "name": "기아", "group_key": "shipbuilding", "industry": "자동차용 엔진 및 자동차 제조업", "sub_industry": None},
                ]
            }
            all_stocks = [
                {"code": "000020", "name": "동화약품"},
                {"code": "000040", "name": "KR모터스"},
                {"code": "0000D0", "name": "TIGER 엔비디아미국채커버드콜밸런스(합성)"},
                {"code": "000087", "name": "하이트진로2우B"},
                {"code": "123450", "name": "테스트스팩"},
                {"code": "333333", "name": "신규보통주"},
                {"code": "444444", "name": "미준비보통주"},
            ]
            report = audit_longterm_universe(
                current_universe=current,
                all_stocks=all_stocks,
                taxonomy={
                    "sector_aliases": {"pharma": {"sector": "pharma"}, "shipbuilding": {"sector": "shipbuilding"}},
                    "industry_keyword_overrides": {"자동차": {"sector": "auto"}},
                },
                daily_cache_dir=tmp,
            )

        self.assertEqual(report["universe_policy"], "do_not_blindly_expand_to_3000")
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["current_universe"]["sub_industry_null_count"], 3)
        self.assertEqual(report["current_universe"]["missing_group_keys"], {"unknown_group": 1})
        self.assertEqual(report["current_universe"]["industry_keyword_override_count"], 1)
        self.assertEqual(report["current_universe"]["sample_industry_keyword_corrections"][0]["corrected_sector"], "auto")
        self.assertEqual(report["all_stocks"]["listing_type_counts"]["exchange_traded_product"], 1)
        self.assertEqual(report["all_stocks"]["listing_type_counts"]["preferred_stock"], 1)
        self.assertEqual(report["all_stocks"]["listing_type_counts"]["spac"], 1)
        self.assertEqual(report["expansion_review"]["additional_common_equity_candidates"], 2)
        self.assertEqual(report["expansion_review"]["sample_candidates"][0]["code"], "333333")
        self.assertEqual(report["current_universe"]["daily_cache_readiness"]["ready_count"], 1)
        self.assertEqual(report["current_universe"]["daily_cache_readiness"]["short_history_count"], 1)
        self.assertEqual(report["current_universe"]["daily_cache_readiness"]["missing_count"], 1)
        self.assertEqual(report["current_universe"]["daily_cache_readiness"]["reason_counts"]["insufficient_12m_history"], 1)
        self.assertEqual(report["expansion_review"]["daily_cache_readiness"]["ready_count"], 1)
        self.assertEqual(report["expansion_review"]["daily_cache_backfill_plan"]["pending_count"], 1)
        self.assertEqual(report["expansion_review"]["daily_cache_backfill_plan"]["next_batch_sample"][0]["code"], "444444")
        self.assertFalse(report["expansion_review"]["daily_cache_backfill_plan"]["next_batch_sample"][0]["taxonomy_ready"])
        self.assertIn("taxonomy_missing", report["expansion_review"]["daily_cache_backfill_plan"]["next_batch_sample"][0]["score_entry_blockers"])
        self.assertEqual(
            report["expansion_review"]["daily_cache_backfill_plan"]["next_batch_sample"][0]["readiness_status"],
            "taxonomy_review_required_before_daily_cache",
        )
        self.assertFalse(report["expansion_review"]["daily_cache_backfill_plan"]["order_enabled"])
        self.assertTrue(report["expansion_review"]["daily_cache_backfill_plan"]["score_blocked_until_ready"])

    def test_universe_audit_code_override_does_not_count_as_missing_group(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "777777", days=270)
            report = audit_longterm_universe(
                current_universe={
                    "items": [
                        {"code": "777777", "name": "Override Co", "group_key": "unknown_group", "sub_industry": None},
                    ]
                },
                all_stocks=[],
                taxonomy={"sector_aliases": {}, "code_overrides": {"777777": {"sector": "software"}}},
                daily_cache_dir=tmp,
            )

        self.assertEqual(report["current_universe"]["taxonomy_alias_coverage_pct"], 100.0)
        self.assertEqual(report["current_universe"]["missing_group_keys"], {})

    def test_universe_audit_infers_expansion_group_from_code_and_name_when_all_stocks_is_sparse(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "000270", days=270)
            report = audit_longterm_universe(
                current_universe={"items": []},
                all_stocks=[{"code": "000270", "name": "기아"}],
                taxonomy={"sector_aliases": {"auto": {"sector": "auto"}}},
                daily_cache_dir=tmp,
            )

        self.assertEqual(report["expansion_review"]["additional_common_equity_candidates"], 1)
        self.assertEqual(report["phase_target_1500"]["ready_now_count"], 1)
        self.assertEqual(report["phase_target_1500"]["blocked_taxonomy_count"], 0)
        self.assertEqual(report["phase_target_1500"]["ready_now_batch_count"], 1)
        self.assertEqual(report["phase_target_1500"]["recommended_batch_key"], "ready_now")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["code"], "000270")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["group_key"], "auto")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_method"], "name_code_heuristic")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_source"], "universe_kr_template")
        self.assertTrue(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_review_required"])
        self.assertTrue(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_ready"])

    def test_universe_audit_uses_cached_kind_metadata_for_sparse_expansion_rows(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "038110", days=270)
            report = audit_longterm_universe(
                current_universe={"items": []},
                all_stocks=[{"code": "038110", "name": "에코플라스틱"}],
                taxonomy={"sector_aliases": {"auto": {"sector": "auto"}}},
                daily_cache_dir=tmp,
                kind_meta_by_code={
                    "038110": {
                        "group_key": "auto",
                        "industry": "자동차 신품 부품 제조업",
                        "sub_industry": None,
                        "market": "KOSDAQ",
                    }
                },
            )

        self.assertEqual(report["expansion_review"]["additional_common_equity_candidates"], 1)
        self.assertEqual(report["phase_target_1500"]["ready_now_count"], 1)
        self.assertEqual(report["phase_target_1500"]["blocked_taxonomy_count"], 0)
        self.assertEqual(report["phase_target_1500"]["ready_now_batch_count"], 1)
        self.assertEqual(report["phase_target_1500"]["recommended_batch_key"], "ready_now")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["code"], "038110")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["group_key"], "auto")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["industry"], "자동차 신품 부품 제조업")
        self.assertTrue(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_ready"])
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_method"], "kind_corp_bridge")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_source"], "kind_corp_list")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_source_tier"], "exchange")
        self.assertTrue(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_review_required"])

    def test_universe_audit_uses_kind_industry_keyword_bridge_when_kind_group_is_other(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "056360", days=270)
            report = audit_longterm_universe(
                current_universe={"items": []},
                all_stocks=[{"code": "056360", "name": "코위버"}],
                taxonomy={
                    "sector_aliases": {"broadcast_equipment": {"sector": "broadcast_equipment"}},
                    "industry_keyword_overrides": {
                        "통신 및 방송 장비 제조업": {
                            "sector": "broadcast_equipment",
                            "confidence": 0.86,
                        }
                    },
                },
                daily_cache_dir=tmp,
                kind_meta_by_code={
                    "056360": {
                        "group_key": "other",
                        "industry": "통신 및 방송 장비 제조업",
                        "sub_industry": None,
                        "market": "KOSDAQ",
                        "meta_source": "kind_corp_list",
                        "source_tier": "exchange",
                        "meta_source_url": "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13",
                    }
                },
            )

        self.assertEqual(report["phase_target_1500"]["ready_now_count"], 1)
        self.assertEqual(report["phase_target_1500"]["blocked_taxonomy_count"], 0)
        self.assertEqual(report["phase_target_1500"]["recommended_batch_key"], "ready_now")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["code"], "056360")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["group_key"], "broadcast_equipment")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["industry"], "통신 및 방송 장비 제조업")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_method"], "kind_industry_keyword_bridge")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_source"], "통신 및 방송 장비 제조업")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_source_tier"], "exchange")
        self.assertTrue(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_review_required"])

    def test_universe_audit_uses_kind_product_keyword_bridge_when_product_is_more_specific_than_industry(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "083550", days=270)
            report = audit_longterm_universe(
                current_universe={"items": []},
                all_stocks=[{"code": "083550", "name": "케이엠"}],
                taxonomy={
                    "sector_aliases": {"semicon_material": {"sector": "semicon_material"}},
                    "industry_keyword_overrides": {
                        "클린룸": {
                            "sector": "semicon_material",
                            "confidence": 0.76,
                        }
                    },
                },
                daily_cache_dir=tmp,
                kind_meta_by_code={
                    "083550": {
                        "group_key": "other",
                        "industry": "기타 섬유제품 제조업",
                        "products": "클린룸용Wiper",
                        "sub_industry": None,
                        "market": "KOSDAQ",
                        "meta_source": "kind_corp_list",
                        "source_tier": "exchange",
                        "meta_source_url": "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13",
                    }
                },
            )

        self.assertEqual(report["phase_target_1500"]["ready_now_count"], 1)
        self.assertEqual(report["phase_target_1500"]["blocked_taxonomy_count"], 0)
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["code"], "083550")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["group_key"], "semicon_material")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_method"], "kind_industry_keyword_bridge")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_source"], "클린룸")
        self.assertEqual(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_source_tier"], "exchange")
        self.assertTrue(report["phase_target_1500"]["ready_now_sample"][0]["taxonomy_resolution_review_required"])

    def test_universe_audit_applies_code_override_to_sparse_expansion_row(self) -> None:
        with TemporaryDirectory() as tmp:
            report = audit_longterm_universe(
                current_universe={"items": []},
                all_stocks=[{"code": "139050", "name": "BF랩스"}],
                taxonomy={
                    "sector_aliases": {"software": {"sector": "software"}},
                    "code_overrides": {
                        "139050": {
                            "sector": "software",
                            "source": "manual_code_override",
                            "confidence": 0.84,
                            "reason": "official_dart_business_describes_its_solution_system_maintenance_and_hosting_domain_services",
                        }
                    },
                },
                daily_cache_dir=tmp,
            )

        self.assertEqual(report["phase_target_1500"]["blocked_taxonomy_count"], 0)
        self.assertEqual(report["phase_target_1500"]["blocked_daily_cache_count"], 1)
        self.assertEqual(report["phase_target_1500"]["recommended_batch_key"], "daily_cache_prep")
        self.assertEqual(report["phase_target_1500"]["daily_cache_prep_sample"][0]["code"], "139050")
        self.assertEqual(report["phase_target_1500"]["daily_cache_prep_sample"][0]["group_key"], "software")
        self.assertTrue(report["phase_target_1500"]["daily_cache_prep_sample"][0]["taxonomy_ready"])
        self.assertEqual(report["phase_target_1500"]["daily_cache_prep_sample"][0]["taxonomy_resolution_method"], "manual_code_override")
        self.assertEqual(
            report["phase_target_1500"]["daily_cache_prep_sample"][0]["taxonomy_resolution_source"],
            "official_dart_business_describes_its_solution_system_maintenance_and_hosting_domain_services",
        )
        self.assertEqual(report["phase_target_1500"]["daily_cache_prep_sample"][0]["taxonomy_resolution_source_tier"], "internal")
        self.assertTrue(report["phase_target_1500"]["daily_cache_prep_sample"][0]["taxonomy_resolution_review_required"])

    def test_universe_audit_summarizes_daily_cache_block_reasons_for_phase_1500(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "000270", days=120)
            report = audit_longterm_universe(
                current_universe={"items": []},
                all_stocks=[
                    {"code": "000270", "name": "기아"},
                    {"code": "038110", "name": "에코플라스틱"},
                ],
                taxonomy={"sector_aliases": {"auto": {"sector": "auto"}}},
                daily_cache_dir=tmp,
                kind_meta_by_code={
                    "038110": {
                        "group_key": "auto",
                        "industry": "자동차 신품 부품 제조업",
                        "sub_industry": None,
                        "market": "KOSDAQ",
                        "meta_source": "kind_corp_list",
                        "source_tier": "exchange",
                    }
                },
            )

        self.assertEqual(report["phase_target_1500"]["blocked_taxonomy_count"], 0)
        self.assertEqual(report["phase_target_1500"]["blocked_daily_cache_count"], 2)
        self.assertEqual(
            report["phase_target_1500"]["daily_cache_block_reason_counts"],
            {"daily_cache_missing": 1, "insufficient_12m_history": 1},
        )
        self.assertIn(
            report["phase_target_1500"]["dominant_daily_cache_block_reason"],
            {"daily_cache_missing", "insufficient_12m_history"},
        )
        self.assertEqual(report["phase_target_1500"]["dominant_daily_cache_block_reason_count"], 1)

    def test_universe_audit_groups_daily_cache_priority_lanes_for_phase_1500(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "100001", days=120)
            report = audit_longterm_universe(
                current_universe={"items": []},
                all_stocks=[
                    {"code": "100001", "name": "CarOne"},
                    {"code": "100002", "name": "CarTwo"},
                    {"code": "200001", "name": "ChipOne"},
                ],
                taxonomy={"sector_aliases": {"auto": {"sector": "auto"}, "semicon": {"sector": "semicon"}}},
                daily_cache_dir=tmp,
                kind_meta_by_code={
                    "100001": {
                        "group_key": "auto",
                        "industry": "Auto Components",
                        "sub_industry": "EV Components",
                        "market": "KOSDAQ",
                        "meta_source": "kind_corp_list",
                        "source_tier": "exchange",
                    },
                    "100002": {
                        "group_key": "auto",
                        "industry": "Auto Components",
                        "sub_industry": "EV Components",
                        "market": "KOSDAQ",
                        "meta_source": "kind_corp_list",
                        "source_tier": "exchange",
                    },
                    "200001": {
                        "group_key": "semicon",
                        "industry": "Semiconductor Materials",
                        "sub_industry": "Wafer Materials",
                        "market": "KOSDAQ",
                        "meta_source": "kind_corp_list",
                        "source_tier": "exchange",
                    },
                },
            )

        lanes = report["phase_target_1500"]["daily_cache_priority_lanes"]
        self.assertGreaterEqual(len(lanes), 2)
        self.assertEqual(lanes[0]["lane_type"], "sub_industry")
        self.assertEqual(lanes[0]["lane_label"], "EV Components")
        self.assertEqual(lanes[0]["count"], 2)
        self.assertEqual(lanes[0]["review_required_count"], 2)
        self.assertEqual(lanes[0]["dominant_bridge_method"], "kind_corp_bridge")
        self.assertIn(lanes[0]["dominant_reason"], {"daily_cache_missing", "insufficient_12m_history"})
        self.assertEqual(set(lanes[0]["sample_codes"]), {"100001", "100002"})
        self.assertEqual(lanes[0]["batch_key"], "daily_cache_prep")
        self.assertEqual(lanes[0]["batch_row_count"], 2)
        self.assertEqual(lanes[0]["remaining_after_batch_count"], 0)
        self.assertEqual({row["code"] for row in lanes[0]["batch_rows"]}, {"100001", "100002"})
        self.assertEqual(lanes[1]["lane_label"], "Wafer Materials")
        self.assertEqual(lanes[1]["count"], 1)

    def test_build_longterm_universe_snapshot_keeps_current_rows_and_adds_common_equity_expansion_only(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "333333", days=270)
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
                        }
                    ]
                },
                all_stocks=[
                    {"code": "000020", "name": "동화약품"},
                    {"code": "333333", "name": "에코플라스틱"},
                    {"code": "0000D0", "name": "KODEX 자동차"},
                ],
                taxonomy={
                    "sector_aliases": {
                        "pharma": {"sector": "pharma"},
                        "auto": {"sector": "auto"},
                    }
                },
                daily_cache_dir=tmp,
                max_items=2,
                generated_at="2026-06-03T09:00:00+09:00",
                kind_meta_by_code={
                    "333333": {
                        "group_key": "auto",
                        "industry": "자동차 부품",
                        "sub_industry": "EV Components",
                        "market": "KOSDAQ",
                        "meta_source": "kind_corp_list",
                        "source_tier": "exchange",
                    }
                },
            )

        self.assertEqual(payload["strategy_scope"], "longterm_research_only")
        self.assertEqual(payload["item_count"], 2)
        self.assertEqual([item["code"] for item in payload["items"]], ["000020", "333333"])
        self.assertEqual(payload["items"][0]["universe_source"], "current_universe")
        self.assertEqual(payload["items"][1]["universe_source"], "all_stocks_expansion")
        self.assertTrue(payload["items"][1]["daily_cache_ready"])
        self.assertEqual(payload["items"][1]["daily_cache_status"], "ready")
        self.assertEqual(payload["items"][1]["group_key"], "auto")

    def test_build_longterm_universe_snapshot_marks_auto_expanded_current_group_as_review_required(self) -> None:
        payload = build_longterm_universe_snapshot(
            current_universe={
                "items": [
                    {
                        "code": "333333",
                        "name": "에코플라스틱",
                        "group_key": "auto",
                        "industry": "자동차",
                    }
                ]
            },
            all_stocks=[],
            taxonomy={"sector_aliases": {"auto": {"sector": "auto"}}},
            max_items=1,
            generated_at="2026-06-03T09:00:00+09:00",
        )

        self.assertEqual(payload["items"][0]["taxonomy_resolution_method"], "current_universe_group_key")
        self.assertTrue(payload["items"][0]["taxonomy_resolution_review_required"])

    def test_listing_type_heuristics_separate_common_equity_from_products(self) -> None:
        self.assertEqual(classify_listing_type("005930", "삼성전자"), "common_equity")
        self.assertEqual(classify_listing_type("0000D0", "KODEX 테스트"), "exchange_traded_product")
        self.assertEqual(classify_listing_type("069660", "KIWOOM 200"), "exchange_traded_product")
        self.assertEqual(classify_listing_type("434960", "DAISHIN343 K200"), "exchange_traded_product")
        self.assertEqual(classify_listing_type("440910", "WON 미국우주항공방산"), "exchange_traded_product")
        self.assertEqual(classify_listing_type("466810", "BNK 2차전지양극재"), "exchange_traded_product")
        self.assertEqual(classify_listing_type("000087", "하이트진로2우B"), "preferred_stock")
        self.assertEqual(classify_listing_type("123450", "테스트스팩"), "spac")

    def test_daily_backfill_export_writes_read_only_first_batch(self) -> None:
        script_path = ROOT / "scripts" / "export_longterm_daily_backfill_batch.py"
        spec = spec_from_file_location("export_longterm_daily_backfill_batch_test", script_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader if spec else None)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]

        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            daily_dir = tmp_path / "daily"
            daily_dir.mkdir()
            write_daily_cache(str(daily_dir), "333333", days=270)
            universe_path = tmp_path / "universe.json"
            all_stocks_path = tmp_path / "all_stocks.json"
            taxonomy_path = tmp_path / "taxonomy.json"
            json_output = tmp_path / "batch.json"
            csv_output = tmp_path / "batch.csv"
            taxonomy_review_output = tmp_path / "taxonomy_review.csv"
            manual_path = tmp_path / "manual_universe.json"
            dropped_path = tmp_path / "dropped_universe.json"
            universe_path.write_text('{"items":[{"code":"000020","name":"동화약품","group_key":"pharma"}]}', encoding="utf-8")
            all_stocks_path.write_text(
                json.dumps(
                    [
                        {"code": "000020", "name": "동화약품"},
                        {"code": "333333", "name": "준비보통주"},
                        {"code": "444444", "name": "미준비보통주"},
                        {"code": "555555", "name": "미준비보통주2"},
                        {"code": "666666", "name": "분류필요보통주"},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            taxonomy_path.write_text('{"sector_aliases":{"pharma":{"sector":"pharma"},"software":{"sector":"software"}}}', encoding="utf-8")
            manual_path.write_text("[]", encoding="utf-8")
            dropped_path.write_text(
                json.dumps(
                    [
                        {
                            "code": "444444",
                            "name": "미준비보통주",
                            "group_key": "software",
                            "industry": "소프트웨어",
                            "sub_industry": None,
                            "market": "코스닥",
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = module.main(
                    [
                        "--universe",
                        str(universe_path),
                        "--all-stocks",
                        str(all_stocks_path),
                        "--taxonomy",
                        str(taxonomy_path),
                        "--daily-cache-dir",
                        str(daily_dir),
                        "--batch-size",
                        "2",
                        "--json-output",
                        str(json_output),
                        "--csv-output",
                        str(csv_output),
                        "--taxonomy-review-output",
                        str(taxonomy_review_output),
                        "--manual-universe",
                        str(manual_path),
                        "--dropped-universe",
                        str(dropped_path),
                        "--allow-outside-output",
                        "--allow-external-daily-cache",
                    ]
                )

            payload = json.loads(json_output.read_text(encoding="utf-8"))
            csv_text = csv_output.read_text(encoding="utf-8-sig")
            taxonomy_review_text = taxonomy_review_output.read_text(encoding="utf-8-sig")

        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["audit_schema_version"], 1)
        self.assertFalse(payload["order_enabled"])
        self.assertFalse(payload["autotrade_eligible"])
        self.assertFalse(payload["kind_enrichment_enabled"])
        self.assertTrue(payload["score_blocked_until_ready"])
        self.assertEqual(payload["pending_count"], 3)
        self.assertEqual(payload["batch_number"], 1)
        self.assertEqual(payload["exported_count"], 2)
        self.assertEqual(payload["start_index"], 0)
        self.assertEqual(payload["end_index"], 2)
        self.assertFalse(payload["has_previous_batch"])
        self.assertTrue(payload["has_next_batch"])
        self.assertEqual(payload["taxonomy_ready_count"], 1)
        self.assertEqual(payload["taxonomy_missing_count"], 1)
        self.assertEqual(payload["operator_next_step"], "prepare_daily_cache_for_taxonomy_ready_rows_and_review_blocked_taxonomy_rows")
        self.assertEqual(payload["blocker_counts"], {"daily_cache_missing": 2, "taxonomy_missing": 1})
        self.assertEqual(
            payload["next_action_counts"],
            {"prepare_daily_cache": 1, "review_taxonomy_then_prepare_daily_cache": 1},
        )
        self.assertEqual(
            payload["readiness_status_counts"],
            {"taxonomy_mapped_pending_daily_cache": 1, "taxonomy_review_required_before_daily_cache": 1},
        )
        self.assertEqual(payload["rows"][0]["code"], "444444")
        self.assertEqual(payload["rows"][0]["group_key"], "software")
        self.assertTrue(payload["rows"][0]["taxonomy_ready"])
        self.assertEqual(payload["rows"][0]["readiness_status"], "taxonomy_mapped_pending_daily_cache")
        self.assertEqual(payload["rows"][0]["next_action"], "prepare_daily_cache")
        self.assertEqual(payload["rows"][0]["meta_source"], "dropped_universe")
        self.assertEqual(payload["rows"][1]["readiness_status"], "taxonomy_review_required_before_daily_cache")
        self.assertEqual(payload["rows"][1]["next_action"], "review_taxonomy_then_prepare_daily_cache")
        self.assertIn("444444", csv_text)
        self.assertIn("software", csv_text)
        self.assertIn("taxonomy_mapped_pending_daily_cache", csv_text)
        self.assertIn("review_taxonomy_then_prepare_daily_cache", csv_text)
        self.assertNotIn("444444", taxonomy_review_text)
        self.assertIn("555555", taxonomy_review_text)
        self.assertIn("needs_official_source", taxonomy_review_text)

    def test_daily_backfill_export_can_select_later_200_name_batch(self) -> None:
        script_path = ROOT / "scripts" / "export_longterm_daily_backfill_batch.py"
        spec = spec_from_file_location("export_longterm_daily_backfill_batch_second_batch_test", script_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader if spec else None)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]

        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            daily_dir = tmp_path / "daily"
            daily_dir.mkdir()
            write_daily_cache(str(daily_dir), "333333", days=270)
            universe_path = tmp_path / "universe.json"
            all_stocks_path = tmp_path / "all_stocks.json"
            taxonomy_path = tmp_path / "taxonomy.json"
            json_output = tmp_path / "batch_02.json"
            csv_output = tmp_path / "batch_02.csv"
            taxonomy_review_output = tmp_path / "taxonomy_review_02.csv"
            manual_path = tmp_path / "manual_universe.json"
            dropped_path = tmp_path / "dropped_universe.json"
            universe_path.write_text('{"items":[{"code":"000020","name":"동화약품","group_key":"pharma"}]}', encoding="utf-8")
            all_stocks_path.write_text(
                json.dumps(
                    [
                        {"code": "000020", "name": "동화약품"},
                        {"code": "333333", "name": "준비완료주"},
                        {"code": "444444", "name": "미준비보통주"},
                        {"code": "555555", "name": "미준비보통주2"},
                        {"code": "666666", "name": "분류필요보통주"},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            taxonomy_path.write_text('{"sector_aliases":{"pharma":{"sector":"pharma"},"software":{"sector":"software"}}}', encoding="utf-8")
            manual_path.write_text("[]", encoding="utf-8")
            dropped_path.write_text(
                json.dumps(
                    [
                        {
                            "code": "444444",
                            "name": "미준비보통주",
                            "group_key": "software",
                            "industry": "소프트웨어",
                            "sub_industry": None,
                            "market": "코스닥",
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = module.main(
                    [
                        "--universe",
                        str(universe_path),
                        "--all-stocks",
                        str(all_stocks_path),
                        "--taxonomy",
                        str(taxonomy_path),
                        "--daily-cache-dir",
                        str(daily_dir),
                        "--batch-size",
                        "2",
                        "--batch-number",
                        "2",
                        "--json-output",
                        str(json_output),
                        "--csv-output",
                        str(csv_output),
                        "--taxonomy-review-output",
                        str(taxonomy_review_output),
                        "--manual-universe",
                        str(manual_path),
                        "--dropped-universe",
                        str(dropped_path),
                        "--allow-outside-output",
                        "--allow-external-daily-cache",
                    ]
                )

            payload = json.loads(json_output.read_text(encoding="utf-8"))
            csv_text = csv_output.read_text(encoding="utf-8-sig")
            taxonomy_review_text = taxonomy_review_output.read_text(encoding="utf-8-sig")

        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["batch_number"], 2)
        self.assertEqual(payload["batch_count"], 2)
        self.assertEqual(payload["exported_count"], 1)
        self.assertEqual(payload["start_index"], 2)
        self.assertEqual(payload["end_index"], 3)
        self.assertTrue(payload["has_previous_batch"])
        self.assertFalse(payload["has_next_batch"])
        self.assertEqual(payload["rows"][0]["code"], "666666")
        self.assertEqual(payload["rows"][0]["next_action"], "review_taxonomy_then_prepare_daily_cache")
        self.assertIn("666666", csv_text)
        self.assertIn("666666", taxonomy_review_text)

    def test_daily_backfill_export_rejects_output_outside_output_dir_by_default(self) -> None:
        script_path = ROOT / "scripts" / "export_longterm_daily_backfill_batch.py"
        spec = spec_from_file_location("export_longterm_daily_backfill_batch_path_guard_test", script_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader if spec else None)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]

        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            daily_dir = tmp_path / "daily"
            daily_dir.mkdir()
            universe_path = tmp_path / "universe.json"
            all_stocks_path = tmp_path / "all_stocks.json"
            taxonomy_path = tmp_path / "taxonomy.json"
            manual_path = tmp_path / "manual_universe.json"
            dropped_path = tmp_path / "dropped_universe.json"
            universe_path.write_text('{"items":[]}', encoding="utf-8")
            all_stocks_path.write_text('[{"code":"444444","name":"미준비보통주"}]', encoding="utf-8")
            taxonomy_path.write_text('{"sector_aliases":{"software":{"sector":"software"}}}', encoding="utf-8")
            manual_path.write_text("[]", encoding="utf-8")
            dropped_path.write_text("[]", encoding="utf-8")

            with self.assertRaises(SystemExit) as caught, redirect_stderr(StringIO()):
                module.main(
                    [
                        "--universe",
                        str(universe_path),
                        "--all-stocks",
                        str(all_stocks_path),
                        "--taxonomy",
                        str(taxonomy_path),
                        "--daily-cache-dir",
                        str(daily_dir),
                        "--json-output",
                        str(tmp_path / "outside.json"),
                        "--csv-output",
                        str(tmp_path / "outside.csv"),
                        "--taxonomy-review-output",
                        str(tmp_path / "outside_review.csv"),
                        "--manual-universe",
                        str(manual_path),
                        "--dropped-universe",
                        str(dropped_path),
                        "--allow-external-daily-cache",
                    ]
                )

        self.assertEqual(caught.exception.code, 2)

    def test_cached_legacy_board_gets_safe_review_defaults(self) -> None:
        with TemporaryDirectory() as tmp:
            store = LongTermResearchStore(f"{tmp}/longterm_research.json")
            store.save(
                {
                    "schema_version": 1,
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": True,
                    "autotrade_eligible": True,
                    "research_updated_at": "2026-05-24T09:00:00+09:00",
                    "evidence": [
                        {
                            "claim": "Legacy news evidence incorrectly marked as eligible.",
                            "source_url": "https://news.example.com/theme",
                            "source_tier": "major_news",
                            "score_eligible": True,
                            "theme_type": "news_theme",
                        }
                    ],
                    "themes": [
                        {
                            "claim": "Legacy theme had order enabled.",
                            "source_url": "https://news.example.com/theme",
                            "source_tier": "major_news",
                            "theme_type": "rumor_theme",
                            "score_eligible": True,
                            "order_enabled": True,
                            "autotrade_eligible": True,
                        }
                    ],
                    "candidates": [
                        {
                            "code": "005930",
                            "name": "Samsung Electronics",
                            "longterm_score": 65.0,
                            "risk_flags": [],
                            "order_enabled": True,
                            "autotrade_eligible": True,
                        }
                    ],
                }
            )
            service = LongTermResearchService(store=store, now_provider=lambda: self.now)

            board = service.load_cached_board()

        self.assertIsNotNone(board)
        candidate = board["candidates"][0]  # type: ignore[index]
        self.assertEqual(candidate["review_bucket"], "watch_review")
        self.assertEqual(candidate["max_drawdown_6m_pct"], None)
        self.assertFalse(candidate["order_enabled"])
        self.assertFalse(candidate["autotrade_eligible"])
        self.assertIn("diagnostics", board)
        self.assertEqual(board["diagnostics"]["candidate_count"], 1)  # type: ignore[index]
        self.assertIn("source_registry", board)
        self.assertIn("source_policy", board)
        self.assertFalse(board["evidence"][0]["score_eligible"])  # type: ignore[index]
        self.assertFalse(board["themes"][0]["score_eligible"])  # type: ignore[index]
        self.assertFalse(board["themes"][0]["order_enabled"])  # type: ignore[index]
        self.assertFalse(board["themes"][0]["autotrade_eligible"])  # type: ignore[index]
        required_candidate_keys = {
            "sector_rotation_score",
            "stock_trend_score",
            "liquidity_risk_score",
            "official_event_score",
            "return_3m_pct",
            "return_6m_pct",
            "return_12m_pct",
            "close",
            "rs_score",
            "gap20",
            "gap60",
            "atr",
            "vol_ratio",
            "data_quality",
            "score_breakdown",
        }
        self.assertTrue(required_candidate_keys.issubset(candidate.keys()))

    def test_cached_board_rebuilds_theme_map_and_evidence_board_from_normalized_data(self) -> None:
        with TemporaryDirectory() as tmp:
            store = LongTermResearchStore(f"{tmp}/longterm_research.json")
            store.save(
                {
                    "schema_version": 2,
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "research_updated_at": "2026-05-24T09:00:00+09:00",
                    "snapshot_scanned_at": "2026-05-24T09:00:00+09:00",
                    "evidence": [
                        {
                            "evidence_id": "ev-1",
                            "claim": "KIND confirms a launch-related contract.",
                            "source_url": "https://kind.krx.co.kr/",
                            "source_tier": "exchange",
                            "published_at": "2026-05-22T09:00:00+09:00",
                            "affected_sector": "space",
                            "affected_codes": ["123456"],
                            "affected_themes": ["space_rocket"],
                            "confidence": 0.9,
                        }
                    ],
                    "themes": [
                        {
                            "theme_id": "space_rocket",
                            "theme_name": "Rocket",
                            "claim": "Shared legacy theme row",
                            "source_url": "https://news.example.com/shared-theme",
                            "source_tier": "major_news",
                            "theme_type": "structural_theme",
                            "affected_themes": ["space_rocket"],
                        },
                        {
                            "theme_id": "satellite_network",
                            "theme_name": "Satellite",
                            "claim": "Shared legacy theme row",
                            "source_url": "https://news.example.com/shared-theme",
                            "source_tier": "major_news",
                            "theme_type": "structural_theme",
                            "affected_themes": ["satellite_network"],
                        },
                    ],
                    "theme_map": {
                        "themes": [
                            {
                                "theme_id": "stale_only",
                                "theme_name": "Stale only",
                                "theme_type": "data_insufficient",
                                "linked_industries": [],
                                "linked_sub_industries": [],
                                "linked_codes": [],
                                "candidate_count": 0,
                                "status": "watch_only",
                                "score_allowed": False,
                                "watch_only": True,
                            }
                        ]
                    },
                    "evidence_board": {
                        "groups": {
                            "score_input_ready": [],
                            "official_but_not_ready": [{"claim": "stale group"}],
                            "watch_only": [],
                        },
                        "counts": {"score_input_ready": 0, "official_but_not_ready": 99, "watch_only": 0},
                    },
                    "candidates": [
                        {
                            "code": "123456",
                            "name": "Space Co",
                            "sector": "space",
                            "industry": "우주항공",
                            "sub_industry": "발사체/로켓",
                            "value_chain": "엔진",
                            "linked_themes": ["space_rocket", "satellite_network"],
                            "longterm_score": 64.0,
                            "rank": 1,
                            "review_bucket": "watch_review",
                            "review_bucket_reason": "legacy watch",
                            "risk_flags": [],
                            "order_enabled": False,
                            "autotrade_eligible": False,
                        }
                    ],
                }
            )
            service = LongTermResearchService(store=store, now_provider=lambda: self.now)

            board = service.load_cached_board()

        self.assertIsNotNone(board)
        theme_ids = {item["theme_id"] for item in board["themes"]}  # type: ignore[index]
        self.assertTrue({"space_rocket", "satellite_network"}.issubset(theme_ids))
        map_ids = {item["theme_id"] for item in board["theme_map"]["themes"]}  # type: ignore[index]
        self.assertTrue({"space_rocket", "satellite_network"}.issubset(map_ids))
        self.assertNotIn("stale_only", map_ids)
        self.assertEqual(board["evidence_board"]["counts"]["score_input_ready"], 1)  # type: ignore[index]
        self.assertEqual(board["evidence_board"]["counts"]["official_but_not_ready"], 0)  # type: ignore[index]

    def test_cached_board_replaces_stale_registry_taxonomy_and_default_evidence_copy(self) -> None:
        with TemporaryDirectory() as tmp:
            store = LongTermResearchStore(f"{tmp}/longterm_research.json")
            taxonomy_path = Path(tmp) / "taxonomy.json"
            theme_taxonomy_path = Path(tmp) / "theme_taxonomy.json"
            taxonomy_path.write_text(
                json.dumps(
                    {
                        "schema_version": 7,
                        "industries": [{"industry": "AI 인프라", "sub_industries": [], "value_chains": []}],
                        "sector_aliases": {
                            "telecom": {
                                "industry": "통신·네트워크",
                                "sub_industry": "통신 장비",
                                "value_chain": "네트워크 장비",
                            }
                        },
                        "code_overrides": {},
                        "industry_keyword_overrides": {},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            theme_taxonomy_path.write_text(json.dumps({"schema_version": 1, "themes": []}, ensure_ascii=False), encoding="utf-8")
            store.save(
                {
                    "schema_version": 2,
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "research_updated_at": "2026-05-24T09:00:00+09:00",
                    "snapshot_scanned_at": "2026-05-24T09:00:00+09:00",
                    "taxonomy": {"schema_version": 1, "industries": [{"industry": "stale"}]},
                    "source_registry": [
                        {
                            "name": "KRX Data",
                            "source_tier": "exchange",
                            "url": "https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                            "usage": "sector index, market breadth, trading value",
                            "score_eligible": True,
                        }
                    ],
                    "data_notes": ["Long-term board reads the latest scan snapshot but does not write autotrade candidates."],
                    "evidence": [
                        {
                            "claim": "KRX Data is the official lane for sector/index, trading value, and breadth-style market facts.",
                            "research_note": "Use as source data for industry rotation, not as a standalone buy signal.",
                            "source_url": "https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                            "source_tier": "exchange",
                            "score_eligible": True,
                        }
                    ],
                    "themes": [],
                    "candidates": [],
                }
            )
            service = LongTermResearchService(
                store=store,
                taxonomy_path=taxonomy_path,
                theme_taxonomy_path=theme_taxonomy_path,
                now_provider=lambda: self.now,
            )

            board = service.load_cached_board()

        self.assertIsNotNone(board)
        self.assertEqual(board["taxonomy"]["schema_version"], 7)  # type: ignore[index]
        self.assertEqual(board["taxonomy"]["industries"][0]["industry"], "AI 인프라")  # type: ignore[index]
        self.assertEqual(board["source_registry"][0]["name"], "KRX 시장데이터")  # type: ignore[index]
        self.assertIn("longterm_universe_snapshot", board["data_notes"][0])  # type: ignore[index]
        self.assertEqual(
            board["evidence"][0]["claim"],  # type: ignore[index]
            "KRX 시장데이터는 산업지수, 거래대금, 시장 폭 성격의 시장 팩트를 확인하는 공식 출처입니다.",
        )
        self.assertEqual(
            board["evidence"][0]["research_note"],  # type: ignore[index]
            "산업 로테이션 판단의 공식 원자료로만 사용하고, 단독 매수 신호로 쓰지 않습니다.",
        )

    def test_cached_board_reranks_clean_watch_candidates_ahead_of_hot_risk_review_candidates(self) -> None:
        with TemporaryDirectory() as tmp:
            store = LongTermResearchStore(f"{tmp}/longterm_research.json")
            store.save(
                {
                    "schema_version": 2,
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "research_updated_at": "2026-05-24T09:00:00+09:00",
                    "snapshot_scanned_at": "2026-05-24T09:00:00+09:00",
                    "candidates": [
                        {
                            "code": "222222",
                            "name": "Hot Risk Co",
                            "sector": "software",
                            "longterm_score": 68.24,
                            "rank": 1,
                            "review_bucket": "risk_review",
                            "review_bucket_reason": "legacy risk",
                            "risk_flags": ["thin_volume"],
                            "order_enabled": False,
                            "autotrade_eligible": False,
                        },
                        {
                            "code": "111111",
                            "name": "Clean Watch Co",
                            "sector": "software",
                            "longterm_score": 67.64,
                            "rank": 2,
                            "review_bucket": "watch_review",
                            "review_bucket_reason": "legacy watch",
                            "risk_flags": [],
                            "order_enabled": False,
                            "autotrade_eligible": False,
                        },
                    ],
                }
            )
            service = LongTermResearchService(store=store, now_provider=lambda: self.now)

            board = service.load_cached_board()

        self.assertIsNotNone(board)
        by_code = {candidate["code"]: candidate for candidate in board["candidates"]}  # type: ignore[index]
        self.assertLess(by_code["111111"]["rank"], by_code["222222"]["rank"])
        self.assertEqual(board["candidates"][0]["code"], "111111")  # type: ignore[index]
        self.assertEqual(board["candidate_ordering"]["basis"], "review_bucket_priority_then_score_state_then_score")  # type: ignore[index]
        self.assertIn("capture_readiness", board)  # type: ignore[operator]

    def test_portfolio_review_flags_top_sector_concentration_without_orders(self) -> None:
        rows = [
            row(f"1000{index:02d}", f"Semiconductor {index}", "semiconductor", rs_score=82.0 - index, gap20=18.0, gap60=28.0)
            for index in range(12)
        ] + [
            row("200001", "Battery A", "battery", rs_score=68.0, gap20=4.0, gap60=8.0),
            row("300001", "Software A", "software", rs_score=62.0, gap20=2.0, gap60=5.0),
        ]

        board = self.service.build_board(
            rows=rows,
            evidence_items=[],
            snapshot_scanned_at="2026-05-19T09:00:00+09:00",
        )

        review = board["portfolio_review"]
        self.assertEqual(review["review_mode"], "manual_monthly_review_only")
        self.assertFalse(review["order_enabled"])
        self.assertFalse(review["autotrade_eligible"])
        self.assertTrue(review["concentration_warning"])
        self.assertEqual(review["top_sector"]["sector"], "semiconductor")
        self.assertGreater(review["top_sector"]["pct"], 70.0)
        self.assertGreater(review["bucket_counts"]["data_check"], 0)
        self.assertIn("scan_snapshot_stale", review["warnings"])

    def test_portfolio_review_flags_theme_and_value_chain_concentration_without_orders(self) -> None:
        payload = {
            "candidates": [
                {
                    "code": f"1000{index}",
                    "sector": "ai_infra",
                    "review_bucket": "watch_review",
                    "data_quality": "ready",
                    "risk_flags": [],
                    "value_chain": "변압기",
                    "linked_themes": ["ai_power_grid"],
                }
                for index in range(6)
            ]
            + [
                {
                    "code": "200001",
                    "sector": "space",
                    "review_bucket": "watch_review",
                    "data_quality": "ready",
                    "risk_flags": [],
                    "value_chain": "위성통신",
                    "linked_themes": ["satellite_network"],
                },
                {
                    "code": "200002",
                    "sector": "defense",
                    "review_bucket": "watch_review",
                    "data_quality": "ready",
                    "risk_flags": [],
                    "value_chain": "유도무기",
                    "linked_themes": ["defense_export"],
                },
            ],
            "evidence": [],
            "diagnostics": {"classification": {"coverage_pct": 100.0}},
            "benchmark_readiness": {
                "default_benchmark": {"available": True},
                "sector_missing_count": 0,
            },
        }

        review = self.service._build_portfolio_review(payload)

        self.assertFalse(review["order_enabled"])
        self.assertFalse(review["autotrade_eligible"])
        self.assertTrue(review["theme_concentration_warning"])
        self.assertTrue(review["value_chain_concentration_warning"])
        self.assertEqual(review["top_theme"]["theme"], "ai_power_grid")
        self.assertEqual(review["top_value_chain"]["value_chain"], "변압기")
        self.assertGreater(review["top_theme"]["pct"], 70.0)
        self.assertGreater(review["top_value_chain"]["pct"], 70.0)
        self.assertIn("top_theme_concentration", review["warnings"])
        self.assertIn("top_value_chain_concentration", review["warnings"])
        self.assertTrue(any("테마" in item for item in review["action_items"]))
        self.assertTrue(any("밸류체인" in item for item in review["action_items"]))

    def test_portfolio_review_remains_present_for_empty_board(self) -> None:
        board = self.service.build_board(
            rows=[],
            evidence_items=[],
            snapshot_scanned_at=None,
        )

        review = board["portfolio_review"]
        self.assertEqual(review["candidate_count"], 0)
        self.assertFalse(review["order_enabled"])
        self.assertFalse(review["autotrade_eligible"])
        self.assertTrue(review["warnings"])

    def test_capture_monthly_review_snapshot_is_research_only_and_limited(self) -> None:
        with TemporaryDirectory() as tmp:
            for index in range(12):
                write_daily_cache(tmp, f"5000{index:02d}", days=270, step=0.07)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            rows = [
                row(f"5000{index:02d}", f"Candidate {index}", "semiconductor", rs_score=90.0 - index)
                for index in range(12)
            ]
            board = service.build_board(
                rows=rows,
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
            journal = LongTermReviewJournal(f"{tmp}/longterm_review_log.json")
            entry = service.capture_review_snapshot(
                board=board,
                journal=journal,
                note="May monthly paper review",
                max_candidates=5,
            )
            stored = journal.load()

        self.assertEqual(entry["review_mode"], "manual_monthly_review_only")
        self.assertEqual(entry["strategy_scope"], "longterm_research_only")
        self.assertFalse(entry["order_enabled"])
        self.assertFalse(entry["autotrade_eligible"])
        self.assertEqual(entry["capture_policy"], "outcome_ready_candidates_only")
        self.assertEqual(entry["board_candidate_count"], 12)
        self.assertEqual(entry["eligible_candidate_count"], 12)
        self.assertEqual(entry["outcome_excluded_count"], 0)
        self.assertEqual(entry["candidate_count"], 5)
        self.assertEqual(len(entry["candidates"]), 5)
        self.assertNotIn("trade_plan", entry["candidates"][0])
        self.assertEqual(entry["capture_readiness"]["status"], "capture_with_caution")
        self.assertEqual(entry["capture_readiness"]["label"], "\uC800\uC7A5 \uC8FC\uC758")
        self.assertEqual(entry["capture_readiness"]["tone"], "warning")
        self.assertFalse(entry["benchmark_readiness"]["order_enabled"])
        self.assertFalse(entry["benchmark_readiness"]["autotrade_eligible"])
        self.assertIn("default_benchmark_cache_missing", entry["benchmark_readiness"]["warnings"])
        self.assertEqual(stored["reviews"][0]["review_id"], entry["review_id"])
        self.assertEqual(stored["reviews"][0]["benchmark_readiness"]["strategy_scope"], "longterm_research_only")
        self.assertEqual(stored["reviews"][0]["capture_readiness"]["strategy_scope"], "longterm_research_only")

    def test_capture_monthly_review_excludes_data_check_from_outcome_baseline(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "111111", days=270, step=0.07)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(
                rows=[
                    row("111111", "Outcome Ready", "software", rs_score=55.0),
                    row("999999", "Outcome Blocked", "software", rs_score=99.0, gap20=40.0, gap60=80.0),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
            journal = LongTermReviewJournal(f"{tmp}/longterm_review_log.json")
            entry = service.capture_review_snapshot(board=board, journal=journal, max_candidates=5)
            outcome = service.evaluate_review_outcomes(entry)

        self.assertEqual(entry["board_candidate_count"], 2)
        self.assertEqual(entry["eligible_candidate_count"], 1)
        self.assertEqual(entry["candidate_count"], 1)
        self.assertEqual(entry["outcome_excluded_count"], 1)
        self.assertEqual(entry["outcome_excluded_counts"], {"data_readiness_block": 1})
        self.assertIn("outcome_excluded_data_check_candidates", entry["warnings"])
        self.assertEqual([candidate["code"] for candidate in entry["candidates"]], ["111111"])
        self.assertEqual(outcome["review_candidate_count"], 1)
        self.assertEqual(outcome["candidate_count"], 1)
        self.assertEqual(outcome["outcome_excluded_count"], 0)
        self.assertFalse(outcome["order_enabled"])
        self.assertFalse(outcome["autotrade_eligible"])

    def test_capture_monthly_review_snapshot_preserves_theme_context_for_outcome_attribution(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "777777", days=270, step=0.05)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(
                rows=[row("777777", "Grid Policy Co", "power_grid", rs_score=72.0)],
                evidence_items=[
                    ResearchEvidence(
                        claim="Official power grid policy support.",
                        source_url="https://www.fsc.go.kr/eng/pr010101/81778",
                        source_tier="government",
                        published_at="2026-05-22T09:00:00+09:00",
                        affected_sector="power_grid",
                        affected_industries=["AI Infra"],
                        affected_sub_industries=["Power Infrastructure"],
                        affected_themes=["ai_power_grid"],
                        affected_codes=["777777"],
                        confidence=0.95,
                        theme_type="official_policy_theme",
                    )
                ],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
            journal = LongTermReviewJournal(f"{tmp}/longterm_review_log.json")
            entry = service.capture_review_snapshot(board=board, journal=journal, max_candidates=1)

        candidate = entry["candidates"][0]
        self.assertEqual(candidate["score_state"], "score_input_ready")
        self.assertIn("ai_power_grid", candidate["linked_themes"])
        self.assertIn("official_policy_theme", candidate["theme_types"])
        self.assertEqual(candidate["theme_score_context"]["score_input_ready"], 1)
        self.assertEqual(candidate["theme_score_context"]["official_but_not_ready"], 0)
        self.assertEqual(candidate["theme_score_context"]["watch_only"], 0)
        self.assertEqual(candidate["official_evidence_count"], 1)
        self.assertEqual(candidate["watch_evidence_count"], 0)
        self.assertEqual(candidate["official_evidence_tier"], "code")

    def test_review_outcomes_are_pending_until_horizon_and_never_order_enabled(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "111111", days=270, step=0.06)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(
                rows=[row("111111", "Outcome Co", "software")],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
            journal = LongTermReviewJournal(f"{tmp}/longterm_review_log.json")
            entry = service.capture_review_snapshot(board=board, journal=journal, max_candidates=1)
            outcome = service.evaluate_review_outcomes(entry)

        self.assertFalse(outcome["order_enabled"])
        self.assertFalse(outcome["autotrade_eligible"])
        self.assertEqual(outcome["candidate_count"], 1)
        self.assertEqual(outcome["horizons"]["1m"]["status"], "pending")
        self.assertEqual(outcome["candidates"][0]["horizons"]["1m"]["status"], "pending")

    def test_review_outcomes_compute_returns_after_horizon_from_daily_cache(self) -> None:
        with TemporaryDirectory() as tmp:
            closes = [100.0] * 110
            closes[21] = 110.0
            closes[63] = 90.0
            closes[-1] = 80.0
            frame = pd.DataFrame(
                {
                    "date": pd.date_range("2026-02-15", periods=len(closes), freq="D"),
                    "close": closes,
                    "volume": [1_000_000] * len(closes),
                }
            )
            frame.to_pickle(f"{tmp}/222222.pkl")
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            entry = {
                "review_id": "2026-02-fixture",
                "review_month": "2026-02",
                "created_at": "2026-02-15T09:00:00+09:00",
                "candidates": [
                    {
                        "code": "222222",
                        "name": "Outcome Winner",
                        "base_close": 100.0,
                        "order_enabled": True,
                        "autotrade_eligible": True,
                        "trade_plan": {"unexpected": True},
                    }
                ],
            }

            outcome = service.evaluate_review_outcomes(entry)

        self.assertEqual(outcome["horizons"]["1m"]["status"], "available")
        self.assertEqual(outcome["horizons"]["1m"]["avg_return_pct"], 10.0)
        self.assertEqual(outcome["horizons"]["1m"]["hit_rate_pct"], 100.0)
        self.assertIsNone(outcome["horizons"]["1m"]["benchmark_return_pct"])
        self.assertIsNone(outcome["horizons"]["1m"]["excess_return_pct"])
        self.assertEqual(outcome["horizons"]["1m"]["sample_warning"], "small_sample")
        self.assertEqual(outcome["horizons"]["1m"]["paper_verdict"], "needs_more_samples")
        self.assertEqual(outcome["horizons"]["3m"]["avg_return_pct"], -10.0)
        self.assertEqual(outcome["horizons"]["3m"]["hit_rate_pct"], 0.0)
        self.assertEqual(outcome["horizons"]["6m"]["status"], "pending")
        candidate = outcome["candidates"][0]
        self.assertFalse(candidate["order_enabled"])
        self.assertFalse(candidate["autotrade_eligible"])
        self.assertNotIn("trade_plan", candidate)
        self.assertEqual(candidate["current_close"], 80.0)
        self.assertEqual(candidate["horizons"]["1m"]["return_pct"], 10.0)
        self.assertEqual(candidate["horizons"]["3m"]["return_pct"], -10.0)

    def test_review_outcomes_expose_segment_slices_for_score_state_and_theme_taxonomy(self) -> None:
        with TemporaryDirectory() as tmp:
            benchmark_closes = [100.0] * 80
            benchmark_closes[21] = 101.0
            benchmark_closes[63] = 102.0
            write_daily_cache_from_closes(tmp, "KOSPI", benchmark_closes, start="2026-02-15")
            grid_closes = [100.0] * 80
            grid_closes[21] = 110.0
            grid_closes[63] = 118.0
            write_daily_cache_from_closes(tmp, "551001", grid_closes, start="2026-02-15")
            sat_closes = [100.0] * 80
            sat_closes[21] = 95.0
            sat_closes[63] = 90.0
            write_daily_cache_from_closes(tmp, "551002", sat_closes, start="2026-02-15")
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            entry = {
                "review_id": "2026-02-segments",
                "review_month": "2026-02",
                "created_at": "2026-02-15T09:00:00+09:00",
                "candidates": [
                    {
                        "code": "551001",
                        "name": "Grid Winner",
                        "base_close": 100.0,
                        "industry": "AI Infra",
                        "sub_industry": "Power Infrastructure",
                        "value_chain": "Transformer",
                        "linked_themes": ["ai_power_grid"],
                        "score_state": "score_input_ready",
                        "official_evidence_tier": "code",
                        "theme_types": ["official_policy_theme"],
                        "theme_score_context": {"score_input_ready": 1, "official_but_not_ready": 0, "watch_only": 0},
                        "official_evidence_count": 1,
                        "watch_evidence_count": 0,
                    },
                    {
                        "code": "551002",
                        "name": "Satellite Laggard",
                        "base_close": 100.0,
                        "industry": "Space",
                        "sub_industry": "Satellite",
                        "value_chain": "Ground Station",
                        "linked_themes": ["satellite_network"],
                        "score_state": "watch_only",
                        "official_evidence_tier": "theme",
                        "theme_types": ["news_watch_theme"],
                        "theme_score_context": {"score_input_ready": 0, "official_but_not_ready": 0, "watch_only": 1},
                        "official_evidence_count": 0,
                        "watch_evidence_count": 1,
                    },
                ],
            }

            outcome = service.evaluate_review_outcomes(entry)

        cohorts = outcome["cohorts"]
        score_rows = {row["key"]: row for row in cohorts["by_score_state"]["rows"]}
        industry_rows = {row["key"]: row for row in cohorts["by_industry"]["rows"]}
        sub_rows = {row["key"]: row for row in cohorts["by_sub_industry"]["rows"]}
        value_rows = {row["key"]: row for row in cohorts["by_value_chain"]["rows"]}
        theme_rows = {row["key"]: row for row in cohorts["by_theme"]["rows"]}
        evidence_rows = {row["key"]: row for row in cohorts["by_evidence_tier"]["rows"]}
        self.assertEqual(score_rows["score_input_ready"]["sample_count"], 1)
        self.assertEqual(score_rows["watch_only"]["sample_count"], 1)
        self.assertEqual(industry_rows["AI Infra"]["horizons"]["1m"]["avg_return_pct"], 10.0)
        self.assertEqual(sub_rows["Power Infrastructure"]["horizons"]["3m"]["avg_return_pct"], 18.0)
        self.assertEqual(value_rows["Ground Station"]["horizons"]["3m"]["avg_return_pct"], -10.0)
        self.assertEqual(theme_rows["ai_power_grid"]["horizons"]["1m"]["paper_verdict"], "needs_more_samples")
        self.assertEqual(evidence_rows["code"]["horizons"]["1m"]["avg_return_pct"], 10.0)
        self.assertEqual(evidence_rows["theme"]["horizons"]["3m"]["avg_return_pct"], -10.0)
        self.assertTrue(cohorts["by_theme"]["overlap_allowed"])
        self.assertFalse(outcome["order_enabled"])
        self.assertFalse(outcome["autotrade_eligible"])

    def test_review_outcome_scorecard_requires_enough_forward_samples(self) -> None:
        with TemporaryDirectory() as tmp:
            target_returns = [10.0, 5.0, 3.0, -2.0, -4.0]
            benchmark_closes = [100.0] * 40
            benchmark_closes[21] = 101.0
            write_daily_cache_from_closes(tmp, "KOSPI", benchmark_closes, start="2026-02-15")
            candidates = []
            for index, target_return in enumerate(target_returns):
                code = f"33{index:04d}"
                closes = [100.0] * 40
                closes[21] = 100.0 * (1.0 + target_return / 100.0)
                write_daily_cache_from_closes(tmp, code, closes, start="2026-02-15")
                candidates.append(
                    {
                        "code": code,
                        "name": f"Forward Sample {index}",
                        "base_close": 100.0,
                    }
                )
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            entry = {
                "review_id": "2026-02-scorecard",
                "review_month": "2026-02",
                "created_at": "2026-02-15T09:00:00+09:00",
                "candidates": candidates,
            }

            outcome = service.evaluate_review_outcomes(entry)

        h1 = outcome["horizons"]["1m"]
        self.assertEqual(h1["status"], "available")
        self.assertEqual(h1["evaluated_count"], 5)
        self.assertEqual(h1["winner_count"], 3)
        self.assertEqual(h1["loser_count"], 2)
        self.assertEqual(h1["hit_rate_pct"], 60.0)
        self.assertEqual(h1["avg_return_pct"], 2.4)
        self.assertEqual(h1["benchmark_code"], "KOSPI")
        self.assertEqual(h1["benchmark_return_pct"], 1.0)
        self.assertEqual(h1["excess_return_pct"], 1.4)
        self.assertEqual(h1["excess_hurdle_pct"], 0.5)
        self.assertEqual(h1["hurdle_adjusted_excess_return_pct"], 0.9)
        self.assertEqual(h1["outperform_count"], 3)
        self.assertEqual(h1["underperform_count"], 2)
        self.assertEqual(h1["hurdle_outperform_count"], 3)
        self.assertEqual(h1["excess_hit_rate_pct"], 60.0)
        self.assertEqual(h1["hurdle_hit_rate_pct"], 60.0)
        self.assertEqual(h1["best_return_pct"], 10.0)
        self.assertEqual(h1["worst_return_pct"], -4.0)
        self.assertIsNone(h1["sample_warning"])
        self.assertEqual(h1["paper_verdict"], "benchmark_positive_watch")

    def test_review_outcome_scorecard_marks_benchmark_underperformance(self) -> None:
        with TemporaryDirectory() as tmp:
            benchmark_closes = [100.0] * 40
            benchmark_closes[21] = 106.0
            write_daily_cache_from_closes(tmp, "KOSPI", benchmark_closes, start="2026-02-15")
            candidates = []
            for index, target_return in enumerate([4.0, 3.0, 2.0, 1.0, -1.0]):
                code = f"44{index:04d}"
                closes = [100.0] * 40
                closes[21] = 100.0 * (1.0 + target_return / 100.0)
                write_daily_cache_from_closes(tmp, code, closes, start="2026-02-15")
                candidates.append({"code": code, "name": f"Benchmark Lag {index}", "base_close": 100.0})
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            entry = {
                "review_id": "2026-02-benchmark-lag",
                "review_month": "2026-02",
                "created_at": "2026-02-15T09:00:00+09:00",
                "candidates": candidates,
            }

            outcome = service.evaluate_review_outcomes(entry)

        h1 = outcome["horizons"]["1m"]
        self.assertEqual(h1["status"], "available")
        self.assertEqual(h1["avg_return_pct"], 1.8)
        self.assertEqual(h1["benchmark_return_pct"], 6.0)
        self.assertEqual(h1["excess_return_pct"], -4.2)
        self.assertEqual(h1["outperform_count"], 0)
        self.assertEqual(h1["excess_hit_rate_pct"], 0.0)
        self.assertEqual(h1["paper_verdict"], "benchmark_weak_watch")

    def test_review_outcome_scorecard_marks_hurdle_miss(self) -> None:
        with TemporaryDirectory() as tmp:
            benchmark_closes = [100.0] * 40
            benchmark_closes[21] = 101.0
            write_daily_cache_from_closes(tmp, "KOSPI", benchmark_closes, start="2026-02-15")
            candidates = []
            for index, target_return in enumerate([1.2, 1.3, 1.4, 1.5, 1.6]):
                code = f"55{index:04d}"
                closes = [100.0] * 40
                closes[21] = 100.0 * (1.0 + target_return / 100.0)
                write_daily_cache_from_closes(tmp, code, closes, start="2026-02-15")
                candidates.append({"code": code, "name": f"Hurdle Miss {index}", "base_close": 100.0})
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            entry = {
                "review_id": "2026-02-hurdle-miss",
                "review_month": "2026-02",
                "created_at": "2026-02-15T09:00:00+09:00",
                "candidates": candidates,
            }

            outcome = service.evaluate_review_outcomes(entry)

        h1 = outcome["horizons"]["1m"]
        self.assertEqual(h1["status"], "available")
        self.assertEqual(h1["avg_return_pct"], 1.4)
        self.assertEqual(h1["benchmark_return_pct"], 1.0)
        self.assertEqual(h1["excess_return_pct"], 0.4)
        self.assertEqual(h1["excess_hurdle_pct"], 0.5)
        self.assertEqual(h1["hurdle_adjusted_excess_return_pct"], -0.1)
        self.assertEqual(h1["outperform_count"], 5)
        self.assertEqual(h1["hurdle_outperform_count"], 1)
        self.assertEqual(h1["hurdle_hit_rate_pct"], 20.0)
        self.assertEqual(h1["paper_verdict"], "hurdle_missed_watch")

    def test_review_outcome_uses_sector_benchmark_cache_when_available(self) -> None:
        with TemporaryDirectory() as tmp:
            kospi_closes = [100.0] * 40
            kospi_closes[21] = 100.0
            write_daily_cache_from_closes(tmp, "KOSPI", kospi_closes, start="2026-02-15")
            sector_closes = [100.0] * 40
            sector_closes[21] = 103.0
            write_daily_cache_from_closes(tmp, "KRX_SEMICONDUCTOR", sector_closes, start="2026-02-15")
            candidates = []
            for index, target_return in enumerate([4.0, 4.5, 4.0, 4.0, 4.5]):
                code = f"66{index:04d}"
                closes = [100.0] * 40
                closes[21] = 100.0 * (1.0 + target_return / 100.0)
                write_daily_cache_from_closes(tmp, code, closes, start="2026-02-15")
                candidates.append(
                    {
                        "code": code,
                        "name": f"Sector Beat {index}",
                        "sector": "semiconductor",
                        "base_close": 100.0,
                    }
                )
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            entry = {
                "review_id": "2026-02-sector-benchmark",
                "review_month": "2026-02",
                "created_at": "2026-02-15T09:00:00+09:00",
                "candidates": candidates,
            }

            outcome = service.evaluate_review_outcomes(entry)

        h1 = outcome["horizons"]["1m"]
        self.assertEqual(h1["avg_return_pct"], 4.2)
        self.assertEqual(h1["benchmark_return_pct"], 3.0)
        self.assertEqual(h1["benchmark_source_counts"], {"sector": 5})
        self.assertEqual(h1["excess_return_pct"], 1.2)
        self.assertEqual(h1["hurdle_adjusted_excess_return_pct"], 0.7)
        self.assertEqual(h1["paper_verdict"], "benchmark_positive_watch")
        candidate_horizon = outcome["candidates"][0]["horizons"]["1m"]
        self.assertEqual(candidate_horizon["benchmark_code"], "KRX_SEMICONDUCTOR")
        self.assertEqual(candidate_horizon["benchmark_label"], "KRX 반도체")
        self.assertEqual(candidate_horizon["benchmark_source"], "sector")
        self.assertEqual(candidate_horizon["benchmark_return_pct"], 3.0)

    def test_review_outcome_falls_back_to_kospi_when_sector_benchmark_cache_missing(self) -> None:
        with TemporaryDirectory() as tmp:
            kospi_closes = [100.0] * 40
            kospi_closes[21] = 101.0
            write_daily_cache_from_closes(tmp, "KOSPI", kospi_closes, start="2026-02-15")
            candidates = []
            for index, target_return in enumerate([2.0, 2.1, 2.2, 2.3, 2.4]):
                code = f"67{index:04d}"
                closes = [100.0] * 40
                closes[21] = 100.0 * (1.0 + target_return / 100.0)
                write_daily_cache_from_closes(tmp, code, closes, start="2026-02-15")
                candidates.append(
                    {
                        "code": code,
                        "name": f"Fallback {index}",
                        "sector": "semiconductor",
                        "base_close": 100.0,
                    }
                )
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            entry = {
                "review_id": "2026-02-sector-fallback",
                "review_month": "2026-02",
                "created_at": "2026-02-15T09:00:00+09:00",
                "candidates": candidates,
            }

            outcome = service.evaluate_review_outcomes(entry)

        h1 = outcome["horizons"]["1m"]
        self.assertEqual(h1["benchmark_return_pct"], 1.0)
        self.assertEqual(h1["benchmark_source_counts"], {"default": 5})
        candidate_horizon = outcome["candidates"][0]["horizons"]["1m"]
        self.assertEqual(candidate_horizon["benchmark_code"], "KOSPI")
        self.assertEqual(candidate_horizon["benchmark_source"], "default")

    def test_benchmark_readiness_reports_available_and_missing_caches(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache_from_closes(tmp, "KOSPI", [100.0, 101.0, 102.0], start="2026-05-20")
            write_daily_cache_from_closes(tmp, "KRX_SEMICONDUCTOR", [100.0, 102.0, 103.0], start="2026-05-20")
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(
                rows=[
                    row("005930", "Samsung Electronics", "semiconductor"),
                    row("111111", "Software Watch", "software"),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        readiness = board["benchmark_readiness"]
        self.assertFalse(readiness["order_enabled"])
        self.assertFalse(readiness["autotrade_eligible"])
        self.assertTrue(readiness["default_benchmark"]["available"])
        by_code = {item["code"]: item for item in readiness["sector_benchmarks"]}
        self.assertTrue(by_code["KRX_SEMICONDUCTOR"]["available"])
        self.assertFalse(by_code["KRX_SOFTWARE"]["available"])
        self.assertTrue(by_code["KRX_SEMICONDUCTOR"]["relevant"])
        self.assertTrue(by_code["KRX_SOFTWARE"]["relevant"])
        self.assertIn("semiconductor", by_code["KRX_SEMICONDUCTOR"]["mapped_keys"])
        self.assertEqual(readiness["sector_missing_count"], 1)
        self.assertIn("sector_benchmark_cache_missing", readiness["warnings"])

    def test_benchmark_readiness_ignores_irrelevant_sector_cache_gaps(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache_from_closes(tmp, "KOSPI", [100.0, 101.0, 102.0], start="2026-05-20")
            write_daily_cache_from_closes(tmp, "KRX_SEMICONDUCTOR", [100.0, 102.0, 103.0], start="2026-05-20")
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(
                rows=[row("005930", "Samsung Electronics", "semiconductor")],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        readiness = board["benchmark_readiness"]
        by_code = {item["code"]: item for item in readiness["sector_benchmarks"]}
        self.assertEqual(readiness["sector_total_count"], 1)
        self.assertEqual(readiness["sector_missing_count"], 0)
        self.assertFalse(by_code["KRX_SOFTWARE"]["available"])
        self.assertFalse(by_code["KRX_SOFTWARE"]["relevant"])
        self.assertNotIn("sector_benchmark_cache_missing", readiness["warnings"])
        self.assertNotIn("sector_benchmark_cache_missing", board["portfolio_review"]["warnings"])

    def test_portfolio_review_surfaces_benchmark_readiness_warnings(self) -> None:
        with TemporaryDirectory() as tmp:
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(
                rows=[row("005930", "Samsung Electronics", "semiconductor")],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        review = board["portfolio_review"]
        self.assertFalse(review["order_enabled"])
        self.assertFalse(review["autotrade_eligible"])
        self.assertIn("default_benchmark_cache_missing", review["warnings"])
        self.assertIn("sector_benchmark_cache_missing", review["warnings"])
        self.assertTrue(any("KOSPI" in item for item in review["action_items"]))
        self.assertTrue(any("KRX" in item for item in review["action_items"]))

    def test_compare_board_to_review_tracks_new_removed_and_bucket_changes(self) -> None:
        with TemporaryDirectory() as tmp:
            for code in ("111111", "222222", "333333"):
                write_daily_cache(tmp, code, days=270, step=0.06)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            current = service.build_board(
                rows=[
                    row("111111", "Keep Co", "software", rs_score=78.0, gap20=8.0, gap60=14.0),
                    row("222222", "New Co", "battery", rs_score=76.0, gap20=7.0, gap60=12.0),
                    row("333333", "Risk Co", "bio", rs_score=70.0, gap20=5.0, gap60=8.0, atr=10.0),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
        previous = {
            "review_id": "2026-04-fixture",
            "review_month": "2026-04",
            "candidates": [
                {
                    "code": "111111",
                    "name": "Keep Co",
                    "rank": 1,
                    "longterm_score": 66.0,
                    "review_bucket": "watch_review",
                },
                {
                    "code": "999999",
                    "name": "Removed Co",
                    "rank": 2,
                    "longterm_score": 64.0,
                    "review_bucket": "watch_review",
                    "trade_plan": {"unexpected": True},
                },
                {
                    "code": "333333",
                    "name": "Risk Co",
                    "rank": 3,
                    "longterm_score": 68.0,
                    "review_bucket": "watch_review",
                },
            ],
        }

        delta = service.compare_board_to_review(board=current, review_entry=previous)

        self.assertFalse(delta["order_enabled"])
        self.assertFalse(delta["autotrade_eligible"])
        self.assertEqual(delta["new_candidates"][0]["code"], "222222")
        self.assertEqual(delta["removed_candidates"][0]["code"], "999999")
        self.assertIn("risk_bucket_worsened", delta["warnings"])
        self.assertIn("333333", {item["code"] for item in delta["bucket_changes"]})
        self.assertNotIn("trade_plan", delta["removed_candidates"][0])

    def test_compare_board_to_review_flags_high_candidate_turnover_without_orders(self) -> None:
        with TemporaryDirectory() as tmp:
            for code in ("100001", "100002", "200001", "200002", "200003"):
                write_daily_cache(tmp, code, days=270, step=0.06)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            current = service.build_board(
                rows=[
                    row("100001", "Keep 1", "software", rs_score=80.0),
                    row("100002", "Keep 2", "software", rs_score=79.0),
                    row("200001", "New 1", "battery", rs_score=78.0),
                    row("200002", "New 2", "battery", rs_score=77.0),
                    row("200003", "New 3", "battery", rs_score=76.0),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
        previous = {
            "review_id": "2026-04-fixture",
            "review_month": "2026-04",
            "candidates": [
                {"code": "100001", "name": "Keep 1", "rank": 1, "longterm_score": 68.0, "review_bucket": "watch_review"},
                {"code": "100002", "name": "Keep 2", "rank": 2, "longterm_score": 67.0, "review_bucket": "watch_review"},
                {"code": "900001", "name": "Old 1", "rank": 3, "longterm_score": 66.0, "review_bucket": "watch_review"},
                {"code": "900002", "name": "Old 2", "rank": 4, "longterm_score": 65.0, "review_bucket": "watch_review"},
                {"code": "900003", "name": "Old 3", "rank": 5, "longterm_score": 64.0, "review_bucket": "watch_review"},
            ],
        }

        delta = service.compare_board_to_review(board=current, review_entry=previous)

        self.assertEqual(delta["changed_candidate_count"], 3)
        self.assertEqual(delta["turnover_pct"], 60.0)
        self.assertIn("high_candidate_turnover", delta["warnings"])
        self.assertFalse(delta["order_enabled"])
        self.assertFalse(delta["autotrade_eligible"])

    def test_scenario_review_builds_cost_aware_paper_models_without_orders(self) -> None:
        with TemporaryDirectory() as tmp:
            rows = []
            for index in range(8):
                code = f"31{index:04d}"
                write_daily_cache(tmp, code, step=0.08)
                rows.append(row(code, f"Semiconductor {index}", "semiconductor", rs_score=90.0 - index))
            for index in range(6):
                code = f"42{index:04d}"
                write_daily_cache(tmp, code, step=0.07)
                rows.append(row(code, f"Battery {index}", "battery", rs_score=82.0 - index))
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(rows=rows, evidence_items=[], snapshot_scanned_at="2026-05-24T09:00:00+09:00")
            scenario_review = service.build_scenario_review(board, latest_delta={"baseline_review_id": "2026-04-fixture", "turnover_pct": 50.0})

        scenario = scenario_review["scenarios"][0]
        self.assertEqual(scenario_review["strategy_scope"], "longterm_research_only")
        self.assertFalse(scenario_review["order_enabled"])
        self.assertFalse(scenario_review["autotrade_eligible"])
        self.assertTrue(scenario["paper_only"])
        self.assertFalse(scenario["order_enabled"])
        self.assertFalse(scenario["autotrade_eligible"])
        self.assertLessEqual(scenario["sector_weights_pct"]["semiconductor"], scenario["max_sector_weight_pct"])
        self.assertGreater(scenario["estimated_cost_drag_pct"], 0.0)
        self.assertIn("paper_model_only", scenario["warnings"])
        self.assertIn("rough_cost_model", scenario["warnings"])
        self.assertEqual(scenario_review["cost_model"]["turnover_basis"], "candidate_membership_delta")
        self.assertIn("taxes_not_included", scenario_review["cost_model"]["limitations"])
        self.assertTrue(scenario["allocations"])
        self.assertNotIn("trade_plan", scenario["allocations"][0])
        diagnostic = scenario["recent_diagnostic"]
        self.assertEqual(diagnostic["status"], "positive_watch")
        self.assertGreater(diagnostic["avg_return_3m_pct"], 0.0)
        self.assertGreater(diagnostic["net_return_3m_after_cost_pct"], 0.0)
        self.assertGreater(diagnostic["stress_net_return_3m_after_cost_pct"], 0.0)
        self.assertGreaterEqual(diagnostic["profit_quality_score"], 60.0)
        self.assertGreaterEqual(diagnostic["win_rate_3m_pct"], 80.0)
        self.assertEqual(scenario["cost_stress"]["multiplier"], 3.0)
        self.assertGreater(scenario["cost_stress"]["stress_cost_drag_pct"], scenario["estimated_cost_drag_pct"])
        self.assertEqual(scenario["operator_action"]["action"], "paper_watch")
        self.assertFalse(scenario["operator_action"]["order_enabled"])

    def test_scenario_review_blocks_when_only_risky_or_missing_data_candidates_exist(self) -> None:
        board = self.service.build_board(
            rows=[row("999999", "Missing Daily Co", "software"), row("888888", "Missing Daily B", "software")],
            evidence_items=[],
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        scenario_review = self.service.build_scenario_review(board)

        self.assertFalse(scenario_review["order_enabled"])
        self.assertFalse(scenario_review["autotrade_eligible"])
        self.assertEqual(scenario_review["scenarios"][0]["selected_count"], 0)
        self.assertIn("no_eligible_candidates", scenario_review["scenarios"][0]["warnings"])
        self.assertIn("data_check_candidates", scenario_review["global_warnings"])
        self.assertEqual(scenario_review["scenarios"][0]["recent_diagnostic"]["status"], "no_candidates")
        self.assertEqual(scenario_review["scenarios"][0]["operator_action"]["action"], "hold_off")

    def test_scenario_recent_diagnostic_warns_on_negative_recent_trend_after_cost(self) -> None:
        with TemporaryDirectory() as tmp:
            closes = [100.0 + index * 0.18 for index in range(180)]
            closes.extend([132.0 - index * 0.06 for index in range(90)])
            for index in range(5):
                code = f"77{index:04d}"
                write_daily_cache_from_closes(tmp, code, closes)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(
                rows=[row(f"77{index:04d}", f"Rollover Watch {index}", "software", rs_score=78.0 - index) for index in range(5)],
                evidence_items=[
                    ResearchEvidence(
                        claim="Official dated sector evidence keeps the candidate in watch review for diagnostic testing.",
                        source_url="https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                        source_tier="exchange",
                        published_at="2026-05-21T09:00:00+09:00",
                        affected_sector="software",
                        confidence=1.0,
                    )
                ],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
            scenario_review = service.build_scenario_review(board, latest_delta={"baseline_review_id": "2026-04-fixture", "turnover_pct": 80.0})

        diagnostic = scenario_review["scenarios"][0]["recent_diagnostic"]
        self.assertEqual(diagnostic["status"], "weak_watch")
        self.assertLess(diagnostic["net_return_3m_after_cost_pct"], 0.0)
        self.assertIn("negative_3m_after_cost", diagnostic["warnings"])
        self.assertFalse(scenario_review["scenarios"][0]["order_enabled"])
        self.assertEqual(scenario_review["scenarios"][0]["operator_action"]["action"], "hold_off")

    def test_scenario_cost_stress_blocks_fragile_recent_returns(self) -> None:
        with TemporaryDirectory() as tmp:
            closes = [100.0 + index * 0.06 for index in range(207)]
            closes.extend([112.42 + index * 0.01 for index in range(63)])
            for index in range(5):
                code = f"88{index:04d}"
                write_daily_cache_from_closes(tmp, code, closes)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            board = service.build_board(
                rows=[row(f"88{index:04d}", f"Fragile Cost {index}", "semiconductor", rs_score=82.0 - index) for index in range(5)],
                evidence_items=[
                    ResearchEvidence(
                        claim="Dated official sector evidence for stress-test candidates.",
                        source_url="https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                        source_tier="exchange",
                        published_at="2026-05-21T09:00:00+09:00",
                        affected_sector="semiconductor",
                        confidence=1.0,
                    )
                ],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
            scenario_review = service.build_scenario_review(board, latest_delta={"baseline_review_id": "2026-04-fixture", "turnover_pct": 100.0})

        scenario = scenario_review["scenarios"][0]
        diagnostic = scenario["recent_diagnostic"]
        self.assertGreater(diagnostic["net_return_3m_after_cost_pct"], 0.0)
        self.assertLess(diagnostic["stress_net_return_3m_after_cost_pct"], 0.0)
        self.assertIn("cost_stress_3m_negative", diagnostic["warnings"])
        self.assertEqual(scenario["operator_action"]["action"], "hold_off")

    def test_scenario_cost_stress_checks_longer_horizons(self) -> None:
        selected = [
            {
                "return_3m_pct": 1.2,
                "return_6m_pct": 0.5,
                "return_12m_pct": 0.7,
                "max_drawdown_6m_pct": -6.0,
                "volatility_60d_pct": 18.0,
            }
            for _ in range(5)
        ]

        diagnostic = LongTermResearchService._scenario_recent_diagnostic(
            selected,
            estimated_cost_drag_pct=0.3,
            stress_cost_drag_pct=0.9,
        )
        action = LongTermResearchService._scenario_operator_action(
            selected=selected,
            recent_diagnostic=diagnostic,
            scenario_warnings=[],
            has_review_baseline=True,
        )

        self.assertGreater(diagnostic["stress_net_return_3m_after_cost_pct"], 0.0)
        self.assertLess(diagnostic["stress_net_return_6m_after_cost_pct"], 0.0)
        self.assertLess(diagnostic["stress_net_return_12m_after_cost_pct"], 0.0)
        self.assertIn("cost_stress_6m_negative", diagnostic["warnings"])
        self.assertIn("cost_stress_12m_negative", diagnostic["warnings"])
        self.assertEqual(diagnostic["status"], "weak_watch")
        self.assertIn("cost_stress_fragile", action["reasons"])
        self.assertEqual(action["action"], "hold_off")

    def test_scenario_review_flags_missing_baseline_and_stale_inputs(self) -> None:
        board = self.service.build_board(
            rows=[row("111111", "Stale Co", "software")],
            evidence_items=[],
            research_updated_at="2026-05-10T09:00:00+09:00",
            snapshot_scanned_at="2026-05-20T09:00:00+09:00",
        )

        scenario_review = self.service.build_scenario_review(board)

        self.assertIn("no_review_baseline", scenario_review["global_warnings"])
        self.assertIn("research_stale", scenario_review["global_warnings"])
        self.assertIn("scan_snapshot_stale", scenario_review["global_warnings"])
        self.assertIn("stale_input_paper_only", scenario_review["scenarios"][0]["warnings"])
        self.assertEqual(scenario_review["scenarios"][0]["operator_action"]["action"], "refresh_first")

    def test_scenario_operator_action_requests_review_baseline_before_paper_watch(self) -> None:
        selected = [
            {
                "return_3m_pct": 4.2,
                "return_6m_pct": 8.0,
                "return_12m_pct": 15.0,
                "max_drawdown_6m_pct": -4.0,
                "volatility_60d_pct": 14.0,
            }
            for _ in range(5)
        ]

        diagnostic = LongTermResearchService._scenario_recent_diagnostic(
            selected,
            estimated_cost_drag_pct=0.3,
            stress_cost_drag_pct=0.9,
        )
        action = LongTermResearchService._scenario_operator_action(
            selected=selected,
            recent_diagnostic=diagnostic,
            scenario_warnings=[],
            has_review_baseline=False,
        )

        self.assertEqual(diagnostic["status"], "positive_watch")
        self.assertEqual(action["action"], "save_review_baseline")
        self.assertEqual(action["tone"], "info")
        self.assertIn("no_review_baseline", action["reasons"])
        self.assertFalse(action["order_enabled"])
        self.assertFalse(action["autotrade_eligible"])

    def test_official_event_score_requires_dated_mapped_evidence(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="Official source but missing publication date.",
                source_url="https://kind.krx.co.kr/",
                source_tier="exchange",
                published_at=None,
                affected_sector="semiconductor",
                affected_codes=["005930"],
                confidence=1.0,
            ),
            ResearchEvidence(
                claim="Official source with date and issuer mapping.",
                source_url="https://kind.krx.co.kr/",
                source_tier="exchange",
                published_at="2026-05-21T09:00:00+09:00",
                affected_sector="semiconductor",
                affected_codes=["000660"],
                confidence=1.0,
            ),
        ]

        board = self.service.build_board(
            rows=[
                row("005930", "No Date Event", "semiconductor"),
                row("000660", "Dated Event", "semiconductor"),
            ],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        scored = {item["code"]: item for item in board["candidates"]}
        evidence_by_claim = {item["claim"]: item for item in board["evidence"]}
        self.assertTrue(evidence_by_claim["Official source but missing publication date."]["score_eligible"])
        self.assertFalse(evidence_by_claim["Official source but missing publication date."]["score_input_ready"])
        self.assertEqual(evidence_by_claim["Official source but missing publication date."]["score_block_reason"], "missing_published_at")
        self.assertTrue(evidence_by_claim["Official source with date and issuer mapping."]["score_input_ready"])
        self.assertEqual(scored["005930"]["official_event_score"], 0.0)
        self.assertIn("missing_published_at", scored["005930"]["watch_reason"])
        self.assertGreater(scored["000660"]["official_event_score"], 0.0)

    def test_stale_official_event_is_watch_context_not_score_input(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="Old official issuer event should be reviewed but not scored.",
                source_url="https://kind.krx.co.kr/",
                source_tier="exchange",
                published_at="2025-01-01T09:00:00+09:00",
                affected_sector="semiconductor",
                affected_codes=["005930"],
                confidence=1.0,
            )
        ]

        board = self.service.build_board(
            rows=[row("005930", "Old Event Co", "semiconductor")],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        evidence_item = board["evidence"][0]
        candidate = board["candidates"][0]
        self.assertTrue(evidence_item["score_eligible"])
        self.assertFalse(evidence_item["score_input_ready"])
        self.assertEqual(evidence_item["score_block_reason"], "official_event_stale")
        self.assertGreater(evidence_item["score_input_age_days"], 180.0)
        self.assertEqual(candidate["official_event_score"], 0.0)
        self.assertIn("official_event_stale", candidate["watch_reason"])
        self.assertEqual(board["portfolio_review"]["source_quality"]["score_block_reason_counts"]["official_event_stale"], 1)

    def test_v2_taxonomy_exposes_industry_subindustry_value_chain_and_theme_context(self) -> None:
        with TemporaryDirectory() as tmp:
            taxonomy_path = f"{tmp}/taxonomy_v2.json"
            with open(taxonomy_path, "w", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {
                            "schema_version": 2,
                            "industries": [
                                {
                                    "industry_key": "ai_infra",
                                    "industry": "AI 인프라",
                                    "sub_industries": [
                                        {
                                            "sub_industry_key": "power_infra",
                                            "sub_industry": "전력 인프라",
                                            "sector_keys": ["power_grid"],
                                            "value_chains": [
                                                {
                                                    "value_chain_key": "transformer",
                                                    "value_chain": "변압기",
                                                    "sector_keys": ["power_grid"],
                                                    "theme_ids": ["ai_power_grid"],
                                                }
                                            ],
                                        }
                                    ],
                                }
                            ],
                            "sector_aliases": {
                                "power_grid": {
                                    "sector": "power_grid",
                                    "industry": "AI 인프라",
                                    "sub_industry": "전력 인프라",
                                    "value_chain": "변압기",
                                    "theme_tags": ["ai_power_grid"],
                                    "source": "manual_alias",
                                    "confidence": 0.92,
                                }
                            },
                        },
                        ensure_ascii=False,
                    )
                )
            write_daily_cache(tmp, "111111")
            service = LongTermResearchService(daily_cache_dir=tmp, taxonomy_path=taxonomy_path, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[row("111111", "Grid Infra Co", "power_grid")],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        self.assertEqual(candidate["industry"], "AI 인프라")
        self.assertEqual(candidate["sub_industry"], "전력 인프라")
        self.assertEqual(candidate["value_chain"], "변압기")
        self.assertEqual(candidate["classification_confidence"], 0.92)
        self.assertEqual(candidate["classification_review_reason"], "")
        self.assertIn("ai_power_grid", candidate["linked_themes"])
        self.assertEqual(board["taxonomy"]["schema_version"], 2)
        self.assertEqual(board["taxonomy"]["industries"][0]["industry"], "AI 인프라")

    def test_v2_taxonomy_rolls_candidate_metrics_into_hierarchy_nodes(self) -> None:
        with TemporaryDirectory() as tmp:
            taxonomy_path = f"{tmp}/taxonomy_tree.json"
            with open(taxonomy_path, "w", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {
                            "schema_version": 2,
                            "industries": [
                                {
                                    "industry_key": "space_aerospace",
                                    "industry": "우주항공",
                                    "sub_industries": [
                                        {
                                            "sub_industry_key": "rocket_launch",
                                            "sub_industry": "발사체/로켓",
                                            "sector_keys": ["space_rocket"],
                                            "value_chains": [
                                                {
                                                    "value_chain_key": "rocket_engine",
                                                    "value_chain": "엔진",
                                                    "sector_keys": ["space_rocket"],
                                                    "theme_ids": ["space_rocket"],
                                                }
                                            ],
                                        }
                                    ],
                                }
                            ],
                            "sector_aliases": {
                                "space_rocket": {
                                    "sector": "space_rocket",
                                    "industry": "우주항공",
                                    "sub_industry": "발사체/로켓",
                                    "value_chain": "엔진",
                                    "theme_tags": ["space_rocket"],
                                    "source": "manual_alias",
                                    "confidence": 0.93,
                                }
                            },
                        },
                        ensure_ascii=False,
                    )
                )
            write_daily_cache(tmp, "333333")
            service = LongTermResearchService(daily_cache_dir=tmp, taxonomy_path=taxonomy_path, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[row("333333", "Rocket Engine Co", "space_rocket", rs_score=82.0, gap20=4.0, gap60=8.0)],
                evidence_items=[
                    ResearchEvidence(
                        claim="Official launch contract.",
                        source_url="https://kind.krx.co.kr/disclosure/rocket",
                        source_tier="exchange",
                        published_at="2026-05-22T09:00:00+09:00",
                        affected_sector="space_rocket",
                        affected_industries=["우주항공"],
                        affected_sub_industries=["발사체/로켓"],
                        affected_themes=["space_rocket"],
                        affected_codes=["333333"],
                        confidence=0.95,
                        theme_type="contract_order_theme",
                    )
                ],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        industry = board["taxonomy"]["industries"][0]
        sub = industry["sub_industries"][0]
        chain = sub["value_chains"][0]
        self.assertEqual(candidate["score_state"], "score_input_ready")
        self.assertEqual(industry["candidate_count"], 1)
        self.assertEqual(sub["candidate_count"], 1)
        self.assertEqual(chain["candidate_count"], 1)
        self.assertEqual(chain["official_evidence_count"], 1)
        self.assertEqual(chain["watch_evidence_count"], 0)
        self.assertEqual(chain["score_state_counts"]["score_input_ready"], 1)
        self.assertIn("space_rocket", chain["linked_theme_ids"])
        self.assertIn("333333", chain["sample_codes"])

    def test_v2_evidence_gate_blocks_news_political_and_missing_mapping_items(self) -> None:
        evidence = [
            ResearchEvidence(
                claim="Official policy with issuer mapping.",
                source_url="https://kind.krx.co.kr/disclosure/space",
                source_tier="exchange",
                published_at="2026-05-21T09:00:00+09:00",
                affected_industries=["우주항공"],
                affected_sub_industries=["발사체/로켓"],
                affected_themes=["space_rocket"],
                affected_codes=["005930"],
                confidence=0.9,
                theme_type="official_policy_theme",
            ),
            ResearchEvidence(
                claim="News-only launch theme.",
                source_url="https://news.example.com/space",
                source_tier="major_news",
                published_at="2026-05-21T09:00:00+09:00",
                affected_industries=["우주항공"],
                affected_sub_industries=["발사체/로켓"],
                affected_themes=["space_rocket"],
                affected_codes=["000660"],
                confidence=0.6,
                theme_type="news_watch_theme",
                watch_reason="News-only watch theme",
            ),
            ResearchEvidence(
                claim="Political talking point only.",
                source_url="https://news.example.com/politics",
                source_tier="major_news",
                published_at="2026-05-21T09:00:00+09:00",
                affected_industries=["방산"],
                affected_sub_industries=["정책"],
                affected_themes=["election_defense"],
                affected_codes=["123456"],
                confidence=0.4,
                theme_type="political_watch_theme",
                watch_reason="Political watch only",
            ),
            ResearchEvidence(
                claim="Official but missing mapping.",
                source_url="https://kind.krx.co.kr/disclosure/no-map",
                source_tier="exchange",
                published_at="2026-05-21T09:00:00+09:00",
                confidence=0.8,
                theme_type="contract_order_theme",
            ),
        ]

        board = self.service.build_board(
            rows=[
                row("005930", "Rocket Co", "space_rocket"),
                row("000660", "News Co", "space_rocket"),
                row("123456", "Politics Co", "defense"),
            ],
            evidence_items=evidence,
            snapshot_scanned_at="2026-05-24T09:00:00+09:00",
        )

        evidence_by_claim = {item["claim"]: item for item in board["evidence"]}
        self.assertTrue(evidence_by_claim["Official policy with issuer mapping."]["score_input_ready"])
        self.assertEqual(evidence_by_claim["Official policy with issuer mapping."]["blocked_reasons"], [])
        self.assertFalse(evidence_by_claim["News-only launch theme."]["score_input_ready"])
        self.assertIn("watch_only_news", evidence_by_claim["News-only launch theme."]["blocked_reasons"])
        self.assertFalse(evidence_by_claim["Political talking point only."]["score_input_ready"])
        self.assertIn("political_or_rumor_theme", evidence_by_claim["Political talking point only."]["blocked_reasons"])
        self.assertFalse(evidence_by_claim["Official but missing mapping."]["score_input_ready"])
        self.assertIn("missing_affected_mapping", evidence_by_claim["Official but missing mapping."]["blocked_reasons"])
        candidate_by_code = {item["code"]: item for item in board["candidates"]}
        self.assertGreater(candidate_by_code["005930"]["official_event_score"], 0.0)
        self.assertEqual(candidate_by_code["000660"]["official_event_score"], 0.0)
        self.assertEqual(candidate_by_code["123456"]["official_event_score"], 0.0)
        self.assertEqual(candidate_by_code["005930"]["score_state"], "score_input_ready")
        self.assertEqual(candidate_by_code["000660"]["score_state"], "watch_only")
        self.assertEqual(candidate_by_code["123456"]["score_state"], "watch_only")

    def test_issue_policy_promotes_direct_mapping_and_blocks_value_chain_mapping_from_score_input(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "005930")
            write_daily_cache(tmp, "000660")
            policy_path = Path(tmp) / "issue_policy.json"
            policy_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "source_classes": [
                            {"source_class": "official_policy", "score_candidate_eligible": True},
                            {"source_class": "official_contract", "score_candidate_eligible": True},
                            {"source_class": "issuer_event", "score_candidate_eligible": True},
                            {"source_class": "sector_news", "score_candidate_eligible": False},
                            {"source_class": "rumor_watch", "score_candidate_eligible": False},
                        ],
                        "mapping_tiers": [
                            {"mapping_tier": "direct_beneficiary", "score_input_review_eligible": True},
                            {"mapping_tier": "value_chain_beneficiary", "score_input_review_eligible": False},
                            {"mapping_tier": "reference_only", "score_input_review_eligible": False},
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            service = LongTermResearchService(
                daily_cache_dir=tmp,
                issue_policy_path=policy_path,
                now_provider=lambda: self.now,
            )

            board = service.build_board(
                rows=[
                    row("005930", "Direct Beneficiary", "semiconductor"),
                    row("000660", "Value Chain Beneficiary", "semiconductor"),
                ],
                evidence_items=[
                    ResearchEvidence(
                        claim="Direct issuer-linked official contract.",
                        source_url="https://kind.krx.co.kr/disclosure/direct",
                        source_tier="exchange",
                        published_at="2026-05-21T09:00:00+09:00",
                        affected_themes=["ai_power_grid"],
                        affected_codes=["005930"],
                        confidence=0.9,
                        source_class="official_contract",
                        theme_type="contract_order_theme",
                        mapping_tier="direct_beneficiary",
                    ),
                    ResearchEvidence(
                        claim="Value-chain supplier mention only.",
                        source_url="https://kind.krx.co.kr/disclosure/value-chain",
                        source_tier="exchange",
                        published_at="2026-05-21T09:30:00+09:00",
                        affected_themes=["ai_power_grid"],
                        affected_codes=["000660"],
                        reference_codes=["000660"],
                        confidence=0.8,
                        source_class="official_contract",
                        theme_type="contract_order_theme",
                        mapping_tier="value_chain_beneficiary",
                    ),
                ],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        evidence_by_claim = {item["claim"]: item for item in board["evidence"]}
        self.assertTrue(evidence_by_claim["Direct issuer-linked official contract."]["score_input_ready"])
        self.assertFalse(evidence_by_claim["Value-chain supplier mention only."]["score_input_ready"])
        self.assertIn("mapping_tier_not_direct", evidence_by_claim["Value-chain supplier mention only."]["blocked_reasons"])
        candidate_by_code = {item["code"]: item for item in board["candidates"]}
        self.assertEqual(candidate_by_code["005930"]["score_state"], "score_input_ready")
        self.assertEqual(candidate_by_code["005930"]["official_mapping_tier"], "direct_beneficiary")
        self.assertEqual(candidate_by_code["000660"]["score_state"], "official_but_not_ready")
        self.assertEqual(candidate_by_code["000660"]["official_event_score"], 0.0)
        self.assertIn("value_chain_beneficiary", candidate_by_code["000660"]["matched_mapping_tiers"])
        theme_map_by_id = {item["theme_id"]: item for item in board["theme_map"]["themes"]}
        self.assertEqual(theme_map_by_id["ai_power_grid"]["mapping_tier_counts"]["direct_beneficiary"], 1)
        self.assertEqual(theme_map_by_id["ai_power_grid"]["mapping_tier_counts"]["value_chain_beneficiary"], 1)

    def test_low_classification_confidence_blocks_rank_eligibility(self) -> None:
        with TemporaryDirectory() as tmp:
            taxonomy_path = f"{tmp}/taxonomy_low_conf.json"
            with open(taxonomy_path, "w", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {
                            "schema_version": 2,
                            "sector_aliases": {
                                "ambiguous_group": {
                                    "sector": "ambiguous_group",
                                    "industry": "모호 산업",
                                    "sub_industry": "불명 세부",
                                    "value_chain": "검토 필요",
                                    "source": "manual_alias",
                                    "confidence": 0.41,
                                }
                            },
                        },
                        ensure_ascii=False,
                    )
                )
            write_daily_cache(tmp, "222222")
            service = LongTermResearchService(daily_cache_dir=tmp, taxonomy_path=taxonomy_path, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[row("222222", "Ambiguous Co", "ambiguous_group")],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        self.assertTrue(candidate["score_blocked"])
        self.assertFalse(candidate["rank_eligible"])
        self.assertEqual(candidate["classification_review_reason"], "low_classification_confidence")
        self.assertEqual(candidate["score_block_reason"], "classification_confidence_block")
        self.assertEqual(candidate["score_state"], "data_check")

    def test_snapshot_review_required_blocks_longterm_candidate_even_with_taxonomy_match(self) -> None:
        candidate_row = row("333333", "Auto Parts Co", "auto")
        candidate_row.industry = "자동차 부품"
        candidate_row.sub_industry = "EV Components"
        candidate_row.taxonomy_resolution_review_required = True

        self.service.taxonomy = {
            "sector_aliases": {
                "auto": {
                    "sector": "auto",
                    "industry_group": "자동차",
                    "confidence": 0.9,
                }
            },
            "industries": [
                {
                    "industry": "자동차",
                    "industry_key": "auto",
                    "sector_keys": ["auto"],
                    "sub_industries": [
                        {
                            "sub_industry": "EV Components",
                            "sub_industry_key": "EV Components",
                            "sector_keys": ["auto"],
                            "value_chains": [
                                {
                                    "value_chain": "Chassis",
                                    "value_chain_key": "Chassis",
                                    "codes": ["333333"],
                                }
                            ],
                        }
                    ],
                }
            ],
        }

        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "333333", days=270)
            self.service.daily_cache_dir = Path(tmp)
            board = self.service.build_board(
                rows=[candidate_row],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        candidate = board["candidates"][0]
        self.assertTrue(candidate["score_blocked"])
        self.assertEqual(candidate["review_bucket"], "data_check")
        self.assertIn("manual_review_required", candidate["risk_flags"])

    def test_normalize_review_entry_backfills_legacy_identity_and_snapshot_returns(self) -> None:
        normalized = self.service.normalize_review_entry(
            {
                "order_enabled": True,
                "autotrade_eligible": True,
                "trade_plan": {"unexpected": True},
                "candidates": [
                    {
                        "code": "123456",
                        "name": "Legacy Co",
                        "return_3m_pct": 4.2,
                        "return_6m_pct": 8.4,
                        "return_12m_pct": 12.6,
                        "order_enabled": True,
                        "autotrade_eligible": True,
                        "trade_plan": {"unexpected": True},
                    }
                ],
            }
        )

        self.assertTrue(normalized["review_id"].endswith("-legacy"))
        self.assertTrue(normalized["created_at"])
        self.assertFalse(normalized["order_enabled"])
        self.assertFalse(normalized["autotrade_eligible"])
        self.assertNotIn("trade_plan", normalized)
        self.assertEqual(normalized["candidates"][0]["return_3m_pct"], 4.2)
        self.assertFalse(normalized["candidates"][0]["order_enabled"])
        self.assertNotIn("trade_plan", normalized["candidates"][0])
        outcome = self.service.evaluate_review_outcomes(normalized)
        self.assertIsInstance(outcome["review_id"], str)
        self.assertIsInstance(outcome["created_at"], str)

    def test_normalize_review_entry_keeps_benchmark_readiness_research_only(self) -> None:
        normalized = self.service.normalize_review_entry(
            {
                "review_id": "legacy-benchmark",
                "created_at": "2026-05-24T09:00:00+09:00",
                "benchmark_readiness": {
                    "strategy_scope": "bad_scope",
                    "order_enabled": True,
                    "autotrade_eligible": True,
                    "default_benchmark": {
                        "code": "KOSPI",
                        "label": "KOSPI",
                        "available": "false",
                    },
                    "sector_benchmarks": [
                        {
                            "code": "KRX_SOFTWARE",
                            "label": "KRX Software",
                            "available": "true",
                            "relevant": "true",
                        }
                    ],
                    "sector_total_count": 1,
                    "sector_available_count": 1,
                    "sector_missing_count": 0,
                    "warnings": ["legacy_warning"],
                },
                "capture_readiness": {
                    "strategy_scope": "bad_scope",
                    "order_enabled": True,
                    "autotrade_eligible": True,
                    "status": "hold_off",
                    "recommended_action": "collect_more_eligible_candidates",
                    "label": "legacy",
                    "tone": "danger",
                    "eligible_candidate_count": 0,
                    "minimum_candidate_count_for_gate": 5,
                    "score_input_ready_count": 0,
                    "missing_benchmark_count": 2,
                    "warnings": ["legacy_warning"],
                },
            }
        )

        readiness = normalized["benchmark_readiness"]
        self.assertEqual(readiness["strategy_scope"], "longterm_research_only")
        self.assertFalse(readiness["order_enabled"])
        self.assertFalse(readiness["autotrade_eligible"])
        self.assertFalse(readiness["default_benchmark"]["available"])
        self.assertTrue(readiness["sector_benchmarks"][0]["available"])
        self.assertTrue(readiness["sector_benchmarks"][0]["relevant"])
        self.assertIn("legacy_warning", readiness["warnings"])
        capture_readiness = normalized["capture_readiness"]
        self.assertEqual(capture_readiness["strategy_scope"], "longterm_research_only")
        self.assertFalse(capture_readiness["order_enabled"])
        self.assertFalse(capture_readiness["autotrade_eligible"])
        self.assertEqual(capture_readiness["status"], "hold_off")
        self.assertEqual(capture_readiness["label"], "legacy")
        self.assertEqual(capture_readiness["tone"], "danger")

    def test_paper_validation_gate_blocks_until_monthly_baselines_exist(self) -> None:
        gate = self.service.build_paper_validation_gate({"schema_version": 1, "reviews": []})

        self.assertEqual(gate["promotion_status"], "collect_monthly_baselines")
        self.assertIn("insufficient_monthly_baselines", gate["blockers"])
        self.assertTrue(gate["paper_only"])
        self.assertFalse(gate["order_enabled"])
        self.assertFalse(gate["autotrade_eligible"])
        self.assertFalse(gate["live_trading_approved"])

    def test_paper_validation_gate_requires_unique_review_months(self) -> None:
        reviews = [
            {
                "review_id": f"dup-{index}",
                "created_at": f"2026-01-0{index + 1}T09:00:00+09:00",
                "review_month": "2026-01",
                "candidates": [
                    {
                        "code": f"7{index}{candidate:04d}",
                        "official_evidence_count": 1,
                        "official_evidence_tier": "code",
                        "score_state": "score_input_ready",
                        "review_bucket": "watch_review",
                    }
                    for candidate in range(6)
                ],
                "outcome": {
                    "candidate_count": 6,
                    "outcome_excluded_count": 0,
                    "horizons": {
                        "3m": {
                            "status": "available",
                            "paper_verdict": "benchmark_positive_watch",
                            "excess_return_pct": 2.4,
                            "hurdle_adjusted_excess_return_pct": 1.4,
                            "hit_rate_pct": 66.7,
                        }
                    },
                    "candidates": [
                        {
                            "code": f"7{index}{candidate:04d}",
                            "score_state": "score_input_ready",
                            "official_evidence_count": 1,
                            "official_evidence_tier": "code",
                            "horizons": {
                                "3m": {
                                    "status": "available",
                                    "days": 63,
                                    "return_pct": 6.0,
                                    "benchmark_return_pct": 2.0,
                                    "excess_return_pct": 4.0,
                                    "hurdle_adjusted_excess_return_pct": 3.0,
                                }
                            },
                        }
                        for candidate in range(6)
                    ],
                },
            }
            for index in range(3)
        ]

        gate = self.service.build_paper_validation_gate({"schema_version": 1, "reviews": reviews})

        self.assertEqual(gate["promotion_status"], "collect_monthly_baselines")
        self.assertIn("insufficient_monthly_baselines", gate["blockers"])
        self.assertEqual(gate["metrics"]["raw_review_count"], 3)
        self.assertEqual(gate["metrics"]["baseline_count"], 1)
        self.assertEqual(gate["metrics"]["unique_review_month_count"], 1)
        self.assertIn("duplicate_review_month_entries", gate["warnings"])
        self.assertFalse(gate["live_trading_approved"])

    def test_paper_validation_gate_requires_benchmark_positive_paper_edge(self) -> None:
        reviews = [
            {
                "review_id": f"weak-{index}",
                "created_at": f"2026-0{index + 1}-01T09:00:00+09:00",
                "review_month": f"2026-0{index + 1}",
                "candidates": [
                    {
                        "code": f"1{index}{candidate:04d}",
                        "official_evidence_count": 1,
                        "official_evidence_tier": "code",
                        "score_state": "score_input_ready",
                        "review_bucket": "watch_review",
                    }
                    for candidate in range(6)
                ],
                "outcome": {
                    "candidate_count": 6,
                    "outcome_excluded_count": 0,
                    "horizons": {
                        "3m": {
                            "status": "available",
                            "paper_verdict": "benchmark_weak_watch",
                            "excess_return_pct": -1.2,
                            "hurdle_adjusted_excess_return_pct": -2.2,
                            "hit_rate_pct": 33.3,
                        }
                    },
                },
            }
            for index in range(3)
        ]

        gate = self.service.build_paper_validation_gate({"schema_version": 1, "reviews": reviews})

        self.assertEqual(gate["promotion_status"], "needs_more_paper_edge")
        self.assertIn("paper_edge_not_confirmed", gate["blockers"])
        self.assertIn("too_many_weak_3m_outcomes", gate["blockers"])
        self.assertFalse(gate["live_trading_approved"])

    def test_paper_validation_gate_can_reach_paper_review_candidate_without_live_enable(self) -> None:
        reviews = [
            {
                "review_id": f"pass-{index}",
                "created_at": f"2026-0{index + 1}-01T09:00:00+09:00",
                "review_month": f"2026-0{index + 1}",
                "candidates": [
                    {
                        "code": f"2{index}{candidate:04d}",
                        "official_evidence_count": 1,
                        "official_evidence_tier": "code",
                        "score_state": "score_input_ready",
                        "review_bucket": "watch_review",
                    }
                    for candidate in range(6)
                ],
                "outcome": {
                    "candidate_count": 6,
                    "outcome_excluded_count": 0,
                    "horizons": {
                        "3m": {
                            "status": "available",
                            "paper_verdict": "benchmark_positive_watch",
                            "excess_return_pct": 2.4,
                            "hurdle_adjusted_excess_return_pct": 1.4,
                            "hit_rate_pct": 66.7,
                        },
                        "6m": {"status": "pending", "paper_verdict": "pending"},
                    },
                    "candidates": [
                        {
                            "code": f"2{index}{candidate:04d}",
                            "score_state": "score_input_ready",
                            "official_evidence_count": 1,
                            "official_evidence_tier": "code",
                            "linked_themes": ["ai_power_grid"],
                            "horizons": {
                                "3m": {
                                    "status": "available",
                                    "days": 63,
                                    "return_pct": 6.0,
                                    "benchmark_return_pct": 2.0,
                                    "excess_return_pct": 4.0,
                                    "hurdle_adjusted_excess_return_pct": 3.0,
                                }
                            },
                        }
                        for candidate in range(6)
                    ],
                },
            }
            for index in range(3)
        ]

        gate = self.service.build_paper_validation_gate({"schema_version": 1, "reviews": reviews})

        self.assertEqual(gate["promotion_status"], "paper_review_candidate")
        self.assertEqual(gate["blockers"], [])
        self.assertEqual(gate["horizons"]["3m"]["available_review_count"], 3)
        self.assertEqual(gate["horizons"]["3m"]["benchmark_positive_count"], 3)
        self.assertIn("six_month_outcomes_not_ready", gate["warnings"])
        self.assertEqual(gate["maturity"]["stage"], "three_month_checkpoint")
        self.assertTrue(gate["policy"]["requires_6m_before_live_review"])
        self.assertTrue(gate["paper_only"])
        self.assertFalse(gate["order_enabled"])
        self.assertFalse(gate["autotrade_eligible"])
        self.assertFalse(gate["live_trading_approved"])

    def test_paper_validation_gate_requires_score_input_ready_edge(self) -> None:
        reviews = [
            {
                "review_id": f"slice-{index}",
                "created_at": f"2026-0{index + 1}-01T09:00:00+09:00",
                "review_month": f"2026-0{index + 1}",
                "outcome": {
                    "candidate_count": 6,
                    "outcome_excluded_count": 0,
                    "horizons": {
                        "3m": {
                            "status": "available",
                            "paper_verdict": "benchmark_positive_watch",
                            "excess_return_pct": 2.4,
                            "hurdle_adjusted_excess_return_pct": 1.4,
                            "hit_rate_pct": 66.7,
                        }
                    },
                    "candidates": [
                        *[
                            {
                                "code": f"3{index}{candidate:04d}",
                                "score_state": "score_input_ready",
                                "official_evidence_count": 1,
                                "official_evidence_tier": "code",
                                "horizons": {
                                    "3m": {
                                        "status": "available",
                                        "days": 63,
                                        "return_pct": 0.0,
                                        "benchmark_return_pct": 2.0,
                                        "excess_return_pct": -2.0,
                                        "hurdle_adjusted_excess_return_pct": -3.0,
                                    }
                                },
                            }
                            for candidate in range(3)
                        ],
                        *[
                            {
                                "code": f"4{index}{candidate:04d}",
                                "score_state": "watch_only",
                                "official_evidence_count": 0,
                                "official_evidence_tier": "theme",
                                "horizons": {
                                    "3m": {
                                        "status": "available",
                                        "days": 63,
                                        "return_pct": 8.0,
                                        "benchmark_return_pct": 2.0,
                                        "excess_return_pct": 6.0,
                                        "hurdle_adjusted_excess_return_pct": 5.0,
                                    }
                                },
                            }
                            for candidate in range(3)
                        ],
                    ],
                },
            }
            for index in range(3)
        ]

        gate = self.service.build_paper_validation_gate({"schema_version": 1, "reviews": reviews})

        self.assertEqual(gate["promotion_status"], "needs_more_paper_edge")
        self.assertIn("score_input_ready_edge_not_confirmed", gate["blockers"])
        self.assertNotIn("paper_edge_not_confirmed", gate["blockers"])
        self.assertFalse(gate["live_trading_approved"])

    def test_paper_validation_gate_aggregates_segment_outcomes_for_validation_review(self) -> None:
        with TemporaryDirectory() as tmp:
            benchmark_closes = [100.0] * 80
            benchmark_closes[21] = 101.0
            benchmark_closes[63] = 102.0
            write_daily_cache_from_closes(tmp, "KOSPI", benchmark_closes, start="2026-02-15")
            winner_closes = [100.0] * 80
            winner_closes[21] = 108.0
            winner_closes[63] = 112.0
            write_daily_cache_from_closes(tmp, "661001", winner_closes, start="2026-02-15")
            watcher_closes = [100.0] * 80
            watcher_closes[21] = 97.0
            watcher_closes[63] = 99.0
            write_daily_cache_from_closes(tmp, "661002", watcher_closes, start="2026-02-15")
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)
            review = {
                "review_id": "2026-02-validation-segment",
                "review_month": "2026-02",
                "created_at": "2026-02-15T09:00:00+09:00",
                "candidates": [
                    {
                        "code": "661001",
                        "name": "Transformer Lead",
                        "base_close": 100.0,
                        "industry": "AI Infra",
                        "sub_industry": "Power Infrastructure",
                        "value_chain": "Transformer",
                        "linked_themes": ["ai_power_grid"],
                        "score_state": "score_input_ready",
                        "review_bucket": "watch_review",
                    },
                    {
                        "code": "661002",
                        "name": "Cooling Watch",
                        "base_close": 100.0,
                        "industry": "AI Infra",
                        "sub_industry": "Cooling",
                        "value_chain": "Thermal",
                        "linked_themes": ["ai_cooling"],
                        "score_state": "watch_only",
                        "review_bucket": "watch_review",
                    },
                ],
            }

            gate = service.build_paper_validation_gate({"reviews": [review]})

        theme_rows = {row["key"]: row for row in gate["segment_outcomes"]["by_theme"]["rows"]}
        score_rows = {row["key"]: row for row in gate["segment_outcomes"]["by_score_state"]["rows"]}
        self.assertIn("ai_power_grid", theme_rows)
        self.assertIn("score_input_ready", score_rows)
        self.assertEqual(theme_rows["ai_power_grid"]["horizons"]["1m"]["avg_return_pct"], 8.0)
        self.assertTrue(gate["segment_outcomes"]["by_theme"]["overlap_allowed"])
        self.assertFalse(gate["order_enabled"])
        self.assertFalse(gate["autotrade_eligible"])
        self.assertFalse(gate["live_trading_approved"])

    def test_paper_validation_gate_warns_when_score_input_evidence_has_no_issuer_link(self) -> None:
        reviews = [
            {
                "review_id": f"tier-{index}",
                "created_at": f"2026-0{index + 1}-01T09:00:00+09:00",
                "review_month": f"2026-0{index + 1}",
                "candidates": [
                    {
                        "code": f"8{index}{candidate:04d}",
                        "official_evidence_count": 1,
                        "official_evidence_tier": "theme",
                        "score_state": "score_input_ready",
                        "review_bucket": "watch_review",
                    }
                    for candidate in range(6)
                ],
                "outcome": {
                    "candidate_count": 6,
                    "outcome_excluded_count": 0,
                    "horizons": {
                        "3m": {
                            "status": "available",
                            "paper_verdict": "benchmark_positive_watch",
                            "excess_return_pct": 2.4,
                            "hurdle_adjusted_excess_return_pct": 1.4,
                            "hit_rate_pct": 66.7,
                        },
                        "6m": {"status": "pending", "paper_verdict": "pending"},
                    },
                    "candidates": [
                        {
                            "code": f"8{index}{candidate:04d}",
                            "score_state": "score_input_ready",
                            "official_evidence_count": 1,
                            "official_evidence_tier": "theme",
                            "horizons": {
                                "3m": {
                                    "status": "available",
                                    "days": 63,
                                    "return_pct": 6.0,
                                    "benchmark_return_pct": 2.0,
                                    "excess_return_pct": 4.0,
                                    "hurdle_adjusted_excess_return_pct": 3.0,
                                }
                            },
                        }
                        for candidate in range(6)
                    ],
                },
            }
            for index in range(3)
        ]

        gate = self.service.build_paper_validation_gate({"schema_version": 1, "reviews": reviews})

        self.assertEqual(gate["promotion_status"], "paper_review_candidate")
        self.assertEqual(gate["blockers"], [])
        self.assertIn("no_issuer_tier_evidence", gate["warnings"])
        self.assertFalse(gate["live_trading_approved"])


if __name__ == "__main__":
    unittest.main()
