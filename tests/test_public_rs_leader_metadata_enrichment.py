from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from scripts.enrich_public_rs_leader_metadata import (
    enrich_public_rs_leader_metadata,
    enrich_snapshot_payload,
)


def _chart(closes: list[float]) -> dict[str, object]:
    return {
        "candles": [
            {"date": f"202601{index + 1:02d}", "close": close}
            for index, close in enumerate(closes)
        ]
    }


def _dated_chart(closes: list[float]) -> dict[str, object]:
    start = date(2025, 10, 1)
    return {
        "candles": [
            {"date": (start + timedelta(days=index)).isoformat(), "close": close}
            for index, close in enumerate(closes)
        ]
    }


class PublicRsLeaderMetadataEnrichmentTest(unittest.TestCase):
    def test_legacy_enrichment_cannot_overwrite_daily_scores(self) -> None:
        snapshot = {"rows": [{"code": "000001", "rs_scoring_version": "industry-lead-lag-daily-role-max-v1"}]}
        with self.assertRaisesRegex(ValueError, "cannot modify versioned"):
            enrich_snapshot_payload(snapshot, lambda _code: None)

    def test_checked_in_public_snapshot_has_current_explicit_leader_contract(self) -> None:
        data_root = Path(__file__).resolve().parents[1] / "public-web" / "public" / "data"

        report = enrich_public_rs_leader_metadata(data_root, write=False)

        self.assertGreater(report.total_rows, 0)
        self.assertEqual(report.populated_rows, report.applicable_rows)
        self.assertFalse(report.scan_changed)
        self.assertFalse(report.manifest_changed)

    def test_enrichment_reproduces_twenty_session_leader_and_preserves_scores(self) -> None:
        snapshot = {
            "rows": [
                {
                    "code": "000001",
                    "name": "Leader",
                    "group_key": "steel",
                    "rs_gap": 12.3,
                    "similarity": 0.45,
                    "rs_score": 62.5,
                },
                {
                    "code": "000002",
                    "name": "Follower",
                    "group_key": "steel",
                    "rs_gap": 4.2,
                    "similarity": 0.67,
                    "rs_score": 71.0,
                },
            ]
        }
        charts = {
            "000001": _chart([100.0] * 21 + [120.0]),
            "000002": _chart([100.0] * 21 + [110.0]),
        }

        enriched, report = enrich_snapshot_payload(snapshot, charts.get)

        self.assertEqual(report.applicable_rows, 2)
        self.assertEqual(report.populated_rows, 2)
        self.assertEqual(report.filled_rs_value_count, 2)
        self.assertEqual(report.filled_rs_gap_count, 0)
        self.assertEqual(report.existing_rs_gap_mismatch_count, 2)
        for row in enriched["rows"]:
            self.assertEqual(row["leader_code"], "000001")
            self.assertEqual(row["leader_name"], "Leader")
            self.assertAlmostEqual(row["leader_rs_value"], 20.0)
        self.assertAlmostEqual(enriched["rows"][0]["rs_value"], 20.0)
        self.assertAlmostEqual(enriched["rows"][1]["rs_value"], 10.0)
        self.assertEqual(enriched["rows"][0]["rs_gap"], 12.3)
        self.assertEqual(enriched["rows"][0]["similarity"], 0.45)
        self.assertEqual(enriched["rows"][0]["rs_score"], 62.5)
        self.assertEqual(enriched["rows"][1]["rs_gap"], 4.2)
        self.assertEqual(enriched["rows"][1]["similarity"], 0.67)
        self.assertEqual(enriched["rows"][1]["rs_score"], 71.0)

    def test_existing_non_null_rs_values_are_warned_and_never_overwritten(self) -> None:
        snapshot = {
            "rows": [
                {
                    "code": "000001",
                    "name": "One",
                    "group_key": "same",
                    "rs_value": 999.0,
                    "rs_gap": 888.0,
                },
                {
                    "code": "000002",
                    "name": "Two",
                    "group_key": "same",
                    "rs_value": 777.0,
                    "rs_gap": 666.0,
                },
            ]
        }
        charts = {
            "000001": _chart([100.0] * 21 + [120.0]),
            "000002": _chart([100.0] * 21 + [110.0]),
        }

        enriched, report = enrich_snapshot_payload(snapshot, charts.get)

        self.assertEqual([row["rs_value"] for row in enriched["rows"]], [999.0, 777.0])
        self.assertEqual([row["rs_gap"] for row in enriched["rows"]], [888.0, 666.0])
        self.assertEqual(report.filled_rs_value_count, 0)
        self.assertEqual(report.filled_rs_gap_count, 0)
        self.assertEqual(report.existing_rs_value_mismatch_count, 2)
        self.assertEqual(report.existing_rs_gap_mismatch_count, 2)

    def test_explicit_repair_uses_backend_fields_and_profile_score_max(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_root = Path(temporary_directory)
            stocks_root = data_root / "stocks"
            stocks_root.mkdir()
            rows = [
                {
                    "code": "000001",
                    "name": "Fast",
                    "industry": "same industry",
                    "group_key": "same",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "EARLY_TURN",
                    "pattern_score": 40.0,
                    "quality_score": 60.0,
                    "anomaly_risk_penalty": 0.0,
                    "total_score": 1.0,
                    "reason": "legacy",
                    "signal_reasons": ["legacy"],
                    "rank": 2,
                    "leader_code": "legacy",
                    "leader_name": "Legacy",
                    "leader_rs_value": -1.0,
                    "rs_value": -2.0,
                    "rs_gap": -3.0,
                    "similarity": -4.0,
                    "rs_score": 99.0,
                },
                {
                    "code": "000002",
                    "name": "Slow",
                    "industry": "same industry",
                    "group_key": "same",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "EARLY_TURN",
                    "pattern_score": 70.0,
                    "quality_score": 80.0,
                    "anomaly_risk_penalty": 0.0,
                    "total_score": 2.0,
                    "reason": "legacy",
                    "signal_reasons": ["legacy"],
                    "rank": 1,
                    "leader_code": "legacy",
                    "leader_name": "Legacy",
                    "leader_rs_value": -1.0,
                    "rs_value": -2.0,
                    "rs_gap": -3.0,
                    "similarity": -4.0,
                    "rs_score": 99.0,
                },
            ]
            (data_root / "scan-snapshot.json").write_text(
                json.dumps(
                    {
                        "snapshot": {"weights": {"rs": 45, "pattern": 40, "quality": 15}},
                        "rows": rows,
                    }
                ),
                encoding="utf-8",
            )
            (data_root / "manifest.json").write_text(
                json.dumps(
                    {
                        "artifact_hashes": {},
                        "stock_exports": [
                            {"code": "000001"},
                            {"code": "000002"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (data_root / "parameter-defaults.json").write_text(
                json.dumps(
                    {
                        "shortterm": {
                            "score": {
                                "rs": {
                                    "gap_weight": 70,
                                    "similarity_weight": 30,
                                    "score_max": 80,
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            fast = [100.0]
            slow = [100.0]
            for index in range(1, 66):
                fast.append(fast[-1] * (1.04 if index % 2 else 1.06))
                slow.append(slow[-1] * (1.008 if index % 2 else 1.012))
            (stocks_root / "000001-chart.json").write_text(
                json.dumps(_dated_chart(fast)), encoding="utf-8"
            )
            (stocks_root / "000002-chart.json").write_text(
                json.dumps(_dated_chart(slow)), encoding="utf-8"
            )
            for code in ("000001", "000002"):
                (stocks_root / f"{code}.json").write_text(
                    json.dumps({"code": code}), encoding="utf-8"
                )

            report = enrich_public_rs_leader_metadata(
                data_root, repair_derived_rs=True
            )
            repaired = json.loads(
                (data_root / "scan-snapshot.json").read_text(encoding="utf-8")
            )["rows"]

            self.assertEqual(report.configured_score_max, 80.0)
            self.assertEqual(report.repaired_derived_rows, 2)
            self.assertEqual(report.repaired_dependent_rows, 2)
            self.assertEqual(report.detail_changed_count, 2)
            self.assertEqual(report.uncomputed_derived_rows, 0)
            self.assertEqual({row["leader_code"] for row in repaired}, {"000001"})
            repaired_by_code = {row["code"]: row for row in repaired}
            self.assertEqual(repaired_by_code["000001"]["rs_gap"], 0.0)
            self.assertEqual(repaired_by_code["000001"]["similarity"], 1.0)
            self.assertLessEqual(max(row["rs_score"] for row in repaired), 80.0)
            self.assertEqual(repaired_by_code["000002"]["rs_score"], 80.0)
            self.assertEqual([row["rank"] for row in repaired], [1, 2])
            self.assertGreaterEqual(repaired[0]["total_score"], repaired[1]["total_score"])
            details = {
                code: json.loads((stocks_root / f"{code}.json").read_text(encoding="utf-8"))
                for code in ("000001", "000002")
            }
            for row in repaired:
                detail = details[row["code"]]
                self.assertEqual(detail["rs_score"], row["rs_score"])
                self.assertEqual(detail["total_score"], row["total_score"])
                self.assertEqual(detail["reason"], row["reason"])
                self.assertEqual(detail["rank"], row["rank"])
            manifest = json.loads((data_root / "manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(all("detail_sha256" in row for row in manifest["stock_exports"]))

    def test_equal_returns_use_lexicographically_larger_stock_code(self) -> None:
        snapshot = {
            "rows": [
                {"code": "100000", "name": "Lower code", "group_key": "tie"},
                {"code": "200000", "name": "Higher code", "group_key": "tie"},
            ]
        }
        charts = {
            "100000": _chart([100.0] * 21 + [115.0]),
            "200000": _chart([100.0] * 21 + [115.0]),
        }

        enriched, _report = enrich_snapshot_payload(snapshot, charts.get)

        self.assertEqual({row["leader_code"] for row in enriched["rows"]}, {"200000"})
        self.assertEqual({row["leader_name"] for row in enriched["rows"]}, {"Higher code"})

    def test_distinct_rs_group_keys_do_not_merge_through_display_group(self) -> None:
        snapshot = {
            "rows": [
                {
                    "code": "100000",
                    "name": "First singleton",
                    "group_key": "other",
                    "rs_group_key": "industry:first",
                },
                {
                    "code": "200000",
                    "name": "Second singleton",
                    "group_key": "other",
                    "rs_group_key": "industry:second",
                },
            ]
        }
        charts = {
            "100000": _chart([100.0] * 21 + [120.0]),
            "200000": _chart([100.0] * 21 + [110.0]),
        }

        enriched, report = enrich_snapshot_payload(snapshot, charts.get)

        self.assertEqual(report.total_groups, 2)
        self.assertEqual(report.inapplicable_groups, 2)
        self.assertEqual(report.applicable_rows, 0)
        self.assertTrue(all(row["leader_code"] is None for row in enriched["rows"]))

    def test_same_rs_group_key_forms_leader_pair_across_display_groups(self) -> None:
        snapshot = {
            "rows": [
                {
                    "code": "100000",
                    "name": "Leader",
                    "group_key": "display-one",
                    "rs_group_key": "industry:shared",
                },
                {
                    "code": "200000",
                    "name": "Follower",
                    "group_key": "display-two",
                    "rs_group_key": "industry:shared",
                },
            ]
        }
        charts = {
            "100000": _chart([100.0] * 21 + [120.0]),
            "200000": _chart([100.0] * 21 + [110.0]),
        }

        enriched, report = enrich_snapshot_payload(snapshot, charts.get)

        self.assertEqual(report.total_groups, 1)
        self.assertEqual(report.applicable_rows, 2)
        self.assertEqual({row["leader_code"] for row in enriched["rows"]}, {"100000"})

    def test_inapplicable_group_still_gets_explicit_null_contract(self) -> None:
        snapshot = {
            "rows": [
                {
                    "code": "000001",
                    "name": "Only",
                    "group_key": "singleton",
                    "leader_code": "legacy",
                }
            ]
        }

        enriched, report = enrich_snapshot_payload(snapshot, lambda _code: None)

        self.assertEqual(report.applicable_rows, 0)
        self.assertEqual(report.inapplicable_groups, 1)
        self.assertEqual(
            {field: enriched["rows"][0][field] for field in ("leader_code", "leader_name", "leader_rs_value")},
            {"leader_code": None, "leader_name": None, "leader_rs_value": None},
        )

    def test_file_enrichment_refreshes_scan_manifest_descriptor_and_check_is_clean(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_root = Path(temporary_directory)
            stocks_root = data_root / "stocks"
            stocks_root.mkdir()
            snapshot = {
                "rows": [
                    {"code": "000001", "name": "One", "group_key": "same"},
                    {"code": "000002", "name": "Two", "group_key": "same"},
                ]
            }
            (data_root / "scan-snapshot.json").write_text(
                json.dumps(snapshot), encoding="utf-8"
            )
            (data_root / "manifest.json").write_text(
                json.dumps({"artifact_hashes": {}}), encoding="utf-8"
            )
            for code, closes in {
                "000001": [100.0] * 21 + [105.0],
                "000002": [100.0] * 21 + [110.0],
            }.items():
                (stocks_root / f"{code}-chart.json").write_text(
                    json.dumps(_chart(closes)), encoding="utf-8"
                )

            report = enrich_public_rs_leader_metadata(data_root)

            self.assertTrue(report.scan_changed)
            self.assertTrue(report.manifest_changed)
            scan_bytes = (data_root / "scan-snapshot.json").read_bytes()
            manifest = json.loads((data_root / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["artifact_hashes"]["data/scan-snapshot.json"],
                {
                    "path": "data/scan-snapshot.json",
                    "bytes": len(scan_bytes),
                    "sha256": hashlib.sha256(scan_bytes).hexdigest(),
                },
            )
            clean_report = enrich_public_rs_leader_metadata(data_root, write=False)
            self.assertFalse(clean_report.scan_changed)
            self.assertFalse(clean_report.manifest_changed)


if __name__ == "__main__":
    unittest.main()
