from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.wiki_code_rag import WikiSeededCodeGraphRAG


SCENARIO_FILE = ROOT / "config" / "wiki_code_rag_scenarios.json"


def _configure_stdio() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def _load_scenarios(path: Path) -> list[dict[str, object]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    scenarios = payload.get("scenarios", [])
    if not isinstance(scenarios, list):
        raise ValueError("Scenario catalog must contain a list at 'scenarios'.")
    return scenarios


def _matches_any(actual_values: tuple[str, ...], expected_values: list[str]) -> bool:
    return any(expected in actual_values for expected in expected_values)


def _validate_scenario(
    retriever: WikiSeededCodeGraphRAG,
    scenario: dict[str, object],
    default_top_k: int,
) -> dict[str, object]:
    scenario_id = str(scenario["id"])
    query = str(scenario["query"])
    expected_route = str(scenario["expected_route"])
    top_k = int(scenario.get("top_k", default_top_k))
    result = retriever.retrieve(query, top_k=top_k)

    failures: list[str] = []
    if result.route_key != expected_route:
        failures.append(f"route expected={expected_route} actual={result.route_key}")

    checks = (
        ("expected_docs_any", result.docs_to_read, "docs"),
        ("expected_code_any", result.primary_code_files, "code"),
        ("expected_tests_any", result.related_tests, "tests"),
        ("expected_scripts_any", result.related_scripts, "scripts"),
    )
    for field_name, actual_values, label in checks:
        expected_values = scenario.get(field_name)
        if expected_values is None:
            continue
        if not isinstance(expected_values, list) or not all(isinstance(item, str) for item in expected_values):
            failures.append(f"{field_name} must be a list of strings")
            continue
        if not _matches_any(actual_values, expected_values):
            failures.append(
                f"{label} missing any of {expected_values}; actual={list(actual_values)}"
            )

    return {
        "id": scenario_id,
        "query": query,
        "passed": not failures,
        "failures": failures,
        "route_key": result.route_key,
        "docs_to_read": list(result.docs_to_read),
        "primary_code_files": list(result.primary_code_files),
        "related_tests": list(result.related_tests),
        "related_scripts": list(result.related_scripts),
    }


def main() -> int:
    _configure_stdio()

    parser = argparse.ArgumentParser(description="Run wiki-seeded Code GraphRAG scenario checks.")
    parser.add_argument("--scenario-file", default=str(SCENARIO_FILE))
    parser.add_argument("--top-k", type=int, default=6)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    retriever = WikiSeededCodeGraphRAG(ROOT)
    scenario_path = Path(args.scenario_file)
    results = [
        _validate_scenario(retriever, scenario, args.top_k)
        for scenario in _load_scenarios(scenario_path)
    ]
    passed = sum(1 for item in results if item["passed"])
    failed = len(results) - passed
    payload = {
        "scenario_count": len(results),
        "passed": passed,
        "failed": failed,
        "results": results,
    }

    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Scenario count: {payload['scenario_count']}")
        print(f"Passed: {passed}")
        print(f"Failed: {failed}")
        for item in results:
            status = "PASS" if item["passed"] else "FAIL"
            print(f"[{status}] {item['id']} :: {item['route_key']}")
            for failure in item["failures"]:
                print(f"  - {failure}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
