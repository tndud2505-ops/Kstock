from __future__ import annotations

import json
import pickle
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import pandas as pd

from domains.longterm.research_models import ResearchEvidence
from domains.longterm.research_service_application import LongTermResearchService
from domains.longterm.research_store_infra import LongTermIssueQueueStore, LongTermResearchStore, LongTermReviewJournal, LongTermSharedGroupStore
from shared.models.recommendation import RecommendationRowData, RecommendationSnapshot, RecommendationWeights

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_API_SERVER_SPEC = spec_from_file_location("kiwom_api_server_longterm_contract", _API_SERVER_PATH)
if _API_SERVER_SPEC is None or _API_SERVER_SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
api_server = module_from_spec(_API_SERVER_SPEC)
_API_SERVER_SPEC.loader.exec_module(api_server)


def _snapshot() -> RecommendationSnapshot:
    return RecommendationSnapshot(
        scanned_at="2026-05-24T09:00:00+09:00",
        weights=RecommendationWeights(),
        items=[
            RecommendationRowData(
                rank=1,
                total_score=80.0,
                signal_state="BULLISH_CANDIDATE",
                code="005930",
                name="Samsung Electronics",
                group_key="semiconductor",
                pattern_name="fixture",
                pattern_score=60.0,
                rs_score=75.0,
                quality_score=65.0,
                reason="fixture",
                gap20=5.0,
                gap60=12.0,
                atr=3.0,
                vol_ratio=1.3,
            )
        ],
    )


