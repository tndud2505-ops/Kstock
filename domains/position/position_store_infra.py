from __future__ import annotations

from pathlib import Path
from typing import Any

from common.json_store_utils import load_json_dict, save_json_dict


class PositionStore:
    def __init__(self, path: str | Path = "cache/positions.json") -> None:
        self._path = Path(path)

    def load(self) -> dict[str, Any]:
        return load_json_dict(
            self._path,
            default={"positions": {}},
            module_name="position_store",
        )

    def save(self, data: dict[str, Any]) -> None:
        save_json_dict(self._path, data, module_name="position_store")
