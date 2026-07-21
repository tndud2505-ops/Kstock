from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from domains.longterm.research_collection_application import (
    LongTermCollectorRun,
    build_candidate_context_map,
    build_official_evidence_collection_payload,
    collect_open_dart_official_evidence,
)


KST = timezone(timedelta(hours=9))


class LongTermCollectionContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 5, 28, 20, 15, tzinfo=KST)
        self.board = {
            "candidates": [
                {
                    "code": "111111",
                    "name": "Grid Infra",
                    "industry": "AI 인프라",
                    "sub_industry": "전력 인프라",
                    "value_chain": ["변압기", "전선"],
                    "linked_themes": ["ai_power_grid"],
                    "theme_types": ["supply_chain_theme"],
                    "theme_score_context": [
                        {
                            "theme_id": "ai_power_grid",
                            "theme_name": "AI 전력 인프라",
                            "theme_type": "supply_chain_theme",
                        }
                    ],
                }
            ]
        }

    def test_candidate_context_map_preserves_taxonomy_and_theme_fields(self) -> None:
        context = build_candidate_context_map(self.board)

        self.assertEqual(context["111111"]["industry"], "AI 인프라")
        self.assertEqual(context["111111"]["sub_industry"], "전력 인프라")
        self.assertEqual(context["111111"]["value_chain"], ["변압기", "전선"])
        self.assertEqual(context["111111"]["linked_themes"], ["ai_power_grid"])
        self.assertEqual(context["111111"]["theme_name_by_id"]["ai_power_grid"], "AI 전력 인프라")

    def test_open_dart_collector_skips_when_api_key_missing(self) -> None:
        run = collect_open_dart_official_evidence(
            candidate_context_by_code=build_candidate_context_map(self.board),
            api_key="",
            now_provider=lambda: self.now,
        )

        self.assertEqual(run.status, "skipped_missing_api_key")
        self.assertEqual(run.item_count, 0)
        self.assertEqual(run.evidence_items, [])

    def test_open_dart_collector_normalizes_mapped_disclosure(self) -> None:
        def fake_fetcher(*, api_key: str, bgn_de: str, end_de: str, page_count: int) -> list[dict[str, str]]:
            self.assertEqual(api_key, "demo-key")
            self.assertEqual(bgn_de, "20260514")
            self.assertEqual(end_de, "20260528")
            self.assertEqual(page_count, 50)
            return [
                {
                    "corp_name": "Grid Infra",
                    "stock_code": "111111",
                    "report_nm": "단일판매ㆍ공급계약체결",
                    "rcept_no": "20260528000001",
                    "rcept_dt": "20260528",
                },
                {
                    "corp_name": "Other Co",
                    "stock_code": "222222",
                    "report_nm": "분기보고서 (2026.03)",
                    "rcept_no": "20260528000002",
                    "rcept_dt": "20260528",
                },
            ]

        run = collect_open_dart_official_evidence(
            candidate_context_by_code=build_candidate_context_map(self.board),
            api_key="demo-key",
            fetcher=fake_fetcher,
            now_provider=lambda: self.now,
            days_back=14,
            page_count=50,
        )

        self.assertEqual(run.status, "ok")
        self.assertEqual(run.item_count, 1)
        item = run.evidence_items[0]
        self.assertEqual(item["evidence_id"], "opendart:20260528000001")
        self.assertEqual(item["source_name"], "OpenDART")
        self.assertEqual(item["source_domain"], "dart.fss.or.kr")
        self.assertEqual(item["source_tier"], "disclosure")
        self.assertEqual(item["published_at"], "2026-05-28T00:00:00+09:00")
        self.assertEqual(item["affected_codes"], ["111111"])
        self.assertEqual(item["affected_industries"], ["AI 인프라"])
        self.assertEqual(item["affected_sub_industries"], ["전력 인프라"])
        self.assertEqual(item["affected_themes"], ["ai_power_grid"])
        self.assertEqual(item["theme_id"], "ai_power_grid")
        self.assertEqual(item["theme_name"], "AI 전력 인프라")
        self.assertEqual(item["theme_type"], "contract_order_theme")
        self.assertTrue(item["score_eligible"])
        self.assertTrue(item["source_eligible"])

    def test_collection_payload_keeps_research_only_safety_flags(self) -> None:
        payload = build_official_evidence_collection_payload(
            [
                LongTermCollectorRun(
                    collector_id="opendart_official_disclosures",
                    source_name="OpenDART",
                    status="ok",
                    item_count=1,
                    evidence_items=[
                        {
                            "evidence_id": "opendart:20260528000001",
                            "claim": "Grid Infra 단일판매ㆍ공급계약체결",
                            "source_name": "OpenDART",
                            "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                            "source_domain": "dart.fss.or.kr",
                            "source_tier": "disclosure",
                            "published_at": "2026-05-28T00:00:00+09:00",
                            "summary": "단일판매ㆍ공급계약체결",
                            "affected_industries": ["AI 인프라"],
                            "affected_sub_industries": ["전력 인프라"],
                            "affected_themes": ["ai_power_grid"],
                            "affected_codes": ["111111"],
                            "score_eligible": True,
                            "source_eligible": True,
                            "theme_id": "ai_power_grid",
                            "theme_name": "AI 전력 인프라",
                            "theme_type": "contract_order_theme",
                        }
                    ],
                )
            ],
            generated_at="2026-05-28T20:15:00+09:00",
        )

        self.assertEqual(payload["schema_version"], 1)
        self.assertTrue(payload["research_only"])
        self.assertTrue(payload["paper_only"])
        self.assertFalse(payload["order_enabled"])
        self.assertFalse(payload["autotrade_eligible"])
        self.assertFalse(payload["live_trading_approved"])
        self.assertNotIn("trade_plan", payload)
        self.assertEqual(payload["collectors"][0]["collector_id"], "opendart_official_disclosures")
        self.assertEqual(payload["evidence_items"][0]["theme_type"], "contract_order_theme")


if __name__ == "__main__":
    unittest.main()
