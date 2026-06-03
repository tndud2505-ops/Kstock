from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from domains.longterm.issue_weekly_sync_application import run_weekly_issue_sync
from domains.longterm.research_store_infra import LongTermIssueQueueStore


KST = timezone(timedelta(hours=9))


class _Collector:
    def __init__(self, items):
        self.items = list(items)
        self.calls = []

    def collect(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "collected_at": "2026-05-28T18:10:00+09:00",
            "collector_mode": "rule_based",
            "items": list(self.items),
            "stats": {"theme_news_count": len(self.items), "stock_event_count": 0, "total_count": len(self.items)},
        }


class _Classifier:
    def __init__(self):
        self.calls = []

    def classify_issue(self, item):
        self.calls.append(item)
        return {
            "source_class": "sector_news",
            "mapping_tier": "value_chain_beneficiary",
            "theme_id": "defense_export",
            "theme_name": "Defense Export",
            "theme_type": "contract_order_theme",
            "affected_themes": item.get("affected_themes") or ["defense_export"],
            "affected_codes": item.get("affected_codes") or [],
            "reference_codes": [],
            "confidence": 0.62,
            "review_status": "ai_draft",
            "classified_at": "2026-05-28T18:10:05+09:00",
            "watch_reason": "AI draft classification; operator approval required before promotion.",
            "research_note": str(item.get("summary") or ""),
        }


class _OfficialClassifier(_Classifier):
    def classify_issue(self, item):
        self.calls.append(item)
        return {
            "source_class": "issuer_event",
            "mapping_tier": "value_chain_beneficiary",
            "news_topic_id": "issuer_filing_official",
            "news_topic_name": "Issuer filing / disclosure",
            "bridge_path": [
                "source:disclosure",
                "topic:issuer_filing_official",
                "industry:Disclosure",
                "sub:Filing",
            ],
            "affected_codes": item.get("affected_codes") or ["005930"],
            "affected_industries": ["Disclosure"],
            "affected_sub_industries": ["Filing"],
            "reference_codes": [],
            "confidence": 0.88,
            "review_status": "ai_draft",
            "classified_at": "2026-05-28T18:10:05+09:00",
            "watch_reason": "AI draft classification; operator approval required before promotion.",
            "research_note": str(item.get("summary") or ""),
        }


class _BlankOfficialClassifier(_Classifier):
    def classify_issue(self, item):
        self.calls.append(item)
        return {
            "mapping_tier": "value_chain_beneficiary",
            "affected_codes": item.get("affected_codes") or ["005930"],
            "reference_codes": [],
            "confidence": 0.88,
            "review_status": "ai_draft",
            "classified_at": "2026-05-28T18:10:05+09:00",
            "watch_reason": "AI draft classification; operator approval required before promotion.",
            "research_note": str(item.get("summary") or ""),
        }


