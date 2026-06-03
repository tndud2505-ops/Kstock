from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AI_DIGEST_PATH = ROOT / "domains" / "events" / "ai_digest_domain.py"
API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
STOCK_API_PATH = ROOT / "KIWOMWEB" / "src" / "api" / "stockApi.ts"
RESEARCH_LAB_API_PATH = ROOT / "KIWOMWEB" / "src" / "api" / "researchLabApi.ts"
CHART_TYPES_PATH = ROOT / "KIWOMWEB" / "src" / "types" / "chart.ts"
RESEARCH_LAB_TYPES_PATH = ROOT / "KIWOMWEB" / "src" / "types" / "researchLab.ts"
STOCK_DETAIL_PAGE_PATH = ROOT / "KIWOMWEB" / "src" / "pages" / "StockDetailPage.tsx"
RESEARCH_LAB_PAGE_PATH = ROOT / "KIWOMWEB" / "src" / "pages" / "ResearchLabPage.tsx"
APP_PATH = ROOT / "KIWOMWEB" / "src" / "app" / "App.tsx"
SIDENAV_PATH = ROOT / "KIWOMWEB" / "src" / "components" / "layout" / "SideNav.tsx"


def _load_module(path: Path, name: str):
    if not path.exists():
        raise AssertionError(f"Missing required file: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"Unable to load module from: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AiIntelBackendContractTest(unittest.TestCase):
    def test_ai_digest_domain_exists_and_classifies_event_payload(self) -> None:
        module = _load_module(AI_DIGEST_PATH, "ai_digest_domain_test")
        builder = getattr(module, "build_stock_ai_intel_payload", None)
        self.assertTrue(callable(builder), "build_stock_ai_intel_payload should exist")

        payload = builder(
            {
                "code": "005930",
                "name": "Samsung Electronics",
                "last_updated_at": "2026-05-28T09:10:00+09:00",
                "last_event_summary": "earnings momentum improved",
                "direct_events": [
                    {
                        "source": "news",
                        "title": "Samsung Electronics earnings improved",
                        "summary": "earnings momentum improved",
                        "direction": "positive",
                        "severity": 4,
                        "published_at": "2026-05-28T09:10:00+09:00",
                        "tag": "earnings",
                    }
                ],
                "sector_events": [
                    {
                        "source": "news",
                        "title": "Semiconductor cycle improved",
                        "summary": "sector rebound",
                        "direction": "positive",
                        "severity": 3,
                        "published_at": "2026-05-28T08:40:00+09:00",
                        "tag": "sector",
                    }
                ],
                "macro_events": [],
                "top_risks": ["valuation"],
                "top_catalysts": ["earnings"],
                "total_events": 2,
                "queries": ["Samsung Electronics"],
                "provider_mode": "sample",
            }
        )

        self.assertEqual(payload["code"], "005930")
        self.assertEqual(payload["nlp"]["event_regime"], "supportive")
        self.assertIn("earnings", payload["gpt"]["headline"])
        self.assertTrue(payload["gpt"]["watch_only"])
        self.assertFalse(payload["gpt"]["order_link_allowed"])
        self.assertIn("finnlp", payload["upstream"])
        self.assertIn("fingpt", payload["upstream"])

    def test_research_lab_summary_includes_real_shared_item_samples(self) -> None:
        module = _load_module(AI_DIGEST_PATH, "ai_digest_domain_summary_test")
        builder = getattr(module, "build_research_lab_summary", None)
        self.assertTrue(callable(builder), "build_research_lab_summary should exist")

        payload = builder(
            snapshot_meta={"snapshot_updated_at": "2026-05-28T09:10:00+09:00"},
            shared_state={
                "event_cache_count": 3,
                "event_cache_total_count": 9,
                "event_cache_recent_window_minutes": 30,
                "candidates": [{"code": "005930"}],
                "normalized_item_count": 3,
                "issue_queue_count": 2,
                "evidence_item_count": 1,
                "normalized_research_items": [
                    {
                        "item_id": "ev-1",
                        "item_kind": "evidence",
                        "corp_name": "Samsung Electronics",
                        "title": "Semiconductor investment update",
                        "code": "005930",
                        "source_tier": "official",
                        "published_at": "2026-05-28T08:00:00+09:00",
                        "theme_id": "semiconductor",
                        "classification": "score_input_ready",
                        "watch_only": False,
                        "bridge_audit_scope": "issuer-clear official update",
                        "mapping_method": "exact_code",
                    },
                    {
                        "item_id": "is-1",
                        "item_kind": "issue",
                        "title": "Queue item",
                        "code": None,
                        "source_tier": "major_news",
                        "published_at": "2026-05-28T07:00:00+09:00",
                        "theme_id": None,
                        "classification": "queued",
                        "watch_only": True,
                        "review_required": True,
                    },
                    {
                        "item_id": "is-2",
                        "item_kind": "issue",
                        "title": "OpenDART source directory",
                        "code": None,
                        "source_tier": "disclosure",
                        "published_at": "2026-05-28T06:00:00+09:00",
                        "theme_id": None,
                        "classification": "watch_only",
                        "watch_only": True,
                        "bridge_audit_scope": "generic official directory context",
                        "mapping_audit_status": "confirmed_match",
                    },
                ],
                "upstream_snapshot": {
                    "vendor_root": "C:\\vendor",
                    "finnlp": {"repo": "AI4Finance-Foundation/FinNLP", "commit_short": "abc12345", "news_collector_count": 2, "announcement_collector_count": 1},
                    "fingpt": {"repo": "AI4Finance-Foundation/FinGPT", "commit_short": "def67890", "benchmark_task_count": 4},
                    "finrl": {"repo": "AI4Finance-Foundation/FinRL-Trading", "commit_short": "ghi90123", "strategy_file_count": 5},
                },
                "issue_queue": {
                    "last_collect_summary": {
                        "captured_at": "2026-05-28T09:05:00+09:00",
                        "collector_mode": "rule_based",
                        "collected_count": 2,
                        "classified_count": 2,
                        "issuer_clear_visible_count": 1,
                        "issuer_clear_exact_code_count": 1,
                        "issuer_clear_alias_match_count": 0,
                        "issuer_clear_still_review_count": 0,
                        "generic_official_count": 1,
                        "issuer_clear_bridge_rate": 1.0,
                        "mapping_method_counts": {"exact_code": 1, "weak_signal": 1},
                        "source_counts": {"OpenDART": 1, "KIND": 1},
                        "issuer_clear_topic_breakdown": {
                            "issuer_filing_official": {"visible": 1, "exact_code": 1, "alias_match": 0, "still_review": 0}
                        },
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
                    "mapping_audit_history": [
                        {
                            "captured_at": "2026-05-28T05:00:00+09:00",
                            "issuer_clear_visible_count": 1,
                            "issuer_clear_exact_code_count": 0,
                            "issuer_clear_alias_match_count": 0,
                            "issuer_clear_fast_path_confirmed_count": 0,
                            "issuer_clear_fast_path_confirmed_exact_count": 0,
                            "issuer_clear_fast_path_confirmed_alias_count": 0,
                            "issuer_clear_fast_path_confirmed_topic_breakdown": {},
                            "issuer_clear_still_review_count": 1,
                            "generic_official_count": 1,
                            "issuer_clear_bridge_rate": 0.0,
                            "issuer_clear_topic_breakdown": {
                                "issuer_filing_official": {"visible": 1, "exact_code": 0, "alias_match": 0, "still_review": 1}
                            },
                        },
                        {
                            "captured_at": "2026-05-28T09:00:00+09:00",
                            "issuer_clear_visible_count": 1,
                            "issuer_clear_exact_code_count": 1,
                            "issuer_clear_alias_match_count": 0,
                            "issuer_clear_fast_path_confirmed_count": 1,
                            "issuer_clear_fast_path_confirmed_exact_count": 1,
                            "issuer_clear_fast_path_confirmed_alias_count": 0,
                            "issuer_clear_fast_path_confirmed_topic_breakdown": {
                                "issuer_filing_official": {"exact_code": 1, "alias_match": 0, "total": 1}
                            },
                            "issuer_clear_still_review_count": 0,
                            "generic_official_count": 1,
                            "issuer_clear_bridge_rate": 1.0,
                            "issuer_clear_topic_breakdown": {
                                "issuer_filing_official": {"visible": 1, "exact_code": 1, "alias_match": 0, "still_review": 0}
                            },
                        },
                    ],
                },
            },
        )

        self.assertEqual(payload["watch_only_item_count"], 2)
        self.assertEqual(payload["code_linked_item_count"], 1)
        self.assertEqual(payload["official_item_count"], 2)
        self.assertEqual(payload["pending_review_count"], 1)
        self.assertEqual(payload["promoted_item_count"], 1)
        self.assertEqual(payload["mapping_review_required_count"], 1)
        self.assertEqual(payload["mapping_reviewed_count"], 1)
        self.assertEqual(payload["mapping_confirmed_count"], 1)
        self.assertAlmostEqual(payload["mapping_audited_match_rate"], 1.0)
        self.assertEqual(payload["issuer_clear_visible_count"], 0)
        self.assertEqual(payload["issuer_clear_exact_code_count"], 0)
        self.assertEqual(payload["issuer_clear_fast_path_confirmed_count"], 1)
        self.assertEqual(payload["issuer_clear_last_collect_summary"]["issuer_clear_exact_code_count"], 1)
        self.assertEqual(
            payload["issuer_clear_last_collect_summary"]["source_readiness"]["opendart_official_disclosures"]["status"],
            "missing_api_key",
        )
        self.assertEqual(payload["issuer_clear_trend_summary"]["delta"]["issuer_clear_exact_code_count"], 1)
        self.assertEqual(payload["recent_research_items"][0]["item_id"], "ev-1")
        self.assertEqual(payload["freshness_contract"]["summary_refetch_seconds"], 120)
        self.assertEqual(payload["operator_views"][0]["api_path"], "/api/research-lab/summary")
        self.assertIn("ResearchSharedService.load_state()", payload["operator_views"][0]["shared_loader"])
        self.assertIn("guardrail_items", payload)
        self.assertIn("blocker_items", payload)

    def test_research_lab_summary_prefers_queue_mapping_audit_for_issuer_clear_counts(self) -> None:
        module = _load_module(AI_DIGEST_PATH, "ai_digest_domain_summary_queue_audit_test")
        builder = getattr(module, "build_research_lab_summary", None)
        self.assertTrue(callable(builder), "build_research_lab_summary should exist")

        payload = builder(
            snapshot_meta={"snapshot_updated_at": "2026-06-01T12:20:19+09:00"},
            shared_state={
                "normalized_research_items": [
                    {
                        "item_id": "issue-1",
                        "item_kind": "issue",
                        "title": "Issuer notice row",
                        "source_tier": "disclosure",
                        "bridge_audit_scope": "issuer-clear official update",
                        "mapping_method": "exact_code",
                        "mapping_audit_status": "confirmed_match",
                    },
                    {
                        "item_id": "issue-1",
                        "item_kind": "evidence",
                        "title": "Issuer notice row",
                        "source_tier": "disclosure",
                        "bridge_audit_scope": "issuer-clear official update",
                        "mapping_method": "exact_code",
                        "promoted_at": "2026-06-01T12:08:21+09:00",
                    },
                ],
                "issue_queue": {
                    "mapping_audit": {
                        "issuer_clear_visible_count": 1,
                        "issuer_clear_exact_code_count": 1,
                        "issuer_clear_alias_match_count": 0,
                        "issuer_clear_still_review_count": 0,
                        "generic_official_count": 0,
                        "issuer_clear_bridge_rate": 1.0,
                        "issuer_clear_topic_breakdown": {
                            "issuer_notice_official": {"visible": 1, "exact_code": 1, "alias_match": 0, "still_review": 0}
                        },
                    }
                },
            },
        )

        self.assertEqual(payload["issuer_clear_visible_count"], 1)
        self.assertEqual(payload["issuer_clear_exact_code_count"], 1)
        self.assertEqual(payload["issuer_clear_alias_match_count"], 0)
        self.assertEqual(payload["issuer_clear_still_review_count"], 0)
        self.assertAlmostEqual(payload["issuer_clear_bridge_rate"], 1.0)
        self.assertEqual(payload["issuer_clear_topic_breakdown"]["issuer_notice_official"]["visible"], 1)

    def test_research_lab_summary_surfaces_queue_mapping_audit_action_summary(self) -> None:
        module = _load_module(AI_DIGEST_PATH, "ai_digest_domain_summary_action_summary_test")
        builder = getattr(module, "build_research_lab_summary", None)
        self.assertTrue(callable(builder), "build_research_lab_summary should exist")

        payload = builder(
            snapshot_meta={"snapshot_updated_at": "2026-06-01T16:03:42+09:00"},
            shared_state={
                "issue_queue": {
                    "mapping_audit_action_summary": {
                        "current_focus": "issuer_clear_scope_complete",
                        "current_focus_reason": "Scoped issuer-clear official audit is complete: confirmed 10/10.",
                        "intake_focus": "issuer_filing_source_unavailable",
                        "intake_focus_label": "Seed filing intake first",
                        "intake_reason": "OpenDART is not configured.",
                        "intake_blocker_label": "OpenDART filing blocked: missing api key",
                        "intake_next_step": "Set OPENDART_API_KEY and rerun scoped collect.",
                        "next_workbench_label": "Seed issuer_filing_official intake, not more notice review",
                        "next_workbench_scope": "external_config",
                        "next_workbench_surface_label": "Outside current research surfaces",
                        "next_workbench_route": None,
                        "external_gate_key": "OPENDART_API_KEY",
                        "external_gate_status": "missing",
                        "external_gate_label": "Configure OpenDART key",
                        "external_gate_reason": "OpenDART filing blocked: missing api key",
                        "external_gate_next_step": "Set OPENDART_API_KEY and rerun scoped collect.",
                        "lane_statuses": [
                            {
                                "topic_key": "issuer_notice_official",
                                "topic_label": "notice",
                                "status": "scope_complete",
                                "visible_count": 10,
                                "exact_count": 10,
                                "alias_count": 0,
                                "review_count": 0,
                                "pending_count": 0,
                                "confirmed_count": 10,
                                "source_name": "KIND",
                                "source_status": "ready",
                                "reason": "notice lane is already confirmed",
                                "next_step": "Move to the next official lane or seed new issuer-clear intake.",
                            },
                            {
                                "topic_key": "issuer_filing_official",
                                "topic_label": "filing",
                                "status": "source_blocked",
                                "visible_count": 0,
                                "exact_count": 0,
                                "alias_count": 0,
                                "review_count": 0,
                                "pending_count": 0,
                                "confirmed_count": 0,
                                "source_name": "OpenDART",
                                "source_status": "missing_api_key",
                                "reason": "filing lane cannot seed",
                                "next_step": "Configure the missing official source, then rerun scoped collect or weekly sync.",
                            },
                        ],
                        "fast_path_audit_focus": None,
                        "fast_path_audit_reason": None,
                        "best_ready_now_lever": None,
                        "best_taxonomy_reducer": None,
                        "best_audited_gain_lever": None,
                    }
                }
            },
        )

        self.assertIn("mapping_audit_action_summary", payload)
        self.assertEqual(payload["mapping_audit_action_summary"]["current_focus"], "issuer_clear_scope_complete")
        self.assertEqual(payload["mapping_audit_action_summary"]["intake_focus"], "issuer_filing_source_unavailable")
        self.assertEqual(payload["mapping_audit_action_summary"]["intake_focus_label"], "Seed filing intake first")
        self.assertEqual(payload["mapping_audit_action_summary"]["intake_blocker_label"], "OpenDART filing blocked: missing api key")
        self.assertEqual(payload["mapping_audit_action_summary"]["next_workbench_label"], "Seed issuer_filing_official intake, not more notice review")
        self.assertEqual(payload["mapping_audit_action_summary"]["next_workbench_scope"], "external_config")
        self.assertEqual(payload["mapping_audit_action_summary"]["next_workbench_surface_label"], "Outside current research surfaces")
        self.assertEqual(payload["mapping_audit_action_summary"]["external_gate_key"], "OPENDART_API_KEY")
        self.assertEqual(payload["mapping_audit_action_summary"]["external_gate_label"], "Configure OpenDART key")
        self.assertEqual(payload["mapping_audit_action_summary"]["lane_statuses"][1]["status"], "source_blocked")
        self.assertIn("OpenDART", payload["mapping_audit_action_summary"]["intake_reason"])

    def test_api_server_exposes_ai_intel_and_research_lab_routes(self) -> None:
        content = API_SERVER_PATH.read_text(encoding="utf-8")
        for token in (
            '@app.get("/api/stocks/{code}/intel"',
            "def get_stock_ai_intel(",
            '@app.get("/api/research-lab/summary"',
            "def research_lab_summary(",
            "_build_research_shared_service(",
            "_longterm_issue_queue_response(",
            "mapping_audit_action_summary",
            '"paper_only"',
        ):
            self.assertIn(token, content)


class AiIntelUiContractTest(unittest.TestCase):
    def test_frontend_api_and_types_include_ai_intel_contracts(self) -> None:
        stock_api = STOCK_API_PATH.read_text(encoding="utf-8")
        chart_types = CHART_TYPES_PATH.read_text(encoding="utf-8")
        research_lab_api = RESEARCH_LAB_API_PATH.read_text(encoding="utf-8")
        research_lab_types = RESEARCH_LAB_TYPES_PATH.read_text(encoding="utf-8")

        for token in (
            "fetchStockAiIntel",
            "fetchResearchLabSummary",
            "ResearchLabSummary",
            "recent_research_items",
            "guardrail_items",
            "operator_views",
            "freshness_contract",
            "issuer_clear_visible_count",
            "issuer_clear_exact_code_count",
            "issuer_clear_last_collect_summary",
            "mapping_audit_action_summary",
        ):
            self.assertIn(token, stock_api + "\n" + chart_types + "\n" + research_lab_api + "\n" + research_lab_types)

    def test_stock_detail_page_renders_ai_intel_panel(self) -> None:
        content = STOCK_DETAIL_PAGE_PATH.read_text(encoding="utf-8")
        for token in (
            "fetchStockAiIntel",
            'Panel title="AI 인텔"',
            "aiIntelQuery",
            "aiIntel?.upstream?.finnlp",
            "FinNLP · FinGPT watch-only 보조 정보",
            "aiSourceMix",
            "aiIntelStanceLabel",
        ):
            self.assertIn(token, content)

    def test_research_lab_page_route_and_navigation_exist(self) -> None:
        app_content = APP_PATH.read_text(encoding="utf-8")
        nav_content = SIDENAV_PATH.read_text(encoding="utf-8")
        page_content = RESEARCH_LAB_PAGE_PATH.read_text(encoding="utf-8")

        for token in (
            "ResearchLabPage",
            'path="/research-lab"',
            'to="/research-lab"',
            "AI Research Lab",
            "recent_research_items",
            "operator_views",
            "freshness_contract",
            "guardrail_items",
            "summary-backed research items",
            "실제 입력 경로",
        ):
            self.assertIn(token, app_content + "\n" + nav_content + "\n" + page_content)
