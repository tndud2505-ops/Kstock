from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RepoBootstrapContractTest(unittest.TestCase):
    def _read(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"missing file: {path}")
        return path.read_text(encoding="utf-8")

    def test_root_workspace_bootstrap_files_exist(self) -> None:
        expected_files = [
            ROOT / "README.md",
            ROOT / "scripts" / "bootstrap_dev_env.ps1",
            ROOT / "scripts" / "import_key_value_env.ps1",
            ROOT / "kiwoom.gateway.env.example",
            ROOT / "kiwoom.runtime.env.example",
            ROOT / "public_api.env.example",
            ROOT / "public_pages.deploy.env.example",
            ROOT / "start_kstock_site_harness.bat",
            ROOT / ".workbench" / "README.md",
        ]

        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing bootstrap handoff file: {path}")

    def test_root_readme_documents_new_machine_setup_and_live_runtime_boundary(self) -> None:
        readme = self._read(ROOT / "README.md")

        for token in (
            "scripts/bootstrap_dev_env.ps1",
            "git clone",
            "AI_CONTEXT.md",
            "docs/project-map.md",
            "docs/process/operating-system.md",
            ".workbench",
            "start_gateway_login_server.bat",
            "start_trading_server.bat",
            "start_public_api_server.bat",
            "start_public_web_app.bat",
            "start_kstock_site_harness.bat",
            "Kiwoom OpenAPI+",
            "public_api.env.example",
            "kiwoom.gateway.env.example",
            "kiwoom.runtime.env.example",
            "실거래",
            "Windows",
            "Python 3.11",
            "Node.js",
        ):
            self.assertIn(token, readme)

    def test_bootstrap_script_installs_python_and_node_dependencies_and_can_copy_env_templates(self) -> None:
        bootstrap = self._read(ROOT / "scripts" / "bootstrap_dev_env.ps1")

        for token in (
            ".venv",
            "requirements.txt",
            "python -m venv",
            "-m pip install --upgrade pip",
            "-m pip install -r",
            "KIWOMWEB",
            "public-web",
            "package-lock.json",
            "npm ci",
            "playwright install chromium",
            "CopyExampleEnvFiles",
            "Stock_Trading_KSTOCK_Site.bat",
            "start_kstock_site_harness.bat",
            "public_api.env.example",
            "kiwoom.gateway.env.example",
            "kiwoom.runtime.env.example",
            "tmp",
        ):
            self.assertIn(token, bootstrap)

    def test_import_helper_and_runtime_launchers_support_local_env_files(self) -> None:
        import_helper = self._read(ROOT / "scripts" / "import_key_value_env.ps1")
        for token in (
            "function Import-KeyValueEnvFile",
            "SetEnvironmentVariable",
            "Process",
            "Trim()",
        ):
            self.assertIn(token, import_helper)

        gateway_launcher = self._read(ROOT / "scripts" / "launch_gateway_login_app.ps1")
        trading_launcher = self._read(ROOT / "scripts" / "launch_trading_center_app.ps1")
        operator_launcher = self._read(ROOT / "scripts" / "launch_kiwoom_web_app.ps1")
        public_api_launcher = self._read(ROOT / "scripts" / "launch_public_api_app.ps1")

        self.assertIn("kiwoom.gateway.env", gateway_launcher)
        self.assertIn("kiwoom.runtime.env", trading_launcher)
        self.assertIn("kiwoom.runtime.env", operator_launcher)
        self.assertIn("public_api.env", public_api_launcher)
        self.assertIn("Import-KeyValueEnvFile", gateway_launcher)
        self.assertIn("Import-KeyValueEnvFile", trading_launcher)
        self.assertIn("Import-KeyValueEnvFile", operator_launcher)
        self.assertIn("Import-KeyValueEnvFile", public_api_launcher)
        self.assertIn('[string]$AppUrl = "http://127.0.0.1:8000/autotrade"', operator_launcher)
        self.assertIn('"dist\\index.html"', operator_launcher)
        self.assertIn("npm.cmd", operator_launcher)
        self.assertIn("run build", operator_launcher)

    def test_docker_autotrade_rehearsal_mounts_omitted_tests_read_only(self) -> None:
        dockerignore = self._read(ROOT / ".dockerignore")
        self.assertIn("tests\n", dockerignore)

        for script_path in (
            ROOT / "scripts" / "run_docker_autotrade_rehearsal.sh",
            ROOT / "scripts" / "run_docker_autotrade_rehearsal.ps1",
        ):
            script = self._read(script_path)
            self.assertIn("./tests:/app/tests:ro", script)
            self.assertIn("--volume /app/cache", script)
            self.assertIn("--volume /app/tmp", script)
            self.assertIn("tests.test_linux_autotrade_day_cycle", script)
            self.assertIn("tests.test_linux_autotrade_scheduler", script)
            self.assertIn("tests.test_linux_pipeline_health", script)

        workflow = self._read(ROOT / ".github" / "workflows" / "docker-smoke.yml")
        for changed_path in (
            "scripts/run_docker_autotrade_rehearsal.sh",
            "scripts/run_docker_autotrade_rehearsal.ps1",
            "tests/test_repo_bootstrap_contract.py",
            "tests/test_linux_autotrade_day_cycle.py",
            "tests/test_linux_autotrade_scheduler.py",
            "tests/test_linux_pipeline_health.py",
        ):
            self.assertIn(changed_path, workflow)
        self.assertIn("bash ./scripts/run_docker_autotrade_rehearsal.sh --no-build", workflow)


if __name__ == "__main__":
    unittest.main()
