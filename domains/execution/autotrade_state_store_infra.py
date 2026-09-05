from __future__ import annotations

from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from common.json_store_utils import load_json_dict, save_json_dict, update_json_dict

_KST = timezone(timedelta(hours=9))


class AutoTradeStateStore:
    def __init__(self, path: str | Path = "cache/autotrade_state.json") -> None:
        self._path = Path(path)

    def load(self) -> dict[str, Any]:
        return load_json_dict(
            self._path,
            default={"engine_state": "STOPPED", "mode": "paper", "last_updated_at": None},
            module_name="autotrade_state_store",
        )

    def save(self, data: dict[str, Any]) -> None:
        payload = dict(data)
        payload["last_updated_at"] = datetime.now(_KST).isoformat(timespec="seconds")
        save_json_dict(self._path, payload, module_name="autotrade_state_store")

    def update(self, updates: dict[str, Any]) -> dict[str, Any]:
        patch = dict(updates)

        def apply_patch(state: dict[str, Any]) -> dict[str, Any]:
            state.update(patch)
            state["last_updated_at"] = datetime.now(_KST).isoformat(timespec="seconds")
            return state

        return update_json_dict(
            self._path,
            default={"engine_state": "STOPPED", "mode": "paper", "last_updated_at": None},
            module_name="autotrade_state_store",
            update=apply_patch,
        )
