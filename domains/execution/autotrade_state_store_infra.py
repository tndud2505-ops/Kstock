from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

_KST = timezone(timedelta(hours=9))


class AutoTradeStateStore:
    def __init__(self, path: str | Path = "cache/autotrade_state.json") -> None:
        self._path = Path(path)

    def load(self) -> dict[str, Any]:
        if not self._path.exists():
            return {"engine_state": "STOPPED", "mode": "paper", "last_updated_at": None}
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except Exception:
            return {"engine_state": "STOPPED", "mode": "paper", "last_updated_at": None}

    def save(self, data: dict[str, Any]) -> None:
        payload = dict(data)
        payload["last_updated_at"] = datetime.now(_KST).isoformat(timespec="seconds")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
