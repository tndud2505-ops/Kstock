from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts import run_linux_morning_pipeline as pipeline


class ProductionSourceGuardStatContractTest(unittest.TestCase):
    def test_read_only_index_stat_false_positive_is_ignored(self) -> None:
        branch = subprocess.CompletedProcess(
            args=["git", "symbolic-ref"], returncode=0, stdout="main\n", stderr=""
        )
        status = subprocess.CompletedProcess(
            args=["git", "status"], returncode=0, stdout=" M runtime.py\n", stderr=""
        )
        identical = subprocess.CompletedProcess(
            args=["git", "diff"], returncode=0, stdout=b"", stderr=b""
        )

        with mock.patch.object(
            pipeline.subprocess,
            "run",
            side_effect=[branch, status, identical],
        ) as run_mock:
            pipeline._assert_production_source_ready(
                Path("/app"),
                {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
            )

        self.assertEqual(run_mock.call_count, 3)
        self.assertEqual(
            run_mock.call_args_list[-1].args[0],
            ["git", "diff", "--quiet", "--no-ext-diff", "--", "runtime.py"],
        )

    def test_verified_content_diff_is_still_rejected(self) -> None:
        branch = subprocess.CompletedProcess(
            args=["git", "symbolic-ref"], returncode=0, stdout="main\n", stderr=""
        )
        status = subprocess.CompletedProcess(
            args=["git", "status"], returncode=0, stdout=" M runtime.py\n", stderr=""
        )
        changed = subprocess.CompletedProcess(
            args=["git", "diff"], returncode=1, stdout=b"", stderr=b""
        )

        with mock.patch.object(
            pipeline.subprocess,
            "run",
            side_effect=[branch, status, changed],
        ), self.assertRaisesRegex(
            RuntimeError,
            "source changes outside generated public data",
        ):
            pipeline._assert_production_source_ready(
                Path("/app"),
                {"KIWOM_PUBLIC_PAGES_BRANCH": "main"},
            )


if __name__ == "__main__":
    unittest.main()
