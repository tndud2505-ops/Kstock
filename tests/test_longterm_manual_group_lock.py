from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from domains.longterm.research_service_application import LongTermResearchService
from shared.models.recommendation import RecommendationRowData


class LongTermManualGroupLockTest(unittest.TestCase):
    def test_manual_group_key_wins_over_keyword_based_reclassification(self) -> None:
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

        self.assertEqual(classification["sector"], "semiconductor")
        self.assertEqual(classification["industry"], "semiconductor")
        self.assertEqual(classification["source"], "manual_alias")


if __name__ == "__main__":
    unittest.main()
