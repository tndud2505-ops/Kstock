from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from shared.testing.suite_catalog import FOCUSED_TEST_BUNDLES, QUICK_TEST_FILES, SUITE_NAMES


PYTHON_SUITES = tuple(name for name in SUITE_NAMES if name != "slow") + ("slow",)
SUITE_CHOICES = ("quick",) + PYTHON_SUITES + tuple(FOCUSED_TEST_BUNDLES) + ("all", "full")


def _run(command: list[str]) -> int:
    print("+", subprocess.list2cmdline(command), flush=True)
    return subprocess.run(command, cwd=PROJECT_ROOT, check=False).returncode


def _pytest_command(suite: str, extra_args: list[str]) -> list[str]:
    command = [sys.executable, "-m", "pytest", "-q"]
    if suite == "quick" or suite in FOCUSED_TEST_BUNDLES:
        files = QUICK_TEST_FILES if suite == "quick" else FOCUSED_TEST_BUNDLES[suite]
        missing = [
            relative
            for relative in files
            if not (PROJECT_ROOT / relative).is_file()
        ]
        if missing:
            raise FileNotFoundError(f"{suite} suite files are missing: {', '.join(missing)}")
        command.extend(files)
    else:
        command.append("tests")
        if suite != "all":
            marker_expression = suite if suite == "slow" else f"{suite} and not slow"
            command.extend(["-m", marker_expression])
    command.extend(extra_args)
    return command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run KSTOCK test suites or the leadlag regression bundle. The default is quick."
    )
    parser.add_argument("suite", nargs="?", choices=SUITE_CHOICES, default="quick")
    args, pytest_args = parser.parse_known_args(argv)
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]

    suite = "all" if args.suite == "full" else args.suite
    return _run(_pytest_command(suite, pytest_args))


if __name__ == "__main__":
    raise SystemExit(main())
