from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from domains.longterm.research_service_application import LongTermResearchService
from shared.models.recommendation import RecommendationRowData


class LongTermManualGroupLockTest(unittest.TestCase):
    def test_official_parent_replaces_only_longterm_cohort_not_input_or_research_metadata(self) -> None:
        taxonomy = {
            "schema_version": 2,
            "industries": [],
            "sector_aliases": {
                "semiconductor": {
                    "sector": "semiconductor",
                    "industry_group": "technology_hardware",
                    "theme_tags": ["memory"],
                    "source": "manual_alias",
                    "confidence": 0.86,
                }
            },
            "industry_keyword_overrides": {
                "\ud1b5\uc2e0 \ubc0f \ubc29\uc1a1 \uc7a5\ube44 \uc81c\uc870\uc5c5": {
                    "sector": "broadcast_equipment",
                    "industry_group": "communication_services",
                    "source": "industry_keyword",
                    "confidence": 0.88,
                }
            },
            "code_overrides": {},
        }

        with TemporaryDirectory() as tmp:
            taxonomy_path = Path(tmp) / "taxonomy.json"
            taxonomy_path.write_text(json.dumps(taxonomy, ensure_ascii=False), encoding="utf-8")
            service = LongTermResearchService(
                taxonomy_path=taxonomy_path,
                theme_taxonomy_path=None,
                news_topic_taxonomy_path=None,
                issue_policy_path=None,
            )
            row = RecommendationRowData(
                rank=1,
                total_score=80.0,
                signal_state="BULLISH_CANDIDATE",
                code="005930",
                name="Samsung Electronics",
                group_key="semiconductor",
                pattern_name="BREAKOUT_READY",
                pattern_score=60.0,
                rs_score=70.0,
                quality_score=60.0,
                reason="test",
            )
            row.industry = "\ud1b5\uc2e0 \ubc0f \ubc29\uc1a1 \uc7a5\ube44 \uc81c\uc870\uc5c5"
            row.sub_industry = ""

            classification = service._classification_for_row(row)

        self.assertEqual(classification["sector"], "electronics")
        self.assertEqual(classification["industry"], "전자·통신기기")
        self.assertEqual(classification["sub_industry"], row.industry)
        self.assertEqual(row.group_key, "semiconductor")
        self.assertEqual(classification["raw_sector"], "semiconductor")
        self.assertEqual(classification["theme_tags"], ["memory"])
        self.assertEqual(classification["source"], "manual_alias")

    def test_official_identity_overrides_legacy_group_and_missing_industry_has_no_peers(self) -> None:
        from types import SimpleNamespace
        from domains.longterm.industry_groups import comparison_industry

        row = SimpleNamespace(group_key="auto", industry="자동차용 엔진 및 자동차 제조업", rs_group_key="industry: 보험업")
        self.assertEqual(comparison_industry(row), ("finance", "금융·지주·투자", "보험업"))
        row = SimpleNamespace(group_key="auto", industry=None)
        self.assertEqual(comparison_industry(row), ("other", "기타/미분류", ""))
        row.industry = "새로 확인된 업종"
        self.assertEqual(comparison_industry(row), (row.industry, row.industry, row.industry))

    def test_unclassified_display_bucket_does_not_form_a_trading_peer_group(self) -> None:
        from types import SimpleNamespace

        service = LongTermResearchService(taxonomy_path=None)
        rows = [SimpleNamespace(code="000001"), SimpleNamespace(code="000002")]
        classifications = {row.code: {"sector": "other"} for row in rows}
        self.assertEqual(service._build_sectors(rows, {}, [], classifications), [])


if __name__ == "__main__":
    unittest.main()
