from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCENARIO_FILE = ROOT / "config" / "wiki_code_rag_scenarios.json"
RUNNER_SCRIPT = ROOT / "scripts" / "run_wiki_code_rag_scenarios.py"


class WikiCodeRAGScenarioRunnerTest(unittest.TestCase):
    def test_scenario_catalog_contains_at_least_twenty_project_cases(self) -> None:
        payload = json.loads(SCENARIO_FILE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(payload["scenarios"]), 20)

    def test_runner_reports_all_scenarios_passing(self) -> None:
        result = subprocess.run(
            ["python", str(RUNNER_SCRIPT), "--format", "json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertGreaterEqual(payload["scenario_count"], 20)
        self.assertEqual(payload["failed"], 0, payload)
        self.assertEqual(payload["passed"], payload["scenario_count"])


if __name__ == "__main__":
    unittest.main()
