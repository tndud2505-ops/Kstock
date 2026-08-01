from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from shared.testing.suite_catalog import QUICK_TEST_FILES, SUITE_NAMES


PYTHON_SUITES = tuple(name for name in SUITE_NAMES if name != "slow") + ("slow",)
SUITE_CHOICES = ("quick",) + PYTHON_SUITES + ("all", "full")


def _run(command: list[str]) -> int:
    print("+", subprocess.list2cmdline(command), flush=True)
    return subprocess.run(command, cwd=PROJECT_ROOT, check=False).returncode


def _pytest_command(suite: str, extra_args: list[str]) -> list[str]:
    command = [sys.executable, "-m", "pytest", "-q"]
    if suite == "quick":
        missing = [
            relative
            for relative in QUICK_TEST_FILES
            if not (PROJECT_ROOT / relative).is_file()
        ]
        if missing:
            raise FileNotFoundError(f"Quick-suite files are missing: {', '.join(missing)}")
        command.extend(QUICK_TEST_FILES)
    else:
        command.append("tests")
        if suite != "all":
            marker_expression = suite if suite == "slow" else f"{suite} and not slow"
            command.extend(["-m", marker_expression])
    command.extend(extra_args)
    return command


def _node_strategy_command() -> list[str] | None:
    node = shutil.which("node")
    test_files = sorted((PROJECT_ROOT / "KIWOMWEB" / "tests" / "strategy").glob("*.test.mjs"))
    if node is None or not test_files:
        return None
    return [node, "--test", *(str(path.relative_to(PROJECT_ROOT)) for path in test_files)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the categorized KSTOCK test suites. The default is quick."
    )
    parser.add_argument("suite", nargs="?", choices=SUITE_CHOICES, default="quick")
    parser.add_argument(
        "--skip-node",
        action="store_true",
        help="Skip Node strategy tests when running the strategy or full suite.",
    )
    args, pytest_args = parser.parse_known_args(argv)
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]

    suite = "all" if args.suite == "full" else args.suite
    pytest_exit = _run(_pytest_command(suite, pytest_args))
    node_exit = 0
    if suite in {"strategy", "all"} and not args.skip_node:
        node_command = _node_strategy_command()
        if node_command is None:
            print("Node strategy tests were not found or node is unavailable.", file=sys.stderr)
            node_exit = 2
        else:
            node_exit = _run(node_command)

    return pytest_exit or node_exit


if __name__ == "__main__":
    raise SystemExit(main())
