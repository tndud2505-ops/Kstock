from __future__ import annotations

from pathlib import Path

import pytest

from shared.testing.suite_catalog import classify_test_item, primary_suite_catalog_errors


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    project_root = Path(str(config.rootpath)).resolve()
    tests_root = project_root / "tests"
    test_stems = {
        path.stem
        for path in tests_root.rglob("test_*.py")
        if path.is_file()
    }
    catalog_errors = primary_suite_catalog_errors(test_stems)
    if catalog_errors:
        raise pytest.UsageError(
            "Invalid primary test-suite catalog: " + "; ".join(catalog_errors)
        )

    unknown: set[str] = set()

    for item in items:
        test_path = Path(str(item.path)).resolve()
        if tests_root not in test_path.parents or not test_path.stem.startswith("test_"):
            continue

        markers = classify_test_item(test_path.stem, item.name)
        functional_markers = markers.difference({"slow"})
        if not functional_markers:
            unknown.add(test_path.name)
            continue

        for marker in sorted(markers):
            item.add_marker(getattr(pytest.mark, marker))

    if unknown:
        names = ", ".join(sorted(unknown))
        raise pytest.UsageError(
            f"Unclassified test files: {names}. "
            "Update shared/testing/suite_catalog.py before collecting them."
        )
