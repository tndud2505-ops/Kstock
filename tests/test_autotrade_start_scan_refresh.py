import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "platform"))

from api import web_shell_service


class AutotradeStartScanRefreshTests(unittest.TestCase):
    def test_start_autofixable_blocker_detection(self) -> None:
        self.assertTrue(
            web_shell_service._only_start_autofixable_blockers(
                [
                    "Candidate scan is older than 180 minutes.",
                    "A fresh live account sync is required before real trading.",
                ]
            )
        )
        self.assertTrue(
            web_shell_service._only_start_autofixable_blockers(
                ["Candidate scan time is unknown."]
            )
        )
        self.assertFalse(
            web_shell_service._only_start_autofixable_blockers(
                ["Candidate scan is older than 180 minutes.", "Kiwoom login is required."]
            )
        )

    def test_real_scan_command_uses_full_scan_without_limit(self) -> None:
        command = web_shell_service._real_scan_command(scan_limit=0)

        self.assertEqual(command[0], sys.executable)
        self.assertTrue(command[1].endswith("scripts\\run_real_scan.py") or command[1].endswith("scripts/run_real_scan.py"))
        self.assertNotIn("--limit", command)

    def test_real_scan_command_can_limit_explicitly(self) -> None:
        command = web_shell_service._real_scan_command(scan_limit=10000)

        self.assertIn("--limit", command)
        self.assertIn("10000", command)
        self.assertIn("--publish-partial", command)


if __name__ == "__main__":
    unittest.main()
