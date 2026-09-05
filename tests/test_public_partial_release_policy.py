from __future__ import annotations

import json
import math
from pathlib import Path
import tempfile
import unittest

from scripts.public_partial_release_policy import (
    DEFAULT_MINIMUM_COVERAGE_RATIO,
    PartialReleaseBlocked,
    assess_partial_release,
    compare_compatible_metadata,
)
from scripts.verify_public_data_quality import QualityError, validate_public_release_fast_gate


def _codes(count: int) -> list[str]:
    return [f"{index:06d}" for index in range(1, count + 1)]


class PublicPartialReleasePolicyTests(unittest.TestCase):
    def test_accepted_coverage_scenarios(self) -> None:
        scenarios = [
            (20_000, 0, 0.90, "complete"),
            (20_000, 1, 0.90, "partial"),
            (20_000, 10, 0.90, "partial"),
            (20_000, 100, 0.90, "partial"),
            (20_000, 250, 0.90, "partial"),
            (20_000, 500, 0.90, "partial"),
            (20_000, 1_000, 0.90, "partial"),
            (20_000, 1_500, 0.90, "partial"),
            (20_000, 1_999, 0.90, "partial"),
            (20_000, 2_000, 0.90, "partial"),
            (2_000, 1, 0.90, "partial"),
            (2_000, 199, 0.90, "partial"),
            (2_000, 200, 0.90, "partial"),
            (1_000, 100, 0.90, "partial"),
            (500, 50, 0.90, "partial"),
            (100, 1, 0.99, "partial"),
            (100, 5, 0.95, "partial"),
            (100, 10, 0.90, "partial"),
            (50, 5, 0.90, "partial"),
            (20, 2, 0.90, "partial"),
            (10, 1, 0.90, "partial"),
            (5, 1, 0.80, "partial"),
            (2, 1, 0.50, "partial"),
            (1, 0, 1.00, "complete"),
        ]
        self.assertGreaterEqual(len(scenarios), 20)
        for source_count, rejected_count, minimum, expected_status in scenarios:
            with self.subTest(source_count=source_count, rejected_count=rejected_count, minimum=minimum):
                source = _codes(source_count)
                accepted = source[: source_count - rejected_count]
                decision = assess_partial_release(source, accepted, minimum_coverage_ratio=minimum)
                self.assertEqual(decision.status, expected_status)
                self.assertEqual(decision.accepted_count, len(accepted))
                self.assertEqual(decision.rejected_count, rejected_count)

    def test_critical_coverage_blockers(self) -> None:
        scenarios = [
            (10, 0, 0.90, "zero accepted"),
            (1, 0, 0.10, "zero accepted"),
            (0, 0, 0.90, "source universe is empty"),
        ]
        for source_count, accepted_count, minimum, message in scenarios:
            with self.subTest(source_count=source_count, accepted_count=accepted_count, minimum=minimum):
                source = _codes(source_count)
                with self.assertRaisesRegex(PartialReleaseBlocked, message):
                    assess_partial_release(source, source[:accepted_count], minimum_coverage_ratio=minimum)

    def test_invalid_minimum_coverage_is_rejected(self) -> None:
        for minimum in (-0.1, 1.01, math.nan):
            with self.subTest(minimum=minimum), self.assertRaises(ValueError):
                assess_partial_release(["000001"], ["000001"], minimum_coverage_ratio=minimum)

    def test_default_coverage_floor_is_disabled(self) -> None:
        self.assertEqual(DEFAULT_MINIMUM_COVERAGE_RATIO, 0.0)

    def test_default_policy_publishes_any_nonzero_coherent_subset(self) -> None:
        source = _codes(20_000)
        decision = assess_partial_release(source, source[:1])
        self.assertEqual(decision.accepted_count, 1)
        self.assertEqual(decision.rejected_count, 19_999)
        self.assertEqual(decision.status, "partial")

    def test_duplicate_source_code_is_a_core_manifest_blocker(self) -> None:
        with self.assertRaisesRegex(PartialReleaseBlocked, "duplicate source code"):
            assess_partial_release(["000001", "000001"], ["000001"])

    def test_invalid_source_code_is_a_core_manifest_blocker(self) -> None:
        with self.assertRaisesRegex(PartialReleaseBlocked, "invalid source code"):
            assess_partial_release(["bad"], [])

    def test_unknown_accepted_code_is_a_core_manifest_blocker(self) -> None:
        with self.assertRaisesRegex(PartialReleaseBlocked, "outside source universe"):
            assess_partial_release(["000001"], ["000002"])

    def test_duplicate_accepted_code_is_a_core_manifest_blocker(self) -> None:
        with self.assertRaisesRegex(PartialReleaseBlocked, "duplicate accepted code"):
            assess_partial_release(["000001"], ["000001", "000001"])

    def test_rejected_rows_are_normalized_and_missing_rows_are_added(self) -> None:
        decision = assess_partial_release(
            ["000001", "000002", "000003"],
            ["000001"],
            rejected=[{"code": "000002", "reason": "chart_invalid"}],
            minimum_coverage_ratio=0.30,
        )
        self.assertEqual(
            decision.rejected,
            (
                {"code": "000002", "reason": "chart_invalid"},
                {"code": "000003", "reason": "not_exported"},
            ),
        )

    def test_compatible_version_difference_is_warning(self) -> None:
        comparison = compare_compatible_metadata(
            {"schema_version": 3, "rows": []},
            {"schema_version": 2, "rows": []},
            required_fields={"rows": list},
            advisory_fields=("schema_version",),
            label="manifest",
        )
        self.assertTrue(comparison.compatible)
        self.assertEqual(comparison.warnings, ("manifest.schema_version differs: actual=3 expected=2",))

    def test_fingerprint_difference_is_warning_when_shape_is_compatible(self) -> None:
        comparison = compare_compatible_metadata(
            {"rows": [], "membership_fingerprint": "new"},
            {"rows": [], "membership_fingerprint": "old"},
            required_fields={"rows": list},
            advisory_fields=("membership_fingerprint",),
            label="scan",
        )
        self.assertTrue(comparison.compatible)
        self.assertTrue(comparison.warnings)

    def test_missing_or_unparseable_required_field_is_incompatible(self) -> None:
        for actual in ({}, {"rows": None}, {"rows": {}}, {"rows": "not-a-list"}):
            with self.subTest(actual=actual):
                comparison = compare_compatible_metadata(
                    actual,
                    {"rows": []},
                    required_fields={"rows": list},
                    advisory_fields=("schema_version",),
                    label="manifest",
                )
                self.assertFalse(comparison.compatible)
                self.assertTrue(comparison.errors)

    def test_optional_stale_artifact_is_only_a_warning(self) -> None:
        comparison = compare_compatible_metadata(
            {"rows": [], "optional_generated_at": "2025-01-01"},
            {"rows": [], "optional_generated_at": "2026-01-01"},
            required_fields={"rows": list},
            advisory_fields=("optional_generated_at",),
            label="research",
        )
        self.assertTrue(comparison.compatible)
        self.assertEqual(len(comparison.warnings), 1)

    def test_report_contains_publishable_universe_and_coverage(self) -> None:
        decision = assess_partial_release(
            ["000001", "000002"],
            ["000001"],
            minimum_coverage_ratio=0.5,
        )
        report = decision.to_manifest()
        self.assertEqual(report["accepted_codes"], ["000001"])
        self.assertEqual(report["accepted_count"], 1)
        self.assertEqual(report["source_count"], 2)
        self.assertEqual(report["coverage_ratio"], 0.5)
        self.assertEqual(report["minimum_coverage_ratio"], 0.5)

    def test_build_uses_one_flexible_quality_gate_and_allows_partial_export(self) -> None:
        source = Path("scripts/build_public_pages_bundle.ps1").read_text(encoding="utf-8")
        self.assertIn("--minimum-stock-coverage-ratio", source)
        self.assertIn("--minimum-coverage-ratio", source)
        self.assertEqual(source.count("& $pythonPath @qualityArgs"), 1)
        self.assertNotIn("does not allow partial stock details", source)

    def test_zero_default_coverage_is_connected_to_export_shell_harness_and_morning(self) -> None:
        exporter = Path("scripts/export_public_pages_static_snapshots.py").read_text(encoding="utf-8")
        export_wrapper = Path("scripts/export_public_pages_static_snapshots.ps1").read_text(encoding="utf-8")
        refresh_wrapper = Path("scripts/refresh_public_web_static_data.ps1").read_text(encoding="utf-8")
        compatibility_validator = Path(
            ".workbench/sites/kiwom-public-web/validators/validate_public_web_service.ps1"
        ).read_text(encoding="utf-8")
        route_shells = Path("public-web/scripts/generate-route-shells.mjs").read_text(encoding="utf-8")
        harness = Path("scripts/run_kstock_site_harness.ps1").read_text(encoding="utf-8")
        morning = Path("scripts/run_rest_morning_pipeline.py").read_text(encoding="utf-8")
        daily = Path("scripts/daily_public_pages_deploy.ps1").read_text(encoding="utf-8")

        self.assertIn("0 <= float(args.minimum_coverage_ratio) <= 1", exporter)
        for wrapper in (export_wrapper, refresh_wrapper, compatibility_validator):
            self.assertIn("[ValidateRange(0.0, 1.0)]", wrapper)
            self.assertIn("[double]$MinimumCoverageRatio = 0.0", wrapper)
        self.assertIn("DEFAULT_MINIMUM_STOCK_COVERAGE_RATIO = 0", route_shells)
        self.assertIn("value < 0 || value > 1", route_shells)
        self.assertIn("[double]$MinimumCoverageRatio = 0.0", harness)
        self.assertIn("minimum_public_stock_coverage = 1", morning)
        self.assertIn('"-MinimumCoverageRatio",\n                "0",', morning)
        self.assertIn("$coverageFloor = 1", daily)

    def test_ui_fast_gate_blocks_private_fields_even_in_an_unrelated_public_json(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "scan-snapshot.json").write_text(
                json.dumps({"rows": [{"code": "000001"}]}),
                encoding="utf-8",
            )
            (root / "manifest.json").write_text(
                json.dumps(
                    {
                        "stock_exports": [{"code": "000001"}],
                        "deployment_contract": {
                            "simulation_policy": {"research_only": True, "live_authority": False},
                            "parameter_profile": {
                                "account_values_included": False,
                                "live_order_controls_included": False,
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            (root / "optional.json").write_text('{"trade_plan": {"secret": true}}', encoding="utf-8")

            with self.assertRaisesRegex(QualityError, "private trading field"):
                validate_public_release_fast_gate(root)

    def test_ui_fast_gate_accepts_a_parseable_research_only_partial_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            rows = [{"code": f"{index:06d}"} for index in range(1, 11)]
            (root / "scan-snapshot.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
            (root / "manifest.json").write_text(
                json.dumps(
                    {
                        "stock_exports": rows[:9],
                        "deployment_contract": {
                            "simulation_policy": {"research_only": True, "live_authority": False},
                            "parameter_profile": {
                                "account_values_included": False,
                                "live_order_controls_included": False,
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )

            result = validate_public_release_fast_gate(root)
            self.assertTrue(result["ok"])
            self.assertEqual(result["partial_release"]["accepted_count"], 9)

    def test_full_harness_has_no_exact_research_or_fingerprint_gate(self) -> None:
        source = Path("scripts/run_kstock_site_harness.ps1").read_text(encoding="utf-8")
        self.assertNotIn("research timing combination count is invalid", source)
        self.assertNotIn("shortterm profile fingerprint mismatch", source)
        self.assertNotIn("must match the full public universe", source)
        self.assertIn('comparison_mode = "advisory"', source)

    def test_route_shells_quarantine_individual_stock_failures(self) -> None:
        source = Path("public-web/scripts/generate-route-shells.mjs").read_text(encoding="utf-8")
        self.assertIn("KSTOCK_QUALITY_REPORT", source)
        self.assertIn("partial_release?.accepted_codes", source)
        self.assertNotIn("Promise.allSettled", source)
        self.assertIn("route-shell-release-report.json", source)
        self.assertIn("minimumCoverageRatio", source)
        self.assertNotIn("manifest, stock files, and scanner stock codes must match exactly", source)


if __name__ == "__main__":
    unittest.main()
