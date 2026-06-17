from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from domains.longterm.issue_classification_application import LongTermIssueClassifier


KST = timezone(timedelta(hours=9))


class LongTermIssueClassifierTest(unittest.TestCase):
    def test_heuristic_classifies_sector_news_as_value_chain_ai_draft(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={
                "themes": [
                    {
                        "theme_id": "defense",
                        "theme_name": "Defense",
                        "theme_type": "structural_theme",
                        "keywords_ko": ["방산"],
                        "keywords_en": ["defense"],
                    }
                ]
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "방산 수출 확대 기대",
                "summary": "주요 방산 섹터 전반의 수주 기대가 커짐",
                "source_url": "https://news.example.com/defense",
                "source_tier": "major_news",
                "affected_sector": "defense",
            }
        )

        self.assertEqual(result["source_class"], "sector_news")
        self.assertEqual(result["mapping_tier"], "value_chain_beneficiary")
        self.assertEqual(result["theme_id"], "defense")
        self.assertEqual(result["review_status"], "ai_draft")
        self.assertGreaterEqual(result["confidence"], 0.55)

    def test_openai_compatible_mode_can_override_heuristic_fields(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
            llm_client=lambda _payload: {
                "source_class": "official_contract",
                "mapping_tier": "direct_beneficiary",
                "theme_id": "space_rocket",
                "theme_name": "Space Rocket",
                "theme_type": "contract_order_theme",
                "affected_codes": ["A005930"],
                "reference_codes": ["A000660"],
                "confidence": 0.91,
                "research_note": "LLM override",
            },
        )

        with mock.patch.dict("os.environ", {"KIWOM_LONGTERM_ISSUE_LLM_MODE": "openai_compatible"}):
            result = classifier.classify_issue(
                {
                    "title": "발사체 계약 공시",
                    "claim": "발사체 계약 공시",
                    "source_url": "https://kind.krx.co.kr/",
                    "source_tier": "exchange",
                    "affected_codes": ["005930"],
                }
            )

        self.assertEqual(result["classifier_mode"], "openai_compatible")
        self.assertEqual(result["source_class"], "official_contract")
        self.assertEqual(result["mapping_tier"], "direct_beneficiary")
        self.assertEqual(result["affected_codes"], ["005930"])
        self.assertEqual(result["reference_codes"], ["000660"])
        self.assertEqual(result["research_note"], "LLM override")
        self.assertEqual(result["review_status"], "ai_draft")

    def test_news_topic_bridge_backfills_internal_targets(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={
                "themes": [
                    {
                        "theme_id": "ai_power_grid",
                        "theme_name": "AI Power Grid",
                        "theme_type": "structural_theme",
                        "keywords_ko": ["전력망", "변압기"],
                        "keywords_en": ["power grid", "transformer"],
                    }
                ]
            },
            news_topic_taxonomy={
                "news_topics": [
                    {
                        "news_topic_id": "power_grid_expansion",
                        "news_topic_name": "Power Grid Expansion",
                        "aliases_ko": ["전력망", "송배전"],
                        "keywords_ko": ["변압기", "전선"],
                        "mapped_theme_ids": ["ai_power_grid"],
                        "mapped_industries": ["AI 인프라"],
                        "mapped_sub_industries": ["전력 인프라"],
                        "mapped_value_chains": ["변압기"],
                    }
                ]
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "산업부 전력망 투자 확대 발표",
                "summary": "변압기와 전선 수요 기대",
                "source_tier": "government",
                "source_url": "https://www.motie.go.kr/",
            }
        )

        self.assertEqual(result["news_topic_id"], "power_grid_expansion")
        self.assertEqual(result["theme_id"], "ai_power_grid")
        self.assertEqual(result["affected_industries"], ["AI 인프라"])
        self.assertEqual(result["affected_sub_industries"], ["전력 인프라"])
        self.assertIn("theme:ai_power_grid", result["bridge_path"])

    def test_company_alias_match_sets_alias_entity_method(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "015760": {
                    "code": "015760",
                    "name": "한국전력",
                    "aliases": ["한전", "KEPCO"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "한전 전력망 투자 확대 수혜 기대",
                "summary": "KEPCO 관련 설비 투자 확대",
                "source_url": "https://news.example.com/kepco",
                "source_tier": "major_news",
            }
        )

        self.assertEqual(result["affected_codes"], ["015760"])
        self.assertEqual(result["entity_match_method"], "name_alias")
        self.assertIn("한전", result["matched_company_aliases"])

    def test_official_generic_title_can_match_unique_company_alias_from_corp_name(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "015760": {
                    "code": "015760",
                    "name": "한국전력공사",
                    "aliases": ["한전", "KEPCO"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "corp_name": "KEPCO",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["affected_codes"], ["015760"])
        self.assertEqual(result["entity_match_method"], "name_alias")
        self.assertIn("KEPCO", result["matched_company_aliases"])

    def test_official_generic_title_can_match_unique_company_alias_from_english_legal_suffix_corp_name(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "aliases": ["삼성전자"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "corp_name": "Samsung Electronics Co., Ltd.",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["affected_codes"], ["005930"])
        self.assertEqual(result["entity_match_method"], "name_alias")
        self.assertIn("Samsung Electronics", result["matched_company_aliases"])

    def test_official_title_recovers_direct_stock_code_when_queue_row_lacks_affected_codes(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "삼성전자",
                    "aliases": ["Samsung Electronics"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "005930 삼성전자 사업보고서 제출",
                "summary": "official filing",
                "claim": "005930 삼성전자 사업보고서 제출",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["affected_codes"], ["005930"])
        self.assertEqual(result["entity_match_method"], "explicit_code")

    def test_official_generic_title_recovers_direct_stock_code_from_corp_name(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "aliases": ["삼성전자"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "corp_name": "[005930] Samsung Electronics",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["affected_codes"], ["005930"])
        self.assertEqual(result["entity_match_method"], "explicit_code")

    def test_official_generic_title_recovers_direct_stock_code_from_summary(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "aliases": ["삼성전자"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "005930 Samsung Electronics official filing",
                "claim": "Business Report",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["affected_codes"], ["005930"])
        self.assertEqual(result["entity_match_method"], "explicit_code")

    def test_official_generic_title_recovers_direct_stock_code_from_source_url(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "aliases": ["삼성전자"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?stock_code=005930&rcpNo=20260528000001",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["affected_codes"], ["005930"])
        self.assertEqual(result["entity_match_method"], "explicit_code")

    def test_explicit_official_source_class_is_preserved_for_seeded_issuer_filing_rows(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            news_topic_taxonomy={
                "news_topics": [
                    {
                        "news_topic_id": "issuer_filing_official",
                        "news_topic_name": "Issuer filing / disclosure",
                        "aliases_en": ["issuer filing", "regulatory filing"],
                        "keywords_en": ["business report", "quarterly report"],
                        "mapped_industries": ["Disclosure"],
                        "mapped_sub_industries": ["Filing"],
                        "mapped_value_chains": ["Issuer filing document"],
                    }
                ]
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
                "source_class": "issuer_event",
                "news_topic_id": "issuer_filing_official",
                "news_topic_name": "Issuer filing / disclosure",
                "bridge_path": ["source:disclosure", "topic:issuer_filing_official", "sub:Filing"],
            }
        )

        self.assertEqual(result["source_class"], "issuer_event")
        self.assertEqual(result["news_topic_id"], "issuer_filing_official")
        self.assertEqual(result["mapping_tier"], "value_chain_beneficiary")

    def test_generic_official_filing_recovers_topic_contract_from_opendart_source_identity(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            news_topic_taxonomy={"news_topics": []},
            universe_by_code={
                "015760": {
                    "code": "015760",
                    "name": "한국전력공사",
                    "aliases": ["한전", "KEPCO"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "corp_name": "KEPCO",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_name": "OpenDART",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["news_topic_id"], "issuer_filing_official")
        self.assertEqual(result["source_class"], "issuer_event")
        self.assertIn("topic:issuer_filing_official", result["bridge_path"])
        self.assertEqual(result["affected_codes"], ["015760"])

    def test_generic_official_filing_without_code_match_still_keeps_issuer_event_source_class(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            news_topic_taxonomy={"news_topics": []},
            universe_by_code={},
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_name": "OpenDART",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["news_topic_id"], "issuer_filing_official")
        self.assertEqual(result["source_class"], "issuer_event")
        self.assertIn("topic:issuer_filing_official", result["bridge_path"])
        self.assertEqual(result["affected_codes"], [])
        self.assertEqual(result["entity_match_method"], "source_directory")

    def test_domain_style_official_source_name_recovers_notice_topic_without_source_url(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            news_topic_taxonomy={"news_topics": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "삼성전자",
                    "aliases": ["Samsung Electronics"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "기업지배구조 보고서 공시",
                "summary": "official disclosure",
                "claim": "기업지배구조 보고서 공시",
                "corp_name": "삼성전자",
                "source_name": "kind.krx.co.kr",
                "source_url": "",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["news_topic_id"], "issuer_notice_official")
        self.assertEqual(result["source_class"], "issuer_event")
        self.assertIn("topic:issuer_notice_official", result["bridge_path"])
        self.assertEqual(result["affected_codes"], ["005930"])

    def test_domain_style_official_source_name_recovers_filing_topic_without_source_url(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            news_topic_taxonomy={"news_topics": []},
            universe_by_code={
                "015760": {
                    "code": "015760",
                    "name": "한국전력공사",
                    "aliases": ["한전", "KEPCO"],
                }
            },
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "corp_name": "KEPCO",
                "source_name": "opendart.fss.or.kr",
                "source_url": "",
                "source_tier": "disclosure",
            }
        )

        self.assertEqual(result["news_topic_id"], "issuer_filing_official")
        self.assertEqual(result["source_class"], "issuer_event")
        self.assertIn("topic:issuer_filing_official", result["bridge_path"])
        self.assertEqual(result["affected_codes"], ["015760"])

    def test_explicit_official_bridge_path_is_preserved_when_taxonomy_topic_is_missing(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            news_topic_taxonomy={"news_topics": []},
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_tier": "disclosure",
                "source_class": "issuer_event",
                "news_topic_id": "issuer_filing_official",
                "news_topic_name": "Issuer filing / disclosure",
                "bridge_path": [
                    "source:disclosure",
                    "topic:issuer_filing_official",
                    "industry:Disclosure",
                    "sub:Filing",
                ],
            }
        )

        self.assertEqual(result["news_topic_id"], "issuer_filing_official")
        self.assertEqual(
            result["bridge_path"],
            [
                "source:disclosure",
                "topic:issuer_filing_official",
                "industry:Disclosure",
                "sub:Filing",
            ],
        )

    def test_partially_seeded_official_topic_recovers_bridge_path_from_source_identity(self) -> None:
        classifier = LongTermIssueClassifier(
            theme_taxonomy={"themes": []},
            news_topic_taxonomy={"news_topics": []},
            now_provider=lambda: datetime(2026, 5, 28, 10, 0, tzinfo=KST),
        )

        result = classifier.classify_issue(
            {
                "title": "Business Report",
                "summary": "official filing",
                "claim": "Business Report",
                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                "source_name": "OpenDART",
                "source_tier": "disclosure",
                "source_class": "issuer_event",
                "news_topic_id": "issuer_filing_official",
                "news_topic_name": "",
                "bridge_path": [],
            }
        )

        self.assertEqual(result["news_topic_id"], "issuer_filing_official")
        self.assertEqual(result["news_topic_name"], "Issuer filing / disclosure")
        self.assertIn("topic:issuer_filing_official", result["bridge_path"])
        self.assertIn("industry:Disclosure", result["bridge_path"])


if __name__ == "__main__":
    unittest.main()
