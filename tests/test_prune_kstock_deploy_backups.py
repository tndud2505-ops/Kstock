from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.prune_kstock_deploy_backups import prune_deploy_backups


class DeployBackupPruneTests(unittest.TestCase):
    def test_retains_newest_automatic_backups_and_unrelated_directories(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            names = [
                "deploy-20260820T010000Z",
                "deploy-20260821T010000Z",
                "deploy-20260822T010000Z",
                "deploy-20260823T010000Z",
            ]
            for name in names:
                directory = root / name
                directory.mkdir()
                (directory / "source.bundle").write_bytes(name.encode("ascii"))
            manual = root / "manual-guarded-engine-start"
            manual.mkdir()

            preview = prune_deploy_backups(root, keep=2, execute=False)
            self.assertEqual(
                preview["removed"],
                ["deploy-20260821T010000Z", "deploy-20260820T010000Z"],
            )
            self.assertTrue(all((root / name).is_dir() for name in names))

            executed = prune_deploy_backups(root, keep=2, execute=True)
            self.assertEqual(executed["removed"], preview["removed"])
            self.assertTrue((root / "deploy-20260823T010000Z").is_dir())
            self.assertTrue((root / "deploy-20260822T010000Z").is_dir())
            self.assertFalse((root / "deploy-20260821T010000Z").exists())
            self.assertTrue(manual.is_dir())

    @unittest.skipIf(os.name == "nt", "symlink ownership semantics require POSIX")
    def test_refuses_symlink_backup_root(self) -> None:
        with TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            target = base / "target"
            target.mkdir()
            link = base / "link"
            link.symlink_to(target, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "must not be a symlink"):
                prune_deploy_backups(link, keep=1, execute=True)


if __name__ == "__main__":
    unittest.main()
