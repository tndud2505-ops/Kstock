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

    def test_recommender_ignores_file_count_and_repetition_without_risk(self) -> None:
        for extra in (["-ChangedFiles", "3"], ["-ChangedFiles", "5"],
                      ["-ChangedFiles", "100"], ["-RepeatedWorkflow"],
                      ["-RepeatedFailurePattern"]):
            with self.subTest(extra=extra):
                result = _run_powershell([
                    "-File", str(RECOMMENDER_SCRIPT), *extra, "-Format", "json",
                ])
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["action"], "skip")
                self.assertEqual(payload["recommended_kind"], "none")
                self.assertEqual(payload["user_prompt"], "")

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

    def test_recommender_retains_recovery_and_explicit_evidence_capture(self) -> None:
        for flag, kind in (("-RollbackNeeded", "review"), ("-VerificationWorthSaving", "result")):
            with self.subTest(flag=flag):
                result = _run_powershell([
                    "-File", str(RECOMMENDER_SCRIPT), flag, "-Format", "json",
                ])
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["action"], "auto_create")
                self.assertEqual(payload["recommended_kind"], kind)
                self.assertEqual(payload["user_prompt"], "")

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
                    "100",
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
            self.assertEqual(payload["warnings"], [])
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

    def test_repeated_capture_preserves_legacy_ledger_without_creating_rules(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            ledger = project_root / ".workbench" / "memory" / "promotion-ledger.json"
            original = '{"same-review": {"occurrence_count": 2}}\n'
            ledger.write_text(original, encoding="utf-8")
            before = {p.relative_to(project_root) for p in project_root.rglob("*") if p.is_file()}
            for _ in range(3):
                result = _run_powershell([
                    "-File", str(POST_REVIEW_CAPTURE_SCRIPT),
                    "-ProjectRoot", str(project_root),
                    "-Slug", "same-review", "-Title", "Same review",
                    "-PromotionKey", "same-review",
                    "-PromotionTargetType", "global-skill",
                    "-PromotionTargetPath", "unused-skill",
                    "-PromotionThreshold", "1", "-Format", "json",
                ])
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertFalse(payload["promotion_candidate_created"])
                self.assertEqual(payload["promotion_status"], "manual_evidence_review")
                self.assertTrue(any("compatibility-only" in warning for warning in payload["warnings"]))
            self.assertEqual(ledger.read_text(encoding="utf-8"), original)
            after = {p.relative_to(project_root) for p in project_root.rglob("*") if p.is_file()}
            self.assertEqual(after, before)

    def test_validator_warns_for_candidate_format(self) -> None:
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

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("broken-candidate.md", result.stdout)
            self.assertIn("WARNING:", result.stdout)
            self.assertIn("Promotion recommendation", result.stdout)

    def test_validator_warns_for_optional_notes_and_event_folder(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            (project_root / ".workbench" / "validators" / "triage.md").unlink()
            (project_root / ".workbench" / "events" / "README.md").unlink()
            (project_root / ".workbench" / "events").rmdir()

            result = _run_powershell(
                [
                    "-File",
                    str(VALIDATOR_SCRIPT),
                    "-ProjectRoot",
                    str(project_root),
                ]
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(".workbench/validators/triage.md", result.stdout)
            self.assertIn("WARNING:", result.stdout)

    def test_validator_rejects_missing_core_entrypoint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = _create_minimal_workbench_project(Path(temp_dir))
            (project_root / "docs" / "project-map.md").unlink()

            result = _run_powershell([
                "-File", str(VALIDATOR_SCRIPT), "-ProjectRoot", str(project_root),
            ])

            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("ERROR: Missing required path: docs/project-map.md", result.stdout)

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
