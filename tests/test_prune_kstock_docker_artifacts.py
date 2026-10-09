from __future__ import annotations

import unittest

from scripts.prune_kstock_docker_artifacts import (
    select_retired_kstock_refs,
    select_retired_rollback_refs,
)


class DockerArtifactRetentionTests(unittest.TestCase):
    def test_keeps_latest_tags_per_rollback_repository(self) -> None:
        rows = [
            ("kstock-rollback-trading", "20260807T010000Z"),
            ("kstock-rollback-trading", "20260806T010000Z"),
            ("kstock-rollback-trading", "20260805T010000Z"),
            ("kstock-rollback-trading", "20260804T010000Z"),
            ("kstock-rollback-public", "20260807T020000Z"),
            ("kstock-rollback-public", "20260806T020000Z"),
            ("kstock-rollback-public-research", "deploy-20260807T030000Z"),
            ("kstock-rollback-public-research", "20260806T030000Z"),
            ("kstock-rollback-public-research", "deploy-20260805T030000Z"),
            ("kstock-public-api", "latest"),
            ("unrelated", "20260801T010000Z"),
        ]

        self.assertEqual(
            select_retired_rollback_refs(rows, keep=2),
            [
                "kstock-rollback-public-research:deploy-20260805T030000Z",
                "kstock-rollback-trading:20260805T010000Z",
                "kstock-rollback-trading:20260804T010000Z",
            ],
        )

    def test_rejects_zero_retention(self) -> None:
        with self.assertRaises(ValueError):
            select_retired_rollback_refs([], keep=0)

    def test_selects_only_exact_kstock_transient_refs(self) -> None:
        rows = [
            ("kstock-prebuild-rollback-public-api", "20261009T010203Z"),
            ("kstock-prebuild-rollback-not-a-service", "20261009T010203Z"),
            ("kstock-public-source", "build-" + "a" * 40),
            ("kstock-public-source", "b" * 40),
            ("kstock-public-source", "rollback-20261009T010203Z"),
            ("kstock-public-source", "rollback-20261008T010203Z"),
            ("kstock-public-api", "latest"),
            ("kstock-morning-pipeline", "latest"),
            ("kstock-manual-public-recovery", "old"),
            ("used-pick-api", "latest"),
        ]

        self.assertEqual(
            select_retired_kstock_refs(
                rows, rollback_keep=1, public_source_rollback_keep=1
            ),
            [
                "kstock-manual-public-recovery:old",
                "kstock-prebuild-rollback-public-api:20261009T010203Z",
                "kstock-public-source:" + "b" * 40,
                "kstock-public-source:build-" + "a" * 40,
                "kstock-public-source:rollback-20261008T010203Z",
            ],
        )

    def test_rejects_zero_combined_retention(self) -> None:
        with self.assertRaises(ValueError):
            select_retired_kstock_refs(
                [], rollback_keep=0, public_source_rollback_keep=0
            )

    def test_full_deploy_retires_all_public_source_rollbacks(self) -> None:
        rows = [
            ("kstock-public-source", "rollback-20261009T010203Z"),
            ("kstock-public-source", "rollback-20261008T010203Z"),
        ]

        self.assertEqual(
            select_retired_kstock_refs(
                rows, rollback_keep=1, public_source_rollback_keep=0
            ),
            [
                "kstock-public-source:rollback-20261008T010203Z",
                "kstock-public-source:rollback-20261009T010203Z",
            ],
        )


if __name__ == "__main__":
    unittest.main()
