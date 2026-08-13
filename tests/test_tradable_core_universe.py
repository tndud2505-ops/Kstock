from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from domains.universe.tradable_core import (
    load_runtime_tradable_core_codes,
    load_tradable_core_codes,
    load_tradable_core_rows,
)


class TradableCoreUniverseTests(unittest.TestCase):
    def test_repository_core_is_nonempty_and_unique(self) -> None:
        codes = load_tradable_core_codes()
        self.assertGreater(len(codes), 0)
        self.assertEqual(len(codes), len(set(codes)))

    def test_core_membership_follows_scanner_snapshot_and_joins_reference_metadata(self) -> None:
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
                        {"code": "000003", "name": "Reference only", "group_key": "other"},
                    ]
                ),
                encoding="utf-8",
            )

            rows = load_tradable_core_rows(
                snapshot_path=snapshot,
                reference_path=master,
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

    def test_runtime_core_prefers_dynamic_active_universe_over_baked_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            active = root / "cache" / "active-universe" / "current.json"
            active.parent.mkdir(parents=True)
            active.write_text(
                json.dumps(
                    [
                        {"code": "000001", "name": "One"},
                        {"code": "000002", "name": "Two"},
                    ]
                ),
                encoding="utf-8",
            )
            snapshot = root / "public-web" / "public" / "data" / "scan-snapshot.json"
            snapshot.parent.mkdir(parents=True)
            snapshot.write_text(
                json.dumps({"rows": [{"code": "000999"}]}),
                encoding="utf-8",
            )

            codes = load_runtime_tradable_core_codes(project_root=root)

        self.assertEqual(codes, ["000001", "000002"])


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
        self.assertEqual(completed.stdout.strip(), str(len(load_tradable_core_codes())))

if __name__ == "__main__":
    unittest.main()