class LongTermApiContractTest(unittest.TestCase):
    def test_api_server_routes_reference_research_shared_service_for_shared_longterm_views(self) -> None:
        content = _API_SERVER_PATH.read_text(encoding="utf-8")
        for token in (
            "def _build_research_shared_service(",
            'def longterm_themes():',
            'def longterm_theme_map():',
            'def longterm_evidence():',
            'def longterm_issue_queue():',
            "shared_state = _build_research_shared_service().load_state()",
        ):
            self.assertIn(token, content)

    def test_issue_queue_normalize_generates_stable_issue_id_from_content(self) -> None:
        first = api_server._normalize_issue_queue_item(
            {
                "title": "Space order",
                "source_url": "https://news.example.com/space-order",
                "published_at": "2026-05-28T09:00:00+09:00",
            },
            now_iso="2026-05-28T10:00:00+09:00",
        )
        second = api_server._normalize_issue_queue_item(
            {
                "title": "Space order",
                "source_url": "https://news.example.com/space-order",
                "published_at": "2026-05-28T09:00:00+09:00",
            },
            now_iso="2026-05-28T18:00:00+09:00",
        )

        self.assertEqual(first["issue_id"], second["issue_id"])
        self.assertTrue(first["issue_id"].startswith("issue-"))

    def test_issue_queue_normalize_coerces_string_lists(self) -> None:
        normalized = api_server._normalize_issue_queue_item(
            {
                "issue_id": "issue-1",
                "title": "Space order",
                "corp_name": "삼성전자",
                "affected_industries": "Aerospace",
                "affected_sub_industries": "Launch Vehicle",
                "affected_themes": "space_rocket",
                "affected_codes": "005930",
                "reference_codes": "000660",
                "seen": True,
                "hidden": True,
            },
            now_iso="2026-05-28T10:00:00+09:00",
        )

        self.assertEqual(normalized["affected_industries"], ["Aerospace"])
        self.assertEqual(normalized["affected_sub_industries"], ["Launch Vehicle"])
        self.assertEqual(normalized["affected_themes"], ["space_rocket"])
        self.assertEqual(normalized["affected_codes"], ["005930"])
        self.assertEqual(normalized["reference_codes"], ["000660"])
        self.assertEqual(normalized["corp_name"], "삼성전자")
        self.assertEqual(normalized["review_status"], "pending")
        self.assertTrue(normalized["seen"])
        self.assertTrue(normalized["hidden"])

    def test_issue_queue_normalize_backfills_official_seed_fields_from_source_identity_when_missing(self) -> None:
        normalized = api_server._normalize_issue_queue_item(
            {
                "issue_id": "issue-official-1",
                "title": "Business Report",
                "claim": "Samsung Electronics Business Report",
                "corp_name": "Samsung Electronics",
                "source_name": "OpenDART",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
                "affected_codes": ["005930"],
                "news_topic_id": "",
                "news_topic_name": "",
                "bridge_path": [],
                "source_class": "",
            },
            now_iso="2026-05-28T10:00:00+09:00",
        )

        self.assertEqual(normalized["source_class"], "issuer_event")
        self.assertEqual(normalized["news_topic_id"], "issuer_filing_official")
        self.assertEqual(normalized["news_topic_name"], "Issuer filing / disclosure")
        self.assertIn("topic:issuer_filing_official", normalized["bridge_path"])
        self.assertEqual(normalized["affected_industries"], ["Disclosure"])
        self.assertEqual(normalized["affected_sub_industries"], ["Filing"])

    def test_issue_queue_normalize_backfills_official_seed_fields_from_domain_style_source_name(self) -> None:
        normalized = api_server._normalize_issue_queue_item(
            {
                "issue_id": "issue-official-domain-1",
                "title": "기업지배구조 보고서 공시",
                "claim": "삼성전자 기업지배구조 보고서 공시",
                "corp_name": "삼성전자",
                "source_name": "kind.krx.co.kr",
                "source_url": "",
                "source_tier": "disclosure",
                "affected_codes": ["005930"],
                "news_topic_id": "",
                "news_topic_name": "",
                "bridge_path": [],
                "source_class": "",
            },
            now_iso="2026-05-28T10:00:00+09:00",
        )

        self.assertEqual(normalized["source_class"], "issuer_event")
        self.assertEqual(normalized["news_topic_id"], "issuer_notice_official")
        self.assertEqual(normalized["news_topic_name"], "Issuer notice / exchange disclosure")
        self.assertIn("topic:issuer_notice_official", normalized["bridge_path"])
        self.assertEqual(normalized["affected_industries"], ["Disclosure"])
        self.assertEqual(normalized["affected_sub_industries"], ["Issuer notice"])

    def test_issue_queue_normalize_preserves_explicit_issuer_topic_for_data_krx_source(self) -> None:
        normalized = api_server._normalize_issue_queue_item(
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
            },
            now_iso="2026-05-28T10:00:00+09:00",
        )

        self.assertEqual(normalized["source_class"], "issuer_event")
        self.assertEqual(normalized["news_topic_id"], "issuer_notice_official")
        self.assertEqual(normalized["news_topic_name"], "Issuer notice / exchange disclosure")
        self.assertIn("topic:issuer_notice_official", normalized["bridge_path"])
        response_item = api_server._issue_response_item(normalized)
        self.assertEqual(response_item["bridge_audit_scope"], "issuer-clear official update")
        self.assertEqual(response_item["bridge_scope_priority"], "inside initial 90% target")

    def test_issue_queue_normalize_backfills_official_mapping_defaults_when_seed_is_exact_code(self) -> None:
        normalized = api_server._normalize_issue_queue_item(
            {
                "issue_id": "issue-official-map-1",
                "title": "Business Report",
                "claim": "Samsung Electronics Business Report",
                "corp_name": "Samsung Electronics",
                "source_name": "OpenDART",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?stock_code=005930&rcpNo=20260528000001",
                "source_tier": "disclosure",
                "affected_codes": ["005930"],
                "news_topic_id": "",
                "news_topic_name": "",
                "bridge_path": [],
                "source_class": "",
                "mapping_method": "",
            },
            now_iso="2026-05-28T10:00:00+09:00",
        )

        self.assertEqual(normalized["mapping_method"], "exact_code")
        self.assertFalse(normalized["review_required"])

    def test_issue_queue_item_to_evidence_payload_preserves_explicit_issuer_topic_for_data_krx_source(self) -> None:
        payload = api_server._issue_queue_item_to_evidence_payload(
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
                "classification": {"confidence": 0.88},
            }
        )

        self.assertIsNotNone(payload)
        assert payload is not None
        self.assertEqual(payload["source_class"], "issuer_event")
        self.assertEqual(payload["news_topic_id"], "issuer_notice_official")
        self.assertEqual(payload["news_topic_name"], "Issuer notice / exchange disclosure")
        self.assertIn("topic:issuer_notice_official", payload["bridge_path"])
        self.assertEqual(payload["bridge_audit_scope"], "issuer-clear official update")

    def test_load_longterm_issue_queue_payload_persists_official_backfill_for_existing_saved_rows(self) -> None:
        with TemporaryDirectory() as tmp:
            queue_path = Path(tmp) / "queue.json"
            store = LongTermIssueQueueStore(queue_path)
            store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "issue-saved-official-1",
                            "title": "기업지배구조 보고서 공시",
                            "claim": "삼성전자 기업지배구조 보고서 공시",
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

            payload = api_server._load_longterm_issue_queue_payload(store, persist_repairs=True)

            row = payload["items"][0]
            self.assertEqual(row["source_class"], "issuer_event")
            self.assertEqual(row["news_topic_id"], "issuer_notice_official")
            self.assertEqual(row["bridge_audit_scope"], "issuer-clear official update")
            self.assertEqual(row["bridge_scope_priority"], "inside initial 90% target")
            self.assertEqual(row["bridge_taxonomy_target"], "disclosure > issuer notice")
            self.assertEqual(row["mapping_method"], "exact_code")
            self.assertEqual(row["entity_match_method"], "explicit_code")
            self.assertFalse(row["review_required"])
            self.assertEqual(row["updated_at"], "2026-06-01T09:10:00+09:00")
            self.assertEqual(payload["saved_raw_queue_repair_status"]["status"], "persisted")
            self.assertEqual(payload["saved_raw_queue_repair_status"]["repair_needed_count"], 1)
            self.assertEqual(payload["saved_raw_queue_repair_status"]["runtime_repaired_count"], 1)
            self.assertEqual(payload["saved_raw_queue_repair_status"]["missing_scope_count"], 1)
            self.assertEqual(payload["saved_raw_queue_repair_status"]["missing_taxonomy_target_count"], 1)

            saved_row = LongTermIssueQueueStore(queue_path).load()["items"][0]
            self.assertEqual(saved_row["news_topic_id"], "issuer_notice_official")
            self.assertEqual(saved_row["bridge_audit_scope"], "issuer-clear official update")
            self.assertEqual(saved_row["bridge_scope_priority"], "inside initial 90% target")
            self.assertEqual(saved_row["bridge_taxonomy_target"], "disclosure > issuer notice")
            self.assertEqual(saved_row["mapping_method"], "exact_code")

    def test_load_longterm_issue_queue_payload_repairs_nested_official_classification_fields(self) -> None:
        with TemporaryDirectory() as tmp:
            queue_path = Path(tmp) / "queue.json"
            store = LongTermIssueQueueStore(queue_path)
            store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "issue-saved-official-classification-1",
                            "title": "기업지배구조 보고서 공시",
                            "claim": "삼성전자 기업지배구조 보고서 공시",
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

            payload = api_server._load_longterm_issue_queue_payload(store, persist_repairs=True)

            classification = payload["items"][0]["classification"]
            self.assertEqual(classification["source_class"], "issuer_event")
            self.assertEqual(classification["news_topic_id"], "issuer_notice_official")
            self.assertEqual(classification["news_topic_name"], "Issuer notice / exchange disclosure")
            self.assertIn("topic:issuer_notice_official", classification["bridge_path"])
            self.assertEqual(classification["bridge_audit_scope"], "issuer-clear official update")
            self.assertEqual(classification["bridge_scope_priority"], "inside initial 90% target")
            self.assertEqual(classification["bridge_taxonomy_target"], "disclosure > issuer notice")
            self.assertEqual(classification["entity_match_method"], "explicit_code")
            self.assertEqual(classification["affected_codes"], ["005930"])

    def test_load_longterm_issue_queue_payload_reports_file_lock_when_persist_repair_fails(self) -> None:
        with TemporaryDirectory() as tmp:
            queue_path = Path(tmp) / "queue.json"
            store = LongTermIssueQueueStore(queue_path)
            store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "issue-saved-official-lock-1",
                            "title": "기업지배구조 보고서 공시",
                            "claim": "삼성전자 기업지배구조 보고서 공시",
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
                        }
                    ],
                }
            )
            with mock.patch.object(store, "save", side_effect=PermissionError("[WinError 5] access denied")):
                payload = api_server._load_longterm_issue_queue_payload(store, persist_repairs=True)

            self.assertEqual(payload["saved_raw_queue_repair_status"]["status"], "pending_file_lock")
            self.assertEqual(payload["saved_raw_queue_repair_status"]["persist_blocker"], "file_lock")

    def test_longterm_issue_queue_route_merges_saved_raw_queue_repair_status_from_repaired_store(self) -> None:
        shared_state = {
            "issue_queue": {
                "schema_version": 1,
                "items": [
                    {
                        "issue_id": "issue-1",
                        "title": "005930 삼성전자 사업보고서 제출",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                        "review_status": "ai_draft",
                        "classification": {
                            "classifier_mode": "heuristic",
                            "news_topic_id": "issuer_filing_official",
                            "affected_codes": ["005930"],
                            "entity_match_method": "explicit_code",
                            "confidence": 0.92,
                        },
                    }
                ],
            }
        }
        repaired_queue = {
            "schema_version": 1,
            "items": [],
            "saved_raw_queue_repair_status": {
                "status": "pending_file_lock",
                "label": "Runtime repaired, file still locked",
            },
        }

        with (
            mock.patch.object(api_server, "_build_longterm_issue_classifier", return_value=api_server.LongTermIssueClassifier()),
            mock.patch.object(api_server, "_build_research_shared_service") as shared_factory,
            mock.patch.object(api_server, "_build_longterm_issue_queue_store", return_value=object()),
            mock.patch.object(api_server, "_load_longterm_issue_queue_payload", return_value=repaired_queue),
        ):
            shared_factory.return_value.load_state.return_value = shared_state
            response = api_server.longterm_issue_queue()

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["saved_raw_queue_repair_status"]["status"], "pending_file_lock")
        self.assertEqual(response["data"]["saved_raw_queue_repair_status"]["label"], "Runtime repaired, file still locked")

    def test_longterm_issue_queue_route_merges_saved_evidence_repair_status_from_shared_state(self) -> None:
        shared_state = {
            "issue_queue": {
                "schema_version": 1,
                "items": [],
            },
            "saved_evidence_repair_status": {
                "status": "clean",
                "label": "Saved evidence already aligned",
            },
        }

        with (
            mock.patch.object(api_server, "_build_longterm_issue_classifier", return_value=api_server.LongTermIssueClassifier()),
            mock.patch.object(api_server, "_build_research_shared_service") as shared_factory,
        ):
            shared_factory.return_value.load_state.return_value = shared_state
            response = api_server.longterm_issue_queue()

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["saved_evidence_repair_status"]["status"], "clean")
        self.assertEqual(response["data"]["saved_evidence_repair_status"]["label"], "Saved evidence already aligned")

    def test_research_lab_summary_route_merges_saved_raw_queue_repair_status_from_repaired_store(self) -> None:
        shared_state = {
            "event_cache_count": 0,
            "candidates": [],
            "issue_queue": {
                "schema_version": 1,
                "items": [],
            },
        }
        repaired_queue = {
            "schema_version": 1,
            "items": [],
            "saved_raw_queue_repair_status": {
                "status": "clean",
                "label": "Saved raw queue already aligned",
            },
        }

        with (
            mock.patch.object(api_server, "get_snapshot_meta", return_value={"snapshot_updated_at": "2026-06-01T18:00:00+09:00"}),
            mock.patch.object(api_server, "_build_research_shared_service") as shared_factory,
            mock.patch.object(api_server, "build_research_lab_summary", return_value={"operator_views": []}),
            mock.patch.object(api_server, "_build_longterm_issue_classifier", return_value=api_server.LongTermIssueClassifier()),
            mock.patch.object(api_server, "_build_longterm_issue_queue_store", return_value=object()),
            mock.patch.object(api_server, "_load_longterm_issue_queue_payload", return_value=repaired_queue),
        ):
            shared_factory.return_value.load_state.return_value = shared_state
            response = api_server.research_lab_summary()

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["saved_raw_queue_repair_status"]["status"], "clean")
        self.assertEqual(response["data"]["saved_raw_queue_repair_status"]["label"], "Saved raw queue already aligned")

    def test_research_lab_summary_route_merges_saved_evidence_repair_status_from_shared_state(self) -> None:
        shared_state = {
            "event_cache_count": 0,
            "candidates": [],
            "issue_queue": {"schema_version": 1, "items": []},
            "saved_evidence_repair_status": {
                "status": "pending_file_lock",
                "label": "Saved evidence repair pending",
                "persist_blocker": "file_lock",
            },
        }
        repaired_queue = {"schema_version": 1, "items": []}

        with (
            mock.patch.object(api_server, "get_snapshot_meta", return_value={"snapshot_updated_at": "2026-06-01T18:00:00+09:00"}),
            mock.patch.object(api_server, "_build_research_shared_service") as shared_factory,
            mock.patch.object(api_server, "build_research_lab_summary", return_value={"operator_views": []}),
            mock.patch.object(api_server, "_build_longterm_issue_classifier", return_value=api_server.LongTermIssueClassifier()),
            mock.patch.object(api_server, "_build_longterm_issue_queue_store", return_value=object()),
            mock.patch.object(api_server, "_load_longterm_issue_queue_payload", return_value=repaired_queue),
        ):
            shared_factory.return_value.load_state.return_value = shared_state
            response = api_server.research_lab_summary()

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["saved_evidence_repair_status"]["status"], "pending_file_lock")
        self.assertEqual(response["data"]["saved_evidence_repair_status"]["persist_blocker"], "file_lock")

    def test_issue_queue_operator_state_updates_seen_hidden_and_review_status(self) -> None:
        with (
            mock.patch.object(api_server, "_build_longterm_issue_classifier") as classifier_factory,
            mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory,
        ):
            classifier = classifier_factory.return_value
            classifier.classifier_status.return_value = {"mode": "heuristic"}
            store = store_factory.return_value
            store.load.return_value = {
                "schema_version": 1,
                "items": [
                    {
                        "issue_id": "issue-1",
                        "title": "Queued item",
                        "claim": "Queued item",
                        "source_tier": "major_news",
                        "review_status": "ai_draft",
                        "classification": {
                            "theme_id": "power_grid",
                            "affected_industries": ["Power"],
                            "confidence": 0.64,
                        },
                    }
                ],
            }

            payload = api_server.longterm_issue_queue_operator_state(
                api_server._LongTermIssueOperatorStateBody(
                    issue_id="issue-1",
                    seen=True,
                    hidden=True,
                    review_status="operator_review",
                    mapping_audit_status="confirmed_match",
                )
            )

        self.assertTrue(payload["ok"])
        item = payload["data"]["items"][0]
        self.assertTrue(item["seen"])
        self.assertTrue(item["hidden"])
        self.assertEqual(item["review_status"], "operator_review")
        self.assertEqual(item["mapping_audit_status"], "confirmed_match")
        self.assertEqual(item["mapping_method"], "industry_bridge")
        self.assertFalse(item["review_required"])
        self.assertIn("news_topic_id", item)
        self.assertIn("bridge_path", item)
        self.assertEqual(payload["data"]["counts"]["hidden"], 1)
        self.assertEqual(payload["data"]["mapping_audit"]["confirmed_count"], 1)
        self.assertEqual(len(payload["data"]["mapping_audit_history"]), 1)
        self.assertEqual(payload["data"]["mapping_audit_history"][0]["trigger"], "operator_state")
        self.assertEqual(payload["data"]["mapping_audit"]["latest_snapshot_at"], payload["data"]["mapping_audit_history"][0]["captured_at"])
        store.save.assert_called_once()

    def test_issue_queue_response_exposes_mapping_audit_scoreboard(self) -> None:
        with mock.patch.object(
            api_server,
            "_phase1500_progress_snapshot",
            return_value={
                "ready_now_count": 0,
                "blocked_taxonomy_count": 0,
                "blocked_daily_cache_count": 30,
                "remaining_gap_after_ready_now": 500,
                "recommended_batch_key": "daily_cache_prep",
                "recommended_batch_count": 0,
                "recommended_batch_reason": "stabilize the contract fixture baseline before expansion",
            },
        ):
            payload = api_server._longterm_issue_queue_response(
                {
                    "schema_version": 1,
                    "mapping_apply_impact_history": [
                        {
                            "suggestion_type": "industry_override_update",
                            "target_key": "power",
                            "applied_at": "2026-05-30T09:30:00+09:00",
                            "impact_label": "taxonomy_block_reduced",
                            "before": {
                                "ready_now_count": 0,
                                "blocked_taxonomy_count": 2,
                                "blocked_daily_cache_count": 0,
                                "blocked_code_overlap_count": 0,
                                "blocked_codes_without_queue_coverage": 2,
                                "queue_items_touching_blocked_codes": 0,
                                "audited_match_rate": 0.5,
                                "reviewed_coverage_rate": 0.667,
                            },
                            "after": {
                                "ready_now_count": 1,
                                "blocked_taxonomy_count": 1,
                                "blocked_daily_cache_count": 0,
                                "blocked_code_overlap_count": 1,
                                "blocked_codes_without_queue_coverage": 1,
                                "queue_items_touching_blocked_codes": 1,
                                "audited_match_rate": 0.55,
                                "reviewed_coverage_rate": 0.667,
                            },
                            "delta": {
                                "ready_now_count": 1,
                                "blocked_taxonomy_count": -1,
                                "blocked_daily_cache_count": 0,
                                "blocked_code_overlap_count": 1,
                                "blocked_codes_without_queue_coverage": -1,
                                "queue_items_touching_blocked_codes": 1,
                                "audited_match_rate": 0.05,
                                "reviewed_coverage_rate": 0.0,
                            },
                        }
                    ],
                    "mapping_audit_history": [
                        {
                            "captured_at": "2026-05-27T09:00:00+09:00",
                            "trigger": "operator_state",
                            "total_count": 3,
                            "reviewed_count": 2,
                            "unreviewed_count": 1,
                            "confirmed_count": 1,
                            "rejected_count": 1,
                            "needs_taxonomy_update_count": 0,
                            "audited_match_rate": 0.5,
                            "reviewed_coverage_rate": 0.667,
                            "issuer_clear_visible_count": 2,
                            "issuer_clear_exact_code_count": 0,
                            "issuer_clear_alias_match_count": 1,
                            "issuer_clear_still_review_count": 1,
                            "generic_official_count": 0,
                            "issuer_clear_bridge_rate": 0.5,
                            "target_met": False,
                            "phase1500_ready_now_count": 10,
                            "phase1500_blocked_taxonomy_count": 20,
                            "phase1500_blocked_daily_cache_count": 30,
                            "phase1500_remaining_gap_after_ready_now": 490,
                            "playbook_combo_key": "industry_override_update::no_batch",
                            "playbook_status": "suggestion_first",
                            "playbook_expected_ready_now_delta_per_week": 1.0,
                            "playbook_expected_blocked_taxonomy_delta_per_week": -1.0,
                            "playbook_expected_audited_match_rate_delta_avg": 0.05,
                            "playbook_combo_pipeline_key": "industry_override_update::no_batch -> rule_based::heuristic",
                            "playbook_pipeline_key": "rule_based::heuristic",
                            "playbook_expected_pipeline_audited_match_rate": 0.45,
                            "playbook_expected_pipeline_reviewed_coverage_rate": 1.0,
                            "playbook_expected_pipeline_rejection_rate": 0.0,
                            "playbook_expected_pipeline_taxonomy_update_rate": 0.6,
                        }
                    ],
                    "items": [
                        {
                            "issue_id": "issue-1",
                            "title": "Alias matched item",
                            "source_name": "KIND",
                            "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?acptno=1",
                            "collector_mode": "rule_based",
                            "review_status": "operator_review",
                            "mapping_audit_status": "confirmed_match",
                            "classification": {
                                "classifier_mode": "heuristic",
                                "affected_codes": ["015760"],
                                "entity_match_method": "name_alias",
                                "matched_company_aliases": ["한전"],
                                "confidence": 0.83,
                            },
                        },
                        {
                            "issue_id": "issue-2",
                            "title": "Weak bridge item",
                            "source_name": "OpenDART",
                            "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=2",
                            "collector_mode": "rule_based",
                            "review_status": "operator_review",
                            "mapping_audit_status": "rejected_match",
                            "review_required": True,
                            "classification": {
                                "classifier_mode": "openai_compatible",
                                "news_topic_id": "power_grid_expansion",
                                "news_topic_name": "Power Grid Expansion",
                                "matched_aliases": ["전력망"],
                                "bridge_path": ["topic:power_grid_expansion", "industry:Power"],
                                "affected_industries": ["Power"],
                                "confidence": 0.58,
                            },
                        },
                        {
                            "issue_id": "issue-3",
                            "title": "Taxonomy update item",
                            "source_name": "OpenDART",
                            "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=3",
                            "collector_mode": "rule_based",
                            "review_status": "operator_review",
                            "mapping_audit_status": "needs_taxonomy_update",
                            "review_required": True,
                            "classification": {
                                "classifier_mode": "heuristic",
                                "affected_sub_industries": ["변압기"],
                                "confidence": 0.72,
                            },
                        },
                    ],
                },
                api_server.LongTermIssueClassifier(),
            )

        audit = payload["mapping_audit"]
        self.assertEqual(audit["reviewed_count"], 3)
        self.assertEqual(audit["confirmed_count"], 1)
        self.assertEqual(audit["rejected_count"], 1)
        self.assertEqual(audit["needs_taxonomy_update_count"], 1)
        self.assertEqual(audit["unreviewed_count"], 0)
        self.assertAlmostEqual(audit["audited_match_rate"], 1 / 3, places=3)
        self.assertEqual(audit["issuer_clear_visible_count"], 3)
        self.assertEqual(audit["issuer_clear_exact_code_count"], 0)
        self.assertEqual(audit["issuer_clear_alias_match_count"], 1)
        self.assertEqual(audit["issuer_clear_fast_path_pending_count"], 0)
        self.assertEqual(audit["issuer_clear_fast_path_pending_exact_count"], 0)
        self.assertEqual(audit["issuer_clear_fast_path_pending_alias_count"], 0)
        self.assertEqual(audit["issuer_clear_fast_path_pending_topic_breakdown"], {})
        self.assertEqual(audit["issuer_clear_fast_path_confirmed_count"], 1)
        self.assertEqual(audit["issuer_clear_fast_path_confirmed_exact_count"], 0)
        self.assertEqual(audit["issuer_clear_fast_path_confirmed_alias_count"], 1)
        self.assertEqual(audit["issuer_clear_fast_path_confirmed_topic_breakdown"]["issuer_notice_official"]["alias_match"], 1)
        self.assertEqual(audit["issuer_clear_still_review_count"], 2)
        self.assertEqual(audit["issuer_clear_topic_breakdown"]["issuer_notice_official"]["visible"], 1)
        self.assertEqual(audit["issuer_clear_topic_breakdown"]["issuer_notice_official"]["alias_match"], 1)
        self.assertEqual(audit["issuer_clear_topic_breakdown"]["power_grid_expansion"]["visible"], 1)
        self.assertEqual(audit["issuer_clear_topic_breakdown"]["issuer_filing_official"]["visible"], 1)
        self.assertEqual(audit["issuer_clear_topic_breakdown"]["issuer_filing_official"]["still_review"], 1)
        self.assertAlmostEqual(audit["issuer_clear_bridge_rate"], 1 / 3, places=3)
        self.assertEqual(audit["previous_audited_match_rate"], 0.5)
        self.assertEqual(audit["previous_snapshot_at"], "2026-05-27T09:00:00+09:00")
        self.assertAlmostEqual(audit["audited_match_rate_delta"], round((1 / 3) - 0.5, 3), places=3)
        self.assertEqual(len(payload["mapping_audit_history"]), 1)
        self.assertEqual(payload["mapping_audit_history"][0]["phase1500_ready_now_count"], 10)
        self.assertEqual(payload["mapping_audit_history"][0]["phase1500_blocked_taxonomy_count"], 20)
        self.assertEqual(payload["mapping_audit_history"][0]["phase1500_remaining_gap_after_ready_now"], 490)
        self.assertEqual(payload["mapping_audit_history"][0]["issuer_clear_visible_count"], 2)
        self.assertEqual(payload["mapping_audit_history"][0]["issuer_clear_alias_match_count"], 1)
        self.assertEqual(payload["mapping_audit_trend_summary"]["checkpoint_count"], 2)
        self.assertEqual(payload["mapping_audit_trend_summary"]["status"], "mixed")
        self.assertEqual(payload["mapping_audit_trend_summary"]["first"]["phase1500_ready_now_count"], 10)
        self.assertEqual(payload["mapping_audit_trend_summary"]["delta"]["phase1500_ready_now_count"], -10)
        self.assertAlmostEqual(payload["mapping_audit_trend_summary"]["first"]["issuer_clear_bridge_rate"], 0.5, places=3)
        self.assertAlmostEqual(payload["mapping_audit_trend_summary"]["latest"]["issuer_clear_bridge_rate"], 1 / 3, places=3)
        self.assertEqual(payload["mapping_audit_trend_summary"]["delta"]["issuer_clear_visible_count"], 1)
        self.assertEqual(payload["mapping_audit_trend_summary"]["delta"]["issuer_clear_still_review_count"], 1)
        self.assertEqual(payload["operator_weekly_scorecard"]["recent_week_count"], 1)
        self.assertEqual(payload["operator_weekly_scorecard"]["weeks"][0]["mapping_apply_count"], 1)
        self.assertEqual(payload["operator_weekly_scorecard"]["weeks"][0]["top_suggestion_type"], "industry_override_update")
        self.assertEqual(payload["operator_weekly_mix_summary"]["combo_status"], "suggestion_only")
        self.assertEqual(payload["operator_weekly_mix_summary"]["recommended_suggestion_type"], "industry_override_update")
        self.assertEqual(payload["operator_weekly_mix_summary"]["source_week_key"], "2026-W22")
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["leader_count"], 1)
        self.assertTrue(payload["operator_weekly_combo_leaderboard"]["calibration_aware"])
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["best_calibrated_combo_key"], "industry_override_update::no_batch")
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["worst_calibrated_combo_key"], "industry_override_update::no_batch")
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["recommended_combo_key"], "industry_override_update::no_batch")
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["strongest_match_combo_key"], "industry_override_update::no_batch")
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["combos"][0]["suggestion_type"], "industry_override_update")
        self.assertIsNone(payload["operator_weekly_combo_leaderboard"]["combos"][0]["batch_key"])
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["combos"][0]["activity_count"], 1)
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["combos"][0]["latest_calibration_status"], "missed")
        self.assertEqual(payload["operator_weekly_combo_leaderboard"]["combos"][0]["calibration_score"], -2)
        self.assertEqual(payload["operator_weekly_playbook_summary"]["playbook_status"], "suggestion_first")
        self.assertEqual(payload["operator_weekly_playbook_summary"]["recommended_combo_key"], "industry_override_update::no_batch")
        self.assertEqual(payload["operator_weekly_playbook_summary"]["target_mapping_apply_count"], 1)
        self.assertEqual(payload["operator_weekly_playbook_summary"]["target_batch_export_count"], 0)
        self.assertEqual(payload["operator_weekly_playbook_summary"]["target_batch_key"], "daily_cache_prep")
        self.assertEqual(payload["operator_weekly_playbook_summary"]["calibration_status"], "missed")
        self.assertEqual(payload["operator_weekly_playbook_summary"]["calibration_score"], -2)
        self.assertIn("missed", payload["operator_weekly_playbook_summary"]["calibration_note"])
        self.assertEqual(payload["operator_weekly_playbook_calibration_summary"]["status"], "missed")
        self.assertEqual(payload["operator_weekly_playbook_calibration_summary"]["baseline_combo_key"], "industry_override_update::no_batch")
        self.assertEqual(payload["operator_weekly_playbook_calibration_summary"]["expected_ready_now_delta"], 1.0)
        self.assertEqual(payload["operator_weekly_playbook_calibration_summary"]["actual_ready_now_delta"], -10)
        self.assertEqual(payload["mapping_audit_action_summary"]["current_focus"], "raise_match_rate")
        self.assertIn("strongest audited-match lever", payload["mapping_audit_action_summary"]["current_focus_reason"])
        self.assertEqual(payload["mapping_audit_action_summary"]["intake_focus"], "issuer_clear_visible")
        self.assertIn("issuer-clear official rows", payload["mapping_audit_action_summary"]["intake_reason"])
        self.assertIn("Audit the visible issuer-clear rows first", payload["mapping_audit_action_summary"]["intake_next_step"])
        self.assertIsNone(payload["mapping_audit_action_summary"]["fast_path_audit_focus"])
        self.assertIsNone(payload["mapping_audit_action_summary"]["fast_path_audit_reason"])
        self.assertEqual(payload["mapping_audit_action_summary"]["best_ready_now_lever"]["suggestion_type"], "industry_override_update")
        self.assertEqual(payload["mapping_audit_action_summary"]["best_taxonomy_reducer"]["suggestion_type"], "industry_override_update")
        self.assertEqual(payload["mapping_audit_action_summary"]["best_audited_gain_lever"]["suggestion_type"], "industry_override_update")
        self.assertFalse(audit["target_met"])
        method_rows = {row["mapping_method"]: row for row in audit["method_breakdown"]}
        self.assertIn("alias_match", method_rows)
        self.assertIn("industry_bridge", method_rows)
        pipeline_rows = {row["pipeline_key"]: row for row in audit["pipeline_breakdown"]}
        self.assertIn("rule_based::heuristic", pipeline_rows)
        self.assertIn("rule_based::openai_compatible", pipeline_rows)
        self.assertEqual(pipeline_rows["rule_based::heuristic"]["total_count"], 2)
        self.assertEqual(pipeline_rows["rule_based::heuristic"]["confirmed_count"], 1)
        self.assertEqual(pipeline_rows["rule_based::heuristic"]["needs_taxonomy_update_count"], 1)
        self.assertAlmostEqual(pipeline_rows["rule_based::heuristic"]["audited_match_rate"], 0.5, places=3)
        self.assertEqual(pipeline_rows["rule_based::openai_compatible"]["rejected_count"], 1)
        pipeline_summary = payload["operator_pipeline_summary"]
        self.assertEqual(pipeline_summary["current_focus"], "raise_match_rate")
        self.assertEqual(pipeline_summary["pipeline_count"], 2)
        self.assertEqual(pipeline_summary["recommended_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(pipeline_summary["recommended_pipeline_status"], "taxonomy_heavy")
        self.assertEqual(pipeline_summary["best_match_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(pipeline_summary["most_reviewed_pipeline_key"], "rule_based::heuristic")
        self.assertIsNone(pipeline_summary["highest_review_debt_pipeline_key"])
        self.assertEqual(pipeline_summary["highest_taxonomy_pressure_pipeline_key"], "rule_based::heuristic")
        pipeline_summary_rows = {row["pipeline_key"]: row for row in pipeline_summary["pipelines"]}
        self.assertEqual(pipeline_summary_rows["rule_based::heuristic"]["fit_status"], "taxonomy_heavy")
        self.assertEqual(pipeline_summary_rows["rule_based::heuristic"]["unreviewed_count"], 0)
        self.assertAlmostEqual(pipeline_summary_rows["rule_based::heuristic"]["reviewed_coverage_rate"], 1.0, places=3)
        self.assertAlmostEqual(pipeline_summary_rows["rule_based::heuristic"]["rejection_rate"], 0.0, places=3)
        self.assertAlmostEqual(pipeline_summary_rows["rule_based::heuristic"]["taxonomy_update_rate"], 0.5, places=3)
        self.assertEqual(pipeline_summary_rows["rule_based::openai_compatible"]["fit_status"], "needs_review")
        pipeline_leaderboard = payload["operator_weekly_pipeline_leaderboard"]
        self.assertEqual(pipeline_leaderboard["current_focus"], "raise_match_rate")
        self.assertEqual(pipeline_leaderboard["tracked_week_count"], 1)
        self.assertEqual(pipeline_leaderboard["pipeline_count"], 2)
        self.assertEqual(pipeline_leaderboard["recommended_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(pipeline_leaderboard["recommended_pipeline_status"], "taxonomy_heavy")
        self.assertEqual(pipeline_leaderboard["best_match_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(pipeline_leaderboard["highest_coverage_pipeline_key"], "rule_based::heuristic")
        self.assertIsNone(pipeline_leaderboard["highest_review_debt_pipeline_key"])
        self.assertEqual(pipeline_leaderboard["highest_taxonomy_pressure_pipeline_key"], "rule_based::heuristic")
        pipeline_leaderboard_rows = {row["pipeline_key"]: row for row in pipeline_leaderboard["pipelines"]}
        self.assertEqual(pipeline_leaderboard_rows["rule_based::heuristic"]["week_count"], 1)
        self.assertAlmostEqual(pipeline_leaderboard_rows["rule_based::heuristic"]["avg_audited_match_rate"], 0.5, places=3)
        self.assertAlmostEqual(pipeline_leaderboard_rows["rule_based::heuristic"]["reviewed_coverage_rate"], 1.0, places=3)
        self.assertAlmostEqual(pipeline_leaderboard_rows["rule_based::heuristic"]["taxonomy_update_rate"], 0.5, places=3)
        self.assertEqual(pipeline_leaderboard_rows["rule_based::openai_compatible"]["fit_status"], "needs_review")
        pipeline_combo_leaderboard = payload["operator_weekly_pipeline_combo_leaderboard"]
        self.assertEqual(pipeline_combo_leaderboard["current_focus"], "raise_match_rate")
        self.assertEqual(pipeline_combo_leaderboard["tracked_week_count"], 1)
        self.assertEqual(pipeline_combo_leaderboard["pair_count"], 2)
        self.assertEqual(
            pipeline_combo_leaderboard["recommended_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(
            pipeline_combo_leaderboard["best_match_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(
            pipeline_combo_leaderboard["highest_taxonomy_pressure_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertIsNone(pipeline_combo_leaderboard["highest_review_debt_combo_pipeline_key"])
        self.assertEqual(
            pipeline_combo_leaderboard["best_calibrated_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(pipeline_combo_leaderboard["selection_mode"], "focus_priority")
        self.assertFalse(pipeline_combo_leaderboard["calibration_override_applied"])
        self.assertEqual(
            pipeline_combo_leaderboard["focus_candidate_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(
            pipeline_combo_leaderboard["calibration_candidate_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        pipeline_combo_rows = {row["combo_pipeline_key"]: row for row in pipeline_combo_leaderboard["pairs"]}
        self.assertEqual(
            pipeline_combo_rows["industry_override_update::no_batch -> rule_based::heuristic"]["combo_calibration_status"],
            "missed",
        )
        self.assertEqual(
            pipeline_combo_rows["industry_override_update::no_batch -> rule_based::heuristic"]["combo_calibration_score"],
            -2,
        )
        self.assertEqual(
            pipeline_combo_rows["industry_override_update::no_batch -> rule_based::heuristic"]["pair_calibration_status"],
            "missed",
        )
        self.assertEqual(
            pipeline_combo_rows["industry_override_update::no_batch -> rule_based::heuristic"]["pair_calibration_score"],
            -2,
        )
        self.assertEqual(
            pipeline_combo_rows["industry_override_update::no_batch -> rule_based::heuristic"]["effective_calibration_status"],
            "missed",
        )
        self.assertEqual(
            pipeline_combo_rows["industry_override_update::no_batch -> rule_based::heuristic"]["effective_calibration_score"],
            -2,
        )
        self.assertEqual(
            pipeline_combo_rows["industry_override_update::no_batch -> rule_based::heuristic"]["effective_calibration_source"],
            "pair",
        )
        self.assertAlmostEqual(
            pipeline_combo_rows["industry_override_update::no_batch -> rule_based::heuristic"]["avg_audited_match_rate"],
            0.5,
            places=3,
        )
        pipeline_combo_playbook = payload["operator_weekly_pipeline_combo_playbook_summary"]
        self.assertEqual(pipeline_combo_playbook["current_focus"], "raise_match_rate")
        self.assertEqual(pipeline_combo_playbook["playbook_status"], "suggestion_first")
        self.assertEqual(
            pipeline_combo_playbook["recommended_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(pipeline_combo_playbook["target_combo_key"], "industry_override_update::no_batch")
        self.assertEqual(pipeline_combo_playbook["target_suggestion_type"], "industry_override_update")
        self.assertIsNone(pipeline_combo_playbook["target_batch_key"])
        self.assertEqual(pipeline_combo_playbook["target_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(pipeline_combo_playbook["target_collector_mode"], "rule_based")
        self.assertEqual(pipeline_combo_playbook["target_classifier_mode"], "heuristic")
        self.assertEqual(pipeline_combo_playbook["expected_ready_now_delta_per_week"], 1)
        self.assertEqual(pipeline_combo_playbook["expected_blocked_taxonomy_delta_per_week"], -1)
        self.assertAlmostEqual(pipeline_combo_playbook["expected_audited_match_rate_delta_avg"], 0.05, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook["expected_pipeline_audited_match_rate"], 0.5, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook["expected_pipeline_reviewed_coverage_rate"], 1.0, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook["expected_pipeline_rejection_rate"], 0.0, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook["expected_pipeline_taxonomy_update_rate"], 0.5, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook["expected_pipeline_unreviewed_load"], 0.0, places=3)
        self.assertEqual(pipeline_combo_playbook["selection_mode"], "focus_priority")
        self.assertFalse(pipeline_combo_playbook["calibration_override_applied"])
        self.assertEqual(
            pipeline_combo_playbook["focus_candidate_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(
            pipeline_combo_playbook["calibration_candidate_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(pipeline_combo_playbook["calibration_status"], "missed")
        self.assertEqual(pipeline_combo_playbook["calibration_score"], -2)
        self.assertIn("missed", pipeline_combo_playbook["calibration_note"])
        self.assertEqual(len(pipeline_combo_playbook["playbook_steps"]), 3)
        pipeline_combo_playbook_calibration = payload["operator_weekly_pipeline_combo_playbook_calibration_summary"]
        self.assertEqual(pipeline_combo_playbook_calibration["status"], "missed")
        self.assertEqual(
            pipeline_combo_playbook_calibration["baseline_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(pipeline_combo_playbook_calibration["baseline_pipeline_key"], "rule_based::heuristic")
        self.assertTrue(pipeline_combo_playbook_calibration["pair_present_in_comparison"])
        self.assertAlmostEqual(pipeline_combo_playbook_calibration["expected_pipeline_audited_match_rate"], 0.45, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook_calibration["actual_pipeline_audited_match_rate"], 0.5, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook_calibration["expected_pipeline_reviewed_coverage_rate"], 1.0, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook_calibration["actual_pipeline_reviewed_coverage_rate"], 1.0, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook_calibration["expected_pipeline_rejection_rate"], 0.0, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook_calibration["actual_pipeline_rejection_rate"], 0.0, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook_calibration["expected_pipeline_taxonomy_update_rate"], 0.6, places=3)
        self.assertAlmostEqual(pipeline_combo_playbook_calibration["actual_pipeline_taxonomy_update_rate"], 0.5, places=3)
        pipeline_combo_calibration = payload["operator_weekly_pipeline_combo_calibration_rollup"]
        self.assertEqual(pipeline_combo_calibration["pair_count"], 1)
        self.assertEqual(
            pipeline_combo_calibration["best_calibrated_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(
            pipeline_combo_calibration["worst_calibrated_combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(
            pipeline_combo_calibration["pairs"][0]["combo_pipeline_key"],
            "industry_override_update::no_batch -> rule_based::heuristic",
        )
        self.assertEqual(pipeline_combo_calibration["pairs"][0]["calibration_run_count"], 1)
        self.assertEqual(pipeline_combo_calibration["pairs"][0]["latest_calibration_status"], "missed")
        self.assertEqual(pipeline_combo_calibration["pairs"][0]["missed_count"], 1)
        self.assertEqual(pipeline_combo_calibration["pairs"][0]["pair_missing_count"], 0)
        suggestions = {row["suggestion_type"]: row for row in payload["mapping_improvement_suggestions"]}
        self.assertIn("news_topic_alias_update", suggestions)
        self.assertEqual(suggestions["news_topic_alias_update"]["affected_issue_count"], 1)
        self.assertEqual(len(suggestions["news_topic_alias_update"]["aliases"]), 1)
        self.assertEqual(suggestions["news_topic_alias_update"]["proposal_target_file"], "config/longterm_news_topic_taxonomy.json")
        self.assertIn("aliases_ko", suggestions["news_topic_alias_update"]["proposal_payload"])

    def test_mapping_audit_action_summary_marks_issuer_clear_scope_complete_when_visible_window_is_fully_confirmed(self) -> None:
        summary = api_server._build_mapping_audit_action_summary(
            {
                "reviewed_count": 8,
                "reviewed_coverage_rate": 0.4,
                "audited_match_rate": 1.0,
                "target_match_rate": 0.9,
                "issuer_clear_visible_count": 8,
                "issuer_clear_fast_path_pending_count": 0,
                "issuer_clear_fast_path_pending_topic_breakdown": {},
                "issuer_clear_fast_path_confirmed_count": 8,
                "issuer_clear_fast_path_confirmed_exact_count": 8,
                "issuer_clear_fast_path_confirmed_alias_count": 0,
                "issuer_clear_fast_path_confirmed_topic_breakdown": {
                    "issuer_notice_official": {"exact_code": 8, "alias_match": 0, "total": 8}
                },
            },
            trend_summary=None,
            mapping_apply_impact_summary=None,
            item_count=20,
            last_collect_summary={
                "collected_count": 20,
                "issuer_clear_visible_count": 8,
            },
        )

        self.assertIsNotNone(summary)
        self.assertEqual(summary["current_focus"], "issuer_clear_scope_complete")
        self.assertIn("Scoped issuer-clear official audit is complete: confirmed 8/8.", summary["current_focus_reason"])
        self.assertIn("Remaining review backlog is outside the narrowed official 90% target.", summary["current_focus_reason"])
        self.assertEqual(summary["intake_focus"], "issuer_clear_visible")
        self.assertIn("issuer-clear official rows", summary["intake_reason"])
        self.assertIn("Audit the visible issuer-clear rows first", summary["intake_next_step"])
        self.assertIsNone(summary["fast_path_audit_focus"])
        self.assertIsNone(summary["fast_path_audit_reason"])

    def test_mapping_audit_action_summary_flags_missing_opendart_when_filing_lane_is_unseeded(self) -> None:
        summary = api_server._build_mapping_audit_action_summary(
            {
                "reviewed_count": 8,
                "reviewed_coverage_rate": 0.4,
                "audited_match_rate": 1.0,
                "target_match_rate": 0.9,
                "issuer_clear_visible_count": 8,
                "issuer_clear_topic_breakdown": {
                    "issuer_notice_official": {"visible": 8, "exact_code": 8, "alias_match": 0, "still_review": 0}
                },
                "issuer_clear_fast_path_pending_count": 0,
                "issuer_clear_fast_path_pending_topic_breakdown": {},
                "issuer_clear_fast_path_confirmed_count": 8,
                "issuer_clear_fast_path_confirmed_exact_count": 8,
                "issuer_clear_fast_path_confirmed_alias_count": 0,
                "issuer_clear_fast_path_confirmed_topic_breakdown": {
                    "issuer_notice_official": {"exact_code": 8, "alias_match": 0, "total": 8}
                },
            },
            trend_summary=None,
            mapping_apply_impact_summary=None,
            item_count=20,
            last_collect_summary={
                "collected_count": 20,
                "issuer_clear_visible_count": 8,
                "source_readiness": {
                    "kind_exchange_disclosures": {
                        "source_name": "KIND",
                        "topic_key": "issuer_notice_official",
                        "enabled": True,
                        "status": "ready",
                        "message": "KIND exchange disclosures are available for issuer notice intake.",
                    },
                    "opendart_official_disclosures": {
                        "source_name": "OpenDART",
                        "topic_key": "issuer_filing_official",
                        "enabled": False,
                        "status": "missing_api_key",
                        "message": "OPENDART_API_KEY is not configured.",
                    },
                },
            },
        )

        self.assertEqual(summary["current_focus"], "issuer_clear_scope_complete")
        self.assertEqual(summary["intake_focus"], "issuer_filing_source_unavailable")
        self.assertEqual(summary["intake_focus_label"], "Seed filing intake first")
        self.assertIn("notice lane (8)", summary["intake_reason"])
        self.assertIn("OpenDART is not configured", summary["intake_reason"])
        self.assertIn("OPENDART_API_KEY is not configured.", summary["intake_reason"])
        self.assertEqual(summary["intake_blocker_label"], "OpenDART filing blocked: missing api key")
        self.assertIn("Set OPENDART_API_KEY", summary["intake_next_step"])
        self.assertIn("issuer_filing_official", summary["intake_next_step"])
        self.assertEqual(summary["next_workbench_label"], "Seed issuer_filing_official intake, not more notice review")
        self.assertEqual(summary["external_gate_key"], "OPENDART_API_KEY")
        self.assertEqual(summary["external_gate_status"], "missing")
        self.assertEqual(summary["external_gate_label"], "Configure OpenDART key")
        self.assertEqual(summary["external_gate_reason"], "OpenDART filing blocked: missing api key")
        self.assertEqual(summary["next_workbench_scope"], "external_config")
        self.assertEqual(summary["next_workbench_surface_label"], "Outside current research surfaces")
        self.assertIsNone(summary["next_workbench_route"])
        lane_statuses = {row["topic_key"]: row for row in summary["lane_statuses"]}
        self.assertEqual(lane_statuses["issuer_notice_official"]["status"], "scope_complete")
        self.assertEqual(lane_statuses["issuer_notice_official"]["confirmed_count"], 8)
        self.assertEqual(lane_statuses["issuer_filing_official"]["status"], "source_blocked")
        self.assertEqual(lane_statuses["issuer_filing_official"]["source_status"], "missing_api_key")
        return

    def test_issue_queue_response_exposes_issuer_clear_scoped_counts(self) -> None:
        payload = api_server._longterm_issue_queue_response(
            {
                "schema_version": 1,
                "items": [
                    {
                        "issue_id": "issue-exact",
                        "title": "005930 삼성전자 사업보고서 제출",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                        "review_status": "ai_draft",
                        "classification": {
                            "classifier_mode": "heuristic",
                            "news_topic_id": "issuer_filing_official",
                            "affected_codes": ["005930"],
                            "entity_match_method": "explicit_code",
                            "confidence": 0.92,
                        },
                    },
                    {
                        "issue_id": "issue-alias",
                        "title": "한전 조회공시 관련 거래소 안내",
                        "source_name": "KIND",
                        "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260528000001",
                        "review_status": "operator_review",
                        "classification": {
                            "classifier_mode": "heuristic",
                            "news_topic_id": "issuer_notice_official",
                            "affected_codes": ["015760"],
                            "entity_match_method": "name_alias",
                            "matched_company_aliases": ["한전"],
                            "confidence": 0.84,
                        },
                    },
                    {
                        "issue_id": "issue-generic",
                        "title": "OpenDART는 국내 상장사의 공식 공시 메타데이터와 원문 문서를 제공합니다.",
                        "source_name": "OpenDART",
                        "source_url": "https://opendart.fss.or.kr/intro/main.do",
                        "review_status": "pending",
                        "classification": {
                            "classifier_mode": "heuristic",
                            "news_topic_id": "issuer_filing_official",
                            "confidence": 0.18,
                        },
                    },
                    {
                        "issue_id": "issue-review",
                        "title": "한국전력 유상증자 검토 공시",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000002",
                        "review_status": "pending",
                        "classification": {
                            "classifier_mode": "heuristic",
                            "news_topic_id": "issuer_filing_official",
                            "affected_industries": ["Disclosure"],
                            "confidence": 0.58,
                        },
                    },
                ],
            },
            api_server.LongTermIssueClassifier(),
        )

        self.assertEqual(payload["counts"]["issuer_clear_visible"], 3)
        self.assertEqual(payload["counts"]["issuer_clear_exact_code"], 1)
        self.assertEqual(payload["counts"]["issuer_clear_alias_match"], 1)
        self.assertEqual(payload["counts"]["issuer_clear_still_review"], 1)
        self.assertEqual(payload["counts"]["generic_official"], 1)
        by_id = {item["issue_id"]: item for item in payload["items"]}
        self.assertEqual(by_id["issue-exact"]["bridge_audit_scope"], "issuer-clear official update")
        self.assertEqual(by_id["issue-alias"]["bridge_audit_scope"], "issuer-clear official update")
        self.assertEqual(by_id["issue-generic"]["bridge_audit_scope"], "generic official directory context")
        self.assertEqual(by_id["issue-generic"]["entity_match_method"], "source_directory")
        self.assertEqual(by_id["issue-review"]["bridge_scope_priority"], "inside initial 90% target")

    def test_pipeline_combo_leaderboard_can_override_focus_with_better_calibrated_pair(self) -> None:
        mapping_audit_history = [
            {
                "captured_at": "2026-05-19T09:00:00+09:00",
                "playbook_combo_key": "focus_combo",
                "playbook_status": "suggestion_first",
                "pipeline_breakdown": [
                    {
                        "pipeline_key": "rule_based::heuristic",
                        "collector_mode": "rule_based",
                        "classifier_mode": "heuristic",
                        "total_count": 12,
                        "reviewed_count": 12,
                        "confirmed_count": 10,
                        "rejected_count": 1,
                        "needs_taxonomy_update_count": 1,
                        "audited_match_rate": 0.82,
                        "reviewed_coverage_rate": 1.0,
                        "rejection_rate": 0.083,
                        "taxonomy_update_rate": 0.083,
                    }
                ],
            },
            {
                "captured_at": "2026-05-26T09:00:00+09:00",
                "playbook_combo_key": "calibrated_combo",
                "playbook_status": "combo_ready",
                "pipeline_breakdown": [
                    {
                        "pipeline_key": "rule_based::openai_compatible",
                        "collector_mode": "rule_based",
                        "classifier_mode": "openai_compatible",
                        "total_count": 11,
                        "reviewed_count": 11,
                        "confirmed_count": 9,
                        "rejected_count": 1,
                        "needs_taxonomy_update_count": 1,
                        "audited_match_rate": 0.78,
                        "reviewed_coverage_rate": 1.0,
                        "rejection_rate": 0.091,
                        "taxonomy_update_rate": 0.091,
                    }
                ],
            },
        ]
        combo_leaderboard = {
            "combos": [
                {
                    "combo_key": "focus_combo",
                    "latest_calibration_status": "missed",
                    "calibration_score": -2,
                    "suggestion_type": "industry_override_update",
                    "batch_key": None,
                    "ready_now_delta_sum": 1,
                    "blocked_taxonomy_delta_sum": -1,
                    "audited_match_rate_delta_avg": 0.03,
                    "activity_count": 1,
                },
                {
                    "combo_key": "calibrated_combo",
                    "latest_calibration_status": "aligned",
                    "calibration_score": 2,
                    "suggestion_type": "news_topic_alias_update",
                    "batch_key": "taxonomy_review",
                    "ready_now_delta_sum": 1,
                    "blocked_taxonomy_delta_sum": -2,
                    "audited_match_rate_delta_avg": 0.02,
                    "activity_count": 2,
                },
            ]
        }
        pipeline_leaderboard = {"current_focus": "raise_match_rate"}
        calibration_rollup = {
            "best_calibrated_combo_pipeline_key": "calibrated_combo -> rule_based::openai_compatible",
            "worst_calibrated_combo_pipeline_key": "focus_combo -> rule_based::heuristic",
            "pairs": [
                {
                    "combo_pipeline_key": "calibrated_combo -> rule_based::openai_compatible",
                    "pipeline_key": "rule_based::openai_compatible",
                    "calibration_run_count": 2,
                    "latest_calibration_status": "aligned",
                    "pair_missing_count": 0,
                    "aligned_count": 2,
                    "ahead_count": 0,
                    "slow_count": 0,
                    "missed_count": 0,
                    "calibration_score": 2,
                },
                {
                    "combo_pipeline_key": "focus_combo -> rule_based::heuristic",
                    "pipeline_key": "rule_based::heuristic",
                    "calibration_run_count": 2,
                    "latest_calibration_status": "missed",
                    "pair_missing_count": 0,
                    "aligned_count": 0,
                    "ahead_count": 0,
                    "slow_count": 0,
                    "missed_count": 2,
                    "calibration_score": -2,
                },
            ],
        }

        leaderboard = api_server._build_operator_weekly_pipeline_combo_leaderboard(
            mapping_audit_history,
            None,
            combo_leaderboard,
            pipeline_leaderboard,
            calibration_rollup=calibration_rollup,
        )

        self.assertIsNotNone(leaderboard)
        assert leaderboard is not None
        self.assertEqual(leaderboard["selection_mode"], "calibration_override")
        self.assertTrue(leaderboard["calibration_override_applied"])
        self.assertEqual(leaderboard["focus_candidate_combo_pipeline_key"], "focus_combo -> rule_based::heuristic")
        self.assertEqual(
            leaderboard["calibration_candidate_combo_pipeline_key"],
            "calibrated_combo -> rule_based::openai_compatible",
        )
        self.assertEqual(
            leaderboard["recommended_combo_pipeline_key"],
            "calibrated_combo -> rule_based::openai_compatible",
        )
        self.assertIn("overridden", leaderboard["selection_reason"])

        playbook = api_server._build_operator_weekly_pipeline_combo_playbook_summary(leaderboard)
        self.assertIsNotNone(playbook)
        assert playbook is not None
        self.assertEqual(playbook["selection_mode"], "calibration_override")
        self.assertTrue(playbook["calibration_override_applied"])
        self.assertEqual(playbook["focus_candidate_combo_pipeline_key"], "focus_combo -> rule_based::heuristic")
        self.assertEqual(
            playbook["calibration_candidate_combo_pipeline_key"],
            "calibrated_combo -> rule_based::openai_compatible",
        )
        self.assertIn("overridden", playbook["selection_reason"])
        self.assertIn("calibrated pair", playbook["playbook_steps"][0])

    def test_issue_queue_response_exposes_mapping_audit_trend_summary(self) -> None:
        with mock.patch.object(
            api_server,
            "_phase1500_progress_snapshot",
            return_value={
                "ready_now_count": 12,
                "blocked_taxonomy_count": 18,
                "blocked_daily_cache_count": 25,
                "remaining_gap_after_ready_now": 470,
                "recommended_batch_key": "taxonomy_review",
                "recommended_batch_count": 18,
                "recommended_batch_reason": "taxonomy blockers still dominate the staged expansion path",
            },
        ):
            payload = api_server._longterm_issue_queue_response(
                {
                    "schema_version": 1,
                    "mapping_audit_history": [
                        {
                            "captured_at": "2026-05-27T09:00:00+09:00",
                            "trigger": "operator_state",
                            "total_count": 2,
                            "reviewed_count": 2,
                            "unreviewed_count": 0,
                            "confirmed_count": 1,
                            "rejected_count": 1,
                            "needs_taxonomy_update_count": 0,
                            "audited_match_rate": 0.5,
                            "reviewed_coverage_rate": 1.0,
                            "issuer_clear_visible_count": 2,
                            "issuer_clear_exact_code_count": 0,
                            "issuer_clear_alias_match_count": 1,
                            "issuer_clear_still_review_count": 1,
                            "generic_official_count": 0,
                            "issuer_clear_bridge_rate": 0.5,
                            "issuer_clear_topic_breakdown": {
                                "issuer_notice_official": {"visible": 1, "exact_code": 0, "alias_match": 1, "still_review": 0},
                                "issuer_filing_official": {"visible": 1, "exact_code": 0, "alias_match": 0, "still_review": 1},
                            },
                            "target_met": False,
                            "phase1500_ready_now_count": 10,
                            "phase1500_blocked_taxonomy_count": 20,
                            "phase1500_blocked_daily_cache_count": 30,
                            "phase1500_remaining_gap_after_ready_now": 490,
                        }
                    ],
                    "items": [
                        {
                            "issue_id": "issue-1",
                            "title": "Alias matched item",
                            "bridge_audit_scope": "issuer-clear official update",
                            "news_topic_id": "issuer_notice_official",
                            "mapping_method": "alias_match",
                            "review_status": "operator_review",
                            "mapping_audit_status": "confirmed_match",
                            "classification": {
                                "affected_codes": ["015760"],
                                "entity_match_method": "name_alias",
                                "matched_company_aliases": ["?쒖쟾"],
                                "confidence": 0.83,
                            },
                        },
                        {
                            "issue_id": "issue-2",
                            "title": "Taxonomy update item",
                            "bridge_audit_scope": "issuer-clear official update",
                            "news_topic_id": "issuer_filing_official",
                            "review_required": True,
                            "review_status": "operator_review",
                            "mapping_audit_status": "needs_taxonomy_update",
                            "classification": {
                                "affected_sub_industries": ["蹂?뺢린"],
                                "confidence": 0.72,
                            },
                        },
                    ],
                },
                api_server.LongTermIssueClassifier(),
            )

        trend = payload["mapping_audit_trend_summary"]
        self.assertEqual(trend["checkpoint_count"], 2)
        self.assertEqual(trend["status"], "improving")
        self.assertEqual(trend["first"]["phase1500_ready_now_count"], 10)
        self.assertEqual(trend["latest"]["phase1500_ready_now_count"], 12)
        self.assertEqual(trend["delta"]["phase1500_ready_now_count"], 2)
        self.assertEqual(trend["delta"]["phase1500_blocked_taxonomy_count"], -2)
        self.assertEqual(trend["delta"]["phase1500_remaining_gap_after_ready_now"], -20)
        self.assertEqual(trend["first"]["issuer_clear_topic_breakdown"]["issuer_notice_official"]["alias_match"], 1)
        self.assertEqual(trend["latest"]["issuer_clear_topic_breakdown"]["issuer_filing_official"]["still_review"], 1)
        self.assertEqual(trend["delta"]["issuer_clear_topic_breakdown"]["issuer_notice_official"]["alias_match"], 0)
        projection = payload["mapping_audit_projection_summary"]
        self.assertEqual(projection["checkpoint_count"], 2)
        self.assertEqual(projection["match_target_status"], "stalled")
        self.assertEqual(projection["taxonomy_clearance_status"], "slow")
        self.assertEqual(projection["phase1500_gap_status"], "slow")
        self.assertEqual(projection["estimated_checkpoints_to_match_target"], None)
        self.assertEqual(projection["estimated_checkpoints_to_clear_taxonomy"], 9)
        self.assertEqual(projection["estimated_checkpoints_to_close_ready_gap"], 24)
        self.assertEqual(projection["ready_now_delta_per_checkpoint"], 2.0)
        self.assertEqual(projection["blocked_taxonomy_delta_per_checkpoint"], -2.0)
        self.assertEqual(projection["remaining_gap_delta_per_checkpoint"], -20.0)
        self.assertEqual(payload["mapping_audit_action_summary"]["current_focus"], "raise_match_rate")
        self.assertEqual(payload["mapping_audit_action_summary"]["intake_focus"], "issuer_clear_visible")
        self.assertIn("issuer-clear official rows", payload["mapping_audit_action_summary"]["intake_reason"])
        self.assertIn("Audit the visible issuer-clear rows first", payload["mapping_audit_action_summary"]["intake_next_step"])
        self.assertIsNone(payload["mapping_audit_action_summary"]["fast_path_audit_focus"])
        self.assertIsNone(payload["mapping_audit_action_summary"]["fast_path_audit_reason"])
        self.assertEqual(payload["operator_workloop_summary"]["coordination_status"], "same_track")
        self.assertEqual(payload["operator_workloop_summary"]["primary_metric"], "audited_match_rate")
        self.assertEqual(payload["operator_workloop_summary"]["recommended_batch_key"], "taxonomy_review")
        self.assertEqual(payload["operator_workloop_summary"]["recommended_batch_count"], 18)
        self.assertEqual(payload["operator_workloop_summary"]["next_steps"][0], "Apply the strongest audited-match lever.")
        self.assertIsNone(payload["mapping_audit_action_summary"]["best_ready_now_lever"])
        self.assertIsNone(payload["mapping_audit_action_summary"]["best_taxonomy_reducer"])
        self.assertIsNone(payload["mapping_audit_action_summary"]["best_audited_gain_lever"])

    def test_apply_mapping_suggestion_merges_entity_alias_and_reclassifies_issue(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            universe_path = tmp_path / "universe_today.json"
            alias_path = tmp_path / "entity_aliases.json"
            queue_path = tmp_path / "issue_queue.json"
            universe_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "code": "015760",
                                "name": "한국전력",
                                "group_key": "power_grid",
                                "industry": "AI 인프라",
                                "sub_industry": "전력 인프라",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            alias_path.write_text(
                json.dumps({"schema_version": 1, "aliases_by_code": {}}, ensure_ascii=False),
                encoding="utf-8",
            )
            queue_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "items": [
                            {
                                "issue_id": "issue-1",
                                "title": "한전, 전력망 투자 확대",
                                "claim": "한전, 전력망 투자 확대",
                                "summary": "전력망 투자 관련 기사",
                                "source_url": "https://news.example.com/power-grid",
                                "source_tier": "major_news",
                                "published_at": "2026-05-30T09:00:00+09:00",
                                "review_status": "operator_review",
                                "mapping_audit_status": "rejected_match",
                                "classification": {
                                    "entity_match_method": "name_alias",
                                    "matched_company_aliases": ["한전"],
                                    "affected_codes": ["015760"],
                                    "affected_industries": ["AI 인프라"],
                                    "affected_sub_industries": ["전력 인프라"],
                                    "confidence": 0.61,
                                },
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
                mock.patch.object(api_server, "_UNIVERSE_CACHE_PATH", universe_path),
                mock.patch.object(api_server, "_LONGTERM_ENTITY_ALIAS_PATH", alias_path),
                mock.patch.object(api_server, "_LONGTERM_ISSUE_QUEUE_PATH", queue_path),
                mock.patch.object(
                    api_server,
                    "_build_longterm_universe_audit",
                    side_effect=[
                        {
                            "phase_target_1500": {
                                "ready_now_count": 1,
                                "blocked_taxonomy_count": 4,
                                "blocked_daily_cache_count": 2,
                            },
                            "mapping_expansion_linkage": {
                                "blocked_code_overlap_count": 1,
                                "blocked_codes_without_queue_coverage": 3,
                                "queue_items_touching_blocked_codes": 1,
                                "audited_match_rate": 0.5,
                                "reviewed_coverage_rate": 0.4,
                            },
                        },
                        {
                            "phase_target_1500": {
                                "ready_now_count": 2,
                                "blocked_taxonomy_count": 3,
                                "blocked_daily_cache_count": 2,
                            },
                            "mapping_expansion_linkage": {
                                "blocked_code_overlap_count": 2,
                                "blocked_codes_without_queue_coverage": 1,
                                "queue_items_touching_blocked_codes": 2,
                                "audited_match_rate": 0.7,
                                "reviewed_coverage_rate": 0.6,
                            },
                        },
                    ],
                ),
            ):
                payload = api_server.longterm_apply_mapping_suggestion(
                    api_server._LongTermApplyMappingSuggestionBody(
                        suggestion_type="entity_alias_update",
                        target_key="한전",
                    )
                )

            alias_payload = json.loads(alias_path.read_text(encoding="utf-8"))

        self.assertTrue(payload["ok"])
        self.assertIn("한전", alias_payload["aliases_by_code"]["015760"])
        self.assertEqual(payload["data"]["applied"]["suggestion_type"], "entity_alias_update")
        self.assertEqual(payload["data"]["applied"]["proposal_target_file"], "config/longterm_entity_aliases.json")
        self.assertEqual(payload["data"]["applied"]["reclassified_count"], 1)
        item = payload["data"]["queue"]["items"][0]
        self.assertEqual(item["mapping_method"], "alias_match")
        self.assertEqual(item["entity_match_method"], "name_alias")
        self.assertIn("한전", item["matched_company_aliases"])
        self.assertIsNone(item["mapping_audit_status"])
        self.assertEqual(item["review_status"], "operator_review")
        self.assertEqual(payload["data"]["queue"]["counts"]["exact_or_alias"], 1)
        self.assertEqual(payload["data"]["impact_summary"]["before"]["ready_now_count"], 1)
        self.assertEqual(payload["data"]["impact_summary"]["after"]["ready_now_count"], 2)
        self.assertEqual(payload["data"]["impact_summary"]["delta"]["ready_now_count"], 1)
        self.assertEqual(payload["data"]["impact_summary"]["delta"]["blocked_taxonomy_count"], -1)
        self.assertEqual(payload["data"]["impact_summary"]["delta"]["audited_match_rate"], 0.2)
        self.assertEqual(payload["data"]["queue"]["last_mapping_apply_impact"]["delta"]["ready_now_count"], 1)
        self.assertEqual(len(payload["data"]["queue"]["mapping_apply_impact_history"]), 1)
        self.assertEqual(payload["data"]["queue"]["mapping_apply_impact_history"][0]["suggestion_type"], "entity_alias_update")
        self.assertEqual(payload["data"]["queue"]["mapping_apply_impact_summary"]["recent_window_count"], 1)
        self.assertEqual(payload["data"]["queue"]["mapping_apply_impact_summary"]["total_ready_now_delta"], 1)
        self.assertEqual(payload["data"]["queue"]["mapping_apply_impact_summary"]["total_blocked_taxonomy_delta"], -1)
        self.assertEqual(payload["data"]["queue"]["mapping_apply_impact_summary"]["by_suggestion_type"][0]["apply_count"], 1)

    def test_issue_response_marks_alias_match_separately_from_exact_code(self) -> None:
        item = api_server._issue_response_item(
            {
                "issue_id": "issue-2",
                "title": "한전 투자 확대",
                "corp_name": "한국전력공사",
                "review_status": "ai_draft",
                "source_name": "KIND",
                "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260528000001",
                "classification": {
                    "news_topic_id": "issuer_notice_official",
                    "affected_codes": ["015760"],
                    "entity_match_method": "name_alias",
                    "matched_company_aliases": ["한전"],
                    "confidence": 0.83,
                },
            }
        )

        self.assertEqual(item["mapping_method"], "alias_match")
        self.assertEqual(item["entity_match_method"], "name_alias")
        self.assertIn("한전", item["matched_company_aliases"])
        self.assertEqual(item["corp_name"], "한국전력공사")
        self.assertFalse(item["review_required"])

    def test_issue_response_exposes_pipeline_provenance_fields(self) -> None:
        item = api_server._issue_response_item(
            {
                "issue_id": "issue-3",
                "title": "전력망 투자 확대",
                "source_url": "https://news.example.com/power",
                "source_tier": "major_news",
                "collected_at": "2026-05-31T09:10:00+09:00",
                "collector_mode": "rule_based",
                "classified_at": "2026-05-31T09:12:00+09:00",
                "classification": {
                    "classifier_mode": "heuristic",
                    "rationale": "heuristic theme=power_grid source_class=official_policy mapping_tier=reference_only",
                    "affected_industries": ["Power Infrastructure"],
                    "theme_id": "power_grid",
                },
            }
        )

        self.assertEqual(item["collected_at"], "2026-05-31T09:10:00+09:00")
        self.assertEqual(item["collector_mode"], "rule_based")
        self.assertEqual(item["classified_at"], "2026-05-31T09:12:00+09:00")
        self.assertEqual(item["classifier_mode"], "heuristic")
        self.assertIn("power_grid", item["classification_rationale"])

    def test_issue_response_recovers_official_topic_contract_when_raw_topic_is_missing(self) -> None:
        item = api_server._issue_response_item(
            {
                "issue_id": "issue-4",
                "title": "임원ㆍ주요주주특정증권등소유상황보고서",
                "source_name": "KIND",
                "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260601000005",
                "classification": {
                    "affected_codes": ["005930"],
                    "entity_match_method": "explicit_code",
                    "confidence": 0.7,
                },
            }
        )

        self.assertEqual(item["news_topic_id"], "issuer_notice_official")
        self.assertEqual(item["news_topic_name"], "Issuer notice / exchange disclosure")
        self.assertEqual(item["source_class"], "issuer_event")
        self.assertEqual(item["bridge_path"][0], "source:exchange")
        self.assertEqual(item["affected_sector"], "disclosure")
        self.assertEqual(item["affected_sub_industries"], ["Issuer notice"])

    def test_issue_queue_classify_only_pending_marks_ai_draft_and_saves(self) -> None:
        with (
            mock.patch.object(api_server, "_build_longterm_issue_classifier") as classifier_factory,
            mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory,
        ):
            classifier = classifier_factory.return_value
            classifier.classify_issue.return_value = {
                "source_class": "issuer_event",
                "mapping_tier": "value_chain_beneficiary",
                "theme_id": "space_rocket",
                "theme_name": "Space Rocket",
                "theme_type": "contract_order_theme",
                "affected_themes": ["space_rocket"],
                "affected_codes": ["005930"],
                "reference_codes": ["000660"],
                "news_topic_id": "issuer_notice_official",
                "news_topic_name": "Issuer notice / exchange disclosure",
                "bridge_path": [
                    "source:exchange",
                    "topic:issuer_notice_official",
                    "industry:Disclosure",
                    "sub:Issuer notice",
                ],
                "confidence": 0.81,
                "watch_reason": "AI draft classification; operator approval required before promotion.",
                "research_note": "Launch order linkage.",
                "classified_at": "2026-05-28T10:01:00+09:00",
            }
            store = store_factory.return_value
            store.load.return_value = {
                "schema_version": 1,
                "items": [
                    {
                        "issue_id": "issue-1",
                        "title": "Launch order",
                        "claim": "Launch order",
                        "summary": "",
                        "source_url": "https://kind.krx.co.kr/",
                        "source_tier": "exchange",
                        "affected_codes": ["005930"],
                        "reference_codes": [],
                        "review_status": "pending",
                        "classification": {},
                    },
                    {
                        "issue_id": "issue-2",
                        "title": "Old draft",
                        "claim": "Old draft",
                        "summary": "",
                        "source_url": "https://kind.krx.co.kr/",
                        "source_tier": "exchange",
                        "affected_codes": ["000660"],
                        "reference_codes": [],
                        "review_status": "ai_draft",
                        "classification": {"theme_id": "legacy_theme"},
                    },
                ],
            }

            payload = api_server.longterm_issue_queue_classify(
                api_server._LongTermIssueClassifyBody(classify_only_pending=True, save_results=True)
            )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["classified_count"], 1)
        items = {item["issue_id"]: item for item in payload["data"]["items"]}
        self.assertEqual(items["issue-1"]["review_status"], "ai_draft")
        self.assertEqual(items["issue-1"]["classification"]["mapping_tier"], "value_chain_beneficiary")
        self.assertEqual(items["issue-1"]["news_topic_id"], "issuer_notice_official")
        self.assertEqual(items["issue-1"]["source_class"], "issuer_event")
        self.assertIn("topic:issuer_notice_official", items["issue-1"]["bridge_path"])
        self.assertEqual(items["issue-2"]["classification"]["theme_id"], "legacy_theme")
        store.save.assert_called_once()
        saved = store.save.call_args.args[0]
        saved_item = next(item for item in saved["items"] if item["issue_id"] == "issue-1")
        self.assertEqual(saved_item["news_topic_id"], "issuer_notice_official")
        self.assertEqual(saved_item["news_topic_name"], "Issuer notice / exchange disclosure")
        self.assertEqual(saved_item["source_class"], "issuer_event")
        self.assertIn("topic:issuer_notice_official", saved_item["bridge_path"])

    def test_issue_queue_promote_approves_selected_ai_draft_and_refreshes_board(self) -> None:
        with (
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_issue_classifier") as classifier_factory,
            mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory,
            mock.patch.object(api_server, "_resolve_longterm_evidence_items") as resolve_evidence,
            mock.patch.object(api_server, "_longterm_rows_from_latest_snapshot", return_value=([], "2026-05-28T15:30:00+09:00")),
            mock.patch.object(api_server, "_attach_longterm_review_delta", side_effect=lambda board, _service: board),
        ):
            service = service_factory.return_value
            service.refresh_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "candidates": [],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            classifier = classifier_factory.return_value
            classifier.classifier_status.return_value = {
                "mode": "heuristic",
                "automatic_effect": "ai_draft_only",
                "requires_operator_approval_for_promotion": True,
            }
            store = store_factory.return_value
            store.load.return_value = {
                "schema_version": 1,
                "items": [
                    {
                        "issue_id": "issue-1",
                        "title": "005930 삼성전자 임원ㆍ주요주주특정증권등소유상황보고서",
                        "claim": "005930 삼성전자 임원ㆍ주요주주특정증권등소유상황보고서",
                        "summary": "Issuer-clear KIND disclosure linkage.",
                        "source_name": "KIND",
                        "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260528000001",
                        "source_tier": "exchange",
                        "published_at": "2026-05-28T09:00:00+09:00",
                        "review_status": "ai_draft",
                        "classification": {
                            "source_class": "official_contract",
                            "mapping_tier": "value_chain_beneficiary",
                            "theme_id": "space_rocket",
                            "theme_name": "Space Rocket",
                            "theme_type": "contract_order_theme",
                            "affected_themes": ["space_rocket"],
                            "affected_codes": ["005930"],
                            "reference_codes": ["000660"],
                            "confidence": 0.81,
                            "watch_reason": "AI draft classified as value-chain linkage; operator approval required before score input.",
                            "research_note": "Launch order linkage.",
                        },
                    }
                ],
            }
            resolve_evidence.return_value = [
                ResearchEvidence(
                    evidence_id="baseline-1",
                    claim="Existing evidence",
                    title="Existing evidence",
                    summary="Existing evidence",
                    source_name="KIND",
                    source_url="https://kind.krx.co.kr/",
                    source_tier="exchange",
                    published_at=None,
                    affected_codes=["111111"],
                )
            ]

            payload = api_server.longterm_issue_queue_promote(
                api_server._LongTermIssuePromoteBody(issue_ids=["issue-1"], approve_before_promote=True)
            )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["promoted_count"], 1)
        self.assertEqual(payload["data"]["queue"]["items"][0]["review_status"], "operator_approved")
        store.save.assert_called_once()
        service.refresh_board.assert_called_once()
        evidence_items = service.refresh_board.call_args.kwargs["evidence_items"]
        promoted = {item.evidence_id: item for item in evidence_items}
        self.assertIn("baseline-1", promoted)
        self.assertIn("issue-1", promoted)
        self.assertEqual(promoted["issue-1"].mapping_tier, "value_chain_beneficiary")
        self.assertEqual(promoted["issue-1"].reference_codes, ["000660"])
        self.assertEqual(promoted["issue-1"].news_topic_id, "issuer_notice_official")
        self.assertIn("topic:issuer_notice_official", promoted["issue-1"].bridge_path)
        self.assertEqual(promoted["issue-1"].bridge_audit_scope, "issuer-clear official update")
        self.assertEqual(promoted["issue-1"].bridge_taxonomy_target, "disclosure > issuer notice")

    def test_issue_queue_collect_auto_classifies_newly_collected_items(self) -> None:
        with (
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory,
            mock.patch.object(api_server, "_build_longterm_issue_classifier") as classifier_factory,
            mock.patch.object(api_server, "_build_longterm_issue_collector") as collector_factory,
        ):
            service = service_factory.return_value
            service.theme_taxonomy = {"themes": []}
            store = store_factory.return_value
            store.load.return_value = {"schema_version": 1, "items": []}
            classifier = classifier_factory.return_value
            classifier.classifier_status.return_value = {
                "mode": "heuristic",
                "automatic_effect": "ai_draft_only",
                "requires_operator_approval_for_promotion": True,
            }
            classifier.classify_issue.return_value = {
                "classifier_mode": "heuristic",
                "classified_at": "2026-05-28T12:01:00+09:00",
                "source_class": "issuer_event",
                "news_topic_id": "issuer_filing_official",
                "news_topic_name": "Issuer filing / disclosure",
                "bridge_path": [
                    "source:disclosure",
                    "topic:issuer_filing_official",
                    "industry:Disclosure",
                    "sub:Filing",
                ],
                "affected_codes": ["005930"],
                "affected_industries": ["Disclosure"],
                "affected_sub_industries": ["Filing"],
                "entity_match_method": "explicit_code",
                "confidence": 0.92,
                "review_status": "ai_draft",
            }
            collector = collector_factory.return_value
            collector.collect.return_value = {
                "collected_at": "2026-05-28T12:00:00+09:00",
                "collector_mode": "rule_based",
                "items": [
                    {
                        "issue_id": "issue-official-1",
                        "title": "005930 삼성전자 사업보고서 제출",
                        "summary": "원문 공시",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                        "source_tier": "disclosure",
                        "affected_codes": ["005930"],
                    }
                ],
                "stats": {"theme_news_count": 0, "stock_event_count": 1},
            }

            payload = api_server.longterm_issue_queue_collect(
                api_server._LongTermIssueCollectBody(codes=["005930"], save_results=True)
            )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["collected_count"], 1)
        self.assertEqual(payload["data"]["classified_count"], 1)
        self.assertEqual(payload["data"]["collector"]["collector_mode"], "rule_based")
        self.assertEqual(payload["data"]["collector"]["scoped_summary"]["issuer_clear_visible_count"], 1)
        self.assertEqual(payload["data"]["collector"]["scoped_summary"]["issuer_clear_exact_code_count"], 1)
        self.assertEqual(payload["data"]["collector"]["scoped_summary"]["issuer_clear_alias_match_count"], 0)
        self.assertEqual(payload["data"]["collector"]["scoped_summary"]["issuer_clear_still_review_count"], 0)
        self.assertEqual(
            payload["data"]["collector"]["scoped_summary"]["issuer_clear_topic_breakdown"]["issuer_filing_official"]["exact_code"], 1
        )
        self.assertAlmostEqual(payload["data"]["collector"]["scoped_summary"]["issuer_clear_bridge_rate"], 1.0)
        self.assertEqual(payload["data"]["last_collect_summary"]["collected_count"], 1)
        self.assertEqual(payload["data"]["last_collect_summary"]["classified_count"], 1)
        self.assertEqual(payload["data"]["items"][0]["issue_id"], "issue-official-1")
        self.assertEqual(payload["data"]["items"][0]["review_status"], "ai_draft")
        self.assertEqual(payload["data"]["items"][0]["mapping_method"], "exact_code")
        self.assertEqual(payload["data"]["items"][0]["news_topic_id"], "issuer_filing_official")
        classifier.classify_issue.assert_called_once()
        store.save.assert_called_once()
        saved = store.save.call_args.args[0]
        self.assertEqual(saved["last_collect_summary"]["issuer_clear_exact_code_count"], 1)
        self.assertEqual(saved["last_collect_summary"]["source_counts"]["OpenDART"], 1)
        self.assertEqual(saved["last_collect_summary"]["issuer_clear_topic_breakdown"]["issuer_filing_official"]["visible"], 1)
        self.assertEqual(saved["items"][0]["source_class"], "issuer_event")
        self.assertEqual(saved["items"][0]["news_topic_id"], "issuer_filing_official")
        self.assertEqual(saved["items"][0]["news_topic_name"], "Issuer filing / disclosure")
        self.assertIn("topic:issuer_filing_official", saved["items"][0]["bridge_path"])

    def test_issue_queue_collect_keeps_corp_name_for_generic_official_titles(self) -> None:
        with (
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory,
            mock.patch.object(api_server, "_build_longterm_issue_classifier") as classifier_factory,
            mock.patch.object(api_server, "_build_longterm_issue_collector") as collector_factory,
        ):
            service = service_factory.return_value
            service.theme_taxonomy = {"themes": []}
            store = store_factory.return_value
            store.load.return_value = {"schema_version": 1, "items": []}
            classifier = classifier_factory.return_value
            classifier.classifier_status.return_value = {
                "mode": "heuristic",
                "automatic_effect": "ai_draft_only",
                "requires_operator_approval_for_promotion": True,
            }
            classifier.classify_issue.return_value = {
                "classifier_mode": "heuristic",
                "classified_at": "2026-05-28T12:01:00+09:00",
                "news_topic_id": "issuer_filing_official",
                "news_topic_name": "Issuer filing / disclosure",
                "affected_codes": ["005930"],
                "affected_industries": ["Disclosure"],
                "affected_sub_industries": ["Filing"],
                "entity_match_method": "name_alias",
                "matched_company_aliases": ["Samsung Electronics"],
                "confidence": 0.84,
                "review_status": "ai_draft",
            }
            collector = collector_factory.return_value
            collector.collect.return_value = {
                "collected_at": "2026-05-28T12:00:00+09:00",
                "collector_mode": "rule_based",
                "items": [
                    {
                        "issue_id": "issue-official-generic",
                        "title": "Business Report",
                        "claim": "Samsung Electronics Business Report",
                        "corp_name": "Samsung Electronics",
                        "summary": "official filing",
                        "source_name": "OpenDART",
                        "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                        "source_tier": "disclosure",
                        "affected_codes": ["005930"],
                    }
                ],
                "stats": {"theme_news_count": 0, "stock_event_count": 1},
            }

            payload = api_server.longterm_issue_queue_collect(
                api_server._LongTermIssueCollectBody(codes=["005930"], save_results=True)
            )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["items"][0]["corp_name"], "Samsung Electronics")
        self.assertEqual(payload["data"]["items"][0]["claim"], "Samsung Electronics Business Report")
        self.assertEqual(payload["data"]["items"][0]["mapping_method"], "alias_match")
        self.assertFalse(payload["data"]["items"][0]["review_required"])
        self.assertEqual(payload["data"]["collector"]["scoped_summary"]["issuer_clear_alias_match_count"], 1)
        self.assertEqual(payload["data"]["collector"]["scoped_summary"]["issuer_clear_fast_path_pending_count"], 1)
        self.assertEqual(payload["data"]["collector"]["scoped_summary"]["issuer_clear_fast_path_pending_alias_count"], 1)
        self.assertEqual(
            payload["data"]["collector"]["scoped_summary"]["issuer_clear_fast_path_pending_topic_breakdown"]["issuer_filing_official"]["alias_match"],
            1,
        )
        self.assertEqual(payload["data"]["mapping_audit_action_summary"]["current_focus"], "fast_path_audit_first")
        self.assertIn("cheapest reviewed-coverage lift", payload["data"]["mapping_audit_action_summary"]["current_focus_reason"])
        self.assertEqual(payload["data"]["mapping_audit_action_summary"]["fast_path_audit_focus"]["topic_key"], "issuer_filing_official")
        self.assertEqual(payload["data"]["mapping_audit_action_summary"]["fast_path_audit_focus"]["pending_count"], 1)
        self.assertIn("cheapest reviewed-coverage lift", payload["data"]["mapping_audit_action_summary"]["fast_path_audit_reason"])

    def test_issue_queue_collect_enables_stock_events_by_default_when_codes_are_explicit(self) -> None:
        with (
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory,
            mock.patch.object(api_server, "_build_longterm_issue_classifier") as classifier_factory,
            mock.patch.object(api_server, "_build_longterm_issue_collector") as collector_factory,
        ):
            service = service_factory.return_value
            service.theme_taxonomy = {"themes": []}
            store = store_factory.return_value
            store.load.return_value = {"schema_version": 1, "items": []}
            classifier = classifier_factory.return_value
            classifier.classifier_status.return_value = {
                "mode": "heuristic",
                "automatic_effect": "ai_draft_only",
                "requires_operator_approval_for_promotion": True,
            }
            collector = collector_factory.return_value
            collector.collect.return_value = {
                "collected_at": "2026-05-28T12:00:00+09:00",
                "collector_mode": "rule_based",
                "items": [],
                "stats": {"theme_news_count": 0, "stock_event_count": 0},
            }

            payload = api_server.longterm_issue_queue_collect(
                api_server._LongTermIssueCollectBody(codes=["005930"], save_results=False)
            )

        self.assertTrue(payload["ok"])
        collector.collect.assert_called_once()
        self.assertEqual(collector.collect.call_args.kwargs["codes"], ["005930"])
        self.assertTrue(collector.collect.call_args.kwargs["include_stock_events"])
        self.assertFalse(collector.collect.call_args.kwargs["include_theme_news"])

    def test_summary_uses_ok_envelope_and_does_not_touch_web_shell_service(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "load_snapshot_json", return_value=_snapshot()),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
        ):
            service = service_factory.return_value
            service.load_cached_board.return_value = None
            service.build_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "capture_readiness": {
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "status": "capture_with_caution",
                    "recommended_action": "save_with_review",
                    "label": "저장 주의",
                    "tone": "warning",
                    "eligible_candidate_count": 1,
                    "minimum_candidate_count_for_gate": 5,
                    "score_input_ready_count": 0,
                    "missing_benchmark_count": 1,
                    "warnings": ["no_score_input_evidence"],
                },
                "candidates": [{"code": "005930", "order_enabled": False, "autotrade_eligible": False}],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            service.build_scenario_review.return_value = {
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "paper_only": True,
                "scenarios": [],
            }

            payload = api_server.longterm_summary()

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["strategy_scope"], "longterm_research_only")
        self.assertFalse(payload["data"]["order_enabled"])
        self.assertFalse(payload["data"]["candidates"][0]["autotrade_eligible"])
        self.assertEqual(payload["data"]["capture_readiness"]["status"], "capture_with_caution")
        self.assertEqual(payload["data"]["capture_readiness"]["tone"], "warning")
        self.assertFalse(payload["data"]["scenario_review"]["order_enabled"])

    def test_scan_rows_use_snapshot_payload_without_daily_cache_fanout(self) -> None:
        with (
            mock.patch.object(api_server, "_require_snapshot", return_value=_snapshot()),
            mock.patch.object(api_server, "_load_daily_cache_df", side_effect=AssertionError("daily cache fanout")),
        ):
            rows = api_server._build_scan_rows()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0].code, "005930")
        self.assertEqual(rows[0][0].pattern_name, "fixture")

    def test_longterm_cached_board_does_not_force_universe_refresh_on_get(self) -> None:
        cached_board = {
            "strategy_scope": "longterm_research_only",
            "order_enabled": False,
            "autotrade_eligible": False,
            "candidates": [{"code": "005930"}],
            "diagnostics": {"input_rows": 1},
            "sectors": [],
            "evidence": [],
            "themes": [],
        }
        service = mock.Mock()
        service.load_cached_board.return_value = cached_board
        service.compare_board_to_review.return_value = {}
        service.build_scenario_review.return_value = {
            "strategy_scope": "longterm_research_only",
            "order_enabled": False,
            "autotrade_eligible": False,
            "paper_only": True,
            "scenarios": [],
        }

        def rows_from_snapshot(*, force_refresh: bool = False):
            self.assertFalse(force_refresh)
            return _snapshot().items, "2026-05-24T09:00:00+09:00"

        with (
            mock.patch.object(api_server, "_longterm_rows_from_latest_snapshot", side_effect=rows_from_snapshot),
            mock.patch.object(api_server, "_build_longterm_review_journal") as journal_factory,
        ):
            journal_factory.return_value.load.return_value = {"reviews": []}
            board = api_server._load_or_build_longterm_board(service)

        self.assertEqual(board["candidates"][0]["code"], "005930")
        service.refresh_board.assert_not_called()
        service.build_board.assert_not_called()

    def test_summary_still_works_in_research_only_api_mode(self) -> None:
        with (
            mock.patch.dict(api_server.os.environ, {"KIWOM_RESEARCH_ONLY_API": "1"}),
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "load_snapshot_json", return_value=_snapshot()),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
        ):
            service = service_factory.return_value
            service.load_cached_board.return_value = None
            service.build_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "candidates": [],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            service.build_scenario_review.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "scenarios": [],
            }

            payload = api_server.longterm_summary()

        self.assertTrue(payload["ok"])
        self.assertTrue(payload["data"]["research_only"])
        self.assertFalse(payload["data"]["order_enabled"])

    def test_summary_rebuilds_when_cached_board_codes_do_not_match_current_longterm_universe(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(
                api_server,
                "_longterm_rows_from_latest_snapshot",
                return_value=(
                    [
                        api_server._longterm_universe_item_to_row({"code": "005930", "name": "Samsung Electronics"}, scanned_at="2026-05-24T09:00:00+09:00"),
                        api_server._longterm_universe_item_to_row({"code": "000660", "name": "SK Hynix"}, scanned_at="2026-05-24T09:00:00+09:00"),
                    ],
                    "2026-05-24T09:00:00+09:00",
                ),
            ),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
        ):
            service = service_factory.return_value
            service.load_cached_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "freshness_status": "fresh",
                "requires_refresh_before_interpretation": False,
                "research_stale": False,
                "snapshot_stale": False,
                "diagnostics": {"input_rows": 1, "candidate_count": 1},
                "candidates": [
                    {"code": "005930", "order_enabled": False, "autotrade_eligible": False},
                ],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            service.refresh_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "freshness_status": "fresh",
                "requires_refresh_before_interpretation": False,
                "research_stale": False,
                "snapshot_stale": False,
                "diagnostics": {"input_rows": 2, "candidate_count": 2},
                "candidates": [
                    {"code": "005930", "order_enabled": False, "autotrade_eligible": False},
                    {"code": "000660", "order_enabled": False, "autotrade_eligible": False},
                ],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            service.build_scenario_review.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "scenarios": [],
            }
            service.compare_board_to_review.return_value = {
                "baseline_review_id": None,
                "order_enabled": False,
                "autotrade_eligible": False,
                "new_candidates": [],
                "removed_candidates": [],
                "bucket_changes": [],
            }

            payload = api_server.longterm_summary()

        self.assertTrue(payload["ok"])
        service.refresh_board.assert_called_once()
        self.assertEqual(payload["data"]["diagnostics"]["input_rows"], 2)
        self.assertEqual(len(payload["data"]["candidates"]), 2)

    def test_summary_attaches_shared_group_workspace_shadow_payload(self) -> None:
        with (
            mock.patch.object(
                api_server,
                "_longterm_rows_from_latest_snapshot",
                return_value=(
                    [
                        RecommendationRowData(
                            rank=1,
                            total_score=80.0,
                            signal_state="BULLISH_CANDIDATE",
                            code="079550",
                            name="LIG",
                            group_key="defense",
                            pattern_name="fixture",
                            pattern_score=60.0,
                            rs_score=75.0,
                            quality_score=65.0,
                            reason="fixture",
                            gap20=5.0,
                            gap60=12.0,
                            atr=3.0,
                            vol_ratio=1.3,
                            context_weakening_score=42.0,
                        )
                    ],
                    "2026-06-07T09:00:00+09:00",
                ),
            ),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_load_longterm_issue_queue_payload", return_value={"schema_version": 1, "items": []}),
            mock.patch.object(api_server, "_build_longterm_shared_group_store") as group_store_factory,
        ):
            service = service_factory.return_value
            service.load_cached_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "freshness_status": "fresh",
                "requires_refresh_before_interpretation": False,
                "research_stale": False,
                "snapshot_stale": False,
                "diagnostics": {"input_rows": 1, "candidate_count": 1},
                "candidates": [
                    {
                        "code": "079550",
                        "name": "LIG",
                        "sector": "defense",
                        "industry": "방산",
                        "sub_industry": "유도무기",
                        "value_chain": "",
                        "rs_score": 75.0,
                        "longterm_score": 80.0,
                        "stock_recovery_score": 72.0,
                        "industry_turnaround_score": 66.0,
                        "classification_confidence": 0.91,
                        "cycle_phase": "confirmed_recovery",
                        "linked_themes": ["defense_export"],
                        "order_enabled": False,
                        "autotrade_eligible": False,
                    }
                ],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            service.build_scenario_review.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "scenarios": [],
            }
            service.compare_board_to_review.return_value = {"warnings": [], "new_candidates": [], "removed_candidates": [], "bucket_changes": []}
            group_store = mock.Mock(spec=LongTermSharedGroupStore)
            group_store.load.return_value = {"schema_version": 1, "groups": [], "memberships": [], "issue_mappings": [], "recent_changes": []}
            group_store_factory.return_value = group_store

            payload = api_server.longterm_summary()

        self.assertTrue(payload["ok"])
        self.assertIn("shared_group_workspace", payload["data"])
        workspace = payload["data"]["shared_group_workspace"]
        self.assertEqual(workspace["labels"]["research_ctx"], "리서치 CTX")
        self.assertEqual(workspace["labels"]["execution_ctx"], "실행 CTX(섀도우)")
        self.assertGreaterEqual(workspace["counts"]["parent_count"], 1)

    def test_shared_group_membership_endpoint_rejects_parent_membership_write(self) -> None:
        group_store = mock.Mock(spec=LongTermSharedGroupStore)
        group_store.load.return_value = {
            "schema_version": 1,
            "groups": [
                {
                    "group_id": "user-parent::ai",
                    "parent_group_id": None,
                    "name": "AI",
                    "origin": "user",
                    "editable": True,
                }
            ],
            "memberships": [],
            "issue_mappings": [],
            "recent_changes": [],
        }
        with mock.patch.object(api_server, "_build_longterm_shared_group_store", return_value=group_store):
            with self.assertRaises(api_server.ApiError) as ctx:
                api_server.longterm_shared_group_memberships(
                    api_server._LongTermSharedGroupMembershipBody(group_id="user-parent::ai", codes=["005930"])
                )

        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.error, "LONGTERM_GROUP_MEMBERSHIP_INVALID")

    def test_shared_group_upsert_create_returns_new_group_id(self) -> None:
        group_store = mock.Mock(spec=LongTermSharedGroupStore)
        group_store.load.return_value = {
            "schema_version": 1,
            "groups": [],
            "memberships": [],
            "issue_mappings": [],
            "recent_changes": [],
        }
        saved_payload = {}

        def save_side_effect(payload):
            saved_payload["value"] = payload

        group_store.save.side_effect = save_side_effect
        with (
            mock.patch.object(api_server, "_build_longterm_shared_group_store", return_value=group_store),
            mock.patch.object(
                api_server,
                "_current_longterm_shared_group_workspace",
                return_value={"counts": {"parent_count": 1}, "parents": [], "group_catalog": []},
            ),
        ):
            payload = api_server.longterm_shared_group_upsert(
                api_server._LongTermSharedGroupUpsertBody(name="AI infra", description="temp", parent_group_id=None)
            )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["group_id"], "user-parent::ai-infra")
        self.assertIn("value", saved_payload)
        self.assertEqual(saved_payload["value"]["groups"][0]["name"], "AI infra")

    def test_refresh_writes_longterm_cache_only(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "load_snapshot_json", return_value=_snapshot()),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
        ):
            service = service_factory.return_value
            service.refresh_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "candidates": [],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            service.build_scenario_review.return_value = {
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "paper_only": True,
                "scenarios": [],
            }

            payload = api_server.longterm_refresh()

        self.assertTrue(payload["ok"])
        service.refresh_board.assert_called_once()

    def test_review_capture_uses_longterm_journal_and_stays_order_disconnected(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "load_snapshot_json", return_value=_snapshot()),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_review_journal") as journal_factory,
        ):
            service = service_factory.return_value
            journal = journal_factory.return_value
            service.load_cached_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "candidates": [{"code": "005930"}],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            service.capture_review_snapshot.return_value = {
                "review_id": "2026-05-fixture",
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "capture_readiness": {
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "status": "capture_with_caution",
                    "recommended_action": "save_with_review",
                    "label": "저장 주의",
                    "tone": "warning",
                    "eligible_candidate_count": 1,
                    "minimum_candidate_count_for_gate": 5,
                    "score_input_ready_count": 0,
                    "missing_benchmark_count": 1,
                    "warnings": ["no_score_input_evidence"],
                },
                "candidate_count": 1,
            }

            payload = api_server.longterm_review_capture(api_server._LongTermReviewCaptureBody(note="monthly", max_candidates=5))

        self.assertTrue(payload["ok"])
        self.assertFalse(payload["data"]["order_enabled"])
        self.assertEqual(payload["data"]["capture_readiness"]["label"], "저장 주의")
        self.assertEqual(payload["data"]["capture_readiness"]["tone"], "warning")
        service.capture_review_snapshot.assert_called_once()
        self.assertIs(service.capture_review_snapshot.call_args.kwargs["journal"], journal)

    def test_review_log_evaluates_entries_without_web_shell_service(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_review_journal") as journal_factory,
        ):
            service = service_factory.return_value
            journal = journal_factory.return_value
            journal.load.return_value = {
                "schema_version": 1,
                "reviews": [
                    {
                        "review_id": "r1",
                        "order_enabled": True,
                        "autotrade_eligible": True,
                        "trade_plan": {"unexpected": True},
                        "candidates": [
                            {
                                "code": "005930",
                                "order_enabled": True,
                                "autotrade_eligible": True,
                                "trade_plan": {"unexpected": True},
                            }
                        ],
                    }
                ],
            }
            def _normalized_review(item):
                copied = dict(item)
                copied.pop("trade_plan", None)
                copied["order_enabled"] = False
                copied["autotrade_eligible"] = False
                copied["capture_readiness"] = {
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "status": "hold_off",
                    "recommended_action": "collect_more_eligible_candidates",
                    "label": "저장 보류",
                    "tone": "danger",
                    "eligible_candidate_count": 0,
                    "minimum_candidate_count_for_gate": 5,
                    "score_input_ready_count": 0,
                    "missing_benchmark_count": 2,
                    "warnings": ["no_outcome_ready_candidates"],
                }
                copied["candidates"] = [
                    {
                        "code": "005930",
                        "order_enabled": False,
                        "autotrade_eligible": False,
                    }
                ]
                return copied

            service.normalize_review_entry.side_effect = _normalized_review
            service.evaluate_review_outcomes.return_value = {
                "review_id": "r1",
                "order_enabled": False,
                "autotrade_eligible": False,
                "horizons": {"1m": {"status": "pending"}},
            }
            service.build_paper_validation_gate.return_value = {
                "strategy_scope": "longterm_research_only",
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "promotion_status": "collect_monthly_baselines",
                "blockers": ["insufficient_monthly_baselines"],
            }

            payload = api_server.longterm_reviews()

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["validation_gate"]["promotion_status"], "collect_monthly_baselines")
        self.assertFalse(payload["data"]["validation_gate"]["live_trading_approved"])
        self.assertEqual(payload["data"]["reviews"][0]["outcome"]["review_id"], "r1")
        self.assertFalse(payload["data"]["reviews"][0]["order_enabled"])
        self.assertFalse(payload["data"]["reviews"][0]["autotrade_eligible"])
        self.assertFalse(payload["data"]["reviews"][0]["outcome"]["order_enabled"])
        self.assertFalse(payload["data"]["reviews"][0]["candidates"][0]["order_enabled"])
        self.assertEqual(payload["data"]["reviews"][0]["capture_readiness"]["status"], "hold_off")
        self.assertEqual(payload["data"]["reviews"][0]["capture_readiness"]["tone"], "danger")
        self.assertNotIn("trade_plan", payload["data"]["reviews"][0])
        self.assertNotIn("trade_plan", payload["data"]["reviews"][0]["candidates"][0])
        service.build_paper_validation_gate.assert_called_once()

    def test_summary_includes_latest_review_delta_when_review_log_exists(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "load_snapshot_json", return_value=_snapshot()),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_review_journal") as journal_factory,
        ):
            service = service_factory.return_value
            journal = journal_factory.return_value
            board = {
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "candidates": [],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }
            service.load_cached_board.return_value = board
            journal.load.return_value = {"schema_version": 1, "reviews": [{"review_id": "r1"}]}
            service.compare_board_to_review.return_value = {
                "baseline_review_id": "r1",
                "order_enabled": False,
                "autotrade_eligible": False,
                "new_candidates": [],
                "removed_candidates": [],
                "bucket_changes": [],
            }
            service.build_scenario_review.return_value = {
                "strategy_scope": "longterm_research_only",
                "order_enabled": False,
                "autotrade_eligible": False,
                "paper_only": True,
                "scenarios": [],
            }

            payload = api_server.longterm_summary()

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["latest_review_delta"]["baseline_review_id"], "r1")
        self.assertFalse(payload["data"]["latest_review_delta"]["order_enabled"])
        self.assertFalse(payload["data"]["scenario_review"]["autotrade_eligible"])

    def test_default_evidence_pack_has_official_sources_and_watch_only_methodology(self) -> None:
        evidence = api_server._default_longterm_evidence_items()
        by_url = {item.source_url: item for item in evidence}

        self.assertEqual(by_url["https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd"].source_tier, "exchange")
        self.assertEqual(by_url["https://kind.krx.co.kr/"].source_tier, "exchange")
        self.assertEqual(by_url["https://opendart.fss.or.kr/intro/main.do"].source_tier, "disclosure")
        self.assertEqual(by_url["https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd"].news_topic_id, "market_breadth_official")
        self.assertEqual(by_url["https://kind.krx.co.kr/"].news_topic_id, "issuer_notice_official")
        self.assertEqual(by_url["https://opendart.fss.or.kr/intro/main.do"].news_topic_id, "issuer_filing_official")
        self.assertIn("topic:market_breadth_official", by_url["https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd"].bridge_path)
        self.assertIn("topic:issuer_notice_official", by_url["https://kind.krx.co.kr/"].bridge_path)
        self.assertIn("topic:issuer_filing_official", by_url["https://opendart.fss.or.kr/intro/main.do"].bridge_path)
        self.assertIn("industry:Exchange", by_url["https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd"].bridge_path)
        self.assertIn("sub:Issuer notice", by_url["https://kind.krx.co.kr/"].bridge_path)
        self.assertIn("sub:Filing", by_url["https://opendart.fss.or.kr/intro/main.do"].bridge_path)
        self.assertEqual(by_url["https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd"].bridge_taxonomy_target, "exchange > market breadth")
        self.assertEqual(by_url["https://kind.krx.co.kr/"].bridge_audit_scope, "generic official directory context")
        self.assertEqual(by_url["https://kind.krx.co.kr/"].bridge_scope_priority, "outside initial 90% target")
        self.assertEqual(by_url["https://kind.krx.co.kr/"].bridge_upgrade_next_action, "collect issuer-clear row first")
        self.assertEqual(by_url["https://kind.krx.co.kr/"].bridge_code_rule, "wait for an issuer-clear exchange notice before attaching a stock code")
        self.assertEqual(by_url["https://kind.krx.co.kr/"].entity_match_method, "source_directory")
        self.assertEqual(by_url["https://opendart.fss.or.kr/intro/main.do"].bridge_taxonomy_target, "disclosure > filing")
        self.assertEqual(by_url["https://opendart.fss.or.kr/intro/main.do"].bridge_audit_scope, "generic official directory context")
        self.assertEqual(by_url["https://opendart.fss.or.kr/intro/main.do"].bridge_scope_priority, "outside initial 90% target")
        self.assertEqual(by_url["https://opendart.fss.or.kr/intro/main.do"].bridge_upgrade_next_action, "collect issuer-clear row first")
        self.assertEqual(by_url["https://opendart.fss.or.kr/intro/main.do"].entity_match_method, "source_directory")
        self.assertEqual(by_url["https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd"].affected_industries, ["Exchange"])
        self.assertEqual(by_url["https://kind.krx.co.kr/"].affected_sub_industries, ["Issuer notice"])
        self.assertEqual(by_url["https://opendart.fss.or.kr/intro/main.do"].affected_sub_industries, ["Filing"])
        self.assertEqual(by_url["https://www.fsc.go.kr/eng/pr010101/81778"].theme_type, "verified_policy")
        self.assertIs(by_url["https://www.fsc.go.kr/eng/pr010101/81778"].score_eligible, False)
        self.assertFalse(by_url["https://colab.ws/articles/10.1111/0022-1082.00146"].score_eligible)
        self.assertFalse(by_url["https://ideas.repec.org/a/bla/jfinan/v48y1993i1p65-91.html"].score_eligible)
        self.assertFalse(by_url["https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2632705"].score_eligible)
        self.assertFalse(by_url["https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3473907"].score_eligible)

    def test_longterm_evidence_payload_coerces_bad_confidence_and_string_code(self) -> None:
        evidence = api_server._longterm_evidence_from_payload(
            [
                {
                    "claim": "Manual evidence with string code.",
                    "source_url": "https://kind.krx.co.kr/",
                    "source_tier": "exchange",
                    "affected_codes": "005930",
                    "confidence": "높음",
                }
            ]
        )

        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0].affected_codes, ["005930"])
        self.assertEqual(evidence[0].confidence, 0.0)

    def test_longterm_evidence_payload_accepts_v2_mapping_fields(self) -> None:
        evidence = api_server._longterm_evidence_from_payload(
            [
                {
                    "evidence_id": "ev-1",
                    "claim": "Mapped V2 evidence.",
                    "summary": "Official evidence summary",
                    "corp_name": "삼성전자",
                    "source_name": "KIND",
                    "source_url": "https://kind.krx.co.kr/",
                    "source_tier": "exchange",
                    "source_domain": "kind.krx.co.kr",
                    "affected_industries": ["우주항공"],
                    "affected_sub_industries": ["발사체/로켓"],
                    "affected_themes": ["space_rocket"],
                    "affected_codes": ["005930"],
                    "reference_codes": ["000660"],
                    "source_class": "official_contract",
                    "theme_type": "contract_order_theme",
                    "mapping_tier": "direct_beneficiary",
                }
            ]
        )

        self.assertEqual(evidence[0].evidence_id, "ev-1")
        self.assertEqual(evidence[0].corp_name, "삼성전자")
        self.assertEqual(evidence[0].source_name, "KIND")
        self.assertEqual(evidence[0].source_domain, "kind.krx.co.kr")
        self.assertEqual(evidence[0].affected_industries, ["우주항공"])
        self.assertEqual(evidence[0].affected_sub_industries, ["발사체/로켓"])
        self.assertEqual(evidence[0].affected_themes, ["space_rocket"])
        self.assertEqual(evidence[0].reference_codes, ["000660"])
        self.assertEqual(evidence[0].source_class, "official_contract")
        self.assertEqual(evidence[0].theme_type, "contract_order_theme")
        self.assertEqual(evidence[0].mapping_tier, "direct_beneficiary")

    def test_issue_queue_item_to_evidence_payload_keeps_corp_name(self) -> None:
        payload = api_server._issue_queue_item_to_evidence_payload(
            {
                "issue_id": "issue-1",
                "title": "사업보고서",
                "claim": "005930 삼성전자 사업보고서",
                "corp_name": "삼성전자",
                "source_name": "OpenDART",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
                "affected_codes": ["005930"],
                "classification": {
                    "research_note": "issuer filing row",
                    "affected_codes": ["005930"],
                    "matched_company_aliases": ["삼성전자"],
                    "news_topic_id": "issuer_filing_official",
                },
            }
        )

        self.assertIsNotNone(payload)
        self.assertEqual(payload["corp_name"], "삼성전자")
        self.assertEqual(payload["claim"], "005930 삼성전자 사업보고서")
        self.assertEqual(payload["title"], "005930 삼성전자 사업보고서")

    def test_universe_audit_is_read_only_and_blocks_blind_expansion(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            universe_path = tmp_path / "universe_today.json"
            all_stocks_path = tmp_path / "all_stocks.json"
            taxonomy_path = tmp_path / "taxonomy.json"
            issue_queue_path = tmp_path / "issue_queue.json"
            daily_cache_dir = tmp_path / "daily"
            daily_cache_dir.mkdir()
            universe_path.write_text(
                '{"items":[{"code":"005930","name":"Samsung","group_key":"semiconductor","sub_industry":null}]}',
                encoding="utf-8",
            )
            all_stocks_path.write_text(
                '[{"code":"005930","name":"Samsung"},{"code":"0000D0","name":"KODEX 테스트"},{"code":"333333","name":"New Common"}]',
                encoding="utf-8",
            )
            taxonomy_path.write_text(
                '{"sector_aliases":{"semiconductor":{"sector":"semiconductor","source":"manual_alias","confidence":0.86}}}',
                encoding="utf-8",
            )
            issue_queue_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "mapping_apply_impact_history": [
                            {
                                "suggestion_type": "industry_override_update",
                                "target_key": "power",
                                "applied_at": "2026-05-30T09:30:00+09:00",
                                "impact_label": "taxonomy_block_reduced",
                                "before": {
                                    "ready_now_count": 0,
                                    "blocked_taxonomy_count": 2,
                                    "blocked_daily_cache_count": 0,
                                    "blocked_code_overlap_count": 0,
                                    "blocked_codes_without_queue_coverage": 2,
                                    "queue_items_touching_blocked_codes": 0,
                                    "audited_match_rate": 0.6,
                                    "reviewed_coverage_rate": 0.5,
                                },
                                "after": {
                                    "ready_now_count": 1,
                                    "blocked_taxonomy_count": 1,
                                    "blocked_daily_cache_count": 0,
                                    "blocked_code_overlap_count": 1,
                                    "blocked_codes_without_queue_coverage": 0,
                                    "queue_items_touching_blocked_codes": 1,
                                    "audited_match_rate": 0.8,
                                    "reviewed_coverage_rate": 0.7,
                                },
                                "delta": {
                                    "ready_now_count": 1,
                                    "blocked_taxonomy_count": -1,
                                    "blocked_daily_cache_count": 0,
                                    "blocked_code_overlap_count": 1,
                                    "blocked_codes_without_queue_coverage": -2,
                                    "queue_items_touching_blocked_codes": 1,
                                    "audited_match_rate": 0.2,
                                    "reviewed_coverage_rate": 0.2,
                                },
                            }
                        ],
                        "phase1500_batch_export_history": [
                            {
                                "batch_key": "taxonomy_review",
                                "row_count": 1,
                                "exported_at": "2026-05-30T08:00:00+09:00",
                                "source": "ui_export:lane:industry:software_lane",
                                "sample_codes": ["333333"],
                                "recommended_batch_key": "taxonomy_review",
                                "recommended_batch_count": 1,
                                "snapshot_before_export": {
                                    "ready_now_count": 0,
                                    "blocked_taxonomy_count": 2,
                                    "blocked_daily_cache_count": 0,
                                    "remaining_gap_after_ready_now": 1499,
                                    "blocked_code_overlap_count": 0,
                                    "blocked_codes_without_queue_coverage": 2,
                                    "queue_items_touching_blocked_codes": 0,
                                    "audited_match_rate": 0.6,
                                    "reviewed_coverage_rate": 0.5,
                                },
                            }
                        ],
                        "mapping_audit_history": [
                            {
                                "captured_at": "2026-05-29T18:00:00+09:00",
                                "trigger": "batch_export",
                                "total_count": 1,
                                "reviewed_count": 1,
                                "unreviewed_count": 0,
                                "confirmed_count": 0,
                                "rejected_count": 0,
                                "needs_taxonomy_update_count": 1,
                                "audited_match_rate": 0.0,
                                "reviewed_coverage_rate": 1.0,
                                "target_met": False,
                                "phase1500_ready_now_count": 0,
                                "phase1500_blocked_taxonomy_count": 2,
                                "phase1500_blocked_daily_cache_count": 0,
                                "phase1500_remaining_gap_after_ready_now": 1499,
                                "playbook_combo_key": "industry_override_update::taxonomy_review",
                                "playbook_status": "combo_ready",
                                "playbook_expected_ready_now_delta_per_week": 0.0,
                                "playbook_expected_blocked_taxonomy_delta_per_week": -1.0,
                                "playbook_expected_audited_match_rate_delta_avg": 0.0,
                                "playbook_combo_pipeline_key": "industry_override_update::taxonomy_review -> rule_based::heuristic",
                                "playbook_pipeline_key": "rule_based::heuristic",
                                "playbook_expected_pipeline_audited_match_rate": 0.0,
                                "playbook_expected_pipeline_reviewed_coverage_rate": 1.0,
                                "playbook_expected_pipeline_rejection_rate": 0.0,
                                "playbook_expected_pipeline_taxonomy_update_rate": 1.0,
                            }
                        ],
                        "items": [
                            {
                                "issue_id": "issue-333333",
                                "title": "Blocked expansion name needs taxonomy review",
                                "source_tier": "major_news",
                                "collector_mode": "rule_based",
                                "review_status": "operator_review",
                                "mapping_audit_status": "needs_taxonomy_update",
                                "classification": {
                                    "classifier_mode": "heuristic",
                                    "affected_codes": ["333333"],
                                    "confidence": 0.61,
                                    "affected_industries": ["Power"],
                                },
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            with (daily_cache_dir / "005930.pkl").open("wb") as handle:
                pickle.dump(pd.DataFrame({"현재가": [100.0 + index for index in range(270)]}), handle)
            with (
                mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
                mock.patch.object(api_server, "_UNIVERSE_CACHE_PATH", universe_path),
                mock.patch.object(api_server, "_ALL_STOCKS_PATH", all_stocks_path),
                mock.patch.object(api_server, "_LONGTERM_TAXONOMY_PATH", taxonomy_path),
                mock.patch.object(api_server, "_LONGTERM_ISSUE_QUEUE_PATH", issue_queue_path),
                mock.patch.object(api_server, "_DAILY_CACHE_DIR", daily_cache_dir),
            ):
                payload = api_server.longterm_universe_audit()

        self.assertTrue(payload["ok"])
        data = payload["data"]
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["strategy_scope"], "longterm_research_only")
        self.assertFalse(data["order_enabled"])
        self.assertFalse(data["autotrade_eligible"])
        self.assertEqual(data["universe_policy"], "do_not_blindly_expand_to_3000")
        self.assertEqual(data["current_universe"]["sub_industry_null_count"], 1)
        self.assertEqual(data["current_universe"]["daily_cache_readiness"]["ready_count"], 1)
        self.assertEqual(data["all_stocks"]["listing_type_counts"]["exchange_traded_product"], 1)
        self.assertEqual(data["expansion_review"]["additional_common_equity_candidates"], 1)
        self.assertEqual(data["expansion_review"]["daily_cache_readiness"]["missing_count"], 1)
        self.assertEqual(data["expansion_review"]["daily_cache_backfill_plan"]["pending_count"], 1)
        self.assertFalse(data["expansion_review"]["daily_cache_backfill_plan"]["order_enabled"])
        self.assertFalse(data["expansion_review"]["daily_cache_backfill_plan"]["autotrade_eligible"])
        self.assertEqual(data["phase_target_1500"]["target_count"], 1500)
        self.assertEqual(data["phase_target_1500"]["current_count"], 1)
        self.assertEqual(data["phase_target_1500"]["target_gap"], 1499)
        self.assertEqual(data["phase_target_1500"]["ready_now_count"], 0)
        self.assertEqual(data["phase_target_1500"]["blocked_taxonomy_count"], 1)
        self.assertEqual(data["phase_target_1500"]["blocked_daily_cache_count"], 0)
        self.assertEqual(data["phase_target_1500"]["estimated_batches_to_target"], 8)
        self.assertEqual(data["phase_target_1500"]["ready_now_batch_count"], 0)
        self.assertEqual(data["phase_target_1500"]["taxonomy_review_batch_count"], 1)
        self.assertEqual(data["phase_target_1500"]["daily_cache_prep_batch_count"], 0)
        self.assertEqual(data["phase_target_1500"]["recommended_batch_key"], "taxonomy_review")
        self.assertEqual(data["phase_target_1500"]["recommended_batch_count"], 1)
        self.assertEqual(
            data["phase_target_1500"]["recommended_batch_reason"],
            "Taxonomy blockers are still the main bottleneck, so fix classification before spending more time on daily-cache prep.",
        )
        self.assertEqual(data["phase_target_1500"]["remaining_unresolved_taxonomy_count"], 1)
        self.assertEqual(data["phase_target_1500"]["remaining_unresolved_taxonomy_codes"], ["333333"])
        self.assertEqual(data["phase_target_1500"]["review_required_ready_now_count"], 0)
        self.assertEqual(data["phase_target_1500"]["review_required_daily_cache_count"], 0)
        self.assertEqual(data["phase_target_1500"]["kind_bridge_daily_cache_count"], 0)
        self.assertEqual(data["phase_target_1500"]["heuristic_daily_cache_count"], 0)
        self.assertEqual(data["phase_target_1500"]["daily_cache_bridge_method_counts"], {})
        self.assertIsNone(data["phase_target_1500"]["dominant_daily_cache_bridge_method"])
        self.assertEqual(data["phase_target_1500"]["dominant_daily_cache_bridge_count"], 0)
        self.assertEqual(len(data["phase_target_1500"]["ready_now_batch"]), 0)
        self.assertEqual(len(data["phase_target_1500"]["taxonomy_review_batch"]), 1)
        self.assertEqual(data["phase_target_1500"]["taxonomy_review_batch"][0]["code"], "333333")
        self.assertEqual(data["phase_target_1500"]["taxonomy_review_batch"][0]["taxonomy_resolution_method"], "unresolved")
        self.assertEqual(data["phase_target_1500"]["taxonomy_review_batch"][0]["taxonomy_resolution_source"], "none")
        self.assertTrue(data["phase_target_1500"]["taxonomy_review_batch"][0]["taxonomy_resolution_review_required"])
        self.assertEqual(len(data["phase_target_1500"]["daily_cache_prep_batch"]), 0)
        self.assertEqual(len(data["phase_target_1500"]["ready_now_sample"]), 0)
        self.assertEqual(len(data["phase_target_1500"]["taxonomy_review_sample"]), 1)
        self.assertEqual(data["phase_target_1500"]["taxonomy_review_sample"][0]["readiness_status"], "taxonomy_review_required_before_daily_cache")
        self.assertEqual(data["phase_target_1500"]["taxonomy_review_sample"][0]["taxonomy_resolution_method"], "unresolved")
        self.assertEqual(len(data["phase_target_1500"]["daily_cache_prep_sample"]), 0)
        self.assertEqual(data["mapping_expansion_linkage"]["blocked_taxonomy_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["blocked_code_overlap_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["queue_items_touching_blocked_codes"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["mapping_needs_taxonomy_update_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["pipeline_breakdown"][0]["pipeline_key"], "rule_based::heuristic")
        self.assertEqual(data["mapping_expansion_linkage"]["pipeline_breakdown"][0]["needs_taxonomy_update_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["operator_pipeline_summary"]["recommended_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_pipeline_summary"]["best_match_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_pipeline_summary"]["highest_taxonomy_pressure_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_pipeline_leaderboard"]["recommended_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_pipeline_leaderboard"]["best_match_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_pipeline_leaderboard"]["highest_taxonomy_pressure_pipeline_key"], "rule_based::heuristic")
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_leaderboard"]["recommended_combo_pipeline_key"],
            "industry_override_update::taxonomy_review -> rule_based::heuristic",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_leaderboard"]["best_match_combo_pipeline_key"],
            "industry_override_update::taxonomy_review -> rule_based::heuristic",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_leaderboard"]["highest_taxonomy_pressure_combo_pipeline_key"],
            "industry_override_update::taxonomy_review -> rule_based::heuristic",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_leaderboard"]["selection_mode"],
            "focus_priority",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["recommended_combo_pipeline_key"],
            "industry_override_update::taxonomy_review -> rule_based::heuristic",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["selection_mode"],
            "focus_priority",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["playbook_status"],
            "combo_ready",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["target_combo_key"],
            "industry_override_update::taxonomy_review",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["target_batch_key"],
            "taxonomy_review",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["target_pipeline_key"],
            "rule_based::heuristic",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["target_collector_mode"],
            "rule_based",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["target_classifier_mode"],
            "heuristic",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["expected_ready_now_delta_per_week"],
            1,
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["expected_blocked_taxonomy_delta_per_week"],
            -1,
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_summary"]["calibration_status"],
            "aligned",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_calibration_summary"]["status"],
            "aligned",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_calibration_summary"]["baseline_combo_pipeline_key"],
            "industry_override_update::taxonomy_review -> rule_based::heuristic",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_calibration_summary"]["baseline_pipeline_key"],
            "rule_based::heuristic",
        )
        self.assertTrue(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_playbook_calibration_summary"]["pair_present_in_comparison"]
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_calibration_rollup"]["pair_count"],
            1,
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_calibration_rollup"]["best_calibrated_combo_pipeline_key"],
            "industry_override_update::taxonomy_review -> rule_based::heuristic",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_pipeline_combo_calibration_rollup"]["pairs"][0]["latest_calibration_status"],
            "aligned",
        )
        self.assertEqual(len(data["mapping_expansion_linkage"]["overlap_sample"]), 1)
        self.assertEqual(data["mapping_expansion_linkage"]["overlap_sample"][0]["matched_codes"], ["333333"])
        self.assertEqual(data["mapping_expansion_linkage"]["mapping_apply_impact_summary"]["recent_window_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["mapping_audit_projection_summary"]["match_target_status"], "stalled")
        self.assertEqual(data["mapping_expansion_linkage"]["mapping_audit_projection_summary"]["phase1500_gap_status"], "stalled")
        self.assertEqual(data["mapping_expansion_linkage"]["mapping_apply_impact_summary"]["total_ready_now_delta"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_scorecard"]["recent_week_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_scorecard"]["weeks"][0]["batch_export_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_scorecard"]["weeks"][0]["top_batch_key"], "taxonomy_review")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_mix_summary"]["combo_status"], "suggestion_and_batch")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_mix_summary"]["recommended_suggestion_type"], "industry_override_update")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_mix_summary"]["recommended_batch_key"], "taxonomy_review")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_combo_leaderboard"]["leader_count"], 1)
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_combo_leaderboard"]["recommended_combo_key"],
            "industry_override_update::taxonomy_review",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_combo_leaderboard"]["combos"][0]["combo_key"],
            "industry_override_update::taxonomy_review",
        )
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_combo_leaderboard"]["combos"][0]["batch_key"],
            "taxonomy_review",
        )
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_playbook_summary"]["playbook_status"], "combo_ready")
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_playbook_summary"]["recommended_combo_key"],
            "industry_override_update::taxonomy_review",
        )
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_playbook_summary"]["target_batch_export_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_playbook_summary"]["target_batch_key"], "taxonomy_review")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_playbook_calibration_summary"]["status"], "aligned")
        self.assertEqual(
            data["mapping_expansion_linkage"]["operator_weekly_playbook_calibration_summary"]["baseline_combo_key"],
            "industry_override_update::taxonomy_review",
        )
        self.assertEqual(data["mapping_expansion_linkage"]["operator_weekly_playbook_calibration_summary"]["actual_blocked_taxonomy_delta"], -1)
        self.assertEqual(data["mapping_expansion_linkage"]["mapping_apply_impact_summary"]["by_suggestion_type"][0]["suggestion_type"], "industry_override_update")
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["recent_window_count"], 1)
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["last_batch_key"], "taxonomy_review")
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["last_lane_label"], "software_lane")
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["since_last_export"]["ready_now_count"], 0)
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["since_last_export"]["blocked_taxonomy_count"], -1)
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["since_last_export"]["remaining_gap_after_ready_now"], 0)
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["by_batch_key"][0]["batch_key"], "taxonomy_review")
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["by_lane"][0]["lane_label"], "software_lane")
        self.assertEqual(data["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["current_lane_progress"], [])
        self.assertEqual(len(data["mapping_expansion_linkage"]["phase1500_batch_export_history"]), 1)
        self.assertEqual(data["mapping_expansion_linkage"]["operator_workloop_summary"]["current_focus"], "raise_match_rate")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_workloop_summary"]["coordination_status"], "same_track")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_workloop_summary"]["primary_suggestion_type"], "industry_override_update")
        self.assertEqual(data["mapping_expansion_linkage"]["operator_workloop_summary"]["recommended_batch_key"], "taxonomy_review")
        self.assertEqual(len(data["mapping_expansion_linkage"]["recent_mapping_apply_history"]), 1)
        self.assertEqual(data["mapping_expansion_linkage"]["recent_mapping_apply_history"][0]["impact_label"], "taxonomy_block_reduced")
        self.assertTrue(data["source_file_status"]["issue_queue"])

    def test_universe_audit_log_batch_export_appends_history_and_returns_audit(self) -> None:
        before_report = {
            "phase_target_1500": {
                "ready_now_count": 3,
                "blocked_taxonomy_count": 12,
                "blocked_daily_cache_count": 5,
                "remaining_gap_after_ready_now": 355,
                "recommended_batch_key": "taxonomy_review",
                "recommended_batch_count": 12,
                "daily_cache_priority_lanes": [
                    {
                        "lane_type": "industry",
                        "lane_label": "software_lane",
                        "count": 117,
                        "batch_row_count": 117,
                        "remaining_after_batch_count": 0,
                        "review_required_count": 19,
                        "dominant_reason": "daily_cache_missing",
                        "dominant_reason_count": 117,
                        "dominant_bridge_method": "kind_corp_bridge",
                    }
                ],
            }
        }
        after_report = {
            "phase_target_1500": {
                "ready_now_count": 3,
                "blocked_taxonomy_count": 12,
                "blocked_daily_cache_count": 5,
                "remaining_gap_after_ready_now": 355,
                "recommended_batch_key": "taxonomy_review",
                "recommended_batch_count": 12,
            },
            "mapping_expansion_linkage": {
                "phase1500_batch_export_summary": {
                    "recent_window_count": 1,
                    "last_batch_key": "taxonomy_review",
                    "last_lane_label": "software_lane",
                    "by_batch_key": [{"batch_key": "taxonomy_review", "export_count": 1, "total_rows": 2}],
                    "by_lane": [{"lane_key": "industry::software_lane", "lane_type": "industry", "lane_label": "software_lane", "export_count": 1, "total_rows": 2, "latest_batch_key": "taxonomy_review"}],
                    "lane_pace_rollup": {
                        "total_lane_count": 1,
                        "covered_lane_count": 0,
                        "active_lane_count": 0,
                        "warming_lane_count": 1,
                        "stalled_lane_count": 0,
                        "largest_stalled_lane_label": None,
                        "largest_stalled_lane_gap_count": None,
                        "fastest_lane_label": "software_lane",
                        "fastest_lane_coverage_pct": 1.71,
                    },
                    "lane_delta_rollup": {
                        "total_lane_count": 1,
                        "reduced_lane_count": 1,
                        "flat_lane_count": 0,
                        "grew_lane_count": 0,
                        "unknown_lane_count": 0,
                        "top_reduced_lane_label": "software_lane",
                        "top_reduced_lane_count": 5,
                        "top_regressed_lane_label": None,
                        "top_regressed_lane_count": None,
                    },
                    "current_lane_progress": [
                        {
                            "lane_key": "industry::software_lane",
                            "lane_type": "industry",
                            "lane_label": "software_lane",
                            "current_count": 117,
                            "current_batch_row_count": 117,
                            "current_remaining_after_batch_count": 0,
                            "recent_export_count": 1,
                            "recent_exported_rows": 2,
                            "recent_export_gap_count": 115,
                            "recent_export_coverage_pct": 1.71,
                            "recent_export_vs_batch_pct": 1.71,
                            "estimated_windows_to_clear_gap": 58,
                            "recent_export_pace_status": "warming",
                            "last_export_snapshot_count": 122,
                            "last_export_snapshot_remaining_after_batch_count": 5,
                            "lane_count_delta_since_last_export": -5,
                            "remaining_after_batch_delta_since_last_export": -5,
                            "actual_lane_reduction_count": 5,
                            "actual_lane_reduction_pct": 4.1,
                            "lane_delta_status": "reduced",
                            "latest_exported_at": "2026-05-30T12:00:00+09:00",
                            "latest_batch_key": "taxonomy_review",
                            "dominant_bridge_method": "kind_corp_bridge",
                            "dominant_reason": "daily_cache_missing",
                        }
                    ],
                }
            },
        }
        with (
            mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory,
            mock.patch.object(api_server, "_build_longterm_universe_audit", side_effect=[before_report, after_report]),
            mock.patch.object(api_server, "_longterm_issue_now_iso", return_value="2026-05-30T12:00:00+09:00"),
        ):
            store = store_factory.return_value
            store.load.return_value = {"schema_version": 1, "items": []}
            payload = api_server.longterm_universe_audit_log_batch_export(
                api_server._LongTermBatchExportLogBody(
                    batch_key="taxonomy_review",
                    row_count=2,
                    codes=["111111", "222222"],
                    source="ui_export:lane:industry:software_lane",
                )
            )

        saved = store.save.call_args.args[0]
        self.assertEqual(saved["phase1500_batch_export_history"][0]["batch_key"], "taxonomy_review")
        self.assertEqual(saved["phase1500_batch_export_history"][0]["row_count"], 2)
        self.assertEqual(saved["phase1500_batch_export_history"][0]["sample_codes"], ["111111", "222222"])
        self.assertEqual(saved["phase1500_batch_export_history"][0]["lane_type"], "industry")
        self.assertEqual(saved["phase1500_batch_export_history"][0]["lane_label"], "software_lane")
        self.assertEqual(saved["phase1500_batch_export_history"][0]["recommended_batch_key"], "taxonomy_review")
        self.assertEqual(saved["phase1500_batch_export_history"][0]["recommended_batch_count"], 12)
        self.assertEqual(saved["phase1500_batch_export_history"][0]["snapshot_before_export"]["blocked_taxonomy_count"], 12)
        self.assertEqual(saved["phase1500_batch_export_history"][0]["snapshot_before_export"]["remaining_gap_after_ready_now"], 355)
        self.assertEqual(saved["phase1500_batch_export_history"][0]["lane_snapshot_before_export"]["lane_label"], "software_lane")
        self.assertEqual(saved["phase1500_batch_export_history"][0]["lane_snapshot_before_export"]["count"], 117)
        self.assertEqual(saved["phase1500_batch_export_history"][0]["lane_snapshot_before_export"]["review_required_count"], 19)
        self.assertEqual(saved["mapping_audit_history"][-1]["trigger"], "batch_export")
        self.assertEqual(saved["mapping_audit_history"][-1]["playbook_status"], "batch_first")
        self.assertEqual(saved["mapping_audit_history"][-1]["playbook_combo_key"], "no_suggestion::taxonomy_review")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["phase_target_1500"]["recommended_batch_key"], "taxonomy_review")
        self.assertEqual(payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["recent_window_count"], 1)
        self.assertEqual(payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["by_lane"][0]["lane_label"], "software_lane")
        self.assertEqual(payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["last_lane_label"], "software_lane")
        self.assertEqual(
            payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["lane_pace_rollup"]["fastest_lane_label"],
            "software_lane",
        )
        self.assertEqual(
            payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["lane_delta_rollup"]["top_reduced_lane_label"],
            "software_lane",
        )
        self.assertEqual(
            payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["current_lane_progress"][0]["lane_label"],
            "software_lane",
        )
        self.assertEqual(
            payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["current_lane_progress"][0]["recent_export_count"],
            1,
        )
        self.assertEqual(
            payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["current_lane_progress"][0]["recent_export_pace_status"],
            "warming",
        )
        self.assertEqual(
            payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["current_lane_progress"][0]["estimated_windows_to_clear_gap"],
            58,
        )
        self.assertEqual(
            payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["current_lane_progress"][0]["lane_delta_status"],
            "reduced",
        )
        self.assertEqual(
            payload["data"]["mapping_expansion_linkage"]["phase1500_batch_export_summary"]["current_lane_progress"][0]["actual_lane_reduction_count"],
            5,
        )

    def test_phase1500_batch_export_summary_uses_lane_snapshot_for_actual_delta(self) -> None:
        history = api_server._normalize_phase1500_batch_export_history(
            [
                {
                    "batch_key": "daily_cache_prep",
                    "row_count": 20,
                    "exported_at": "2026-05-31T09:00:00+09:00",
                    "source": "ui_export:lane:industry:software_lane",
                    "recommended_batch_key": "daily_cache_prep",
                    "recommended_batch_count": 120,
                    "snapshot_before_export": {
                        "ready_now_count": 0,
                        "blocked_taxonomy_count": 0,
                        "blocked_daily_cache_count": 120,
                        "remaining_gap_after_ready_now": 380,
                        "blocked_code_overlap_count": 0,
                        "blocked_codes_without_queue_coverage": 0,
                        "queue_items_touching_blocked_codes": 0,
                        "audited_match_rate": 0.92,
                        "reviewed_coverage_rate": 0.5,
                    },
                    "lane_snapshot_before_export": {
                        "lane_type": "industry",
                        "lane_label": "software_lane",
                        "count": 120,
                        "batch_row_count": 120,
                        "remaining_after_batch_count": 0,
                        "review_required_count": 18,
                        "dominant_reason": "daily_cache_missing",
                        "dominant_reason_count": 120,
                        "dominant_bridge_method": "kind_corp_bridge",
                    },
                }
            ]
        )
        current_report = {
            "phase_target_1500": {
                "ready_now_count": 0,
                "blocked_taxonomy_count": 0,
                "blocked_daily_cache_count": 95,
                "remaining_gap_after_ready_now": 380,
                "daily_cache_priority_lanes": [
                    {
                        "lane_type": "industry",
                        "lane_label": "software_lane",
                        "count": 95,
                        "batch_row_count": 95,
                        "remaining_after_batch_count": 0,
                        "dominant_reason": "daily_cache_missing",
                        "dominant_bridge_method": "kind_corp_bridge",
                    }
                ],
            }
        }

        summary = api_server._build_phase1500_batch_export_summary(history, current_report=current_report)

        self.assertIsNotNone(summary)
        self.assertEqual(summary["lane_delta_rollup"]["reduced_lane_count"], 1)
        self.assertEqual(summary["lane_delta_rollup"]["top_reduced_lane_label"], "software_lane")
        row = summary["current_lane_progress"][0]
        self.assertEqual(row["last_export_snapshot_count"], 120)
        self.assertEqual(row["lane_count_delta_since_last_export"], -25)
        self.assertEqual(row["actual_lane_reduction_count"], 25)
        self.assertEqual(row["actual_lane_reduction_pct"], 20.83)
        self.assertEqual(row["lane_delta_status"], "reduced")

    def test_combo_leaderboard_prefers_aligned_combo_over_missed_combo(self) -> None:
        weekly_scorecard = {
            "weeks": [
                {
                    "week_key": "2026-W21",
                    "latest_activity_at": "2026-05-21T18:00:00+09:00",
                    "mapping_apply_count": 2,
                    "batch_export_count": 0,
                    "exported_row_count": 0,
                    "ready_now_delta_sum": 3,
                    "blocked_taxonomy_delta_sum": -1,
                    "audited_match_rate_delta_avg": 0.05,
                    "reviewed_coverage_rate_delta_avg": 0.03,
                    "top_suggestion_type": "industry_override_update",
                    "top_batch_key": None,
                    "status": "improving",
                    "activity_count": 2,
                },
                {
                    "week_key": "2026-W20",
                    "latest_activity_at": "2026-05-14T18:00:00+09:00",
                    "mapping_apply_count": 1,
                    "batch_export_count": 1,
                    "exported_row_count": 40,
                    "ready_now_delta_sum": 1,
                    "blocked_taxonomy_delta_sum": -1,
                    "audited_match_rate_delta_avg": 0.03,
                    "reviewed_coverage_rate_delta_avg": 0.01,
                    "top_suggestion_type": "entity_alias_update",
                    "top_batch_key": "taxonomy_review",
                    "status": "improving",
                    "activity_count": 2,
                },
            ]
        }
        calibration_rollup = {
            "combo_count": 2,
            "combos": [
                {
                    "combo_key": "industry_override_update::no_batch",
                    "calibration_run_count": 1,
                    "latest_calibration_status": "missed",
                    "aligned_count": 0,
                    "ahead_count": 0,
                    "slow_count": 0,
                    "missed_count": 1,
                    "calibration_score": -2,
                },
                {
                    "combo_key": "entity_alias_update::taxonomy_review",
                    "calibration_run_count": 1,
                    "latest_calibration_status": "aligned",
                    "aligned_count": 1,
                    "ahead_count": 0,
                    "slow_count": 0,
                    "missed_count": 0,
                    "calibration_score": 1,
                },
            ],
            "best_calibrated_combo_key": "entity_alias_update::taxonomy_review",
            "worst_calibrated_combo_key": "industry_override_update::no_batch",
        }
        workloop_summary = {"current_focus": "raise_match_rate"}

        payload = api_server._build_operator_weekly_combo_leaderboard(
            weekly_scorecard,
            workloop_summary,
            calibration_rollup=calibration_rollup,
        )

        self.assertTrue(payload["calibration_aware"])
        self.assertEqual(payload["recommended_combo_key"], "entity_alias_update::taxonomy_review")
        self.assertEqual(payload["best_calibrated_combo_key"], "entity_alias_update::taxonomy_review")
        self.assertEqual(payload["worst_calibrated_combo_key"], "industry_override_update::no_batch")
        self.assertIn("calibration", payload["recommended_combo_reason"])

    def test_refresh_uses_manual_evidence_file_before_cached_or_default_evidence(self) -> None:
        with TemporaryDirectory() as tmp:
            evidence_path = Path(tmp) / "longterm_research_evidence.json"
            evidence_path.write_text(
                """
{
  "schema_version": 1,
  "purpose": "read_only_official_evidence_collection",
  "research_only": true,
  "paper_only": true,
  "order_enabled": false,
  "autotrade_eligible": false,
  "live_trading_approved": false,
  "collectors": [
    {
      "collector_id": "opendart_official_disclosures",
      "source_name": "OpenDART",
      "status": "ok",
      "item_count": 1
    }
  ],
  "evidence_items": [
    {
      "claim": "Official grid policy maps to power-grid equipment.",
      "source_url": "https://www.fsc.go.kr/eng/pr010101/81778",
      "source_tier": "government",
      "published_at": "2026-05-20T09:00:00+09:00",
      "affected_sector": "power_grid",
      "confidence": 0.82,
      "score_eligible": true
    }
  ]
}
""",
                encoding="utf-8",
            )
            with (
                mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
                mock.patch.object(api_server, "load_snapshot_json", return_value=_snapshot()),
                mock.patch.object(api_server, "_LONGTERM_EVIDENCE_PATH", evidence_path),
                mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            ):
                service = service_factory.return_value
                service.refresh_board.return_value = {
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "candidates": [],
                    "sectors": [],
                    "evidence": [],
                    "themes": [],
                }
                service.build_scenario_review.return_value = {
                    "strategy_scope": "longterm_research_only",
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "paper_only": True,
                    "scenarios": [],
                }

                payload = api_server.longterm_refresh()

        self.assertTrue(payload["ok"])
        evidence_arg = service.refresh_board.call_args.kwargs["evidence_items"]
        self.assertEqual(evidence_arg[0].affected_sector, "power_grid")
        self.assertEqual(evidence_arg[0].source_tier, "government")
        service.load_cached_board.assert_not_called()

    def test_new_longterm_endpoints_are_research_only(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_theme_map_payload") as theme_map_builder,
            mock.patch.object(api_server, "_build_longterm_taxonomy_payload") as taxonomy_builder,
            mock.patch.object(api_server, "_build_longterm_evidence_payload") as evidence_builder,
        ):
            service = service_factory.return_value
            service.load_cached_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "candidates": [],
                "sectors": [],
                "evidence": [],
                "themes": [],
                "theme_map": {"themes": []},
                "taxonomy": {"industries": []},
            }
            taxonomy_builder.return_value = {
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "industries": [],
            }
            theme_map_builder.return_value = {
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "themes": [],
            }
            evidence_builder.return_value = {
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "groups": {"score_input_ready": [], "official_but_not_ready": [], "watch_only": []},
            }

            taxonomy_payload = api_server.longterm_taxonomy()
            themes_payload = api_server.longterm_themes()
            theme_map_payload = api_server.longterm_theme_map()
            evidence_payload = api_server.longterm_evidence()

        for payload in (taxonomy_payload, themes_payload, theme_map_payload, evidence_payload):
            self.assertTrue(payload["ok"])
            self.assertTrue(payload["data"]["research_only"])
            self.assertTrue(payload["data"]["paper_only"])
            self.assertFalse(payload["data"]["order_enabled"])
            self.assertFalse(payload["data"]["autotrade_eligible"])
            self.assertFalse(payload["data"]["live_trading_approved"])

    def test_derived_longterm_endpoints_expose_freshness_contract(self) -> None:
        board = {
            "strategy_scope": "longterm_research_only",
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "freshness_status": "both_stale",
            "requires_refresh_before_interpretation": True,
            "research_stale": True,
            "snapshot_stale": True,
            "taxonomy": {"industries": []},
            "theme_map": {"themes": []},
            "evidence_board": {"groups": {"score_input_ready": [], "official_but_not_ready": [], "watch_only": []}},
        }

        taxonomy_payload = api_server._build_longterm_taxonomy_payload(board)
        theme_map_payload = api_server._build_longterm_theme_map_payload(board)
        evidence_payload = api_server._build_longterm_evidence_payload(board)

        for payload in (taxonomy_payload, theme_map_payload, evidence_payload):
            self.assertEqual(payload["freshness_status"], "both_stale")
            self.assertTrue(payload["requires_refresh_before_interpretation"])
            self.assertTrue(payload["research_stale"])
            self.assertTrue(payload["snapshot_stale"])
        self.assertIn("saved_raw_queue_repair_status", evidence_payload)

    def test_evidence_payload_includes_last_collect_summary_for_issuer_clear_focus(self) -> None:
        board = {
            "strategy_scope": "longterm_research_only",
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "freshness_status": "fresh",
            "requires_refresh_before_interpretation": False,
            "research_stale": False,
            "snapshot_stale": False,
            "evidence_board": {
                "groups": {
                    "score_input_ready": [],
                    "official_but_not_ready": [],
                    "watch_only": [],
                }
            },
        }
        with mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory:
            store_factory.return_value.load.return_value = {
                "schema_version": 1,
                "items": [],
                "mapping_audit_history": [
                    {
                        "snapshot_at": "2026-06-01T07:00:00+09:00",
                        "issuer_clear_visible_count": 1,
                        "issuer_clear_exact_code_count": 0,
                        "issuer_clear_alias_match_count": 0,
                        "issuer_clear_still_review_count": 1,
                        "generic_official_count": 0,
                        "issuer_clear_bridge_rate": 0.0,
                        "issuer_clear_topic_breakdown": {
                            "issuer_filing_official": {
                                "visible": 1,
                                "exact_code": 0,
                                "alias_match": 0,
                                "still_review": 1,
                            }
                        },
                    },
                    {
                        "snapshot_at": "2026-06-01T08:00:00+09:00",
                        "issuer_clear_visible_count": 2,
                        "issuer_clear_exact_code_count": 1,
                        "issuer_clear_alias_match_count": 0,
                        "issuer_clear_still_review_count": 1,
                        "generic_official_count": 0,
                        "issuer_clear_bridge_rate": 0.5,
                        "issuer_clear_topic_breakdown": {
                            "issuer_filing_official": {
                                "visible": 2,
                                "exact_code": 1,
                                "alias_match": 0,
                                "still_review": 1,
                            }
                        },
                    },
                ],
                "last_collect_summary": {
                    "captured_at": "2026-06-01T08:00:00+09:00",
                    "collector_mode": "rule_based",
                    "collected_count": 2,
                    "classified_count": 2,
                    "issuer_clear_visible_count": 2,
                    "issuer_clear_exact_code_count": 1,
                    "issuer_clear_alias_match_count": 0,
                    "issuer_clear_still_review_count": 1,
                    "generic_official_count": 0,
                    "issuer_clear_topic_breakdown": {
                        "issuer_filing_official": {
                            "visible": 2,
                            "exact_code": 1,
                            "alias_match": 0,
                            "still_review": 1,
                        }
                    },
                },
            }

            evidence_payload = api_server._build_longterm_evidence_payload(board)

        self.assertEqual(evidence_payload["last_collect_summary"]["collector_mode"], "rule_based")
        self.assertIn("issue_queue_count", evidence_payload)
        self.assertEqual(evidence_payload["issue_queue_count"], 0)
        self.assertEqual(
            evidence_payload["last_collect_summary"]["issuer_clear_topic_breakdown"]["issuer_filing_official"]["still_review"],
            1,
        )
        self.assertIn("mapping_audit", evidence_payload)
        self.assertEqual(evidence_payload["mapping_audit"]["issuer_clear_fast_path_pending_count"], 0)
        self.assertEqual(evidence_payload["mapping_audit"]["issuer_clear_fast_path_pending_topic_breakdown"], {})
        self.assertEqual(evidence_payload["mapping_audit"]["issuer_clear_fast_path_confirmed_count"], 0)
        self.assertEqual(evidence_payload["mapping_audit"]["issuer_clear_fast_path_confirmed_topic_breakdown"], {})
        self.assertIn("mapping_audit_trend_summary", evidence_payload)
        self.assertIn("mapping_audit_action_summary", evidence_payload)
        self.assertIn("current_focus", evidence_payload["mapping_audit_action_summary"])
        self.assertIn("current_focus_reason", evidence_payload["mapping_audit_action_summary"])
        self.assertEqual(evidence_payload["mapping_audit_action_summary"]["intake_focus"], "collect_has_issuer_clear_window_empty")
        self.assertIn("Latest scoped collect found 2 issuer-clear official rows", evidence_payload["mapping_audit_action_summary"]["intake_reason"])
        self.assertIn("Check queue filters", evidence_payload["mapping_audit_action_summary"]["intake_next_step"])
        self.assertIsNone(evidence_payload["mapping_audit_action_summary"]["fast_path_audit_focus"])
        self.assertIn("delta", evidence_payload["mapping_audit_trend_summary"])
        self.assertIn(
            "issuer_filing_official",
            evidence_payload["mapping_audit_trend_summary"]["delta"]["issuer_clear_topic_breakdown"],
        )

    def test_evidence_payload_uses_queue_counts_total_for_issue_queue_count(self) -> None:
        board = {
            "strategy_scope": "longterm_research_only",
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "freshness_status": "fresh",
            "requires_refresh_before_interpretation": False,
            "research_stale": False,
            "snapshot_stale": False,
            "evidence_board": {
                "groups": {
                    "score_input_ready": [],
                    "official_but_not_ready": [],
                    "watch_only": [],
                }
            },
        }

        with mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory:
            store_factory.return_value.load.return_value = {
                "schema_version": 1,
                "items": [
                    {"issue_id": "issue-1", "title": "Issuer notice row"},
                    {"issue_id": "issue-2", "title": "Issuer filing row"},
                ],
            }

            evidence_payload = api_server._build_longterm_evidence_payload(board)

        self.assertEqual(evidence_payload["issue_queue_count"], 2)

    def test_evidence_payload_includes_saved_evidence_repair_status_from_shared_state(self) -> None:
        board = {
            "strategy_scope": "longterm_research_only",
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "freshness_status": "fresh",
            "requires_refresh_before_interpretation": False,
            "research_stale": False,
            "snapshot_stale": False,
            "evidence_board": {
                "groups": {
                    "score_input_ready": [],
                    "official_but_not_ready": [],
                    "watch_only": [],
                }
            },
        }
        shared_state = {
            "saved_evidence_repair_status": {
                "status": "pending_file_lock",
                "label": "Saved evidence repair pending",
            }
        }
        with mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory:
            store_factory.return_value.load.return_value = {"schema_version": 1, "items": []}
            evidence_payload = api_server._build_longterm_evidence_payload(board, shared_state=shared_state)

        self.assertEqual(evidence_payload["saved_evidence_repair_status"]["status"], "pending_file_lock")
        self.assertEqual(evidence_payload["saved_evidence_repair_status"]["label"], "Saved evidence repair pending")

    def test_evidence_payload_prefers_shared_normalized_evidence_groups_for_official_contract_rows(self) -> None:
        board = {
            "strategy_scope": "longterm_research_only",
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "freshness_status": "fresh",
            "requires_refresh_before_interpretation": False,
            "research_stale": False,
            "snapshot_stale": False,
            "evidence_board": {
                "groups": {
                    "score_input_ready": [],
                    "official_but_not_ready": [
                        {
                            "title": "OpenDART generic row",
                            "source_name": "opendart.fss.or.kr",
                            "source_url": "https://opendart.fss.or.kr/intro/main.do",
                            "score_eligible": True,
                            "score_input_ready": False,
                            "news_topic_id": "",
                            "bridge_path": [],
                        }
                    ],
                    "watch_only": [],
                }
            },
        }
        shared_state = {
            "normalized_research_items": [
                {
                    "item_kind": "evidence",
                    "item_id": "opendart-stale",
                    "title": "OpenDART normalized row",
                    "claim": "OpenDART는 국내 상장사의 공식 공시 메타데이터와 원문 문서를 제공합니다.",
                    "source_name": "opendart.fss.or.kr",
                    "source_url": "https://opendart.fss.or.kr/intro/main.do",
                    "classification": "watch_only",
                    "watch_only": True,
                    "news_topic_id": "issuer_filing_official",
                    "news_topic_name": "Issuer filing / disclosure",
                    "bridge_path": ["source:disclosure", "topic:issuer_filing_official", "sub:Filing"],
                    "bridge_audit_scope": "generic official directory context",
                    "bridge_scope_priority": "outside initial 90% target",
                }
            ]
        }
        with mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory:
            store_factory.return_value.load.return_value = {"schema_version": 1, "items": []}

            evidence_payload = api_server._build_longterm_evidence_payload(board, shared_state=shared_state)

        official_rows = evidence_payload["groups"]["official_but_not_ready"]
        self.assertEqual(len(official_rows), 1)
        self.assertEqual(official_rows[0]["title"], "OpenDART normalized row")
        self.assertTrue(official_rows[0]["score_eligible"])
        self.assertFalse(official_rows[0]["score_input_ready"])
        self.assertEqual(official_rows[0]["news_topic_id"], "issuer_filing_official")
        self.assertIn("topic:issuer_filing_official", official_rows[0]["bridge_path"])

    def test_evidence_payload_overlays_promoted_issue_bridge_context_from_shared_state(self) -> None:
        board = {
            "strategy_scope": "longterm_research_only",
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "freshness_status": "fresh",
            "requires_refresh_before_interpretation": False,
            "research_stale": False,
            "snapshot_stale": False,
            "evidence_board": {
                "groups": {
                    "score_input_ready": [
                        {
                            "evidence_id": "issue-1",
                            "title": "Issuer-clear KIND notice",
                            "source_name": "KIND",
                            "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260528000001",
                            "score_eligible": True,
                            "score_input_ready": True,
                            "news_topic_id": "",
                            "bridge_path": [],
                        }
                    ],
                    "official_but_not_ready": [],
                    "watch_only": [],
                }
            },
        }
        shared_state = {
            "normalized_research_items": [
                {
                    "item_kind": "issue",
                    "item_id": "issue-1",
                    "title": "Issuer-clear KIND notice",
                    "claim": "Issuer-clear KIND notice",
                    "source_name": "KIND",
                    "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260528000001",
                    "classification": "operator_review",
                    "watch_only": True,
                    "promoted_at": "2026-06-01T12:03:53+09:00",
                    "news_topic_id": "issuer_notice_official",
                    "news_topic_name": "Issuer notice / exchange disclosure",
                    "bridge_path": ["source:exchange", "topic:issuer_notice_official", "sub:Issuer notice"],
                    "bridge_audit_scope": "issuer-clear official update",
                    "bridge_scope_priority": "inside initial 90% target",
                    "bridge_taxonomy_target": "disclosure > issuer notice",
                    "affected_codes": ["005930"],
                }
            ]
        }
        with mock.patch.object(api_server, "_build_longterm_issue_queue_store") as store_factory:
            store_factory.return_value.load.return_value = {"schema_version": 1, "items": []}

            evidence_payload = api_server._build_longterm_evidence_payload(board, shared_state=shared_state)

        promoted_rows = evidence_payload["groups"]["score_input_ready"]
        self.assertEqual(len(promoted_rows), 1)
        self.assertEqual(promoted_rows[0]["news_topic_id"], "issuer_notice_official")
        self.assertIn("topic:issuer_notice_official", promoted_rows[0]["bridge_path"])
        self.assertEqual(promoted_rows[0]["bridge_audit_scope"], "issuer-clear official update")
        self.assertEqual(promoted_rows[0]["bridge_taxonomy_target"], "disclosure > issuer notice")

    def test_themes_endpoint_exposes_freshness_contract(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "_longterm_rows_from_latest_snapshot", return_value=([], None)),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
        ):
            service = service_factory.return_value
            service.load_cached_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "freshness_status": "snapshot_stale",
                "requires_refresh_before_interpretation": True,
                "research_stale": False,
                "snapshot_stale": True,
                "candidates": [],
                "sectors": [],
                "evidence": [],
                "themes": [],
            }

            payload = api_server.longterm_themes()

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["freshness_status"], "snapshot_stale")
        self.assertTrue(payload["data"]["requires_refresh_before_interpretation"])
        self.assertFalse(payload["data"]["research_stale"])
        self.assertTrue(payload["data"]["snapshot_stale"])

    def test_summary_and_theme_endpoints_normalize_legacy_verified_policy_cache_with_real_service(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            taxonomy_path = tmp_path / "longterm_industry_taxonomy.json"
            theme_taxonomy_path = tmp_path / "longterm_theme_taxonomy.json"
            taxonomy_path.write_text((ROOT / "config" / "longterm_industry_taxonomy.json").read_text(encoding="utf-8"), encoding="utf-8")
            theme_taxonomy_path.write_text((ROOT / "config" / "longterm_theme_taxonomy.json").read_text(encoding="utf-8"), encoding="utf-8")
            store = LongTermResearchStore(tmp_path / "longterm_research.json")
            journal = LongTermReviewJournal(tmp_path / "longterm_review_log.json")
            service = LongTermResearchService(
                daily_cache_dir=tmp_path / "daily",
                taxonomy_path=taxonomy_path,
                theme_taxonomy_path=theme_taxonomy_path,
                store=store,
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
            with (
                mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
                mock.patch.object(api_server, "_longterm_rows_from_latest_snapshot", return_value=([], "2026-05-24T09:00:00+09:00")),
                mock.patch.object(api_server, "_build_longterm_service", return_value=service),
                mock.patch.object(api_server, "_build_longterm_review_journal", return_value=journal),
            ):
                summary_payload = api_server.longterm_summary()
                themes_payload = api_server.longterm_themes()
                theme_map_payload = api_server.longterm_theme_map()

        self.assertTrue(summary_payload["ok"])
        self.assertTrue(themes_payload["ok"])
        self.assertTrue(theme_map_payload["ok"])
        self.assertTrue(summary_payload["data"]["research_only"])
        self.assertFalse(summary_payload["data"]["order_enabled"])
        self.assertIn("기업 밸류업", [item["theme_name"] for item in summary_payload["data"]["themes"]])
        theme_row = next(item for item in themes_payload["data"]["themes"] if item["theme_id"] == "value_up_policy")
        theme_map_row = next(item for item in theme_map_payload["data"]["themes"] if item["theme_id"] == "value_up_policy")
        self.assertEqual(theme_row["theme_name"], "기업 밸류업")
        self.assertEqual(theme_map_row["theme_id"], "value_up_policy")
        self.assertEqual(theme_map_row["status"], "watch_only")

    def test_taxonomy_endpoint_includes_candidate_overlay_metrics(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            taxonomy_path = tmp_path / "longterm_industry_taxonomy.json"
            theme_taxonomy_path = tmp_path / "longterm_theme_taxonomy.json"
            taxonomy_path.write_text(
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
                                        "value_chains": [
                                            {
                                                "value_chain_key": "rocket_engine",
                                                "value_chain": "엔진",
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
                ),
                encoding="utf-8",
            )
            theme_taxonomy_path.write_text((ROOT / "config" / "longterm_theme_taxonomy.json").read_text(encoding="utf-8"), encoding="utf-8")
            store = LongTermResearchStore(tmp_path / "longterm_research.json")
            journal = LongTermReviewJournal(tmp_path / "longterm_review_log.json")
            service = LongTermResearchService(
                daily_cache_dir=tmp_path / "daily",
                taxonomy_path=taxonomy_path,
                theme_taxonomy_path=theme_taxonomy_path,
                store=store,
            )
            board = service.build_board(
                rows=[
                    RecommendationRowData(
                        rank=1,
                        total_score=85.0,
                        signal_state="BULLISH_CANDIDATE",
                        code="333333",
                        name="Rocket Engine Co",
                        group_key="space_rocket",
                        pattern_name="fixture",
                        pattern_score=62.0,
                        rs_score=81.0,
                        quality_score=70.0,
                        reason="fixture",
                        gap20=4.0,
                        gap60=8.0,
                        atr=2.8,
                        vol_ratio=1.2,
                    )
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )
            store.save(board)
            with (
                mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
                mock.patch.object(
                    api_server,
                    "_longterm_rows_from_latest_snapshot",
                    return_value=(
                        [
                            api_server._longterm_universe_item_to_row(
                                {
                                    "code": "333333",
                                    "name": "Rocket Engine Co",
                                    "group_key": "space_rocket",
                                    "industry": "우주항공",
                                    "sub_industry": "발사체/로켓",
                                    "value_chain": "엔진",
                                },
                                scanned_at="2026-05-24T09:00:00+09:00",
                            )
                        ],
                        "2026-05-24T09:00:00+09:00",
                    ),
                ),
                mock.patch.object(api_server, "_build_longterm_service", return_value=service),
                mock.patch.object(api_server, "_build_longterm_review_journal", return_value=journal),
            ):
                taxonomy_payload = api_server.longterm_taxonomy()

        self.assertTrue(taxonomy_payload["ok"])
        industry = taxonomy_payload["data"]["industries"][0]
        sub = industry["sub_industries"][0]
        chain = sub["value_chains"][0]
        self.assertEqual(industry["candidate_count"], 1)
        self.assertEqual(sub["candidate_count"], 1)
        self.assertEqual(chain["candidate_count"], 1)
        self.assertIn("derived", industry)
        self.assertIn("derived", sub)
        self.assertIn("derived", chain)
        self.assertIn("space_rocket", chain["linked_theme_ids"])
        self.assertIn("333333", chain["sample_codes"])

    def test_refresh_themes_returns_research_only_payload(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_theme_map_payload") as theme_map_builder,
            mock.patch.object(api_server, "load_snapshot_json", return_value=_snapshot()),
        ):
            service = service_factory.return_value
            service.refresh_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "candidates": [],
                "sectors": [],
                "evidence": [],
                "themes": [],
                "theme_map": {"themes": []},
                "taxonomy": {"industries": []},
            }
            theme_map_builder.return_value = {
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "themes": [],
            }

            payload = api_server.longterm_refresh_themes()

        self.assertTrue(payload["ok"])
        self.assertTrue(payload["data"]["research_only"])
        self.assertFalse(payload["data"]["order_enabled"])

    def test_refresh_themes_uses_cached_board_evidence_before_defaults(self) -> None:
        with (
            mock.patch.object(api_server, "_get_web_shell_service", side_effect=AssertionError("must not touch WebShellService")),
            mock.patch.object(api_server, "_build_longterm_service") as service_factory,
            mock.patch.object(api_server, "_build_longterm_theme_map_payload") as theme_map_builder,
            mock.patch.object(api_server, "_write_json_file_best_effort"),
            mock.patch.object(api_server, "_longterm_evidence_from_config_file", return_value=[]),
            mock.patch.object(api_server, "load_snapshot_json", return_value=_snapshot()),
        ):
            service = service_factory.return_value
            service.load_cached_board.return_value = {
                "evidence": [
                    {
                        "evidence_id": "cached-1",
                        "claim": "Cached theme evidence",
                        "source_url": "https://kind.krx.co.kr/",
                        "source_tier": "exchange",
                        "published_at": "2026-05-22T09:00:00+09:00",
                        "affected_sector": "space",
                        "affected_codes": ["005930"],
                        "affected_themes": ["space_rocket"],
                        "theme_id": "space_rocket",
                        "theme_name": "Rocket",
                    }
                ]
            }
            service.refresh_board.return_value = {
                "strategy_scope": "longterm_research_only",
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "candidates": [],
                "sectors": [],
                "evidence": [],
                "themes": [],
                "theme_map": {"themes": []},
                "taxonomy": {"industries": []},
            }
            theme_map_builder.return_value = {
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "themes": [],
            }

            payload = api_server.longterm_refresh_themes()

        self.assertTrue(payload["ok"])
        evidence_arg = service.refresh_board.call_args.kwargs["evidence_items"]
        self.assertEqual(evidence_arg[0].theme_id, "space_rocket")
        self.assertEqual(evidence_arg[0].affected_sector, "space")
        service.load_cached_board.assert_called_once()

    def test_longterm_rows_load_from_longterm_universe_snapshot_without_latest_scan_dependency(self) -> None:
        with TemporaryDirectory() as tmp:
            snapshot_path = Path(tmp) / "longterm_universe_snapshot.json"
            snapshot_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "strategy_scope": "longterm_research_only",
                        "generated_at": "2026-06-03T09:00:00+09:00",
                        "items": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "group_key": "semiconductor",
                                "industry": "반도체 제조업",
                                "sub_industry": "메모리",
                                "market": "유가",
                                "is_etf": False,
                                "daily_cache_ready": False,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.object(api_server, "load_snapshot_json", side_effect=AssertionError("must not touch latest_scan")),
                mock.patch.object(api_server, "_LONGTERM_UNIVERSE_SNAPSHOT_PATH", snapshot_path),
            ):
                rows, scanned_at = api_server._longterm_rows_from_latest_snapshot()

        self.assertEqual(scanned_at, "2026-06-03T09:00:00+09:00")
        self.assertEqual(rows[0].code, "005930")
        self.assertEqual(rows[0].group_key, "semiconductor")
        self.assertEqual(getattr(rows[0], "industry"), "반도체 제조업")
        self.assertEqual(getattr(rows[0], "sub_industry"), "메모리")
        self.assertEqual(getattr(rows[0], "market"), "유가")


    def test_universe_meta_by_code_merges_manual_aliases(self) -> None:
        with TemporaryDirectory() as tmp:
            universe_path = Path(tmp) / "longterm_universe_snapshot.json"
            alias_path = Path(tmp) / "entity_aliases.json"
            universe_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "strategy_scope": "longterm_research_only",
                        "generated_at": "2026-06-03T09:00:00+09:00",
                        "items": [{"code": "015760", "name": "한국전력", "group_key": "power_grid"}],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            alias_path.write_text(
                json.dumps({"aliases_by_code": {"015760": ["한전", "KEPCO"]}}, ensure_ascii=False),
                encoding="utf-8",
            )
            with (
                mock.patch.object(api_server, "_LONGTERM_UNIVERSE_SNAPSHOT_PATH", universe_path),
                mock.patch.object(api_server, "_LONGTERM_ENTITY_ALIAS_PATH", alias_path),
            ):
                payload = api_server._longterm_universe_meta_by_code()

        self.assertEqual(payload["015760"]["aliases"][0], "한국전력")
        self.assertIn("한전", payload["015760"]["aliases"])
        self.assertIn("KEPCO", payload["015760"]["aliases"])

    def test_taxonomy_payload_exposes_news_topic_bridge_rows(self) -> None:
        payload = api_server._build_longterm_taxonomy_payload(
            {
                "generated_at": "2026-05-30T09:00:00+09:00",
                "snapshot_scanned_at": "2026-05-30T08:30:00+09:00",
                "research_updated_at": "2026-05-30T09:00:00+09:00",
                "taxonomy": {
                    "schema_version": 2,
                    "industries": [],
                    "news_topics": [
                        {
                            "news_topic_id": "power_grid_expansion",
                            "news_topic_name": "Power Grid Expansion",
                            "bridge_path": ["theme:ai_power_grid", "industry:AI Infra"],
                            "mapped_theme_ids": ["ai_power_grid"],
                            "mapped_industries": ["AI Infra"],
                            "mapped_sub_industries": ["Power Infra"],
                            "mapped_value_chains": ["Transformer"],
                            "candidate_count": 3,
                            "sample_codes": ["005930"],
                        }
                    ],
                },
            }
        )

        self.assertTrue(payload["research_only"])
        self.assertEqual(payload["news_topics"][0]["news_topic_id"], "power_grid_expansion")
        self.assertIn("theme:ai_power_grid", payload["news_topics"][0]["bridge_path"])

    def test_taxonomy_payload_from_config_includes_official_bridge_topics(self) -> None:
        payload = api_server._build_longterm_taxonomy_payload()

        topics = {item["news_topic_id"]: item for item in payload["news_topics"]}
        self.assertIn("market_breadth_official", topics)
        self.assertIn("issuer_notice_official", topics)
        self.assertIn("issuer_filing_official", topics)
        self.assertEqual(topics["market_breadth_official"]["mapped_industries"], ["Exchange"])
        self.assertEqual(topics["issuer_notice_official"]["mapped_sub_industries"], ["Issuer notice"])
        self.assertEqual(topics["issuer_filing_official"]["mapped_value_chains"], ["Issuer filing document"])


if __name__ == "__main__":
    unittest.main()
