from __future__ import annotations

import unittest

from scripts.prune_kstock_docker_artifacts import select_retired_rollback_refs


class DockerArtifactRetentionTests(unittest.TestCase):
    def test_keeps_latest_tags_per_rollback_repository(self) -> None:
        rows = [
            ("kstock-rollback-trading", "20260807T010000Z"),
            ("kstock-rollback-trading", "20260806T010000Z"),
            ("kstock-rollback-trading", "20260805T010000Z"),
            ("kstock-rollback-trading", "20260804T010000Z"),
            ("kstock-rollback-public", "20260807T020000Z"),
            ("kstock-rollback-public", "20260806T020000Z"),
            ("kstock-public-api", "latest"),
            ("unrelated", "20260801T010000Z"),
        ]

        self.assertEqual(
            select_retired_rollback_refs(rows, keep=2),
            [
                "kstock-rollback-trading:20260805T010000Z",
                "kstock-rollback-trading:20260804T010000Z",
            ],
        )

    def test_rejects_zero_retention(self) -> None:
        with self.assertRaises(ValueError):
            select_retired_rollback_refs([], keep=0)


if __name__ == "__main__":
    unittest.main()
