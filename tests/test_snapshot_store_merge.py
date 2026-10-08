from __future__ import annotations

import unittest
import tempfile
from pathlib import Path

from shared.models import RecommendationRowData, RecommendationSnapshot, RecommendationWeights
from storage.snapshot_store import merge_snapshot_rows, merge_snapshots, save_snapshot_json, load_snapshot_json


def _row(code: str, total_score: float, *, scanned_at: str) -> RecommendationRowData:
    return RecommendationRowData(
        rank=0,
        total_score=total_score,
        signal_state="BULLISH_CANDIDATE",
        code=code,
        name=f"Name {code}",
        group_key="other",
        pattern_name="UP_CHANNEL",
        pattern_score=60.0,
        rs_score=61.0,
        quality_score=62.0,
        reason=f"row {code}",
        scanned_at=scanned_at,
    )


class SnapshotStoreMergeTests(unittest.TestCase):
    def test_daily_lead_lag_identity_survives_save_and_load(self) -> None:
        row = _row("000001", 72.0, scanned_at="2026-09-07T16:00:00+09:00")
        row.rs_scoring_version = "industry-lead-lag-daily-role-max-v1"
        row.lead_lag_status = "waiting"
        row.lead_lag_days = 2
        row.box_status = "not_formed"
        snapshot = RecommendationSnapshot(scanned_at=row.scanned_at, weights=RecommendationWeights(), items=[row])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scan.json"
            save_snapshot_json(snapshot, path=path)
            restored = load_snapshot_json(path).items[0]
        self.assertEqual(restored.rs_scoring_version, row.rs_scoring_version)
        self.assertEqual(restored.lead_lag_status, "waiting")
        self.assertEqual(restored.lead_lag_days, 2)
        self.assertEqual(restored.box_status, "not_formed")
        self.assertEqual(restored.rs_score, row.rs_score)
        self.assertIsNone(restored.rs_gap)
        self.assertIsNone(restored.similarity)

    def test_merge_snapshot_rows_replaces_same_code_and_keeps_others(self) -> None:
        older = _row("000001", 50.0, scanned_at="2026-06-23T09:00:00+09:00")
        newer = _row("000001", 80.0, scanned_at="2026-06-23T09:30:00+09:00")
        untouched = _row("000002", 70.0, scanned_at="2026-06-23T09:00:00+09:00")

        merged = merge_snapshot_rows([older, untouched], [newer])

        self.assertEqual([row.code for row in merged], ["000001", "000002"])
        self.assertEqual(merged[0].total_score, 80.0)
        self.assertEqual(merged[0].scanned_at, "2026-06-23T09:30:00+09:00")
        self.assertEqual(merged[1].total_score, 70.0)

    def test_merge_snapshots_uses_patch_scanned_at_and_resorts_rank(self) -> None:
        weights = RecommendationWeights()
        base = RecommendationSnapshot(
            scanned_at="2026-06-23T09:00:00+09:00",
            weights=weights,
            items=[
                _row("000001", 50.0, scanned_at="2026-06-23T09:00:00+09:00"),
                _row("000002", 70.0, scanned_at="2026-06-23T09:00:00+09:00"),
            ],
        )
        patch = RecommendationSnapshot(
            scanned_at="2026-06-23T09:30:00+09:00",
            weights=weights,
            items=[
                _row("000003", 90.0, scanned_at="2026-06-23T09:30:00+09:00"),
                _row("000001", 80.0, scanned_at="2026-06-23T09:30:00+09:00"),
            ],
        )

        merged = merge_snapshots(base, patch)

        self.assertEqual(merged.scanned_at, "2026-06-23T09:30:00+09:00")
        self.assertEqual([row.code for row in merged.items], ["000003", "000001", "000002"])
        self.assertEqual([row.rank for row in merged.items], [1, 2, 3])