class LongTermIssueWeeklySyncTest(unittest.TestCase):
    def test_run_weekly_issue_sync_collects_classifies_and_updates_state(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            collector = _Collector(
                [
                    {
                        "issue_id": "issue-theme-1",
                        "title": "방산 수출 확대 기대",
                        "summary": "테마 수집 결과",
                        "source_url": "https://news.example.com/defense",
                        "source_tier": "major_news",
                        "affected_themes": ["defense_export"],
                    }
                ]
            )
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
            )

            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["collected_count"], 1)
            self.assertEqual(result["classified_count"], 1)
            self.assertEqual(result["collector"]["scoped_summary"]["collected_count"], 1)
            queue = queue_store.load()
            self.assertEqual(queue["items"][0]["review_status"], "ai_draft")
            self.assertEqual(queue["last_collect_summary"]["collected_count"], 1)
            self.assertTrue(state_path.is_file())

    def test_run_weekly_issue_sync_enables_stock_events_when_codes_are_explicit(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            collector = _Collector([])
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=False,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["status"], "ok")
            self.assertEqual(len(collector.calls), 1)
            self.assertEqual(collector.calls[0]["codes"], ["005930"])
            self.assertFalse(collector.calls[0]["include_theme_news"])
            self.assertTrue(collector.calls[0]["include_stock_events"])

    def test_run_weekly_issue_sync_persists_scoped_collect_summary_for_issuer_clear_official_rows(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            collector = _Collector(
                [
                    {
                        "issue_id": "issue-official-1",
                        "title": "005930 삼성전자 사업보고서 제출",
                        "summary": "issuer-clear filing",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                        "source_tier": "disclosure",
                        "affected_codes": ["005930"],
                    }
                ]
            )
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["collector"]["scoped_summary"]["issuer_clear_visible_count"], 1)
            self.assertEqual(result["collector"]["scoped_summary"]["issuer_clear_exact_code_count"], 1)
            self.assertEqual(result["collector"]["scoped_summary"]["issuer_clear_alias_match_count"], 0)
            self.assertAlmostEqual(result["collector"]["scoped_summary"]["issuer_clear_bridge_rate"], 1.0)
            queue = queue_store.load()
            self.assertEqual(queue["last_collect_summary"]["issuer_clear_exact_code_count"], 1)
            self.assertEqual(queue["last_collect_summary"]["source_counts"]["OpenDART"], 1)

    def test_run_weekly_issue_sync_preserves_official_seed_fields_on_saved_queue_rows(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            collector = _Collector(
                [
                    {
                        "issue_id": "issue-official-seed-1",
                        "title": "Business Report",
                        "claim": "Samsung Electronics Business Report",
                        "summary": "issuer-clear filing",
                        "corp_name": "Samsung Electronics",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                        "source_tier": "disclosure",
                        "affected_codes": ["005930"],
                        "news_topic_id": "issuer_filing_official",
                        "news_topic_name": "Issuer filing / disclosure",
                        "bridge_path": [
                            "source:disclosure",
                            "topic:issuer_filing_official",
                            "industry:Disclosure",
                            "sub:Filing",
                        ],
                    }
                ]
            )
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["status"], "ok")
            queue = queue_store.load()
            row = queue["items"][0]
            self.assertEqual(row["corp_name"], "Samsung Electronics")
            self.assertEqual(row["news_topic_id"], "issuer_filing_official")
            self.assertEqual(row["news_topic_name"], "Issuer filing / disclosure")
            self.assertIn("topic:issuer_filing_official", row["bridge_path"])

    def test_run_weekly_issue_sync_backfills_official_seed_fields_when_classifier_output_is_blank(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            collector = _Collector(
                [
                    {
                        "issue_id": "issue-official-seed-blank",
                        "title": "Business Report",
                        "claim": "Samsung Electronics Business Report",
                        "summary": "issuer-clear filing",
                        "corp_name": "Samsung Electronics",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                        "source_tier": "disclosure",
                        "affected_codes": ["005930"],
                    }
                ]
            )
            classifier = _BlankOfficialClassifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["status"], "ok")
            queue = queue_store.load()
            row = queue["items"][0]
            self.assertEqual(row["source_class"], "issuer_event")
            self.assertEqual(row["news_topic_id"], "issuer_filing_official")
            self.assertEqual(row["news_topic_name"], "Issuer filing / disclosure")
            self.assertIn("topic:issuer_filing_official", row["bridge_path"])
            self.assertEqual(row["mapping_method"], "exact_code")
            self.assertFalse(row["review_required"])

    def test_run_weekly_issue_sync_preserves_explicit_issuer_topic_for_data_krx_saved_rows(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            queue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "issue-krx-explicit-notice-1",
                            "title": "KRX issuer-clear row",
                            "claim": "005930 Samsung Electronics KRX issuer-clear row",
                            "corp_name": "Samsung Electronics",
                            "source_name": "data.krx.co.kr",
                            "source_url": "https://data.krx.co.kr/contents/MDC/STAT/standard/MDCSTAT00001",
                            "source_tier": "exchange",
                            "affected_codes": ["005930"],
                            "news_topic_id": "issuer_notice_official",
                            "news_topic_name": "",
                            "bridge_path": [],
                            "source_class": "",
                            "review_status": "ai_draft",
                            "created_at": "2026-06-01T09:10:00+09:00",
                            "updated_at": "2026-06-01T09:10:00+09:00",
                        }
                    ],
                }
            )

            result = run_weekly_issue_sync(
                collector=_Collector([]),
                classifier=_BlankOfficialClassifier(),
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
            )

            self.assertEqual(result["status"], "ok")
            row = queue_store.load()["items"][0]
            self.assertEqual(row["source_class"], "issuer_event")
            self.assertEqual(row["news_topic_id"], "issuer_notice_official")
            self.assertEqual(row["news_topic_name"], "Issuer notice / exchange disclosure")
            self.assertIn("topic:issuer_notice_official", row["bridge_path"])

    def test_run_weekly_issue_sync_backfills_domain_style_official_source_name_when_classifier_output_is_blank(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            collector = _Collector(
                [
                    {
                        "issue_id": "issue-official-domain-seed-blank",
                        "title": "기업지배구조 보고서 공시",
                        "claim": "삼성전자 기업지배구조 보고서 공시",
                        "summary": "issuer-clear notice",
                        "corp_name": "삼성전자",
                        "source_name": "kind.krx.co.kr",
                        "source_url": "",
                        "source_tier": "disclosure",
                        "affected_codes": ["005930"],
                    }
                ]
            )
            classifier = _BlankOfficialClassifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["status"], "ok")
            row = queue_store.load()["items"][0]
            self.assertEqual(row["source_class"], "issuer_event")
            self.assertEqual(row["news_topic_id"], "issuer_notice_official")
            self.assertEqual(row["news_topic_name"], "Issuer notice / exchange disclosure")
            self.assertIn("topic:issuer_notice_official", row["bridge_path"])
            self.assertEqual(row["mapping_method"], "exact_code")
            self.assertFalse(row["review_required"])

    def test_run_weekly_issue_sync_projects_official_classification_fields_to_saved_queue_rows(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            collector = _Collector(
                [
                    {
                        "issue_id": "issue-official-projection-1",
                        "title": "Business Report",
                        "claim": "Samsung Electronics Business Report",
                        "summary": "issuer-clear filing",
                        "corp_name": "Samsung Electronics",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                        "source_tier": "disclosure",
                        "affected_codes": ["005930"],
                    }
                ]
            )
            classifier = _OfficialClassifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["status"], "ok")
            queue = queue_store.load()
            row = queue["items"][0]
            self.assertEqual(row["source_class"], "issuer_event")
            self.assertEqual(row["news_topic_id"], "issuer_filing_official")
            self.assertEqual(row["news_topic_name"], "Issuer filing / disclosure")
            self.assertIn("topic:issuer_filing_official", row["bridge_path"])

    def test_run_weekly_issue_sync_repairs_existing_saved_official_rows_before_new_collect(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            queue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "issue-existing-official-1",
                            "title": "기업지배구조 보고서 공시",
                            "claim": "삼성전자 기업지배구조 보고서 공시",
                            "summary": "issuer-clear notice",
                            "corp_name": "삼성전자",
                            "source_name": "KIND",
                            "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260601000268",
                            "source_tier": "disclosure",
                            "affected_codes": ["005930"],
                            "review_status": "ai_draft",
                            "source_class": "",
                            "news_topic_id": "",
                            "news_topic_name": "",
                            "bridge_path": [],
                            "mapping_method": "",
                            "mapping_confidence": None,
                            "review_required": None,
                            "created_at": "2026-06-01T09:10:00+09:00",
                            "updated_at": "2026-06-01T09:10:00+09:00",
                        }
                    ],
                }
            )
            collector = _Collector([])
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 6, 2, 18, 10, tzinfo=KST),
                expected_weekday=1,
                save_results=True,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["status"], "ok")
            row = queue_store.load()["items"][0]
            self.assertEqual(row["source_class"], "issuer_event")
            self.assertEqual(row["news_topic_id"], "issuer_notice_official")
            self.assertEqual(row["mapping_method"], "exact_code")
            self.assertEqual(row["entity_match_method"], "explicit_code")
            self.assertFalse(row["review_required"])
            self.assertEqual(row["updated_at"], "2026-06-01T09:10:00+09:00")

    def test_run_weekly_issue_sync_repairs_nested_official_classification_fields_on_saved_rows(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            queue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "issue-existing-official-classification-1",
                            "title": "기업지배구조 보고서 공시",
                            "claim": "삼성전자 기업지배구조 보고서 공시",
                            "summary": "issuer-clear notice",
                            "corp_name": "삼성전자",
                            "source_name": "KIND",
                            "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260601000268",
                            "source_tier": "disclosure",
                            "affected_codes": ["005930"],
                            "review_status": "ai_draft",
                            "source_class": "issuer_event",
                            "news_topic_id": "issuer_notice_official",
                            "news_topic_name": "Issuer notice / exchange disclosure",
                            "bridge_path": ["source:exchange", "topic:issuer_notice_official"],
                            "entity_match_method": "explicit_code",
                            "classification": {
                                "classifier_mode": "heuristic",
                                "review_status": "ai_draft",
                                "source_class": "",
                                "news_topic_id": "",
                                "news_topic_name": "",
                                "bridge_path": [],
                                "entity_match_method": "",
                                "affected_codes": [],
                            },
                            "created_at": "2026-06-01T09:10:00+09:00",
                            "updated_at": "2026-06-01T09:10:00+09:00",
                        }
                    ],
                }
            )
            collector = _Collector([])
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 6, 2, 18, 10, tzinfo=KST),
                expected_weekday=1,
                save_results=True,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["status"], "ok")
            row = queue_store.load()["items"][0]
            self.assertEqual(row["bridge_audit_scope"], "issuer-clear official update")
            self.assertEqual(row["bridge_scope_priority"], "inside initial 90% target")
            self.assertEqual(row["bridge_taxonomy_target"], "disclosure > issuer notice")
            self.assertEqual(row["classification"]["source_class"], "issuer_event")
            self.assertEqual(row["classification"]["news_topic_id"], "issuer_notice_official")
            self.assertEqual(row["classification"]["news_topic_name"], "Issuer notice / exchange disclosure")
            self.assertIn("topic:issuer_notice_official", row["classification"]["bridge_path"])
            self.assertEqual(row["classification"]["bridge_audit_scope"], "issuer-clear official update")
            self.assertEqual(row["classification"]["bridge_scope_priority"], "inside initial 90% target")
            self.assertEqual(row["classification"]["bridge_taxonomy_target"], "disclosure > issuer notice")
            self.assertEqual(row["classification"]["entity_match_method"], "explicit_code")
            self.assertEqual(row["classification"]["affected_codes"], ["005930"])

    def test_run_weekly_issue_sync_repairs_generic_official_directory_entity_provenance(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            queue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "issue-generic-directory-1",
                            "title": "OpenDART는 국내 상장사의 공식 공시 메타데이터와 원문 문서를 제공합니다.",
                            "source_name": "OpenDART",
                            "source_url": "https://opendart.fss.or.kr/intro/main.do",
                            "source_tier": "disclosure",
                            "review_status": "pending",
                            "source_class": "issuer_event",
                            "news_topic_id": "issuer_filing_official",
                            "news_topic_name": "Issuer filing / disclosure",
                            "bridge_path": ["source:disclosure", "topic:issuer_filing_official"],
                            "entity_match_method": "",
                            "classification": {
                                "classifier_mode": "heuristic",
                                "review_status": "pending",
                                "source_class": "",
                                "news_topic_id": "",
                                "news_topic_name": "",
                                "bridge_path": [],
                                "entity_match_method": "",
                                "affected_codes": [],
                            },
                            "created_at": "2026-06-01T09:10:00+09:00",
                            "updated_at": "2026-06-01T09:10:00+09:00",
                        }
                    ],
                }
            )
            collector = _Collector([])
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 6, 2, 18, 10, tzinfo=KST),
                expected_weekday=1,
                save_results=True,
                codes=["005930"],
                include_theme_news=None,
                include_stock_events=None,
            )

            self.assertEqual(result["status"], "ok")
            row = queue_store.load()["items"][0]
            self.assertEqual(row["bridge_audit_scope"], "generic official directory context")
            self.assertEqual(row["bridge_scope_priority"], "outside initial 90% target")
            self.assertEqual(row["entity_match_method"], "source_directory")
            self.assertEqual(row["classification"]["entity_match_method"], "source_directory")

    def test_run_weekly_issue_sync_skips_when_same_day_already_completed(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            state_path.write_text(
                '{"last_run_date":"2026-05-27","last_status":"ok","updated_at":"2026-05-27T18:10:00+09:00"}',
                encoding="utf-8",
            )
            collector = _Collector([])
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 27, 18, 20, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
            )

            self.assertEqual(result["status"], "skipped_already_ran_today")
            self.assertEqual(len(collector.calls), 0)
            self.assertEqual(len(classifier.calls), 0)

    def test_run_weekly_issue_sync_skips_when_wrong_weekday_without_force(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queue_store = LongTermIssueQueueStore(tmp_path / "queue.json")
            state_path = tmp_path / "state.json"
            collector = _Collector([])
            classifier = _Classifier()

            result = run_weekly_issue_sync(
                collector=collector,
                classifier=classifier,
                queue_store=queue_store,
                state_path=state_path,
                now_provider=lambda: datetime(2026, 5, 29, 18, 10, tzinfo=KST),
                expected_weekday=2,
                save_results=True,
            )

            self.assertEqual(result["status"], "skipped_wrong_weekday")
            self.assertEqual(len(collector.calls), 0)


if __name__ == "__main__":
    unittest.main()
