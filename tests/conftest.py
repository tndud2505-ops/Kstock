from __future__ import annotations

from pathlib import Path

import warnings

import pytest

from shared.testing.suite_catalog import classify_test_item


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    project_root = Path(str(config.rootpath)).resolve()
    tests_root = project_root / "tests"
    # Catalog completeness is checked by test_suite_catalog, not every collection.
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
        warnings.warn(
            pytest.PytestWarning(
                f"Unclassified test files: {names}. Tests still run when selected directly; "
                "update shared/testing/suite_catalog.py for named-suite inclusion."
            ),
            stacklevel=1,
        )
