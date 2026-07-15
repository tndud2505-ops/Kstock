"""Compatibility wrapper for legacy import path.

Use platform.persistence.snapshot_store for new code.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_snapshot_store_module():
	target = Path(__file__).resolve().parents[1] / "platform" / "persistence" / "snapshot_store.py"
	spec = importlib.util.spec_from_file_location("kiwoom_platform_snapshot_store", target)
	if spec is None or spec.loader is None:
		raise ImportError(f"Cannot load snapshot store module: {target}")
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


_m = _load_snapshot_store_module()

DEFAULT_SNAPSHOT_PATH = _m.DEFAULT_SNAPSHOT_PATH
dict_to_snapshot = _m.dict_to_snapshot
load_snapshot_json = _m.load_snapshot_json
merge_snapshot_rows = _m.merge_snapshot_rows
merge_snapshots = _m.merge_snapshots
save_snapshot_json = _m.save_snapshot_json
snapshot_to_dict = _m.snapshot_to_dict
SCORING_VERSION = _m.SCORING_VERSION

__all__ = [
	"DEFAULT_SNAPSHOT_PATH",
	"SCORING_VERSION",
	"dict_to_snapshot",
	"load_snapshot_json",
	"merge_snapshot_rows",
	"merge_snapshots",
	"save_snapshot_json",
	"snapshot_to_dict",
]
