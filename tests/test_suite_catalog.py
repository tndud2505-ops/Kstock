from __future__ import annotations

from pathlib import Path
import pytest

from shared.testing.suite_catalog import (
    QUICK_TEST_FILES,
    classify_test_item,
    classify_test_stem,
    primary_suite_catalog_errors,
)


ROOT = Path(__file__).resolve().parents[1]


def test_primary_catalog_matches_every_python_test_file_once() -> None:
    test_stems = {
        path.stem
        for path in (ROOT / "tests").rglob("test_*.py")
        if path.is_file()
    }

    assert primary_suite_catalog_errors(test_stems) == ()
    for stem in test_stems:
        functional_markers = classify_test_stem(stem).difference({"slow"})
        assert len(functional_markers) == 1


def test_quick_suite_files_exist_and_are_not_slow() -> None:
    for relative in QUICK_TEST_FILES:
        path = ROOT / relative
        assert path.is_file(), f"missing quick-suite file: {relative}"
        assert "slow" not in classify_test_stem(path.stem)


def test_static_public_artifact_checks_are_ops_not_ui() -> None:
    markers = classify_test_item(
        "test_public_web_scaffold_contract",
        "test_static_scanner_snapshot_is_launch_scale",
    )

    assert "ops" in markers
    assert "ui" not in markers
    assert "contract" not in markers


@pytest.mark.parametrize("bundle", ["leadlag", "chart-history"])
def test_focused_bundle_reuses_existing_tests_without_a_new_primary_lane(monkeypatch, bundle) -> None:
    from scripts import run_test_suite as runner
    from shared.testing.suite_catalog import FOCUSED_TEST_BUNDLES, SUITE_NAMES

    files = FOCUSED_TEST_BUNDLES[bundle]
    assert files and len(files) == len(set(files))
    assert bundle not in SUITE_NAMES
    for relative in files:
        path = ROOT / relative
        assert path.is_file(), relative
        assert len(classify_test_stem(path.stem).difference({"slow"})) == 1
    commands = []
    monkeypatch.setattr(runner, "_run", lambda command: commands.append(command) or 0)
    assert runner.main([bundle, "--", "--collect-only"]) == 0
    assert commands == [[runner.sys.executable, "-m", "pytest", "-q", *files, "--collect-only"]]
