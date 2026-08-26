from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / "scripts" / "build_wiki_code_graph_index.py"


class CodeGraphIndexTest(unittest.TestCase):
    def test_build_code_graph_index_prunes_skipped_directories_before_inspection(self) -> None:
        from common.code_graph_index import build_code_graph_index

        with tempfile.TemporaryDirectory() as tmp_dir:
            project_root = Path(tmp_dir)
            (project_root / "pkg").mkdir()
            (project_root / "pkg" / "ok.py").write_text("VALUE = 1\n", encoding="utf-8")
            (project_root / "node_modules").mkdir()
            (project_root / "node_modules" / "broken.py").write_text("VALUE = 2\n", encoding="utf-8")
            original_is_file = Path.is_file

            def guarded_is_file(path: Path) -> bool:
                if "node_modules" in path.parts:
                    raise FileNotFoundError("simulated broken pnpm link")
                return original_is_file(path)

            with patch.object(Path, "is_file", guarded_is_file):
                index = build_code_graph_index(project_root)

            self.assertIn("pkg/ok.py", index["nodes"])
            self.assertNotIn("node_modules/broken.py", index["nodes"])

    def test_build_code_graph_index_tracks_imports_and_calls(self) -> None:
        from common.code_graph_index import build_code_graph_index

        with tempfile.TemporaryDirectory() as tmp_dir:
            project_root = Path(tmp_dir)
            (project_root / "pkg").mkdir()
            (project_root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (project_root / "pkg" / "alpha.py").write_text(
                "def helper():\n"
                "    return 'ok'\n",
                encoding="utf-8",
            )
            (project_root / "pkg" / "beta.py").write_text(
                "from pkg.alpha import helper\n\n"
                "def run():\n"
                "    return helper()\n",
                encoding="utf-8",
            )

            index = build_code_graph_index(project_root)
            alpha = index["nodes"]["pkg/alpha.py"]
            beta = index["nodes"]["pkg/beta.py"]

            self.assertIn("helper", alpha["symbols"])
            self.assertIn("pkg/alpha.py", beta["imports"])
            self.assertIn("pkg/alpha.py", beta["calls"])
            self.assertIn("pkg/beta.py", alpha["imported_by"])
            self.assertIn("pkg/beta.py", alpha["called_by"])

    def test_build_script_writes_json_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            output_path = Path(tmp_dir) / "graph.json"
            result = subprocess.run(
                [
                    "python",
                    str(BUILD_SCRIPT),
                    "--output",
                    str(output_path),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(output_path.exists())
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertGreater(payload["summary"]["node_count"], 0)
            self.assertIn("nodes", payload)


if __name__ == "__main__":
    unittest.main()
