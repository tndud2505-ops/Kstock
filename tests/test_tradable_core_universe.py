from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from domains.universe.tradable_core import (
    TRADABLE_CORE_MIN_COUNT,
    TRADABLE_CORE_TARGET_COUNT,
    load_tradable_core_codes,
    load_tradable_core_rows,
)


class TradableCoreUniverseTests(unittest.TestCase):
    def test_repository_core_is_bounded_and_unique(self) -> None:
        codes = load_tradable_core_codes()
        self.assertGreaterEqual(len(codes), TRADABLE_CORE_MIN_COUNT)
        self.assertLessEqual(len(codes), TRADABLE_CORE_TARGET_COUNT)
        self.assertEqual(len(codes), len(set(codes)))

    def test_core_membership_follows_scanner_snapshot_and_joins_master_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = root / "scan.json"
            master = root / "master.json"
            snapshot.write_text(
                json.dumps({"rows": [{"code": "000002"}, {"code": "000001"}]}),
                encoding="utf-8",
            )
            master.write_text(
                json.dumps(
                    [
                        {"code": "000001", "name": "One", "group_key": "bank"},
                        {"code": "000002", "name": "Two", "group_key": "auto"},
                        {"code": "000003", "name": "Master only", "group_key": "other"},
                    ]
                ),
                encoding="utf-8",
            )

            rows = load_tradable_core_rows(
                snapshot_path=snapshot,
                master_path=master,
                minimum_count=1,
                maximum_count=3,
            )

        self.assertEqual([row["code"] for row in rows], ["000002", "000001"])
        self.assertEqual(rows[0]["group_key"], "auto")

    def test_core_rejects_duplicate_or_out_of_contract_membership(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / "scan.json"
            snapshot.write_text(
                json.dumps({"rows": [{"code": "000001"}, {"code": "000001"}]}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "duplicate"):
                load_tradable_core_codes(snapshot, minimum_count=1, maximum_count=3)

            snapshot.write_text(json.dumps({"rows": [{"code": "000001"}]}), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "outside"):
                load_tradable_core_codes(snapshot, minimum_count=2, maximum_count=3)


    def test_code_loader_does_not_require_optional_data_science_packages(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [
                sys.executable,
                "-S",
                "-c",
                "from domains.universe.tradable_core import load_tradable_core_codes; "
                "print(len(load_tradable_core_codes()))",
            ],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(completed.stdout.strip(), "946")

if __name__ == "__main__":
    unittest.main()
