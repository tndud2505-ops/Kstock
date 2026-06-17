from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from domains.longterm.shared_grouping_domain import (
    build_shared_group_workspace,
    replace_group_memberships,
    upsert_issue_mapping,
    upsert_shared_group,
)


KST = timezone(timedelta(hours=9))


def candidate(
    code: str,
    name: str,
    *,
    sector: str,
    industry: str,
    sub_industry: str,
    rs_score: float,
    longterm_score: float,
    stock_recovery_score: float,
    industry_turnaround_score: float,
    linked_themes: list[str] | None = None,
) -> dict[str, object]:
    return {
        "code": code,
        "name": name,
        "sector": sector,
        "industry": industry,
        "sub_industry": sub_industry,
        "value_chain": "",
        "rs_score": rs_score,
        "longterm_score": longterm_score,
        "stock_recovery_score": stock_recovery_score,
        "industry_turnaround_score": industry_turnaround_score,
        "classification_confidence": 0.9,
        "cycle_phase": "confirmed_recovery",
        "linked_themes": linked_themes or [],
    }


def scan_row(
    code: str,
    *,
    group_key: str,
    context_weakening_score: float,
    group_leader_weakness_score: float = 0.0,
    group_breadth_weakness_score: float = 0.0,
) -> dict[str, object]:
    return {
        "code": code,
        "group_key": group_key,
        "context_weakening_score": context_weakening_score,
        "group_leader_weakness_score": group_leader_weakness_score,
        "group_breadth_weakness_score": group_breadth_weakness_score,
    }


class LongTermSharedGroupingDomainTest(unittest.TestCase):
    def test_parent_aggregation_dedupes_child_memberships(self) -> None:
        store = upsert_shared_group(None, changed_at="2026-06-07T10:00:00+09:00", group_id=None, name="AI")
        store = upsert_shared_group(
            store,
            changed_at="2026-06-07T10:01:00+09:00",
            group_id=None,
            name="전력",
            parent_group_id="user-parent::ai",
        )
        store = upsert_shared_group(
            store,
            changed_at="2026-06-07T10:02:00+09:00",
            group_id=None,
            name="반도체",
            parent_group_id="user-parent::ai",
        )
        store = replace_group_memberships(
            store,
            changed_at="2026-06-07T10:03:00+09:00",
            group_id="user-child::user-parent-ai::전력",
            codes=["111111", "222222"],
        )
        store = replace_group_memberships(
            store,
            changed_at="2026-06-07T10:04:00+09:00",
            group_id="user-child::user-parent-ai::반도체",
            codes=["111111", "333333"],
        )

        workspace = build_shared_group_workspace(
            candidates=[
                candidate("111111", "Alpha", sector="tech", industry="AI", sub_industry="전력", rs_score=60, longterm_score=80, stock_recovery_score=70, industry_turnaround_score=65),
                candidate("222222", "Beta", sector="tech", industry="AI", sub_industry="전력", rs_score=90, longterm_score=70, stock_recovery_score=50, industry_turnaround_score=75),
                candidate("333333", "Gamma", sector="tech", industry="AI", sub_industry="반도체", rs_score=30, longterm_score=60, stock_recovery_score=40, industry_turnaround_score=55),
            ],
            issue_items=[],
            scan_rows=[
                scan_row("111111", group_key="tech", context_weakening_score=40),
                scan_row("222222", group_key="tech", context_weakening_score=20),
                scan_row("333333", group_key="tech", context_weakening_score=60),
            ],
            store_payload=store,
            now=datetime(2026, 6, 7, 10, 5, tzinfo=KST),
        )

        parent = next(item for item in workspace["parents"] if item["group_id"] == "user-parent::ai")
        self.assertEqual(parent["member_count"], 3)
        self.assertEqual(parent["member_codes"], ["111111", "222222", "333333"])
        self.assertAlmostEqual(parent["rs_score"], 60.0)
        self.assertAlmostEqual(parent["execution_ctx_score"], 60.0)

    def test_issue_mapping_uses_manual_approval_and_exposes_group_summary(self) -> None:
        store = upsert_shared_group(None, changed_at="2026-06-07T10:00:00+09:00", group_id=None, name="방산")
        store = upsert_shared_group(
            store,
            changed_at="2026-06-07T10:01:00+09:00",
            group_id=None,
            name="유도무기",
            parent_group_id="user-parent::방산",
        )
        store = replace_group_memberships(
            store,
            changed_at="2026-06-07T10:02:00+09:00",
            group_id="user-child::user-parent-방산::유도무기",
            codes=["079550"],
        )
        store = upsert_issue_mapping(
            store,
            changed_at="2026-06-07T10:03:00+09:00",
            issue_id="issue-1",
            linked_group_ids=["user-child::user-parent-방산::유도무기"],
            approved_state="approved",
            matched_reason="operator approval",
            confidence=0.92,
            source_type="official",
            age_days=2.0,
        )

        workspace = build_shared_group_workspace(
            candidates=[
                candidate("079550", "LIG", sector="defense", industry="방산", sub_industry="유도무기", rs_score=75, longterm_score=82, stock_recovery_score=70, industry_turnaround_score=68, linked_themes=["defense_export"]),
            ],
            issue_items=[
                {
                    "issue_id": "issue-1",
                    "title": "방산 수출 계약",
                    "claim": "Official contract",
                    "source_tier": "exchange",
                    "published_at": "2026-06-05T09:00:00+09:00",
                    "affected_codes": ["079550"],
                    "affected_industries": ["방산"],
                    "affected_sub_industries": ["유도무기"],
                    "affected_themes": ["defense_export"],
                }
            ],
            scan_rows=[scan_row("079550", group_key="defense", context_weakening_score=35)],
            store_payload=store,
            now=datetime(2026, 6, 7, 10, 5, tzinfo=KST),
        )

        issue = workspace["issue_catalog"][0]
        self.assertEqual(issue["approved_state"], "approved")
        self.assertEqual(issue["resolved_group_ids"], ["user-child::user-parent-방산::유도무기"])
        parent = next(item for item in workspace["parents"] if item["group_id"] == "user-parent::방산")
        self.assertEqual(parent["issue_summary"]["official_count"], 1)
        self.assertEqual(parent["issue_summary"]["pending_count"], 0)

    def test_hierarchy_rejects_third_depth(self) -> None:
        store = upsert_shared_group(None, changed_at="2026-06-07T10:00:00+09:00", group_id=None, name="상위")
        store = upsert_shared_group(
            store,
            changed_at="2026-06-07T10:01:00+09:00",
            group_id=None,
            name="하위",
            parent_group_id="user-parent::상위",
        )
        with self.assertRaises(ValueError):
            upsert_shared_group(
                store,
                changed_at="2026-06-07T10:02:00+09:00",
                group_id=None,
                name="금지",
                parent_group_id="user-child::user-parent-상위::하위",
            )


if __name__ == "__main__":
    unittest.main()
