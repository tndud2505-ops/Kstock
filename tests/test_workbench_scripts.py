from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HELPER_SCRIPT = ROOT / "scripts" / "new_workbench_artifact.ps1"
VALIDATOR_SCRIPT = ROOT / "scripts" / "validate_workbench.ps1"
RECOMMENDER_SCRIPT = ROOT / "scripts" / "recommend_workbench_capture.ps1"
POST_REVIEW_CAPTURE_SCRIPT = ROOT / "scripts" / "capture_post_review_artifacts.ps1"


class WorkbenchScriptTests(unittest.TestCase):
    def test_helper_creates_skill_candidate_with_required_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(HELPER_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Kind",
                    "skill-candidate",
                    "-Slug",
                    "sample-skill",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            target = project_root / ".workbench" / "skill-candidates" / "sample-skill.md"
            self.assertTrue(target.exists(), f"missing artifact: {target}")
            content = target.read_text(encoding="utf-8")
            self.assertIn("- Status: candidate", content)
            self.assertIn("- Name: sample-skill", content)
            self.assertIn("- Promotion recommendation: none", content)
            self.assertIn("- Promotion trigger met: no", content)
            self.assertIn("- Promotion status: not promoted", content)

    def test_helper_creates_ban_harness_candidate_with_required_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(HELPER_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Kind",
                    "ban-harness-candidate",
                    "-Slug",
                    "gateway-restart-ban",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            target = project_root / ".workbench" / "ban-harness-candidates" / "gateway-restart-ban.md"
            self.assertTrue(target.exists(), f"missing artifact: {target}")
            content = target.read_text(encoding="utf-8")
            self.assertIn("- Status: candidate", content)
            self.assertIn("- Name: gateway-restart-ban", content)
            self.assertIn("- Promotion recommendation: none", content)
            self.assertIn("- Promotion trigger met: no", content)
            self.assertIn("- Promotion status: not promoted", content)

    def test_helper_creates_dated_review_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(HELPER_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Kind",
                    "review",
                    "-Slug",
                    "thin-harness-check",
                    "-Date",
                    "2026-05-26",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            target = project_root / ".workbench" / "reviews" / "2026-05-26-thin-harness-check-review.md"
            self.assertTrue(target.exists(), f"missing artifact: {target}")
            content = target.read_text(encoding="utf-8")
            self.assertIn("# Review", content)
            self.assertIn("## Change Summary", content)
            self.assertIn("## Follow-Up Candidate", content)

    def test_helper_defaults_project_root_to_repo(self) -> None:
        slug = "default-root-" + uuid.uuid4().hex[:8]
        target = ROOT / ".workbench" / "results" / f"2099-01-01-{slug}.md"
        try:
            result = _run_powershell(
                [
                    "-File",
                    str(HELPER_SCRIPT),
                    "-Kind",
                    "result",
                    "-Slug",
                    slug,
                    "-Date",
                    "2099-01-01",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(target.exists(), f"missing artifact: {target}")
        finally:
            target.unlink(missing_ok=True)

    def test_recommender_skips_low_value_single_file_change(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(RECOMMENDER_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-ChangedFiles",
                    "1",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["action"], "skip")
            self.assertEqual(payload["recommended_kind"], "none")
            self.assertEqual(payload["score"], 0)

    def test_recommender_asks_user_for_medium_sized_review(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(RECOMMENDER_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-ChangedFiles",
                    "3",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["action"], "ask_user")
            self.assertEqual(payload["recommended_kind"], "review")
            self.assertIn("Create it?", payload["user_prompt"])

    def test_recommender_auto_creates_for_very_broad_change(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(RECOMMENDER_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-ChangedFiles",
                    "8",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["action"], "auto_create")
            self.assertEqual(payload["recommended_kind"], "review")

    def test_recommender_can_auto_create_high_risk_review_draft(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(RECOMMENDER_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-ChangedFiles",
                    "6",
                    "-HighRisk",
                    "-RollbackNeeded",
                    "-CreateDraft",
                    "-Slug",
                    "high-risk-harness-review",
                    "-Date",
                    "2026-05-28",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["action"], "auto_create")
            self.assertEqual(payload["recommended_kind"], "review")
            self.assertTrue(payload["created_path"])
            self.assertTrue(Path(payload["created_path"]).exists())

    def test_recommender_auto_suggests_skill_candidate_for_repeated_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(RECOMMENDER_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-RepeatedWorkflow",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["action"], "auto_create")
            self.assertEqual(payload["recommended_kind"], "skill-candidate")

    def test_post_review_capture_does_not_write_daily_history_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "routine-doc-check",
                    "-Title",
                    "Routine doc check",
                    "-Date",
                    "2026-05-28",
                    "-ChangedFiles",
                    "1",
                    "-Validation",
                    "docs lint passed",
                    "-ChangeSummary",
                    "small wording cleanup",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertFalse(payload["review_created"])
            self.assertFalse(payload["result_created"])
            self.assertFalse(payload["daily_history_requested"])
            self.assertFalse(payload["daily_history_updated"])
            self.assertFalse((project_root / "docs" / "daily_history" / "2026-05-28.md").exists())

    def test_post_review_capture_creates_review_result_daily_history_and_followup_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            result = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "autotrade-ui-stale-ctx",
                    "-Title",
                    "AutoTrade UI stale and CTX review",
                    "-Date",
                    "2026-05-28",
                    "-ChangedFiles",
                    "4",
                    "-Validation",
                    "cd KIWOMWEB && npm run build passed||No console errors or warnings",
                    "-ChangeSummary",
                    "stale empty state replaced candidate rows||CTX explanation block is visible",
                    "-RemainingRisk",
                    "fresh candidate wrapping still needs one live scan check",
                    "-FollowUp",
                    "After the next fresh scan, verify fresh candidate rows still wrap cleanly in AutoTrade UI.",
                    "-RelatedFiles",
                    "KIWOMWEB/src/pages/AutoTradePage.tsx||KIWOMWEB/src/styles/global.css",
                    "-RollbackPoint",
                    "Revert AutoTrade stale-state UI copy and layout changes if operators report regression.",
                    "-SaveReview",
                    "-SaveResult",
                    "-UpdateDailyHistory",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["review_created"])
            self.assertTrue(payload["result_created"])
            self.assertTrue(payload["daily_history_requested"])
            self.assertTrue(payload["daily_history_updated"])
            self.assertEqual(payload["followups_added_count"], 1)

            review_path = Path(payload["review_path"])
            self.assertTrue(review_path.exists())
            review_text = review_path.read_text(encoding="utf-8")
            self.assertIn("stale empty state replaced candidate rows", review_text)
            self.assertIn("fresh candidate wrapping still needs one live scan check", review_text)

            result_path = Path(payload["result_path"])
            self.assertTrue(result_path.exists())
            result_text = result_path.read_text(encoding="utf-8")
            self.assertIn("- Task: AutoTrade UI stale and CTX review", result_text)
            self.assertIn("cd KIWOMWEB && npm run build passed", result_text)

            agent_state = json.loads(
                (project_root / "docs" / "strategy_memory" / "agent_state.json").read_text(encoding="utf-8-sig")
            )
            self.assertIn(
                "After the next fresh scan, verify fresh candidate rows still wrap cleanly in AutoTrade UI.",
                agent_state["watch_items_for_next_session"],
            )

            history_path = project_root / "docs" / "daily_history" / "2026-05-28.md"
            history_text = history_path.read_text(encoding="utf-8")
            self.assertIn("## AutoTrade UI stale and CTX review", history_text)
            self.assertIn("Saved workbench review", history_text)

    def test_post_review_capture_deduplicates_followup_items(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            followup = "After the next fresh scan, verify fresh candidate rows still wrap cleanly in AutoTrade UI."

            first = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "autotrade-ui-stale-ctx",
                    "-Title",
                    "AutoTrade UI stale and CTX review",
                    "-Date",
                    "2026-05-28",
                    "-ChangedFiles",
                    "4",
                    "-Validation",
                    "No console errors or warnings",
                    "-FollowUp",
                    followup,
                    "-Format",
                    "json",
                ]
            )
            second = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "autotrade-ui-stale-ctx-second",
                    "-Title",
                    "AutoTrade UI stale and CTX follow-up rerun",
                    "-Date",
                    "2026-05-28",
                    "-ChangedFiles",
                    "4",
                    "-Validation",
                    "No console errors or warnings",
                    "-FollowUp",
                    followup,
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            second_payload = json.loads(second.stdout)
            self.assertEqual(second_payload["followups_added_count"], 0)

            agent_state = json.loads(
                (project_root / "docs" / "strategy_memory" / "agent_state.json").read_text(encoding="utf-8-sig")
            )
            self.assertEqual(agent_state["watch_items_for_next_session"].count(followup), 1)

    def test_post_review_capture_tracks_repeated_promotion_feedback_and_creates_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            promotion_key = "operator-deck-provenance-rules"
            target_path = r"C:\Users\local-user\.codex\skills\project-communication-html-decks\SKILL.md"

            first = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "operator-deck-pass-1",
                    "-Title",
                    "Operator deck provenance split pass",
                    "-Date",
                    "2026-05-30",
                    "-ChangedFiles",
                    "4",
                    "-Validation",
                    "headless Edge DOM render passed",
                    "-ChangeSummary",
                    "separated provider inputs from heuristic and LLM explanation wording",
                    "-PromotionKey",
                    promotion_key,
                    "-PromotionTargetType",
                    "global-skill",
                    "-PromotionTargetPath",
                    target_path,
                    "-PromotionReason",
                    "operator deck rules must show who classified the value and whether it came from API, rules, heuristic, or direct LLM",
                    "-Format",
                    "json",
                ]
            )
            second = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "operator-deck-pass-2",
                    "-Title",
                    "Operator deck terminology and provenance rerun",
                    "-Date",
                    "2026-05-30",
                    "-ChangedFiles",
                    "4",
                    "-Validation",
                    "headless Edge DOM render passed",
                    "-ChangeSummary",
                    "added glossary and repeated source-of-truth vs explanation split",
                    "-PromotionKey",
                    promotion_key,
                    "-PromotionTargetType",
                    "global-skill",
                    "-PromotionTargetPath",
                    target_path,
                    "-PromotionReason",
                    "operator deck rules must show who classified the value and whether it came from API, rules, heuristic, or direct LLM",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)

            first_payload = json.loads(first.stdout)
            second_payload = json.loads(second.stdout)
            self.assertEqual(first_payload["promotion_occurrence_count"], 1)
            self.assertEqual(first_payload["promotion_effective_threshold"], 2)
            self.assertFalse(first_payload["promotion_candidate_created"])
            self.assertEqual(second_payload["promotion_occurrence_count"], 2)
            self.assertEqual(second_payload["promotion_effective_threshold"], 2)
            self.assertTrue(second_payload["promotion_candidate_created"])

            ledger_path = Path(second_payload["promotion_ledger_path"])
            self.assertTrue(ledger_path.exists())
            ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
            self.assertEqual(ledger[promotion_key]["occurrence_count"], 2)
            self.assertEqual(ledger[promotion_key]["effective_threshold"], 2)
            self.assertEqual(ledger[promotion_key]["target_type"], "global-skill")
            self.assertEqual(ledger[promotion_key]["target_path"], target_path)

            candidate_path = Path(second_payload["promotion_candidate_path"])
            self.assertTrue(candidate_path.exists())
            candidate_text = candidate_path.read_text(encoding="utf-8")
            self.assertIn("- Name: operator-deck-provenance-rules", candidate_text)
            self.assertIn("- Promotion recommendation: auto-propose", candidate_text)
            self.assertIn("- Promotion trigger met: yes", candidate_text)
            self.assertIn(target_path, candidate_text)

    def test_post_review_capture_uses_default_threshold_three_for_project_local_skill(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            promotion_key = "project-local-operator-copy-rules"
            target_path = r".agents\skills\operator-copy-defaults\SKILL.md"

            first = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "operator-copy-pass-1",
                    "-Title",
                    "Project-local operator copy pass 1",
                    "-Date",
                    "2026-05-30",
                    "-ChangedFiles",
                    "2",
                    "-Validation",
                    "deck render passed",
                    "-ChangeSummary",
                    "clarified operator-facing copy",
                    "-PromotionKey",
                    promotion_key,
                    "-PromotionTargetType",
                    "project-local-skill",
                    "-PromotionTargetPath",
                    target_path,
                    "-PromotionReason",
                    "project-local operator copy defaults should persist across repeated communication passes",
                    "-Format",
                    "json",
                ]
            )
            second = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "operator-copy-pass-2",
                    "-Title",
                    "Project-local operator copy pass 2",
                    "-Date",
                    "2026-05-30",
                    "-ChangedFiles",
                    "2",
                    "-Validation",
                    "deck render passed",
                    "-ChangeSummary",
                    "repeated operator-facing copy cleanup",
                    "-PromotionKey",
                    promotion_key,
                    "-PromotionTargetType",
                    "project-local-skill",
                    "-PromotionTargetPath",
                    target_path,
                    "-PromotionReason",
                    "project-local operator copy defaults should persist across repeated communication passes",
                    "-Format",
                    "json",
                ]
            )
            third = _run_powershell(
                [
                    "-File",
                    str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                    "-Slug",
                    "operator-copy-pass-3",
                    "-Title",
                    "Project-local operator copy pass 3",
                    "-Date",
                    "2026-05-30",
                    "-ChangedFiles",
                    "2",
                    "-Validation",
                    "deck render passed",
                    "-ChangeSummary",
                    "third repeated operator-facing copy cleanup",
                    "-PromotionKey",
                    promotion_key,
                    "-PromotionTargetType",
                    "project-local-skill",
                    "-PromotionTargetPath",
                    target_path,
                    "-PromotionReason",
                    "project-local operator copy defaults should persist across repeated communication passes",
                    "-Format",
                    "json",
                ]
            )

            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            self.assertEqual(third.returncode, 0, third.stdout + third.stderr)

            first_payload = json.loads(first.stdout)
            second_payload = json.loads(second.stdout)
            third_payload = json.loads(third.stdout)
            self.assertEqual(first_payload["promotion_effective_threshold"], 3)
            self.assertEqual(second_payload["promotion_effective_threshold"], 3)
            self.assertEqual(third_payload["promotion_effective_threshold"], 3)
            self.assertEqual(first_payload["promotion_occurrence_count"], 1)
            self.assertEqual(second_payload["promotion_occurrence_count"], 2)
            self.assertEqual(third_payload["promotion_occurrence_count"], 3)
            self.assertFalse(first_payload["promotion_candidate_created"])
            self.assertFalse(second_payload["promotion_candidate_created"])
            self.assertTrue(third_payload["promotion_candidate_created"])

            ledger_path = Path(third_payload["promotion_ledger_path"])
            ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
            self.assertEqual(ledger[promotion_key]["effective_threshold"], 3)
            self.assertEqual(ledger[promotion_key]["occurrence_count"], 3)

    def test_post_review_capture_uses_three_strikes_for_blocked_pattern_even_on_global_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            promotion_key = "gateway-session-restart-blockers"
            target_path = r"docs\process\kiwoom-session-gateway-plan.md"

            payloads = []
            for attempt in range(1, 4):
                result = _run_powershell(
                    [
                        "-File",
                        str(POST_REVIEW_CAPTURE_SCRIPT),
                        "-ProjectRoot",
                        str(project_root),
                        "-Slug",
                        f"gateway-blocked-pass-{attempt}",
                        "-Title",
                        f"Gateway blocked pass {attempt}",
                        "-Date",
                        "2026-06-25",
                        "-ChangedFiles",
                        "2",
                        "-Validation",
                        "blocked-path review captured",
                        "-ChangeSummary",
                        "gateway restart kept failing because live session evidence was missing",
                        "-PromotionKey",
                        promotion_key,
                        "-PromotionPatternType",
                        "blocked-pattern",
                        "-PromotionTargetType",
                        "global-skill",
                        "-PromotionTargetPath",
                        target_path,
                        "-PromotionReason",
                        "Repeated blocked session-restart pattern should become a reusable unblock rule",
                        "-Format",
                        "json",
                    ]
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                payloads.append(json.loads(result.stdout))

            self.assertEqual(payloads[0]["promotion_effective_threshold"], 3)
            self.assertEqual(payloads[1]["promotion_effective_threshold"], 3)
            self.assertEqual(payloads[2]["promotion_effective_threshold"], 3)
            self.assertFalse(payloads[0]["promotion_candidate_created"])
            self.assertFalse(payloads[1]["promotion_candidate_created"])
            self.assertTrue(payloads[2]["promotion_candidate_created"])
            self.assertEqual(payloads[2]["promotion_candidate_kind"], "skill-candidate")

            ledger_path = Path(payloads[2]["promotion_ledger_path"])
            ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
            self.assertEqual(ledger[promotion_key]["pattern_type"], "blocked-pattern")
            self.assertEqual(ledger[promotion_key]["candidate_kind"], "skill-candidate")
            self.assertEqual(ledger[promotion_key]["effective_threshold"], 3)

    def test_post_review_capture_promotes_forbidden_pattern_into_ban_harness_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            promotion_key = "forbid-gateway-restart-while-live"
            target_path = r".workbench\validators\ban-harness-candidates\forbid-gateway-restart-while-live.md"

            payloads = []
            for attempt in range(1, 4):
                result = _run_powershell(
                    [
                        "-File",
                        str(POST_REVIEW_CAPTURE_SCRIPT),
                        "-ProjectRoot",
                        str(project_root),
                        "-Slug",
                        f"forbidden-pass-{attempt}",
                        "-Title",
                        f"Forbidden restart pass {attempt}",
                        "-Date",
                        "2026-06-25",
                        "-ChangedFiles",
                        "2",
                        "-Validation",
                        "forbidden-path review captured",
                        "-ChangeSummary",
                        "never restart gateway while live positions or unverifiable state exist",
                        "-PromotionKey",
                        promotion_key,
                        "-PromotionPatternType",
                        "forbidden-pattern",
                        "-PromotionTargetType",
                        "agents-rule",
                        "-PromotionTargetPath",
                        target_path,
                        "-PromotionReason",
                        "Repeated forbidden live-session restart pattern should become a ban harness candidate",
                        "-Format",
                        "json",
                    ]
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                payloads.append(json.loads(result.stdout))

            self.assertEqual(payloads[2]["promotion_effective_threshold"], 3)
            self.assertTrue(payloads[2]["promotion_candidate_created"])
            self.assertEqual(payloads[2]["promotion_candidate_kind"], "ban-harness-candidate")

            ledger_path = Path(payloads[2]["promotion_ledger_path"])
            ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
            self.assertEqual(ledger[promotion_key]["pattern_type"], "forbidden-pattern")
            self.assertEqual(ledger[promotion_key]["candidate_kind"], "ban-harness-candidate")
            candidate_path = Path(payloads[2]["promotion_candidate_path"])
            self.assertTrue(candidate_path.exists())
            self.assertIn(".workbench\\ban-harness-candidates\\", str(candidate_path))
            candidate_text = candidate_path.read_text(encoding="utf-8")
            self.assertIn("- Name: forbid-gateway-restart-while-live", candidate_text)
            self.assertIn("- Promotion recommendation: auto-propose", candidate_text)
            self.assertIn("- Promotion trigger met: yes", candidate_text)

    def test_validator_rejects_candidate_missing_required_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            candidate = project_root / ".workbench" / "skill-candidates" / "broken-candidate.md"
            candidate.write_text(
                "\n".join(
                    [
                        "# broken-candidate",
                        "",
                        "- Status: candidate",
                        "- Created: 2026-05-25",
                        "- Reason: missing most fields",
                        "- Name: broken-candidate",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            result = _run_powershell(
                [
                    "-File",
                    str(VALIDATOR_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                ]
            )

            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("broken-candidate.md", result.stdout)
            self.assertIn("Promotion recommendation", result.stdout)

    def test_validator_rejects_missing_triage_note(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            (project_root / ".workbench" / "validators" / "triage.md").unlink()

            result = _run_powershell(
                [
                    "-File",
                    str(VALIDATOR_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                ]
            )

            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(".workbench/validators/triage.md", result.stdout)

    def test_validator_rejects_invalid_promotion_ledger_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            (project_root / ".workbench" / "memory" / "promotion-ledger.json").write_text(
                "{not valid json}",
                encoding="utf-8",
            )

            result = _run_powershell(
                [
                    "-File",
                    str(VALIDATOR_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                ]
            )

            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(".workbench/memory/promotion-ledger.json", result.stdout)

    def test_validator_accepts_well_formed_harness_project(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))

            skill_candidate = project_root / ".workbench" / "skill-candidates" / "sample-skill.md"
            skill_candidate.write_text(
                "\n".join(
                    [
                        "# sample-skill",
                        "",
                        "- Status: candidate",
                        "- Created: 2026-05-25",
                        "- Reason:",
                        "- Name: sample-skill",
                        "- Trigger condition:",
                        "- Non-trigger condition:",
                        "- Procedure:",
                        "- Required inputs:",
                        "- Expected outputs:",
                        "- Validator:",
                        "- Evidence:",
                        "- Promotion recommendation: none",
                        "- Promotion trigger met: no",
                        "- Proposed target:",
                        "- Promotion status: not promoted",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            routing_candidate = (
                project_root
                / ".workbench"
                / "routing"
                / "routing-candidates"
                / "sample-route.md"
            )
            routing_candidate.write_text(
                "\n".join(
                    [
                        "# sample-route",
                        "",
                        "- Status: candidate",
                        "- Created: 2026-05-25",
                        "- Reason:",
                        "- Target skill: `superpowers:systematic-debugging`",
                        "- Trigger keywords:",
                        "- Trigger contexts:",
                        "- Non-trigger contexts:",
                        "- Evidence:",
                        "- Expected behavior:",
                        "- Validation method:",
                        "- Promotion recommendation: none",
                        "- Promotion trigger met: no",
                        "- Proposed target:",
                        "- Approval status: not approved",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            result = _run_powershell(
                [
                    "-File",
                    str(VALIDATOR_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("Workbench validation passed", result.stdout)


def _create_minimal_workbench_project(root: Path) -> Path:
    project_root = root / "project"
    required_dirs = [
        project_root / ".workbench" / "validators",
        project_root / ".workbench" / "results",
        project_root / ".workbench" / "reviews",
        project_root / ".workbench" / "skill-candidates",
        project_root / ".workbench" / "ban-harness-candidates",
        project_root / ".workbench" / "routing" / "routing-candidates",
        project_root / ".workbench" / "events",
        project_root / ".workbench" / "memory",
        project_root / ".agents" / "skills",
        project_root / "docs" / "process",
        project_root / "docs" / "daily_history",
        project_root / "docs" / "strategy_memory",
    ]
    for directory in required_dirs:
        directory.mkdir(parents=True, exist_ok=True)

    files_to_copy = {
        ROOT / ".workbench" / "README.md": project_root / ".workbench" / "README.md",
        ROOT / ".workbench" / "validators" / "README.md": project_root / ".workbench" / "validators" / "README.md",
        ROOT / ".workbench" / "validators" / "build.md": project_root / ".workbench" / "validators" / "build.md",
        ROOT / ".workbench" / "validators" / "test.md": project_root / ".workbench" / "validators" / "test.md",
        ROOT / ".workbench" / "validators" / "smoke.md": project_root / ".workbench" / "validators" / "smoke.md",
        ROOT / ".workbench" / "validators" / "doc-review.md": project_root / ".workbench" / "validators" / "doc-review.md",
        ROOT / ".workbench" / "validators" / "post-review-capture.md": project_root / ".workbench" / "validators" / "post-review-capture.md",
        ROOT / ".workbench" / "validators" / "triage.md": project_root / ".workbench" / "validators" / "triage.md",
        ROOT / ".workbench" / "results" / "README.md": project_root / ".workbench" / "results" / "README.md",
        ROOT / ".workbench" / "results" / "TEMPLATE.md": project_root / ".workbench" / "results" / "TEMPLATE.md",
        ROOT / ".workbench" / "reviews" / "README.md": project_root / ".workbench" / "reviews" / "README.md",
        ROOT / ".workbench" / "reviews" / "TEMPLATE.md": project_root / ".workbench" / "reviews" / "TEMPLATE.md",
        ROOT / ".workbench" / "skill-candidates" / "README.md": project_root / ".workbench" / "skill-candidates" / "README.md",
        ROOT / ".workbench" / "skill-candidates" / "TEMPLATE.md": project_root / ".workbench" / "skill-candidates" / "TEMPLATE.md",
        ROOT / ".workbench" / "ban-harness-candidates" / "README.md": project_root / ".workbench" / "ban-harness-candidates" / "README.md",
        ROOT / ".workbench" / "ban-harness-candidates" / "TEMPLATE.md": project_root / ".workbench" / "ban-harness-candidates" / "TEMPLATE.md",
        ROOT / ".workbench" / "routing" / "README.md": project_root / ".workbench" / "routing" / "README.md",
        ROOT / ".workbench" / "routing" / "routing-candidates" / "README.md": project_root / ".workbench" / "routing" / "routing-candidates" / "README.md",
        ROOT / ".workbench" / "routing" / "routing-candidates" / "TEMPLATE.md": project_root / ".workbench" / "routing" / "routing-candidates" / "TEMPLATE.md",
        ROOT / ".workbench" / "events" / "README.md": project_root / ".workbench" / "events" / "README.md",
        ROOT / ".workbench" / "memory" / "README.md": project_root / ".workbench" / "memory" / "README.md",
        ROOT / ".agents" / "skills" / "README.md": project_root / ".agents" / "skills" / "README.md",
    }
    for source, target in files_to_copy.items():
        shutil.copyfile(source, target)

    (project_root / "AI_CONTEXT.md").write_text(
        "Workbench support now lives under `.workbench/` for validators and reviews.\n",
        encoding="utf-8",
    )
    (project_root / "docs" / "project-map.md").write_text(
        "\n".join(
            [
                "- `.workbench/`: thin development support",
                "- `.agents/skills/`: promoted project-local skills",
                "- `.workbench/reviews/`",
                "- `.workbench/results/`",
                "- `.workbench/skill-candidates/`",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (project_root / "docs" / "process" / "operating-system.md").write_text(
        "\n".join(
            [
                "Use `.workbench/` as a lightweight development support layer.",
                "- Use `.workbench/validators/`, `.workbench/results/`, and `.workbench/reviews/`.",
                "- Use `.workbench/skill-candidates/` and `.workbench/routing/routing-candidates/`.",
                "- Keep `.workbench/events/` optional.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (project_root / "docs" / "strategy_memory" / "agent_state.json").write_text(
        json.dumps(
            {
                "agent_name": "Test Agent",
                "watch_items_for_next_session": [],
                "last_memory_update_date": "2026-05-25",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return project_root


def _run_powershell(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=30,
    )


if __name__ == "__main__":
    unittest.main()
