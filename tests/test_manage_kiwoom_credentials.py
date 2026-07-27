from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from scripts.manage_kiwoom_credentials import (
    CredentialConfigurationError,
    install_credentials,
    verify_credentials,
)


class ManageKiwoomCredentialsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.project = self.base / "checkout"
        self.project.mkdir()
        self.config = self.base / "host-config"
        self.source = self.project / "kiwoom.rest.env"

    def _write_source(self, app_key: str = "A" * 43, app_secret: str = "S" * 43) -> None:
        self.source.write_text(
            "\n".join(
                [
                    "KIWOOM_MARKET_DATA_PROVIDER=rest",
                    "KIWOOM_REST_BASE_URL=https://api.kiwoom.com",
                    f"KIWOOM_REST_APP_KEY={app_key}",
                    f"KIWOOM_REST_APP_SECRET={app_secret}",
                    "KIWOOM_REST_LIVE_ORDERS=0",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

    def _install(self) -> dict[str, object]:
        return install_credentials(
            source_env=self.source,
            secret_file=self.config / "secrets" / "kiwoom.rest.env",
            runtime_env_file=self.config / "runtime.env",
            project_root=self.project,
        )

    def test_install_moves_runtime_dependency_outside_checkout_without_reporting_values(self) -> None:
        self._write_source()

        report = self._install()

        secret_file = self.config / "secrets" / "kiwoom.rest.env"
        runtime_file = self.config / "runtime.env"
        self.assertTrue(report["ready"])
        self.assertFalse(report["contains_credentials"])
        self.assertNotIn("A" * 43, str(report))
        self.assertNotIn("S" * 43, str(report))
        self.assertIn(f"KSTOCK_KIWOOM_REST_ENV_FILE={secret_file.resolve()}", runtime_file.read_text())
        self.assertEqual(secret_file.read_text(encoding="utf-8").count("KIWOOM_REST_APP_KEY="), 1)
        self.assertEqual(secret_file.read_text(encoding="utf-8").count("KIWOOM_REST_APP_SECRET="), 1)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(secret_file.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(secret_file.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(runtime_file.stat().st_mode), 0o600)

    def test_rotation_creates_owner_only_backup_and_changes_fingerprints(self) -> None:
        self._write_source()
        first = self._install()
        self._write_source("B" * 43, "T" * 43)

        second = self._install()

        self.assertNotEqual(first["app_key_fingerprint"], second["app_key_fingerprint"])
        self.assertNotEqual(first["app_secret_fingerprint"], second["app_secret_fingerprint"])
        backup = Path(str(second["backup_file"]))
        self.assertTrue(backup.is_file())
        self.assertIn("A" * 43, backup.read_text(encoding="utf-8"))
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(backup.parent.stat().st_mode), 0o700)

    def test_install_accepts_downloaded_key_files_without_copying_values_to_cli_output(self) -> None:
        self._write_source()
        app_key_file = self.base / "00000000_appkey.txt"
        app_secret_file = self.base / "00000000_secretkey.txt"
        app_key_file.write_text("B" * 43 + "\n", encoding="utf-8")
        app_secret_file.write_text("T" * 43 + "\n", encoding="utf-8")

        report = install_credentials(
            source_env=self.source,
            app_key_file=app_key_file,
            app_secret_file=app_secret_file,
            secret_file=self.config / "secrets" / "kiwoom.rest.env",
            runtime_env_file=self.config / "runtime.env",
            project_root=self.project,
        )

        installed = (self.config / "secrets" / "kiwoom.rest.env").read_text(encoding="utf-8")
        self.assertIn("KIWOOM_REST_APP_KEY=" + "B" * 43, installed)
        self.assertIn("KIWOOM_REST_APP_SECRET=" + "T" * 43, installed)
        self.assertNotIn("B" * 43, str(report))
        self.assertNotIn("T" * 43, str(report))

    def test_verify_rejects_placeholder_and_checkout_local_secret(self) -> None:
        self._write_source("replace_with_app_key", "replace_with_app_secret")
        with self.assertRaisesRegex(CredentialConfigurationError, "placeholder"):
            self._install()

        self._write_source()
        runtime = self.config / "runtime.env"
        runtime.parent.mkdir(parents=True)
        runtime.write_text(
            f"KSTOCK_KIWOOM_REST_ENV_FILE={self.source.resolve()}\n",
            encoding="utf-8",
        )
        if os.name != "nt":
            os.chmod(runtime.parent, 0o700)
            os.chmod(runtime, 0o600)
            os.chmod(self.source, 0o600)
        with self.assertRaisesRegex(CredentialConfigurationError, "outside"):
            verify_credentials(
                secret_file=None,
                runtime_env_file=runtime,
                project_root=self.project,
            )

    def test_verify_rejects_runtime_path_mismatch(self) -> None:
        self._write_source()
        self._install()

        with self.assertRaisesRegex(CredentialConfigurationError, "different credential file"):
            verify_credentials(
                secret_file=self.config / "secrets" / "other.env",
                runtime_env_file=self.config / "runtime.env",
                project_root=self.project,
            )


if __name__ == "__main__":
    unittest.main()
