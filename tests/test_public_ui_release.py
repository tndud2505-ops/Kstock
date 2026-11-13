from pathlib import Path
from contextlib import contextmanager, nullcontext
import json
import os
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import run_public_ui_release as release_module
from scripts.run_public_ui_release import assert_ui_paths, identity
from scripts.verify_kstock_public_site_browser import _public_industry_keys
from scripts import resolve_public_release_validation_profile as validation


@contextmanager
def projection_fixture(*, retained=(), missing_object=True):
    """Use Git itself to produce the same projection as the public handoff."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        def git(*args, input=None, env=None):
            return subprocess.run(["git", "-C", str(root), *args],
                                  input=input.encode("utf-8") if input is not None else None, env=env,
                                  capture_output=True, check=True).stdout.decode("utf-8").strip()
        git("init", "-b", "main")
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@localhost")
        git("config", "core.autocrlf", "false")
        (root / ".gitignore").write_text("tmp/\n")
        for path in ("public-web/src/App.tsx", *retained):
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("before\n")
        git("add", ".")
        git("commit", "-m", "runtime")
        baseline = git("rev-parse", "HEAD")
        for path in ("public-web/src/App.tsx", *retained):
            (root / path).write_text("approved main\n")
        git("add", ".")
        git("commit", "-m", "approved public source")
        approved = git("rev-parse", "HEAD")
        tree = git("rev-parse", "HEAD^{tree}")
        (root / "tmp").mkdir()
        if retained:
            env = dict(os.environ, GIT_INDEX_FILE=str(root / "tmp/projection.index"))
            git("read-tree", approved, env=env)
            for path in retained:
                mode, _, oid = git("ls-tree", baseline, "--", path).split("\t", 1)[0].split()
                git("update-index", "--cacheinfo", mode, oid, path, env=env)
            tree = git("write-tree", env=env)
        stamp = git("show", "-s", "--format=%cI", approved)
        env = dict(os.environ, GIT_AUTHOR_NAME="Kstock public publisher", GIT_AUTHOR_EMAIL="publisher@localhost",
                   GIT_COMMITTER_NAME="Kstock public publisher", GIT_COMMITTER_EMAIL="publisher@localhost",
                   GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)
        projected = git("commit-tree", tree, "-p", baseline, env=env,
                        input=f"Public projection of {approved}; private runtime retained at {baseline}\n")
        report = {"status": "source_promoted", "apply": True, "target_commit": approved,
                  "before": {"commit": baseline},
                  "source": {"effective_commit": projected, "approved_main_commit": approved,
                             "retained_runtime_paths": list(retained)},
                  "image_verification": {"public_identity": [projected, "main"]}}
        receipt = root / "tmp/source-handoff-prep" / f"apply-receipt-{approved[:12]}.json"
        receipt.parent.mkdir()
        receipt.write_text(json.dumps(report), encoding="utf-8")
        if missing_object:
            commit_object = root / ".git/objects" / projected[:2] / projected[2:]
            commit_object.chmod(stat.S_IWRITE | stat.S_IREAD)
            commit_object.unlink()
        yield root, git, baseline, approved, projected, receipt


class PublicUiReleaseTests(unittest.TestCase):
    def test_external_input_reuses_live_marker_only_when_data_and_calculation_match(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "verified-data"
            data.mkdir()
            (data / "manifest.json").write_text('{}')
            baseline = root / "previous-production.json"
            baseline.write_text(json.dumps(dict(git_commit="a" * 40, data_sha256=validation._sha256_tree(data))))
            def git(_root, *args, **kwargs):
                if args[0] == "rev-parse": return "a" * 40
                return ""
            with patch.object(validation, "_git", side_effect=git):
                result = validation.resolve_profile(root, "ui-fast", baseline, data)
                self.assertEqual(result["effective_profile"], "ui-fast")
                self.assertEqual(validation.resolve_profile(root, "ui-fast", baseline)["effective_profile"], "full")
                (data / "manifest.json").write_text('{"changed":true}')
                self.assertEqual(validation.resolve_profile(root, "ui-fast", baseline, data)["effective_profile"], "full")
                (data / "manifest.json").write_text('{}')
                with patch.object(validation, "_git", side_effect=lambda _root, *args, **kw:
                                  "public-web/src/features/chartPatterns/comparisonScoring.ts" if args[0] == "diff" else git(_root, *args, **kw)):
                    self.assertEqual(validation.resolve_profile(root, "ui-fast", baseline, data)["effective_profile"], "full")

    def test_browser_industry_choices_follow_stored_public_identity(self):
        self.assertEqual(_public_industry_keys([
            {"group_key": "auto", "rs_group_key": "industry:보험업"},
            {"group_key": "software", "rs_group_key": "industry:소프트웨어 개발 및 공급업"},
            {"group_key": "legacy", "rs_group_key": "industry: "},
            {"group_key": "fallback", "rs_group_key": "group:unknown"},
            {},
        ]), {"industry:보험업", "industry:소프트웨어 개발 및 공급업", "legacy", "fallback"})
        self.assertEqual(_public_industry_keys([]), set())

    def test_scope_excludes_execution_data_and_scoring(self):
        for path in ("public-web/public/data/manifest.json", ".agents/skills/x/run.py",
                     "wiki/run.py", "wiki/flows/tool.js", "wiki/config.json",
                     "ui-shared/utils/userScore.ts",
                     "scripts/refresh_public_chart_history.py", "scripts/verify_public_data_quality.py"):
            with self.subTest(path=path), self.assertRaises(RuntimeError):
                assert_ui_paths([path])
        assert_ui_paths(["domains/execution/service.py", "tests/test_private_runtime.py", "scripts/run_aws_release_handoff.py"])
        assert_ui_paths(["public-web/src/styles/rankingTables.css",
                         "wiki/flows/linux-docker-pages-autotrade.md", "wiki/log.md",
                         ".agents/skills/kstock-feature-evolution/references/tradingview-aside-playbook.md",
                         "ui-shared/utils/publicChartScoreHelp.ts",
                         "ui-shared/utils/publicMetricHelp.ts",
                         "ui-shared/utils/publicScoreExplanation.ts",
                         "ui-shared/utils/stockIndustryPerformance.ts",
                         "ui-shared/types/publicStocks.ts",
                         "public-web/public/404.html",
                         "scripts/build_public_pages_bundle.ps1",
                         "ui-shared/components/DailyLeadLagWorkspace.tsx",
                         "tests/test_public_adfit_score_cleanup_contract.py",
                         "tests/test_public_web_scaffold_contract.py",
                         "tests/test_shared_public_ui_contract.py",
                         "public-web/scripts/check-chart-display.mjs",
                         "public-web/scripts/generate-route-shells.mjs",
                         "tests/test_public_route_shell_contract.py",
                         "public-web/scripts/verify-adsense-readiness.mjs",
                         "ui-shared/styles/chartSeries.css", "ui-shared/styles/stockDetailV2.css"])
        assert_ui_paths(list(validation.PUBLISHER_ONLY_FILES) + ["scripts/seal_public_pages_dist.py"])

    def test_legacy_projection_resolves_identically_for_ui_scope_and_data_profile(self):
        with projection_fixture() as (root, git, baseline, approved, projected, receipt):
            self.assertEqual(validation._git(root, "rev-parse", "--verify", f"{projected}^{{commit}}", check=False), "")
            (root / "public-web/src/App.tsx").write_text("next UI\n")
            publisher = root / "scripts/run_linux_morning_pipeline.py"
            publisher.parent.mkdir()
            publisher.write_text("# repository-only publisher update\n")
            git("add", ".")
            git("commit", "-m", "UI and reviewed publisher harness")
            head = git("rev-parse", "HEAD")
            data = root / "tmp/data"
            data.mkdir()
            (data / "manifest.json").write_text("{}")
            before = dict(git_commit=projected, data_sha256=validation._sha256_tree(data), asset_sha256="b" * 64)
            marker_file = root / "tmp/production-marker.json"
            marker_file.write_text(json.dumps(before))
            resolved = validation.resolve_profile(root, "ui-fast", marker_file, data)
            self.assertEqual(resolved["comparison_base"], approved)
            self.assertEqual(resolved["effective_profile"], "ui-fast")
            def release_git(_root, *args):
                if args[0] == "fetch": return ""
                if args == ("rev-parse", "origin/main"): return head
                return git(*args)
            with patch.object(release_module, "release_lock", return_value=nullcontext()), \
                 patch.object(release_module, "git", side_effect=release_git), \
                 patch.object(release_module, "marker", return_value=before), \
                 patch.object(release_module, "powershell") as build:
                self.assertEqual(release_module.release(root, data, check_only=True)["status"], "preflight_ok")
                build.assert_not_called()
            self.assertEqual(before["git_commit"], projected)
            (data / "manifest.json").write_text('{"changed":true}')
            self.assertEqual(validation.resolve_profile(root, "ui-fast", marker_file, data)["effective_profile"], "full")

    def test_legacy_projection_rejects_forgery_unfinished_handoff_and_obsolete_source(self):
        with projection_fixture() as (root, git, baseline, approved, projected, receipt):
            original = json.loads(receipt.read_text())
            for changes in ({"status": "verified_plan"}, {"apply": False},
                            {"target_commit": baseline}, {"image_verification": {"public_identity": [baseline, "main"]}},
                            {"before": {"commit": approved}},
                            {"source": {**original["source"], "retained_runtime_paths": ["domains/execution/service.py"]}}):
                with self.subTest(changes=changes):
                    receipt.write_text(json.dumps({**original, **changes}))
                    with self.assertRaises(RuntimeError):
                        validation.resolve_source_baseline(root, {"git_commit": projected}, approved)
            receipt.write_text(json.dumps(original))
            with self.assertRaises(RuntimeError):
                validation.resolve_source_baseline(root, {"git_commit": projected}, baseline)
            with self.assertRaises(RuntimeError):
                validation.resolve_source_baseline(root, {"git_commit": "f" * 40}, approved)
            # A successful-looking report for a non-equivalent tree cannot forge
            # the actual published projection hash.
            changed = {**original, "source": {**original["source"], "effective_commit": "f" * 40},
                       "image_verification": {"public_identity": ["f" * 40, "main"]}}
            receipt.write_text(json.dumps(changed))
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                validation.resolve_source_baseline(root, {"git_commit": "f" * 40}, approved)

    def test_sealed_marker_authority_requires_canonical_ancestry_and_valid_identity(self):
        with projection_fixture() as (root, git, baseline, approved, projected, receipt):
            receipt.unlink()  # Future sealed markers do not depend on local handoff archives.
            marker = {"git_commit": projected, "approved_main_commit": approved}
            self.assertEqual(validation.resolve_source_baseline(root, marker, approved), approved)
            with self.assertRaises(RuntimeError):
                validation.resolve_source_baseline(root, marker, baseline)
            with self.assertRaises(RuntimeError):
                validation.resolve_source_baseline(root, {**marker, "approved_main_commit": "freeform"}, approved)

    def test_image_proof_binds_marker_authority_without_exporting_private_paths(self):
        from scripts import public_release_source as source
        from scripts import seal_public_pages_dist as seal
        import argparse

        retained = ("domains/execution/service.py",)
        with projection_fixture(retained=retained, missing_object=False) as (root, git, baseline, approved, projected, receipt):
            git("checkout", "--detach", projected)
            embedded = root / "source-commit"
            embedded.write_text(projected)
            proof_path = root / "public-source.json"
            proof = {"version": 1, "private_source_unchanged": True, "public_source_commit": projected,
                     "approved_main_commit": approved, "calculation_source_commit": baseline,
                     "changed_paths": ["public-web/src/App.tsx"], "retained_runtime_paths": list(retained)}
            proof_path.write_text(json.dumps(proof))
            dist = root / "tmp/dist"
            data = dist / "data"
            data.mkdir(parents=True)
            (dist / "index.html").write_text("public")
            (data / "manifest.json").write_text("{}")
            (data / "scan-snapshot.json").write_text('{"rows":[]}')
            args = argparse.Namespace(dist_root=dist, data_root=data, source_data_root=data, quality_report=None,
                                      receipt=dist / ".kstock-release-receipt.json", git_commit=projected,
                                      git_branch="main", deployment_mode="production", validation_profile="full", static_only=True)
            with patch.object(source, "PUBLIC_GIT_PATH", root / ".git"), \
                 patch.object(source, "IMAGE_COMMIT_PATH", embedded), patch.object(seal, "ROOT", root), \
                 patch.dict(os.environ, {"KSTOCK_PUBLIC_SOURCE_GIT_DIR": str(root / ".git")}):
                sealed = seal.create_receipt(args)
                marker = json.loads((dist / "release-marker.json").read_text())
                self.assertEqual(sealed["approved_main_commit"], approved)
                self.assertEqual(marker["approved_main_commit"], approved)
                self.assertEqual(marker["git_commit"], projected)
                self.assertEqual(marker["data_sha256"], validation._sha256_tree(data))
                self.assertNotIn("retained_runtime_paths", marker)
                self.assertNotIn("source_authority", marker)
                self.assertEqual(seal.verify_receipt(args)["git_commit"], projected)
                for change in ({"approved_main_commit": baseline}, {"public_source_commit": approved},
                               {"private_source_unchanged": False},
                               {"retained_runtime_paths": ["public-web/src/App.tsx"]},
                               {"retained_runtime_paths": ["shared/analysis/chart_setups.py"]},
                               {"retained_runtime_paths": ["ui-shared/utils/userScore.ts"]},
                               {"changed_paths": ["domains/execution/service.py"]}):
                    with self.subTest(change=change):
                        proof_path.write_text(json.dumps({**proof, **change}))
                        with self.assertRaises(RuntimeError):
                            seal.create_receipt(args)
                proof_path.write_text(json.dumps(proof))
                embedded.write_text(approved)
                with self.assertRaises(RuntimeError):
                    validation.image_source_authority(root, projected)

    def test_publication_identity_includes_source_data_and_assets(self):
        base = dict(git_commit="source", data_sha256="data", asset_sha256="assets")
        for key in base:
            changed = {**base, key: "changed"}
            self.assertNotEqual(identity(base), identity(changed))

    def test_build_uses_verified_input_without_moving_checkout_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "public-web/public/data"
            target.mkdir(parents=True)
            (target / "original").write_text("checkout")
            cache = root / "cache"
            cache.mkdir()
            (cache / "production").write_text("verified production")
            before = dict(git_commit="old", asset_sha256="assets",
                          data_sha256=release_module._sha256_tree(cache, excluded=set())[0])
            def git(_root, *args):
                if args[0] == "rev-parse": return "new"
                if args[0] == "diff": return "public-web/src/App.tsx"
                return ""
            def build(_root, script, *args):
                self.assertEqual(script, "build_public_pages_bundle.ps1")
                staged = Path(args[args.index("-DataRoot") + 1])
                self.assertEqual(args[args.index("-ValidationProfile") + 1], "ui-fast")
                self.assertEqual(json.loads(Path(args[args.index("-ComparisonReceipt") + 1]).read_text()), before)
                self.assertEqual((staged / "production").read_text(), "verified production")
                self.assertEqual((target / "original").read_text(), "checkout")
                raise RuntimeError("build failed")
            with patch.object(release_module, "release_lock", return_value=nullcontext()), \
                 patch.object(release_module, "git", side_effect=git), \
                 patch.object(release_module, "resolve_source_baseline", return_value="old"), \
                 patch.object(release_module, "marker", return_value=before), \
                 patch.object(release_module, "powershell", side_effect=build), \
                 patch.object(release_module.os, "replace", side_effect=PermissionError("directory in use")), \
                 self.assertRaisesRegex(RuntimeError, "build failed"):
                release_module.release(root, cache)
            self.assertEqual((target / "original").read_text(), "checkout")
            self.assertEqual((cache / "production").read_text(), "verified production")
            recovery = next((root / "tmp").glob("ui-release-*"))
            self.assertEqual(json.loads((recovery / "previous-production.json").read_text()), before)
            self.assertFalse((recovery / "source-data").exists())



if __name__ == "__main__":
    unittest.main()
