"""Compatibility wrapper for legacy import path.

Use app/bootstrap/main_window.py for new code.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path


def _load_bootstrap_main_window_class():
	target = Path(__file__).resolve().parents[1] / "app" / "bootstrap" / "main_window.py"
	package_name = "kiwoom_bootstrap"

	if package_name not in sys.modules:
		pkg = types.ModuleType(package_name)
		pkg.__path__ = [str(target.parent)]
		sys.modules[package_name] = pkg

	spec = importlib.util.spec_from_file_location(f"{package_name}.main_window", target)
	if spec is None or spec.loader is None:
		raise ImportError(f"Cannot load bootstrap main window module: {target}")

	module = importlib.util.module_from_spec(spec)
	sys.modules[spec.name] = module
	spec.loader.exec_module(module)
	return module.MainWindow


MainWindow = _load_bootstrap_main_window_class()

__all__ = ["MainWindow"]
