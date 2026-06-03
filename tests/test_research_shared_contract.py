from __future__ import annotations

import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import mock

from domains.events.event_store_infra import EventStore
from domains.longterm.research_store_infra import LongTermIssueQueueStore, LongTermResearchStore
from domains.research_shared.research_shared_service import ResearchSharedService


class ResearchSharedContractTest(unittest.TestCase):
    def test_load_state_builds_normalized_items_and_upstream_snapshot(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [{"code": "005930"}],
                    "themes": [{"theme_id": "ai"}],
                    "theme_map": {"themes": [{"theme_id": "ai"}]},
                    "evidence": [
                        {
                            "evidence_id": "ev-1",
                            "title": "Official contract",
                            "corp_name": "삼성전자",
                            "source_tier": "disclosure",
                            "published_at": "2026-05-28T09:00:00+09:00",
                            "affected_codes": ["005930"],
                            "theme_id": "space",
                            "news_topic_id": "rocket_launch",
                            "news_topic_name": "Rocket Launch",
                            "matched_aliases": ["발사체"],
                            "bridge_path": ["theme:space_rocket", "industry:우주항공"],
                            "score_eligible": True,
                            "score_input_ready": True,
                        }
                    ],
                }
            )
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "issue-1",
                            "title": "Theme queue item",
                            "source_tier": "major_news",
                            "published_at": "2026-05-28T10:00:00+09:00",
                            "affected_codes": ["000660"],
                            "review_status": "ai_draft",
                            "classification": {
                                "theme_id": "ai",
                                "news_topic_id": "power_grid_expansion",
                                "news_topic_name": "Power Grid Expansion",
                                "bridge_path": ["theme:ai_power_grid", "industry:AI 인프라"],
                                "entity_match_method": "name_alias",
                                "matched_company_aliases": ["한전"],
                            },
                            "mapping_audit_status": "confirmed_match",
                            "mapping_audited_at": "2026-05-30T06:20:00+09:00",
                        }
                    ],
                }
            )
            event_store.set("005930", {"code": "005930"})

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {"finnlp": {"repo": "AI4Finance-Foundation/FinNLP"}},
            )

            state = service.load_state()

        self.assertEqual(state["event_cache_count"], 0)
        self.assertEqual(state["event_cache_total_count"], 1)
        self.assertEqual(state["issue_queue_count"], 1)
        self.assertEqual(state["evidence_item_count"], 1)
        self.assertEqual(state["normalized_item_count"], 2)
        self.assertEqual(state["upstream_snapshot"]["finnlp"]["repo"], "AI4Finance-Foundation/FinNLP")
        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["ev-1"]["classification"], "score_input_ready")
        self.assertEqual(normalized["ev-1"]["claim"], "Official contract")
        self.assertEqual(normalized["ev-1"]["corp_name"], "삼성전자")
        self.assertFalse(normalized["ev-1"]["watch_only"])
        self.assertEqual(normalized["ev-1"]["mapping_method"], "exact_code")
        self.assertEqual(normalized["ev-1"]["news_topic_id"], "rocket_launch")
        self.assertIn("theme:space_rocket", normalized["ev-1"]["bridge_path"])
        self.assertEqual(normalized["issue-1"]["classification"], "ai_draft")
        self.assertTrue(normalized["issue-1"]["watch_only"])
        self.assertFalse(normalized["issue-1"]["review_required"])
        self.assertEqual(normalized["issue-1"]["mapping_method"], "alias_match")
        self.assertEqual(normalized["issue-1"]["news_topic_id"], "power_grid_expansion")
        self.assertEqual(normalized["issue-1"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["issue-1"]["mapping_audit_status"], "confirmed_match")

    def test_load_state_backfills_official_bridge_seed_for_legacy_evidence_rows(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "krx-legacy",
                            "title": "KRX market data legacy row",
                            "source_tier": "exchange",
                            "source_url": "https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
                            "score_eligible": False,
                            "score_input_ready": False,
                        },
                        {
                            "evidence_id": "kind-legacy",
                            "title": "KIND legacy row",
                            "source_tier": "exchange",
                            "source_url": "https://kind.krx.co.kr/",
                            "score_eligible": False,
                            "score_input_ready": False,
                        },
                        {
                            "evidence_id": "dart-legacy",
                            "title": "OpenDART legacy row",
                            "source_tier": "disclosure",
                            "source_url": "https://opendart.fss.or.kr/intro/main.do",
                            "score_eligible": False,
                            "score_input_ready": False,
                        },
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["krx-legacy"]["news_topic_id"], "market_breadth_official")
        self.assertIn("topic:market_breadth_official", normalized["krx-legacy"]["bridge_path"])
        self.assertEqual(normalized["krx-legacy"]["bridge_upgrade_template"], "exchange bridge")
        self.assertEqual(normalized["krx-legacy"]["bridge_upgrade_next_action"], "news-topic alias first")
        self.assertEqual(normalized["krx-legacy"]["bridge_seed_target"], "seed market-breadth topic + exchange taxonomy")
        self.assertEqual(normalized["krx-legacy"]["bridge_audit_scope"], "market-wide official context")
        self.assertEqual(normalized["krx-legacy"]["bridge_scope_priority"], "outside initial 90% target")
        self.assertEqual(normalized["krx-legacy"]["bridge_taxonomy_target"], "exchange > market breadth")
        self.assertEqual(normalized["krx-legacy"]["bridge_code_rule"], "wait for issuer-linked follow-on evidence before attaching a stock code")
        self.assertIn("industry:Exchange", normalized["krx-legacy"]["bridge_path"])
        self.assertEqual(normalized["krx-legacy"]["affected_industries"], ["Exchange"])
        self.assertEqual(normalized["krx-legacy"]["affected_sub_industries"], ["Market breadth"])
        self.assertEqual(normalized["kind-legacy"]["news_topic_id"], "issuer_notice_official")
        self.assertIn("topic:issuer_notice_official", normalized["kind-legacy"]["bridge_path"])
        self.assertEqual(normalized["kind-legacy"]["bridge_seed_followup"], "attach issuer code from the single-company exchange notice")
        self.assertEqual(normalized["kind-legacy"]["bridge_scope_priority"], "inside initial 90% target")
        self.assertEqual(normalized["kind-legacy"]["bridge_taxonomy_target"], "disclosure > issuer notice")
        self.assertIn("sub:Issuer notice", normalized["kind-legacy"]["bridge_path"])
        self.assertEqual(normalized["kind-legacy"]["affected_industries"], ["Disclosure"])
        self.assertEqual(normalized["kind-legacy"]["affected_sub_industries"], ["Issuer notice"])
        self.assertEqual(normalized["dart-legacy"]["news_topic_id"], "issuer_filing_official")
        self.assertIn("topic:issuer_filing_official", normalized["dart-legacy"]["bridge_path"])
        self.assertEqual(normalized["dart-legacy"]["bridge_upgrade_template"], "disclosure bridge")
        self.assertEqual(normalized["dart-legacy"]["bridge_audit_scope"], "issuer-clear official update")
        self.assertEqual(normalized["dart-legacy"]["bridge_code_rule"], "filing company should attach the issuer code")
        self.assertIn("sub:Filing", normalized["dart-legacy"]["bridge_path"])
        self.assertEqual(normalized["dart-legacy"]["affected_industries"], ["Disclosure"])
        self.assertEqual(normalized["dart-legacy"]["affected_sub_industries"], ["Filing"])

    def test_load_state_backfills_official_bridge_seed_for_real_viewer_urls_and_source_names(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [
                        {"code": "005930", "name": "삼성전자"},
                        {"code": "015760", "name": "한국전력공사"},
                    ],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "dart-viewer",
                            "title": "005930 삼성전자 사업보고서 제출",
                            "source_tier": "disclosure",
                            "source_name": "OpenDART",
                            "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                            "score_eligible": False,
                            "score_input_ready": False,
                        },
                        {
                            "evidence_id": "kind-viewer",
                            "title": "삼성전자 조회공시 관련 거래소 안내",
                            "source_tier": "exchange",
                            "source_name": "KIND",
                            "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260528000001",
                            "score_eligible": False,
                            "score_input_ready": False,
                        },
                    ],
                }
            )
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "dart-source-name-only",
                            "title": "KEPCO 사업보고서 제출",
                            "source_tier": "disclosure",
                            "source_name": "OpenDART",
                            "source_url": "",
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
                entity_alias_loader=lambda: {
                    "aliases_by_code": {
                        "015760": ["한국전력", "한전", "KEPCO"],
                    }
                },
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["dart-viewer"]["news_topic_id"], "issuer_filing_official")
        self.assertEqual(normalized["dart-viewer"]["bridge_taxonomy_target"], "disclosure > filing")
        self.assertEqual(normalized["dart-viewer"]["bridge_scope_priority"], "inside initial 90% target")
        self.assertEqual(normalized["dart-viewer"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["dart-viewer"]["mapping_method"], "exact_code")
        self.assertEqual(normalized["kind-viewer"]["news_topic_id"], "issuer_notice_official")
        self.assertEqual(normalized["kind-viewer"]["bridge_taxonomy_target"], "disclosure > issuer notice")
        self.assertEqual(normalized["kind-viewer"]["bridge_scope_priority"], "inside initial 90% target")
        self.assertEqual(normalized["kind-viewer"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["kind-viewer"]["mapping_method"], "alias_match")
        self.assertEqual(normalized["dart-source-name-only"]["news_topic_id"], "issuer_filing_official")
        self.assertEqual(normalized["dart-source-name-only"]["bridge_taxonomy_target"], "disclosure > filing")
        self.assertEqual(normalized["dart-source-name-only"]["affected_codes"], ["015760"])
        self.assertEqual(normalized["dart-source-name-only"]["mapping_method"], "alias_match")

    def test_load_state_persists_official_evidence_repairs_for_saved_rows(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [{"code": "005930", "name": "Samsung Electronics"}],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "kind-saved-official-evidence",
                            "title": "기업지배구조 보고서 공시",
                            "claim": "삼성전자 기업지배구조 보고서 공시",
                            "corp_name": "삼성전자",
                            "source_tier": "disclosure",
                            "source_name": "KIND",
                            "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260601000268",
                            "affected_codes": ["005930"],
                            "source_class": "issuer_event",
                            "news_topic_id": "",
                            "news_topic_name": "",
                            "bridge_path": [],
                            "mapping_method": "",
                            "entity_match_method": "",
                            "score_eligible": True,
                            "score_input_ready": True,
                        }
                    ],
                }
            )
            issue_store.save({"schema_version": 1, "items": []})

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()
            normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
            saved = (longterm_store.load() or {}).get("evidence", [])[0]

        self.assertEqual(normalized["kind-saved-official-evidence"]["news_topic_id"], "issuer_notice_official")
        self.assertIn("topic:issuer_notice_official", normalized["kind-saved-official-evidence"]["bridge_path"])
        self.assertEqual(normalized["kind-saved-official-evidence"]["mapping_method"], "exact_code")
        self.assertEqual(normalized["kind-saved-official-evidence"]["entity_match_method"], "explicit_code")
        self.assertEqual(saved["news_topic_id"], "issuer_notice_official")
        self.assertEqual(saved["news_topic_name"], "Issuer notice / exchange disclosure")
        self.assertIn("topic:issuer_notice_official", saved["bridge_path"])
        self.assertEqual(saved["mapping_method"], "exact_code")
        self.assertEqual(saved["entity_match_method"], "explicit_code")

    def test_load_state_keeps_runtime_repaired_evidence_board_when_saved_file_is_locked(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [{"code": "005930", "name": "Samsung Electronics"}],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "kind-locked-official-evidence",
                            "title": "기업지배구조 보고서 공시",
                            "claim": "삼성전자 기업지배구조 보고서 공시",
                            "corp_name": "삼성전자",
                            "source_tier": "disclosure",
                            "source_name": "KIND",
                            "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260601000268",
                            "affected_codes": ["005930"],
                            "source_class": "issuer_event",
                            "news_topic_id": "",
                            "news_topic_name": "",
                            "bridge_path": [],
                            "mapping_method": "",
                            "entity_match_method": "",
                            "score_eligible": True,
                            "score_input_ready": True,
                        }
                    ],
                    "evidence_board": {
                        "groups": {
                            "score_input_ready": [
                                {
                                    "evidence_id": "kind-locked-official-evidence",
                                    "title": "기업지배구조 보고서 공시",
                                    "news_topic_id": "",
                                    "bridge_path": [],
                                }
                            ],
                            "official_but_not_ready": [],
                            "watch_only": [],
                        },
                        "counts": {"score_input_ready": 0, "official_but_not_ready": 99, "watch_only": 0},
                    },
                }
            )
            issue_store.save({"schema_version": 1, "items": []})

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            with mock.patch.object(longterm_store, "save", side_effect=PermissionError("[WinError 5] access denied")):
                state = service.load_state()

            runtime_board = state["longterm_board"]
            runtime_row = runtime_board["evidence_board"]["groups"]["score_input_ready"][0]
            saved_row = (longterm_store.load() or {}).get("evidence", [])[0]

        self.assertEqual(runtime_row["news_topic_id"], "issuer_notice_official")
        self.assertIn("topic:issuer_notice_official", runtime_row["bridge_path"])
        self.assertEqual(runtime_board["evidence_board"]["counts"]["score_input_ready"], 1)
        self.assertEqual(runtime_board["evidence_board"]["counts"]["official_but_not_ready"], 0)
        self.assertEqual(state["saved_evidence_repair_status"]["status"], "pending_file_lock")
        self.assertEqual(state["saved_evidence_repair_status"]["persist_blocker"], "file_lock")
        self.assertEqual(saved_row["news_topic_id"], "")

    def test_load_state_backfills_official_bridge_seed_for_domain_style_source_names(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [
                        {"code": "005930", "name": "삼성전자"},
                        {"code": "015760", "name": "한국전력공사"},
                    ],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "kind-domain-name-only",
                            "title": "기업지배구조 보고서 공시",
                            "corp_name": "삼성전자",
                            "source_tier": "disclosure",
                            "source_name": "kind.krx.co.kr",
                            "source_url": "",
                            "score_eligible": False,
                            "score_input_ready": False,
                        }
                    ],
                }
            )
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "dart-domain-name-only",
                            "title": "Business Report",
                            "corp_name": "KEPCO",
                            "source_tier": "disclosure",
                            "source_name": "opendart.fss.or.kr",
                            "source_url": "",
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
                entity_alias_loader=lambda: {
                    "aliases_by_code": {
                        "015760": ["한전", "KEPCO"],
                    }
                },
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["kind-domain-name-only"]["news_topic_id"], "issuer_notice_official")
        self.assertIn("topic:issuer_notice_official", normalized["kind-domain-name-only"]["bridge_path"])
        self.assertEqual(normalized["kind-domain-name-only"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["kind-domain-name-only"]["mapping_method"], "alias_match")
        self.assertEqual(normalized["dart-domain-name-only"]["news_topic_id"], "issuer_filing_official")
        self.assertIn("topic:issuer_filing_official", normalized["dart-domain-name-only"]["bridge_path"])
        self.assertEqual(normalized["dart-domain-name-only"]["affected_codes"], ["015760"])
        self.assertEqual(normalized["dart-domain-name-only"]["mapping_method"], "alias_match")

    def test_load_state_preserves_explicit_issuer_topic_for_data_krx_source_rows(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save({"candidates": [], "themes": [], "theme_map": {"themes": []}, "evidence": []})
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "krx-explicit-notice",
                            "title": "KRX issuer-clear row",
                            "claim": "005930 Samsung Electronics KRX issuer-clear row",
                            "corp_name": "Samsung Electronics",
                            "source_tier": "exchange",
                            "source_name": "data.krx.co.kr",
                            "source_url": "https://data.krx.co.kr/contents/MDC/STAT/standard/MDCSTAT00001",
                            "affected_codes": ["005930"],
                            "news_topic_id": "issuer_notice_official",
                            "news_topic_name": "",
                            "bridge_path": [],
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["krx-explicit-notice"]["news_topic_id"], "issuer_notice_official")
        self.assertEqual(normalized["krx-explicit-notice"]["news_topic_name"], "Issuer notice / exchange disclosure")
        self.assertIn("topic:issuer_notice_official", normalized["krx-explicit-notice"]["bridge_path"])
        self.assertEqual(normalized["krx-explicit-notice"]["bridge_audit_scope"], "issuer-clear official update")
        self.assertEqual(normalized["krx-explicit-notice"]["bridge_scope_priority"], "inside initial 90% target")

    def test_load_state_marks_generic_official_directory_rows_from_domain_style_source_name_outside_scope(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save({"candidates": [], "themes": [], "theme_map": {"themes": []}, "evidence": []})
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "kind-domain-directory",
                            "title": "KIND는 상장사 공시와 거래소 공지를 확인하는 KRX 공식 채널입니다.",
                            "source_tier": "disclosure",
                            "source_name": "kind.krx.co.kr",
                            "source_url": "",
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["kind-domain-directory"]["bridge_audit_scope"], "generic official directory context")
        self.assertEqual(normalized["kind-domain-directory"]["bridge_scope_priority"], "outside initial 90% target")
        self.assertEqual(normalized["kind-domain-directory"]["entity_match_method"], "source_directory")
        self.assertEqual(
            normalized["kind-domain-directory"]["bridge_code_rule"],
            "wait for an issuer-clear exchange notice before attaching a stock code",
        )

    def test_load_state_extracts_inline_stock_code_from_official_titles(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "kind-inline",
                            "title": "삼성전자(005930) 조회공시 관련 거래소 안내",
                            "source_tier": "exchange",
                            "source_url": "https://kind.krx.co.kr/",
                            "score_eligible": False,
                            "score_input_ready": False,
                        }
                    ],
                }
            )
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "dart-inline",
                            "title": "005930 삼성전자 사업보고서 제출",
                            "source_tier": "disclosure",
                            "source_url": "https://opendart.fss.or.kr/intro/main.do",
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["kind-inline"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["kind-inline"]["entity_match_method"], "explicit_code")
        self.assertEqual(normalized["kind-inline"]["mapping_method"], "exact_code")
        self.assertFalse(normalized["kind-inline"]["review_required"])
        self.assertEqual(normalized["dart-inline"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["dart-inline"]["entity_match_method"], "explicit_code")
        self.assertEqual(normalized["dart-inline"]["mapping_method"], "exact_code")
        self.assertFalse(normalized["dart-inline"]["review_required"])

    def test_load_state_resolves_unique_candidate_name_from_official_titles(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [
                        {"code": "005930", "name": "삼성전자"},
                        {"code": "000660", "name": "SK하이닉스"},
                    ],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "kind-name",
                            "title": "삼성전자 조회공시 관련 거래소 안내",
                            "source_tier": "exchange",
                            "source_url": "https://kind.krx.co.kr/",
                            "score_eligible": False,
                            "score_input_ready": False,
                        }
                    ],
                }
            )
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "dart-name",
                            "title": "삼성전자 사업보고서 제출",
                            "source_tier": "disclosure",
                            "source_url": "https://opendart.fss.or.kr/intro/main.do",
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["kind-name"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["kind-name"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["kind-name"]["mapping_method"], "alias_match")
        self.assertIn("삼성전자", normalized["kind-name"]["matched_company_aliases"])
        self.assertFalse(normalized["kind-name"]["review_required"])
        self.assertEqual(normalized["dart-name"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["dart-name"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["dart-name"]["mapping_method"], "alias_match")
        self.assertIn("삼성전자", normalized["dart-name"]["matched_company_aliases"])
        self.assertFalse(normalized["dart-name"]["review_required"])

    def test_load_state_resolves_company_marker_variants_from_official_titles(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [
                        {"code": "005930", "name": "삼성전자"},
                        {"code": "000660", "name": "SK하이닉스"},
                    ],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "kind-corp-marker",
                            "title": "(주) 삼성전자 조회공시 관련 거래소 안내",
                            "source_tier": "exchange",
                            "source_url": "https://kind.krx.co.kr/",
                            "score_eligible": False,
                            "score_input_ready": False,
                        }
                    ],
                }
            )
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "dart-corp-marker",
                            "title": "주식회사 삼성전자 사업보고서 제출",
                            "source_tier": "disclosure",
                            "source_url": "https://opendart.fss.or.kr/intro/main.do",
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["kind-corp-marker"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["kind-corp-marker"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["kind-corp-marker"]["mapping_method"], "alias_match")
        self.assertIn("삼성전자", normalized["kind-corp-marker"]["matched_company_aliases"])
        self.assertFalse(normalized["kind-corp-marker"]["review_required"])
        self.assertEqual(normalized["dart-corp-marker"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["dart-corp-marker"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["dart-corp-marker"]["mapping_method"], "alias_match")
        self.assertIn("삼성전자", normalized["dart-corp-marker"]["matched_company_aliases"])
        self.assertFalse(normalized["dart-corp-marker"]["review_required"])

    def test_load_state_reuses_manual_entity_aliases_for_official_titles(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [
                        {"code": "015760", "name": "한국전력공사"},
                        {"code": "005930", "name": "삼성전자"},
                    ],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "kind-manual-alias",
                            "title": "한전 조회공시 관련 거래소 안내",
                            "source_tier": "exchange",
                            "source_url": "https://kind.krx.co.kr/",
                            "score_eligible": False,
                            "score_input_ready": False,
                        }
                    ],
                }
            )
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "dart-manual-alias",
                            "title": "KEPCO 사업보고서 제출",
                            "source_tier": "disclosure",
                            "source_url": "https://opendart.fss.or.kr/intro/main.do",
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
                entity_alias_loader=lambda: {
                    "aliases_by_code": {
                        "015760": ["한국전력", "한전", "KEPCO"],
                    }
                },
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["kind-manual-alias"]["affected_codes"], ["015760"])
        self.assertEqual(normalized["kind-manual-alias"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["kind-manual-alias"]["mapping_method"], "alias_match")
        self.assertIn("한전", normalized["kind-manual-alias"]["matched_company_aliases"])
        self.assertFalse(normalized["kind-manual-alias"]["review_required"])
        self.assertEqual(normalized["dart-manual-alias"]["affected_codes"], ["015760"])
        self.assertEqual(normalized["dart-manual-alias"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["dart-manual-alias"]["mapping_method"], "alias_match")
        self.assertIn("KEPCO", normalized["dart-manual-alias"]["matched_company_aliases"])
        self.assertFalse(normalized["dart-manual-alias"]["review_required"])

    def test_load_state_resolves_generic_official_titles_from_corp_name_context(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [
                        {"code": "005930", "name": "삼성전자"},
                        {"code": "000660", "name": "SK하이닉스"},
                    ],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "dart-generic-title",
                            "title": "사업보고서",
                            "corp_name": "삼성전자",
                            "source_tier": "disclosure",
                            "source_name": "OpenDART",
                            "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                            "score_eligible": False,
                            "score_input_ready": False,
                        }
                    ],
                }
            )
            issue_store.save(
                {
                    "schema_version": 1,
                    "items": [
                        {
                            "issue_id": "kind-generic-title",
                            "title": "조회공시 요구",
                            "corp_name": "삼성전자",
                            "source_tier": "exchange",
                            "source_name": "KIND",
                            "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260528000002",
                            "review_status": "queued",
                        }
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["dart-generic-title"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["dart-generic-title"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["dart-generic-title"]["mapping_method"], "alias_match")
        self.assertIn("삼성전자", normalized["dart-generic-title"]["matched_company_aliases"])
        self.assertFalse(normalized["dart-generic-title"]["review_required"])
        self.assertEqual(normalized["kind-generic-title"]["affected_codes"], ["005930"])
        self.assertEqual(normalized["kind-generic-title"]["entity_match_method"], "name_alias")
        self.assertEqual(normalized["kind-generic-title"]["mapping_method"], "alias_match")
        self.assertIn("삼성전자", normalized["kind-generic-title"]["matched_company_aliases"])
        self.assertFalse(normalized["kind-generic-title"]["review_required"])

    def test_load_state_marks_generic_official_directory_rows_outside_issuer_clear_scope(self) -> None:
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            longterm_store = LongTermResearchStore(root / "longterm.json")
            issue_store = LongTermIssueQueueStore(root / "issues.json")
            event_store = EventStore(root / "events.json")

            longterm_store.save(
                {
                    "candidates": [],
                    "themes": [],
                    "theme_map": {"themes": []},
                    "evidence": [
                        {
                            "evidence_id": "kind-directory",
                            "title": "KIND는 상장사 공시와 거래소 공지를 확인하는 KRX 공식 채널입니다.",
                            "source_tier": "exchange",
                            "source_url": "https://kind.krx.co.kr/",
                            "score_eligible": False,
                            "score_input_ready": False,
                        },
                        {
                            "evidence_id": "dart-directory",
                            "title": "OpenDART는 국내 상장사의 공식 공시 메타데이터와 원문 문서를 제공합니다.",
                            "source_tier": "disclosure",
                            "source_url": "https://opendart.fss.or.kr/intro/main.do",
                            "score_eligible": False,
                            "score_input_ready": False,
                        },
                    ],
                }
            )

            service = ResearchSharedService(
                longterm_store=longterm_store,
                issue_queue_store=issue_store,
                event_store=event_store,
                upstream_snapshot_loader=lambda: {},
            )

            state = service.load_state()

        normalized = {item["item_id"]: item for item in state["normalized_research_items"]}
        self.assertEqual(normalized["kind-directory"]["bridge_audit_scope"], "generic official directory context")
        self.assertEqual(normalized["kind-directory"]["bridge_scope_priority"], "outside initial 90% target")
        self.assertEqual(normalized["kind-directory"]["bridge_upgrade_next_action"], "collect issuer-clear row first")
        self.assertEqual(normalized["kind-directory"]["entity_match_method"], "source_directory")
        self.assertEqual(normalized["dart-directory"]["bridge_audit_scope"], "generic official directory context")
        self.assertEqual(normalized["dart-directory"]["bridge_scope_priority"], "outside initial 90% target")
        self.assertEqual(normalized["dart-directory"]["bridge_upgrade_next_action"], "collect issuer-clear row first")
        self.assertEqual(normalized["dart-directory"]["entity_match_method"], "source_directory")


if __name__ == "__main__":
    unittest.main()
